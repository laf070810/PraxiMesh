"""Check worker admission during idle revalidation, including a real WASI run."""

import json
import os
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from core.management.commands import judge_worker, sandbox_check, wasi_service
from core.models import ProblemVersion, WorkerHealth
from core.queue import enqueue, worker_available
from core.result_evidence import verified_evidence
from judge.sandbox import Execution
from judge.wasi_policy import POLICY_VERSION

HOUR = 3600


class StopLoop(Exception):
    pass


@pytest.fixture
def loop(db, settings, tmp_path, monkeypatch):
    path = tmp_path / "checks.json"
    settings.JUDGE_ENABLED = True
    settings.JUDGE_BACKEND = "wasi"
    settings.JUDGE_RECEIPT = str(path)
    clock = SimpleNamespace(now=100000, elapsed=0)
    timer = SimpleNamespace(time=lambda: clock.now, monotonic=lambda: clock.elapsed)
    probes = [("a", "first", "ok", 1, "python"), ("b", "next", "ok", 2, "python")]
    sandbox = Mock()
    sandbox.preflight.return_value = {"policy": POLICY_VERSION}
    seen = []

    def execute(source, *args):
        seen.append(source)
        return Execution("ok", 1 if source == "first" else 2)

    sandbox.execute.side_effect = execute
    for module in (judge_worker, sandbox_check):
        monkeypatch.setattr(module, "configured_sandbox", lambda: sandbox)
    monkeypatch.setattr(sandbox_check, "time", timer)
    monkeypatch.setattr(sandbox_check, "probes_for", lambda identity: probes)
    monkeypatch.setattr(judge_worker, "time", SimpleNamespace(sleep=lambda seconds: None))
    monkeypatch.setattr(wasi_service, "time", timer)
    monkeypatch.setattr(judge_worker, "configured_fingerprint", lambda: "f" * 64)
    return SimpleNamespace(clock=clock, seen=seen, path=path, sandbox=sandbox, probes=probes)


def test_service_rechecks_only_between_jobs(loop, monkeypatch):
    claims = []
    original = None
    job = SimpleNamespace(version=SimpleNamespace(data={}), source="task", mode="run", id=1)

    def claim(*args, **kwargs):
        nonlocal original
        assert WorkerHealth.objects.get().ready
        claims.append(len(loop.seen))
        if len(claims) == 1:
            original = loop.path.read_bytes()
            loop.clock.now += 23 * HOUR - 1
        elif len(claims) == 2:
            loop.clock.now += 1
        elif len(claims) == 3:
            assert loop.seen == ["first", "next", "first"]
            assert loop.path.read_bytes() == original
            return job
        elif len(claims) == 4:
            assert loop.path.read_bytes() == original
            loop.clock.now += 20
        elif len(claims) == 5:
            assert json.loads(loop.path.read_bytes()) == {
                **json.loads(original),
                "created": 100000 + 23 * HOUR,
            }
            loop.clock.now += 23 * HOUR
        elif len(claims) == 7:
            raise StopLoop

    def evaluate(*args):
        loop.seen.append("task")
        return {"verdict": "accepted"}

    monkeypatch.setattr(judge_worker, "claim", claim)
    monkeypatch.setattr(judge_worker, "evaluate", evaluate)
    monkeypatch.setattr(judge_worker, "finish", lambda *args: True)
    with pytest.raises(StopLoop):
        call_command("wasi_service", worker_id="recheck")
    assert claims == [2, 2, 3, 4, 5, 6, 7]
    assert loop.seen == ["first", "next", "first", "task", "next", "first", "next"]
    assert loop.path.stat().st_mode & 0o777 == 0o600
    assert not WorkerHealth.objects.get().ready


def test_busy_service_stops_at_expiry_without_skipping_a_job(loop, monkeypatch):
    seen = []
    original = None

    def claim(*args, **kwargs):
        nonlocal original
        if not seen:
            original = loop.path.read_bytes()
        assert len(seen) < 2
        return SimpleNamespace(
            version=SimpleNamespace(data={}), source="task", mode="run", id=len(seen) + 1
        )

    def finish(job, *args):
        loop.clock.now += (23 if job.id == 1 else 1) * HOUR
        seen.append(job.id)
        return True

    monkeypatch.setattr(judge_worker, "claim", claim)
    monkeypatch.setattr(judge_worker, "evaluate", lambda *args: {"verdict": "accepted"})
    monkeypatch.setattr(judge_worker, "finish", finish)
    with pytest.raises(CommandError, match="expired"):
        call_command("wasi_service", worker_id="busy")
    assert seen == [1, 2]
    assert loop.seen == ["first", "next"]
    assert loop.path.read_bytes() == original
    assert not WorkerHealth.objects.get().ready


@pytest.mark.parametrize(
    "failure",
    [
        "wrong-result",
        "environment-at-start",
        "environment-at-end",
        "expired",
        "elapsed",
        "rollback",
        "missing",
        "replaced",
        "different-suite",
        "write-error",
        "expired-during-write",
    ],
)
def test_incomplete_recheck_never_renews_or_keeps_admission(loop, monkeypatch, failure):
    original = None
    calls = 0

    def claim(*args, **kwargs):
        nonlocal calls, original
        calls += 1
        if calls == 1:
            original = loop.path.read_bytes()
            loop.clock.now += 23 * HOUR
            if failure == "environment-at-start":
                loop.sandbox.preflight.return_value = {"different": True}
            return
        assert calls == 2
        assert loop.path.read_bytes() == original
        if failure == "wrong-result":
            loop.sandbox.execute.side_effect = None
            loop.sandbox.execute.return_value = Execution("ok", True)
        elif failure == "environment-at-end":
            loop.sandbox.preflight.return_value = {"different": True}
        elif failure == "expired":
            loop.clock.now += HOUR
        elif failure == "elapsed":
            loop.clock.elapsed = 24 * HOUR
        elif failure == "rollback":
            loop.clock.now -= 1
        elif failure == "missing":
            loop.path.unlink()
        elif failure == "replaced":
            other = json.loads(original) | {"created": 100100}
            loop.path.write_text(json.dumps(other))
        elif failure == "different-suite":
            loop.probes.reverse()
        elif failure == "write-error":
            monkeypatch.setattr(sandbox_check.os, "replace", Mock(side_effect=OSError("no space")))
        elif failure == "expired-during-write":
            dump = json.dump

            def delayed(*args, **kwargs):
                dump(*args, **kwargs)
                loop.clock.now += HOUR

            monkeypatch.setattr(sandbox_check.json, "dump", delayed)

    monkeypatch.setattr(judge_worker, "claim", claim)
    with pytest.raises(CommandError):
        call_command("wasi_service", worker_id="error")
    assert not WorkerHealth.objects.get().ready
    assert not list(loop.path.parent.glob(".sandbox-*"))
    if failure == "missing":
        assert not loop.path.exists()
    elif failure == "replaced":
        assert json.loads(loop.path.read_bytes())["created"] == 100100
    else:
        assert loop.path.read_bytes() == original


@pytest.mark.parametrize("service", ["judge_worker", "wasi_service"])
def test_one_shot_and_manual_workers_do_not_refresh(loop, monkeypatch, service):
    if service == "judge_worker":
        call_command("sandbox_check")
    monkeypatch.setattr(wasi_service, "RECHECK_AFTER", 0)
    calls = 0

    def claim(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise StopLoop

    monkeypatch.setattr(judge_worker, "claim", claim)
    if service == "judge_worker":
        with pytest.raises(StopLoop):
            call_command(service, worker_id="manual")
    else:
        call_command(service, worker_id="once", once=True)
    assert loop.seen == ["first", "next"]
    assert not WorkerHealth.objects.get().ready


@pytest.mark.sandbox
@pytest.mark.skipif(
    os.environ.get("RUN_SANDBOX_TESTS") != "1" or os.environ.get("JUDGE_BACKEND") != "wasi",
    reason="Requires the configured real WASI runtime",
)
def test_full_recheck_with_real_submission(catalog, user, settings, tmp_path, monkeypatch):
    """Start early in a private service. Keep the real clock and every isolation probe."""
    path = tmp_path / "service.json"
    settings.JUDGE_ENABLED = True
    settings.JUDGE_RECEIPT = str(path)
    version = ProblemVersion.objects.get(problem_id="sum-positive")
    monkeypatch.setattr(wasi_service, "RECHECK_AFTER", 0)
    claim = judge_worker.claim
    original = None
    jobs = []
    polls = 0

    def submit_between_probes(*args, **kwargs):
        nonlocal original, polls
        polls += 1
        current = json.loads(path.read_bytes())
        if original is None:
            original = current
        assert worker_available()
        if polls == 2:
            jobs.append(enqueue(user, version, version.data["reference"], "submit"))
        if current != original:
            assert current["created"] > original["created"]
            assert current == original | {"created": current["created"]}
            sandbox_check.check_receipt(current["identity"])
            if len(jobs) == 1:
                assert polls == len(original["passed"]) + 2
                jobs.append(enqueue(user, version, version.data["reference"], "submit"))
                return claim(*args, **kwargs)
            assert polls == len(original["passed"]) + 3
            raise StopLoop
        assert polls <= len(original["passed"]) + 1
        return claim(*args, **kwargs)

    monkeypatch.setattr(judge_worker, "claim", submit_between_probes)
    with pytest.raises(StopLoop):
        call_command("wasi_service", worker_id="real-recheck")
    assert len(jobs) == 2 and jobs[0].pk != jobs[1].pk
    for job in jobs:
        job.refresh_from_db()
        assert job.result["verdict"] == "accepted" and job.budget_state == "consumed"
        assert verified_evidence(job)["passed"] == len(version.data["tests"])
    assert not WorkerHealth.objects.get().ready
