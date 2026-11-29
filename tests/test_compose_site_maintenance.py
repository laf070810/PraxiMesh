import fcntl
import json
import os
import subprocess
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from scripts.compose_readiness import worker_evidence
from scripts.compose_site_maintenance import SiteMaintenance
from scripts.compose_site_services import SiteServices
from scripts.compose_upgrade_resources import UpgradeError
from scripts.deploy import Deployment
from scripts.prepare_compose import compose_launcher


def test_guarded_launcher_checks_original_lock_and_persistent_marker_for_ordinary_commands(
    tmp_path,
):
    state = tmp_path / "private site"
    state.mkdir(mode=0o700)
    lock = state / "prepare.lock"
    lock.touch(mode=0o600)
    tool = tmp_path / "docker"
    tool.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\"\n")
    tool.chmod(0o700)
    saved = {"socket": "/private/docker.sock", "bootstrap": {"instance": "coriginal"}, "gpu": None}
    launcher = state / "compose.sh"
    launcher.write_bytes(compose_launcher(saved, state, guarded=True))

    def run():
        return subprocess.run(
            ["sh", str(launcher), "up", "-d"],
            env={"PATH": str(tmp_path) + ":" + os.environ["PATH"]},
            capture_output=True,
        )

    with lock.open() as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        assert run().returncode != 0
    marker = state / "maintenance.json"
    marker.symlink_to(tmp_path / "absent")
    assert run().returncode != 0
    marker.unlink()
    marker.write_text("{}")
    assert run().returncode != 0
    marker.unlink()
    result = run()
    assert result.returncode == 0 and result.stdout.decode().splitlines()[-4:] == [
        "--file",
        str(state / "compose.json"),
        "up",
        "-d",
    ]


def test_mount_order_is_stable_but_a_different_source_or_command_is_not():
    info = {
        "Id": "1" * 64,
        "Config": {"Cmd": ["postgres"]},
        "HostConfig": {"ReadonlyRootfs": True},
        "Mounts": [
            {"Destination": "/b", "Source": "original"},
            {"Destination": "/a", "Source": "x"},
        ],
        "State": {"StartedAt": "original", "Running": True},
    }
    original = SiteServices.snapshot(info)
    info["Mounts"].reverse()
    assert SiteServices.snapshot(info) == original
    info["Mounts"][1]["Source"] = "replacement"
    assert SiteServices.snapshot(info)["runtime"] != original["runtime"]


@pytest.mark.parametrize(
    "age,prior,ready,expected",
    [
        (1, False, True, True),
        (1, True, True, False),
        (31, False, True, False),
        (30, False, True, False),
        (-1, False, True, False),
        (1, False, False, False),
    ],
)
def test_source_cpu_readiness_is_bound_to_actual_start_and_fresh_heartbeat(
    age, prior, ready, expected
):
    import hashlib

    now = datetime.now(UTC)
    start = now - timedelta(seconds=0.5 if prior else 60)
    fingerprint = hashlib.sha256(b"wasi:bundle:policy").hexdigest()
    services = SimpleNamespace(
        release={"judge": {"bundle_sha256": "bundle", "policy_sha256": "policy"}}
    )
    seen = []

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, _, params):
            seen.append(params)
            return SimpleNamespace(
                fetchone=lambda: (ready, now - timedelta(seconds=age), now, fingerprint)
            )

    db = SimpleNamespace(connection=lambda name: Connection())
    container = {
        "Id": "1" * 64,
        "State": {
            "Running": True,
            "Paused": False,
            "Restarting": False,
            "StartedAt": start.isoformat(),
        },
        "Config": {"Hostname": "original-worker"},
    }
    value = worker_evidence(services, "worker", container, db, "db", "pause")
    generation = {"worker": "original-worker", "database": "db", "manifest": services.release}
    host = SimpleNamespace(inspect=lambda name: container, database=db)
    assert bool(value) == expected and Deployment.ready(host, generation) == expected
    assert seen == [("original-worker",), ("original-worker",)]

    for flag in ("Paused", "Restarting"):
        container["State"][flag] = True
        assert not Deployment.ready(host, generation)
        container["State"][flag] = False
    assert len(seen) == 2


def test_unconfirmed_source_restart_cannot_become_an_acknowledged_startup():
    site = SiteMaintenance.__new__(SiteMaintenance)
    role = "worker"
    site.record = {
        "services": {role: {"id": "a" * 64, "running": True, "started": "before"}},
        "starts": {role: {"previous": "before"}},
        "stops": [role],
    }
    site.original = lambda _: {"State": {"Running": True, "StartedAt": "before"}}
    site.save = lambda: pytest.fail("an ambiguous startup was acknowledged")
    with pytest.raises(UpgradeError, match="new startup"):
        site.start_original(role)
    assert json.loads(json.dumps(site.record))["starts"][role] == {"previous": "before"}


def test_resume_current_keeps_pause_if_original_worker_exits_during_observation():
    service = SiteMaintenance.__new__(SiteMaintenance)
    service.record = None
    identifiers = {r: (str(i) * 64) for i, r in enumerate(("web", "worker", "postgres"), 1)}

    def container(role, running=True):
        return {
            "Id": identifiers[role],
            "State": {"Running": running, "StartedAt": "actual"},
            "Config": {},
            "HostConfig": {},
            "Mounts": [],
        }

    inv = {r: container(r) for r in identifiers}
    observed = []
    service.services = SimpleNamespace(
        inventory=lambda: inv,
        snapshot=SiteServices.snapshot,
        inspect=lambda i: next(v for v in inv.values() if v["Id"] == i),
    )
    service.web_gate = lambda info, action, *args: (
        observed.append(action) or {"token": "original", "admission": "paused"}
    )

    def wait(roles, inspect, token, starts):
        assert token == "original" and roles == starts == ["worker"]
        assert inspect("worker")["Id"] == identifiers["worker"]
        inv["worker"] = container("worker", False)
        inspect("worker")

    service.observe_workers = wait
    with pytest.raises(UpgradeError, match="current Compose service"):
        service.resume_current("original")
    assert observed == ["status"]
