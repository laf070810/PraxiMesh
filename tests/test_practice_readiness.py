"""Public catalogue and editor must agree without making reservations."""

import uuid
from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from core import queue
from core.content import import_package, load_catalog
from core.models import Problem, Submission, WorkerHealth
from tests.test_gpu_admission import make_device

pytestmark = pytest.mark.django_db


@pytest.fixture
def site(catalog, settings):
    settings.JUDGE_ENABLED = True
    settings.JUDGE_BACKEND = "wasi"
    settings.JUDGE_GPU_DEVICES = ()
    import_package(load_catalog())
    return WorkerHealth.objects.create(
        id="test-worker",
        ready=True,
        fingerprint=queue.configured_fingerprint(),
        checked_at=timezone.now(),
    )


def cards(client, **filters):
    response = client.get("/practice/", filters)
    assert "no-store" in response.headers["Cache-Control"]
    return response.context["page"].paginator.object_list


def check_editor(client, card, ready):
    status = client.get(f"/problems/{card['id']}/readiness/").json()
    assert status == {
        "version_id": card["version_id"],
        "available": ready,
        "message": card["judge_message"],
    }
    assert card["ready"] is ready


def test_disabled_evaluation_preserves_supported_search_and_pagination(site, client, settings):
    settings.JUDGE_ENABLED = False
    assert not cards(client, ready="1")
    assert not cards(client, ready="yes")
    compatible = cards(client, supported="1")
    assert compatible and cards(client, supported="1", ready="0") == compatible
    assert len(cards(client, ready="0")) == Problem.objects.filter(published=True).count()
    check_editor(client, compatible[0], False)
    response = client.get("/practice/", {"ready": "0", "language": "python", "page": "2"})
    assert response.context["page"].number == 2
    assert "ready=0&amp;language=python&amp;page=1" in response.content.decode()
    assert (
        'value="0" selected>Unavailable'
        in client.get("/practice/?ready=0", HTTP_ACCEPT_LANGUAGE="en").content.decode()
    )


def test_pause_and_resume_affect_all_three_services_without_changing_quotas(site, client, settings):
    device = make_device()
    settings.JUDGE_GPU_DEVICES = (device.pk,)
    site.numpy_ready = True
    site.save()
    token = uuid.uuid4()
    for action, ready in (
        (None, True),
        (queue.pause_admission, False),
        (queue.resume_admission, True),
    ):
        if action:
            action(token)
        rows = cards(client, ready="1" if ready else "0")
        assert len(rows) == Problem.objects.filter(published=True).count()
        assert not cards(client, ready="0" if ready else "1")
        by_runtime = {row["runtime"]: row for row in rows}
        for runtime in ("python-wasi", "javascript-wasi", "numpy-wasi", "cuda-gvisor"):
            check_editor(client, by_runtime[runtime], ready)
        assert by_runtime["numpy-wasi"]["supported"]
        assert by_runtime["cuda-gvisor"]["supported"] is ready
        if not ready:
            assert by_runtime["cuda-gvisor"]["judge_message"] == "CUDA 评测暂不可用。"
    assert not Submission.objects.exists()
    device.refresh_from_db()
    assert device.state == "ready"


def test_gpu_eligibility_does_not_depend_on_cpu_or_show_device_details(site, client, settings):
    site.delete()
    device = make_device()
    settings.JUDGE_GPU_DEVICES = (device.pk,)
    assert {card["id"] for card in cards(client, ready="1", max_gpu_seconds="180")} == {
        "cuda-matrix-product",
        "cuda-vector-add",
    }
    assert not cards(client, ready="1", language="python")
    device.checked_at = timezone.now() - timedelta(seconds=31)
    device.save()
    assert not cards(client, ready="1")
    response = client.get("/practice/", {"language": "cuda", "ready": "0"})
    assert len(response.context["page"]) == 2
    assert device.pk not in response.content.decode()
    assert device.worker_id not in response.content.decode()
    check_editor(client, response.context["page"][0], False)
    settings.JUDGE_GPU_DEVICES = ()
    assert "此站点未启用 CUDA 评测。" in client.get("/practice/?language=cuda").content.decode()


@pytest.mark.parametrize("defect", ["expired", "future", "policy", "offline"])
def test_worker_changes_take_effect_on_next_request(site, client, defect):
    assert cards(client, ready="1", runtime="python-wasi")
    numpy = cards(client, ready="0", library="numpy")
    assert len(numpy) == 1
    check_editor(client, numpy[0], False)
    site.numpy_ready = True
    site.save()
    check_editor(client, cards(client, ready="1", library="numpy")[0], True)
    if defect == "policy":
        site.fingerprint = "0" * 64
    elif defect == "offline":
        site.ready = False
    else:
        site.checked_at = timezone.now() + timedelta(minutes=1 if defect == "future" else -1)
    site.save()
    assert not cards(client, ready="1")
    check_editor(client, cards(client, library="numpy")[0], False)
    check_editor(client, cards(client, supported="1")[0], False)


def test_gvisor_with_healthy_cpu_still_excludes_wasi_only_contracts(site, client, settings):
    settings.JUDGE_BACKEND = "gvisor"
    site.fingerprint = queue.configured_fingerprint()
    site.numpy_ready = True
    site.save()
    assert {card["evaluator"] for card in cards(client, ready="1")} == {"python-function-v1"}
    check_editor(client, cards(client, ready="0", library="numpy")[0], False)
    check_editor(client, cards(client, ready="0", language="javascript")[0], False)


def test_health_queries_bounded_for_entire_catalogue_and_absent_on_learn(site, client, settings):
    settings.JUDGE_GPU_DEVICES = (make_device().pk,)
    with CaptureQueriesContext(connection) as practice:
        assert len(cards(client)) > 24
    with CaptureQueriesContext(connection) as learn:
        assert client.get("/learn/python-to-numerical/").status_code == 200
    for table, maximum in [("core_workerhealth", 2), ("core_gpudevice", 1), ("core_queuelock", 2)]:
        assert 0 < sum(table in q["sql"] for q in practice) <= maximum
        assert not any(table in q["sql"] for q in learn)
