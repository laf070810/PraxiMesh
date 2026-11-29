"""Check a running prepared worker against its actual startup, database and frozen environment."""

import hashlib
import json
import urllib.request
import uuid
from datetime import datetime

from scripts.compose_upgrade_resources import UpgradeError
from scripts.deploy_gpu_readiness import FRESH_SECONDS


def worker_evidence(services, role, info, db, database, token):
    state = info["State"]
    if not state["Running"] or state["Restarting"] or state["Paused"]:
        return None
    started = datetime.fromisoformat(state["StartedAt"].replace("Z", "+00:00"))
    if role == "worker":
        judge = services.release["judge"]
        fingerprint = hashlib.sha256(
            f"wasi:{judge['bundle_sha256']}:{judge['policy_sha256']}".encode()
        ).hexdigest()
        with db.connection(database) as c:
            row = c.execute(
                "SELECT ready,checked_at,statement_timestamp(),fingerprint FROM core_workerhealth WHERE id=%s",
                (info["Config"]["Hostname"],),
            ).fetchone()
        if (
            row
            and row[0]
            and started <= row[1] <= row[2]
            and (row[2] - row[1]).total_seconds() < FRESH_SECONDS
            and row[3] == fingerprint
        ):
            return info["Id"], state["StartedAt"], fingerprint
        return None
    snap = db.gpu_worker_snapshot(database, token, services.saved["gpu"])
    device = snap["device"]
    if (
        not device
        or snap["pending"]
        or snap["reservations"]
        or device["state"] != "ready"
        or device["job_id"] is not None
        or device["reservation_token"] is not None
        or device["id"] != services.saved["gpu"]
        or device["worker_id"] != json.loads(services.worker_config)["worker_id"]
        or not device["checked_at"]
        or not started <= device["checked_at"] <= snap["observed_at"]
        or (snap["observed_at"] - device["checked_at"]).total_seconds() >= FRESH_SECONDS
    ):
        return None
    owner = str(device["owner_token"])
    if str(uuid.UUID(owner)) != owner:
        raise UpgradeError("Invalid GPU readiness owner.")
    services.verify_gpu_environment(device)
    return info["Id"], state["StartedAt"], owner, device["fingerprint"]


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
