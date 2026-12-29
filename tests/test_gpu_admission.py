"""Web/queue boundaries with synthetic GPU identities, never a GPU workload."""

import hashlib
import io
import json
import uuid
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from core import queue
from core.models import Draft, GPUDevice, QueueLock, Submission, WorkerHealth
from core.queue import configured_fingerprint
from core.resources import GPU_BUDGET_POLICY, usage
from judge import gpu_policy
from judge.gpu_contract import SOURCE_BYTES
from judge.gpu_execution_contract import canonical_digest
from practice_api.models import SubmissionRequest
from practice_api.services import issue_token
from tests.gpu_evidence_fixtures import environment_fixture, job_fixture, version_fixture

pytestmark = pytest.mark.django_db


@pytest.fixture
def version():
    return version_fixture()


@pytest.fixture
def cpu_ready(settings):
    settings.JUDGE_ENABLED = True
    settings.JUDGE_BACKEND = "wasi"
    WorkerHealth.objects.create(
        id="gpu-admission-cpu",
        ready=True,
        checked_at=timezone.now(),
        fingerprint=configured_fingerprint(),
    )


def make_device(*, number=1):
    environment = environment_fixture()
    if number != 1:
        environment["target"]["uuid"] = "GPU-" + str(uuid.UUID(int=number))
        environment["target"]["index"] = number
    return GPUDevice.objects.create(
        id=environment["target"]["uuid"],
        worker_id=f"synthetic-admission-{number}",
        owner_token=uuid.uuid4(),
        fingerprint=canonical_digest(environment),
        environment=environment,
        state="ready",
        checked_at=timezone.now(),
    )


@pytest.fixture
def gpu_ready(settings):
    device = make_device()
    settings.JUDGE_ENABLED = True
    settings.JUDGE_BACKEND = "wasi"
    settings.JUDGE_GPU_DEVICES = (device.pk,)
    return device


def test_historical_timing_profile_cannot_open_current_admission(
    gpu_ready, user, version, monkeypatch
):
    old = {**gpu_policy.SESSION_V1, "id": "previous-timing-profile"}
    monkeypatch.setitem(gpu_policy.PROFILES, old["id"], old)
    gpu_ready.environment.update(session_profile=old, profile_digest=gpu_policy.profile_digest(old))
    gpu_ready.fingerprint = canonical_digest(gpu_ready.environment)
    gpu_ready.save()
    assert not queue.available(version)
    with pytest.raises(queue.AdmissionError) as error:
        queue.enqueue(user, version, "not executed", "submit")
    assert error.value.status == 503
    assert not Submission.objects.exists()


def occupy(device, user, version):
    job = job_fixture(user, version)
    job.status = "running"
    job.finished_at = None
    job.lease_until = timezone.now() + timedelta(seconds=180)
    job.evaluation_fingerprint = device.fingerprint
    job.save()
    device.job_id = job.pk
    device.reservation_token = job.lease_token
    device.state = "reserved"
    device.save()
    return job


def test_gpu_admission_is_independent_of_cpu_health_and_budget(gpu_ready, user, version, settings):
    settings.JUDGE_DAILY_CPU_UNITS = 1
    assert not queue.worker_available() and not queue.available()
    assert queue.supports(version) and queue.available(version)
    job = queue.enqueue(user, version, "synthetic never executed", "submit")
    assert job.evaluation_fingerprint == gpu_ready.fingerprint
    assert job.budget_policy == GPU_BUDGET_POLICY and job.budget_units == 180
    assert usage(user)["reserved"] == 0
    assert usage(user, policy=GPU_BUDGET_POLICY)["reserved"] == 180
    assert queue.claim(gpu_ready.fingerprint) is None
    assert job.status == "queued"


@pytest.mark.parametrize(
    "damage",
    [
        "disabled",
        "allowlist",
        "missing_environment",
        "old_execution",
        "wrong_target",
        "extra_field",
        "profile",
        "fingerprint",
        "stale",
        "future",
        "quarantined",
        "language",
    ],
)
def test_ineligible_device_cannot_admit_work(gpu_ready, version, user, settings, damage):
    if damage == "disabled":
        settings.JUDGE_ENABLED = False
    elif damage == "allowlist":
        settings.JUDGE_GPU_DEVICES = ()
    elif damage == "missing_environment":
        gpu_ready.environment = {}
    elif damage == "old_execution":
        gpu_ready.environment["execution_digest"] = "1" * 64
    elif damage == "wrong_target":
        gpu_ready.environment["target"]["uuid"] = "GPU-" + str(uuid.UUID(int=999))
    elif damage == "extra_field":
        gpu_ready.environment["language"] = "cuda"
    elif damage == "profile":
        gpu_ready.environment["session_profile"]["sample_batches"] = 1
    elif damage == "stale":
        gpu_ready.checked_at = timezone.now() - timedelta(seconds=31)
    elif damage == "future":
        gpu_ready.checked_at = timezone.now() + timedelta(seconds=31)
    elif damage == "quarantined":
        gpu_ready.state = "quarantined"
    elif damage == "language":
        version.data["language"] = "python"
        version.save()
    gpu_ready.fingerprint = (
        "2" * 64 if damage == "fingerprint" else canonical_digest(gpu_ready.environment)
    )
    gpu_ready.save()
    assert not queue.available(version)
    with pytest.raises(queue.AdmissionError) as error:
        queue.enqueue(user, version, "not executed", "submit")
    assert error.value.status == 503
    assert not Submission.objects.exists()


def test_pool_uses_least_pending_exact_device_and_never_retargets_existing_job(
    gpu_ready,
    version,
    user,
    settings,
):
    second = make_device(number=2)
    settings.JUDGE_GPU_DEVICES = (gpu_ready.pk, second.pk)
    first_job = queue.enqueue(user, version, "first", "submit")
    second_job = queue.enqueue(user, version, "second", "run")
    assert {first_job.evaluation_fingerprint, second_job.evaluation_fingerprint} == {
        gpu_ready.fingerprint,
        second.fingerprint,
    }
    GPUDevice.objects.filter(fingerprint=first_job.evaluation_fingerprint).update(
        state="quarantined"
    )
    first_job.refresh_from_db()
    assert first_job.evaluation_fingerprint != second_job.evaluation_fingerprint


def test_gpu_quota_and_global_pending_limit_apply(gpu_ready, version, user, settings):
    settings.JUDGE_DAILY_GPU_SECONDS = 180
    queue.enqueue(user, version, "first", "submit")
    with pytest.raises(queue.AdmissionError, match="GPU") as error:
        queue.enqueue(user, version, "second", "run")
    assert error.value.status == 429
    assert Submission.objects.count() == 1
    settings.JUDGE_DAILY_GPU_SECONDS = 1800
    settings.JUDGE_MAX_PENDING = 1
    with pytest.raises(queue.AdmissionError) as error:
        queue.enqueue(user, version, "pending limit", "run")
    assert error.value.status == 429


@pytest.mark.parametrize(
    "damage", [None, "lease", "identity", "deleted", "finished", "units", "policy"]
)
def test_reserved_device_requires_live_exact_task(gpu_ready, version, user, damage):
    job = occupy(gpu_ready, user, version)
    if damage == "lease":
        job.lease_until = timezone.now() - timedelta(seconds=1)
    elif damage == "identity":
        job.lease_token = uuid.uuid4()
    elif damage == "finished":
        job.status = "finished"
    elif damage == "units":
        job.budget_units = 1
    elif damage == "policy":
        job.budget_policy = "cpu-invocations-v1"
    job.save()
    if damage == "deleted":
        job.delete()
    assert queue.available(version) is (damage is None)


def test_pause_and_resume_classify_both_pools_and_retain_physical_slots(
    cpu_ready,
    gpu_ready,
    user,
    version,
):
    job = queue.enqueue(user, version, "synthetic", "submit")
    token = uuid.uuid4()
    queue.pause_admission(token)
    assert not queue.available(version)
    state = queue.admission_state()
    assert state["queued"] == 1 and state["incompatible_pending"] == 0
    assert state["worker_available"] and state["gpu_worker_available"]
    queue.resume_admission(token)
    assert queue.available(version)
    queue.pause_admission(token)
    job.delete()
    orphan = occupy(gpu_ready, user, version)
    orphan.delete()
    with pytest.raises(queue.AdmissionError, match="GPU worker"):
        queue.resume_admission(token)
    assert queue.admission_state()["incompatible_gpu_reservations"] == 1
    assert QueueLock.objects.get(pk=1).pause_token == token


def test_removing_pool_configuration_cannot_hide_a_physical_reservation(
    cpu_ready,
    gpu_ready,
    user,
    version,
    settings,
):
    occupy(gpu_ready, user, version).delete()
    settings.JUDGE_GPU_DEVICES = ()
    token = uuid.uuid4()
    queue.pause_admission(token)
    with pytest.raises(queue.AdmissionError, match="Unrecovered GPU"):
        queue.resume_admission(token)
    assert queue.admission_state()["gpu_reserved"] == 1


def test_http_gpu_submission_and_idempotency_keep_private_budget(
    gpu_ready,
    version,
    user,
    logged_client,
    other_user,
):
    _, raw = issue_token(user, "gpu admission", 1, can_submit=True, can_read_results=True)
    headers = {"HTTP_AUTHORIZATION": "Bearer " + raw, "HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}
    payload = {"version_id": version.pk, "mode": "submit", "source": "private synthetic source"}
    url = f"/api/v1/problems/{version.problem_id}/submissions/"
    first = logged_client.post(url, payload, content_type="application/json", **headers)
    assert first.status_code == 202
    gpu_ready.state = "quarantined"
    gpu_ready.save()
    repeat = logged_client.post(url, payload, content_type="application/json", **headers)
    assert repeat.status_code == 202 and not repeat.json()["created"]
    assert repeat.json()["id"] == first.json()["id"]
    assert usage(user, policy=GPU_BUDGET_POLICY)["reserved"] == 180
    page = logged_client.get(f"/problems/{version.problem_id}/")
    assert page.status_code == 200 and "GPU 整卡时段" in page.content.decode()
    assert "CPU 练习额度" not in page.content.decode()
    assert not page.context["judge_available"]
    logged_client.force_login(other_user)
    assert logged_client.get(f"/submissions/{first.json()['id']}/").status_code == 404


def test_editor_retry_recovers_the_same_gpu_reservation(gpu_ready, version, user, logged_client):
    url = f"/problems/{version.problem_id}/"
    logged_client.cookies["django_language"] = "en"
    fields = logged_client.get(url).context
    payload = {
        "version": version.pk,
        "mode": "submit",
        "source": "// synthetic",
        "submission_key": str(fields["submission_key"]),
        "draft_revision": fields["draft_revision"],
    }
    first = logged_client.post(url + "submit/", payload, HTTP_ACCEPT="application/json")
    assert first.status_code == 202
    gpu_ready.state = "quarantined"
    gpu_ready.save()
    retry = logged_client.post(url + "submit/", payload, HTTP_ACCEPT="application/json")
    assert retry.status_code == 200 and retry.json()["id"] == first.json()["id"]
    budget = usage(user, policy=GPU_BUDGET_POLICY)
    assert budget["reserved"] == 180 and usage(user)["reserved"] == 0
    labels = retry.json()["editor_budget"]
    assert labels["gpu"] and "GPU device-slot budget" in labels["summary"]
    assert f"{budget['remaining']} / {budget['limit']}" in labels["details"]
    assert labels == logged_client.get(url).context["editor_budget"]
    assert Submission.objects.count() == SubmissionRequest.objects.count() == 1


def test_web_submission_uses_gpu_gate_and_requires_csrf(gpu_ready, version, user, logged_client):
    from django.test import Client

    url = f"/problems/{version.problem_id}/submit/"
    payload = {"version": version.pk, "mode": "run", "source": "synthetic"}
    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.force_login(user)
    assert csrf_client.post(url, payload).status_code == 403
    assert logged_client.post(url, payload).status_code == 302
    job = Submission.objects.get()
    assert job.budget_policy == GPU_BUDGET_POLICY and job.budget_units == 90


@pytest.fixture
def cuda_source_at_limit():
    prefix = "// 中文注释\n// "
    return prefix + "x" * (SOURCE_BYTES - len(prefix.encode()) - 1) + "\n"


@pytest.mark.parametrize("mode,accept", [("run", "application/json"), ("submit", "text/html")])
def test_editor_rejects_over_byte_limit_without_changing_draft_or_budget(
    gpu_ready, version, user, logged_client, cuda_source_at_limit, mode, accept
):
    route = f"/problems/{version.problem_id}/"
    draft = Draft.objects.create(user=user, version=version, source="// saved earlier")
    source = cuda_source_at_limit + "x"
    assert len(source) < SOURCE_BYTES and len(source.encode()) == SOURCE_BYTES + 1
    form = {"version": version.pk, "mode": mode, "source_line_endings": "lf"}
    form["source"] = source.replace("\n", "\r\n")
    response = logged_client.post(
        route + "submit/", form, HTTP_ACCEPT=accept, HTTP_ACCEPT_LANGUAGE="en"
    )
    assert response.status_code == 400
    if accept == "text/html":
        assert response.context["source"] == source
        assert "up to 20000 bytes" in response.context["source_error"]
        assert response.context["source_error"].encode() in response.content
    else:
        assert "UTF-8" in response.json()["error"]
    draft.refresh_from_db()
    assert draft.source == "// saved earlier"
    assert (
        not Submission.objects.exists() and usage(user, policy=GPU_BUDGET_POLICY)["reserved"] == 0
    )
    assert logged_client.post(route + "draft/", form).status_code == 302
    draft.refresh_from_db()
    assert draft.source == source
    form["source"] = cuda_source_at_limit.replace("\n", "\r\n")
    accepted = logged_client.post(route + "submit/", form, HTTP_ACCEPT="application/json")
    assert accepted.status_code == 202
    job = Submission.objects.get(pk=accepted.json()["id"])
    assert job.source == cuda_source_at_limit and job.mode == mode
    assert usage(user, policy=GPU_BUDGET_POLICY)["reserved"] == job.budget_units


def test_api_rejects_oversize_cuda_before_reserving_key_or_card_time(
    gpu_ready, version, user, client, cuda_source_at_limit
):
    _, raw = issue_token(user, "source check", 1, can_submit=True, can_read_results=False)
    url = f"/api/v1/problems/{version.problem_id}/submissions/"
    headers = {"HTTP_AUTHORIZATION": "Bearer " + raw, "HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}
    data = {"version_id": version.pk, "source": cuda_source_at_limit + "x", "mode": "submit"}
    response = client.post(url, data, content_type="application/json", **headers)
    assert response.status_code == 400 and "UTF-8" in response.json()["error"]
    assert not Submission.objects.exists() and not SubmissionRequest.objects.exists()
    assert usage(user, policy=GPU_BUDGET_POLICY)["reserved"] == 0
    data["source"] = cuda_source_at_limit
    first = client.post(url, data, content_type="application/json", **headers)
    repeat = client.post(url, data, content_type="application/json", **headers)
    assert first.status_code == repeat.status_code == 202
    assert first.json()["id"] == repeat.json()["id"] and not repeat.json()["created"]
    assert Submission.objects.get().source == data["source"]
    assert (
        SubmissionRequest.objects.count() == 1
        and usage(user, policy=GPU_BUDGET_POLICY)["reserved"] == 180
    )


def test_historical_api_key_returns_original_cuda_record_above_byte_limit(
    version, user, client, cuda_source_at_limit
):
    source = cuda_source_at_limit + "x"
    job = job_fixture(user, version, mode="run", verdict="internal_error", source=source)
    key = uuid.uuid4()
    old_payload = json.dumps(
        [version.problem_id, version.pk, source, "run"], ensure_ascii=False, separators=(",", ":")
    )
    SubmissionRequest.objects.create(
        user=user,
        key=key,
        submission=job,
        request_digest=hashlib.sha256(old_payload.encode()).hexdigest(),
    )
    _, raw = issue_token(user, "existing request", 1, can_submit=True, can_read_results=False)
    budget = usage(user, policy=GPU_BUDGET_POLICY)
    response = client.post(
        f"/api/v1/problems/{version.problem_id}/submissions/",
        {"version_id": version.pk, "mode": "run", "source": source},
        content_type="application/json",
        HTTP_AUTHORIZATION="Bearer " + raw,
        HTTP_IDEMPOTENCY_KEY=str(key),
    )
    assert response.status_code == 202 and not response.json()["created"]
    assert response.json()["id"] == str(job.pk) and Submission.objects.count() == 1
    assert usage(user, policy=GPU_BUDGET_POLICY) == budget


def test_gpu_problem_describes_float_arrays_without_function_return_contract(
    version, logged_client
):
    response = logged_client.get(f"/problems/{version.problem_id}/")
    body = response.content.decode()
    assert "数值结果按绝对容差" in body
    assert "输入数组与形状" in body and "预期输出数组" in body
    assert "返回值的类型、结构和内容必须严格一致" not in body
    assert "使用 return 返回结果" not in body


def test_health_does_not_report_gpu_as_cpu(gpu_ready, client):
    health = client.get("/health/").json()
    assert health["evaluation"] == "unavailable" and health["gpu_evaluation"] == "available"


@pytest.mark.parametrize("reason", ["offline", "budget"])
def test_rejected_browser_submission_keeps_cuda_input_private_and_unsaved(
    gpu_ready, version, user, logged_client, settings, reason
):
    path = f"/problems/{version.problem_id}/"
    draft = Draft.objects.create(user=user, version=version, source="// earlier draft")
    assert logged_client.get(path).context["judge_available"]
    if reason == "offline":
        GPUDevice.objects.filter(pk=gpu_ready.pk).update(state="quarantined", checked_at=None)
        expected, message = 503, "temporarily unavailable"
    else:
        settings.JUDGE_DAILY_GPU_SECONDS = 1
        expected, message = 429, "budget is exhausted"
    source = "\n// 中文 🧮 </textarea><script>test</script>  \n"
    data = {
        "version": version.pk,
        "mode": "submit",
        "source": source.replace("\n", "\r\n"),
        "source_line_endings": "lf",
    }
    for accept in ("application/json", "text/html"):
        response = logged_client.post(
            path + "submit/", data, HTTP_ACCEPT=accept, HTTP_ACCEPT_LANGUAGE="en"
        )
        assert response.status_code == expected and response["Cache-Control"] == "no-store"
        assert b"<script>test</script>" not in response.content
        if accept == "application/json":
            error = response.json()["error"]
            assert message in error and response.json() == {"error": error}
        else:
            assert response.headers["Content-Type"].startswith("text/html")
            assert response.context["source"] == source
            assert message in response.context["source_error"]
            assert response.context["judge_available"] == (reason == "budget")
            assert b"&lt;/textarea&gt;&lt;script&gt;" in response.content
    draft.refresh_from_db()
    assert draft.source == "// earlier draft"
    assert not Submission.objects.exists()
    assert usage(user, policy=GPU_BUDGET_POLICY)["reserved"] == 0


def test_problem_readiness_follows_public_version_device_and_pause(
    gpu_ready, version, client, settings
):
    path = f"/problems/{version.problem_id}/readiness/"

    def check(ready, message):
        response = client.get(path, HTTP_ACCEPT_LANGUAGE="en")
        assert response.status_code == 200 and "no-store" in response.headers["Cache-Control"]
        assert response.json() == {"version_id": version.pk, "available": ready, "message": message}

    check(True, "Evaluation is ready.")
    queue.pause_admission(uuid.uuid4())
    check(False, "CUDA evaluation is temporarily unavailable.")
    assert client.get(f"/problems/{version.problem_id}/").context["judge_available"] is False
    settings.JUDGE_GPU_DEVICES = ()
    check(False, "CUDA evaluation is not enabled on this site.")
    assert client.post(path).status_code == 405
    version.problem.published = False
    version.problem.save(update_fields=["published"])
    assert client.get(path).status_code == 404 and not Submission.objects.exists()


@pytest.mark.parametrize("error", [FileNotFoundError, PermissionError])
def test_unavailable_packaged_policy_closes_gpu_without_breaking_cpu(
    cpu_ready,
    gpu_ready,
    client,
    version,
    monkeypatch,
    error,
):
    def unavailable():
        raise error("Synthetic inaccessible policy source")

    monkeypatch.setattr("core.gpu_admission.execution_digest", unavailable)
    assert not queue.available(version)
    response = client.get("/health/")
    assert response.status_code == 200
    assert response.json()["evaluation"] == "available"
    assert response.json()["gpu_evaluation"] == "unavailable"


def test_result_api_reports_both_independent_budgets(user, client, version):
    job = job_fixture(user, version)
    _, raw = issue_token(user, "synthetic gpu budget", 1, can_submit=False, can_read_results=True)
    response = client.get(f"/api/v1/submissions/{job.pk}/", HTTP_AUTHORIZATION="Bearer " + raw)
    assert response.status_code == 200
    data = response.json()
    assert data["gpu_budget"]["policy"] == GPU_BUDGET_POLICY
    assert data["gpu_budget"]["consumed"] == 180
    assert data["cpu_budget"]["consumed"] == 0


def test_drain_waits_for_physical_slot_after_finished_or_deleted_task(cpu_ready, user, version):
    job = job_fixture(user, version)
    environment = environment_fixture()
    GPUDevice.objects.create(
        id=environment["target"]["uuid"],
        worker_id="synthetic-held-slot",
        owner_token=uuid.uuid4(),
        fingerprint=job.evaluation_fingerprint,
        state="quarantined",
        job_id=job.pk,
        reservation_token=job.lease_token,
    )
    job.delete()
    output = io.StringIO()
    with pytest.raises(CommandError, match="Drain timed out"):
        call_command("judge_admission", "drain", token=uuid.uuid4(), timeout=0, stdout=output)
    assert json.loads(output.getvalue())["gpu_reserved"] == 1
