"""No GPU access. Exercise the original ID, lock and scheduler boundaries."""

import copy
import json
import subprocess
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from scripts import compose_gpu_availability as availability
from scripts import compose_gpu_restart as restart
from scripts import compose_gpu_selection as selection
from scripts.compose_gpu_availability import GPUAvailabilityError, wait_for_idle
from scripts.compose_upgrade_resources import UpgradeError

CID = "a" * 64
DEVICE = "GPU-12345678-1234-5678-abcd-123456789abc"


@pytest.fixture
def clock(monkeypatch):
    now = [10.0]

    def sleep(n):
        now[0] += n

    monkeypatch.setattr(
        availability, "time", SimpleNamespace(monotonic=lambda: now[0], sleep=sleep)
    )
    monkeypatch.setattr(restart, "time", availability.time)
    return now


@pytest.mark.parametrize("reason", ["gpu", "slurm", "mismatch", "invalid", "slow", "timeout"])
def test_only_contention_is_retried_and_the_wait_never_becomes_permanent(
    reason, clock, monkeypatch
):
    events = []

    def observe(device, release):
        assert device == DEVICE
        events.append(("card", clock[0]))
        if reason == "mismatch":
            raise UpgradeError("wrong driver")
        if reason == "slow":
            clock[0] += 7
        if reason == "timeout" or reason == "gpu" and clock[0] == 10:
            raise selection.GPUOccupied("busy")
        return "idle"

    def scheduler():
        events.append(("node", clock[0]))
        if reason == "invalid":
            raise GPUAvailabilityError("unknown scheduler")
        return reason != "slurm" or clock[0] > 10

    monkeypatch.setattr(selection, "idle_observer", observe)
    monkeypatch.setattr(availability, "slurm_idle", scheduler)
    if reason in ("gpu", "slurm"):
        assert wait_for_idle(DEVICE, {}, seconds=7, slurm=True) == "idle"
        assert clock[0] == 15
        assert (("card", 10) in events) == (reason == "gpu")
    else:
        with pytest.raises((UpgradeError, GPUAvailabilityError)):
            wait_for_idle(DEVICE, {}, seconds=7, slurm=True)
        assert clock[0] == (17 if reason in ("timeout", "slow") else 10)
        assert all(when < 17 for _, when in events)


@pytest.mark.parametrize("wait,device", [(-1, DEVICE), (86401, DEVICE), (1, None), (True, DEVICE)])
def test_invalid_wait_rejected(wait, device):
    with pytest.raises(GPUAvailabilityError):
        availability.validate_wait(SimpleNamespace(gpu=device, wait_gpu=wait))


@pytest.mark.parametrize("wait,idle", [(0, 1), (30, 30), (2, 3), (10, -1), (5, True)])
def test_invalid_idle_interval_rejected(wait, idle):
    with pytest.raises(GPUAvailabilityError, match="--idle-for"):
        availability.validate_wait(SimpleNamespace(gpu=DEVICE, wait_gpu=wait, idle_for=idle))


@pytest.mark.parametrize("source", ["device", "scheduler"])
@pytest.mark.parametrize("limit", [18, 19])
def test_busy_sample_restarts_only_the_idle_interval(clock, monkeypatch, source, limit):
    calls = []

    def observe(device, release):
        calls.append(clock[0])
        if clock[0] == 15 and source == "device":
            raise selection.GPUOccupied("busy")
        return {"device": device}

    monkeypatch.setattr(selection, "idle_observer", observe)
    monkeypatch.setattr(availability, "slurm_idle", lambda: clock[0] != 15 or source != "scheduler")
    if limit == 18:
        with pytest.raises(GPUAvailabilityError, match="expired"):
            wait_for_idle(DEVICE, {}, seconds=limit, idle_for=8, slurm=True)
    else:
        assert wait_for_idle(DEVICE, {}, seconds=limit, idle_for=8, slurm=True) == {
            "device": DEVICE
        }
    assert calls == [10] + ([15] if source == "device" else []) + [20, 25] + (
        [28] if limit > 18 else []
    )
    assert clock[0] == 28


def test_foreground_progress_follows_actual_observations(clock, monkeypatch, capsys):
    def observe(device, release):
        if clock[0] == 25:
            raise selection.GPUOccupied("private process details")
        return {"uuid": DEVICE}

    monkeypatch.setattr(availability, "slurm_idle", lambda: clock[0] >= 20)
    monkeypatch.setattr(selection, "idle_observer", observe)
    observed = wait_for_idle(
        DEVICE, {}, slurm=True, idle_for=8, deadline=40, progress=restart.WaitProgress("--wait-gpu")
    )
    assert observed == {"uuid": DEVICE} and clock[0] == 38
    captured = capsys.readouterr()
    assert not captured.out
    assert captured.err.splitlines() == [
        "Slurm has not confirmed an idle node. Up to 30s left for --wait-gpu.",
        "Checking that the GPU stays idle for 8s. Up to 20s left for --wait-gpu.",
        "The selected GPU has external processes. Up to 15s left for --wait-gpu.",
        "Checking that the GPU stays idle for 8s. Up to 10s left for --wait-gpu.",
    ]


def test_slow_progress_output_consumes_the_same_wait_budget(clock, monkeypatch):
    monkeypatch.setattr(selection, "idle_observer", lambda *args: "idle")

    def report(*args):
        clock[0] += 11

    with pytest.raises(GPUAvailabilityError, match="requested interval"):
        wait_for_idle(DEVICE, {}, seconds=10, idle_for=8, progress=report)
    assert clock[0] == 21


def test_complete_final_sample_starts_after_interval(clock, monkeypatch):
    calls = []

    def observe(device, release):
        calls.append(clock[0])
        clock[0] += 2
        return "idle"

    monkeypatch.setattr(selection, "idle_observer", observe)
    assert wait_for_idle(DEVICE, {}, seconds=12, idle_for=6) == "idle"
    assert calls == [10, 17, 19]


def test_changed_identity_rejected_even_after_busy_sample(clock, monkeypatch):
    def observe(device, release):
        if clock[0] == 15:
            raise selection.GPUOccupied("busy")
        return {"minor": int(clock[0])}

    monkeypatch.setattr(selection, "idle_observer", observe)
    with pytest.raises(GPUAvailabilityError, match="identity changed"):
        wait_for_idle(DEVICE, {}, seconds=30, idle_for=8)
    assert clock[0] == 20


@pytest.mark.parametrize(
    "defect",
    ["assigned", "job", "unknown", "malformed", "diagnostic", "timeout", "wrong_host", None],
)
def test_scheduler_requires_original_node_and_positive_empty_observation(defect, monkeypatch):
    monkeypatch.setattr(
        availability,
        "os",
        SimpleNamespace(uname=lambda: SimpleNamespace(nodename="node.domain"), environ={}),
    )

    def run(args, **kwargs):
        if defect == "timeout":
            raise subprocess.TimeoutExpired("scontrol", 5)
        if args[0] == "squeue":
            assert "-w" in args and "node" in args
            return SimpleNamespace(stdout="123" if defect == "job" else "", stderr="")
        assert args == ("scontrol", "show", "node", "node", "-do")
        usage = "gpu:1(IDX:1)" if defect == "assigned" else "gpu:0"
        if defect == "malformed":
            usage = "gpu:unknown"
        host = "other" if defect == "wrong_host" else "node"
        data = f"NodeName={host} GresUsed={usage}"
        return SimpleNamespace(
            stdout="" if defect == "unknown" else data,
            stderr="private" if defect == "diagnostic" else "",
        )

    monkeypatch.setattr(availability.subprocess, "run", run)
    if defect in ("assigned", "job", None):
        assert availability.slurm_idle() is (defect is None)
    else:
        with pytest.raises(GPUAvailabilityError) as exc:
            availability.slurm_idle()
        assert "private" not in str(exc.value)


@pytest.fixture
def stopped(monkeypatch, tmp_path):
    state = {
        "StartedAt": "old",
        "Status": "exited",
        "Running": False,
        "Paused": False,
        "Restarting": False,
        "Dead": False,
    }
    members = {
        "web": {"Id": "web"},
        "postgres": {"Id": "pg"},
        "gpu-worker": {"Id": CID, "State": state},
    }
    held = set()

    @contextmanager
    def guard(what):
        assert what not in held
        held.add(what)
        try:
            yield lambda: "identity"
        finally:
            held.remove(what)

    options = SimpleNamespace(
        state=tmp_path, worker_id=CID, gpu="1", wait_gpu=0, slurm_idle=True, release_record=None
    )
    services = SimpleNamespace(
        saved={"gpu": DEVICE},
        generation=None,
        inventory=lambda: copy.deepcopy(members),
        inspect=lambda identifier: copy.deepcopy(members["gpu-worker"]),
        release={},
        snapshot=copy.deepcopy,
        device_guard=lambda: guard("device"),
        require_idle_device=lambda: None,
        worker_config=json.dumps({"worker_id": "node-gpu"}),
        project="project",
    )
    gate = {"admission": "open", "gpu_reserved": 0, "gpu_worker_available": False}
    site = SimpleNamespace(
        services=services,
        record=None,
        locked=lambda: "identity",
        current_pointer=lambda: None,
        digest="digest",
        engine=object(),
        state=tmp_path,
        path=tmp_path / "maintenance.json",
        web_gate=lambda *args: gate,
        site=SimpleNamespace(name="app", spec={"site_id": "site"}),
    )
    calls = []

    def start(engine, args, timeout):
        assert held == {"installation"} and args == ["start", CID]
        calls.append(args)
        state.update(StartedAt="new", Running=True, Status="running")

    def db_check(current, inv):
        assert not current.record and inv["postgres"]["Id"] == "pg"

    monkeypatch.setattr(restart, "SiteMaintenance", lambda *args: site)
    monkeypatch.setattr(restart, "locked_directory", lambda *a, **k: guard("installation"))
    monkeypatch.setattr(restart, "physical_uuid", lambda value: DEVICE)
    monkeypatch.setattr(restart, "slurm_idle", lambda: True)
    monkeypatch.setattr(restart, "require_idle_database", db_check)
    monkeypatch.setattr(restart, "command", start)
    return SimpleNamespace(
        site=site, options=options, held=held, state=state, calls=calls, members=members
    )


def test_single_start_reconciles_running_container_without_restarting(stopped, monkeypatch, clock):
    stopped.options.wait_gpu = 12
    stopped.options.idle_for = 6

    def wait(*args, **kwargs):
        assert not stopped.held
        assert kwargs == {"deadline": 22, "slurm": True, "idle_for": 6, "progress": None}

    monkeypatch.setattr(restart, "wait_for_idle", wait)
    assert restart.recover_gpu(stopped.options)["phase"] == "started"
    assert restart.recover_gpu(stopped.options)["phase"] == "running"
    assert stopped.calls == [["start", CID]]


@pytest.mark.parametrize("source", ["device", "scheduler"])
@pytest.mark.parametrize("budget", [6, 9, 10])
def test_final_contention_waits_again_without_resetting_scope_or_deadline(
    stopped, clock, monkeypatch, source, budget
):
    stopped.options.wait_gpu = budget
    stopped.options.idle_for = 3
    calls = []

    def observe(device, release):
        assert not stopped.held
        calls.append(clock[0])
        return "idle"

    def final_check():
        assert stopped.held == {"installation", "device"}
        if clock[0] != 13:
            return True
        clock[0] += 3
        if source == "device":
            raise selection.GPUOccupied("external process")
        return False

    monkeypatch.setattr(selection, "idle_observer", observe)
    monkeypatch.setattr(availability, "slurm_idle", lambda: True)
    if source == "device":
        stopped.site.services.require_idle_device = final_check
    else:
        monkeypatch.setattr(restart, "slurm_idle", final_check)
    if budget == 10:
        assert restart.recover_gpu(stopped.options)["phase"] == "started"
        assert stopped.calls == [["start", CID]]
        assert calls == [10, 13, 16, 19]
    else:
        with pytest.raises(GPUAvailabilityError, match="expired"):
            restart.recover_gpu(stopped.options)
        assert not stopped.calls
        assert calls == ([10, 13] if budget == 6 else [10, 13, 16])
    assert not stopped.held


def test_unknown_final_device_state_is_not_retried(stopped, clock, monkeypatch):
    stopped.options.wait_gpu = 15
    monkeypatch.setattr(selection, "idle_observer", lambda *a: "idle")
    monkeypatch.setattr(availability, "slurm_idle", lambda: True)

    def unknown():
        raise UpgradeError("identity changed")

    stopped.site.services.require_idle_device = unknown
    with pytest.raises(UpgradeError, match="identity changed"):
        restart.recover_gpu(stopped.options)
    assert not stopped.calls and not stopped.held


@pytest.mark.parametrize(
    "defect",
    [
        "changed",
        "pause",
        "maintenance",
        "replaced",
        "schedule",
        "busy",
        "selector",
        "stale",
        "unconfirmed",
        "reservation",
    ],
)
def test_unconfirmed_workers_or_device_ownership_never_start(stopped, monkeypatch, defect):
    options, site = stopped.options, stopped.site

    def refusal(*args):
        raise UpgradeError("not idle")

    if defect == "changed":
        options.wait_gpu = 30
        monkeypatch.setattr(
            restart, "wait_for_idle", lambda *args, **kwargs: stopped.state.update(StartedAt="new")
        )
    elif defect == "pause":
        stopped.state["Paused"] = True
    elif defect == "maintenance":
        site.record = {"phase": "frozen"}
    elif defect == "replaced":
        stopped.members["gpu-worker"]["Id"] = "e" * 64
    elif defect == "busy":
        site.services.require_idle_device = refusal
    elif defect == "schedule":
        monkeypatch.setattr(restart, "slurm_idle", lambda: False)
    elif defect == "selector":
        monkeypatch.setattr(restart, "physical_uuid", lambda _: "another")
    elif defect == "stale":
        site.services.require_idle_device = lambda: stopped.state.update(StartedAt="other")
    elif defect == "unconfirmed":
        stopped.state["Status"] = "created"
    elif defect == "reservation":
        monkeypatch.setattr(restart, "require_idle_database", refusal)
    with pytest.raises(UpgradeError):
        restart.recover_gpu(options)
    assert not stopped.calls and not stopped.held


@pytest.mark.parametrize(
    "change",
    [
        "source",
        "target",
        "receipt",
        "install",
        "generation",
        "peer",
        "project",
        "instance",
        "release",
        None,
    ],
)
def test_only_the_active_release_can_supply_the_worker_id(stopped, monkeypatch, tmp_path, change):
    site = stopped.site
    site.services.generation = {"release_sha256": "abc"}
    site.current_pointer = lambda: {"id": "active"}
    site.locked = lambda: ["original"]
    out = tmp_path / "out"
    out.mkdir(mode=0o700)
    op = {
        "decision": "target",
        "target": site.current_pointer(),
        "sha256": "abc",
        "oom": {"score": 0},
        "result": {
            "operation": "uuid",
            "project": "project",
            "phase": "active",
            "site": "site",
            "release": "abc",
        },
    }
    receipt = {
        "schema": 2,
        "id": "uuid",
        "installation": site.digest,
        "identity": site.locked(),
        "output": str(out),
        "output_identity": [out.stat().st_dev, out.stat().st_ino],
        "transition": op,
    }
    if change == "source":
        op["decision"] = "source"
    elif change == "target":
        op["target"] = {"id": "different"}
    elif change == "receipt":
        receipt["output_identity"][1] += 123
    elif change == "install":
        receipt["installation"] = "different"
    elif change == "generation":
        op["sha256"] = "different"
    elif change == "peer":
        op["oom"]["score"] = 1
    elif change == "project":
        op["result"]["project"] = "different"
    elif change == "instance":
        op["result"]["operation"] = "different"
    elif change == "release":
        op["result"]["release"] = "different"
    path = out / "release.json"
    path.write_text(json.dumps(receipt))
    path.chmod(0o600)
    stopped.options.worker_id = None
    stopped.options.release_record = path
    monkeypatch.setattr(restart, "observe_daemon", lambda engine: {"score": 0})
    monkeypatch.setattr(
        restart, "ComposeRelease", lambda site: SimpleNamespace(inventory=site.services.inventory)
    )
    if change:
        with pytest.raises(UpgradeError):
            restart.recover_gpu(stopped.options)
        assert not stopped.calls
    else:
        assert restart.recover_gpu(stopped.options)["phase"] == "started"


@pytest.mark.parametrize("wait", [0, 12])
def test_no_duplicate_dispatch_when_response_was_lost(stopped, monkeypatch, wait):
    stopped.options.wait_gpu = wait
    monkeypatch.setattr(restart, "wait_for_idle", lambda *a, **kw: "idle")

    def dispatch(engine, args, timeout):
        stopped.calls.append(args)
        stopped.state.update(StartedAt="new", Running=True, Status="running")
        raise subprocess.TimeoutExpired("start", timeout)

    monkeypatch.setattr(restart, "command", dispatch)
    with pytest.raises(subprocess.TimeoutExpired):
        restart.recover_gpu(stopped.options)
    assert restart.recover_gpu(stopped.options)["phase"] == "running"
    assert len(stopped.calls) == 1


@pytest.mark.parametrize("seconds", [-1, 86401, 1.5, True])
def test_invalid_readiness_budget_cannot_start_a_worker(stopped, seconds):
    stopped.options.wait_ready = seconds
    with pytest.raises(UpgradeError, match="--wait-ready"):
        restart.recover_gpu(stopped.options)
    assert not stopped.calls


@pytest.fixture
def observing(stopped, clock, monkeypatch):
    site = stopped.site
    site.saved = {"bind": "127.0.0.1"}
    stopped.options.wait_ready = 12
    for role in ("web", "postgres"):
        stopped.members[role]["State"] = stopped.state | {
            "StartedAt": "original",
            "Status": "running",
            "Running": True,
        }

    def inspect(identifier):
        return copy.deepcopy(next(m for m in stopped.members.values() if m["Id"] == identifier))

    def sleep(seconds):
        assert not stopped.held
        clock[0] += seconds

    def healthy(web, bind):
        assert web["Id"] == "web" and bind == "127.0.0.1"
        return {"gpu_evaluation": "available"}

    def evidence(current, members):
        assert stopped.held == {"installation"}
        return ("cluster", "owner", "fingerprint")

    site.services.inspect = inspect
    site.web_gate = lambda *args: {"admission": "open", "gpu_worker_available": True}
    monkeypatch.setattr(restart.time, "sleep", sleep)
    monkeypatch.setattr(restart, "public_health", healthy)
    monkeypatch.setattr(restart, "online_evidence", evidence)
    return stopped


def test_idle_and_online_waits_have_separate_budgets_and_no_duplicate_start(
    observing, clock, monkeypatch, capsys
):
    options = observing.options
    options.wait_gpu = 20

    def wait(*args, **kwargs):
        assert kwargs["deadline"] == 30
        assert isinstance(kwargs["progress"], restart.WaitProgress)
        restart.time.sleep(18)

    def health(web, bind):
        return {"gpu_evaluation": "available" if clock[0] >= 38 else "unavailable"}

    monkeypatch.setattr(restart, "wait_for_idle", wait)
    monkeypatch.setattr(restart, "public_health", health)
    for initial in ("started", "running"):
        assert restart.recover_gpu(options) == {
            "phase": "ready",
            "initial_phase": initial,
            "worker": CID,
            "started": "new",
        }
    captured = capsys.readouterr()
    assert not captured.out and CID not in captured.err
    assert captured.err.count("become idle") == 1
    assert captured.err.count("self-checks") == 2
    assert clock[0] == 38 and observing.calls == [["start", CID]]


def test_ready_progress_reports_only_changes_and_minutes(observing, clock, monkeypatch, capsys):
    observing.options.wait_ready = 82
    monkeypatch.setattr(
        restart,
        "public_health",
        lambda *a: {"gpu_evaluation": "unavailable" if clock[0] < 80 else "available"},
    )
    monkeypatch.setattr(restart, "online_evidence", lambda *a: None if clock[0] < 85 else "ready")
    assert restart.recover_gpu(observing.options)["phase"] == "ready"
    assert observing.calls == [["start", CID]] and clock[0] == 85
    captured = capsys.readouterr()
    assert not captured.out
    assert captured.err.splitlines()[1:] == [
        "Web is not accepting GPU submissions yet. Up to 82s left for --wait-ready.",
        "Web is not accepting GPU submissions yet. Up to 22s left for --wait-ready.",
        "Web reports GPU availability. Waiting to confirm the original worker is idle. Up to 12s left for --wait-ready.",
    ]


@pytest.mark.parametrize("phase", ["self-check", "reserved", "confirmation"])
def test_wait_expiry_never_grants_readiness_or_restarts(observing, phase, clock, monkeypatch):
    if phase == "self-check":
        monkeypatch.setattr(restart, "public_health", lambda *a: {"gpu_evaluation": "unavailable"})
    elif phase == "reserved":
        monkeypatch.setattr(restart, "online_evidence", lambda *a: None)
    else:

        def slow(*args):
            clock[0] += 6
            return "ready"

        monkeypatch.setattr(restart, "online_evidence", slow)
    with pytest.raises(UpgradeError, match="readiness wait expired"):
        restart.recover_gpu(observing.options)
    assert clock[0] == 22 and observing.calls == [["start", CID]]
    assert not observing.held


@pytest.mark.parametrize(
    "change",
    [
        "exit",
        "restart",
        "pause",
        "postgres",
        "web",
        "maintenance",
        "release",
        "selector",
        "installation",
        "owner",
        "admission",
        "no-worker",
        "health",
        "last-inspect",
    ],
)
def test_public_health_alone_cannot_confirm_a_restart(observing, change, monkeypatch):
    def observe(web, bind):
        site = observing.site
        if change == "exit":
            observing.state.update(Running=False, Status="exited")
        elif change == "restart":
            observing.state["StartedAt"] = "later"
        elif change == "pause":
            observing.state["Paused"] = True
        elif change in ("postgres", "web"):
            observing.members[change]["State"]["StartedAt"] = "later"
        elif change == "maintenance":
            site.record = {"phase": "frozen"}
        elif change == "release":
            site.current_pointer = lambda: {"generation": "other"}
        elif change == "selector":
            monkeypatch.setattr(restart, "physical_uuid", lambda *a: "other")
        elif change == "installation":
            site.digest = "other"
        elif change == "owner" and not observing.held:
            identities = iter(["original", "other"])
            monkeypatch.setattr(restart, "online_evidence", lambda *a: next(identities))
        elif change in ("admission", "no-worker"):
            site.web_gate = lambda *a: {
                "admission": "paused" if change == "admission" else "open",
                "gpu_worker_available": change != "no-worker",
            }
        elif change == "health" and observing.held:
            return {"gpu_evaluation": "unavailable"}
        elif change == "last-inspect" and observing.held:
            observing.state["StartedAt"] = "later"
        return {"gpu_evaluation": "available"}

    monkeypatch.setattr(restart, "public_health", observe)
    with pytest.raises(UpgradeError):
        restart.recover_gpu(observing.options)
    assert observing.calls == [["start", CID]] and not observing.held
