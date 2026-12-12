"""Single-start recovery of a stopped, idle worker on an open Compose site."""

import json
import os
import time

from judge.container_service import HEX_ID
from scripts.compose_gpu_availability import slurm_idle, validate_wait, wait_for_idle
from scripts.compose_gpu_selection import GPUOccupied, physical_uuid
from scripts.compose_site_maintenance import SiteMaintenance
from scripts.compose_site_release import ComposeRelease
from scripts.compose_site_services import command
from scripts.compose_upgrade_resources import UpgradeError, locked_directory
from scripts.deploy_gpu_oom import observe_daemon
from scripts.prepare_compose import read_private

ROLE = "gpu-worker"


def current_worker(site, options):
    services = site.services
    if site.record or not services.saved["gpu"]:
        raise UpgradeError("An active, prepared GPU site outside maintenance is required.")
    if services.generation:
        path = options.release_record
        if (
            not path
            or not path.is_absolute()
            or path.resolve() != path
            or path.name != "release.json"
        ):
            raise UpgradeError("Use --release-record with the completed upgrade or switch receipt.")
        receipt = json.loads(read_private(path))
        op = receipt.get("transition", {})
        result = op.get("result", {})
        if (
            receipt.get("schema") != 2
            or receipt.get("installation") != site.digest
            or receipt.get("identity") != site.locked()
            or receipt.get("output") != str(path.parent)
            or receipt.get("output_identity")
            != [path.parent.stat().st_dev, path.parent.stat().st_ino]
            or op.get("decision") != "target"
            or op.get("target") != site.current_pointer()
            or op.get("sha256") != services.generation["release_sha256"]
            or result.get("release") != op["sha256"]
            or result.get("project") != services.project
            or result.get("phase") != "active"
            or result.get("operation") != receipt.get("id")
            or result.get("site") != site.site.spec["site_id"]
            or observe_daemon(site.engine) != op["oom"]
        ):
            raise UpgradeError("The recorded active release, installation or Docker peer changed.")
        release = ComposeRelease(site)
        release.op, release.target = op, services
        members = release.inventory()
    else:
        if not options.worker_id or not HEX_ID.fullmatch(options.worker_id):
            raise UpgradeError("Use --worker-id with the original full GPU worker container ID.")
        members = services.inventory()
        if members[ROLE]["Id"] != options.worker_id:
            raise UpgradeError("The original GPU worker container was replaced.")
    worker = members[ROLE]
    state = worker["State"]
    if state["Paused"] or state["Restarting"] or state["Dead"]:
        raise UpgradeError("The GPU worker is not in a stable running or exited state.")
    if state["Status"] not in {"running", "exited"} or state["Running"] != (
        state["Status"] == "running"
    ):
        raise UpgradeError("Unconfirmed GPU worker startup. Preserve the original installation.")
    return members


def require_idle_database(site, members):
    gate = site.web_gate(members["web"], "status")
    if gate["admission"] != "open" or gate["gpu_reserved"] or gate["gpu_worker_available"]:
        raise UpgradeError(
            "Check admission, the GPU reservation and the original worker heartbeat."
        )
    with site.database() as (db, _, pg):
        if pg != members["postgres"]["Id"]:
            raise UpgradeError("The original PostgreSQL endpoint changed.")
        with db.connection(site.site.name) as connection:
            connection.execute("SET TRANSACTION READ ONLY")
            # lock_queue creates row 1 lazily. An untouched first installation
            # has no row until its first admission. Release cutovers always do.
            row = connection.execute(
                "SELECT d.worker_id,d.state,d.checked_at,q.pause_token,q.paused_at,"
                "EXISTS (SELECT 1 FROM public.core_gpudevice WHERE job_id IS NOT NULL "
                "OR reservation_token IS NOT NULL),"
                "EXISTS (SELECT 1 FROM public.core_submission WHERE status IN ('queued','running') "
                "AND budget_policy='gpu-slot-seconds-v1') "
                "FROM public.core_gpudevice d LEFT JOIN public.core_queuelock q ON q.id=1 "
                "WHERE d.id=%s AND (q.id IS NOT NULL OR (%s AND "
                "NOT EXISTS (SELECT 1 FROM public.core_queuelock) AND "
                "NOT EXISTS (SELECT 1 FROM public.core_submission)))",
                (site.services.saved["gpu"], site.services.generation is None),
            ).fetchone()
    worker = json.loads(site.services.worker_config)["worker_id"]
    if row != (worker, "quarantined", None, None, None, False, False):
        raise UpgradeError(
            "Only an idle quarantined GPU with no queued task or reservation can restart."
        )


def launch(site, options, members):
    original = members[ROLE]
    identifier = original["Id"]
    services = site.services
    with services.device_guard():
        require_idle_database(site, members)
        if options.slurm_idle and not slurm_idle():
            if options.wait_gpu:
                return None
            raise UpgradeError("The node has a new Slurm allocation. No service was started.")
        try:
            services.require_idle_device()
        except GPUOccupied:
            if options.wait_gpu:
                return None
            raise
        site.locked()
        current = services.inspect(identifier)
        if (
            os.path.lexists(site.path)
            or current["State"] != original["State"]
            or services.snapshot(current) != services.snapshot(original)
        ):
            raise UpgradeError("The original GPU worker changed before restart.")
    # Let the original worker acquire its own device lock. No database writes
    # or web/CPU restarts are needed, and no startup acknowledgement is assumed.
    command(site.engine, ["start", identifier], 45)
    current = services.inspect(identifier)
    if (
        current["Id"] != identifier
        or not current["State"]["Running"]
        or current["State"]["Paused"]
        or current["State"]["Restarting"]
        or current["State"]["StartedAt"] == original["State"]["StartedAt"]
    ):
        raise UpgradeError(
            "The GPU restart was not observed. Check its original container and logs."
        )
    return {"phase": "started", "worker": identifier, "started": current["State"]["StartedAt"]}


def recover_gpu(options):
    validate_wait(options)
    device = physical_uuid(options.gpu)
    previous = None
    deadline = None
    while True:
        with locked_directory(options.state, lock_name="prepare.lock") as locked:
            site = SiteMaintenance(options.state, locked)
            members = current_worker(site, options)
            if site.services.saved["gpu"] != device or physical_uuid(options.gpu) != device:
                raise UpgradeError(
                    "This is not the site's original selected GPU. Use switch-gpu to change cards."
                )
            worker = members[ROLE]
            scope = (site.digest, locked(), site.current_pointer(), site.services.snapshot(worker))
            if previous is not None and previous != scope:
                raise UpgradeError("The installation or worker changed while waiting for the GPU.")
            if worker["State"]["Running"]:
                return {
                    "phase": "running",
                    "worker": worker["Id"],
                    "started": worker["State"]["StartedAt"],
                }
            if previous is not None or not options.wait_gpu:
                result = launch(site, options, members)
                if result is not None:
                    return result
            else:
                require_idle_database(site, members)
                previous = scope
                deadline = time.monotonic() + options.wait_gpu
        # Only confirmed contention before dispatch returns here. Keep the
        # first deadline and scope, including time spent rechecking archives.
        wait_for_idle(
            device,
            site.services.release,
            deadline=deadline,
            slurm=options.slurm_idle,
            idle_for=getattr(options, "idle_for", 0),
        )
