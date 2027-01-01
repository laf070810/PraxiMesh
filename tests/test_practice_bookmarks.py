"""Exercise selection, private ownership and the native bookmark fallback."""

from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.models import Draft, Problem, Submission
from learning.models import Bookmark
from localization.models import ProblemTranslation
from tests.test_learning import current, job, next_version
from tests.test_practice_readiness import cards
from tests.test_practice_readiness import site as site

ENDPOINT = "/learning/bookmarks/sum-positive/"


def selected(client, **filters):
    return {row["id"] for row in cards(client, **filters)}


def test_public_catalog_does_not_apply_someone_elses_filters(catalog, client, user):
    Bookmark.objects.create(user=user, problem_id="sum-positive")
    with CaptureQueriesContext(connection) as queries:
        page = client.get("/practice/")
    assert b'name="bookmarked"' not in page.content
    assert b'class="bookmark-control"' not in page.content
    assert all("learning_bookmark" not in q["sql"] for q in queries)
    for selection in ("bookmarked=0", "bookmarked=1", "state=incomplete"):
        target = f"/practice/?q=positive&{selection}"
        reply = client.get(target)
        assert reply.status_code == 302
        redirect = urlsplit(reply.url)
        assert redirect.path == reverse("login")
        assert parse_qs(redirect.query) == {"next": [target]}
    assert client.get("/practice/?bookmarked=yes").status_code == 404


def test_private_selection_combines_with_search_and_runtime(site, logged_client, user, other_user):
    Bookmark.objects.create(user=user, problem_id="sum-positive")
    Bookmark.objects.create(user=user, problem_id="cuda-matrix-product")
    Bookmark.objects.create(user=other_user, problem_id="unique-stable")
    saved = selected(logged_client, bookmarked="1")
    assert saved == {"sum-positive", "cuda-matrix-product"}
    assert selected(logged_client, bookmarked="0") == selected(logged_client) - saved
    assert selected(logged_client, bookmarked="1", q="正数", language="python", ready="1") == {
        "sum-positive"
    }
    assert selected(logged_client, bookmarked="1", ready="0") == {"cuda-matrix-product"}
    site.delete()
    assert not selected(logged_client, bookmarked="1", ready="1")
    assert selected(logged_client, bookmarked="1", ready="0") == saved
    logged_client.force_login(other_user)
    assert selected(logged_client, bookmarked="1") == {"unique-stable"}
    empty = logged_client.get("/practice/?q=missing&ready=0&bookmarked=1&page=2")
    assert b'href="/practice/?q=missing&amp;ready=0"' in empty.content
    assert not Submission.objects.exists()


def test_bookmarks_follow_the_exercise_but_drafts_and_passes_follow_versions(
    catalog, logged_client, user
):
    Bookmark.objects.create(user=user, problem_id="sum-positive")
    draft = Draft.objects.create(user=user, version=current(), source="# local work")
    Draft.objects.create(user=user, version=current("unique-stable"), source="# separate")
    assert selected(logged_client, bookmarked="1", state="new") == {"sum-positive"}
    job(user, verdict="wrong_answer")
    assert selected(logged_client, bookmarked="1", state="attempted") == {"sum-positive"}
    page = logged_client.get("/practice/?state=unfinished&bookmarked=1")
    assert [row["id"] for row in page.context["page"]] == ["sum-positive"]
    target = reverse("resume_draft", args=[draft.pk])
    assert f'href="{target}#editor-panel"' in page.content.decode()
    assert b"# local work" not in page.content and b"PRIVATE SUBMISSION" not in page.content
    job(user)
    assert not selected(logged_client, bookmarked="1", state="unfinished")
    assert selected(logged_client, bookmarked="1", state="completed") == {"sum-positive"}
    changed = next_version(draft.version)
    assert not selected(logged_client, bookmarked="1", state="completed")
    assert not selected(logged_client, bookmarked="1", state="unfinished")
    (row,) = cards(logged_client, bookmarked="1")
    assert row["bookmarked"] and row["version_id"] == changed.pk
    Problem.objects.filter(pk="sum-positive").update(published=False)
    assert not selected(logged_client, bookmarked="1")
    assert Bookmark.objects.filter(user=user).exists()


def test_incomplete_groups_new_and_unsolved_but_keeps_a_previous_pass(catalog, user, logged_client):
    for slug in ("sum-positive", "unique-stable", "dot-product"):
        Bookmark.objects.create(user=user, problem_id=slug)
    job(user, current("unique-stable"), verdict="wrong_answer")
    job(user, current("dot-product"), mode="run")
    assert selected(logged_client, bookmarked="1", state="incomplete") == {
        "dot-product",
        "sum-positive",
        "unique-stable",
    }
    accepted = job(user)
    job(user, verdict="wrong_answer")
    pending = selected(logged_client, bookmarked="1", state="incomplete")
    assert pending == {"dot-product", "unique-stable"}
    assert selected(logged_client, state="incomplete") == selected(logged_client) - {"sum-positive"}
    next_version(accepted.version)
    assert selected(logged_client, bookmarked="1", state="incomplete") == pending | {"sum-positive"}


def test_inline_sets_explicit_state_without_writing_a_draft(
    catalog, logged_client, user, other_user
):
    fields = {"inline": "1", "owner": user.pk, "action": "save"}
    assert logged_client.get(ENDPOINT).status_code == 405
    assert logged_client.post(ENDPOINT, {**fields, "action": "toggle"}).status_code == 400
    assert logged_client.post(ENDPOINT, {"inline": 1, "action": "save"}).status_code == 409
    with patch("learning.views.consume", return_value=False):
        limited = logged_client.post(ENDPOINT, fields)
        assert limited.status_code == 429 and limited["Retry-After"] == "60"
    assert not Bookmark.objects.exists()
    first = logged_client.post(ENDPOINT, fields)
    assert first["Cache-Control"] == "no-store"
    assert first.json() == {"problem": "sum-positive", "bookmarked": True}
    saved = Bookmark.objects.get()
    assert logged_client.post(ENDPOINT, fields).json() == first.json()
    assert Bookmark.objects.get().created_at == saved.created_at
    logged_client.force_login(other_user)
    for params in (
        fields,
        {"from_practice": 1, "action": "save"},
        {"owner": user.pk, "action": "remove"},
    ):
        assert logged_client.post(ENDPOINT, params).status_code == 409
    assert Bookmark.objects.get() == saved
    logged_client.force_login(user)
    Problem.objects.filter(pk=saved.problem_id).update(published=False)
    assert logged_client.post(ENDPOINT, fields).status_code == 404
    for _ in range(2):
        removed = logged_client.post(ENDPOINT, {**fields, "action": "remove"})
        assert removed.json() == {"problem": saved.problem_id, "bookmarked": False}
    assert not Bookmark.objects.exists()
    assert not Draft.objects.exists() and not Submission.objects.exists()


def test_only_the_owning_session_can_post_the_new_forms(catalog, user):
    browser = Client(enforce_csrf_checks=True)
    browser.force_login(user)
    html = browser.get("/practice/").content
    assert f'name="owner" value="{user.pk}"'.encode() in html
    data = {"action": "save", "owner": user.pk, "inline": "1"}
    assert browser.post(ENDPOINT, data).status_code == 403
    assert not Bookmark.objects.exists()
    data["csrfmiddlewaretoken"] = browser.cookies["csrftoken"].value
    assert browser.post(ENDPOINT, data).json()["bookmarked"]
    assert f'name="owner" value="{user.pk}"'.encode() in browser.get("/learning/bookmarks/").content


def test_native_post_rebuilds_page_and_keeps_the_filter_on_this_site(site, user, logged_client):
    problems = sorted(selected(logged_client, language="python"))[:13]
    assert len(problems) == 13
    Bookmark.objects.bulk_create(Bookmark(user=user, problem_id=slug) for slug in problems)
    with CaptureQueriesContext(connection) as queries:
        first = logged_client.get("/practice/?bookmarked=1&language=python")
    assert sum("learning_bookmark" in q["sql"] for q in queries) == 1
    assert b'href="?bookmarked=1&amp;language=python&amp;page=2"' in first.content
    filters = "?bookmarked=1&language=python&page=2&next=//example.invalid/"
    last = logged_client.get("/practice/" + filters)
    (item,) = last.context["page"]
    assert b"data-inline-bookmark" not in last.content
    response = logged_client.post(
        reverse("learning:bookmark", args=[item["id"]]) + filters,
        {"owner": user.pk, "from_practice": 1, "action": "remove"},
    )
    parsed = urlsplit(response.url)
    assert not parsed.netloc and (parsed.path, parsed.fragment) == (
        "/practice/",
        "practice-results",
    )
    assert parse_qs(parsed.query) == parse_qs(filters[1:])
    page = logged_client.get(response.url).context["page"]
    assert page.number == 1 and len(page) == 12
    assert {row["id"] for row in page} == set(problems) - {item["id"]}


def test_private_list_batches_titles_and_respects_translation_withdrawal(
    catalog, user, logged_client, settings
):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    logged_client.cookies["django_language"] = "en"
    Bookmark.objects.bulk_create(
        Bookmark(user=user, problem_id=slug)
        for slug in ("sum-positive", "unique-stable", "dot-product")
    )
    with CaptureQueriesContext(connection) as queries:
        page = logged_client.get("/learning/bookmarks/")
    assert b"Sum only positive values" in page.content
    assert b'href="/practice/?bookmarked=1&amp;ready=1#practice-results"' in page.content
    assert b'href="/practice/?bookmarked=1&amp;state=incomplete#practice-results"' in page.content
    assert sum("localization_problemtranslation" in q["sql"] for q in queries) == 1
    ProblemTranslation.objects.filter(version__problem_id="sum-positive").update(published=False)
    html = logged_client.get("/learning/bookmarks/").content.decode()
    assert "Sum only positive values" not in html
    assert "只累加正数" in html and "translation-fallback" in html
