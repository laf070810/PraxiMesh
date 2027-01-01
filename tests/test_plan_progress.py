"""A learner's new work on the exact versions chosen by a private plan."""

from datetime import timedelta

from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone, translation

from coaching import evidence, plan_progress, plans
from coaching.forms import GoalForm
from coaching.models import LearningPlan
from core.models import Problem, Submission
from tests.test_learning import current, job, next_version


def fixed(user, *versions):
    return LearningPlan.objects.create(
        user=user,
        targets=[],
        suggestions=[
            {
                "version_id": v.pk,
                "digest": v.digest,
                "concepts": v.data["concepts"],
                "reason": "goal",
            }
            for v in versions
        ],
    )


def detail(client, plan):
    return client.get(reverse("coaching:plan", args=[plan.pk]))


def test_native_goal_form_rejects_overflow_without_replacing_current_plan(
    catalog, logged_client, user
):
    original = fixed(user, current())
    path = reverse("coaching:goals")
    available = logged_client.get(path).context["form"].fields["targets"].choices
    chosen = [key for key, _ in available[:9]]
    assert len(chosen) == 9
    response = logged_client.post(path, {"targets": chosen})
    assert response.status_code == 400
    assert "targets" in response.context["form"].errors
    assert response.context["form"]["targets"].value() == chosen
    assert LearningPlan.objects.get(user=user, active=True) == original
    assert logged_client.post(path, {"targets": chosen[:8]}).status_code == 302
    replacement = LearningPlan.objects.get(user=user, active=True)
    assert [goal["id"] for goal in replacement.targets] == chosen[:8]


def test_large_catalog_reserves_a_place_for_the_goal_and_allows_jumping(
    db, settings, user, logged_client
):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    plan = plans.create(user, ["key-value-cache"])
    keys = [s["version_id"] for s in plan.suggestions]
    assert len(set(keys)) == len(keys) <= 24
    assert keys[-1] == current("cached-decoder-step").pk
    assert current("decoder-block").pk in keys
    assert current("approved-ledger-report").pk not in keys
    with translation.override("en"):
        page = logged_client.get(
            reverse("coaching:plan", args=[plan.pk]), HTTP_ACCEPT_LANGUAGE="en"
        )
        assert all(
            not row["problem"]["translation_fallback"] for row in page.context["suggestions"]
        )
    goals = [
        "sequences",
        "matrices",
        "staging-area",
        "key-value-cache",
        "commit-history",
        "three-way-merge",
    ]
    combined = plans.create(user, goals)
    assert len(combined.suggestions) == 24
    assert set(goals) <= {c for row in combined.suggestions for c in row["concepts"]}
    assert len({row["version_id"] for row in combined.suggestions}) == 24
    plan.refresh_from_db()
    assert not plan.active and [s["version_id"] for s in plan.suggestions] == keys


def test_skip_restore_and_verified_progress_follow_all_entry_points(
    catalog, logged_client, user, other_user, monkeypatch
):
    one, two = current(), current("dot-product")
    plan = fixed(user, one, two)
    state = plan_progress.active_for(user)
    assert state["upcoming"]["version_id"] == one.pk
    assert state["remaining"] == state["total"] == 2
    plans.action(user, plan.pk, "skip", one.pk)
    state = plan_progress.active_for(user)
    assert state["skipped"] == 1 and state["upcoming"]["version_id"] == two.pk
    wrong = job(user, two, "wrong_answer")
    assert (
        reverse("coaching:diagnosis", args=[wrong.pk])
        in detail(logged_client, plan).content.decode()
    )
    first_pass = job(user, two)
    job(user, two)
    job(user, two, "wrong_answer")
    monkeypatch.setattr(evidence, "MAX_RECORDS", 1)
    assert not evidence.build(user)["cards"][0]["accepted"]
    for url in ("/me/", "/coaching/", reverse("submission", args=[first_pass.pk])):
        response = logged_client.get(url)
        progress = response.context["active_plan"]
        assert progress["id"] == plan.pk and progress["passed"] == 1
        assert progress["upcoming"] is None and b"data-plan-complete" not in response.content
        assert "no-store" in response["Cache-Control"]
    page = detail(logged_client, plan)
    assert reverse("submission", args=[first_pass.pk]) in page.content.decode()
    assert page.context["suggestions"][1]["result"]["id"] == first_pass.pk
    assert first_pass.source not in page.content.decode()
    plans.action(user, plan.pk, "restore", one.pk)
    assert plan_progress.active_for(user)["upcoming"]["version_id"] == one.pk
    job(user, one)
    assert b"data-plan-complete" in detail(logged_client, plan).content
    assert not plan_progress.active_for(other_user, after=first_pass)
    peer = Client()
    peer.force_login(other_user)
    assert detail(peer, plan).status_code == 404
    assert b"data-plan-progress" not in peer.get("/me/").content
    plans.action(user, plan.pk, "close")
    assert not plan_progress.active_for(user)
    assert b"data-plan-progress" not in detail(logged_client, plan).content
    assert str(first_pass.pk) not in detail(logged_client, plan).content.decode()


def test_prior_pass_stale_review_and_jobs_sent_before_creation_do_not_count(catalog, user):
    version = current()
    earlier = job(user, version, at=timezone.now() - timedelta(days=35))
    plan = plans.create(user, ["functions"])
    pinned = next(row for row in plan.suggestions if row["version_id"] == version.pk)
    assert pinned["reason"] == "spaced_review"
    queued_before = job(user, version)
    queued_before.created_at = plan.created_at - timedelta(seconds=1)
    queued_before.save(update_fields=["created_at"])
    invalid = job(user, version)
    invalid.result = {}
    invalid.save(update_fields=["result"])
    for attempt in (
        earlier,
        queued_before,
        invalid,
        job(user, version, mode="run"),
        job(user, version, "internal_error"),
        job(user, version, status="running"),
        job(user, current("stable-softmax")),
    ):
        assert plan_progress.active_for(user, after=attempt) is None
    assert plan_progress.active_for(user)["passed"] == 0
    assert plan_progress.active_for(user, after=job(user, version))["passed"] == 1


def test_version_change_withdrawal_digest_and_skipped_completion(catalog, user, logged_client):
    a, b, c, d = current(), current("word-count"), current("lower-bound"), current("transpose")
    plan = fixed(user, a, b, c, d)
    saved = list(plan.suggestions)
    plans.action(user, plan.pk, "skip", a.pk)
    passed = job(user, a)
    next_version(a)
    newer = job(user, next_version(b))
    Problem.objects.filter(pk=c.problem_id).update(published=False)
    page = detail(logged_client, plan)
    progress = page.context["active_plan"]
    assert progress["total"] == 4 and progress["passed"] == 1
    assert progress["unavailable"] == 2 and not progress["skipped"]
    assert progress["upcoming"]["version_id"] == d.pk
    assert plan_progress.active_for(user, after=newer) is None
    html = page.content.decode()
    assert str(passed.pk) in html and str(newer.pk) not in html
    assert c.data["title"] not in html and "PRIVATE" not in html
    plan.refresh_from_db()
    assert plan.suggestions == saved
    plan.suggestions[-1]["digest"] = "0" * 64
    plan.save(update_fields=["suggestions"])
    assert not plan_progress.active_for(user, after=job(user, d))
    page = detail(logged_client, plan)
    assert page.context["active_plan"]["unavailable"] == 3
    assert d.data["title"] not in page.content.decode()
    assert b"data-plan-complete" not in page.content


def test_queries_are_batched_and_read_only(catalog, user):
    versions = [p.current for p in Problem.objects.select_related("current")[:24]]
    for version in versions:
        job(user, version, "wrong_answer")
    plan = fixed(user, *versions)
    for version in versions:
        job(user, version, "wrong_answer")
    with translation.override("en"):
        with CaptureQueriesContext(connection) as choices:
            assert len(GoalForm().fields["targets"].choices) > 8
        assert len(choices) <= 2
        # Inspect ORM statements before PostgreSQL wraps a streamed SELECT
        # in DECLARE CURSOR for QuerySet.iterator().
        statements = []

        def capture(execute, sql, params, many, context):
            statements.append(sql)
            return execute(sql, params, many, context)

        with connection.execute_wrapper(capture):
            rows = plans.present(plan)["suggestions"]
            assert all(row["problem"]["title"] for row in rows)
        assert 0 < len(statements) <= 3
        assert all('"core_submission"."source"' not in sql for sql in statements)
        assert all(sql.lstrip().startswith("SELECT") for sql in statements)
    assert Submission.objects.filter(user=user).count() == 48
