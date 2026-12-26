"""Inspect an installed PostgreSQL Compose site's log limits and test them on request."""

import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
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


def check(state, *, probe=False):
    engine, binding, report = snapshot(state)
    if not probe:
        return report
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

    _, after, current = snapshot(state)
    if after != binding or current != report:
        raise UpgradeError("Site changed while checking rotation.")
    return {**report, "probes": probes}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--state", type=Path, required=True, help="Absolute installation directory")
    parser.add_argument(
        "--probe-rotation",
        action="store_true",
        help="Run isolated, numbered log writers on this engine (up to 61.5 MiB total).",
    )
    args = parser.parse_args(argv)
    try:
        report = check(args.state, probe=args.probe_rotation)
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
            "Cannot verify log settings or rotation. Check the original site, Docker engine "
            "and temporary containers. See docs/deployment/operations.md#container-logs.",
            file=sys.stderr,
        )
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
