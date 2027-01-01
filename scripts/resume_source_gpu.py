"""Restart the original, previously exited GPU worker during a switch rollback."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from judge.container_service import HEX_ID  # noqa: E402
from scripts.compose_gpu_availability import (  # noqa: E402
    add_gpu_wait,
    slurm_idle,
    validate_wait,
    wait_for_idle,
)
from scripts.compose_gpu_restart import WaitProgress  # noqa: E402
from scripts.compose_gpu_selection import physical_uuid, require_compatible_device  # noqa: E402
from scripts.compose_site_maintenance import SiteMaintenance  # noqa: E402
from scripts.compose_site_release import ComposeRelease  # noqa: E402
from scripts.compose_site_services import command  # noqa: E402
from scripts.compose_upgrade_resources import UpgradeError, locked_directory  # noqa: E402

ROLE = "gpu-worker"


def source_scope(site, options):
    record = site.record or {}
    op = record.get("transition", {})
    if (
        record.get("schema") != 2
        or not record.get("gpu_switch")
        or record.get("phase") != "opening"
        or record.get("previous_pause") is not None
        or site.output != options.output
        or op.get("decision") != "source"
        or not op.get("target")
        or not op.get("members")
        or "gpu_recovery" in op
        or op.get("source") != site.current_pointer()
        or site.services.saved["gpu"] != physical_uuid(options.gpu)
    ):
        raise UpgradeError("Expected a switch rollback at the original site's admission pause.")
    original = record["services"][ROLE]
    if (
        not HEX_ID.fullmatch(options.worker_id)
        or original["id"] != options.worker_id
        or original["running"]
        or ROLE in record["stops"]
        or not record["services"]["worker"]["running"]
        or not {"worker", "web", "postgres"}.issubset(record["stops"])
    ):
        raise UpgradeError("Expected the original GPU worker that exited before maintenance.")
    release = ComposeRelease(site)
    release.load_target()
    candidate = release.inventory()
    if any(i["State"]["Status"] not in {"created", "exited"} for i in candidate.values()):
        raise UpgradeError("Complete the recorded candidate shutdown first.")
    members = site.inventory()
    for name in ("postgres", "web", "worker"):
        state = members[name]["State"]
        if (
            state["Status"] != "running"
            or not state["Running"]
            or state["Paused"]
            or state["Restarting"]
            or state["StartedAt"] != record["starts"][name]["started"]
        ):
            raise UpgradeError("The original services have not resumed the recorded startups.")
    gate = site.gate("status")
    if (
        gate["token"] != record["token"]
        or gate["admission"] != "paused"
        or not gate["gpu_configured"]
        or not gate["worker_available"]
        or (gate["gpu_worker_available"] and ROLE not in record["starts"])
        or gate["gpu_reserved"]
        or gate["queued"]
        or gate["running"]
    ):
        raise UpgradeError("Expected the original pause, a ready CPU worker and empty queues.")
    return members[ROLE]


def require_exit(site, info):
    state = info["State"]
    previous = site.record["starts"].get(ROLE)
    original = site.record["services"][ROLE]
    if (
        info["Id"] != original["id"]
        or state["Status"] != "exited"
        or state["Running"]
        or state["Restarting"]
        or state["Paused"]
        or not state["FinishedAt"]
        or state["StartedAt"] != (previous.get("started") if previous else original["started"])
        or (previous is not None and previous.get("source_gpu") is not True)
    ):
        raise UpgradeError("The original GPU exit or the previous startup could not be confirmed.")
    return state["StartedAt"], state["FinishedAt"]


def check_dispatch(site, exit_times, options):
    device = site.services.saved["gpu"]
    with site.services.device_guard():
        require_compatible_device(site, site.services.original_gpu())
        with site.database() as (db, _, pg):
            if pg != site.record["services"]["postgres"]["id"]:
                raise UpgradeError("The original PostgreSQL endpoint changed.")
            name = site.site.name
            token = site.record["token"]
            with db.gpu_configuration_guard([name], token):
                snapshot = db.gpu_worker_snapshot(name, token, device)
                row = snapshot["device"]
                if (
                    not row
                    or snapshot["pending"]
                    or snapshot["reservations"]
                    or row["id"] != device
                    or row["worker_id"] != json.loads(site.services.worker_config)["worker_id"]
                    or row["state"] != "quarantined"
                    or row["checked_at"] is not None
                ):
                    raise UpgradeError("Expected the site's original idle quarantined GPU.")
        # Do not keep a PostgreSQL table lock while talking to Docker or Slurm.
        if exit_times != require_exit(site, site.original(ROLE)):
            raise UpgradeError("The original GPU exit changed during validation.")
        if options.slurm_idle and not slurm_idle():
            raise UpgradeError("Slurm has not confirmed an idle node.")
        site.services.require_idle_device()


def dispatch(site, exit_times, options):
    # An unacknowledged startup is ambiguous. Never retry on the old exit alone.
    previous = site.record["starts"].get(ROLE)
    if previous:
        site.record.setdefault("previous_starts", {}).setdefault(ROLE, []).append(previous)
    site.record["starts"][ROLE] = {
        "previous": exit_times[0],
        "finished": exit_times[1],
        "source_gpu": True,
    }
    site.save()
    command(site.engine, ["start", options.worker_id], 45)


def confirm_start(site):
    attempt = site.record["starts"][ROLE]
    info = site.original(ROLE)
    state = info["State"]
    if (
        attempt.get("source_gpu") is not True
        or info["Id"] != site.record["services"][ROLE]["id"]
        or not state["Running"]
        or state["Status"] != "running"
        or state["Restarting"]
        or state["Paused"]
        or state["StartedAt"] == attempt["previous"]
        or attempt.get("started", state["StartedAt"]) != state["StartedAt"]
    ):
        raise UpgradeError("Source GPU startup could not be confirmed. The pause is retained.")
    if "started" not in attempt:
        attempt["started"] = state["StartedAt"]
        site.save()
    site.require_ready()


def recover(options):
    validate_wait(options)

    def scope():
        return locked_directory(options.state, lock_name="prepare.lock")

    with scope() as locked:
        site = SiteMaintenance(options.state, locked, release_operation=True)
        info = source_scope(site, options)
        if ROLE in site.record["starts"] and (info["State"]["Running"] or not options.retry_exited):
            if not options.start:
                return {"phase": "start-recorded"}
            confirm_start(site)
            return {"phase": "workers-ready"}
        if options.retry_exited and (not options.start or ROLE not in site.record["starts"]):
            raise UpgradeError("Retry only a confirmed previous source GPU startup with --start.")
        exit_times = require_exit(site, info)
        previous = site.record
        release = site.services.release
        device = site.services.saved["gpu"]
    wait_for_idle(
        device,
        release,
        seconds=options.wait_gpu,
        idle_for=options.idle_for,
        slurm=options.slurm_idle,
        progress=WaitProgress("--wait-gpu"),
    )
    with scope() as locked:
        site = SiteMaintenance(options.state, locked, release_operation=True)
        if site.record != previous or device != site.services.saved["gpu"]:
            raise UpgradeError("The original recovery changed while waiting for the GPU.")
        info = source_scope(site, options)
        if require_exit(site, info) != exit_times:
            raise UpgradeError("The original GPU exit changed while waiting.")
        check_dispatch(site, exit_times, options)
        if not options.start:
            return {"phase": "idle"}
        dispatch(site, exit_times, options)
        print(
            "Original GPU worker started. Waiting for its verified startup.",
            file=sys.stderr,
            flush=True,
        )
        confirm_start(site)
        return {"phase": "workers-ready"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument(
        "--output", type=Path, required=True, help="Original switch output directory"
    )
    parser.add_argument("--gpu", required=True, help="Original GPU index or physical UUID")
    parser.add_argument(
        "--worker-id", required=True, help="Full GPU worker ID from before maintenance"
    )
    parser.add_argument(
        "--start",
        action="store_true",
        help="Start once and verify. Leave admission paused for recover.",
    )
    parser.add_argument(
        "--retry-exited",
        action="store_true",
        help="Retry only a previously confirmed startup that has since exited.",
    )
    add_gpu_wait(parser)
    args = parser.parse_args()
    try:
        result = recover(args)
    except BlockingIOError:
        print(
            "The installation or device is locked. Check the current recovery before retrying.",
            file=sys.stderr,
        )
        return 1
    except UpgradeError as error:
        print(str(error), file=sys.stderr)
        return 1
    except Exception as error:
        print(
            f"Source GPU recovery could not be verified ({type(error).__name__}). Keep the original record.",
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
