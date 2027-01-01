import copy
import fcntl
import json
import os
import subprocess
from http.client import IncompleteRead
from types import MethodType, SimpleNamespace

import pytest

from scripts import compose_gpu_selection as selection
from scripts import compose_site_maintenance as maintenance
from scripts import compose_site_services as services
from scripts import compose_status as monitor
from tests.test_deploy_gpu import synthetic_observer
from tests.test_smi_inventory import row, xml

SECRET = "test-private-marker"
EARLY = b"2026-12-29T22:10:00.000000001Z"
LATE = b"2026-12-29T22:10:00.000000002Z"
READY = b"2026-12-29T22:10:00.000000003Z"
REFRESH = b" gpu_startup_refresh reason=receipt_expiry"
STAGE = b" gpu_startup_passed stage=kernel/vector-reference"


@pytest.mark.parametrize(
    ("before", "after", "empty"),
    [("", "", True), ("", "c1", False), ("c1 c2", "", False), (None, "", None), ("", None, None)],
)
def test_session_check_brackets_status_without_exposing_ids(
    monkeypatch, capsys, tmp_path, before, after, empty
):
    calls = []
    answers = iter([before, after])

    def lookup(command, **options):
        assert command[:3] == ["loginctl", "show-user", str(os.getuid())]
        assert options["check"] and options["timeout"] == 5 and options["capture_output"]
        calls.append("lookup")
        sessions = next(answers)
        if sessions is None:
            raise subprocess.TimeoutExpired(command, 5, stderr=SECRET)
        return SimpleNamespace(
            stdout=f"Linger=yes\nUID={os.getuid()}\nSessions={sessions}\n", stderr=""
        )

    def read(state, **options):
        calls.append("status")
        return {"web": {"evaluation": "unavailable"}}

    monkeypatch.setattr(monitor.subprocess, "run", lookup)
    monkeypatch.setattr(monitor, "status", read)
    args = ["--state", str(tmp_path)]
    assert monitor.main(args) == 0
    assert "user_sessions" not in json.loads(capsys.readouterr().out)
    assert calls == ["status"]
    assert monitor.main([*args, "--user-sessions"]) == 0
    assert calls == ["status", "lookup", "status", "lookup"]
    output = capsys.readouterr()
    assert SECRET not in output.out and not output.err
    report = json.loads(output.out)
    assert report["web"]["evaluation"] == "unavailable"
    summary = report["user_sessions"]
    assert summary["empty_both_times"] is empty
    for key, value in (("before", before), ("after", after)):
        if value is None:
            assert summary[key] is None
        else:
            row = summary[key]
            assert set(row) == {"registered", "checked_at", "linger"}
            assert row["linger"] is True and row["registered"] == len(value.split())
            assert row["checked_at"].endswith("+00:00")


@pytest.mark.parametrize(
    "reason", ["wrong", "missing", "duplicate", "diagnostic", "invalid", "unavailable"]
)
def test_session_probe_never_turns_invalid_output_into_zero(monkeypatch, reason):
    def bad(*args, **options):
        if reason == "unavailable":
            raise OSError(SECRET)
        uid = os.getuid() + int(reason == "wrong")
        lines = [f"UID={uid}", "Linger=no", "Sessions="]
        if reason == "missing":
            lines.pop()
        elif reason == "duplicate":
            lines.append("Sessions=" + SECRET)
        elif reason == "invalid":
            lines[-1] += "?"
        return SimpleNamespace(
            stdout="\n".join(lines), stderr=SECRET if reason == "diagnostic" else ""
        )

    monkeypatch.setattr(monitor.subprocess, "run", bad)
    assert monitor.user_sessions() is None


def service(role):
    return {
        "Id": role + "-id",
        "State": {
            "Status": "running",
            "StartedAt": role + "-start",
            "Running": True,
            "Health": {"Status": "healthy", "Log": [SECRET]},
        },
        "Config": {"Env": ["token=" + SECRET]},
    }


@pytest.fixture
def site(tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    (tmp_path / "prepare.lock").touch(mode=0o600)
    members = {role: service(role) for role in monitor.ROLES - {"gpu-check"}}
    members["bootstrap"]["State"] = {
        "Status": "exited",
        "Running": False,
        "StartedAt": "init",
        "ExitCode": 0,
    }
    members["worker"]["State"]["Health"]["Status"] = "starting"
    metrics = {
        "paused": False,
        "gpu": {"reservations": 1, "private": SECRET},
        "queues": {
            name: {"queued": 3, "running": 1, "private": SECRET}
            for name in ("cpu", "gpu", "unclassified")
        },
        "token": SECRET,
    }
    health = {
        "status": "ok",
        "evaluation": "unavailable",
        "gpu_evaluation": "available",
        "raw": SECRET,
    }

    def logs(*args):
        role = args[-1].removesuffix("-id")
        assert role in ("worker", "gpu-worker")
        assert args == (
            "logs",
            "--timestamps",
            "--since",
            role + "-start",
            "--tail",
            "512",
            role + "-id",
        )
        return SimpleNamespace(
            stdout=EARLY + b" PASS old\n" + LATE + b" PASS second\n",
            stderr=b"\n".join(
                [
                    b"2026-12-28T22:10:00.000000000Z gpu_startup_passed stage=old",
                    EARLY + REFRESH,
                    LATE + b" INFO gpu_startup_passed stage=initial-recovery",
                    SECRET.encode(),
                ]
            ),
        )

    engine = SimpleNamespace(run=logs)
    services = SimpleNamespace(generation=None, inventory=lambda: copy.deepcopy(members))
    prepared = SimpleNamespace(
        engine=engine, services=services, saved={"release_sha256": "b" * 64, "bind": "127.0.0.1"}
    )

    def command(target, args, timeout):
        assert target is engine and timeout == 15
        assert args == ["exec", "web-id", "python", "manage.py", "judge_metrics"]
        return json.dumps(metrics).encode()

    monkeypatch.setattr(monitor, "SiteMaintenance", lambda *_: prepared)
    monkeypatch.setattr(monitor, "public_health", lambda *_: health)
    monkeypatch.setattr(monitor, "command", command)
    return SimpleNamespace(
        state=tmp_path, members=members, prepared=prepared, metrics=metrics, health=health
    )


def test_verified_observation_keeps_web_availability_independent_of_logs(site, capsys):
    site.prepared.services.generation = {"release_sha256": "a" * 64}
    assert monitor.main(["--state", str(site.state)]) == 0
    output = capsys.readouterr()
    assert not output.err and SECRET not in output.out
    report = json.loads(output.out)
    assert report["release_sha256"] == "a" * 64
    assert report["web"] == {"evaluation": "unavailable", "gpu_evaluation": "available"}
    assert report["services"]["worker"] == {
        "state": "running",
        "health": "starting",
        "checks_logged": 2,
        "last_recheck": None,
    }
    assert report["services"]["gpu-worker"]["checks_logged"] == 1
    assert report["services"]["gpu-worker"]["last_refresh"] == {
        "started_at": EARLY.decode(),
        "ready_at": None,
    }
    assert report["services"]["bootstrap"] == {"state": "exited", "exit_code": 0}
    assert report["metrics"]["gpu_reserved"] == 1
    assert report["metrics"]["queues"]["gpu"] == {"queued": 3, "running": 1}


@pytest.mark.parametrize("reverse", [False, True])
def test_gpu_refresh_orders_both_pipes_and_keeps_web_status_independent(site, monkeypatch, reverse):
    old = b"2026-12-28T00:00:00.000000000Z"
    a = b"\n".join([old + STAGE, EARLY + REFRESH, READY + b" gpu_worker_ready"])
    b = b"\n".join([old + b" gpu_worker_ready", LATE + STAGE, READY + b" " + SECRET.encode()])
    original = site.prepared.engine.run
    reads = []

    def logs(*args):
        fixture = original(*args)
        if args[-1] == "gpu-worker-id":
            reads.append(args)
            return SimpleNamespace(stdout=b if reverse else a, stderr=a if reverse else b)
        return fixture

    monkeypatch.setattr(site.prepared.engine, "run", logs)
    site.health["gpu_evaluation"] = "unavailable"
    report = monitor.status(site.state)
    assert len(reads) == 1
    gpu = report["services"]["gpu-worker"]
    assert gpu["checks_logged"] == 1
    assert gpu["last_refresh"] == {"started_at": EARLY.decode(), "ready_at": READY.decode()}
    assert "last_refresh" not in report["services"]["worker"]
    assert report["web"]["gpu_evaluation"] == "unavailable"
    assert SECRET not in json.dumps(report)


def test_gpu_starts_a_new_round_without_reusing_an_older_ready_line():
    output = b"\n".join(
        [
            EARLY + REFRESH,
            LATE + STAGE,
            READY + b" gpu_worker_ready",
            b"2026-12-30T00:00:00.000000000Z" + REFRESH,
        ]
    )
    assert monitor.gpu_log_summary(output) == {
        "checks_logged": 0,
        "last_refresh": {"started_at": "2026-12-30T00:00:00.000000000Z", "ready_at": None},
    }


def test_initial_or_rotated_gpu_logs_do_not_imply_a_refresh():
    output = b"\n".join(
        [
            EARLY + STAGE,
            LATE + b" gpu_worker_ready",
            READY + b" diagnostics" + REFRESH,
            READY + STAGE + b" " + SECRET.encode(),
            READY + REFRESH + b"\r",
            READY + b" 2000-01-01T00:00:00.000000000Z" + REFRESH,
            b"2026-02-30T00:00:00.000000000Z" + REFRESH,
            b"2026-02-30T00:00:00.000000000Z" + STAGE,
            STAGE,
        ]
    )
    assert monitor.gpu_log_summary(output) == {"checks_logged": 1, "last_refresh": None}


@pytest.mark.parametrize(
    "extra",
    [
        EARLY + STAGE,
        EARLY + REFRESH,
        EARLY + b" gpu_worker_ready",
        LATE + b" gpu_worker_ready\n" + READY + b" gpu_worker_ready",
        LATE + b" gpu_worker_ready\n" + READY + STAGE,
    ],
)
def test_ambiguous_gpu_refresh_does_not_guess_progress(extra):
    assert monitor.gpu_log_summary(EARLY + REFRESH + b"\n" + extra) == {
        "checks_logged": None,
        "last_refresh": None,
    }


def test_stopped_gpu_worker_cannot_show_an_earlier_refresh():
    gpu = service("gpu-worker")
    gpu["State"].update(Status="exited", Running=False, ExitCode=1)
    report = monitor.service_summary(None, "gpu-worker", gpu)
    assert report["last_refresh"] is None and report["checks_logged"] is None


@pytest.mark.parametrize("event", ["started", "passed"])
def test_cpu_recheck_uses_docker_time_and_keeps_startup_count(site, monkeypatch, event):
    earlier = b"passed" if event == "started" else b"started"
    output = SimpleNamespace(
        stdout=(
            b"2026-12-28T23:10:00.000000000Z PASS first\n"
            + LATE
            + b" wasi_recheck_"
            + event.encode()
            + b" checks=140\n"
            + LATE
            + b" "
            + SECRET.encode()
            + b"\n"
        ),
        stderr=EARLY + b" wasi_recheck_" + earlier + b" checks=139\n",
    )
    original = site.prepared.engine.run
    reads = []

    def logs(*args):
        fixture = original(*args)
        if args[-1] == "worker-id":
            reads.append(args)
            return output
        return fixture

    monkeypatch.setattr(site.prepared.engine, "run", logs)
    report = monitor.status(site.state)
    assert len(reads) == 1
    worker = report["services"]["worker"]
    assert worker["checks_logged"] == 1
    assert worker["last_recheck"] == {"event": event, "checks": 140, "logged_at": LATE.decode()}
    assert report["web"]["evaluation"] == "unavailable"
    assert "last_recheck" not in report["services"]["gpu-worker"]
    assert SECRET not in json.dumps(report)


@pytest.mark.parametrize(
    "line",
    [
        b"",
        b"wasi_recheck_passed checks=140",
        b"2026-02-30T01:02:03.123456789Z wasi_recheck_passed checks=140",
        EARLY + b" prefix wasi_recheck_passed checks=140",
        EARLY + b" wasi_recheck_passed checks=140 " + SECRET.encode(),
        EARLY + b" wasi_recheck_passed checks=140\r",
        EARLY + b" wasi_recheck_passed checks=0",
        EARLY + b" wasi_recheck_passed checks=" + b"1" * 5000,
        EARLY + b" wasi_recheck_started checks=140\n" + EARLY + b" wasi_recheck_passed checks=140",
    ],
)
def test_missing_or_ambiguous_cpu_recheck_does_not_affect_admission(site, monkeypatch, line):
    output = SimpleNamespace(stdout=line, stderr=b"")
    monkeypatch.setattr(site.prepared.engine, "run", lambda *args: output)
    site.health["evaluation"] = "available"
    report = monitor.status(site.state)
    worker = report["services"]["worker"]
    assert worker["last_recheck"] is None and worker["checks_logged"] == 0
    assert report["web"]["evaluation"] == "available"
    assert SECRET not in json.dumps(report)


def test_rotated_cpu_logs_can_show_only_the_pass_line():
    line = LATE + b" wasi_recheck_passed checks=140\n"
    assert monitor.cpu_log_summary(line) == {
        "checks_logged": 0,
        "last_recheck": {"event": "passed", "checks": 140, "logged_at": LATE.decode()},
    }


def test_stopped_worker_cannot_report_a_previous_run():
    worker = service("worker")
    worker["State"].update(Status="exited", Running=False, ExitCode=1)
    report = monitor.service_summary(None, "worker", worker)
    assert report["last_recheck"] is None and report["checks_logged"] is None


def test_disabled_gpu_and_paused_cpu_keep_partial_diagnostics(site, monkeypatch):
    del site.members["gpu-worker"]
    site.health["gpu_evaluation"] = "unavailable"
    site.metrics["paused"] = True

    def missing_log(*args):
        raise monitor.SandboxUnavailable(SECRET)

    monkeypatch.setattr(site.prepared.engine, "run", missing_log)
    report = monitor.status(site.state)
    assert report["release_sha256"] == "b" * 64 and report["metrics"]["paused"]
    assert "gpu-worker" not in report["services"]
    assert report["services"]["worker"]["checks_logged"] is None
    assert report["services"]["worker"]["last_recheck"] is None
    assert report["web"]["evaluation"] == "unavailable"


@pytest.mark.parametrize("value", [None, SECRET, True, -1, 0.5])
def test_malformed_reports_cannot_leak_values_or_claim_an_empty_queue(site, value):
    site.health["evaluation"] = value
    site.metrics["queues"]["cpu"]["running"] = value
    report = monitor.status(site.state)
    assert report["web"] is None and report["metrics"] is None
    assert SECRET not in json.dumps(report)


def test_exited_web_is_not_contacted(site, monkeypatch):
    def unexpected(*args):
        pytest.fail("The original Web service is down")

    monkeypatch.setattr(monitor, "command", unexpected)
    monkeypatch.setattr(monitor, "public_health", unexpected)
    site.members["web"]["State"].update(Running=False, Status="exited", ExitCode=2)
    report = monitor.status(site.state)
    assert report["web"] is None and report["metrics"] is None
    assert report["services"]["web"]["exit_code"] == 2


def test_interrupted_http_does_not_hide_work_in_the_queue(site, monkeypatch):
    def interrupted(*args):
        raise IncompleteRead(SECRET.encode())

    monkeypatch.setattr(monitor, "public_health", interrupted)
    report = monitor.status(site.state)
    assert report["web"] is None
    assert report["metrics"]["queues"]["cpu"]["running"] == 1
    assert SECRET not in json.dumps(report)


def test_failed_queue_read_cannot_hide_the_web_result(site, monkeypatch):
    def interrupted(*args):
        raise monitor.UpgradeError(SECRET)

    monkeypatch.setattr(monitor, "command", interrupted)
    report = monitor.status(site.state)
    assert report["web"]["gpu_evaluation"] == "available"
    assert report["metrics"] is None
    assert SECRET not in json.dumps(report)


@pytest.mark.parametrize(
    "change", ["missing", "replaced", "restarted", "unknown-role", "invalid-state"]
)
def test_changing_services_discard_the_entire_report(site, change, monkeypatch, capsys):
    def during_read(*_args):
        if change == "missing":
            del site.members["worker"]
        elif change == "replaced":
            site.members["web"]["Id"] = SECRET
        elif change == "restarted":
            site.members["gpu-worker"]["State"]["StartedAt"] = SECRET
        return site.health

    if change == "unknown-role":
        site.members[SECRET] = service(SECRET)
    if change == "invalid-state":
        site.members["worker"]["State"]["Status"] = SECRET
    monkeypatch.setattr(monitor, "public_health", during_read)
    assert monitor.main(["--state", str(site.state)]) == 1
    output = capsys.readouterr()
    assert not output.out and output.err and SECRET not in output.err


def test_maintenance_and_missing_lock_never_create_or_query_services(site, monkeypatch, capsys):
    def unexpected(*args):
        pytest.fail("Must not attempt inspection")

    monkeypatch.setattr(monitor, "SiteMaintenance", unexpected)
    lock = site.state / "prepare.lock"
    args = ["--state", str(site.state)]
    with lock.open("rb") as other:
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert monitor.main(args) == 1
    (site.state / "maintenance.json").write_text(SECRET)
    assert monitor.main(args) == 1
    lock.unlink()
    assert monitor.main(args) == 1 and not lock.exists()
    output = capsys.readouterr()
    assert not output.out and SECRET not in output.err


@pytest.mark.parametrize(
    "engine_id,socket_identity,reason",
    [
        ("different", (10, 11), "Docker engine changed"),
        ("different", (10, 12), "Docker engine changed"),
        ("original", (10, 12), "Docker socket changed"),
        ("original", (12, 11), "Docker socket changed"),
    ],
)
def test_restart_diagnosis_stops_before_inspecting_services(
    tmp_path, monkeypatch, capsys, engine_id, socket_identity, reason
):
    tmp_path.chmod(0o700)
    (tmp_path / "prepare.lock").touch(mode=0o600)
    saved = {"socket": SECRET, "engine_id": "original", "socket_identity": [10, 11]}
    monkeypatch.setattr(maintenance, "prepared_installation", lambda path: (saved, b"test", {}))
    engine = SimpleNamespace(identity=socket_identity, verify=lambda: {"ID": engine_id})
    monkeypatch.setattr(maintenance, "LocalEngine", lambda path: engine)

    def unexpected(*args, **kwargs):
        pytest.fail("The original Docker binding was lost")

    monkeypatch.setattr(maintenance, "Bootstrap", unexpected)
    monkeypatch.setattr(monitor, "occupancy", unexpected)
    for extra in ([], ["--gpu-occupancy", "--slurm"]):
        assert monitor.main(["--state", str(tmp_path), *extra]) == 1
        output = capsys.readouterr()
        assert not output.out
        assert reason in output.err and "#compose-status" in output.err
        assert SECRET not in output.err and str(tmp_path) not in output.err
    assert [entry.name for entry in tmp_path.iterdir()] == ["prepare.lock"]


def test_default_and_cpu_only_reports_never_probe_hardware_or_slurm(site, monkeypatch, capsys):
    def unexpected(*_args):
        pytest.fail("Unexpected host query")

    monkeypatch.setattr(monitor, "query", unexpected)
    monkeypatch.setattr(monitor, "slurm_idle", unexpected)
    site.prepared.services.saved = {"gpu": SECRET}
    assert "gpu_occupancy" not in monitor.status(site.state)
    args = ["--state", str(site.state), "--slurm"]
    with pytest.raises(SystemExit, match="2"):
        monitor.main(args)
    assert "--slurm requires --gpu-occupancy" in capsys.readouterr().err
    del site.members["gpu-worker"]
    site.prepared.services.saved["gpu"] = None
    assert monitor.main([*args, "--gpu-occupancy"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["gpu_occupancy"] == {"configured": False, "devices": []}
    assert result["metrics"]["paused"] is False


@pytest.fixture
def cards(site, monkeypatch):
    first, active = synthetic_observer(), synthetic_observer()
    active["target"]["index"] = 1
    active["minor"] = 3
    a, b = first["target"]["uuid"], active["target"]["uuid"]
    prepared = site.prepared
    prepared.saved["gpu"] = a
    prepared.services.saved = prepared.saved | {"gpu": b}
    prepared.services.original_gpu = lambda: copy.deepcopy(active)
    prepared.services.require_idle_device = MethodType(
        services.SiteServices.require_idle_device, prepared.services
    )
    prepared.services.release = {
        "gpu": {"driver": {"driver_version": "590.48.01"}, "management": active["library"]}
    }
    prepared.services.generation = {"release_sha256": "a" * 64, "id": SECRET}
    prepared.digest = "c" * 64
    prepared.current_pointer = lambda: {"id": SECRET}
    monkeypatch.setattr(monitor, "current_generation", lambda *_: prepared.services.generation)
    monkeypatch.setattr(
        monitor, "prepared_installation", lambda _: (None, None, {"installation": "c" * 64})
    )
    data = SimpleNamespace(
        a=a,
        b=b,
        lines=f"1, {b}\n0, {a}\n",
        active=active,
        inventories={a: xml(first), b: xml(active, row(537829, "G"))},
    )

    def device_list(*args):
        assert args == ("--query-gpu=index,uuid", "--format=csv,noheader")
        with (site.state / "prepare.lock").open("rb") as other:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return data.lines

    def inventory(*args):
        assert args == ("-i", args[1], "-q", "-x")
        return data.inventories[args[1]].decode()

    monkeypatch.setattr(monitor, "query", device_list)
    monkeypatch.setattr(monitor, "slurm_idle", lambda: pytest.fail("Slurm was not requested"))
    for module in (services, selection):
        monkeypatch.setattr(module, "identify", lambda d: {a: first, b: active}[d]["target"])
        monkeypatch.setattr(module, "query", inventory)
    return data


@pytest.mark.parametrize("slurm", [True, False, None])
def test_occupancy_uses_current_selection_and_full_process_list(
    site, cards, monkeypatch, capsys, slurm
):
    def scheduler():
        with (site.state / "prepare.lock").open("rb") as other:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if slurm is None:
            raise ValueError(SECRET)
        return slurm

    monkeypatch.setattr(monitor, "slurm_idle", scheduler)
    site.health["gpu_evaluation"] = "unavailable"
    assert monitor.main(["--state", str(site.state), "--gpu-occupancy", "--slurm"]) == 0
    output = capsys.readouterr()
    assert not output.err
    for private in (SECRET, cards.a, cards.b, "537829", "private name", "synthetic-unused-device"):
        assert private not in output.out
    result = json.loads(output.out)
    assert result["gpu_occupancy"] == {
        "configured": True,
        "slurm_idle": slurm,
        "devices": [
            {"index": 0, "selected": False, "occupied": False},
            {"index": 1, "selected": True, "occupied": True},
        ],
    }
    assert result["web"]["gpu_evaluation"] == "unavailable"
    assert result["metrics"]["gpu_reserved"] == 1


def test_bad_process_table_affects_only_one_card(site, cards):
    cards.inventories[cards.a] = SECRET.encode()
    result = monitor.status(site.state, gpu_occupancy=True)["gpu_occupancy"]
    assert "slurm_idle" not in result
    assert [d["occupied"] for d in result["devices"]] == [None, True]
    cards.inventories[cards.a] = xml(
        {"target": cards.active["target"] | {"uuid": cards.a}, "minor": 0}, row(18)
    )
    cards.inventories[cards.b] = xml(cards.active, row("bad"))
    result = monitor.status(site.state, gpu_occupancy=True)["gpu_occupancy"]
    assert [d["occupied"] for d in result["devices"]] == [True, None]


@pytest.mark.parametrize(
    "lines",
    [
        "",
        "0, {a}",
        "1, {b}\n1, {a}",
        "1, {b}\n2, {b}",
        "1, {a}\n0, {b}",
        "１, {b}",
        "1, {b}, extra",
        "1, {b}\n0, invalid",
    ],
)
def test_ambiguous_gpu_map_does_not_report_free_cards(site, cards, lines):
    cards.lines = lines.format(a=cards.a, b=cards.b)
    report = monitor.status(site.state, gpu_occupancy=True)
    assert report["gpu_occupancy"]["devices"] is None
    assert report["web"]["gpu_evaluation"] == "available"


@pytest.mark.parametrize("second", ["removed", "timeout"])
def test_recheck_gpu_map_after_sampling(site, cards, monkeypatch, second):
    def recheck(*args):
        if second == "timeout":
            raise monitor.SandboxUnavailable(SECRET)
        return f"1, {cards.b}"

    def initial(*args):
        monkeypatch.setattr(monitor, "query", recheck)
        return cards.lines

    monkeypatch.setattr(monitor, "query", initial)
    monkeypatch.setattr(monitor, "slurm_idle", lambda: False)
    report = monitor.status(site.state, gpu_occupancy=True, slurm=True)
    assert report["gpu_occupancy"] == {"configured": True, "devices": None, "slurm_idle": False}


@pytest.mark.parametrize(
    "change", ["maintenance", "lock", "installation", "pointer", "generation", "binding", "restart"]
)
def test_gpu_query_discards_stale_status(site, cards, monkeypatch, capsys, change):
    def during_query():
        if change == "maintenance":
            (site.state / "maintenance.json").write_text(SECRET)
        elif change == "lock":
            lock = site.state / "prepare.lock"
            lock.rename(site.state / "old")
            lock.touch(mode=0o600)
        elif change == "installation":
            monkeypatch.setattr(
                monitor, "prepared_installation", lambda _: (None, None, {"installation": SECRET})
            )
        elif change == "pointer":
            site.prepared.current_pointer = lambda: None
        elif change == "generation":
            monkeypatch.setattr(monitor, "current_generation", lambda *_: None)
        elif change == "binding":
            cards.active["target"]["index"] = 2
        else:
            site.members["gpu-worker"]["State"]["StartedAt"] = SECRET
        return True

    monkeypatch.setattr(monitor, "slurm_idle", during_query)
    assert monitor.main(["--state", str(site.state), "--gpu-occupancy", "--slurm"]) == 1
    output = capsys.readouterr()
    assert not output.out and output.err and SECRET not in output.err
