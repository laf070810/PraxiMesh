"""Read a prepared PostgreSQL Compose site's service, admission and queue status."""

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from judge.gpu_device_lock import GPU_UUID  # noqa: E402
from judge.gpu_monitor import query  # noqa: E402
from judge.sandbox import SandboxUnavailable  # noqa: E402
from scripts.compose_generation import current_generation  # noqa: E402
from scripts.compose_gpu_availability import slurm_idle  # noqa: E402
from scripts.compose_gpu_selection import GPUOccupied, idle_observer  # noqa: E402
from scripts.compose_log_history import STAMP  # noqa: E402
from scripts.compose_postgres_backup import prepared_installation  # noqa: E402
from scripts.compose_readiness import public_health  # noqa: E402
from scripts.compose_site_maintenance import DockerBindingError, SiteMaintenance  # noqa: E402
from scripts.compose_site_services import command  # noqa: E402
from scripts.compose_upgrade_resources import UpgradeError, locked_directory  # noqa: E402

UNAVAILABLE = (OSError, ValueError, SandboxUnavailable, subprocess.SubprocessError)
STATES = {"created", "running", "paused", "restarting", "removing", "exited", "dead"}
ROLES = {"postgres", "bootstrap", "worker", "web", "gpu-worker", "gpu-check", "tutor"}
RECHECK = re.compile(rb"wasi_recheck_(started|passed) checks=([1-9][0-9]{0,4})")
GPU_STAGE = re.compile(rb"gpu_startup_passed stage=[A-Za-z0-9_./-]+")


def timestamped_lines(output):
    """Keep Docker's fixed-width UTC timestamps, including all nine fractional digits."""
    for line in output.split(b"\n"):
        prefix = STAMP.match(line)
        if not prefix:
            continue
        stamp = prefix[0][:-1].decode("ascii")
        try:
            datetime.fromisoformat(stamp)
        except ValueError:
            continue
        yield stamp, line[prefix.end() :]


def cpu_log_summary(output):
    """Keep startup progress separate from the last visible idle recheck event."""
    checks = 0
    latest = None
    event = None
    for stamp, message in timestamped_lines(output):
        if message.startswith(b"PASS "):
            checks += 1
            continue
        marker = RECHECK.fullmatch(message)
        if not marker:
            continue
        if latest is None or stamp > latest:
            latest = stamp
            event = {
                "event": marker[1].decode("ascii"),
                "checks": int(marker[2]),
                "logged_at": stamp,
            }
        elif stamp == latest:
            event = None
    return {"checks_logged": checks, "last_recheck": event}


def gpu_log_summary(output):
    """Separate the current startup from previous rounds in the same container."""
    starts, passed, ready = [], [], []
    for stamp, message in timestamped_lines(output):
        message = message.removeprefix(b"INFO ")
        if message == b"gpu_startup_refresh reason=receipt_expiry":
            starts.append(stamp)
        elif message == b"gpu_worker_ready":
            ready.append(stamp)
        elif GPU_STAGE.fullmatch(message):
            passed.append(stamp)

    # Initial startup and a rotated log can both contain a ready line alone.
    if not starts:
        return {"checks_logged": len(passed), "last_refresh": None}
    start = max(starts)
    if starts.count(start) > 1 or start in passed or start in ready:
        return {"checks_logged": None, "last_refresh": None}
    current = [stamp for stamp in passed if stamp > start]
    completed = [stamp for stamp in ready if stamp > start]
    if len(completed) > 1 or (completed and current and max(current) > completed[0]):
        return {"checks_logged": None, "last_refresh": None}
    return {
        "checks_logged": len(current),
        "last_refresh": {"started_at": start, "ready_at": completed[0] if completed else None},
    }


def logged_checks(engine, role, info):
    """Use only visible markers. A rotated log is never evidence of readiness."""
    detail = "last_recheck" if role == "worker" else "last_refresh"
    missing = {"checks_logged": None, detail: None}
    if not info["State"]["Running"]:
        return missing
    try:
        result = engine.run(
            "logs",
            "--timestamps",
            "--since",
            info["State"]["StartedAt"],
            "--tail",
            "512",
            info["Id"],
        )
    except UNAVAILABLE:
        return missing
    output = result.stdout + b"\n" + result.stderr
    if role == "worker":
        return cpu_log_summary(output)
    return gpu_log_summary(output)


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
        row.update(logged_checks(engine, role, info))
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


def device_map():
    """Resolve host indices without relying on row order or publishing physical UUIDs."""
    devices = {}
    seen = set()
    for line in query("--query-gpu=index,uuid", "--format=csv,noheader").splitlines():
        index, _, raw = line.partition(",")
        device = raw.strip()
        if (
            not re.fullmatch(r"0|[1-9][0-9]{0,2}", index)
            or not GPU_UUID.fullmatch(device)
            or int(index) in devices
            or device.lower() in seen
        ):
            raise ValueError("Ambiguous GPU inventory.")
        devices[int(index)] = device
        seen.add(device.lower())
    return devices


def occupied(services, index, device):
    try:
        if device == services.saved["gpu"]:
            services.require_idle_device()
        elif idle_observer(device, services.release)["target"]["index"] != index:
            return None
    except GPUOccupied:
        return True
    except (*UNAVAILABLE, ET.ParseError, csv.Error):
        return None
    return False


def occupancy(services, target, slurm):
    result = {"configured": True, "devices": None}
    if slurm:
        try:
            result["slurm_idle"] = slurm_idle()
        except UNAVAILABLE:
            result["slurm_idle"] = None
    try:
        before = device_map()
        if before.get(target["index"]) != target["uuid"]:
            return result
        devices = [
            {
                "index": index,
                "selected": device == target["uuid"],
                "occupied": occupied(services, index, device),
            }
            for index, device in sorted(before.items())
        ]
        if before == device_map():
            result["devices"] = devices
    except UNAVAILABLE:
        pass
    return result


def observe(site, *, expected=None):
    services = site.services
    active = services.generation or site.saved
    digest = active["release_sha256"]
    members = services.inventory()
    if not re.fullmatch("[a-f0-9]{64}", digest) or not members.keys() <= ROLES:
        raise UpgradeError("Unknown release or service.")
    original = identity(members)
    if expected is not None and original != expected:
        raise UpgradeError("Services changed during the GPU observation.")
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


def status(state, *, gpu_occupancy=False, slurm=False):
    with locked_directory(state, lock_name="prepare.lock") as locked:
        if os.path.lexists(state / "maintenance.json"):
            raise UpgradeError("Maintenance is pending.")
        site = SiteMaintenance(state, locked)
        if not gpu_occupancy:
            return observe(site)
        services = site.services
        if not services.saved["gpu"]:
            return observe(site) | {"gpu_occupancy": {"configured": False, "devices": []}}
        original = locked()
        pointer = site.current_pointer()
        members = identity(services.inventory())
        target = services.original_gpu()["target"]
        if target["uuid"] != services.saved["gpu"]:
            raise UpgradeError("The GPU binding differs from the active generation.")

    # A driver or scheduler timeout must not block recovery on the installation lock.
    sample = occupancy(services, target, slurm)
    with locked_directory(state, lock_name="prepare.lock") as locked:
        if (
            locked() != original
            or os.path.lexists(state / "maintenance.json")
            or prepared_installation(state)[2]["installation"] != site.digest
            or site.current_pointer() != pointer
            or current_generation(state, site.saved) != services.generation
            or services.original_gpu()["target"] != target
        ):
            raise UpgradeError("The installation changed during the GPU observation.")
        return observe(site, expected=members) | {"gpu_occupancy": sample}


def user_sessions():
    """Only count this uid's registered sessions. Never emit identifiers or diagnostics."""
    uid = str(os.getuid())
    try:
        result = subprocess.run(
            [
                "loginctl",
                "show-user",
                uid,
                "--no-pager",
                "--all",
                "--property",
                "UID",
                "--property",
                "Linger",
                "--property",
                "Sessions",
            ],
            env=dict(os.environ, LC_ALL="C"),
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        fields = {}
        for line in result.stdout.splitlines():
            key, sep, value = line.partition("=")
            if not sep or key in fields:
                return None
            fields[key] = value
        if (
            result.stderr.strip()
            or fields.keys() != {"UID", "Linger", "Sessions"}
            or fields["UID"] != uid
            or fields["Linger"] not in ("yes", "no")
        ):
            return None
        sessions = fields["Sessions"].split()
        if len(sessions) != len(set(sessions)) or any(
            not re.fullmatch(r"[a-zA-Z0-9_-]+", value) for value in sessions
        ):
            return None
        return {
            "checked_at": datetime.now(UTC).isoformat(),
            "registered": len(sessions),
            "linger": fields["Linger"] == "yes",
        }
    except UNAVAILABLE:
        return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--state", type=Path, required=True, help="Absolute private site directory")
    parser.add_argument(
        "--gpu-occupancy", action="store_true", help="Check each GPU for processes on GPU sites"
    )
    parser.add_argument(
        "--slurm", action="store_true", help="Also check Slurm allocations on this node"
    )
    parser.add_argument(
        "--user-sessions",
        action="store_true",
        help="Count this user's logind sessions before and after inspecting the site",
    )
    args = parser.parse_args(argv)
    if args.slurm and not args.gpu_occupancy:
        parser.error("--slurm requires --gpu-occupancy")
    try:
        if args.user_sessions:
            before = user_sessions()
        report = status(args.state, gpu_occupancy=args.gpu_occupancy, slurm=args.slurm)
        if args.user_sessions:
            after = user_sessions()
            report["user_sessions"] = {
                "before": before,
                "after": after,
                "empty_both_times": (
                    before["registered"] == after["registered"] == 0
                    if before is not None and after is not None
                    else None
                ),
            }
    except BlockingIOError:
        print("Site busy. Retry after the current Compose operation.", file=sys.stderr)
        return 1
    except DockerBindingError as error:
        print(error, file=sys.stderr)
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
