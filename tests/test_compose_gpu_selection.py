"""Host selection and generation invariants. No physical device is needed here."""

import json
import uuid
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from judge.gpu_device_lock import DeviceLock
from scripts import compose_gpu_selection as selection
from scripts import compose_site_services as services
from scripts.compose_generation import generation_model, selected_gpu
from scripts.compose_upgrade_resources import UpgradeError
from scripts.deploy_gpu_config import require_removed_journal
from tests.test_container_adapter import configured as configured
from tests.test_container_driver import bundle as bundle
from tests.test_container_journal import intent, journal  # noqa: F401
from tests.test_deploy_gpu import synthetic_observer
from tests.test_smi_inventory import row, xml


def test_index_resolves_exactly_one_uuid_and_a_retry_cannot_move_the_target(monkeypatch):
    observer = synthetic_observer()
    device = observer["target"]["uuid"]
    monkeypatch.setattr(selection, "query", lambda *args: f"2, {device}\n")
    assert selection.physical_uuid("2") == selection.physical_uuid(device) == device
    for invalid in ("0", "2,3", "-1", "GPU-123", "2\n", "２"):
        with pytest.raises(UpgradeError):
            selection.physical_uuid(invalid)
    site = SimpleNamespace(
        record={"gpu_switch": {"observer": synthetic_observer(), "lock": [1, 2]}},
        services=SimpleNamespace(saved={"gpu": device}),
    )
    with pytest.raises(UpgradeError, match="original GPU"):
        selection.switch_gpu(site, SimpleNamespace(gpu="2"))
    site.record = None
    site.site = SimpleNamespace(spec={"site_id": "original"})
    assert selection.switch_gpu(site, SimpleNamespace(gpu="2"))["phase"] == "unchanged"


def test_final_gpu_check_distinguishes_occupancy_from_identity_change(monkeypatch):
    observer = synthetic_observer()
    device = observer["target"]["uuid"]
    site = SimpleNamespace(original_gpu=lambda: observer, saved={"gpu": device})
    monkeypatch.setattr(services, "identify", lambda uuid: observer["target"])
    monkeypatch.setattr(services, "query", lambda *a: xml(observer).decode())
    services.SiteServices.require_idle_device(site)
    monkeypatch.setattr(services, "query", lambda *a: xml(observer, row(23)).decode())
    with pytest.raises(selection.GPUOccupied):
        services.SiteServices.require_idle_device(site)
    monkeypatch.setattr(services, "identify", lambda uuid: observer["target"] | {"minor": 7})
    with pytest.raises(UpgradeError, match="identity changed") as exc:
        services.SiteServices.require_idle_device(site)
    assert not isinstance(exc.value, selection.GPUOccupied)


def test_selected_card_checks_other_processes_and_keeps_its_original_lock(tmp_path, monkeypatch):
    observer = synthetic_observer()
    device = observer["target"]["uuid"]
    release = {
        "gpu": {"driver": {"driver_version": "590.48.01"}, "management": observer["library"]}
    }
    monkeypatch.setattr(selection, "identify", lambda uuid: observer["target"])
    monkeypatch.setattr(selection, "query", lambda *args: xml(observer, row(23)).decode())
    with pytest.raises(UpgradeError, match="occupied"):
        selection.idle_observer(device, release)
    monkeypatch.setattr(selection, "query", lambda *args: xml(observer).decode())
    assert selection.idle_observer(device, release) == observer
    original = "GPU-" + str(uuid.uuid4())
    locks = tmp_path / "gpu/locks"
    locks.parent.mkdir(mode=0o700)
    with DeviceLock(locks, device) as guard:
        selection.register_device(tmp_path, device)
        assert selection.known_devices(tmp_path, original) == {original, device}
        file = locks / guard.filename
    file.rename(locks / "original")
    file.touch(mode=0o600)
    with pytest.raises(UpgradeError, match="lock changed"):
        selection.known_devices(tmp_path, original)


@pytest.fixture
def alternate(tmp_path, configured, monkeypatch):
    adapter = configured.adapter
    artifacts = adapter.environment["artifacts"].copy()
    artifacts.pop("engine")
    observer = {
        "target": adapter.target,
        "minor": configured.selection["minor"],
        "library": artifacts["management_manifest"],
    }
    monkeypatch.setattr(
        selection, "kernel_uvm_major", lambda raw: configured.selection["uvm_major"]
    )
    connection = Mock()
    db = SimpleNamespace(connection=lambda name: nullcontext(connection))
    (tmp_path / "gpu").mkdir(mode=0o700)
    site = SimpleNamespace(
        state=tmp_path,
        site=SimpleNamespace(name="db", spec={"site_id": "original"}),
        services=SimpleNamespace(
            saved={"gpu": "GPU-" + str(uuid.uuid4()), "engine_id": "engine"},
            artifacts=artifacts,
            release={"gpu": {"contracts": {"execution": adapter.environment["execution_digest"]}}},
        ),
        engine=SimpleNamespace(verify=lambda: configured.engine | {"ID": "engine"}),
        database=lambda: nullcontext((db, "cluster", "pg")),
        record=None,
        begin=Mock(side_effect=AssertionError("must not pause or create a maintenance record")),
    )
    site.saved = site.services.saved.copy()
    monkeypatch.setattr(selection, "idle_observer", lambda device, release: observer)
    options = SimpleNamespace(
        gpu=adapter.target["uuid"], check_only=True, timeout=5, paused_token=None
    )
    return site, options, connection, adapter


@pytest.mark.parametrize("previous", ["new", "completed", "interrupted"])
def test_switch_preview_reads_only_the_selected_device_and_leaves_no_lock(alternate, previous):
    site, options, connection, adapter = alternate
    row = None
    if previous != "new":
        row = (adapter.environment if previous == "completed" else {}, adapter.fingerprint, False)
    connection.execute.return_value.fetchone.return_value = row
    assert selection.switch_gpu(site, options) == {
        "phase": "checked",
        "gpu": options.gpu,
        "site": "original",
    }
    first, second = connection.execute.call_args_list
    assert first.args == ("SET TRANSACTION READ ONLY",)
    assert "FROM public.core_gpudevice WHERE id = %s" in second.args[0]
    assert second.args[1] == (options.gpu,)
    assert not (site.state / "gpu/locks").exists()
    assert not (site.state / "gpu-selections").exists()
    site.begin.assert_not_called()


@pytest.mark.parametrize(
    "defect", ["incomplete", "corrupt", "unknown", "reserved", "other", "engine"]
)
def test_switch_rechecks_previous_startup_before_registering_or_stopping(alternate, defect):
    site, options, connection, adapter = alternate
    result = connection.execute.return_value.fetchone
    result.return_value = None
    assert selection.switch_gpu(site, options)["phase"] == "checked"
    if defect == "incomplete":
        result.return_value = ({}, "0" * 64, False)
    elif defect == "unknown":
        result.return_value = ({"backend": "unrecognized"}, adapter.fingerprint, False)
    elif defect == "reserved":
        result.return_value = (adapter.environment, adapter.fingerprint, True)
    elif defect == "other":
        # A fully valid environment for a different physical UUID.
        from judge.gpu_execution_contract import canonical_digest

        changed = adapter.environment | {
            "target": adapter.target | {"uuid": site.services.saved["gpu"]},
            "device_spec": adapter.environment["device_spec"]
            | {"uuid": site.services.saved["gpu"]},
        }
        result.return_value = (changed, canonical_digest(changed), False)
    elif defect == "engine":
        result.return_value = ({}, adapter.fingerprint, False)
        site.services.saved["engine_id"] = "replaced"
    else:
        result.return_value = (adapter.environment, "0" * 64, False)
    for options.check_only in [True, False]:
        with pytest.raises(UpgradeError, match="environment|reservation|engine"):
            selection.switch_gpu(site, options)
    assert not (site.state / "gpu-selections").exists()
    site.begin.assert_not_called()


def test_check_only_never_resumes_pending_maintenance(alternate):
    site, options, connection, _ = alternate
    site.record = {"gpu_switch": {}}
    with pytest.raises(UpgradeError, match="Finish"):
        selection.switch_gpu(site, options)
    connection.execute.assert_not_called()


def test_generation_changes_web_worker_and_minor_together_without_editing_the_source(tmp_path):
    observer = synthetic_observer()
    observer["minor"] = 3
    device = observer["target"]["uuid"]
    saved = {
        "gpu": "GPU-" + str(uuid.uuid4()),
        "ai": False,
        "bootstrap": {"database": {"container": "original"}},
    }
    services = {
        role: {"environment": {}, "volumes": [], "ports": [{}]}
        for role in ("web", "worker", "bootstrap", "postgres", "gpu-worker", "gpu-check")
    }
    services["postgres"]["networks"] = {}
    services["gpu-worker"]["devices"] = [
        {"source": name, "target": name, "permissions": "rw"}
        for name in ("/dev/nvidia0", "/dev/nvidiactl")
    ]
    base = {"services": services, "networks": {}, "volumes": {}}
    generation = {
        "gpu_binding": {"observer": observer, "lock": [1, 2]},
        "project": "next",
        "postgres": {"pgdata": "pgdata", "volume": "copy"},
        "web_port": 8010,
        "postgres_port": 15432,
    }
    release = {
        "images": {"web": "w", "worker": "cpu", "gpu_worker": "gpu"},
        "judge": {"bundle_sha256": "wasm"},
    }
    assert selected_gpu(saved, None) == saved["gpu"]
    assert selected_gpu(saved, generation) == device
    result = generation_model(base, saved, release, generation, tmp_path)["services"]
    assert result["web"]["environment"]["JUDGE_GPU_DEVICES"] == device
    assert "JUDGE_GPU_DEVICES" not in result["worker"]["environment"]
    assert [v["source"] for v in result["gpu-worker"]["devices"]] == [
        "/dev/nvidia3",
        "/dev/nvidiactl",
    ]
    assert services["gpu-worker"]["devices"][0]["source"] == "/dev/nvidia0"
    for role in ("gpu-worker", "gpu-check"):
        mounts = result[role]["volumes"]
        assert all(v["read_only"] for v in mounts)
        assert [v["source"] for v in mounts] == [
            str(tmp_path / "worker.json"),
            str(tmp_path / "mounts.json"),
        ]


def test_only_original_completed_tasks_can_cross_a_gpu_switch(journal):  # noqa: F811
    device = journal.guard.device_uuid
    other = "GPU-" + str(uuid.uuid4())
    intent(journal)
    with pytest.raises(ValueError, match="fully recovered"):
        require_removed_journal(journal.fd, other, journal.identity, other_devices={device})
    record = journal.load()
    record["phase"] = "removed"
    name = device + "." + record["arguments"][2] + ".done.json"
    journal.write(name, record)
    (journal.directory / journal.filename).unlink()
    with pytest.raises(ValueError, match="fully recovered"):
        require_removed_journal(journal.fd, other, journal.identity)
    require_removed_journal(journal.fd, other, journal.identity, other_devices={device})
    assert json.loads((journal.directory / name).read_bytes()) == record
