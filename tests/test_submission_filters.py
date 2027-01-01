"""The owner's submission log includes all modes, independent of formal progress."""

from datetime import UTC, datetime, timedelta
from html import unescape
from unittest.mock import patch

import pytest
from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.utils.translation import override

from core.models import Draft, Problem, Submission
from core.resources import BUDGET_POLICY
from core.submission_history import dashboard_history
from localization.models import ProblemTranslation
from tests.test_learning import current, job, next_version

START = datetime(2026, 1, 1, tzinfo=UTC)


def created(record, stamp=START):
    Submission.objects.filter(pk=record.pk).update(created_at=stamp)
    return record.pk


def ids(response):
    assert response.status_code == 200
    return [row.pk for row in response.context["page"]]


def test_filter_modes_outcome_and_submission_month(catalog, user, other_user, logged_client):
    case = Submission.objects.create(
        user=user,
        version=current(),
        mode="custom",
        source="PRIVATE SELF TEST",
        custom_case='{"args":[[980076]],"expected":0}',
        budget_policy=BUDGET_POLICY,
        budget_units=1,
        budget_day=START.date(),
        budget_state="consumed",
        execution_started_at=START,
        status="finished",
        verdict="accepted",
        finished_at=START,
        result={"custom_cases": [{"actual": "PRIVATE OUTPUT"}]},
    )
    created(case)
    pending = created(job(user, verdict="", status="queued"))
    running = created(job(user, verdict="", status="running"))
    example = created(job(user, mode="run", at=START + timedelta(days=2)))
    wrong = created(
        job(user, verdict="wrong_answer", at=START + timedelta(days=31)),
        START + timedelta(days=31) - timedelta(seconds=1),
    )
    passed = created(
        job(user, at=START + timedelta(days=31, seconds=1)), START + timedelta(days=31)
    )
    peer = created(job(other_user), START - timedelta(days=1))
    assert Client().get("/me/").status_code == 302
    assert logged_client.post("/me/").status_code == 405
    query = {"mode": "custom", "outcome": "accepted", "month": "2026-01"}
    page = logged_client.get("/me/", query)
    assert ids(page) == [case.pk]
    assert page.context["completed"] == 1 and page["Cache-Control"] == "no-store"
    assert page.context["history"]["months"] == ["2026-02", "2026-01"]
    assert all(
        value not in page.content.decode()
        for value in [
            str(peer),
            "2025-12",
            "PRIVATE SELF TEST",
            "980076",
            "PRIVATE OUTPUT",
            "PRIVATE SUBMISSION SOURCE",
        ]
    )
    assert ids(logged_client.get("/me/", dict(query, mode="submit", outcome="wrong_answer"))) == [
        wrong
    ]
    assert ids(logged_client.get("/me/", dict(query, mode="run"))) == [example]
    assert ids(logged_client.get("/me/", {"outcome": "queued"})) == [pending]
    assert ids(logged_client.get("/me/", {"outcome": "running"})) == [running]
    assert set(ids(logged_client.get("/me/", {"outcome": "finished"}))) == {
        case.pk,
        example,
        wrong,
        passed,
    }
    assert ids(logged_client.get("/me/", {"month": "2026-02"})) == [passed]
    no_matches = logged_client.get("/me/", dict(query, outcome="time_limit"))
    assert not ids(no_matches) and "没有符合条件" in no_matches.content.decode()
    assert not ids(logged_client.get("/me/", dict(query, mode="submit")))
    logged_client.force_login(other_user)
    assert ids(logged_client.get("/me/")) == [peer]


@pytest.mark.parametrize(
    "query", [{"month": "2026-03"}, {"month": "xx"}, {"mode": "wrong"}, {"outcome": "cancelled"}]
)
def test_reject_unlisted_choices_without_reflecting_input(logged_client, query):
    assert logged_client.get("/me/", query).status_code == 404


def test_history_filters_do_not_change_draft_or_pagination(catalog, user, logged_client):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    versions = [problem.current for problem in Problem.objects.select_related("current")[:21]]
    Draft.objects.bulk_create(Draft(user=user, version=v, source="# draft") for v in versions)
    saved = [created(job(user, v, mode="run", verdict="syntax_error")) for v in versions]
    latest = job(user, versions[-1], verdict="wrong_answer")
    query = {"mode": "run", "month": "2026-01", "outcome": "syntax_error", "junk": "NEVER-COPY"}
    first = logged_client.get("/me/", query)
    assert first.context["latest_draft_job"]["pk"] == latest.pk
    html = unescape(first.content.decode())
    keep = "mode=run&outcome=syntax_error&month=2026-01"
    assert f"?draft_page=2&page=1&{keep}" in html
    assert f"?page=2&draft_page=1&{keep}#submissions-title" in html
    assert "NEVER-COPY" not in html[html.index('class="grid"') :]
    second = logged_client.get("/me/", dict(query, page=2, draft_page=2))
    assert second.context["drafts"].number == 2
    assert ids(first) + ids(second) == sorted(saved, reverse=True)
    assert b'name="draft_page" value="2"' in second.content


def test_withdrawn_history_keeps_the_original_version_and_translated_timeout(
    catalog, logged_client, user
):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    old = current()
    record = job(user, old, verdict="internal_error")
    record.result = {"label": "等待评测超时，请稍后重新提交。"}
    record.save(update_fields=["result"])
    new = next_version(old)
    job(user, new, mode="run")
    Problem.objects.filter(pk=old.problem_id).update(published=False)
    query = {"outcome": "internal_error"}
    response = logged_client.get("/me/", query, HTTP_ACCEPT_LANGUAGE="en")
    assert ids(response) == [record.pk]
    row = response.context["page"][0]
    assert row.card["content_language"] == "en" and row.version_id == old.pk
    assert "The wait for judging timed out" in response.content.decode()
    ProblemTranslation.objects.filter(version=old).update(published=False)
    after = logged_client.get("/me/", query, HTTP_ACCEPT_LANGUAGE="en")
    assert after.context["page"][0].card["translation_fallback"]
    assert "Chinese original" in after.content.decode()
    # Stored diagnostics are never the display label, even in old records.
    record.result = {"label": "PRIVATE QUEUE ERROR"}
    record.save(update_fields=["result"])
    error = logged_client.get("/me/", query)
    assert "评测服务故障，请稍后重试" in error.content.decode()
    assert b"PRIVATE QUEUE ERROR" not in error.content


def test_page_uses_summary_titles_without_loading_private_code_or_inputs(catalog, user):
    for _ in range(20):
        job(user)
    with (
        override("en"),
        CaptureQueriesContext(connection) as queries,
        patch("localization.presentation.public_problem") as full,
    ):
        results = dashboard_history(user, {})
        assert len(results["page"]) == 20
        for row in results["page"]:
            assert {"source", "custom_case", "environment", "result"} <= row.get_deferred_fields()
            assert row.card["title"] and row.outcome
    assert len(queries) <= 4
    full.assert_not_called()
