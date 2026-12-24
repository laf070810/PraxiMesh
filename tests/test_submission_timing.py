"""Private queue times come from the submitted job, independently of its score."""

from datetime import timedelta

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from test_showcase import enable, job, shared, url

from core.models import Submission


@pytest.fixture
def timed(catalog, user):
    end = timezone.now()
    row = job(user, elapsed=725, started_at=end - timedelta(seconds=1.5), finished_at=end)
    Submission.objects.filter(pk=row.pk).update(created_at=end - timedelta(seconds=23.875))
    row.refresh_from_db()
    return row


def test_private_timing_separates_queue_processing_and_cases(timed, logged_client, other_user):
    path = reverse("submission", args=[timed.pk])
    response = logged_client.get(path)
    text = response.content.decode()
    assert "总等待" not in text and "用例累计耗时 725 ms" in text
    assert response.context["timing"] == {
        "queue": "22.375",
        "processing": "1.500",
        "total": "23.875",
    }
    for value in ("22.375", "1.500", "23.875"):
        assert value + " 秒" in text
    assert response["Cache-Control"] == "no-store"
    page = logged_client.get(path, HTTP_ACCEPT_LANGUAGE="en").content.decode()
    assert "725 ms across test cases" in page and "Total wait" not in page
    assert "In queue" in page and "Processing" in page and "23.875 s" in page
    logged_client.force_login(other_user)
    assert logged_client.get(path).status_code == 404


def test_sharing_a_pass_does_not_publish_the_wait(timed, logged_client, user):
    enable(logged_client, user)
    entry = shared(logged_client, timed)
    for path in (url("entry", entry.pk), url("profile", user.username)):
        page = Client().get(path)
        assert page.status_code == 200
        for field in (b"submission-timing", b"22.375", b"23.875", b"725 ms"):
            assert field not in page.content


@pytest.mark.parametrize("status", ["running", "queued"])
def test_unfinished_tasks_do_not_show_final_durations(timed, logged_client, status):
    Submission.objects.filter(pk=timed.pk).update(status=status, verdict="", result={})
    page = logged_client.get(reverse("submission", args=[timed.pk]))
    assert b"data-poll-url" in page.content and b"submission-timing" not in page.content


@pytest.mark.parametrize("bad", ["missing_start", "missing_end", "early_start", "late_start"])
def test_missing_or_inverted_times_do_not_hide_case_information(timed, logged_client, bad):
    if bad == "missing_start":
        timed.started_at = None
    elif bad == "missing_end":
        timed.finished_at = None
    elif bad == "early_start":
        timed.started_at = timed.created_at - timedelta(microseconds=1)
    else:
        timed.started_at = timed.finished_at + timedelta(microseconds=1)
    timed.save(update_fields=["started_at", "finished_at"])
    text = logged_client.get(reverse("submission", args=[timed.pk])).content.decode()
    assert "submission-timing" not in text and "用例累计耗时 725 ms" in text


def test_run_can_finish_without_any_case_time(timed, logged_client):
    Submission.objects.filter(pk=timed.pk).update(
        mode="run", result={}, verdict="internal_error", started_at=timed.created_at
    )
    response = logged_client.get(reverse("submission", args=[timed.pk]))
    assert response.context["timing"]["queue"] == "0.000"
    assert response.context["timing"]["processing"] == "23.875"
    assert "用例累计耗时" not in response.content.decode()


def test_missing_case_time_is_distinct_from_zero(timed, logged_client):
    path = reverse("submission", args=[timed.pk])
    timed.result.pop("elapsed_ms")
    timed.save(update_fields=["result"])
    text = logged_client.get(path).content.decode()
    assert "个用例通过" in text and "用例累计耗时" not in text
    timed.result["elapsed_ms"] = 0
    timed.save(update_fields=["result"])
    assert "用例累计耗时 0 ms" in logged_client.get(path).content.decode()


def test_millisecond_rounding_and_conflicting_execution_start(timed):
    from core.submission_history import submission_timing

    timed.started_at = timed.created_at + timedelta(microseconds=600)
    timed.finished_at = timed.created_at + timedelta(microseconds=1300)
    assert submission_timing(timed) == {"queue": "0.001", "processing": "0.000", "total": "0.001"}
    timed.execution_started_at = timed.finished_at + timedelta(microseconds=1)
    assert submission_timing(timed) is None
