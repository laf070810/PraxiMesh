"""Real read-only service recovery eligibility against an isolated PostgreSQL database."""

import json
import uuid
from contextlib import nullcontext
from types import SimpleNamespace

import psycopg
import pytest
from django.db import connection
from django.utils import timezone

from core.models import GPUDevice, Problem, ProblemVersion, QueueLock, Submission
from scripts.compose_gpu_restart import require_idle_database
from scripts.compose_upgrade_resources import UpgradeError

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize(
    "defect",
    [
        None,
        "cpu",
        "gpu",
        "pause",
        "reserved",
        "worker",
        "missing",
        "peer",
        "heartbeat",
        "first_empty",
        "missing_after_release",
        "missing_after_submission",
    ],
)
def test_online_recovery_can_only_read_an_idle_quarantine(defect, user):
    if connection.vendor != "postgresql":
        pytest.skip("Requires real PostgreSQL read-only transactions.")
    params = connection.get_connection_params()
    keys = {k: params[k] for k in ("host", "port", "user", "password", "dbname")}
    opened = []

    def session(name):
        c = psycopg.connect(**keys)
        opened.append(c)
        return c

    db = SimpleNamespace(connection=session)
    selected = "GPU-" + str(uuid.uuid4())
    QueueLock.objects.update_or_create(pk=1, defaults={"pause_token": None, "paused_at": None})
    gpu = GPUDevice.objects.create(
        pk=selected, owner_token=uuid.uuid4(), worker_id="original", fingerprint="a" * 64
    )
    if defect == "worker":
        GPUDevice.objects.update(worker_id="other")
    elif defect == "pause":
        QueueLock.objects.update(pause_token=uuid.uuid4(), paused_at=timezone.now())
    elif defect == "missing":
        gpu.delete()
    elif defect == "heartbeat":
        GPUDevice.objects.update(checked_at=timezone.now())
    elif defect == "reserved":
        GPUDevice.objects.create(
            pk="GPU-" + str(uuid.uuid4()),
            worker_id="other",
            fingerprint="b" * 64,
            owner_token=uuid.uuid4(),
            job_id=uuid.uuid4(),
            reservation_token=uuid.uuid4(),
        )
    elif defect in ("cpu", "gpu", "missing_after_submission"):
        version = ProblemVersion.objects.create(
            problem=Problem.objects.create(pk="recovery"), revision=1, data={}, digest="a" * 64
        )
        Submission.objects.create(
            user=user,
            version=version,
            source="pass",
            source_digest="a" * 64,
            mode="submit",
            budget_units=180,
            budget_day=timezone.now().date(),
            budget_state="reserved",
            budget_policy="gpu-slot-seconds-v1" if defect == "gpu" else "cpu-invocations-v1",
        )
    if defect in ("first_empty", "missing_after_release", "missing_after_submission"):
        QueueLock.objects.all().delete()
    queues = list(QueueLock.objects.values())
    original = list(GPUDevice.objects.order_by("pk").values())
    site = SimpleNamespace(
        site=SimpleNamespace(name="test"),
        web_gate=lambda *a: {"admission": "open", "gpu_reserved": 0, "gpu_worker_available": False},
        database=lambda: nullcontext((db, "cluster", "pg")),
        services=SimpleNamespace(
            saved={"gpu": selected},
            worker_config=json.dumps({"worker_id": "original"}),
            generation={"id": "active"} if defect == "missing_after_release" else None,
        ),
    )
    members = {"web": {}, "postgres": {"Id": "pg" if defect != "peer" else "foreign"}}
    if defect in (None, "cpu", "first_empty"):
        require_idle_database(site, members)
    else:
        with pytest.raises(UpgradeError):
            require_idle_database(site, members)
    assert len(opened) == int(defect != "peer") and all(c.closed for c in opened)
    assert original == list(GPUDevice.objects.order_by("pk").values())
    assert queues == list(QueueLock.objects.values())
