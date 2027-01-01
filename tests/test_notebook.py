"""Private note retrieval, scoped navigation and translation query budgets."""

import re
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.models import KnowledgeNode, Problem
from learning.models import Note
from localization.models import KnowledgeTranslation, ProblemTranslation
from tests.test_learning import current, next_version

INDEX = "/learning/notes/"
EXERCISE = INDEX + "problem/sum-positive/"
LESSON = INDEX + "node/tutorial-functions/"


def ids(response):
    assert response.status_code == 200
    assert "no-store" in response["Cache-Control"]
    return [note.pk for note in response.context["page"]]


def test_links_only_for_members_and_fresh_notes_start_at_the_right_target(
    catalog, logged_client, user
):
    version = current()
    for source, scoped, suffix in [
        ("/problems/sum-positive/", EXERCISE, f"?version={version.pk}"),
        ("/learn/tutorial-functions/", LESSON, "?node=tutorial-functions"),
    ]:
        visitor = Client()
        assert scoped not in visitor.get(source).content.decode()
        assert visitor.get(scoped).status_code == 302
        assert visitor.post(scoped, {"q": "test"}).status_code == 302
        assert scoped in logged_client.get(source).content.decode()
        response = logged_client.get(scoped)
        assert not ids(response)
        assert response.context["create_url"] == INDEX + "new/" + suffix
        assert f'href="{INDEX}new/{suffix}"' in response.content.decode()
    assert not Note.objects.exists()


def test_same_problem_across_revisions_and_withdrawn_targets_remain_private(
    catalog, logged_client, user, other_user
):
    old = current()
    original = Note.objects.create(user=user, version=old, title="Old plan", body="Check signs")
    new = next_version(old)
    current_note = Note.objects.create(user=user, version=new, title="New plan", body="Done")
    Note.objects.create(user=other_user, version=new, title="Other plan", body="Check signs")
    lesson = Note.objects.create(
        user=user, node_id="tutorial-functions", title="Function", body="Check signs"
    )
    response = logged_client.get(EXERCISE)
    assert ids(response) == [current_note.pk, original.pk]
    assert response.context["create_url"] == INDEX + f"new/?version={new.pk}"
    assert "历史版本" in response.content.decode()
    assert ids(logged_client.get(LESSON)) == [lesson.pk]
    assert ids(logged_client.post(EXERCISE, {"q": "signs"})) == [original.pk]
    assert ids(logged_client.post(LESSON, {"q": "signs"})) == [lesson.pk]
    assert ids(logged_client.post(INDEX, {"q": "plan"})) == [current_note.pk, original.pk]
    Problem.objects.filter(pk=old.problem_id).update(published=False)
    KnowledgeNode.objects.filter(pk=lesson.node_id).update(published=False)
    for path in [EXERCISE, LESSON]:
        assert logged_client.get(path).status_code == 404
        assert logged_client.post(path, {"q": "signs"}).status_code == 404
    response = logged_client.post(INDEX, {"q": "signs"})
    assert set(ids(response)) == {lesson.pk, original.pk}
    assert response.content.decode().count("已下线") == 2
    assert "Other plan" not in response.content.decode()


def test_privacy_literal_match_and_escaped_context(catalog, logged_client, user, other_user):
    phrase = "private_80%[R]"
    body = "SECRET-BEGIN" + "a" * 100 + "<script>" + phrase + "</script>" + "b" * 200 + "SECRET-END"
    item = Note.objects.create(user=user, title="About rounding", body=body)
    Note.objects.create(user=user, title="Wildcard", body="privateB80ah[R]")
    Note.objects.create(user=other_user, title="Other private", body=phrase)
    initial = logged_client.get(INDEX)
    assert phrase not in initial.content.decode()
    response = logged_client.post(INDEX, {"q": "  " + phrase.lower() + "  "})
    assert ids(response) == [item.pk]
    html = response.content.decode()
    assert "&lt;script&gt;<mark>" + phrase + "</mark>&lt;/script&gt;" in html
    assert all(x not in html for x in ["SECRET-BEGIN", "SECRET-END", "Other private"])
    assert not any(
        phrase.lower() in url.lower() for url in re.findall(r'(?:action|href)="([^"]*)"', html)
    )
    assert phrase.lower() not in str(dict(logged_client.session)).lower()
    assert not ids(logged_client.post(INDEX, {"q": "nowhere"}))
    assert ids(logged_client.post(INDEX, {"q": "rounding"})) == [item.pk]
    assert ids(logged_client.post(INDEX, {"q": "<script>"})) == [item.pk]
    assert (
        "<mark>&lt;script&gt;</mark>"
        in logged_client.post(INDEX, {"q": "<script>"}).content.decode()
    )
    item.refresh_from_db()
    assert item.body == body


def test_search_paging_preserves_kind_and_does_not_put_terms_in_links(catalog, logged_client, user):
    version = current()
    Note.objects.bulk_create(
        [
            Note(user=user, version=version, title=f"chapter {i}", body="反向传播的步骤")
            for i in range(22)
        ]
    )
    standalone = Note.objects.create(user=user, title="Private", body="反向传播")
    node = Note.objects.create(user=user, node_id="functions", title="反向传播", body="A")
    query = {"q": "传播", "kind": "problem"}
    first = logged_client.post(INDEX, query)
    second = logged_client.post(INDEX, {**query, "page": 2})
    assert (
        len(ids(first)) == 20 and len(ids(second)) == 2 and set(ids(first)).isdisjoint(ids(second))
    )
    assert 'form="note-search" name="page" value="2"' in first.content.decode()
    assert 'form="note-search" name="page" value="1"' in second.content.decode()
    assert '<option value="problem" selected' in second.content.decode()
    assert "?page=" not in second.content.decode()
    for kind, entry in [("node", node), ("independent", standalone)]:
        assert ids(logged_client.post(INDEX, {"kind": kind, "q": "传播"})) == [entry.pk]
    assert len(ids(logged_client.get(EXERCISE, {"page": 2}))) == 2
    assert "?page=2" in logged_client.get(EXERCISE).content.decode()
    assert len(ids(logged_client.get(INDEX))) == 20
    assert Note.objects.filter(user=user).count() == 24


def test_csrf_limits_and_invalid_search(catalog, logged_client, user):
    browser = Client(enforce_csrf_checks=True)
    browser.force_login(user)
    for path in [INDEX, EXERCISE, LESSON]:
        assert browser.post(path, {"q": "token"}).status_code == 403
        assert logged_client.put(path).status_code == 405
        for phrase in ["a" * 121, "a\x00"]:
            assert logged_client.post(path, {"q": phrase}).status_code == 400
    assert logged_client.post(INDEX, {"kind": "other"}).status_code == 404
    assert logged_client.post(EXERCISE, {"kind": "node"}).status_code == 404
    with patch("learning.views.consume", return_value=False) as consume:
        denied = logged_client.post(INDEX, {"q": "private words"})
        assert denied.status_code == 429 and denied["Retry-After"] == "60"
        consume.assert_called_once_with("note-search", str(user.pk), 60, 60)
        assert logged_client.get(INDEX).status_code == 200
    assert not Note.objects.exists()


def test_list_and_form_use_current_translations_in_batches(catalog, logged_client, user):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    logged_client.cookies["django_language"] = "en"
    version = current()
    lesson = "tutorial-functions"
    Note.objects.create(user=user, version=version, title="Exercise note", body="Never on the list")
    Note.objects.create(user=user, node_id=lesson, title="Lecture", body="Never on the list")

    def render_list():
        with CaptureQueriesContext(connection) as queries:
            response = logged_client.get(INDEX)
        assert response.status_code == 200
        assert all('"learning_note"."body"' not in row["sql"] for row in queries)
        return response.content.decode(), len(queries)

    text, few = render_list()
    assert "Sum only positive values" in text and "Turn a problem into a function contract" in text
    assert "Never on the list" not in text
    for i in range(8):
        Note.objects.create(user=user, version=version, title=str(i), body="Body")
        Note.objects.create(user=user, node_id=lesson, title=str(i), body="Body")
    text, many = render_list()
    assert many == few
    with CaptureQueriesContext(connection) as queries:
        form = logged_client.get(reverse("learning:note_create"))
    assert form.status_code == 200
    assert sum("localization_problemtranslation" in row["sql"] for row in queries) == 1
    assert sum("localization_knowledgetranslation" in row["sql"] for row in queries) == 1
    assert "Sum only positive values" in form.content.decode()
    ProblemTranslation.objects.filter(version=version).update(published=False)
    KnowledgeTranslation.objects.filter(snapshot__node_id=lesson).update(published=False)
    text, _ = render_list()
    assert (
        "Sum only positive values" not in text
        and "Turn a problem into a function contract" not in text
    )
    assert "只累加正数" in text and "把题目翻译成函数契约" in text
