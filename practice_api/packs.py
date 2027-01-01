"""Build one offline reading page and CLI directories from public exercise data."""

import io
import json
import re
import secrets
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from django.core import signing
from django.db.models import F
from django.http import HttpResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from core.content import digest, public_execution, public_problem
from core.discovery import PRACTICE_PAGE_SIZE
from core.limits import consume
from core.middleware import client_address
from core.models import ProblemVersion
from localization.presentation import localized_pack_statements

# Keep each directory readable by scripts/practice.py.
METADATA_BYTES = 512_000
SOLUTIONS = {"python": "solution.py", "javascript": "solution.js", "cuda": "solution.cu"}


def exercise_package(version):
    return {
        "format": 1,
        "version_id": version.pk,
        "source_digest": version.digest,
        "problem": public_problem(version),
        "public_tests": [
            {key: value for key, value in row.items() if key != "public"}
            for row in public_execution(version)["tests"]
        ],
        "formal_result": False,
    }


def selection_signer(request):
    # An old tab must not silently switch accounts or submission origins.
    return signing.Signer(
        salt=f"practice-pack.v1:{request.user.pk}:{request.build_absolute_uri('/')}"
    )


def selected_versions(request):
    values = request.POST.getlist("exercise")
    if not 1 <= len(values) <= PRACTICE_PAGE_SIZE or len(set(values)) != len(values):
        return []
    selection = selection_signer(request).unsign_object(request.POST.get("selection", ""))
    if not set(values) <= selection.keys():
        return []

    # Match each exact version in a single statement, including publication state.
    versions = ProblemVersion.objects.filter(
        problem__published=True, problem__current_id=F("pk")
    ).in_bulk(values)
    if len(versions) != len(values):
        return []
    ordered = []
    for key, (slug, checksum) in selection.items():
        if key not in values:
            continue
        version = versions[int(key)]
        if (
            not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", slug)
            or slug != version.problem_id
            or slug != version.data["id"]
            or version.revision != version.data["revision"]
            or checksum != version.digest
            or digest(version.data) != checksum
        ):
            return []
        ordered.append(version)
    return ordered


class PackTooLarge(ValueError):
    pass


def write_file(archive, path, data):
    info = ZipInfo(path)
    info.create_system = 3
    info.external_attr = 0o100600 << 16
    archive.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=4)


def build_archive(versions, origin):
    blob = io.BytesIO()
    rows = []
    with ZipFile(blob, "w") as archive:
        for version in versions:
            package = exercise_package(version)
            problem = package["problem"]
            meta = json.dumps(
                {"server": origin, "package": package}, ensure_ascii=False, allow_nan=False
            ).encode("utf-8")
            if len(meta) > METADATA_BYTES:
                raise PackTooLarge
            directory = f"{version.problem_id}-v{version.revision}"
            solution = SOLUTIONS[problem["language"]]
            write_file(archive, directory + "/exercise.json", meta)
            write_file(archive, directory + "/" + solution, problem["starter"])
            rows.append({"directory": directory, "solution": solution, "problem": problem})

        localized_pack_statements(versions, rows)
        index = render_to_string(
            "exercise_pack/index.html",
            {
                "rows": rows,
                "cpu_directories": [
                    row["directory"] for row in rows if row["problem"]["language"] != "cuda"
                ],
                "nonce": secrets.token_urlsafe(24),
            },
        ).encode("utf-8")
        if len(index) > 8_000_000:
            raise PackTooLarge
        write_file(archive, "index.html", index)
    return blob.getvalue()


def failure(request, message, status):
    return render(request, "exercise_pack/error.html", {"reason": message}, status=status)


@require_POST
@never_cache
def download(request):
    if request.user.is_authenticated:
        scope, subject = "exercise-pack-user", str(request.user.pk)
    else:
        scope, subject = "exercise-pack-guest", client_address(request)
    if not consume(scope, subject, 10, 60):
        response = failure(request, gettext("下载次数较多，请一分钟后再试。"), 429)
        response["Retry-After"] = "60"
        return response
    if not request.POST.getlist("exercise"):
        return failure(request, gettext("请至少选一道题。"), 400)
    try:
        versions = selected_versions(request)
    except signing.BadSignature:
        versions = []
    if not versions:
        return failure(request, gettext("选题已失效。请在当前账号下刷新题库，重新选题。"), 409)
    try:
        data = build_archive(versions, request.build_absolute_uri("/").rstrip("/"))
    except PackTooLarge:
        return failure(request, gettext("练习包太大，请减少题数或单独下载。"), 413)
    response = HttpResponse(data, content_type="application/zip")
    response["Content-Disposition"] = 'attachment; filename="praximesh-exercises.zip"'
    return response
