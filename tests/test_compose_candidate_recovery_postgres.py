"""Real PostgreSQL reservation checks, with the existing synthetic CUDA fixture."""

import uuid

import psycopg
import pytest
from django.db import connection

from core.deployment_gpu_check import WRONG
from core.models import GPUDevice, Problem, ProblemVersion, QueueLock, Submission
from scripts.compose_candidate_recovery import confirm_slot
from scripts.compose_upgrade_resources import UpgradeError
from tests.test_container_adapter import configured as configured
from tests.test_container_driver import bundle as bundle
from tests.test_deployment_gpu_check import candidate as candidate
from tests.test_deployment_gpu_check import prepare, settle

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize(
    "change",
    [
        None,
        "pause",
        "owner",
        "unrelated",
        "lease",
        "fingerprint",
        "source",
        "state",
        "worker",
        "other_slot",
        "verdict",
        "account",
        "missing",
        "running",
    ],
)
def test_only_the_two_terminal_checks_with_the_exact_reservation_can_restart(
    candidate, change, user
):
    if connection.vendor != "postgresql":
        pytest.skip("Requires the PostgreSQL table and row locks")
    prepare(candidate)
    settle(candidate)
    job = Submission.objects.get(source=WRONG)
    device = candidate.device
    GPUDevice.objects.filter(pk=device.pk).update(
        job_id=job.id, reservation_token=job.lease_token, state="quarantined", checked_at=None
    )
    Submission.objects.filter(pk=job.pk).update(verdict="internal_error")
    expected = {
        "token": str(candidate.token),
        "device": device.pk,
        "owner_token": str(device.owner_token),
        "worker_id": device.worker_id,
        "fingerprint": device.fingerprint,
        "fixture": candidate.probe().name,
    }
    device.refresh_from_db()
    before = {
        "job_id": device.job_id,
        "reservation_token": device.reservation_token,
        "environment": device.environment,
    }
    if change == "pause":
        QueueLock.objects.update(pause_token=uuid.uuid4())
    elif change == "owner":
        GPUDevice.objects.update(owner_token=uuid.uuid4())
    elif change == "unrelated":
        problem = Problem.objects.create(pk="other-test")
        version = ProblemVersion.objects.create(
            problem=problem, revision=1, data={}, digest="3" * 64
        )
        Submission.objects.create(
            user=user, version=version, mode="run", source="pass", source_digest="3" * 64
        )
    elif change == "lease":
        Submission.objects.filter(pk=job.pk).update(lease_token=uuid.uuid4())
    elif change == "fingerprint":
        GPUDevice.objects.update(fingerprint="0" * 64)
    elif change == "source":
        Submission.objects.filter(pk=job.pk).update(
            source="another source with the original digest"
        )
    elif change == "state":
        GPUDevice.objects.update(state="reserved", checked_at=job.finished_at)
    elif change == "worker":
        GPUDevice.objects.update(worker_id="replacement")
    elif change == "other_slot":
        GPUDevice.objects.create(
            pk="GPU-" + str(uuid.uuid4()),
            owner_token=uuid.uuid4(),
            worker_id="another",
            fingerprint="1" * 64,
            job_id=uuid.uuid4(),
            reservation_token=uuid.uuid4(),
        )
    elif change == "verdict":
        Submission.objects.filter(pk=job.pk).update(verdict="wrong_answer")
    elif change == "account":
        Submission.objects.filter(pk=job.pk).update(user=user)
    elif change == "missing":
        Submission.objects.filter(pk=job.pk).delete()
    elif change == "running":
        Submission.objects.filter(pk=job.pk).update(status="running")
    original = list(GPUDevice.objects.order_by("pk").values())
    parameters = connection.get_connection_params()
    params = {k: parameters[k] for k in ("host", "port", "user", "password", "dbname")}
    with psycopg.connect(**params) as c:
        if change is not None:
            with pytest.raises(UpgradeError):
                confirm_slot(c, expected, before)
        else:
            confirm_slot(c, expected, before)
            # A competing process cannot take the original slot during the intent write.
            with psycopg.connect(**params) as other:
                with pytest.raises(psycopg.errors.LockNotAvailable):
                    other.execute("SELECT id FROM core_gpudevice FOR UPDATE NOWAIT")
    assert list(GPUDevice.objects.order_by("pk").values()) == original
