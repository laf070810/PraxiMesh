import copy
import fcntl
import json
from http.client import IncompleteRead
from types import SimpleNamespace

import pytest

from scripts import compose_status as monitor

SECRET = "test-private-marker"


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
        assert args == ("logs", "--since", role + "-start", "--tail", "512", role + "-id")
        return SimpleNamespace(
            stdout=b"PASS old\nPASS second\n",
            stderr=(
                b"gpu_startup_passed stage=old\ngpu_startup_refresh reason=receipt_expiry\n"
                b"INFO gpu_startup_passed stage=initial-recovery\n" + SECRET.encode()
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
    }
    assert report["services"]["gpu-worker"]["checks_logged"] == 1
    assert report["services"]["bootstrap"] == {"state": "exited", "exit_code": 0}
    assert report["metrics"]["gpu_reserved"] == 1
    assert report["metrics"]["queues"]["gpu"] == {"queued": 3, "running": 1}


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
