"""Private completion dates and corrections from stored formal evidence."""

from datetime import UTC, date, datetime, timedelta

from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.models import Problem, Submission
from learning.activity import month_activity
from localization.models import ProblemTranslation
from tests.test_learning import current, job, next_version

URL = "/learning/activity/"
LEAP = datetime(2024, 2, 29, tzinfo=UTC)
SECOND = timedelta(seconds=1)


def read(client, **params):
    response = client.get(URL, params)
    assert response.status_code == 200
    assert "no-store" in response["Cache-Control"]
    return response


def test_calendar_is_private_read_only_and_dates_are_exact(catalog, logged_client):
    assert reverse("learning:activity") == URL
    response = Client().get(URL)
    assert response.status_code == 302
    assert response.url.endswith("?next=/learning/activity/")
    assert logged_client.post(URL).status_code == 405
    for page in ["/me/", "/learning/"]:
        assert f'href="{URL}"' in logged_client.get(page).content.decode()
    for query in [
        "day=2024-02-30",
        "day=20240228",
        "month=2024-3",
        "month=202413",
        "month=2024-13",
        "month=2024-W03",
        "day=9999-02-01",
        "month=9999-12",
        "month=2024-02&day=2024-02-29",
        "show=all",
        "day=2024-02-29&show=corrected",
    ]:
        assert logged_client.get(URL + "?" + query).status_code == 404
    response = read(logged_client)
    ctx = response.context
    assert ctx["selected"].isoformat()[:7] == ctx["current_month"]
    assert ctx["next_month"] is None and ctx["attempts"] == 0
    assert "运行样例不会计入日历" in response.content.decode()
    old = read(logged_client, month="2024-01").context
    assert (old["previous_month"], old["next_month"]) == ("2023-12", "2024-02")
    assert old["selected"] is None
    assert read(logged_client, month="0001-01").context["previous_month"] is None


def test_only_verified_results_of_this_learner_in_the_utc_month(
    catalog, logged_client, user, other_user
):
    job(user, verdict="wrong_answer", at=datetime(2024, 1, 31, 23, 59, 59, tzinfo=UTC))
    first = job(user, at=datetime(2024, 2, 1, tzinfo=UTC))
    job(user, at=datetime(2024, 3, 1, tzinfo=UTC))
    past = job(user, verdict="syntax_error", at=LEAP - 2 * SECOND)
    last = job(user, verdict="wrong_answer", at=LEAP - SECOND)
    accepted = job(user, at=LEAP)
    again = job(user, at=LEAP + SECOND)
    wrong = job(user, current("dot-product"), verdict="wrong_answer", at=LEAP + 2 * SECOND)
    incomplete = job(user, at=LEAP)
    Submission.objects.filter(pk=incomplete.pk).update(result={})
    excluded = [
        job(user, mode="run", at=LEAP),
        job(user, verdict="internal_error", at=LEAP),
        job(user, status="queued", verdict="", at=LEAP),
        job(other_user, at=LEAP),
        incomplete,
    ]
    page = read(logged_client, month="2024-02")
    ctx = page.context
    assert ctx["selected"] == LEAP.date()
    assert (ctx["active_days"], ctx["attempts"], ctx["problems"], ctx["passed"]) == (3, 6, 2, 1)
    assert [r["attempt"].pk for r in ctx["records"]] == [wrong.pk, again.pk, accepted.pk]
    assert ctx["weeks"][-1][3]["count"] == 3
    assert ctx["weeks"][-1][3]["accepted"] == 2
    html = page.content.decode()
    assert "PRIVATE SUBMISSION SOURCE" not in html
    assert all(str(j.pk) not in html for j in [*excluded, first, past])
    assert reverse("coaching:diagnosis", args=[wrong.pk]) in html
    day = read(logged_client, day="2024-02-28")
    assert [r["attempt"].pk for r in day.context["records"]] == [last.pk, past.pk]
    assert not read(logged_client, day="2024-02-27").context["records"]
    corrected = read(logged_client, month="2024-02", show="corrected")
    assert corrected.context["correction_count"] == 1
    pair = corrected.context["records"][0]["attempt"]
    assert pair.pk == accepted.pk and pair.previous_error.pk == last.pk
    diff = reverse("source_diff", args=[last.pk, accepted.pk])
    assert diff in html and diff in corrected.content.decode()
    assert logged_client.get(diff).status_code == 200
    logged_client.force_login(other_user)
    assert logged_client.get(diff).status_code == 404
    assert read(logged_client, month="2024-02").context["attempts"] == 1


def test_archived_revisions_keep_their_own_titles_and_do_not_pair(catalog, logged_client, user):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    logged_client.cookies["django_language"] = "en"
    old = current()
    failure = job(user, old, "wrong_answer", at=LEAP)
    new = next_version(old)
    job(user, new, at=LEAP + SECOND)
    job(user, new, "wrong_answer", at=LEAP + 2 * SECOND)
    job(user, new, at=LEAP + 2 * SECOND)
    Problem.objects.filter(pk=old.problem_id).update(published=False)
    response = read(logged_client, month="2024-02")
    ctx = response.context
    assert ctx["problems"] == ctx["passed"] == 1 and ctx["correction_count"] == 0
    assert all(row["archived"] for row in ctx["records"])
    assert ctx["records"][-1]["title"] == "Sum only positive values"
    assert ctx["records"][0]["translation_fallback"]
    html = response.content.decode()
    assert "Practice calendar" in html and "Archived" in html and "Mon" in html
    assert reverse("submission", args=[failure.pk]) in html
    assert "/coaching/diagnosis/" not in html
    ProblemTranslation.objects.filter(version=old).update(published=False)
    assert "Sum only positive values" not in read(logged_client, month="2024-02").content.decode()


def test_repeat_corrections_page_by_day_or_month_without_reading_code(catalog, logged_client, user):
    version = current()

    def series(index):
        job(user, version, "wrong_answer", at=LEAP + 2 * index * SECOND)
        return job(user, version, at=LEAP + (2 * index + 1) * SECOND)

    def load():
        with CaptureQueriesContext(connection) as queries:
            result = month_activity(
                user,
                anchor=LEAP.date(),
                selected=None,
                corrected=True,
                page=1,
                now=LEAP + timedelta(hours=2),
            )
        assert all('"core_submission"."source"' not in query["sql"] for query in queries)
        return len(queries), result

    first = series(0)
    few, _ = load()
    for n in range(1, 11):
        series(n)
    job(user, at=LEAP + timedelta(hours=3))
    many, summary = load()
    assert few == many and summary["attempts"] == 22
    assert summary["correction_count"] == 11
    assert len(summary["records"]) == 10
    daily = read(logged_client, month="2024-02")
    assert "?day=2024-02-29&amp;page=2#results" in daily.content.decode()
    assert read(logged_client, day="2024-02-29", page=3).context["selected"] == date(2024, 2, 29)
    corrected = read(logged_client, month="2024-02", show="corrected")
    assert "?month=2024-02&amp;show=corrected&amp;page=2#results" in corrected.content.decode()
    last = read(logged_client, month="2024-02", show="corrected", page=2)
    assert [r["attempt"].pk for r in last.context["records"]] == [first.pk]
