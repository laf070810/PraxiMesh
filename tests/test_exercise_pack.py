"""Downloads from a Practice results page are public content, never learner files."""

import html
import io
import json
import os
import re
from zipfile import ZipFile

import pytest
from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.content import digest, load_catalog
from core.discovery import PRACTICE_PAGE_SIZE
from core.models import Draft, Problem, ProblemVersion, Submission
from learning.models import Bookmark, Note
from localization.models import ProblemTranslation
from practice_api import packs
from scripts import practice
from tests.test_learning import current, job, next_version

URL = "/practice/download/"


def choose(client, **filters):
    response = client.get("/practice/", {"pack": "1", **filters})
    assert response.status_code == 200
    text = response.content.decode()
    ids = [item["version_id"] for item in response.context["page"]]
    assert list(map(int, re.findall(r'name="exercise" value="(\d+)"', text))) == ids
    selection = html.unescape(re.search(r'name="selection" value="([^"]+)"', text)[1])
    return {"exercise": ids, "selection": selection}


def download(client, data):
    response = client.post(URL, data)
    assert response.status_code == 200
    assert response["Content-Type"] == "application/zip" and "no-store" in response["Cache-Control"]
    assert response["Content-Disposition"] == 'attachment; filename="praximesh-exercises.zip"'
    return ZipFile(io.BytesIO(response.content))


def test_every_current_exercise_matches_the_individual_package(catalog, client, tmp_path):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    client.cookies["django_language"] = "en"
    expected = {p["id"]: p for p in load_catalog()["problems"]}
    seen = set()
    for number in range(1, (len(expected) - 1) // PRACTICE_PAGE_SIZE + 2):
        data = choose(client, page=number)
        with CaptureQueriesContext(connection) as queries:
            archive = download(client, data)
        assert sum('FROM "localization_problemtranslation"' in q["sql"] for q in queries) <= 1
        with archive:
            assert archive.testzip() is None
            text = archive.read("index.html").decode()
            assert "Offline practice pack" in text and "<script" not in text
            assert text.count("<article ") == len(data["exercise"])
            assert len(archive.namelist()) == 1 + 2 * len(data["exercise"])
            for name in archive.namelist():
                assert archive.getinfo(name).external_attr >> 16 == 0o100600
                if name == "index.html":
                    continue
                assert re.fullmatch(r"[a-z0-9-]+-v\d+/(exercise\.json|solution\.(py|js|cu))", name)
            archive.extractall(tmp_path)
            for name in archive.namelist():
                if not name.endswith("/exercise.json"):
                    continue
                directory = (tmp_path / name).parent
                server, package, source = practice.load_exercise(directory)
                p = package["problem"]
                slug = p["id"]
                assert slug not in seen
                seen.add(slug)
                assert server == "http://testserver"
                assert source == expected[slug]["starter"]
                assert package == client.get(f"/api/v1/problems/{slug}/").json()
                assert package["formal_result"] is False
                assert "reference" not in p and "tests" not in p
                assert f"{directory.name}/{practice.LANGUAGES[p['language']]}" in text
                command = "test-gpu" if p["language"] == "cuda" else "test"
                assert f"scripts/practice.py {command} ./var/exercises/{directory.name} " in text
                assert package["version_id"] in data["exercise"]
                # A test label like “空字符串” can also appear in the task description.
                assert [case["name"] for case in package["public_tests"]] == [
                    case["name"] for case in expected[slug]["tests"] if case["public"]
                ]
    assert seen == set(expected)


def test_filter_selection_is_pinned_and_ordered_and_never_includes_private_state(
    catalog, logged_client, user
):
    version = current()
    Draft.objects.create(user=user, version=version, source="LEARNER PRIVATE DRAFT")
    Note.objects.create(user=user, version=version, title="My own note", body="UNPUBLISHED NOTE")
    Bookmark.objects.create(user=user, problem=version.problem)
    job(user, version)
    data = choose(logged_client, language="python", state="completed")
    assert data["exercise"] == [version.pk]
    with download(logged_client, data) as archive:
        text = b"\n".join(archive.read(n) for n in archive.namelist())
        for marker in [
            b"PRIVATE SUBMISSION SOURCE",
            b"LEARNER PRIVATE DRAFT",
            b"UNPUBLISHED NOTE",
            data["selection"].encode(),
            b"state=completed",
            b"csrftoken",
        ]:
            assert marker not in text
    many = choose(logged_client, language="python")
    first, second, third = many["exercise"][:3]
    many["exercise"] = [third, first]
    with download(logged_client, many) as archive:
        selected = [
            json.loads(archive.read(n))["package"]["version_id"]
            for n in archive.namelist()
            if n.endswith(".json")
        ]
        assert selected == [first, third]
    assert Submission.objects.filter(user=user).count() == 1
    assert Draft.objects.get(user=user, version=version).source == "LEARNER PRIVATE DRAFT"
    assert logged_client.post(URL, {**data, "exercise": [second]}).status_code == 409


def test_pack_from_incomplete_bookmarks_is_owner_scoped(catalog, logged_client, user, other_user):
    pending = current()
    done = current("dot-product")
    for version in (pending, done):
        Bookmark.objects.create(user=user, problem=version.problem)
    Bookmark.objects.create(user=other_user, problem=current("unique-stable").problem)
    job(user, done)
    job(user, pending, verdict="wrong_answer")
    job(other_user, pending)
    data = choose(logged_client, bookmarked="1", state="incomplete", language="python")
    assert data["exercise"] == [pending.pk]
    with download(logged_client, data) as bundle:
        assert len(bundle.namelist()) == 3
        assert f"sum-positive-v{pending.revision}/exercise.json" in bundle.namelist()
        assert b"bookmarked" not in bundle.read("index.html")
    logged_client.force_login(other_user)
    assert logged_client.post(URL, data).status_code == 409


def test_reject_partial_downloads_even_if_one_item_remains_valid(
    catalog, logged_client, user, other_user
):
    data = choose(logged_client)
    ids = data["exercise"]
    version = ProblemVersion.objects.get(pk=ids[0])
    for bad in [ids[:1] * 2, ["../test"], ["-1"], ids + [ids[0]]]:
        assert logged_client.post(URL, {**data, "exercise": bad}).status_code == 409
    assert (
        logged_client.post(URL, {**data, "selection": data["selection"] + "x"}).status_code == 409
    )
    assert logged_client.post(URL, {**data, "exercise": []}).status_code == 400
    logged_client.force_login(other_user)
    assert logged_client.post(URL, data).status_code == 409
    logged_client.force_login(user)
    Problem.objects.filter(pk=version.problem_id).update(published=False)
    assert logged_client.post(URL, data).status_code == 409
    Problem.objects.filter(pk=version.problem_id).update(published=True)
    next_version(version)
    assert logged_client.post(URL, data).status_code == 409
    fresh = choose(logged_client)
    ProblemVersion.objects.filter(pk=ids[1]).update(digest="a" * 64)
    assert logged_client.post(URL, fresh).status_code == 409
    assert logged_client.post(URL, choose(logged_client)).status_code == 409


def test_explicit_post_csrf_origin_size_and_rate(catalog, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr("core.limits.time", SimpleNamespace(time=lambda: 1798771200))
    assert reverse("practice_api:exercise_pack") == URL
    browser = Client(enforce_csrf_checks=True)
    assert browser.get(URL).status_code == 405
    data = choose(browser)
    assert browser.post(URL, data).status_code == 403
    data["csrfmiddlewaretoken"] = browser.cookies["csrftoken"].value
    assert browser.post(URL, data, HTTP_HOST="localhost").status_code == 409
    monkeypatch.setattr(packs, "METADATA_BYTES", 48)
    assert browser.post(URL, data).status_code == 413
    for _ in range(8):
        assert (
            browser.post(URL, {"csrfmiddlewaretoken": data["csrfmiddlewaretoken"]}).status_code
            == 400
        )
    response = browser.post(URL, data)
    assert response.status_code == 429 and response["Retry-After"] == "60"


def test_protected_fields_and_large_json_integers(catalog, client):
    version = current()
    data = version.data
    private = next(t for t in data["tests"] if not t["public"])
    private["name"] = "PROTECTED_TEST_NAME"
    private["expected"] = "PROTECTED_EXPECTATION"
    data["reference"] = "PRIVATE_REFERENCE_MARKER"
    public = next(t for t in data["tests"] if t["public"])
    public["args"] = [[9007199254740993]]
    public["expected"] = 9007199254740993
    ProblemVersion.objects.filter(pk=version.pk).update(data=data, digest=digest(data))
    with download(client, choose(client, q="sum-positive")) as archive:
        for name in archive.namelist():
            raw = archive.read(name)
            assert b"PROTECTED_" not in raw and b"PRIVATE_REFERENCE_MARKER" not in raw
            if name.endswith(".json"):
                assert json.loads(raw)["package"]["public_tests"][0]["expected"] == 9007199254740993


def test_translation_withdrawal_and_escaping_in_offline_index(catalog, client):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    client.cookies["django_language"] = "en"
    data = choose(client, q="sum-positive")
    with download(client, data) as archive:
        assert b"Sum only positive values" in archive.read("index.html")
    v = current()
    ProblemTranslation.objects.filter(version=v).update(published=False)
    with download(client, data) as archive:
        assert b"Chinese original" in archive.read("index.html")
        assert b"Sum only positive values" not in archive.read("index.html")
    altered = {
        **v.data,
        "statement": '</p><script>alert("test")</script>',
        "hints": ["<b>Hint</b>"],
    }
    ProblemVersion.objects.filter(pk=v.pk).update(data=altered, digest=digest(altered))
    with download(client, choose(client, q="sum-positive")) as archive:
        index = archive.read("index.html")
        assert b"<script>" not in index and b"&lt;script&gt;" in index and b"&lt;b&gt;Hint" in index


@pytest.mark.sandbox
def test_extracted_public_tests_run_in_wasi(catalog, client, tmp_path):
    if os.environ.get("RUN_SANDBOX_TESTS") != "1" or os.environ.get("JUDGE_BACKEND") != "wasi":
        pytest.skip("Explicit verified WASI bundle required")
    with download(client, choose(client, q="sum-positive")) as archive:
        archive.extractall(tmp_path)
    directory = tmp_path / f"sum-positive-v{current().revision}"
    assert (directory / "solution.py").read_text() == current().data["starter"]
    for source, verdict in [
        (current().data["reference"], "accepted"),
        ("def solve(values): return 0\n", "wrong_answer"),
    ]:
        (directory / "solution.py").write_text(source)
        output = practice.local_test(
            directory, os.environ["JUDGE_WASI_BUNDLE"], os.environ["JUDGE_WASI_SHA256"]
        )
        assert output["result"]["verdict"] == verdict and output["formal_result"] is False
    assert not Submission.objects.exists()


def test_batch_lists_only_cpu_directories_and_rejects_invalid_inputs_first(
    catalog, tmp_path, capsys, monkeypatch
):
    assert PRACTICE_PAGE_SIZE <= practice.MAX_EXERCISES
    call_command(
        "content_import", translations=str(settings.CONTENT_ROOT / "en.json"), stdout=io.StringIO()
    )
    cpu = current()
    js = current("js-run-length")
    gpu = next(v for v in ProblemVersion.objects.all() if v.data["language"] == "cuda")
    versions = [js, gpu, cpu]
    archive = packs.build_archive(versions, "https://example.test")
    with ZipFile(io.BytesIO(archive)) as bundle:
        bundle.extractall(tmp_path)
        page = bundle.read("index.html").decode()
    paths = [f"{item.problem_id}-v{item.revision}" for item in versions]
    batch = page.split('class="batch-command">')[1].split("</details>")[0]
    assert "CUDA" in batch
    assert re.findall(r"\./var/exercises/([\w-]+)", batch) == [paths[0], paths[2]]
    single = packs.build_archive([gpu, js], "https://example.test")
    with ZipFile(io.BytesIO(single)) as bundle:
        assert b"batch-command" not in bundle.read("index.html")

    def no_execution(*args, **kwargs):
        pytest.fail("invalid inputs must stop before sandbox or network access")

    monkeypatch.setattr("judge.wasi.WasiSandbox", no_execution)
    monkeypatch.setattr(practice.Client, "request", no_execution)
    first, device, last = [str(tmp_path / name) for name in paths]
    (tmp_path / paths[2] / "exercise.json").write_text("PRIVATE INVALID CONTENT")
    for directories, message in [
        ([first, device], "Exercise 2: CUDA"),
        ([first, last], "Exercise 2:"),
        ([first, last, "--cases", "local.json"], "--cases"),
        ([first] * (practice.MAX_EXERCISES + 1), "between 1 and"),
    ]:
        args = ["test", *directories, "--bundle", "missing", "--bundle-sha256", "a" * 64]
        assert practice.main(args) == 2
        streams = capsys.readouterr()
        assert message in streams.err and "PRIVATE" not in streams.err and not streams.out


@pytest.mark.sandbox
def test_batch_reports_first_mismatch_and_continues_in_javascript(
    catalog, tmp_path, capsys, monkeypatch
):
    if os.environ.get("RUN_SANDBOX_TESTS") != "1" or os.environ.get("JUDGE_BACKEND") != "wasi":
        pytest.skip("Explicit verified WASI bundle required")
    versions = [current(), current("js-run-length")]
    raw = packs.build_archive(versions, "https://example.test")
    with ZipFile(io.BytesIO(raw)) as bundle:
        bundle.extractall(tmp_path)
    directories = [tmp_path / f"{v.problem_id}-v{v.revision}" for v in versions]
    (directories[1] / "solution.js").write_text(versions[1].data["reference"])
    monkeypatch.setattr(practice.Client, "request", lambda *a, **kw: pytest.fail("network"))
    args = [
        "test",
        *map(str, directories),
        "--bundle",
        os.environ["JUDGE_WASI_BUNDLE"],
        "--bundle-sha256",
        os.environ["JUDGE_WASI_SHA256"],
    ]
    for solution, status in [
        ("def solve(values): return 0\n", 1),
        (versions[0].data["reference"], 0),
    ]:
        (directories[0] / "solution.py").write_text(solution)
        assert practice.main(args) == status
        report = json.loads(capsys.readouterr().out)
        assert report["formal_result"] is False
        assert report["bundle"] == os.environ["JUDGE_WASI_SHA256"]
        assert report["passed_exercises"] == 2 - status and report["total_exercises"] == 2
        rows = report["exercises"]
        assert [row["version_id"] for row in rows] == [item.pk for item in versions]
        assert [row["id"] for row in rows] == ["sum-positive", "js-run-length"]
        if status:
            failure = rows[0]["first_failure"]
            assert failure["verdict"] == rows[0]["verdict"] == "wrong_answer"
            assert failure["difference"]["actual"] == "0"
        else:
            assert "first_failure" not in rows[0] and rows[0]["verdict"] == "accepted"
        assert rows[1]["verdict"] == "accepted" and rows[1]["passed"] == rows[1]["total"]
    assert not Submission.objects.exists()
