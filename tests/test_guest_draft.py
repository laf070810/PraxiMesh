"""A guest editor needs fresh sign-in confirmation before its first private save."""

import pytest
from django.test import Client

from core.drafts import draft_revision
from core.models import Draft, Problem, ProblemVersion, Submission

PAGE = "/problems/sum-positive/"
ENDPOINT = PAGE + "guest-draft/"
JSON = {"HTTP_ACCEPT": "application/json"}


def fields(client):
    response = client.get(ENDPOINT, **JSON)
    assert response.status_code == 200 and "no-store" in response["Cache-Control"]
    data = response.json()
    assert set(data) == {"username", "version_id", "csrf_token", "draft_revision"}
    return {
        "version": data["version_id"],
        "draft_revision": data["draft_revision"],
        "csrfmiddlewaretoken": data["csrf_token"],
        "source_line_endings": "lf",
    }


def test_guest_can_check_readiness_without_a_draft_or_submission(catalog, client, settings):
    settings.JUDGE_ENABLED = False
    page = client.get(PAGE, HTTP_ACCEPT_LANGUAGE="en")
    assert page.status_code == 200
    assert f'data-readiness-url="{PAGE}readiness/"'.encode() in page.content
    assert b"Recheck status" in page.content
    assert f'href="{PAGE}#editor-panel" target="_blank" rel="noopener"'.encode() in page.content
    assert b"Check status in a new tab" in page.content
    assert b'name="mode"' not in page.content
    assert b'name="submission_key"' not in page.content
    assert b'name="draft_revision"' not in page.content

    response = client.get(PAGE + "readiness/", HTTP_ACCEPT_LANGUAGE="en")
    assert "no-store" in response["Cache-Control"]
    assert response.json() == {
        "version_id": Problem.objects.get(pk="sum-positive").current_id,
        "available": False,
        "message": page.context["judge_message"],
    }
    assert not Draft.objects.exists()
    assert not Submission.objects.exists()


def test_sign_in_does_not_save_or_include_guest_code(catalog, user):
    client = Client(enforce_csrf_checks=True)
    page = client.get(PAGE)
    assert b'id="guest-draft"' in page.content
    guest_csrf = client.cookies["csrftoken"].value
    assert client.get(ENDPOINT, **JSON).status_code == 401
    assert client.post(ENDPOINT, {"csrfmiddlewaretoken": guest_csrf}, **JSON).status_code == 401
    signin = client.post(
        "/accounts/login/",
        {
            "username": user.username,
            "password": "Test-passphrase-9621",
            "csrfmiddlewaretoken": guest_csrf,
            "next": ENDPOINT,
        },
    )
    assert signin.status_code == 302 and signin.url == ENDPOINT
    assert client.cookies["csrftoken"].value != guest_csrf
    landing = client.get(ENDPOINT, HTTP_ACCEPT_LANGUAGE="en")
    assert b"Return to the tab" in landing.content
    form = fields(client)
    assert not Draft.objects.exists()
    assert (
        client.post(
            ENDPOINT, {**form, "source": "x", "csrfmiddlewaretoken": guest_csrf}, **JSON
        ).status_code
        == 403
    )
    assert not Draft.objects.exists()
    source = "\n# 🧮\n" + "x" * 19995
    assert len(source) == 20000
    payload = {**form, "source": source.replace("\n", "\r\n")}
    for _ in range(2):
        result = client.post(ENDPOINT, payload, **JSON)
        assert result.status_code == 200 and result.json()["saved"]
    draft = Draft.objects.get()
    assert draft.source == source and draft.user == user
    assert result.json()["draft_revision"] == draft_revision(user, draft.version, source)
    assert not Submission.objects.exists()
    assert b'id="guest-draft"' not in client.get(PAGE).content


@pytest.mark.parametrize("has_draft", [False, True])
def test_account_switch_rejects_save_even_with_fresh_csrf(catalog, user, other_user, has_draft):
    client = Client(enforce_csrf_checks=True)
    client.force_login(user)
    form = fields(client)
    version = ProblemVersion.objects.get(pk=form["version"])
    assert form["draft_revision"] == draft_revision(user, version, None)
    if has_draft:
        Draft.objects.create(user=other_user, version=version, source="OTHER_PRIVATE")
    client.logout()
    client.force_login(other_user)
    current = fields(client)
    payload = {**form, "csrfmiddlewaretoken": current["csrfmiddlewaretoken"], "source": "unsaved"}
    for extra in ({}, {"replace_draft": form["draft_revision"]}, {"draft_revision": ""}):
        reply = client.post(ENDPOINT, {**payload, **extra}, **JSON)
        assert reply.status_code == 403 and b"OTHER_PRIVATE" not in reply.content
    assert list(Draft.objects.values_list("source", flat=True)) == (
        ["OTHER_PRIVATE"] if has_draft else []
    )


def test_guest_must_see_the_latest_saved_text_before_replacing(catalog, user, logged_client):
    version = Problem.objects.get(pk="sum-positive").current
    draft = Draft.objects.create(user=user, version=version, source="")
    form = fields(logged_client)
    assert form["draft_revision"] == draft_revision(user, version, None)
    assert logged_client.get(ENDPOINT, **JSON).json()["username"] == user.username
    payload = {**form, "source": "guest"}
    first = logged_client.post(ENDPOINT, payload, **JSON)
    assert first.status_code == 409
    shown = first.json()["draft_conflict"]
    assert shown["source"] == ""
    draft.source = "</code><script>OTHER_TAB</script>"
    draft.save()
    assert b"OTHER_TAB" not in logged_client.get(ENDPOINT, **JSON).content
    assert b"OTHER_TAB" not in logged_client.get(ENDPOINT).content
    second = logged_client.post(ENDPOINT, {**payload, "replace_draft": shown["revision"]}, **JSON)
    assert second.status_code == 409
    latest = second.json()["draft_conflict"]
    assert latest["source"] == draft.source
    draft.refresh_from_db()
    assert draft.source == latest["source"]
    saved = logged_client.post(ENDPOINT, {**payload, "replace_draft": latest["revision"]}, **JSON)
    assert saved.status_code == 200 and Draft.objects.get().source == "guest"
    assert not Submission.objects.exists()


def test_old_editor_cannot_save_to_a_different_version_or_problem(catalog, logged_client):
    form = fields(logged_client)
    problem = Problem.objects.get(pk="sum-positive")
    old = problem.current
    newer = ProblemVersion.objects.create(
        problem=problem, revision=old.revision + 1, digest="e" * 64, data=old.data
    )
    problem.current = newer
    problem.save(update_fields=["current"])
    payload = {**form, "source": "# old"}
    assert logged_client.post(ENDPOINT, payload, **JSON).status_code == 409
    payload["version"] = newer.pk
    assert logged_client.post(ENDPOINT, payload, **JSON).status_code == 403
    payload["version"] = Problem.objects.get(pk="argmax-first").current_id
    other = "/problems/argmax-first/guest-draft/"
    assert logged_client.post(other, payload, **JSON).status_code == 403
    problem.published = False
    problem.save(update_fields=["published"])
    assert logged_client.get(ENDPOINT, **JSON).status_code == 404
    assert logged_client.post(ENDPOINT, payload, **JSON).status_code == 404
    assert not Draft.objects.exists()


def test_guest_uses_normal_draft_limits_and_never_enqueues(
    catalog, logged_client, user, monkeypatch
):
    form = fields(logged_client)
    assert logged_client.put(ENDPOINT).status_code == 405
    assert logged_client.post(ENDPOINT, form, **JSON).status_code == 403
    assert logged_client.post(ENDPOINT, {**form, "source": "x"}).status_code == 403
    assert logged_client.post(ENDPOINT, {**form, "source": "x" * 20001}, **JSON).status_code == 400
    calls = []
    monkeypatch.setattr("core.views.consume", lambda *args: calls.append(args))
    response = logged_client.post(ENDPOINT, {**form, "source": "x", "mode": "submit"}, **JSON)
    assert response.status_code == 429
    assert calls == [("draft", str(user.pk), 60, 60)]
    assert not Draft.objects.exists() and not Submission.objects.exists()
