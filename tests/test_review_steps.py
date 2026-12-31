"""A review starts at the selected private result and uses only public next steps."""

from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from coaching import evidence
from coaching.models import LearningPlan
from core.models import Draft, KnowledgeNode, Problem
from localization.models import KnowledgeTranslation, ProblemTranslation
from localization.packages import import_translations, load_translations
from tests.test_answer_feedback import grade
from tests.test_learning import current, job, next_version


def review(client, attempt, language="zh-hans"):
    return client.get(
        reverse("coaching:diagnosis", args=[attempt.pk]), HTTP_ACCEPT_LANGUAGE=language
    )


def failure(user, slug="transpose"):
    return job(user, current(slug), verdict="wrong_answer")


def test_links_on_progress_pages_follow_the_actual_failures(catalog, user, logged_client):
    missed = failure(user)
    latest = failure(user)
    ignored = job(user, current("transpose"), verdict="internal_error")
    other = job(user, current("transpose"), verdict="wrong_answer", mode="run")
    first_url = reverse("coaching:diagnosis", args=[missed.pk])
    latest_url = reverse("coaching:diagnosis", args=[latest.pk])
    index = reverse("learning:index")
    progress = reverse("learning:progress", args=["matrices"])
    page = logged_client.get(index).content.decode()
    assert page.count(latest_url) == 2 and page.count(first_url) == 1
    assert str(ignored.pk) not in page and str(other.pk) not in page
    subject = logged_client.get(progress).content.decode()
    assert latest_url in subject and first_url not in subject
    job(user, current("transpose"))
    assert logged_client.get(index).content.decode().count(latest_url) == 1
    assert latest_url in logged_client.get(progress).content.decode()
    next_version(current("transpose"))
    assert latest_url not in logged_client.get(progress).content.decode()


def test_prerequisite_only_uses_current_verified_passes_of_this_learner(
    catalog, user, other_user, logged_client
):
    attempt = failure(user)
    warmup = current("dot-product")
    job(other_user, warmup)
    job(user, warmup, mode="run")
    job(user, warmup, verdict="internal_error")
    invalid = job(user, warmup)
    invalid.result = {}
    invalid.save(update_fields=["result"])
    missed = failure(user, "dot-product")
    with CaptureQueriesContext(connection) as queries:
        page = review(logged_client, attempt)
    assert page.status_code == 200 and "no-store" in page["Cache-Control"]
    assert not any('"core_submission"."source"' in q["sql"] for q in queries)
    steps = page.context["steps"]
    assert steps["reading"]["lesson"]["id"] == "tutorial-shapes"
    assert steps["warmup"]["target"]["id"] == "vectors"
    assert steps["warmup"]["use"]["concept"]["id"] == "matrices"
    assert steps["warmup"]["use"]["kind"] == "required"
    assert steps["warmup"]["previous"] == missed.pk
    assert steps["warmup"]["problem"]["id"] == warmup.problem_id
    assert str(missed.pk) in page.content.decode() and str(invalid.pk) not in page.content.decode()
    assert not LearningPlan.objects.exists()
    job(user, warmup)
    # A current pass on dot-product covers both vectors and sequences.
    assert review(logged_client, attempt).context["steps"]["warmup"] is None
    next_version(warmup)
    assert review(logged_client, attempt).context["steps"]["warmup"]["previous"] is None


def test_compare_the_exact_attempt_and_keep_the_draft_private(
    catalog, user, other_user, logged_client
):
    version = current()
    wrong = failure(user, version.problem_id)
    draft = Draft.objects.create(user=user, version=version, source="NEWER PRIVATE DRAFT")
    job(user, version, mode="run")
    foreign = job(other_user, version)
    assert not review(logged_client, wrong).context["steps"]["pass_id"]
    passed = job(user, version)
    page = review(logged_client, wrong)
    body = page.content.decode()
    assert page.context["steps"]["pass_id"] == passed.pk
    assert reverse("source_diff", args=[passed.pk, wrong.pk]) in body
    assert "data-review-warmup" not in body
    assert str(foreign.pk) not in body and draft.source not in body and wrong.source not in body
    edit_url = reverse("edit_submission", args=[wrong.pk])
    assert edit_url in body
    assert logged_client.get(edit_url).context["source"] == wrong.source
    assert Draft.objects.get().source == draft.source
    visitor = Client()
    assert review(visitor, wrong).status_code == 302
    visitor.force_login(other_user)
    assert review(visitor, wrong).status_code == 404
    assert visitor.get(edit_url).status_code == 404
    assert review(logged_client, passed).context["steps"] is None


def test_archive_keeps_only_the_original_revision_comparison(catalog, user, logged_client):
    attempt = failure(user)
    old = job(user, attempt.version)
    new = next_version(attempt.version)
    newer = job(user, new)
    response = review(logged_client, attempt)
    body = response.content.decode()
    assert response.context["archived"]
    assert reverse("source_diff", args=[old.pk, attempt.pk]) in body
    assert str(newer.pk) not in body and "data-review-warmup" not in body
    assert "data-review-tutorial" not in body
    assert reverse("edit_submission", args=[attempt.pk]) not in body
    Problem.objects.filter(pk=new.problem_id).update(published=False)
    assert review(logged_client, attempt).status_code == 404


def test_review_uses_the_shared_window_and_ignores_unverified_results(
    catalog, user, logged_client, monkeypatch
):
    monkeypatch.setattr(evidence, "MAX_RECORDS", 2)
    passed = job(user, current("transpose"))
    attempt = failure(user)
    unreadable = job(user)
    unreadable.result = {}
    unreadable.save(update_fields=["result"])
    response = review(logged_client, attempt, "en")
    assert response.context["steps"]["limited"]
    assert b"last 2 formal submissions" in response.content
    assert str(passed.pk) not in response.content.decode()
    for item in (unreadable, job(user, mode="run"), job(user, verdict="internal_error")):
        assert b"data-review-steps" not in review(logged_client, item).content


def test_public_differences_never_display_worker_text(catalog, user, logged_client):
    attempt = failure(user, "sum-positive")
    attempt.result = grade(attempt.version.data, [-221])
    attempt.result["private"] = "PRIVATE-METADATA"
    attempt.save(update_fields=["result"])
    body = review(logged_client, attempt, "en").content.decode()
    assert "Expected value" in body and "<code>7</code>" in body and "-221" in body
    assert "PRIVATE" not in body
    attempt.result["public_cases"][0]["difference"]["actual"] = "<img src=x>"
    attempt.save(update_fields=["result"])
    body = review(logged_client, attempt).content.decode()
    assert "img src=x" not in body and "answer-values" not in body
    assert all(t["name"] not in body for t in attempt.version.data["tests"] if not t["public"])


def test_removed_or_retyped_links_and_translation_withdrawal(
    catalog, user, logged_client, settings
):
    import_translations(load_translations(settings.CONTENT_ROOT / "en.json"))
    wrong = failure(user)
    first = review(logged_client, wrong, "en")
    steps = first.context["steps"]
    assert steps["warmup"]["problem"]["content_language"] == "en"
    assert steps["reading"]["lesson"]["content_language"] == "en"
    translated = steps["reading"]["lesson"]["title"]
    assert translated in first.content.decode()
    KnowledgeTranslation.objects.filter(snapshot__node_id="tutorial-shapes").update(published=False)
    ProblemTranslation.objects.filter(version=current("dot-product")).update(published=False)
    second = review(logged_client, wrong, "en")
    assert translated not in second.content.decode()
    assert second.context["steps"]["reading"]["lesson"]["translation_fallback"]
    assert second.context["steps"]["warmup"]["problem"]["translation_fallback"]
    KnowledgeNode.objects.filter(pk="tutorial-shapes").update(published=False)
    KnowledgeNode.objects.filter(pk="vectors").update(kind="domain")
    Problem.objects.filter(pk="dot-product").update(published=False)
    last = review(logged_client, wrong).content.decode()
    assert "/learn/tutorial-shapes/" not in last and "/learn/vectors/" not in last
    assert "/problems/dot-product/" not in last
