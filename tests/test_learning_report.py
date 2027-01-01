"""Operator totals from stored evidence, including withdrawn and revised material."""

import io
import json
from datetime import UTC, datetime, timedelta

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from community.models import Post, State
from core.models import Enrollment, KnowledgeNode, Problem, Submission
from learning.report import learning_report
from organizations.models import Organization, OrganizationEvent
from tests.gpu_evidence_fixtures import job_fixture, version_fixture
from tests.test_learning import current, job, next_version

START = datetime(2024, 2, 1, tzinfo=UTC)
STOP = datetime(2024, 3, 1, tzinfo=UTC)
SECOND = timedelta(seconds=1)


def run_report(**options):
    stream = io.StringIO()
    call_command("learning_report", month="2024-02", stdout=stream, **options)
    return json.loads(stream.getvalue())


@pytest.mark.parametrize(
    "month", ["2024-2", "2024-13", "2024-02-01", "202402", "0001-01", "9999-12", "9998-03"]
)
def test_month_errors_before_database_access(month):
    with pytest.raises(CommandError, match="YYYY-MM"):
        call_command("learning_report", month=month)


@pytest.mark.django_db
def test_empty_month_has_no_rates_or_invented_history():
    report = run_report(paths_now=True)
    assert report["month"] == "2024-02" and not report["month_in_progress"]
    assert report["practice"]["return_fraction"] is None
    assert report["practice"]["learner_versions"]["pass_fraction"] is None
    assert report["practice"]["learner_versions"]["correction_fraction"] is None
    assert report["evaluations"]["internal_error_fraction"] is None
    assert report["package_reviews"]["mean_wait_seconds"] is None
    assert report["paths_now"] == {"enrollments": 0, "completed": 0, "completion_fraction": None}


def test_only_verified_results_count_and_everything_is_aggregate(catalog, user, other_user):
    job(user, at=START - 31 * timedelta(days=1))
    job(other_user, at=START - SECOND)
    job(user, at=START, verdict="wrong_answer")
    job(user, at=START + SECOND, verdict="syntax_error")
    job(user, at=STOP - SECOND)
    job(user, at=STOP)
    job(other_user, at=START + SECOND, mode="run")
    job(other_user, at=START + SECOND, mode="run", verdict="internal_error")
    job(other_user, at=START + SECOND, status="queued", verdict="")
    broken = job(other_user, at=START + SECOND)
    Submission.objects.filter(pk=broken.pk).update(result={})
    with CaptureQueriesContext(connection) as queries:
        report = run_report()
    assert report["practice"] == {
        "learners": 1,
        "previous_learners": 2,
        "returning_learners": 1,
        "return_fraction": 0.5,
        "formal_submissions": 3,
        "learner_versions": {
            "attempted": 1,
            "repeated": 1,
            "passed": 1,
            "pass_fraction": 1,
            "initially_failed": 1,
            "corrected": 1,
            "correction_fraction": 1,
        },
    }
    assert report["evaluations"] == {
        "finished": 6,
        "internal_errors": 1,
        "internal_error_fraction": 1 / 6,
    }
    assert "paths_now" not in report
    text = json.dumps(report)
    assert all(
        s not in text
        for s in ("PRIVATE", "sum-positive", str(broken.pk), "source_digest", "username")
    )
    assert len(queries) == 4
    for query in queries:
        sql = query["sql"]
        if sql.startswith("DECLARE "):
            # PostgreSQL streams iterator() through a named server-side cursor.
            assert " CURSOR " in sql
            sql = sql.partition(" FOR ")[2]
        assert sql.startswith("SELECT") and '"source"' not in sql and '"body"' not in sql
        assert '"auth_user"' not in sql and '"review_note"' not in sql and '"actor_id"' not in sql


def test_equal_finish_times_revisions_accounts_and_later_failures(catalog, user, other_user):
    old = current()
    job(user, old, at=START, verdict="wrong_answer")
    job(user, old, at=START, verdict="wrong_answer")
    job(other_user, old, at=START + SECOND)
    job(user, next_version(old), at=START + SECOND)
    vector = current("dot-product")
    job(user, vector, at=START, verdict="wrong_answer")
    job(user, vector, at=START)
    job(user, vector, at=START + SECOND, verdict="wrong_answer")
    job(user, vector, at=START + 2 * SECOND)
    stats = run_report()["practice"]["learner_versions"]
    assert stats == {
        "attempted": 4,
        "repeated": 2,
        "passed": 3,
        "pass_fraction": 0.75,
        "initially_failed": 1,
        "corrected": 0,
        "correction_fraction": 0,
    }
    other_user.delete()
    assert run_report()["practice"]["learner_versions"]["attempted"] == 3


def test_in_progress_month_and_year_boundary(catalog, user):
    t = datetime(2024, 1, 1, tzinfo=UTC)
    job(user, at=t - SECOND)
    job(user, at=t)
    job(user, at=t + SECOND)
    report = learning_report("2024-01", now=t)
    assert report["month_in_progress"] and report["evaluations"]["finished"] == 1
    assert report["practice"]["return_fraction"] == 1


def test_stored_cuda_contract_including_wrong_answers_and_runs(user, monkeypatch):
    version = version_fixture()
    now = START + timedelta(days=2)
    monkeypatch.setattr(timezone, "now", lambda: now - SECOND)
    job_fixture(user, version, verdict="wrong_answer")
    job_fixture(user, version, mode="run")
    monkeypatch.setattr(timezone, "now", lambda: now)
    correct = job_fixture(user, version)
    month = "2024-02"
    report = learning_report(month, now=now)
    assert report["evaluations"]["finished"] == 3
    assert report["practice"]["formal_submissions"] == 2
    assert report["practice"]["learner_versions"]["corrected"] == 1
    Submission.objects.filter(pk=correct.pk).update(result={})
    assert learning_report(month, now=now)["practice"]["learner_versions"]["passed"] == 0


def test_current_paths_follow_the_visible_exercise_revisions(catalog, user, other_user):
    old = current()
    job(user, old, at=START - timedelta(days=60))
    job(user, current("dot-product"), at=START + SECOND)
    for key, targets in [
        ("short", ["sum-positive"]),
        ("shared", ["sum-positive", "dot-product"]),
        ("reading", []),
        ("gone", ["sum-positive"]),
    ]:
        path = KnowledgeNode.objects.create(
            id=key,
            kind="path",
            title=key,
            published=key != "gone",
            data={
                "steps": [{"kind": "problem", "target": p} for p in targets]
                + [{"kind": "tutorial", "target": "tutorial"}]
            },
        )
        Enrollment.objects.create(user=user, path=path)
        Enrollment.objects.create(user=other_user, path=path)
    assert run_report(paths_now=True)["paths_now"] == {
        "enrollments": 4,
        "completed": 2,
        "completion_fraction": 0.5,
    }
    next_version(old)
    assert run_report(paths_now=True)["paths_now"]["completed"] == 0
    Problem.objects.filter(pk="sum-positive").update(published=False)
    assert run_report(paths_now=True)["paths_now"] == {
        "enrollments": 2,
        "completed": 1,
        "completion_fraction": 0.5,
    }


def test_feedback_visibility_and_multiple_review_rounds(catalog, user):
    for state, kind, at in [
        (State.PUBLISHED, Post.Kind.FEEDBACK, START),
        (State.HIDDEN, Post.Kind.FEEDBACK, START),
        (State.PUBLISHED, Post.Kind.QUESTION, START),
        (State.PUBLISHED, Post.Kind.FEEDBACK, STOP),
    ]:
        post = Post.objects.create(
            author=user, version=current(), kind=kind, state=state, title="PRIVATE", body="PRIVATE"
        )
        Post.objects.filter(pk=post.pk).update(created_at=at)
    first = Organization.objects.create(id="first", name="PRIVATE")
    second = Organization.objects.create(id="second", name="PRIVATE")

    def event(action, seconds, org=first):
        row = OrganizationEvent.objects.create(
            organization=org, target_kind="package_revision", target_id="217", action=action
        )
        OrganizationEvent.objects.filter(pk=row.pk).update(created_at=START + seconds * SECOND)

    event("submit", -60)
    event("reject", 10)
    event("submit", 20)
    event("approve", 30)
    event("submit", 31)
    event("cancel", 32)
    event("reject", 33)
    event("submit", 40)
    event("approve", 50, second)
    event("approve", 29 * 86400)
    report = run_report()
    assert report["published_feedback"] == 1
    assert report["package_reviews"] == {
        "approved": 2,
        "rejected": 2,
        "timed_decisions": 2,
        "mean_wait_seconds": 40,
    }
    assert "PRIVATE" not in json.dumps(report)
