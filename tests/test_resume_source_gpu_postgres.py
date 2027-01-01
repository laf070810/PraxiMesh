"""Real pause and device checks with a simulated, idle GPU and no dispatch."""

import json
import uuid
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace

import pytest

from core.models import GPUDevice, Problem, ProblemVersion, QueueLock, Submission
from scripts import compose_gpu_selection as selection
from scripts.compose_upgrade_resources import UpgradeError
from scripts.deploy_database import DeploymentDatabaseError
from scripts.resume_source_gpu import check_dispatch
from tests.test_deploy_gpu_config_postgres import guarded_pg as guarded_pg


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "change",
    [None, "queue", "other-reservation", "wrong-token", "different-fingerprint", "other-worker"],
)
def test_source_pause_and_all_reservations_remain_intact(guarded_pg, user, monkeypatch, change):
    db, device, token = guarded_pg
    if change == "queue":
        version = ProblemVersion.objects.create(
            problem=Problem.objects.create(pk="pending"), revision=1, data={}, digest="a" * 64
        )
        Submission.objects.create(
            user=user,
            version=version,
            mode="submit",
            status="queued",
            source="",
            source_digest="a" * 64,
        )
    if change == "other-reservation":
        GPUDevice.objects.create(
            id="GPU-" + str(uuid.uuid4()),
            owner_token=uuid.uuid4(),
            worker_id="other",
            fingerprint="b" * 64,
            job_id=uuid.uuid4(),
            reservation_token=uuid.uuid4(),
        )
    if change == "wrong-token":
        QueueLock.objects.filter(pk=1).update(pause_token=uuid.uuid4())

    @contextmanager
    def database():
        with db.operation_lock():
            yield db, "cluster", "pg"

    fingerprint = "b" * 64 if change == "different-fingerprint" else device.fingerprint
    monkeypatch.setattr(selection, "_expected_startup_fingerprint", lambda *args: fingerprint)
    services = SimpleNamespace(
        device_guard=nullcontext,
        saved={"gpu": device.pk},
        original_gpu=lambda: {"target": {"uuid": device.pk}},
        require_idle_device=lambda: None,
        worker_config=json.dumps(
            {"worker_id": "other" if change == "other-worker" else device.worker_id}
        ),
    )
    exit_state = {
        "Status": "exited",
        "Running": False,
        "Restarting": False,
        "Paused": False,
        "StartedAt": "start",
        "FinishedAt": "exit",
    }
    site = SimpleNamespace(
        record={
            "services": {
                "postgres": {"id": "pg"},
                "gpu-worker": {"id": "worker", "started": "start"},
            },
            "starts": {},
            "token": token,
        },
        site=SimpleNamespace(name="owned-test-database"),
        services=services,
        original=lambda role: {"Id": "worker", "State": exit_state},
        database=database,
    )

    def snapshot():
        return (
            list(QueueLock.objects.values()),
            list(GPUDevice.objects.order_by("id").values()),
            list(Submission.objects.values_list("id", "status")),
        )

    before = snapshot()
    if change:
        if change in ("queue", "other-reservation", "wrong-token"):
            expected = DeploymentDatabaseError
            reason = "owned pause"
        else:
            expected = UpgradeError
            reason = "different environment" if change == "different-fingerprint" else "quarantined"
        with pytest.raises(expected, match=reason):
            check_dispatch(site, ("start", "exit"), SimpleNamespace(slurm_idle=False))
    else:
        check_dispatch(site, ("start", "exit"), SimpleNamespace(slurm_idle=False))
    assert snapshot() == before
