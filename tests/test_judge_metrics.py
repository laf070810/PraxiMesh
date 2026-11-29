import io
import json
import uuid
from datetime import timedelta

from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from core.models import GPUDevice, Problem, QueueLock, Submission, WorkerHealth
from core.resources import BUDGET_POLICY, GPU_BUDGET_POLICY, reservation_units


def read_metrics():
    output = io.StringIO()
    call_command("judge_metrics", stdout=output)
    return json.loads(output.getvalue())


def test_empty_metrics_do_not_initialize_or_publish_health(db):
    report = read_metrics()
    assert report["paused"] is False and not QueueLock.objects.exists()
    for lane in ("cpu", "gpu", "unclassified"):
        assert report["queues"][lane] == {
            "queued": 0,
            "running": 0,
            "oldest_queued_seconds": None,
            "finished": 0,
            "internal_errors": 0,
            "internal_error_fraction": None,
            "internal_errors_by_execution": {"before_start": 0, "after_start": 0, "unknown": 0},
        }
    assert report["cpu"]["latest_heartbeat_age_seconds"] is None
    assert report["gpu"]["reservations"] == 0


def test_read_only_metrics_keep_queues_clock_errors_and_physical_reservations_distinct(
    catalog, user, monkeypatch
):
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    call_command("content_import")
    token = uuid.uuid4()
    QueueLock.objects.update_or_create(pk=1, defaults={"pause_token": token, "paused_at": now})
    cpu = Problem.objects.get(pk="sum-positive").current
    cuda = Problem.objects.get(pk="cuda-vector-add").current

    def job(policy, status, seconds, verdict="", mode="submit"):
        version = cuda if policy == GPU_BUDGET_POLICY else cpu
        row = Submission.objects.create(
            user=user,
            version=version,
            mode=mode,
            status=status,
            verdict=verdict,
            source="SYNTHETIC PRIVATE METRICS SOURCE",
            source_digest="a" * 64,
            **(
                {
                    "budget_policy": policy,
                    "budget_state": "consumed" if verdict else "reserved",
                    "execution_started_at": now - timedelta(seconds=seconds + 5)
                    if verdict
                    else None,
                    "budget_day": now.date(),
                    "budget_units": reservation_units(version, mode),
                }
                if policy
                else {}
            ),
        )
        Submission.objects.filter(pk=row.pk).update(
            created_at=now - timedelta(seconds=seconds + (10 if verdict else 0)),
            finished_at=now - timedelta(seconds=seconds) if verdict else None,
        )
        return row

    pending = job(BUDGET_POLICY, "queued", 95)
    job(BUDGET_POLICY, "queued", 5)
    job(GPU_BUDGET_POLICY, "running", 22)
    job("", "queued", 60)
    job(BUDGET_POLICY, "finished", 10, "internal_error")
    job(BUDGET_POLICY, "finished", 3600, "wrong_answer", mode="run")
    job(BUDGET_POLICY, "finished", 3601, "internal_error")
    job(BUDGET_POLICY, "finished", -1, "internal_error")
    job(GPU_BUDGET_POLICY, "finished", 0, "accepted")
    before_start = job(GPU_BUDGET_POLICY, "finished", 25, "internal_error", mode="run")
    Submission.objects.filter(pk=before_start.pk).update(
        budget_state="released", execution_started_at=None
    )
    job(GPU_BUDGET_POLICY, "finished", 12, "internal_error")
    job("", "finished", 40, "internal_error")
    for name, offset in (("past-worker", -8), ("clock-ahead", 90)):
        WorkerHealth.objects.create(
            pk=name, checked_at=now + timedelta(seconds=offset), ready=True, fingerprint="f" * 64
        )
    device = GPUDevice.objects.create(
        id="private-physical-identity",
        worker_id="private-owner",
        owner_token=uuid.uuid4(),
        fingerprint="a" * 64,
        state="quarantined",
        checked_at=now + timedelta(seconds=1),
        job_id=uuid.uuid4(),
        reservation_token=uuid.uuid4(),
    )
    with CaptureQueriesContext(connection) as observed:
        report = read_metrics()
    assert report["paused"] and report["window_seconds"] == 3600
    assert report["queues"]["cpu"] == {
        "queued": 2,
        "running": 0,
        "oldest_queued_seconds": 95,
        "finished": 2,
        "internal_errors": 1,
        "internal_error_fraction": 0.5,
        "internal_errors_by_execution": {"before_start": 0, "after_start": 1, "unknown": 0},
    }
    gpu = report["queues"]["gpu"]
    assert gpu["running"] == 1 and gpu["finished"] == 3 and gpu["internal_errors"] == 2
    assert gpu["internal_error_fraction"] == 2 / 3
    assert gpu["internal_errors_by_execution"] == {
        "before_start": 1,
        "after_start": 1,
        "unknown": 0,
    }
    assert report["queues"]["unclassified"]["oldest_queued_seconds"] == 60
    assert report["queues"]["unclassified"]["internal_errors_by_execution"] == {
        "before_start": 0,
        "after_start": 0,
        "unknown": 1,
    }
    assert report["cpu"] == {
        "records": 2,
        "future_heartbeats": 1,
        "latest_heartbeat_age_seconds": 8,
    }
    assert report["gpu"] == {
        "records": 1,
        "future_heartbeats": 1,
        "latest_heartbeat_age_seconds": None,
        "reservations": 1,
        "quarantined": 1,
    }
    encoded = json.dumps(report)
    assert all(
        value not in encoded
        for value in (
            str(pending.pk),
            str(token),
            user.username,
            device.pk,
            device.worker_id,
            str(device.owner_token),
            str(device.reservation_token),
            pending.source,
        )
    )
    assert all(q["sql"].lstrip().upper().startswith("SELECT") for q in observed.captured_queries)
    assert all(
        '"source"' not in q["sql"]
        and '"result"' not in q["sql"]
        and '"environment"' not in q["sql"]
        for q in observed.captured_queries
    )
