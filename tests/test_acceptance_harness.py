"""Harness control/fixture tests only: no browser, model or learner code executes."""

import builtins
import copy
import hashlib
import io
import json
import os
import runpy
import signal
import subprocess
import sys
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError

from scripts import advanced_browsers
from scripts.browser_acceptance import bootstrap_moderator, cleanup_moderator
from scripts.release_acceptance import browser_environment


@pytest.mark.parametrize("when", ["creating", "testing", "cleaning"])
def test_release_termination_unwinds_owned_resources_and_restores_handler(when):
    from scripts.release_acceptance import release_resources

    original = signal.getsignal(signal.SIGTERM)
    closed = []

    def finish(label):
        closed.append(label)
        if label == "vol":
            signal.raise_signal(signal.SIGTERM)

    with pytest.raises(SystemExit) as stopped, release_resources() as (stack, checkpoint):
        stack.callback(finish, "net")
        if when == "creating":
            signal.raise_signal(signal.SIGTERM)
        stack.callback(finish, "vol")
        checkpoint()
        stack.callback(finish, "worker")
        checkpoint(ready=True)
        if when == "testing":
            signal.raise_signal(signal.SIGTERM)
            pytest.fail("Termination did not interrupt the test")
    assert stopped.value.code == 143
    assert closed == (["vol", "net"] if when == "creating" else ["worker", "vol", "net"])
    assert signal.getsignal(signal.SIGTERM) == original


def test_release_cleanup_does_not_hide_diagnostics():
    from scripts.release_acceptance import release_resources

    original = signal.getsignal(signal.SIGTERM)
    with pytest.raises(RuntimeError, match="check failed"), release_resources() as (_, checkpoint):
        checkpoint(ready=True)
        raise RuntimeError("check failed")
    assert signal.getsignal(signal.SIGTERM) == original


def test_release_browser_environment_disables_inherited_model_and_tls_fixture():
    original = {
        "BROWSER_COACHING": "1",
        "BROWSER_COACHING_REAL": "1",
        "BROWSER_COACHING_OTHER": "unexpected",
        "BROWSER_TEST_SPKI": "old",
        "BROWSER_CA_FILE": "/old/ca.pem",
        "PLAYWRIGHT_BROWSERS_PATH": "/private/cache",
    }
    before = copy.deepcopy(original)
    result = browser_environment(original, "http://127.0.0.1:1234", {})
    assert original == before
    assert {key: value for key, value in result.items() if key.startswith("BROWSER_COACHING")} == {
        "BROWSER_COACHING": "0"
    }
    assert "BROWSER_TEST_SPKI" not in result and "BROWSER_CA_FILE" not in result
    assert result["BROWSER_JUDGE"] == "1" and result["BROWSER_URL"] == "http://127.0.0.1:1234"
    assert result["PLAYWRIGHT_BROWSERS_PATH"] == "/private/cache"


@pytest.mark.parametrize(
    "drafts,timing,retry,timeout",
    [
        (False, False, False, False),
        (True, False, False, False),
        (True, True, False, False),
        (True, True, True, False),
        (True, True, True, True),
    ],
)
def test_packaged_browser_uses_only_the_verified_editor_features(drafts, timing, retry, timeout):
    files = {"static/editor/manifest.json": "a" * 64, "templates/answer_feedback.html": "b" * 64}
    if drafts:
        files["core/drafts.py"] = "c" * 64
    if timing:
        files["tests/test_submission_timing.py"] = "d" * 64
    if retry:
        files["core/editor_submissions.py"] = "e" * 64
    if timeout:
        files["tests/browser_editor_timeout.py"] = "f" * 64
    inherited = {
        "BROWSER_EDITOR": "textarea",
        "BROWSER_DRAFT_CONFLICTS": "0" if drafts else "1",
        "BROWSER_SUBMISSION_TIMING": "0" if timing else "1",
        "BROWSER_EDITOR_RETRY": "0" if retry else "1",
        "BROWSER_EDITOR_TIMEOUT": "0" if timeout else "1",
    }
    result = browser_environment(inherited, "http://127.0.0.1:1234", files)
    assert result["BROWSER_EDITOR"] == "codemirror"
    assert result["BROWSER_ANSWER_FEEDBACK"] == "1"
    assert result["BROWSER_DRAFT_CONFLICTS"] == ("1" if drafts else "0")
    assert result["BROWSER_SUBMISSION_TIMING"] == ("1" if timing else "0")
    assert result["BROWSER_EDITOR_RETRY"] == ("1" if retry else "0")
    assert result["BROWSER_EDITOR_TIMEOUT"] == ("1" if timeout else "0")
    assert result["BROWSER_INLINE_RUN"] == "0"
    files["templates/run_feedback.html"] = "1" * 64
    result = browser_environment(result, "http://127.0.0.1:1234", files)
    assert result["BROWSER_INLINE_RUN"] == "1"
    old = browser_environment(result, "http://127.0.0.1:1234", {})
    assert old["BROWSER_EDITOR"] == "textarea"
    for key in (
        "BROWSER_ANSWER_FEEDBACK",
        "BROWSER_DRAFT_CONFLICTS",
        "BROWSER_SUBMISSION_TIMING",
        "BROWSER_EDITOR_RETRY",
        "BROWSER_EDITOR_TIMEOUT",
        "BROWSER_INLINE_RUN",
    ):
        assert old[key] == "0"


@pytest.mark.parametrize("practice", [False, True])
@pytest.mark.parametrize("guest", [False, True])
def test_release_readiness_checks_follow_each_template(practice, guest):
    files = {"templates/guest_draft.html": "d" * 64}
    if practice:
        files["templates/practice_results.html"] = "a" * 64
    if guest:
        files["templates/problem_readiness.html"] = "b" * 64
    inherited = {
        "BROWSER_PRACTICE_READINESS": "0" if practice else "1",
        "BROWSER_GUEST_READINESS": "0" if guest else "1",
    }
    result = browser_environment(inherited, "http://127.0.0.1:1234", files)
    assert result["BROWSER_PRACTICE_READINESS"] == ("1" if practice else "0")
    assert result["BROWSER_GUEST_READINESS"] == ("1" if guest else "0")


@pytest.mark.parametrize(
    "flag,template",
    [
        ("BROWSER_CONTINUE_DRAFT", "templates/continue_draft.html"),
        ("BROWSER_SOURCE_DIFF", "templates/source_diff.html"),
        ("BROWSER_REVIEW_STEPS", "templates/coaching/review_steps.html"),
        ("BROWSER_PRACTICE_CALENDAR", "templates/learning/activity.html"),
        ("BROWSER_PRACTICE_COVERAGE", "templates/learning/coverage.html"),
        ("BROWSER_SUBMISSION_FILTERS", "templates/submission_filters.html"),
        ("BROWSER_NOTEBOOK", "templates/learning/note_search.html"),
        ("BROWSER_INLINE_BOOKMARK", "templates/learning/bookmark_control.html"),
        ("BROWSER_PUBLIC_DISCUSSIONS", "templates/community/exercise_ref.html"),
        ("BROWSER_PLAN_PROGRESS", "templates/coaching/plan_progress.html"),
        ("BROWSER_MATRIX_FEEDBACK", "templates/answer_matrix.html"),
        ("BROWSER_CONCEPT_MAP", "templates/learning/concept_map.html"),
        ("BROWSER_EDITOR_FILES", "templates/editor_files.html"),
        ("BROWSER_LOCAL_CASES", "tests/test_practice_cases.py"),
    ],
)
def test_release_enables_private_editor_features_only_with_the_matching_template(flag, template):
    base = "http://127.0.0.1:1234"
    new = browser_environment({flag: "0"}, base, {template: "d" * 64})
    assert new[flag] == "1"
    old = browser_environment(new, base, {"templates/guest_draft.html": "a" * 64})
    assert old[flag] == "0"


def test_release_rendering_failure_invalidates_old_success_before_docker(tmp_path, monkeypatch):
    from scripts import release_acceptance

    artifacts = tmp_path / "test-results"
    artifacts.mkdir()
    reports = [artifacts / name for name in ("release-acceptance.json", "browser-preflight.json")]
    for path in reports:
        path.write_text('{"passed": true}')
    unrelated = artifacts / "previous-diagnostic.log"
    unrelated.write_text("preserve earlier evidence")

    def fail_rendering():
        raise RuntimeError("Synthetic renderer timeout")

    def forbidden(*args, **kwargs):
        pytest.fail("Browser failure must stop before archive work or Docker")

    monkeypatch.setattr(release_acceptance, "ROOT", tmp_path)
    monkeypatch.setattr(release_acceptance, "preflight", fail_rendering)
    monkeypatch.setattr(release_acceptance, "verify", forbidden)
    monkeypatch.setattr(release_acceptance, "docker", forbidden)
    monkeypatch.setattr(
        sys, "argv", ["release_acceptance", "--release", "unused", "--sha256", "0" * 64]
    )
    with pytest.raises(RuntimeError, match="Synthetic renderer timeout"):
        release_acceptance.main()
    assert not any(path.exists() for path in reports)
    assert unrelated.read_text() == "preserve earlier evidence"


@pytest.fixture
def trusted_owner(monkeypatch):
    """Execute only the harness's fixed Django fixture commands in the test DB."""
    calls = []

    def owner(*arguments, env):
        assert arguments[:3] == ("manage.py", "shell", "-c")
        calls.append((arguments, env.copy()))
        with monkeypatch.context() as scoped:
            for key, value in env.items():
                assert key.startswith("BROWSER_")
                scoped.setenv(key, value)
            call_command("shell", "-c", arguments[3], stdout=io.StringIO())
        return b""

    return owner, calls


@pytest.mark.django_db
def test_separate_browser_cohorts_keep_the_full_account_limit(
    trusted_owner, client, monkeypatch, user
):
    from core import limits
    from scripts.browser_acceptance import begin_browser_cohort

    # No username means only the shared address quota applies.
    now = limits.time.time()
    monkeypatch.setattr(limits, "time", SimpleNamespace(time=lambda: now))
    owner, calls = trusted_owner
    for cohort in range(2):
        if cohort:
            begin_browser_cohort(owner, {})
        for _ in range(30):
            assert client.post("/accounts/login/").status_code == 200
        refused = client.post("/accounts/login/")
        assert refused.status_code == 429 and refused["Retry-After"] == "900"
    assert len(calls) == 1
    user.refresh_from_db()


@pytest.mark.django_db
def test_reviewer_bootstrap_atomic_and_cleanup_idempotent(trusted_owner):
    owner, calls = trusted_owner
    credentials = bootstrap_moderator(owner, {})
    assert len(calls) == 1
    user = get_user_model().objects.get(username=credentials["BROWSER_MODERATOR_USERNAME"])
    assert user.check_password(credentials["BROWSER_MODERATOR_PASSWORD"])
    assert set(user.user_permissions.values_list("content_type__app_label", "codename")) == {
        ("community", "moderate_content")
    }
    assert credentials["BROWSER_MODERATOR_PASSWORD"] not in repr(calls[0][0])
    cleanup_moderator(owner, {}, credentials)
    assert not get_user_model().objects.filter(pk=user.pk).exists()
    cleanup_moderator(owner, {}, credentials)


@pytest.mark.django_db
def test_failed_reviewer_grant_rolls_back_account(trusted_owner, monkeypatch):
    owner, _ = trusted_owner
    count = get_user_model().objects.count()

    def fail(*args, **kwargs):
        assert args[0] == "community_moderator"
        raise CommandError("Synthetic grant failure")

    monkeypatch.setattr("django.core.management.call_command", fail)
    with pytest.raises(CommandError, match="Synthetic grant failure"):
        bootstrap_moderator(owner, {})
    assert get_user_model().objects.count() == count


@pytest.mark.django_db
@pytest.mark.parametrize("change", ["password", "privilege", "replacement"])
def test_reviewer_cleanup_preserves_account_without_exact_ownership(trusted_owner, change):
    owner, _ = trusted_owner
    credentials = bootstrap_moderator(owner, {})
    user = get_user_model().objects.get(username=credentials["BROWSER_MODERATOR_USERNAME"])
    if change == "replacement":
        user.delete()
        user = get_user_model().objects.create_user(
            username=credentials["BROWSER_MODERATOR_USERNAME"], password="another-owner-password"
        )
    elif change == "password":
        user.set_password("another-owner-password")
        user.save()
    else:
        user.is_staff = True
        user.save()
    with pytest.raises(CommandError, match="Synthetic reviewer ownership check failed"):
        cleanup_moderator(owner, {}, credentials)
    assert get_user_model().objects.filter(pk=user.pk).exists()


def test_reviewer_cleanup_refuses_nonfixture_before_owner_access():
    def forbidden(*args, **kwargs):
        raise AssertionError("Must not access owner process")

    with pytest.raises(ValueError):
        cleanup_moderator(
            forbidden,
            {},
            {
                "BROWSER_MODERATOR_USERNAME": "real-moderator",
                "BROWSER_MODERATOR_PASSWORD": "a" * 48,
            },
        )


@pytest.mark.parametrize("mode", ["429_then_finished", "never_finished", "revoked", "late_result"])
def test_specialist_poll_interval_retry_scope_and_deadline(monkeypatch, mode):
    original_import = builtins.__import__

    def without_browser_dependencies(name, *args, **kwargs):
        if name.split(".")[0] in {"playwright", "browser_community"}:
            raise ModuleNotFoundError("Optional browser dependencies are unavailable", name=name)
        return original_import(name, *args, **kwargs)

    # A standard import guard also rejects already cached optional modules, so
    # this remains a default-install regression even in a browser-enabled venv.
    monkeypatch.setattr(builtins, "__import__", without_browser_dependencies)
    with pytest.raises(ModuleNotFoundError, match="Optional browser dependencies"):
        __import__("playwright.sync_api")
    original_path = sys.path[:]
    try:
        sys.path.insert(0, str(Path(__file__).parent))
        module = runpy.run_path(str(Path(__file__).with_name("browser_specialists.py")))
    finally:
        sys.path[:] = original_path
    clock, calls, sleeps = [0.0], [], []

    def request(path, *, token):
        assert path == "/api/v1/submissions/fixture/" and token == "private-test-token"
        calls.append(clock[0])
        if mode == "revoked":
            raise module["PracticeError"]("Token is invalid, expired or revoked.")
        if mode == "late_result":
            clock[0] = 241
            return {"status": "finished"}
        if mode == "429_then_finished":
            if len(calls) == 1:
                raise module["PracticeError"](
                    "Rate or pending-submission limit reached. Retry later."
                )
            if len(calls) == 3:
                return {"status": "finished"}
        return {"status": "running"}

    def sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr("time.monotonic", lambda: clock[0])
    monkeypatch.setattr("time.sleep", sleep)
    wait = module["wait_finished"]
    api = SimpleNamespace(request=request)
    if mode == "429_then_finished":
        assert wait(api, "fixture", "private-test-token") == {"status": "finished"}
        assert calls == [0, 2, 4] and sleeps == [2, 2]
    elif mode == "revoked":
        with pytest.raises(module["PracticeError"], match="revoked"):
            wait(api, "fixture", "private-test-token")
        assert calls == [0] and sleeps == []
    else:
        with pytest.raises(AssertionError, match="did not finish"):
            wait(api, "fixture", "private-test-token")
        if mode == "never_finished":
            assert clock[0] == 240 and calls == list(range(0, 240, 2))
        else:
            assert calls == [0] and sleeps == []


@pytest.mark.parametrize(
    "failure",
    [None, "browser_blogs", "browser_specialists", "organization", "browser_problem_feedback"],
)
@pytest.mark.parametrize("include_api", [False, True])
def test_advanced_artifacts_failure_cleanup_and_import_path(
    monkeypatch, tmp_path, failure, include_api
):
    artifacts = tmp_path / "cohort"
    artifacts.mkdir()
    receipts = (
        "specialist-browser.json",
        "blogs-browser.json",
        "organizations-browser.json",
        "coaching-browser.json",
        "object-api-browser.json",
        "problem-feedback-browser.json",
    )
    for name in receipts:
        (artifacts / name).write_text('{"passed":true}')
    original_path = sys.path[:]
    commands, cleaned = [], []
    credentials = {
        "BROWSER_MODERATOR_USERNAME": "community-reviewer-" + "a" * 12,
        "BROWSER_MODERATOR_PASSWORD": "b" * 48,
    }

    def owner(*args, **kwargs):
        assert not any((artifacts / name).exists() for name in receipts)
        commands.append("owner")

    def child(arguments, **kwargs):
        script = Path(arguments[1]).stem
        assert kwargs["env"]["BROWSER_ARTIFACTS"] == str(artifacts.resolve())
        commands.append(script)
        if script == failure:
            raise subprocess.TimeoutExpired(arguments, 600)

    def organizations(*args):
        assert args[2] == artifacts
        sys.path.insert(0, "synthetic nested import path")
        if failure == "organization":
            raise RuntimeError("Synthetic organization failure")

    monkeypatch.setattr(advanced_browsers.subprocess, "run", child)
    monkeypatch.setattr(advanced_browsers, "bootstrap_moderator", lambda *args: credentials)
    monkeypatch.setattr(
        advanced_browsers, "cleanup_moderator", lambda *args: cleaned.append(args[2])
    )
    monkeypatch.setattr(
        advanced_browsers.runpy, "run_path", lambda *args: {"run_journey": organizations}
    )
    if failure:
        with pytest.raises((subprocess.TimeoutExpired, RuntimeError)):
            advanced_browsers.run_advanced_browsers(
                {"BROWSER_JUDGE": "1"},
                owner,
                artifacts,
                include_object_api=include_api,
                include_feedback=True,
            )
    else:
        result = advanced_browsers.run_advanced_browsers(
            {"BROWSER_JUDGE": "1"},
            owner,
            artifacts,
            include_object_api=include_api,
            include_feedback=True,
        )
        assert result["journeys"] == [
            "browser_specialists",
            "browser_blogs",
            "browser_problem_feedback",
            "browser_organizations",
            "browser_coaching",
        ] + (["browser_object_api"] if include_api else [])
    expected_cleanups = (
        0 if failure == "browser_specialists" else 1 if failure == "browser_blogs" else 2
    )
    assert cleaned == [credentials] * expected_cleanups
    assert sys.path == original_path


@pytest.mark.parametrize("ready", [False, True])
def test_model_lifetime_includes_startup_and_does_not_add_termination_grace(
    monkeypatch, tmp_path, ready
):
    # Fake only process/network/clock interfaces: this is no model-runtime evidence.
    artifact = tmp_path / "synthetic-artifact"
    artifact.write_bytes(b"not executable or a model")
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    state = tmp_path / "state"
    cpu = sorted(os.sched_getaffinity(0))[:2]
    assert len(cpu) == 2
    clock = [0.0]
    signals, waits, timeouts = [], [], []
    child = SimpleNamespace(pid=987654, alive=True)
    child.poll = lambda: None if child.alive else -signal.SIGKILL

    def wait(timeout):
        waits.append(timeout)
        if child.alive:
            raise subprocess.TimeoutExpired("synthetic model process", timeout)
        return -signal.SIGKILL

    child.wait = wait

    def killpg(pid, sig):
        assert pid == child.pid
        signals.append((clock[0], sig))
        if sig == signal.SIGKILL:
            child.alive = False

    class Socket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def bind(self, address):
            assert address == ("127.0.0.1", 0)

        def getsockname(self):
            return ("127.0.0.1", 12345)

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    def open_url(url, timeout):
        assert url == "http://127.0.0.1:12345/health"
        timeouts.append(timeout)
        assert 0 < timeout <= min(1, 30 - clock[0])
        if ready:
            return Response()
        clock[0] += timeout
        raise urllib.error.URLError("synthetic startup pending")

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "local_coaching_server.py",
            "--binary",
            str(artifact),
            "--binary-sha256",
            digest,
            "--model",
            str(artifact),
            "--model-sha256",
            digest,
            "--state",
            str(state),
            "--cpu",
            str(cpu[0]),
            "--cpu",
            str(cpu[1]),
            "--lifetime",
            "30",
        ],
    )
    monkeypatch.setattr("signal.signal", lambda *args: None)
    monkeypatch.setattr("socket.socket", Socket)
    monkeypatch.setattr("subprocess.Popen", lambda *args, **kwargs: child)
    monkeypatch.setattr("os.killpg", killpg)
    monkeypatch.setattr("time.monotonic", lambda: clock[0])
    monkeypatch.setattr("time.sleep", lambda seconds: clock.__setitem__(0, clock[0] + seconds))
    monkeypatch.setattr("urllib.request.build_opener", lambda *args: SimpleNamespace(open=open_url))
    script = Path(__file__).parents[1] / "scripts/local_coaching_server.py"
    if ready:
        runpy.run_path(str(script), run_name="__main__")
    else:
        with pytest.raises(RuntimeError, match="startup deadline"):
            runpy.run_path(str(script), run_name="__main__")
    assert clock[0] == 30
    assert signals == [(30, signal.SIGTERM), (30, signal.SIGKILL)]
    assert waits == [0, 3]
    assert not (state / "runtime-connection.json").exists()
    assert not list(state.glob("px-ai-private-*"))
    cleanup = json.loads((state / "runtime-cleanup.json").read_text())
    assert cleanup["process_terminal"] and cleanup["private_connection_removed"]
