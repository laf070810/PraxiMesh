"""Read a prepared PostgreSQL Compose site's service, admission and queue status."""

import argparse
import json
import os
import re
import subprocess
import sys
from http.client import HTTPException
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from judge.sandbox import SandboxUnavailable  # noqa: E402
from scripts.compose_readiness import public_health  # noqa: E402
from scripts.compose_site_maintenance import SiteMaintenance  # noqa: E402
from scripts.compose_site_services import command  # noqa: E402
from scripts.compose_upgrade_resources import UpgradeError, locked_directory  # noqa: E402

UNAVAILABLE = (OSError, ValueError, SandboxUnavailable, subprocess.SubprocessError)
STATES = {"created", "running", "paused", "restarting", "removing", "exited", "dead"}
ROLES = {"postgres", "bootstrap", "worker", "web", "gpu-worker", "gpu-check", "tutor"}


def logged_checks(engine, role, info):
    """Count only visible startup markers. A rotated log is never evidence of readiness."""
    if not info["State"]["Running"]:
        return None
    try:
        result = engine.run(
            "logs", "--since", info["State"]["StartedAt"], "--tail", "512", info["Id"]
        )
    except UNAVAILABLE:
        return None
    output = result.stdout + b"\n" + result.stderr
    if role == "worker":
        return sum(line.startswith(b"PASS ") for line in output.splitlines())
    # A long-lived worker refreshes its own receipt without restarting Docker.
    current = output.rsplit(b"gpu_startup_refresh ", 1)[-1]
    return sum(b"gpu_startup_passed stage=" in line for line in current.splitlines())


def service_summary(engine, role, info):
    state = info["State"]
    status = state["Status"]
    health = state.get("Health", {}).get("Status")
    if status not in STATES or health not in {None, "starting", "healthy", "unhealthy"}:
        raise UpgradeError("Unknown Docker service state.")
    row = {"state": status}
    if health:
        row["health"] = health
    if status == "exited" and type(state.get("ExitCode")) is int:
        row["exit_code"] = state["ExitCode"]
    if role in {"worker", "gpu-worker"}:
        row["checks_logged"] = logged_checks(engine, role, info)
    return row


def admission(web, bind):
    try:
        health = public_health(web, bind)
        result = {key: health[key] for key in ("evaluation", "gpu_evaluation")}
        if health["status"] == "ok" and all(
            value in ("available", "unavailable") for value in result.values()
        ):
            return result
    except (*UNAVAILABLE, KeyError, TypeError, AttributeError, HTTPException):
        pass
    return None


def count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Invalid queue count.")
    return value


def queue_summary(engine, web):
    try:
        raw = command(engine, ["exec", web["Id"], "python", "manage.py", "judge_metrics"], 15)
        metrics = json.loads(raw)
        if type(metrics["paused"]) is not bool:
            return None
        queues = {
            name: {key: count(metrics["queues"][name][key]) for key in ("queued", "running")}
            for name in ("cpu", "gpu", "unclassified")
        }
        return {
            "paused": metrics["paused"],
            "queues": queues,
            "gpu_reserved": count(metrics["gpu"]["reservations"]),
        }
    except (*UNAVAILABLE, KeyError, TypeError):
        return None


def identity(members):
    return {
        role: (info["Id"], info["State"]["StartedAt"], info["State"]["Status"])
        for role, info in members.items()
    }


def observe(site):
    services = site.services
    active = services.generation or site.saved
    digest = active["release_sha256"]
    members = services.inventory()
    if not re.fullmatch("[a-f0-9]{64}", digest) or not members.keys() <= ROLES:
        raise UpgradeError("Unknown release or service.")
    original = identity(members)
    report = {
        "release_sha256": digest,
        "services": {
            role: service_summary(site.engine, role, info) for role, info in members.items()
        },
        "web": None,
        "metrics": None,
    }
    web = members["web"]
    if web["State"]["Status"] == "running":
        report["web"] = admission(web, site.saved["bind"])
        report["metrics"] = queue_summary(site.engine, web)
    if original != identity(services.inventory()):
        raise UpgradeError("Services changed while reading status.")
    return report


def status(state):
    with locked_directory(state, lock_name="prepare.lock") as locked:
        if os.path.lexists(state / "maintenance.json"):
            raise UpgradeError("Maintenance is pending.")
        site = SiteMaintenance(state, locked)
        report = observe(site)
        locked()
        return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True, help="Absolute private site directory")
    args = parser.parse_args(argv)
    try:
        report = status(args.state)
    except BlockingIOError:
        print("Site busy. Retry after the current Compose operation.", file=sys.stderr)
        return 1
    except Exception:
        # Docker output and configuration errors may include private site data.
        print(
            "Cannot verify this installation. Check the original directory, daemon, "
            "maintenance state and services. See docs/deployment/operations.md#compose-status.",
            file=sys.stderr,
        )
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
