"""Single-start recovery of a stopped, idle worker on an open Compose site."""

import json
import math
import os
import sys
import time

from psycopg.rows import dict_row

from judge.container_service import HEX_ID
from scripts.compose_gpu_availability import slurm_idle, validate_wait, wait_for_idle
from scripts.compose_gpu_selection import GPUOccupied, physical_uuid
from scripts.compose_readiness import gpu_evidence, public_health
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
    members[ROLE] = current
    return {"phase": "started", "worker": identifier, "started": current["State"]["StartedAt"]}


def online_evidence(site, members):
    """Observe the selected device without draining or pausing an open site."""
    with site.database() as (db, cluster, pg):
        if pg != members["postgres"]["Id"]:
            raise UpgradeError("The original PostgreSQL endpoint changed.")
        with db.connection(site.site.name) as connection:
            connection.execute("SET TRANSACTION READ ONLY")
            with connection.cursor(row_factory=dict_row) as cursor:
                device = cursor.execute(
                    "SELECT statement_timestamp() AS observed_at, id, state, worker_id, "
                    "owner_token, fingerprint, environment, checked_at, job_id, reservation_token "
                    "FROM public.core_gpudevice WHERE id=%s AND NOT EXISTS "
                    "(SELECT 1 FROM public.core_queuelock WHERE pause_token IS NOT NULL "
                    "OR paused_at IS NOT NULL)",
                    (site.services.saved["gpu"],),
                ).fetchone()
    # A learner may already be using this card. Wait for a free observation
    # without reading the submission or changing its reservation.
    if device and device["state"] == "reserved":
        return None
    if device:
        evidence = gpu_evidence(site.services, members[ROLE], device, device["observed_at"])
        if evidence:
            return cluster, evidence
    raise UpgradeError("No current GPU heartbeat for this startup on the open site.")


def running_scope(site, members):
    snapshots = {}
    for role in (ROLE, "web", "postgres"):
        info = members[role]
        state = info["State"]
        if (
            state["Status"] != "running"
            or not state["Running"]
            or state["Paused"]
            or state["Restarting"]
            or state["Dead"]
        ):
            raise UpgradeError(
                f"Original {role} exited or stopped. Check its logs before retrying."
            )
        snapshots[role] = site.services.snapshot(info)
    return site.digest, site.current_pointer(), snapshots


def check_running(site, members, scope):
    current = {
        role: site.services.inspect(members[role]["Id"]) for role in (ROLE, "web", "postgres")
    }
    if os.path.lexists(site.path) or running_scope(site, current) != scope:
        raise UpgradeError("The site or a service changed while waiting for GPU readiness.")
    return current


def confirm_ready(options, device, identity, scope):
    # The installation lock was released during startup. Authenticate the
    # original installation, release receipt, engine and services again.
    with locked_directory(options.state, lock_name="prepare.lock") as locked:
        site = SiteMaintenance(options.state, locked)
        members = current_worker(site, options)
        if (
            locked() != identity
            or site.services.saved["gpu"] != device
            or physical_uuid(options.gpu) != device
            or running_scope(site, members) != scope
        ):
            raise UpgradeError("The original GPU deployment changed during readiness checks.")
        first = online_evidence(site, members)
        if not first:
            return False
        gate = site.web_gate(members["web"], "status")
        if gate["admission"] != "open" or gate["gpu_worker_available"] is not True:
            raise UpgradeError("The original Web service is not accepting GPU submissions.")
        health = public_health(members["web"], site.saved["bind"])
        if health["gpu_evaluation"] != "available":
            raise UpgradeError("The original Web endpoint no longer reports GPU availability.")
        second = online_evidence(site, members)
        if not second:
            return False
        if second != first:
            raise UpgradeError("GPU ownership or environment changed during readiness checks.")
        check_running(site, members, scope)
        locked()
        return True


class WaitProgress:
    """Report changes and minute intervals without disclosing job or device details."""

    def __init__(self, phase):
        self.phase = phase
        self.last = None
        self.next_report = 0

    def __call__(self, message, deadline, now):
        if now < deadline and (message != self.last or now >= self.next_report):
            left = math.ceil(deadline - now)
            print(f"{message} Up to {left}s left for {self.phase}.", file=sys.stderr, flush=True)
            self.last = message
            self.next_report = now + 60


def wait_ready(options, site, members, device, identity, scope, deadline):
    def remaining():
        seconds = deadline - time.monotonic()
        if seconds <= 0:
            raise UpgradeError(
                "GPU readiness wait expired. Check the original worker and /health/."
            )
        return seconds

    print("GPU worker running. Waiting for self-checks and Web admission.", file=sys.stderr)
    progress = WaitProgress("--wait-ready")
    while True:
        remaining()
        current = check_running(site, members, scope)
        health = public_health(current["web"], site.saved["bind"])
        remaining()
        if health["gpu_evaluation"] == "available":
            if confirm_ready(options, device, identity, scope):
                remaining()
                return
            message = (
                "Web reports GPU availability. Waiting to confirm the original worker is idle."
            )
        elif health["gpu_evaluation"] == "unavailable":
            message = "Web is not accepting GPU submissions yet."
        else:
            raise UpgradeError("The Web endpoint returned an unknown GPU status.")
        progress(message, deadline, time.monotonic())
        time.sleep(min(5, remaining()))


def recover_gpu(options):
    validate_wait(options)
    ready = getattr(options, "wait_ready", 0)
    if type(ready) is not int or not 0 <= ready <= 86400:
        raise UpgradeError("Choose --wait-ready from 0 to 86400 seconds.")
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
            result = None
            if worker["State"]["Running"]:
                result = {
                    "phase": "running",
                    "worker": worker["Id"],
                    "started": worker["State"]["StartedAt"],
                }
            elif previous is not None or not options.wait_gpu:
                result = launch(site, options, members)
            else:
                require_idle_database(site, members)
                previous = scope
                deadline = time.monotonic() + options.wait_gpu
            if result is not None:
                if not ready:
                    return result
                ready_deadline = time.monotonic() + ready
                identity = locked()
                scope = running_scope(site, members)
                break
        # Only confirmed contention before dispatch returns here. Keep the
        # first deadline and scope, including time spent rechecking archives.
        if ready:
            print("Waiting for the selected GPU to become idle.", file=sys.stderr)
        wait_for_idle(
            device,
            site.services.release,
            deadline=deadline,
            slurm=options.slurm_idle,
            idle_for=getattr(options, "idle_for", 0),
            progress=WaitProgress("--wait-gpu") if ready else None,
        )
    wait_ready(options, site, members, device, identity, scope, ready_deadline)
    return result | {"initial_phase": result["phase"], "phase": "ready"}
