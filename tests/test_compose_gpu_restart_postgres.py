"""Real read-only service recovery eligibility against an isolated PostgreSQL database."""

import json
import uuid
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

import psycopg
import pytest
from django.db import connection
from django.utils import timezone

from core.models import GPUDevice, Problem, ProblemVersion, QueueLock, Submission
from scripts.compose_gpu_restart import online_evidence, require_idle_database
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


@pytest.mark.parametrize(
    "condition",
    ["fresh", "no_queue", "busy", "stale", "future", "previous", "owner", "pause", "other_pg"],
)
def test_online_readiness_binds_the_current_boot_without_changing_live_rows(condition):
    if connection.vendor != "postgresql":
        pytest.skip("Requires real PostgreSQL read-only transactions.")
    params = connection.get_connection_params()
    keys = {key: params[key] for key in ("host", "port", "user", "password", "dbname")}
    queries = []

    class ReadOnlyCursor(psycopg.Cursor):
        def execute(self, query, *args, **kwargs):
            if "FROM public.core_gpudevice" in query:
                queries.append(super().execute("SHOW transaction_read_only").fetchone())
            return super().execute(query, *args, **kwargs)

    def connect(name):
        assert name == "app"
        return psycopg.connect(**keys, cursor_factory=ReadOnlyCursor)

    now = timezone.now()
    started = (now - timedelta(seconds=5)).isoformat()
    heartbeat = now + timedelta(
        seconds={"stale": -90, "future": 60, "previous": -10}.get(condition, 0)
    )
    if condition == "stale":
        started = (now - timedelta(minutes=3)).isoformat()
    if condition != "no_queue":
        paused = condition == "pause"
        QueueLock.objects.update_or_create(
            id=1,
            defaults={
                "pause_token": uuid.uuid4() if paused else None,
                "paused_at": now if paused else None,
            },
        )
    busy = condition == "busy"
    gpu = GPUDevice.objects.create(
        pk="GPU-" + str(uuid.uuid4()),
        owner_token=uuid.uuid4(),
        worker_id="other" if condition == "owner" else "original",
        fingerprint="b" * 64,
        environment={"revision": "original"},
        state="reserved" if busy else "ready",
        checked_at=heartbeat,
        job_id=uuid.uuid4() if busy else None,
        reservation_token=uuid.uuid4() if busy else None,
    )
    original = list(GPUDevice.objects.values()), list(QueueLock.objects.values())
    checked = []
    site = SimpleNamespace(
        database=lambda: nullcontext((SimpleNamespace(connection=connect), "cluster", "pg")),
        site=SimpleNamespace(name="app"),
        services=SimpleNamespace(
            saved={"gpu": gpu.id},
            worker_config=json.dumps({"worker_id": "original"}),
            verify_gpu_environment=lambda row: checked.append(row["environment"]),
        ),
    )
    members = {
        "postgres": {"Id": "foreign" if condition == "other_pg" else "pg"},
        "gpu-worker": {"Id": "worker", "State": {"StartedAt": started}},
    }
    if condition in ("fresh", "no_queue"):
        assert online_evidence(site, members) == (
            "cluster",
            ("worker", started, str(gpu.owner_token), gpu.fingerprint),
        )
        assert checked == [gpu.environment]
    elif busy:
        assert online_evidence(site, members) is None
    else:
        with pytest.raises(UpgradeError):
            online_evidence(site, members)
    assert queries == ([] if condition == "other_pg" else [{"transaction_read_only": "on"}])
    assert original == (list(GPUDevice.objects.values()), list(QueueLock.objects.values()))
