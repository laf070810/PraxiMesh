"""Run the real browser journey with isolated local state and owned processes."""

import argparse
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path


def frozen_browser_features(files):
    """Select browser checks from a verified release, including explicit opt-outs for old sites."""
    markers = {
        "BROWSER_ATTENTION_LAB": "templates/learning/attention_lab.html",
        "BROWSER_INTERACTIVE_TUTORIALS": "learning/interactive.py",
        "BROWSER_DOWNLOAD_LESSONS": "learning/offline.py",
        "BROWSER_BACKWARD_LAB": "templates/learning/backward_lab.html",
        "BROWSER_SPECTRUM_LAB": "templates/learning/spectrum_lab.html",
        "BROWSER_CAUSAL_LAB": "templates/learning/causal_lab.html",
        "BROWSER_DECODER_PROJECT": "tests/test_decoder_project.py",
        "BROWSER_MINI_GIT": "templates/learning/staging_lab.html",
        "BROWSER_FIT_LAB": "templates/learning/fit_lab.html",
        "BROWSER_HTTP_NOTES": "templates/learning/notes_lab.html",
        "BROWSER_PAGING_LAB": "templates/learning/paging_lab.html",
        "BROWSER_ROVER_LAB": "templates/learning/rover_lab.html",
        "BROWSER_PIXELS_LAB": "templates/learning/pixels_lab.html",
        "BROWSER_ACTIVITY_EN": "content/activities-en.json",
        "BROWSER_PINNED_STATEMENT": "templates/pinned_problem_statement.html",
        "BROWSER_PATH_PROGRESS": "templates/path_summary.html",
        "BROWSER_PROJECT_PROGRESS": "templates/projects/progress.html",
        "BROWSER_CONTINUE_DRAFT": "templates/continue_draft.html",
        "BROWSER_SOURCE_DIFF": "templates/source_diff.html",
        "BROWSER_SUBJECT_PROGRESS": "templates/learning/progress.html",
        "BROWSER_PRACTICE_REVIEW": "templates/coaching/subject_option.html",
        "BROWSER_REVIEW_STEPS": "templates/coaching/review_steps.html",
        "BROWSER_PRACTICE_CALENDAR": "templates/learning/activity.html",
        "BROWSER_PRACTICE_COVERAGE": "templates/learning/coverage.html",
        "BROWSER_SUBMISSION_FILTERS": "templates/submission_filters.html",
        "BROWSER_NOTEBOOK": "templates/learning/note_search.html",
        "BROWSER_INLINE_BOOKMARK": "templates/learning/bookmark_control.html",
        "BROWSER_PUBLIC_DISCUSSIONS": "templates/community/exercise_ref.html",
        "BROWSER_PLAN_PROGRESS": "templates/coaching/plan_progress.html",
        "BROWSER_MATRIX_FEEDBACK": "templates/answer_matrix.html",
        "BROWSER_CONCEPT_MAP": "templates/learning/concept_map.html",
        "BROWSER_ANSWER_FEEDBACK": "templates/answer_feedback.html",
        "BROWSER_DRAFT_CONFLICTS": "core/drafts.py",
        "BROWSER_EDITOR_RETRY": "core/editor_submissions.py",
        "BROWSER_EDITOR_TIMEOUT": "tests/browser_editor_timeout.py",
        "BROWSER_INLINE_RUN": "templates/run_feedback.html",
        "BROWSER_EDITOR_FILES": "templates/editor_files.html",
        "BROWSER_LOCAL_CASES": "tests/test_practice_cases.py",
        "BROWSER_SUBMISSION_TIMING": "tests/test_submission_timing.py",
        "BROWSER_PRACTICE_READINESS": "templates/practice_results.html",
        "BROWSER_GUEST_READINESS": "templates/problem_readiness.html",
    }
    return {
        "BROWSER_EDITOR": "codemirror" if "static/editor/manifest.json" in files else "textarea",
        **{key: "1" if path in files else "0" for key, path in markers.items()},
    }


def begin_browser_cohort(owner_run, environment):
    """Give unrelated test accounts a fresh window in the runner's disposable DB.

    Use only between journeys. Within each journey every request, including
    export and account cleanup, shares the site's normal limits.
    """
    owner_run(
        "manage.py",
        "shell",
        "-c",
        "from core.models import RateBucket; RateBucket.objects.all().delete()",
        env=environment,
    )


def bootstrap_moderator(run, environment):
    """Use a trusted management runner, returning only fresh browser credentials.

    ``run`` accepts management-script arguments and an ``env`` mapping. Container
    callers can adapt it to their owned control container with the DB owner role.
    No community writing or moderation state is created by this bootstrap.
    """
    credentials = {
        "BROWSER_MODERATOR_USERNAME": "community-reviewer-" + secrets.token_hex(6),
        "BROWSER_MODERATOR_PASSWORD": secrets.token_urlsafe(36),
    }
    private_environment = dict(environment, **credentials)
    run(
        "manage.py",
        "shell",
        "-c",
        "import os\nfrom django.contrib.auth import get_user_model\n"
        "from django.core.management import call_command\nfrom django.db import transaction\n"
        "with transaction.atomic():\n"
        "    user = get_user_model().objects.create_user("
        "username=os.environ['BROWSER_MODERATOR_USERNAME'], "
        "password=os.environ['BROWSER_MODERATOR_PASSWORD'])\n"
        "    call_command('community_moderator', user.username, grant=True)\n"
        "    assert not user.is_staff and not user.is_superuser and not user.groups.exists()\n"
        "    assert set(user.user_permissions.values_list('content_type__app_label', 'codename')) "
        "== {('community', 'moderate_content')}\n",
        env=private_environment,
    )
    return credentials


def cleanup_moderator(run, environment, credentials):
    """Delete only the fixture proved by its exact name, random secret and role.

    Call only after bootstrap returned successfully. A browser may already have
    deleted it; a replaced or modified account fails closed instead of being removed.
    """
    if (
        set(credentials) != {"BROWSER_MODERATOR_USERNAME", "BROWSER_MODERATOR_PASSWORD"}
        or not isinstance(credentials["BROWSER_MODERATOR_USERNAME"], str)
        or not re.fullmatch(
            r"community-reviewer-[a-f0-9]{12}", credentials["BROWSER_MODERATOR_USERNAME"]
        )
        or not isinstance(credentials["BROWSER_MODERATOR_PASSWORD"], str)
        or len(credentials["BROWSER_MODERATOR_PASSWORD"]) < 32
    ):
        raise ValueError("Expected this run's synthetic reviewer credentials")
    run(
        "manage.py",
        "shell",
        "-c",
        "import os\nfrom django.contrib.auth import get_user_model\n"
        "from django.core.management.base import CommandError\nfrom django.db import transaction\n"
        "with transaction.atomic():\n"
        "    user=get_user_model().objects.select_for_update().filter("
        "username=os.environ['BROWSER_MODERATOR_USERNAME']).first()\n"
        "    if user is not None:\n"
        "        if (not user.check_password(os.environ['BROWSER_MODERATOR_PASSWORD']) "
        "or user.is_staff or user.is_superuser or user.groups.exists() "
        "or set(user.user_permissions.values_list('content_type__app_label','codename')) "
        "!= {('community','moderate_content')}):\n"
        "            raise CommandError('Synthetic reviewer ownership check failed')\n"
        "        user.delete()\n",
        env=dict(environment, **credentials),
    )


def stop_services(processes):
    for process in processes:
        if process.poll() is None:
            process.terminate()
    for process in processes:
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--judge", action="store_true", help="Require real sandbox gates and worker"
    )
    parser.add_argument(
        "--interface", action="store_true", help="Only run editor and responsive layout checks"
    )
    parser.add_argument(
        "--gpu-results",
        action="store_true",
        help="Only render synthetic GPU results in the owned temporary DB; no GPU execution",
    )
    parser.add_argument(
        "--numpy",
        action="store_true",
        help="Only run the real NumPy attention journey with a format-4 WASI bundle",
    )
    parser.add_argument(
        "--project",
        action="store_true",
        help="Check all four project stages with real submissions and private progress",
    )
    parser.add_argument(
        "--custom-cases",
        action="store_true",
        help="Run private examples in the editor with a verified NumPy-capable CPU worker",
    )
    path = parser.add_mutually_exclusive_group()
    path.add_argument(
        "--observatory",
        action="store_const",
        dest="lesson",
        const="observatory",
        help="Solve the three dynamic programming exercises with a real CPU worker",
    )
    path.add_argument(
        "--tiny-network",
        action="store_const",
        dest="lesson",
        const="tiny-network",
        help="Trace the XOR example and train a two-layer network with a real CPU worker",
    )
    path.add_argument(
        "--diphoton",
        action="store_const",
        dest="lesson",
        const="diphoton",
        help="Build a diphoton mass spectrum with a real CPU worker",
    )
    path.add_argument(
        "--mini-transformer",
        action="store_const",
        dest="lesson",
        const="mini-transformer",
        help="Check the decoder project and its shared learning path with a real CPU worker",
    )
    path.add_argument(
        "--mini-git",
        action="store_const",
        dest="lesson",
        const="mini-git",
        help="Replay commits in the Mini Git project with a real CPU worker",
    )
    path.add_argument(
        "--http-notes",
        action="store_const",
        dest="lesson",
        const="http-notes",
        help="Handle conditional HTTP writes with a real CPU worker",
    )
    parser.add_argument(
        "--image-edges",
        action="store_const",
        dest="lesson",
        const="image-edges",
        help="Edit pixels and run all four image exercises against a real CPU worker",
    )
    parser.add_argument(
        "--rover",
        action="store_const",
        dest="lesson",
        const="rover",
        help="Plan a rover mission and check all three exercises with a real CPU worker",
    )
    parser.add_argument(
        "--virtual-memory",
        action="store_const",
        dest="lesson",
        const="virtual-memory",
        help="Trace paging and writeback with a real CPU worker",
    )
    parser.add_argument(
        "--extend-lessons",
        action="store_true",
        help="Add the selected lessons to the previous 29-exercise catalog",
    )
    options = parser.parse_args()
    lesson = options.lesson
    if options.custom_cases:
        if lesson or options.interface or options.gpu_results or options.project or options.numpy:
            parser.error("--custom-cases runs the editor journey separately")
        options.judge = True
    if options.extend_lessons and not lesson:
        parser.error(
            "--extend-lessons requires --observatory, --tiny-network, --diphoton, "
            "--mini-transformer, --mini-git, --http-notes, --virtual-memory, --rover or --image-edges"
        )
    if lesson:
        if options.interface or options.gpu_results or options.project or options.numpy:
            parser.error("Run a learning path separately from other browser journeys")
        options.judge = True
    if options.project:
        if options.interface or options.gpu_results or options.numpy:
            parser.error("--project runs the real project journey separately")
        options.judge = True
    if options.numpy:
        if options.interface or options.gpu_results:
            parser.error("--numpy requires the real numerical worker")
        options.judge = True
    if options.gpu_results and (options.judge or options.interface):
        parser.error("--gpu-results is a separate rendering check without a judge")
    root = Path(__file__).resolve().parent.parent
    artifacts = Path(os.environ.get("BROWSER_ARTIFACTS", root / "test-results")).resolve()
    artifacts.mkdir(parents=True, exist_ok=True)
    from scripts.acceptance_resources import acceptance_resources

    with acceptance_resources() as (resources, checkpoint):
        temporary = resources.enter_context(
            tempfile.TemporaryDirectory(prefix="praximesh-browser-")
        )
        checkpoint(ready=True)
        env = dict(os.environ)
        env.update(
            {
                "PRAXIMESH_MODE": "local",
                "DATABASE_URL": "",
                "SQLITE_PATH": str(Path(temporary) / "app.sqlite3"),
                "APP_SECRET_KEY": secrets.token_urlsafe(48),
                "REGISTRATION_OPEN": "1",
                "APP_ALLOWED_HOSTS": "127.0.0.1,localhost",
                "JUDGE_ENABLED": "1" if options.judge else "0",
                "JUDGE_GPU_DEVICES": "",
                "JUDGE_RECEIPT": str(Path(temporary) / "receipt.json"),
                "BROWSER_JUDGE": "1" if options.judge else "0",
                "BROWSER_EDITOR": "codemirror",
                "BROWSER_ACTIVITY_EN": "1",
                "BROWSER_ATTENTION_LAB": "1",
                "BROWSER_INTERACTIVE_TUTORIALS": "1",
                "BROWSER_DOWNLOAD_LESSONS": "1",
                "BROWSER_BACKWARD_LAB": "1",
                "BROWSER_SPECTRUM_LAB": "1",
                "BROWSER_CAUSAL_LAB": "1",
                "BROWSER_DECODER_PROJECT": "1",
                "BROWSER_MINI_GIT": "1",
                "BROWSER_FIT_LAB": "1",
                "BROWSER_HTTP_NOTES": "1",
                "BROWSER_PAGING_LAB": "1",
                "BROWSER_ROVER_LAB": "1",
                "BROWSER_PIXELS_LAB": "1",
                "BROWSER_PINNED_STATEMENT": "1",
                "BROWSER_PATH_PROGRESS": "1",
                "BROWSER_PROJECT_PROGRESS": "1",
                "BROWSER_CONTINUE_DRAFT": "1",
                "BROWSER_SOURCE_DIFF": "1",
                "BROWSER_SUBJECT_PROGRESS": "1",
                "BROWSER_PRACTICE_REVIEW": "1",
                "BROWSER_REVIEW_STEPS": "1",
                "BROWSER_PRACTICE_CALENDAR": "1",
                "BROWSER_PRACTICE_COVERAGE": "1",
                "BROWSER_SUBMISSION_FILTERS": "1",
                "BROWSER_NOTEBOOK": "1",
                "BROWSER_INLINE_BOOKMARK": "1",
                "BROWSER_PUBLIC_DISCUSSIONS": "1",
                "BROWSER_PLAN_PROGRESS": "1",
                "BROWSER_MATRIX_FEEDBACK": "1",
                "BROWSER_CONCEPT_MAP": "1",
                "BROWSER_ANSWER_FEEDBACK": "1",
                "BROWSER_DRAFT_CONFLICTS": "1",
                "BROWSER_EDITOR_RETRY": "1",
                "BROWSER_EDITOR_TIMEOUT": "1",
                "BROWSER_INLINE_RUN": "1",
                "BROWSER_EDITOR_FILES": "1",
                "BROWSER_LOCAL_CASES": "1",
                "BROWSER_SUBMISSION_TIMING": "1",
                "BROWSER_PRACTICE_READINESS": "1",
                "BROWSER_GUEST_READINESS": "1",
                "BROWSER_ARTIFACTS": str(artifacts),
            }
        )
        # This launcher owns a new local HTTP endpoint, not an inherited TLS fixture.
        env.pop("BROWSER_TEST_SPKI", None)
        env.pop("BROWSER_CA_FILE", None)
        env.pop("BROWSER_MODERATOR_USERNAME", None)
        env.pop("BROWSER_MODERATOR_PASSWORD", None)
        env.pop("BROWSER_GPU_RESULTS", None)
        if options.gpu_results:
            env["BROWSER_GPU_RESULTS"] = "1"

        def run(*args, **kwargs):
            environment = kwargs.pop("env", env)
            subprocess.run([sys.executable, *args], cwd=root, env=environment, check=True, **kwargs)

        if options.interface:
            for language in ("zh-hans", "en"):
                run(
                    "manage.py",
                    "lesson_preview",
                    "--language",
                    language,
                    "--output",
                    str(Path(temporary) / f"lessons-{language}.html"),
                )
                run(
                    "manage.py",
                    "concept_preview",
                    "--goal",
                    "scaled-dot-product-attention",
                    "--language",
                    language,
                    "--output",
                    str(Path(temporary) / f"map-{language}.html"),
                )
            book = str(Path(temporary) / "practice.zip")
            run("manage.py", "practice_book", "--site", "http://127.0.0.1:8010", "--output", book)
            assert not Path(env["SQLITE_PATH"]).exists()
            run("tests/browser_practice_book.py", book, timeout=90)
            run("tests/browser_lesson_preview.py", temporary, timeout=90)
        run("manage.py", "migrate", "--noinput", "--verbosity=0")
        if options.extend_lessons:
            previous = Path(temporary) / "previous.json"
            run(
                "manage.py",
                "content_compose",
                "--base",
                "content/starter.json",
                "--append",
                "content/candidates/cuda.json",
                "--append",
                "content/candidates/numpy-attention.json",
                "--append",
                "content/candidates/cuda-optimization.json",
                "--output",
                str(previous),
            )
            run("manage.py", "content_import", str(previous), "--translations", "content/en.json")
            # The previous catalog predates the decoder project. Preserve the
            # original sensor project while adding just the selected lesson.
            projects = json.loads((root / "content/projects.json").read_bytes())
            projects["projects"] = [p for p in projects["projects"] if p["id"] == "sensor-analysis"]
            original = Path(temporary) / "original-projects.json"
            original.write_text(json.dumps(projects))
            run("manage.py", "project_import", str(original))
            packs = [lesson]
            if lesson == "observatory":
                packs.append("first-regression-2027")
            else:
                run("manage.py", "translation_import", "content/en-paths.json")
            run("manage.py", "content_extend", *packs)
            run("manage.py", "content_extend", *packs, "--apply")
        else:
            run("manage.py", "content_import", "--translations", str(root / "content/en.json"))
            run("manage.py", "project_import", str(root / "content/projects.json"))
        if options.interface:
            run("manage.py", "challenge_import", str(root / "content/challenges.json"))
        browser_env = dict(env)
        if options.judge:
            run("manage.py", "sandbox_check")
        with socket.socket() as allocated:
            allocated.bind(("127.0.0.1", 0))
            port = allocated.getsockname()[1]
        env["BROWSER_URL"] = f"http://127.0.0.1:{port}"
        browser_env["BROWSER_URL"] = env["BROWSER_URL"]
        # Register cleanup before spawning either service. A signal that arrives
        # inside Popen must not leave an untracked server or worker.
        checkpoint()
        processes = []
        resources.callback(stop_services, processes)
        with (
            (artifacts / "browser-server.log").open("w") as server_log,
            (artifacts / "browser-worker.log").open("w") as worker_log,
        ):
            processes.append(
                subprocess.Popen(
                    [
                        sys.executable,
                        "manage.py",
                        "runserver",
                        f"127.0.0.1:{port}",
                        "--noreload",
                    ],
                    cwd=root,
                    env=env,
                    stdout=server_log,
                    stderr=subprocess.STDOUT,
                )
            )
            checkpoint()
            if options.judge:
                processes.append(
                    subprocess.Popen(
                        [
                            sys.executable,
                            "manage.py",
                            "judge_worker",
                            "--worker-id=browser-acceptance",
                        ],
                        cwd=root,
                        env=env,
                        stdout=worker_log,
                        stderr=subprocess.STDOUT,
                    )
                )
            checkpoint(ready=True)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for _ in range(100):
                if any(process.poll() is not None for process in processes):
                    raise RuntimeError("Acceptance process exited; inspect test-results logs.")
                try:
                    with opener.open(env["BROWSER_URL"] + "/health/", timeout=1) as response:
                        health = json.load(response)
                    if not options.judge or health["evaluation"] == "available":
                        break
                except (urllib.error.URLError, TimeoutError):
                    pass
                time.sleep(0.2)
            else:
                raise RuntimeError("Application or real judge did not become ready.")
            if options.judge:
                if lesson:
                    run(
                        "tests/browser_lesson_path.py",
                        lesson,
                        "--temporary-site",
                        temporary,
                        *(["--extended"] if options.extend_lessons else []),
                        timeout=300,
                    )
                    return
                if options.project:
                    run(
                        "tests/browser_practice.py",
                        "--complete-project",
                        "--project-filter",
                        timeout=300,
                    )
                    return
                identity = json.loads(Path(env["JUDGE_RECEIPT"]).read_text())["identity"]
                if options.custom_cases:
                    if not identity.get("numpy"):
                        raise RuntimeError("Custom case acceptance requires NumPy.")
                    run("tests/browser_custom_cases.py", timeout=240)
                    return
                if options.numpy and not identity.get("numpy"):
                    raise RuntimeError(
                        "NumPy browser acceptance requires a verified numerical WASI bundle."
                    )
                if identity.get("numpy"):
                    run("tests/browser_numpy.py", "--temporary-site", temporary, timeout=300)
                if options.numpy:
                    return
            if options.gpu_results:
                run("tests/browser_gpu_results.py", timeout=300)
                return
            run("tests/browser_exercise_pack.py", timeout=120)
            run("tests/browser_guest_draft.py", timeout=240)
            run("tests/browser_editor.py", "--reviewed-catalog", timeout=300)
            run(
                "tests/browser_discovery.py",
                "--project-filter",
                "--prerequisites",
                *(["--gradient"] if options.interface else []),
                timeout=120,
            )
            if options.interface:
                run("tests/browser_projects_i18n.py", timeout=300)
                return
            run("tests/browser_smoke.py", timeout=300)
            begin_browser_cohort(run, env)
            credentials = bootstrap_moderator(run, env)
            try:
                run(
                    "tests/browser_community.py",
                    env=dict(browser_env, **credentials),
                    timeout=300,
                )
            finally:
                cleanup_moderator(run, env, credentials)
            run("tests/browser_i18n.py", "--complete-catalog", timeout=300)
            run("tests/browser_projects_i18n.py", timeout=300)
            if options.judge:
                run("tests/browser_practice.py", timeout=300)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.ci_diagnostics import run_browser_check

    run_browser_check(main)
