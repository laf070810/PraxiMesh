"""Community discovery shows the same reviewed content to all readers."""

import html
import re
from urllib.parse import parse_qs, urlsplit

import pytest
from django.contrib.auth.models import Permission
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from community.models import Comment, Post, State
from core.models import Problem
from localization.models import ProblemTranslation
from tests.test_learning import current, next_version

INDEX = reverse("community:index")


def public(author, version=None, **changes):
    fields = {
        "kind": Post.Kind.QUESTION,
        "version": version,
        "author": author,
        "title": "Empty lists",
        "body": "What about duplicates?",
        "state": State.PUBLISHED,
    }
    return Post.objects.create(**{**fields, **changes})


def found(client, **filters):
    response = client.get(INDEX, filters)
    assert response.status_code == 200
    return [p.pk for p in response.context["page"]]


def test_entry_is_pinned_and_only_public_history_is_offered(catalog, logged_client, user):
    first = current()
    post = public(user, first)
    other = next_version(first)
    hidden = public(user, other, state=State.PENDING, title="Not yet reviewed")
    latest = next_version(other)
    new = public(user, latest, kind="feedback")
    page = logged_client.get(reverse("problem", args=[first.problem_id])).content.decode()
    for link in ("写题解", "反馈此题", "相关讨论与题解", "题目反馈"):
        attrs = re.search(r"<a ([^>]+)>" + link + " ", page)[1]
        assert 'target="_blank"' in attrs and 'rel="noopener"' in attrs
        assert f"revision={latest.revision}" in attrs or f"version={latest.pk}&" in attrs
    filters = {"problem": first.problem_id}
    across_versions = logged_client.get(INDEX, filters)
    assert set(across_versions.context["page"]) == {post, new}
    assert f"?version={latest.pk}&amp;kind=question" in across_versions.content.decode()
    assert f"为 v{latest.revision} 提问" in across_versions.content.decode()
    assert found(logged_client, **filters, revision=latest.revision) == [new.pk]
    filters["revision"] = first.revision
    response = logged_client.get(INDEX, filters)
    assert list(response.context["page"]) == [post]
    assert response.context["versions"] == {
        str(latest.revision): latest.pk,
        str(first.revision): first.pk,
    }
    assert hidden.title.encode() not in response.content
    assert f"?version={first.pk}&amp;kind=question" in response.content.decode()
    page = logged_client.get(reverse("community:detail", args=[post.pk])).content.decode()
    assert "历史版本" in page and f"revision={first.revision}" in page
    assert reverse("problem", args=[first.problem_id]) in page
    assert logged_client.get(INDEX, {**filters, "revision": other.revision}).status_code == 404
    Post.objects.filter(pk=post.pk).update(state=State.WITHDRAWN)
    assert logged_client.get(INDEX, filters).status_code == 404
    assert found(logged_client, problem=first.problem_id) == [new.pk]


def test_search_matches_currently_visible_translation_and_original_title(catalog, client, user):
    version = current()
    post = public(user, version)
    t = ProblemTranslation.objects.create(
        version=version,
        locale="en",
        revision=1,
        translation_digest="a" * 64,
        fields={"title": "A sunny afternoon"},
    )
    public(user, next_version(version))
    client.cookies["django_language"] = "en"
    assert found(client, q="SUNNY") == [post.pk]
    assert len(found(client, q=version.data["title"])) == 2
    assert len(found(client, q=version.problem_id)) == 2
    detail = reverse("community:detail", args=[post.pk])
    assert b"A sunny afternoon" in client.get(detail).content
    old = {"problem": version.problem_id, "revision": version.revision}
    archived = client.get(INDEX, old)
    assert archived.context["exercise"]["title"] == "A sunny afternoon"
    assert b"Archived" in archived.content and b"Open current exercise" in archived.content
    assert (
        client.get(INDEX, {"problem": version.problem_id}).context["exercise"]["title"]
        == version.data["title"]
    )
    assert t.published
    ProblemTranslation.objects.create(
        version=version,
        locale="en",
        revision=2,
        translation_digest="b" * 64,
        fields={"title": "Withdrawn title"},
        published=False,
    )
    assert not found(client, q="sunny") and not found(client, q="Withdrawn title")
    for url in (detail, INDEX):
        page = client.get(url).content.decode()
        assert version.data["title"] in page and "A sunny afternoon" not in page
        assert "Chinese original" in page


def test_private_states_and_reply_moderation_never_change_public_search(
    catalog, client, user, other_user
):
    user.user_permissions.add(
        Permission.objects.get(content_type__app_label="community", codename="moderate_content")
    )
    version = current()
    post = public(user, version, moderation_note="ModeratorOnly")
    public(other_user, version, kind="solution", title="Spoiler", body="A public idea")
    for state in State.values:
        if state != State.PUBLISHED:
            public(user, version, title="ReaderPrivate", state=state)
            Comment.objects.create(post=post, author=user, body="CommentPrivate", state=state)
    other_user.first_name = "AccountPrivate"
    other_user.save()
    query = {"kind": "question", "unanswered": "1"}
    for viewer in (None, user, other_user):
        if viewer:
            client.force_login(viewer)
        assert found(client, **query) == [post.pk]
        assert found(client, q="DuPlIcAtEs") == [post.pk]
        assert found(client, q=user.username) == [post.pk]
        for word in ("ReaderPrivate", "CommentPrivate", "ModeratorOnly", "AccountPrivate"):
            assert not found(client, q=word)
        assert "Spoiler" not in client.get(INDEX, query).content.decode()
    response = client.get(INDEX).content.decode()
    assert "Spoiler" in response.split("<details>")[1].split("</details>")[0]
    assert b"<details>" not in client.get(INDEX, {"kind": "solution"}).content
    reply = Comment.objects.create(
        post=post, author=other_user, state=State.PUBLISHED, body="A reply"
    )
    assert not found(client, **query)
    assert found(client, kind="question") == [post.pk]
    reply.state = State.HIDDEN
    reply.save()
    assert found(client, **query) == [post.pk]
    Problem.objects.filter(pk=version.problem_id).update(published=False)
    assert not found(client, q="duplicates") and not found(client, q="Spoiler")
    assert client.get(INDEX, {"problem": version.problem_id}).status_code == 404


def test_pagination_preserves_literal_search_and_does_not_repeat_queries(catalog, client, user):
    version = current()
    word = "100% & _ + <svg>"
    for n in range(21):
        public(user, version, title=f"Question {n}", body=word)
    public(user, version, body="100x & x + <svg>")
    filters = {
        "q": word,
        "problem": version.problem_id,
        "kind": "question",
        "unanswered": "1",
        "revision": str(version.revision),
    }
    client.cookies["django_language"] = "en"
    with CaptureQueriesContext(connection) as queries:
        page = client.get(INDEX, {**filters, "ignored": "not-a-filter"})
    assert len(queries) <= 8, len(queries)
    assert len(page.context["page"]) == 20
    body = page.content.decode()
    assert "<svg>" not in body
    assert "not-a-filter" not in body.split('<main id="main"')[1]
    link = re.search(r'href="([^"]+page=2#discussion-list)"', body)[1]
    values = parse_qs(urlsplit(html.unescape(link)).query)
    assert values == {k: [v] for k, v in {**filters, "page": "2"}.items()}
    assert len(found(client, **filters, page=2)) == 1


@pytest.mark.parametrize(
    "params",
    [
        {"revision": "3"},
        {"revision": "0", "problem": "sum-positive"},
        {"unanswered": "1", "kind": "blog"},
        {"kind": "question", "unanswered": "9"},
        {"q": "abc\x00"},
        {"problem": "bad\x00"},
        {"revision": "9" * 80, "problem": "sum-positive"},
    ],
)
def test_invalid_filters_do_not_open_the_full_directory(catalog, client, params):
    assert client.get(INDEX, params).status_code == 404


def test_solution_reading_preserves_indentation_without_executing_html(catalog, client, user):
    code = "def solve(values):\n    # <b>hint</b>\n    return sum(values)"
    post = public(user, current(), kind="solution", body=code)
    comment = Comment.objects.create(post=post, author=user, body=code, state=State.PUBLISHED)
    for url in [
        reverse("community:detail", args=[post.pk]),
        reverse("community:comment_detail", args=[comment.pk]),
    ]:
        body = client.get(url).content.decode()
        assert "discussion-text" in body and html.escape(code) in body and "<b>hint" not in body
