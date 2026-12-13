"""Check a running prepared worker against its actual startup, database and frozen environment."""

import hashlib
import json
import urllib.request
import uuid
from datetime import datetime

from scripts.compose_upgrade_resources import UpgradeError
from scripts.deploy_database import cpu_worker_published
from scripts.deploy_gpu_readiness import FRESH_SECONDS


def worker_evidence(services, role, info, db, database, token):
    state = info["State"]
    if not state["Running"] or state["Restarting"] or state["Paused"]:
        return None
    if role == "worker":
        started = datetime.fromisoformat(state["StartedAt"].replace("Z", "+00:00"))
        judge = services.release["judge"]
        fingerprint = hashlib.sha256(
            f"wasi:{judge['bundle_sha256']}:{judge['policy_sha256']}".encode()
        ).hexdigest()
        with db.connection(database) as c:
            if cpu_worker_published(c, info["Config"]["Hostname"], started, fingerprint):
                return info["Id"], state["StartedAt"], fingerprint
        return None
    snap = db.gpu_worker_snapshot(database, token, services.saved["gpu"])
    if snap["pending"] or snap["reservations"]:
        return None
    return gpu_evidence(services, info, snap["device"], snap["observed_at"])


def gpu_evidence(services, info, device, observed_at):
    """Verify one unreserved publication after the caller checks its admission context."""
    started = datetime.fromisoformat(info["State"]["StartedAt"].replace("Z", "+00:00"))
    if (
        not device
        or device["state"] != "ready"
        or device["job_id"] is not None
        or device["reservation_token"] is not None
        or device["id"] != services.saved["gpu"]
        or device["worker_id"] != json.loads(services.worker_config)["worker_id"]
        or not device["checked_at"]
        or not started <= device["checked_at"] <= observed_at
        or (observed_at - device["checked_at"]).total_seconds() >= FRESH_SECONDS
    ):
        return None
    owner = str(device["owner_token"])
    if str(uuid.UUID(owner)) != owner:
        raise UpgradeError("Invalid GPU readiness owner.")
    services.verify_gpu_environment(device)
    return info["Id"], info["State"]["StartedAt"], owner, device["fingerprint"]


def public_health(info, bind):
    ports = info["NetworkSettings"]["Ports"].get("8000/tcp") or []
    if len(ports) != 1 or ports[0]["HostIp"] != bind:
        raise UpgradeError("The original Web endpoint changed.")
    host = "127.0.0.1" if bind == "0.0.0.0" else bind
    url = f"http://{host}:{int(ports[0]['HostPort'])}/health/"
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
        url, timeout=5
    ) as response:
        health = json.load(response)
        if response.status != 200 or health.get("status") != "ok":
            raise UpgradeError("The recovered original Web endpoint is unavailable.")
    return health
