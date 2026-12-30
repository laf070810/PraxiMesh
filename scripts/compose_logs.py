"""Inspect a PostgreSQL Compose site's log limits, readable history or rotation."""

import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.compose_log_history import history, window_utc  # noqa: E402
from scripts.compose_log_probe import probe_rotation, settings  # noqa: E402
from scripts.compose_site_maintenance import DockerBindingError, SiteMaintenance  # noqa: E402
from scripts.compose_site_services import command  # noqa: E402
from scripts.compose_upgrade_resources import UpgradeError, locked_directory  # noqa: E402


class UnsupportedLogs(UpgradeError):
    pass


def limits(role, service, info):
    """Only expose known log drivers and numeric limits. Never echo arbitrary options."""
    expected = settings(role)
    logging = info["HostConfig"]["LogConfig"]
    driver = logging["Type"]
    options = logging["Config"]
    if not isinstance(driver, str) or not isinstance(options, dict):
        raise UpgradeError("Missing Docker logging configuration.")
    source = "compose" if "logging" in service else "daemon"
    size = options.get("max-size")
    files = options.get("max-file")
    return {
        "source": source,
        "driver": driver if driver in {"local", "json-file", "none", "journald"} else "other",
        "max_size": size
        if isinstance(size, str) and re.fullmatch(r"[1-9][0-9]{0,9}[kKmMgG]?", size)
        else None,
        "max_files": int(files)
        if isinstance(files, str) and re.fullmatch(r"[1-9][0-9]{0,5}", files)
        else None,
        "matches_profile": driver == "local" and options == expected,
    }


def snapshot(state):
    """Bind the observation to the installed generation without retaining service secrets."""
    with locked_directory(state, lock_name="prepare.lock") as locked:
        if os.path.lexists(state / "maintenance.json"):
            raise UpgradeError("Maintenance is pending.")
        site = SiteMaintenance(state, locked)
        services = site.services
        active = services.generation or site.saved
        digest = active["release_sha256"]
        members = services.inventory()
        image = members["web"]["Image"]
        if (
            not re.fullmatch("[0-9a-f]{64}", digest)
            or not re.fullmatch("sha256:[0-9a-f]{64}", image)
            or image != services.release["images"]["web"]
        ):
            raise UpgradeError("Unexpected Web image or release.")
        report = {
            "release_sha256": digest,
            "services": {
                role: limits(role, services.model["services"][role], row)
                for role, row in sorted(members.items())
            },
        }
        binding = {
            "lock": locked(),
            "installation": site.digest,
            "generation": site.current_pointer(),
            "image": image,
            "members": {
                role: (row["State"]["Status"], services.snapshot(row))
                for role, row in members.items()
            },
        }
        return site.engine, binding, report


def _probe(engine, binding, report):
    if not all(row["matches_profile"] for row in report["services"].values()):
        raise UnsupportedLogs("Inspect the service limits before testing rotation.")

    def run(*args, private, timeout=30):
        if not private:
            raise UpgradeError("Probe output must stay private.")
        return command(engine, args, timeout).decode().strip()

    # The writers share the engine but need no site volumes or credentials.
    # Don't block a backup or maintenance operation during the rotation test.
    groups = {}
    for role in report["services"]:
        groups.setdefault(tuple(sorted(settings(role).items())), []).append(role)
    probes = []
    for roles in groups.values():
        result = probe_rotation(run, binding["image"], roles[0], exact_options=True)
        probes.append({"services": roles, **result})

    return probes


def check(state, *, probe=False, read_history=False, window=None):
    if sum((probe, read_history, window is not None)) > 1:
        raise ValueError("Choose one log operation")
    engine, binding, report = snapshot(state)
    if not (probe or read_history or window is not None):
        return report

    # Neither a slow log reader nor a probe should delay site maintenance.
    if probe:
        extra = {"probes": _probe(engine, binding, report)}
    else:
        rows = {}
        for role, limits in report["services"].items():
            _, service = binding["members"][role]
            rows[role] = history(engine, service["id"], limits["driver"], window)
        extra = {"history": rows}
        if window is not None:
            extra["window"] = {"from_utc": window[0], "until_utc": window[1]}
    _, after, current = snapshot(state)
    if after != binding or current != report:
        raise UpgradeError("Site changed while checking logs.")
    return {**report, **extra}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--state", type=Path, required=True, help="Absolute installation directory")
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--history",
        action="store_true",
        help="Summarize retained log times without printing messages.",
    )
    action.add_argument(
        "--window",
        nargs=2,
        metavar=("FROM", "UNTIL"),
        help="Count visible log lines in [FROM, UNTIL), e.g. 2026-12-30T01:00:00Z 2026-12-30T02:00:00Z.",
    )
    action.add_argument(
        "--probe-rotation",
        action="store_true",
        help="Run isolated, numbered log writers on this engine (up to 61.5 MiB total).",
    )
    args = parser.parse_args(argv)
    try:
        window = window_utc(*args.window) if args.window else None
    except (ValueError, OverflowError):
        parser.error("Choose increasing times including seconds and a time zone (Z or ±HH:MM).")
    try:
        report = check(
            args.state, probe=args.probe_rotation, read_history=args.history, window=window
        )
    except BlockingIOError:
        print("Site busy. Retry after the current Compose operation.", file=sys.stderr)
        return 1
    except DockerBindingError as error:
        print(error, file=sys.stderr)
        return 1
    except UnsupportedLogs:
        print(
            "No probes started. Run without --probe-rotation and check matches_profile.",
            file=sys.stderr,
        )
        return 1
    except Exception:
        print(
            "Cannot verify log settings, history or rotation. Check the original site, Docker engine "
            "and temporary containers. See docs/deployment/operations.md#container-logs.",
            file=sys.stderr,
        )
        return 1
    print(json.dumps(report, sort_keys=True))
    if any(row["status"] not in {"ok", "empty"} for row in report.get("history", {}).values()):
        print("Some logs could not be read. Check the service status in history.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
