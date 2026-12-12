"""Exercise interruption boundaries with modeled services. No container or CUDA execution."""

import copy
import json
import uuid
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from scripts import compose_candidate_recovery as recovery
from scripts.compose_site_checks import CandidateChecks
from scripts.compose_site_release import ComposeRelease
from scripts.compose_upgrade_resources import UpgradeError
from scripts.deploy_gpu_check import MAX_ROUNDS, expected_report

GPU = "gpu-worker"
OLD = "2026-12-10T01:00:01.123456789Z"
EXIT = "2026-12-10T01:21:00Z"
NEW = "2026-12-10T01:30:00.123456789Z"


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    release = ComposeRelease.__new__(ComposeRelease)
    device = "GPU-" + str(uuid.uuid4())
    evidence = ["a" * 64, OLD, str(uuid.uuid4()), "b" * 64]
    cpu = ["cpu", OLD, "fingerprint"]
    release.op = {
        "source": "original",
        "decision": None,
        "round": str(uuid.uuid4()),
        "invalidated": True,
        "oom": {"matches": True},
        "evidence": {"worker": cpu, GPU: evidence},
        "starts": {
            GPU: {"previous": "never", "started": OLD},
            "worker": {"previous": "never", "started": OLD},
        },
    }
    info = {
        "Id": evidence[0],
        "State": {
            "StartedAt": OLD,
            "FinishedAt": EXIT,
            "Status": "exited",
            "ExitCode": 1,
            "Running": False,
            "Restarting": False,
        },
    }
    inventory = {
        "web": {"State": {"Status": "created"}},
        "tutor": {"State": {"Status": "created"}},
        GPU: info,
        "worker": {
            "Id": "cpu",
            "Config": {"Hostname": "cpu-worker"},
            "State": {"StartedAt": OLD, "Running": True},
        },
    }
    release.inventory = lambda: inventory
    release.member = inventory.__getitem__
    release.original_offline = lambda: None
    release.engine = object()
    saved = []
    release.source = SimpleNamespace(
        record={"token": str(uuid.uuid4()), "phase": "frozen"},
        site=SimpleNamespace(name="candidate"),
        state=tmp_path,
        saved={"gpu": device},
        services=SimpleNamespace(saved={"gpu": device}),
        current_pointer=lambda: "original",
        save=lambda: saved.append(copy.deepcopy(release.op)),
    )
    release.target = SimpleNamespace(
        saved={"gpu": device},
        worker_config=json.dumps({"worker_id": "gpu-test"}),
        require_idle_device=lambda: None,
        device_guard=nullcontext,
        verify_gpu_environment=lambda d: None,
    )
    release.op["cpu_report"] = CandidateChecks(release).expected_cpu_report()
    slot = {"id": device, "job_id": uuid.uuid4(), "reservation_token": uuid.uuid4()}
    snapshot = {"device": slot, "reservations": True, "pending": False}
    db = SimpleNamespace(
        gpu_worker_snapshot=lambda *args: snapshot, connection=lambda name: nullcontext(None)
    )
    release.database = lambda: nullcontext(db)
    directory = tmp_path / "gpu/journal"
    directory.mkdir(parents=True)
    archive = directory / (device + "." + uuid.uuid4().hex + ".done.json")
    archive.write_text(
        json.dumps(
            {
                "job": str(slot["job_id"]),
                "reservation": str(slot["reservation_token"]),
                "purpose": "task",
                "phase": "removed",
            }
        )
    )
    archive.chmod(0o600)
    ready = {"worker": cpu, GPU: [info["Id"], NEW, str(uuid.uuid4()), evidence[3]]}
    monkeypatch.setattr(CandidateChecks, "fresh", lambda self, role: ready[role])
    monkeypatch.setattr(recovery, "observe_daemon", lambda engine: {"matches": True})
    monkeypatch.setattr(recovery, "confirm_slot", lambda *args: None)
    starts = []

    def start(engine, args, timeout):
        assert args == ["start", info["Id"]]
        assert saved[-1]["gpu_recovery"]["round"] == release.op["round"]
        assert saved[-1]["starts"][GPU] == {"previous": OLD}
        starts.append(args)
        # A Docker inspect result is a snapshot, independent of later calls.
        info["State"] = dict(info["State"], Status="running", StartedAt=NEW, Running=True)

    monkeypatch.setattr(recovery, "command", start)
    return SimpleNamespace(
        release=release,
        op=release.op,
        archive=archive,
        ready=ready,
        starts=starts,
        saved=saved,
        snapshot=snapshot,
    )


def test_lost_start_and_cleanup_acknowledgements_do_not_repeat_a_start_or_check(candidate):
    release, op = candidate.release, candidate.op
    old = op["round"]
    recovery.resume_failed_check(release)
    recovery.resume_failed_check(release)
    release.start(GPU)
    assert len(candidate.starts) == 1
    checks = CandidateChecks(release)
    actions = []

    def execute(args, timeout):
        options = dict(zip(args[2::2], args[3::2], strict=True))
        assert options["--owner-token"] == candidate.ready[GPU][2]
        assert options["--started-at"] == NEW
        assert options["--token"] == release.source.record["token"]
        round_id = options["--round-id"]
        actions.append((args[1], round_id))
        if len(actions) == 1:
            raise TimeoutError("lost cleanup acknowledgement")
        request = checks.gpu_request(candidate.ready[GPU], round_id)
        return expected_report(request, cleanup=args[1] == "cleanup")

    checks.execute = execute
    with pytest.raises(TimeoutError):
        checks.verify()
    assert op["round"] == old and op["gpu_recovery"]["round"] == old
    checks.verify()
    checks.verify()
    assert op["round"] != old
    assert actions == [
        ("cleanup", old),
        ("cleanup", old),
        ("check", op["round"]),
        ("cleanup", op["round"]),
    ]
    assert op["gpu_recoveries"][0]["cleanup"]["round_id"] == old
    assert op["gpu_report"]["round_id"] == op["round"]


def test_interruption_before_docker_start_rechecks_original_reservation(candidate, monkeypatch):
    def lost(*args):
        raise TimeoutError

    with monkeypatch.context() as context:
        context.setattr(recovery, "command", lost)
        with pytest.raises(TimeoutError):
            recovery.resume_failed_check(candidate.release)
    intent = copy.deepcopy(candidate.op["gpu_recovery"])
    candidate.op["gpu_recovery"]["reservation"] = str(uuid.uuid4())
    with pytest.raises(UpgradeError, match="intent"):
        recovery.resume_failed_check(candidate.release)
    assert not candidate.starts
    candidate.op["gpu_recovery"] = intent
    recovery.resume_failed_check(candidate.release)
    assert len(candidate.starts) == 1 and candidate.op["gpu_recovery"] == intent


@pytest.mark.parametrize(
    "change",
    [
        "source",
        "web",
        "tutor",
        "decision",
        "cpu",
        "cpu_report",
        "phase",
        "start",
        "missing",
        "device",
        "rounds",
        "exit",
        "archive",
        "owner",
        "fingerprint",
        "cleanup",
    ],
)
def test_unknown_candidate_identity_never_advances_the_round(candidate, change):
    release, op = candidate.release, candidate.op
    old = op["round"]
    if change == "source":
        op["source"] = "changed"
    elif change in {"web", "tutor"}:
        release.member(change)["State"]["Status"] = "exited"
    elif change == "decision":
        op["decision"] = "target"
    elif change == "cpu":
        candidate.ready["worker"] = ["different"]
    elif change == "cpu_report":
        op["cpu_report"]["fingerprint"] = "changed"
    elif change == "phase":
        release.source.record["phase"] = "opening"
    elif change == "start":
        release.member(GPU)["State"]["StartedAt"] = NEW
    elif change == "missing":
        candidate.archive.unlink()
    elif change == "device":
        release.target.saved["gpu"] = "other"
    elif change == "rounds":
        op["gpu_recoveries"] = [{}] * (MAX_ROUNDS - 1)
    elif change == "exit":
        release.member(GPU)["State"]["ExitCode"] = 0
    elif change == "archive":
        candidate.archive.write_text(candidate.archive.read_text().replace("removed", "active"))
    elif change == "cleanup":
        op["gpu_cleanup"] = {"cleanup_passed": True}
    if change in {"owner", "fingerprint"}:
        recovery.resume_failed_check(release)
        release.start(GPU)
        if change == "owner":
            candidate.ready[GPU][2] = op["evidence"][GPU][2]
        else:
            candidate.ready[GPU][3] = "different"
        with pytest.raises(UpgradeError, match="original environment"):
            recovery.complete_recovery(CandidateChecks(release))
    else:
        with pytest.raises(UpgradeError):
            recovery.resume_failed_check(release)
        assert not candidate.starts
    assert op["round"] == old and "gpu_report" not in op


@pytest.mark.parametrize("point", ["reserved", "pending", "recovering"])
def test_rollback_cannot_select_the_source_while_gpu_work_remains(candidate, point):
    release = candidate.release
    release.load_target = lambda: release.target
    if point == "recovering":
        recovery.resume_failed_check(release)
    elif point == "pending":
        candidate.snapshot.update(reservations=False, pending=True)
    with pytest.raises(UpgradeError, match="original apply"):
        release.recover()
    assert candidate.op["decision"] is None
