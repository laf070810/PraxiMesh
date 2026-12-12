"""Resume a failed GPU check on the original unexposed Compose candidate."""

import json
import uuid
from datetime import datetime

from psycopg.rows import dict_row

from core.gpu_identity import startup_identity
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
    with connection.cursor(row_factory=dict_row) as cursor:
        rows = cursor.execute(
            "SELECT s.id,s.lease_token,s.source_digest,s.verdict,s.budget_state,s.started_at,"
            "s.execution_started_at,s.finished_at >= s.created_at + interval '10 minutes' AS aged,"
            "(s.status='finished' AND s.finished_at IS NOT NULL AND s.mode='submit' AND "
            "s.budget_policy='gpu-slot-seconds-v1' AND s.budget_units=180 AND "
            "s.evaluation_fingerprint=%s AND v.problem_id=%s AND a.username=%s AND "
            "encode(sha256(convert_to(s.source,'UTF8')),'hex')=s.source_digest) AS owned "
            "FROM public.core_submission s JOIN public.core_problemversion v ON s.version_id=v.id "
            "JOIN public.auth_user a ON a.id=s.user_id "
            "WHERE v.problem_id=%s OR a.username=%s OR s.id=%s "
            "ORDER BY s.id FOR UPDATE OF s",
            (expected["fingerprint"], fixture, fixture, fixture, fixture, slot[0]),
        ).fetchall()
    if (
        len(rows) != 2
        or not all(r["owned"] for r in rows)
        or {r["source_digest"] for r in rows} != {CORRECT, WRONG}
    ):
        raise UpgradeError("Recovery requires the exact two terminal GPU candidate checks.")
    # A failed supervisor never crossed the learner execution boundary.
    failed, other = rows if rows[0]["id"] == slot[0] else reversed(rows)
    if (
        (failed["id"], failed["lease_token"]) != slot
        or failed["verdict"] != "internal_error"
        or failed["budget_state"] != "released"
        or failed["started_at"] is None
        or failed["execution_started_at"] is not None
    ):
        raise UpgradeError("The original pre-execution failure changed.")
    if other["source_digest"] == CORRECT:
        if (
            other["verdict"] != "accepted"
            or other["budget_state"] != "consumed"
            or other["started_at"] is None
            or other["execution_started_at"] is None
        ):
            raise UpgradeError("The first GPU candidate check did not pass.")
    elif (
        other["lease_token"] is not None
        or other["verdict"] != "internal_error"
        or other["budget_state"] != "released"
        or other["started_at"] is not None
        or other["execution_started_at"] is not None
        or not other["aged"]
    ):
        raise UpgradeError("The second GPU candidate check did not expire unclaimed.")


def removed_task(directory, device, image):
    # device_guard validates the entire journal before and after this lookup.
    matches = []
    for path in directory.glob(device["id"] + ".*.done.json"):
        entry = json.loads(read_private(path))
        if (
            (entry["job"], entry["reservation"])
            == (str(device["job_id"]), str(device["reservation_token"]))
            and entry["purpose"] == "task"
            and entry["phase"] == "removed"
            and entry["image"] == image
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


def interrupted_start(directory, device, intent, current, state, image):
    """Observe a stopped, unpublished recovery startup under the original device lock."""
    attempts = intent.get("interruptions", [])
    owner = str(device["owner_token"])
    last = attempts[-1] if attempts else None
    if device["environment"] != {} or device["fingerprint"] != intent["evidence"][3]:
        raise UpgradeError("Interrupted GPU recovery requires the original unpublished device.")
    started, finished = state["StartedAt"], state["FinishedAt"]
    if last and started == last["started"]:
        if (
            current != {"previous": started}
            or owner != last["owner"]
            or finished != last["finished"]
        ):
            raise UpgradeError("The interrupted GPU restart intent changed.")
    elif (
        len(attempts) >= MAX_ROUNDS - 1
        or current
        != {"previous": last["started"] if last else intent["evidence"][1], "started": started}
        or datetime.fromisoformat(started)
        <= datetime.fromisoformat(last["finished"] if last else intent["finished"])
        or owner == intent["evidence"][2]
        or any(a["owner"] == owner for a in attempts)
    ):
        raise UpgradeError("The unpublished GPU startup has no matching recovery attempt.")
    archives = []
    identity = tuple(map(str, startup_identity(device["id"])))
    for path in directory.glob(device["id"] + ".*.done.json"):
        entry = json.loads(read_private(path))
        if not entry.get("started_at") or not (
            datetime.fromisoformat(started)
            <= datetime.fromisoformat(entry["started_at"])
            <= datetime.fromisoformat(finished)
        ):
            continue
        if (
            (entry["job"], entry["reservation"]) != identity
            or entry["purpose"] != "maintenance"
            or entry["phase"] != "removed"
            or entry["image"] != image
        ):
            raise UpgradeError("Unknown task during interrupted GPU startup.")
        archives.append(path.name)
    if not archives:
        raise UpgradeError("The interrupted GPU startup has no confirmed maintenance removal.")
    observation = {
        "started": started,
        "finished": finished,
        "owner": owner,
        "archives": sorted(archives),
    }
    if last and last["started"] == started:
        if observation != last:
            raise UpgradeError("The interrupted GPU maintenance archives changed.")
        return intent
    return intent | {"interruptions": [*attempts, observation]}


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
    interrupted = pending and state["StartedAt"] != evidence[1]
    if (
        info["Id"] != evidence[0]
        or start.get("started") != evidence[1]
        or not pending
        and state["StartedAt"] != evidence[1]
        or state["ExitCode"] == 0
        or state["Running"]
        or state["Restarting"]
        or pending
        and not interrupted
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
        directory = source.state / "gpu/journal"
        image = target.release["images"]["gpu_task"]
        intent = {
            "round": op["round"],
            "start": start,
            "evidence": evidence,
            "finished": pending["finished"] if interrupted else state["FinishedAt"],
            "job": str(device["job_id"]),
            "reservation": str(device["reservation_token"]),
            "archive": removed_task(directory, device, image),
        }
        if interrupted:
            if {k: v for k, v in pending.items() if k != "interruptions"} != intent:
                raise UpgradeError("The original GPU check recovery identity changed.")
            intent = interrupted_start(directory, device, pending, op["starts"][GPU], state, image)
            expected = expected | {"owner_token": intent["interruptions"][-1]["owner"]}
        else:
            target.verify_gpu_environment(device)
        if pending and not interrupted and pending != intent:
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
    attempts = intent.get("interruptions", [])
    latest = attempts[-1] if attempts else {"started": previous[1], "finished": intent["finished"]}
    if (
        intent["round"] != op["round"]
        or previous != op["evidence"][GPU]
        or new[0] != previous[0]
        or new[2] == previous[2]
        or new[3] != previous[3]
        or any(new[2] == attempt["owner"] for attempt in attempts)
        or op["starts"][GPU] != {"previous": latest["started"], "started": new[1]}
        or datetime.fromisoformat(new[1]) <= datetime.fromisoformat(latest["finished"])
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
