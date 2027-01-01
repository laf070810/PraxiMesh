"""Switch rollback with a previously exited worker. No GPU or Docker needed."""

import copy
import subprocess
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from scripts import compose_site_maintenance as maintenance
from scripts import resume_source_gpu as recovery
from scripts.compose_site_maintenance import SiteMaintenance
from scripts.compose_upgrade_resources import UpgradeError

DEVICE = "GPU-12345678-1234-5678-abcd-123456789abc"
WORKER = "a" * 64
ROLE = "gpu-worker"


def info(role):
    running = role != ROLE
    return {
        "Id": role if running else WORKER,
        "State": {
            "Running": running,
            "Status": "running" if running else "exited",
            "Paused": False,
            "Restarting": False,
            "StartedAt": "initial",
            "FinishedAt": "exit-1",
        },
    }


@pytest.fixture
def rollback(tmp_path, monkeypatch):
    options = SimpleNamespace(
        state=tmp_path / "site",
        output=tmp_path / "operation",
        gpu="3",
        worker_id=WORKER,
        start=True,
        retry_exited=False,
        wait_gpu=30,
        idle_for=5,
        slurm_idle=True,
    )
    members = {name: info(name) for name in ("web", "worker", "postgres", ROLE)}
    saved = {
        "phase": "opening",
        "schema": 2,
        "gpu_switch": {"card": "other"},
        "previous_pause": None,
        "transition": {"decision": "source", "target": "b", "source": "a", "members": {"web": {}}},
        "token": "own",
        "stops": ["worker", "web", "postgres"],
        "services": {
            name: {"id": i["Id"], "running": i["State"]["Running"], "started": "initial"}
            for name, i in members.items()
        },
        "starts": {name: {"started": "initial"} for name in ("worker", "web", "postgres")},
    }
    candidate = {"web": {"State": {"Status": "created"}}}
    gate = {
        "admission": "paused",
        "token": "own",
        "worker_available": True,
        "gpu_configured": True,
        "gpu_worker_available": False,
        "queued": 0,
        "running": 0,
        "gpu_reserved": 0,
    }
    snapshot = {
        "pending": False,
        "reservations": False,
        "device": {"id": DEVICE, "checked_at": None, "worker_id": "judge", "state": "quarantined"},
    }
    held = set()
    calls = []
    observations = []
    saved_starts = []

    @contextmanager
    def hold(name, value=None):
        assert name not in held
        held.add(name)
        try:
            yield value
        finally:
            held.remove(name)

    def check_idle():
        assert held == {"installation", "device"}

    def wait(device, release, **kwargs):
        assert not held and device == DEVICE and kwargs["slurm"] and kwargs["idle_for"] == 5

    def confirm(roles, inspect, token, starts):
        assert held == {"installation"} and roles == ["worker", ROLE] and token == "own"
        assert starts[ROLE]["started"] == inspect(ROLE)["State"]["StartedAt"] != "initial"
        observations.append(starts[ROLE]["started"])

    def save(site):
        assert held == {"installation"}
        saved.update(copy.deepcopy(site.record))
        saved_starts.append(copy.deepcopy(saved["starts"][ROLE]))

    def load(state, locked, release_operation):
        assert held == {"installation"} and release_operation and state == options.state
        site = object.__new__(SiteMaintenance)
        site.record = copy.deepcopy(saved)
        site.output = tmp_path / "operation"
        site.engine = "original"
        site.site = SimpleNamespace(name="base")
        site.current_pointer = lambda: "a"
        site.gate = lambda action: gate
        site.inventory = lambda: copy.deepcopy(members)
        site.original = lambda name: copy.deepcopy(members[name])
        site.services = services
        site.database = lambda: hold("database", (db, "cluster", "postgres"))
        site.save = lambda: save(site)
        site.observe_workers = confirm
        return site

    def start(engine, args, timeout):
        assert engine == "original" and held == {"installation"} and args == ["start", WORKER]
        assert saved_starts[-1]["source_gpu"] and "started" not in saved_starts[-1]
        calls.append(args)
        members[ROLE]["State"].update(
            Running=True, Status="running", StartedAt=f"boot-{len(calls)}"
        )

    services = SimpleNamespace(
        release={},
        saved={"gpu": DEVICE},
        worker_config='{"worker_id":"judge"}',
        device_guard=lambda: hold("device"),
        original_gpu=lambda: {"role": ROLE},
        require_idle_device=check_idle,
    )
    db = SimpleNamespace(
        gpu_configuration_guard=lambda names, token: hold("configuration"),
        gpu_worker_snapshot=lambda *a: snapshot,
    )
    monkeypatch.setattr(recovery, "locked_directory", lambda *a, **kw: hold("installation"))
    monkeypatch.setattr(recovery, "SiteMaintenance", load)
    monkeypatch.setattr(
        recovery,
        "ComposeRelease",
        lambda site: SimpleNamespace(load_target=lambda: None, inventory=lambda: candidate),
    )
    monkeypatch.setattr(recovery, "physical_uuid", lambda s: DEVICE if s == "3" else "other")
    monkeypatch.setattr(recovery, "require_compatible_device", lambda s, o: None)
    monkeypatch.setattr(recovery, "slurm_idle", lambda: True)
    monkeypatch.setattr(recovery, "wait_for_idle", wait)
    monkeypatch.setattr(recovery, "command", start)
    return SimpleNamespace(
        options=options,
        members=members,
        saved=saved,
        candidate=candidate,
        gate=gate,
        snapshot=snapshot,
        held=held,
        calls=calls,
        observations=observations,
        saves=saved_starts,
        state=members[ROLE]["State"],
        services=services,
        load=load,
    )


def test_preview_then_start_once_keeps_source_pause_and_evidence(rollback):
    x = rollback
    x.options.start = False
    assert recovery.recover(x.options) == {"phase": "idle"}
    assert not x.calls and not x.saves and not x.held
    x.options.start = True
    for _ in range(2):
        assert recovery.recover(x.options) == {"phase": "workers-ready"}
    assert x.calls == [["start", WORKER]]
    assert x.observations == ["boot-1", "boot-1"]
    assert x.saves == [
        {"source_gpu": True, "previous": "initial", "finished": "exit-1"},
        {"source_gpu": True, "previous": "initial", "finished": "exit-1", "started": "boot-1"},
    ]
    assert x.gate["admission"] == "paused"
    assert not x.saved["services"][ROLE]["running"] and ROLE not in x.saved["stops"]


@pytest.mark.parametrize(
    "change",
    [
        "site",
        "candidate",
        "source",
        "target",
        "output",
        "selector",
        "id",
        "previously-running",
        "phase",
        "pause",
        "paused-before",
        "empty",
        "queue",
        "active",
        "reservation",
        "cpu",
        "new-boot",
        "live",
        "pending",
        "reserved",
        "wrong-worker",
        "missing",
        "checked",
        "scheduler",
        "busy",
        "other-exit",
        "other-operation",
        "new-candidate",
    ],
)
def test_scope_queue_and_hardware_failures_never_launch(rollback, change, monkeypatch):
    x = rollback
    if change == "site":
        x.saved["schema"] = 1
    elif change == "candidate":
        x.candidate["web"]["State"]["Status"] = "running"
    elif change == "source":
        x.saved["transition"]["source"] = "other"
    elif change == "target":
        x.saved["transition"]["decision"] = "target"
    elif change == "output":
        x.options.output = x.options.state
    elif change == "selector":
        x.options.gpu = "0"
    elif change == "id":
        x.options.worker_id = "b" * 64
    elif change == "previously-running":
        x.saved["services"][ROLE]["running"] = True
    elif change == "phase":
        x.saved["phase"] = "frozen"
    elif change == "pause":
        x.gate["token"] = "other"
    elif change == "paused-before":
        x.saved["previous_pause"] = "own"
    elif change == "empty":
        x.gate["admission"] = "open"
    elif change == "queue":
        x.gate["queued"] = 1
    elif change == "active":
        x.gate["gpu_worker_available"] = True
    elif change == "reservation":
        x.gate["gpu_reserved"] = 1
    elif change == "cpu":
        x.gate["worker_available"] = False
    elif change == "new-boot":
        x.members["postgres"]["State"]["StartedAt"] = "changed"
    elif change == "live":
        x.state["Running"] = True
    elif change == "pending":
        x.snapshot["pending"] = True
    elif change == "reserved":
        x.snapshot["reservations"] = True
    elif change == "wrong-worker":
        x.snapshot["device"]["worker_id"] = "replaced"
    elif change == "missing":
        x.snapshot["device"] = None
    elif change == "checked":
        x.snapshot["device"]["checked_at"] = "fresh"
    elif change == "scheduler":
        monkeypatch.setattr(recovery, "slurm_idle", lambda: False)
    elif change == "busy":

        def busy():
            raise UpgradeError("busy")

        x.services.require_idle_device = busy
    else:

        def change_after_unlock(*args, **kwargs):
            assert not x.held
            if change == "other-exit":
                x.state["FinishedAt"] = "new exit"
            elif change == "other-operation":
                x.saved["token"] = "other pause"
            else:
                x.candidate["web"]["State"]["Status"] = "running"

        monkeypatch.setattr(recovery, "wait_for_idle", change_after_unlock)
    with pytest.raises(UpgradeError):
        recovery.recover(x.options)
    assert not x.held and not x.calls and not x.saves


@pytest.mark.parametrize("delivered", [False, True])
def test_unconfirmed_start_cannot_be_replayed(rollback, monkeypatch, delivered):
    x = rollback
    start = recovery.command

    def lost(*args):
        if delivered:
            start(*args)
        raise subprocess.TimeoutExpired("start", 45)

    monkeypatch.setattr(recovery, "command", lost)
    with pytest.raises(subprocess.TimeoutExpired):
        recovery.recover(x.options)
    assert len(x.saves) == 1
    with pytest.raises(UpgradeError):
        SiteMaintenance.recovery_roles(SimpleNamespace(record=x.saved))
    if delivered:
        assert recovery.recover(x.options) == {"phase": "workers-ready"}
        assert len(x.calls) == 1
    else:
        for retry in (False, True):
            x.options.retry_exited = retry
            with pytest.raises(UpgradeError):
                recovery.recover(x.options)
        assert not x.calls


@pytest.mark.parametrize("case", ["ok", "offline", "different-start", "lost-reply", "gpu-exited"])
def test_normal_recovery_rechecks_the_extra_worker_before_reopening(rollback, case, monkeypatch):
    x = rollback
    recovery.recover(x.options)
    if case == "different-start":
        x.state["StartedAt"] = "external"
    if case == "lost-reply":
        x.saved["starts"][ROLE].pop("started")
    if case == "gpu-exited":
        x.state.update(Running=False, Status="exited")
    x.held.add("installation")
    site = x.load(x.options.state, None, True)
    site.path = x.options.state / "maintenance.json"
    site.path.parent.mkdir()
    site.output.mkdir()
    site.path.write_bytes(b"owned")
    site.state = x.options.state
    site.locked = lambda: True
    site.services.guard_launcher = lambda: None
    site.saved = {"bind": "127.0.0.1"}
    site.site.spec = {"site_id": "site"}
    site.record["source_release"] = "source"
    site.save = lambda phase: site.record.update(phase=phase)
    actions = []

    def gate(action, *args):
        actions.append(action)
        if action == "resume":
            assert args == ("--token", "own") and x.observations == ["boot-1", "boot-1"]
            return {"admission": "open", "token": None}
        return x.gate

    site.gate = gate
    monkeypatch.setattr(maintenance, "read_private", lambda p: p.read_bytes())
    monkeypatch.setattr(maintenance, "publish", lambda p, data: p.write_bytes(data))
    monkeypatch.setattr(
        maintenance,
        "public_health",
        lambda *_: {
            "evaluation": "available",
            "gpu_evaluation": "unavailable" if case == "offline" else "available",
        },
    )
    if case == "ok":
        assert site.recover()["phase"] == "recovered"
        assert not site.path.exists() and actions == ["status", "resume"]
    else:
        with pytest.raises(UpgradeError):
            site.recover()
        assert site.path.exists()
        if case != "offline":
            assert "resume" not in actions


def test_retry_requires_an_acknowledged_exit_of_the_same_start(rollback):
    x = rollback
    recovery.recover(x.options)
    x.state.update(Status="exited", Running=False, FinishedAt="exit-2")
    with pytest.raises(UpgradeError):
        recovery.recover(x.options)
    x.options.retry_exited = True
    x.state["StartedAt"] = "unexpected"
    with pytest.raises(UpgradeError):
        recovery.recover(x.options)
    x.state["StartedAt"] = "boot-1"
    assert recovery.recover(x.options) == {"phase": "workers-ready"}
    assert x.observations == ["boot-1", "boot-2"]
    assert x.saved["previous_starts"][ROLE] == [x.saves[1]]
    x.state["StartedAt"] = "replacement"
    with pytest.raises(UpgradeError):
        recovery.recover(x.options)
    assert len(x.calls) == 2
