import hashlib
import io
import json
import uuid
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from core.models import Draft, ProblemVersion, QueueLock, Submission, WorkerHealth
from core.queue import (
    AdmissionError,
    admission_state,
    available,
    begin_execution,
    claim,
    configured_fingerprint,
    enqueue,
    finish,
    pause_admission,
    resume_admission,
    worker_available,
)


@pytest.fixture
def ready(catalog, settings):
    settings.JUDGE_ENABLED = True
    return WorkerHealth.objects.create(
        id="admission-test",
        ready=True,
        checked_at=timezone.now(),
        fingerprint=configured_fingerprint(),
    )


@pytest.mark.parametrize("mode", ["run", "submit"])
def test_multiline_editor_limit_applies_to_the_saved_and_queued_text(
    ready, logged_client, user, mode
):
    route = "/problems/sum-positive/"
    version = ProblemVersion.objects.get(problem_id="sum-positive")
    prefix = "def solve(values):\n    return sum(values)\n# 保留空格  \n#"
    source = prefix.ljust(20000, "🧮")
    form = {
        "version": version.pk,
        "mode": mode,
        "source_line_endings": "lf",
        "source": source.replace("\n", "\r\n"),
    }
    response = logged_client.post(route + "draft/", form, HTTP_ACCEPT="application/json")
    assert response.status_code == 200
    assert Draft.objects.get(user=user, version=version).source == source
    response = logged_client.post(route + "submit/", form, HTTP_ACCEPT="application/json")
    assert response.status_code == 202
    job = Submission.objects.get(pk=response.json()["id"])
    assert job.source == source and job.mode == mode
    assert job.source_digest == hashlib.sha256(source.encode()).hexdigest()
    page = logged_client.get(route).content
    assert b'name="source_line_endings" value="lf"' in page
    assert b'enctype="multipart/form-data"' in page
    textarea = page.split(b'<textarea id="source"', 1)[1].split(b">", 1)[0]
    assert b"maxlength=" not in textarea

    form["source"] += "x"
    for action in ("draft/", "submit/"):
        response = logged_client.post(route + action, form, HTTP_ACCEPT="text/html")
        assert response.status_code == 400 and response.context["source"] == source + "x"
        assert response.context["source_error"]
        response = logged_client.post(route + action, form, HTTP_ACCEPT="application/json")
        assert response.status_code == 400 and response.json()["error"]
    assert Draft.objects.get(user=user, version=version).source == source
    assert Submission.objects.filter(user=user).count() == 1


def test_unmarked_submission_preserves_the_supplied_line_endings(ready, logged_client, user):
    version = ProblemVersion.objects.get(problem_id="sum-positive")
    source = "# first\r\n# second\n# third\r"
    data = {"version": version.pk, "source": source, "mode": "submit"}
    response = logged_client.post(
        "/problems/sum-positive/submit/", data, HTTP_ACCEPT="application/json"
    )
    assert response.status_code == 202
    assert Submission.objects.get(pk=response.json()["id"]).source == source
    assert Draft.objects.get(user=user, version=version).source == source


def test_pause_keeps_existing_work_and_resume_requires_owner(ready, user):
    version = ProblemVersion.objects.first()
    job = enqueue(user, version, "source", "submit")
    token = uuid.uuid4()
    pause_admission(token)
    paused_at = QueueLock.objects.get(pk=1).paused_at
    pause_admission(token)  # Safe retry does not replace the original pause time.
    assert QueueLock.objects.get(pk=1).paused_at == paused_at
    assert not available()
    with pytest.raises(AdmissionError):
        enqueue(user, version, "other source", "run")
    with pytest.raises(AdmissionError, match="Another deployment"):
        pause_admission(uuid.uuid4())
    with pytest.raises(AdmissionError, match="owning deployment"):
        resume_admission(uuid.uuid4())
    assert claim().pk == job.pk  # Pausing admission does not interrupt queued work.
    assert Submission.objects.count() == 1
    resume_admission(token)
    assert available()
    assert enqueue(user, version, "after resume", "run").evaluation_fingerprint == ready.fingerprint


def test_future_cpu_heartbeat_cannot_open_http_or_resume_a_paused_queue(ready, logged_client):
    version = ProblemVersion.objects.get(problem_id="sum-positive")
    WorkerHealth.objects.filter(pk=ready.pk).update(checked_at=timezone.now() + timedelta(hours=1))
    health = logged_client.get("/health/").json()
    submit = logged_client.post(
        "/problems/sum-positive/submit/",
        {"source": "private unexecuted draft", "version": version.pk, "mode": "submit"},
        HTTP_ACCEPT="application/json",
    )
    assert (
        health["status"],
        health["evaluation"],
        submit.status_code,
        Submission.objects.count(),
    ) == (
        "ok",
        "unavailable",
        503,
        0,
    )
    token = uuid.uuid4()
    pause_admission(token)
    with pytest.raises(AdmissionError):
        resume_admission(token)
    assert QueueLock.objects.get(pk=1).pause_token == token
    WorkerHealth.objects.filter(pk=ready.pk).update(checked_at=timezone.now())
    resume_admission(token)
    assert logged_client.get("/health/").json()["evaluation"] == "available"


def test_cpu_and_numpy_admission_preserve_existing_candidate_clock_tolerance(ready, monkeypatch):
    now = ready.checked_at
    monkeypatch.setattr(timezone, "now", lambda: now)
    worker = WorkerHealth.objects.filter(pk=ready.pk)
    for seconds, fresh in ((-31, False), (-30, True), (5, True), (6, False)):
        worker.update(checked_at=now + timedelta(seconds=seconds), numpy_ready=True)
        assert worker_available() is fresh
        assert worker_available(numpy_required=True) is fresh
    worker.update(checked_at=now, numpy_ready=False)
    assert worker_available() and not worker_available(numpy_required=True)


@pytest.mark.parametrize(
    "problem",
    ["js-run-length", "sensor-analysis-report", "train-linear-model", "weighted-line-fit"],
)
def test_gvisor_does_not_advertise_or_admit_unsupported_languages(
    ready, settings, user, client, problem
):
    settings.JUDGE_BACKEND = "gvisor"
    ready.fingerprint = configured_fingerprint()
    ready.save()
    version = ProblemVersion.objects.get(problem_id=problem)
    assert available() and not available(version)
    assert not client.get(f"/problems/{problem}/").context["judge_available"]
    with pytest.raises(AdmissionError):
        enqueue(user, version, version.data["reference"], "submit")
    assert not Submission.objects.exists()


@pytest.mark.parametrize("failure", ["stale", "wrong_policy", "unready", "disabled"])
def test_resume_fails_closed_without_ready_matching_worker(ready, settings, failure):
    token = uuid.uuid4()
    pause_admission(token)
    if failure == "stale":
        ready.checked_at = timezone.now() - timedelta(minutes=1)
    elif failure == "wrong_policy":
        ready.fingerprint = "f" * 64
    elif failure == "unready":
        ready.ready = False
    else:
        settings.JUDGE_ENABLED = False
    ready.save()
    with pytest.raises(AdmissionError, match="fresh matching worker"):
        resume_admission(token)
    assert QueueLock.objects.get(pk=1).pause_token == token


def test_policy_fence_skips_legacy_and_other_policy_jobs(ready, user):
    version = ProblemVersion.objects.first()
    jobs = [
        Submission.objects.create(
            user=user,
            version=version,
            source="source",
            source_digest="a" * 64,
            mode="submit",
            evaluation_fingerprint=fingerprint,
        )
        for fingerprint in ["", "e" * 64, ready.fingerprint]
    ]
    assert claim().pk == jobs[2].pk
    assert claim() is None
    assert claim("e" * 64).pk == jobs[1].pk
    jobs[0].refresh_from_db()
    assert jobs[0].status == "queued"
    token = uuid.uuid4()
    pause_admission(token)
    with pytest.raises(AdmissionError, match="another evaluation policy"):
        resume_admission(token)
    state = admission_state()
    assert state["incompatible_pending"] == 2
    assert state["queued"] == 1 and state["running"] == 2


def test_drain_timeout_preserves_pause_and_jobs(ready, user):
    job = enqueue(user, ProblemVersion.objects.first(), "private source", "submit")
    token = uuid.uuid4()
    output = io.StringIO()
    with pytest.raises(CommandError, match="remains paused"):
        call_command("judge_admission", "drain", token=token, timeout=0, stdout=output)
    state = json.loads(output.getvalue())
    assert state["admission"] == "paused" and state["queued"] == 1
    assert "private source" not in output.getvalue()
    assert QueueLock.objects.get(pk=1).pause_token == token
    job.refresh_from_db()
    assert job.status == "queued" and job.verdict == ""
    claimed = claim()
    assert begin_execution(claimed)
    finish(claimed, {"verdict": "wrong_answer"}, {})
    output = io.StringIO()
    call_command("judge_admission", "drain", token=token, timeout=0, stdout=output)
    assert json.loads(output.getvalue())["running"] == 0
    assert not available()
    call_command("judge_admission", "resume", token=token, stdout=io.StringIO())
    assert available()


def test_interrupted_drain_does_not_reopen_or_cancel(ready, user, monkeypatch):
    from core.management.commands import judge_admission

    enqueue(user, ProblemVersion.objects.first(), "source", "submit")
    token = uuid.uuid4()

    def interrupt(_):
        raise KeyboardInterrupt

    monkeypatch.setattr(judge_admission.time, "sleep", interrupt)
    with pytest.raises(KeyboardInterrupt):
        call_command("judge_admission", "drain", token=token)
    assert QueueLock.objects.get(pk=1).pause_token == token
    assert Submission.objects.get().status == "queued"


def test_paused_state_keeps_reading_and_private_drafts(ready, user, logged_client):
    version = ProblemVersion.objects.get(problem_id="sum-positive")
    pause_admission(uuid.uuid4())
    assert logged_client.get("/health/").json()["evaluation"] == "unavailable"
    assert logged_client.get("/learn/").status_code == 200
    assert logged_client.get("/problems/sum-positive/").status_code == 200
    response = logged_client.post(
        "/problems/sum-positive/draft/", {"source": "private draft", "version": version.pk}
    )
    assert response.status_code == 302
    assert "private draft" in logged_client.get("/problems/sum-positive/").content.decode()
    response = logged_client.post(
        "/problems/sum-positive/submit/",
        {"source": "source", "version": version.pk, "mode": "submit"},
        HTTP_ACCEPT="application/json",
    )
    assert response.status_code == 503
    assert not Submission.objects.exists()


def test_admission_command_validates_operator_arguments(ready):
    for action in ["pause", "resume", "drain"]:
        with pytest.raises(CommandError, match="require --token"):
            call_command("judge_admission", action)
    for timeout in [-1, 3601, float("nan"), float("inf")]:
        with pytest.raises(CommandError, match="timeout"):
            call_command("judge_admission", "drain", token=uuid.uuid4(), timeout=timeout)
    assert not QueueLock.objects.filter(pause_token__isnull=False).exists()
