"""Private, version-specific review under the same result window as coaching plans."""

from datetime import timedelta

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone, translation

from coaching import evidence, plans
from core.content import digest
from core.models import KnowledgeNode, Problem, ProblemVersion, Submission
from localization.models import KnowledgeTranslation, ProblemTranslation
from localization.packages import import_translations, load_translations
from tests.test_showcase import job

pytestmark = pytest.mark.django_db


@pytest.fixture
def version(catalog):
    return Problem.objects.get(pk="sum-positive").current


def revise(previous, offset=1):
    revision = previous.revision + offset
    data = dict(previous.data, revision=revision, title=f"练习修订 {revision}")
    version = ProblemVersion.objects.create(
        problem_id=previous.problem_id, revision=revision, data=data, digest=digest(data)
    )
    Problem.objects.filter(pk=previous.problem_id).update(current=version)
    return version


def review(client, **filters):
    return client.get(reverse("coaching:analysis"), filters)


def test_review_pairs_latest_result_with_last_pass_of_same_version(
    version, user, other_user, logged_client
):
    older = job(user, version=version)
    passed = job(user, version=version)
    missed = job(user, version=version, passed=0)
    job(user, version=version, mode="run")
    job(user, version=version, result={})
    foreign = job(other_user, version=version)
    page = review(logged_client, subject="functions", review="retry")
    assert page.status_code == 200
    assert page.context["summary"]["versions"] == 1
    assert page.context["summary"]["current_passes"] == 1
    assert page.context["filters"]["retry"][1] == 1
    assert page.context["filters"]["unpassed"][1] == 0
    assert page.context["excluded"] == 1
    (card,) = page.context["cards"]
    assert card["last_pass_id"] == passed.pk and card["latest_id"] == missed.pk
    assert card["formal_results"] == 3
    body = page.content.decode()
    assert reverse("submission", args=[passed.pk]) in body
    assert reverse("submission", args=[missed.pk]) in body
    assert reverse("coaching:diagnosis", args=[missed.pk]) in body
    assert "python-function-v1" not in body and "Python 函数" in body
    for value in (foreign.pk, older.pk, "PRIVATE-", "SENTINEL", "UNTRUSTED-"):
        assert str(value) not in body
    visitor = Client()
    assert review(visitor).status_code == 302
    visitor.force_login(other_user)
    response = review(visitor, review="retry")
    assert not response.context["cards"]
    assert str(passed.pk) not in response.content.decode()
    assert visitor.get(reverse("coaching:diagnosis", args=[missed.pk])).status_code == 404
    job(user, version=version)
    assert not review(logged_client, review="retry").context["cards"]


def test_earlier_pass_never_counts_for_current_version_or_pairs_across_versions(
    version, user, logged_client
):
    job(user, version=version)
    new = revise(version)
    failed = job(user, version=new, passed=0)
    page = review(logged_client, subject="programming")
    stats = page.context["summary"]
    assert stats["versions"] == 2 and stats["distinct_problems"] == 1
    assert stats["accepted_problems"] == 1 and stats["current_passes"] == 0
    assert stats["recent_failure_versions"] == 0
    assert [(str(k), n) for k, n in stats["kinds"]] == [("Python 函数", 2)]
    assert page.context["filters"]["archived"][1] == 1
    archived = review(logged_client, review="archived").content.decode()
    assert "旧版的成绩" in archived and new.data["title"] not in archived
    assert reverse("problem", args=[version.problem_id]) in archived
    (current,) = review(logged_client, review="unpassed").context["cards"]
    assert current["latest_id"] == failed.pk and current["last_pass_id"] is None
    assert not review(logged_client, review="retry").context["cards"]
    Problem.objects.filter(pk=version.problem_id).update(current=None)
    assert not review(logged_client).context["cards"]
    assert logged_client.get(reverse("coaching:diagnosis", args=[failed.pk])).status_code == 404


def test_review_window_precedes_filters_and_does_not_count_skipped_records(
    version, user, logged_client, monkeypatch
):
    monkeypatch.setattr(evidence, "MAX_RECORDS", 3)
    job(user, version=version)
    job(user, version=version, passed=0)
    job(user, version=Problem.objects.get(pk="word-count").current)
    job(user, version=version, result={})
    job(user, version=version, mode="run")
    page = review(logged_client, subject="functions", review="unpassed")
    assert page.context["examined"] == 3 and page.context["limited"]
    assert page.context["excluded"] == 1
    assert page.context["summary"]["current_passes"] == 0
    assert page.context["filters"]["retry"][1] == 0
    assert "更早的通过记录" in page.content.decode()
    (record,) = page.context["cards"]
    assert not record["accepted"] and record["formal_results"] == 1


def test_review_expiry_and_filters_are_per_version(version, user, logged_client):
    record = job(user, version=version, passed=0)
    old = timezone.now() - timedelta(days=34)
    Submission.objects.filter(pk=record.pk).update(
        started_at=old - timedelta(seconds=1), finished_at=old
    )
    assert not evidence.build(user, now=old + timedelta(days=30))["cards"][0]["stale"]
    assert evidence.build(user, now=old + timedelta(days=30, seconds=1))["cards"][0]["stale"]
    job(user, version=revise(version))
    page = review(logged_client, subject="functions", review="stale")
    assert page.context["filters"]["archived"][1] == 1
    assert page.context["filters"]["unpassed"][1] == 1
    assert [row["version_id"] for row in page.context["cards"]] == [version.pk]


def test_review_navigation_tracks_current_published_concept_types(version, user, logged_client):
    plans.create(user, ["functions"])
    job(user, version=version)
    job(user, version=Problem.objects.get(pk="dot-product").current)
    job(user, version=Problem.objects.get(pk="trapezoid-samples").current)
    # All three involve sequences. Two concepts belong to programming on sum-positive.
    for subject, count in (("machine-learning", 1), ("numerical", 2), ("programming", 3)):
        assert review(logged_client, subject=subject).context["summary"]["versions"] == count
    assert review(logged_client, subject="functions").context["goals"]
    assert review(logged_client, subject="python-to-numerical").status_code == 404
    assert review(logged_client, review="unsupported").status_code == 404
    KnowledgeNode.objects.filter(pk="functions").update(published=False)
    assert review(logged_client, subject="functions").status_code == 404
    assert not review(logged_client).context["goals"]
    KnowledgeNode.objects.filter(pk="functions").update(published=True, kind="topic")
    assert review(logged_client, subject="functions").status_code == 404
    assert not review(logged_client).context["goals"]
    Problem.objects.filter(pk=version.problem_id).update(published=False)
    assert review(logged_client, subject="programming").context["summary"]["versions"] == 2


def test_english_titles_pagination_and_query_count(version, user, logged_client, settings):
    import_translations(load_translations(settings.CONTENT_ROOT / "en.json"))
    job(user, version=version, passed=0)
    for number in range(1, 22):
        job(user, version=revise(version, number), passed=0)
    with translation.override("en"), CaptureQueriesContext(connection) as selected:
        data = evidence.build(user, subject="functions")
    assert len(selected) <= 5
    assert all('"core_submission"."source"' not in query["sql"] for query in selected)
    assert len(data["cards"]) == 22
    assert data["cards"][-1]["problem"]["title"] == "Sum only positive values"
    assert data["cards"][0]["problem"]["translation_fallback"]
    logged_client.cookies["django_language"] = "en"
    page = review(logged_client, subject="functions", review="archived")
    assert page.context["cards"].paginator.count == 21
    assert "subject=functions&amp;review=archived&amp;page=2" in page.content.decode()
    last = review(logged_client, subject="functions", review="archived", page=2)
    assert "Sum only positive values" in last.content.decode()
    assert "subject=functions&amp;review=archived&amp;page=1" in last.content.decode()
    assert "review=retry&amp;page=2" not in last.content.decode()
    ProblemTranslation.objects.filter(version=version).update(published=False)
    KnowledgeTranslation.objects.filter(snapshot__node_id="functions").update(published=False)
    after = review(logged_client, subject="functions", review="archived", page=2)
    assert "Sum only positive values" not in after.content.decode()
    assert after.context["subject"]["translation_fallback"]
    assert version.data["title"] in after.content.decode()


@pytest.mark.parametrize("cases", [None, {}, [{"name": [], "verdict": {}}, None]])
def test_diagnosis_ignores_malformed_case_metadata(user, version, logged_client, cases):
    record = job(user, version=version, passed=0)
    record.result["public_cases"] = cases
    record.save(update_fields=["result"])
    response = logged_client.get(reverse("coaching:diagnosis", args=[record.pk]))
    assert response.status_code == 200 and response.context["verified"]
    assert not response.context["cases"]
    assert b"SENTINEL" not in response.content
