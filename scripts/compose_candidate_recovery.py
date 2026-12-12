"""Resume a failed GPU check on the original unexposed Compose candidate."""

import json
import uuid
from datetime import datetime

from scripts.compose_site_checks import CandidateChecks
from scripts.compose_site_services import command
from scripts.compose_upgrade_resources import UpgradeError
from scripts.deploy_gpu_check import MAX_ROUNDS, expected_report
from scripts.deploy_gpu_oom import observe_daemon
from scripts.prepare_compose import read_private

# Only this reviewed pair from core.deployment_gpu_check may hold the slot.
CORRECT = "710454bcf9ce80f2bebb739e8989b93f86cc3d98ea0f3c43ea2f3722ece81963"
WRONG = "ee8615fc6357c491b121cd364968347ed6c97ed27231441329987985dd562642"
GPU = "gpu-worker"


def confirm_slot(connection, expected, device):
    """Fence the pause and the exact terminal check without changing any rows."""
    connection.execute("LOCK TABLE public.core_gpudevice IN SHARE ROW EXCLUSIVE MODE")
    devices = connection.execute(
        "SELECT id,job_id,reservation_token,state,owner_token,worker_id,fingerprint,"
        "checked_at,environment FROM public.core_gpudevice ORDER BY id FOR UPDATE"
    ).fetchall()
    pause = connection.execute(
        "SELECT pause_token,paused_at FROM public.core_queuelock WHERE id=1 FOR UPDATE"
    ).fetchone()
    slot = device["job_id"], device["reservation_token"]
    if (
        not pause
        or str(pause[0]) != expected["token"]
        or pause[1] is None
        or None in slot
        or [d for d in devices if d[1] is not None or d[2] is not None]
        != [
            (
                expected["device"],
                *slot,
                "quarantined",
                uuid.UUID(expected["owner_token"]),
                expected["worker_id"],
                expected["fingerprint"],
                None,
                device["environment"],
            )
        ]
    ):
        raise UpgradeError("The original paused GPU reservation or worker changed.")
    if connection.execute(
        "SELECT EXISTS (SELECT 1 FROM public.core_submission WHERE status IN ('queued','running'))"
    ).fetchone()[0]:
        raise UpgradeError("Recovery requires no pending submissions on the candidate.")
    fixture = expected["fixture"]
    rows = connection.execute(
        "SELECT s.id,s.lease_token,s.source_digest,s.verdict,s.status,s.mode,s.budget_policy,"
        "s.evaluation_fingerprint,v.problem_id,a.username,sha256(convert_to(s.source,'UTF8')) "
        "FROM public.core_submission s JOIN public.core_problemversion v ON s.version_id=v.id "
        "JOIN public.auth_user a ON a.id=s.user_id "
        "WHERE v.problem_id=%s OR a.username=%s OR s.id=%s "
        "ORDER BY s.id FOR UPDATE OF s",
        (fixture, fixture, slot[0]),
    ).fetchall()
    if (
        len(rows) != 2
        or any(
            row[4:10]
            != (
                "finished",
                "submit",
                "gpu-slot-seconds-v1",
                expected["fingerprint"],
                fixture,
                fixture,
            )
            or row[10].hex() != row[2]
            for row in rows
        )
        or {(r[2], r[3], r[:2] == slot) for r in rows}
        != {(CORRECT, "accepted", False), (WRONG, "internal_error", True)}
    ):
        raise UpgradeError("Recovery requires the exact two terminal GPU candidate checks.")


def removed_task(directory, device):
    # device_guard validates the entire journal before and after this lookup.
    matches = []
    for path in directory.glob(device["id"] + ".*.done.json"):
        entry = json.loads(read_private(path))
        if (
            (entry["job"], entry["reservation"])
            == (str(device["job_id"]), str(device["reservation_token"]))
            and entry["purpose"] == "task"
            and entry["phase"] == "removed"
        ):
            matches.append(path.name)
    if len(matches) != 1:
        raise UpgradeError("Missing unique removal archive for the reserved GPU check.")
    return matches[0]


def check_context(checks):
    op, source, target = checks.op, checks.source, checks.target
    if (
        op["decision"] is not None
        or op.get("gpu_report")
        or op.get("gpu_cleanup")
        or op.get("stops")
        or source.record["phase"] != "frozen"
        or not op["evidence"].get("worker")
        or op.get("cpu_report") != checks.expected_cpu_report()
        or not op.get("invalidated")
        or not op["evidence"].get(GPU)
        or source.current_pointer() != op["source"]
        or source.services.saved["gpu"] != target.saved["gpu"]
        or len(op.get("gpu_recoveries", [])) >= MAX_ROUNDS - 1
    ):
        raise UpgradeError("Recovery requires the original unopened GPU verification round.")
    checks.release.original_offline()
    inventory = checks.release.inventory()
    if any(
        inventory[role]["State"]["Status"] != "created" or role in op["starts"]
        for role in ("web", "tutor")
        if role in inventory
    ):
        raise UpgradeError("A public candidate service started before GPU recovery.")
    if checks.fresh("worker") != op["evidence"]["worker"]:
        raise UpgradeError("The verified CPU worker changed before GPU recovery.")


def resume_failed_check(release):
    op = release.op
    info = release.member(GPU)
    state = info["State"]
    pending = op.get("gpu_recovery")
    if state["Status"] != "exited":
        if pending and not state["Running"]:
            raise UpgradeError("The recorded GPU recovery startup cannot be confirmed.")
        return
    checks = CandidateChecks(release)
    check_context(checks)
    evidence = op["evidence"][GPU]
    start = pending["start"] if pending else op["starts"][GPU]
    if (
        (info["Id"], state["StartedAt"]) != tuple(evidence[:2])
        or start.get("started") != state["StartedAt"]
        or state["ExitCode"] == 0
        or state["Running"]
        or state["Restarting"]
        or pending
        and op["starts"][GPU] != {"previous": state["StartedAt"]}
    ):
        raise UpgradeError("The failed GPU check no longer belongs to the original startup.")
    checks.close_helpers()
    expected = expected_report(checks.gpu_request(evidence, op["round"]))
    source, target = release.source, release.target
    with target.device_guard(), release.database() as db:
        device = db.gpu_worker_snapshot(source.site.name, checks.token, expected["device"])[
            "device"
        ]
        if not device or device["id"] != expected["device"] or not device["job_id"]:
            raise UpgradeError("The original failed GPU check reservation is absent.")
        target.verify_gpu_environment(device)
        intent = {
            "round": op["round"],
            "start": start,
            "evidence": evidence,
            "finished": state["FinishedAt"],
            "job": str(device["job_id"]),
            "reservation": str(device["reservation_token"]),
            "archive": removed_task(source.state / "gpu/journal", device),
        }
        if pending and pending != intent:
            raise UpgradeError("The recorded GPU recovery intent changed.")
        target.require_idle_device()
        if observe_daemon(release.engine) != op["oom"] or release.member(GPU)["State"] != state:
            raise UpgradeError("The original stopped GPU worker or its Docker peer changed.")
        with db.connection(source.site.name) as connection:
            confirm_slot(connection, expected, device)
            op["gpu_recovery"] = intent
            op["starts"][GPU] = {"previous": state["StartedAt"]}
            source.save()
    # Only the original worker can recover and settle the reservation. start()
    # observes the new startup, including a lost acknowledgement of this call.
    command(release.engine, ["start", info["Id"]], 45)
    if release.member(GPU)["State"]["StartedAt"] == state["StartedAt"]:
        raise UpgradeError("The GPU worker recovery start was not observed.")


def complete_recovery(checks):
    op = checks.op
    intent = op["gpu_recovery"]
    previous = intent["evidence"]
    check_context(checks)
    new = checks.fresh(GPU)
    if (
        intent["round"] != op["round"]
        or previous != op["evidence"][GPU]
        or new[0] != previous[0]
        or new[2] == previous[2]
        or new[3] != previous[3]
        or op["starts"][GPU] != {"previous": previous[1], "started": new[1]}
        or datetime.fromisoformat(new[1]) <= datetime.fromisoformat(intent["finished"])
    ):
        raise UpgradeError(
            "GPU recovery did not publish a new startup in the original environment."
        )
    cleanup = checks.gpu_action("cleanup", new, intent["round"])
    op.setdefault("gpu_recoveries", []).append(intent | {"cleanup": cleanup})
    op["evidence"][GPU] = new
    op["round"] = str(uuid.uuid4())
    del op["gpu_recovery"]
    checks.source.save()
