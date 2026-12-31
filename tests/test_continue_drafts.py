from urllib.parse import parse_qs, urlsplit

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.models import Draft, Problem, Submission
from tests.test_learning import FIRST_PATH, current, job, next_version


def save(user, slug="sum-positive", source="# only in the editor"):
    return Draft.objects.create(user=user, version=current(slug), source=source)


def unfinished(client, **filters):
    return client.get("/practice/", {"state": "unfinished", **filters})


def test_latest_draft_advances_only_after_verified_current_pass(
    catalog, logged_client, user, other_user
):
    older = save(user, "unique-stable")
    latest = save(user)
    Draft.objects.filter(pk=older.pk).update(updated_at=latest.updated_at)
    save(other_user, "lower-bound")
    job(other_user)
    job(user, current("unique-stable"), "wrong_answer")
    assert logged_client.get("/me/").context["latest_draft_job"] is None
    incomplete = job(user)
    Submission.objects.filter(pk=incomplete.pk).update(result={"verdict": "accepted"})
    for mode, verdict in (("run", "accepted"), ("submit", "wrong_answer")):
        attempt = job(user, mode=mode, verdict=verdict)
        job(other_user)
        response = logged_client.get("/me/")
        assert response.context["latest_draft"]["saved_draft"]["id"] == latest.pk
        assert response.context["unfinished_count"] == 2
        assert response.context["completed"] == 0
        assert logged_client.get(reverse("resume_draft", args=[latest.pk])).context["source"] == (
            latest.source
        )
        assert response.context["latest_draft_job"] == {"mode": mode, "pk": attempt.pk}
    assert [c["id"] for c in unfinished(logged_client).context["page"]] == [
        "sum-positive",
        "unique-stable",
    ]
    job(user)
    save(user, "word-count")
    job(user, current("word-count"))
    page = logged_client.get("/me/")
    assert page.context["completed"] == 2
    assert page.context["latest_draft"]["saved_draft"]["id"] == older.pk
    assert page.context["unfinished_count"] == 1
    assert reverse("draft_detail", args=[latest.pk]) in page.content.decode()
    assert [c["id"] for c in unfinished(logged_client).context["page"]] == ["unique-stable"]
    job(user, older.version)
    assert logged_client.get("/me/").context["latest_draft"] is None
    assert "取消草稿筛选" in unfinished(logged_client).content.decode()


def test_unfinished_combines_filters_and_preserves_blank_code(catalog, logged_client, user):
    draft = save(user, source="")
    save(user, "js-label-count")
    target = reverse("resume_draft", args=[draft.pk])
    page = unfinished(logged_client, path=FIRST_PATH, language="python", q="只累加", ready="0")
    assert [c["version_id"] for c in page.context["page"]] == [draft.version_id]
    assert f'href="{target}#editor-panel"' in page.content.decode()
    assert "未开始" not in page.content.decode()
    normal = logged_client.get("/practice/", {"q": "只累加", "state": "new"})
    assert 'href="/problems/sum-positive/"' in normal.content.decode()
    assert "已存草稿" in normal.content.decode()
    assert "未开始" not in normal.content.decode()
    assert not unfinished(logged_client, language="python", ready="1").context["page"]
    assert (
        "q=missing&amp;ready=1"
        in unfinished(logged_client, q="missing", ready="1", page=2).content.decode()
    )
    editor = logged_client.get(target)
    assert editor.context["source"] == ""
    assert editor["Cache-Control"] == page["Cache-Control"] == "no-store"
    draft.refresh_from_db()
    assert draft.updated_at == page.context["page"][0]["saved_draft"]["updated_at"]
    assert not Submission.objects.exists()


@pytest.mark.parametrize("withdrawn", [False, True])
def test_stale_link_retains_original_code_and_version(catalog, logged_client, user, withdrawn):
    draft = save(user)
    target = reverse("resume_draft", args=[draft.pk])
    assert target in logged_client.get("/me/").content.decode()
    if withdrawn:
        Problem.objects.filter(pk=draft.version.problem_id).update(published=False)
    else:
        next_version(draft.version)
    assert not unfinished(logged_client).context["page"]
    assert logged_client.get("/me/").context["latest_draft"] is None
    view = logged_client.get(target, follow=True)
    assert view.redirect_chain == [(reverse("draft_detail", args=[draft.pk]), 302)]
    assert draft.source in view.content.decode()
    assert Draft.objects.count() == 1
    if not withdrawn:
        job(user, draft.version)
        new = save(user, source="# new")
        response = logged_client.get("/me/")
        assert response.context["latest_draft"]["version_id"] == new.version_id
        assert response.context["latest_draft_job"] is None
        assert (
            draft.source
            not in logged_client.get(reverse("resume_draft", args=[new.pk])).content.decode()
        )


def test_private_resume_and_login_return_path(catalog, client, user, other_user):
    draft = save(user)
    target = reverse("resume_draft", args=[draft.pk])
    for location in (target, "/practice/?state=unfinished&language=python"):
        redirect = urlsplit(client.get(location).url)
        assert redirect.path == reverse("login")
        assert parse_qs(redirect.query)["next"] == [location]
    assert b"unfinished" not in client.get("/practice/").content
    client.force_login(other_user)
    assert client.get(target).status_code == 404
    assert client.post(target).status_code == 405
    assert not unfinished(client).context["page"]
    assert client.get("/me/").context["latest_draft"] is None


def test_draft_lists_only_fetch_metadata_and_paginate_in_save_order(catalog, logged_client, user):
    logged_client.defaults["HTTP_ACCEPT_LANGUAGE"] = "en-US"
    first = save(user)
    with CaptureQueriesContext(connection) as one:
        logged_client.get("/me/")
    more = [save(user, data["id"]) for data in catalog["problems"][1:14]]
    with CaptureQueriesContext(connection) as many:
        dashboard = logged_client.get("/me/")
    assert len(many) == len(one)
    assert "Unfinished drafts (14)" in dashboard.content.decode()
    with CaptureQueriesContext(connection) as queries:
        page = unfinished(logged_client, page=1)
        last = unfinished(logged_client, page=2)
    assert b"state=unfinished&amp;page=2" in page.content
    assert [c["saved_draft"]["id"] for c in (*page.context["page"], *last.context["page"])] == [
        d.pk for d in reversed([first, *more])
    ]
    for result in [dashboard, page, last]:
        assert first.source not in result.content.decode()
    for group in (queries, many):
        draft_reads = [q["sql"] for q in group if 'FROM "core_draft"' in q["sql"]]
        assert draft_reads and all('"core_draft"."source"' not in sql for sql in draft_reads)
