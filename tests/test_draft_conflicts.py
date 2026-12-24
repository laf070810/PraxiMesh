"""Two editors opened for the same version must not overwrite each other silently."""

import re
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connection, connections
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from core.models import Draft, ProblemVersion, Submission, WorkerHealth
from core.queue import configured_fingerprint

PAGE = "/problems/sum-positive/"


def form(client, url=PAGE):
    page = client.get(url)
    assert page.status_code == 200
    return dict(
        re.findall(r'type="hidden" name="([a-z_]+)" value="([^"]*)"', page.content.decode())
    )


def send(client, fields, source, action="draft", *, native=False, **extra):
    endpoint = "draft" if action == "draft" else "submit"
    return client.post(
        PAGE + endpoint + "/",
        {**fields, "source": source, "mode": action, **extra},
        HTTP_ACCEPT="text/html" if native else "application/json",
    )


@pytest.fixture
def ready(settings, db):
    settings.JUDGE_ENABLED = True
    WorkerHealth.objects.create(
        id="draft-test", ready=True, checked_at=timezone.now(), fingerprint=configured_fingerprint()
    )


@pytest.mark.parametrize("action", ["draft", "run", "submit"])
def test_conflict_prevents_overwrite_and_reservation(catalog, logged_client, ready, action):
    first = form(logged_client)
    second = form(logged_client)
    saved = send(logged_client, second, "# other tab")
    assert saved.status_code == 200
    failure = send(logged_client, first, "# locally edited", action)
    assert failure.status_code == 409
    assert failure["Cache-Control"] == "no-store"
    assert failure.json()["draft_conflict"] == {
        "source": "# other tab",
        "revision": saved.json()["draft_revision"],
    }
    assert Draft.objects.get().source == "# other tab" and not Submission.objects.exists()
    # An explicit replacement only saves. If the other tab has moved on, ask again.
    token = saved.json()["draft_revision"]
    changed = send(logged_client, {**second, "draft_revision": token}, "# even newer")
    assert changed.status_code == 200
    failure = send(logged_client, first, "# locally edited", replace_draft=token)
    assert failure.status_code == 409
    assert Draft.objects.get().source == "# even newer"
    latest = failure.json()["draft_conflict"]["revision"]
    assert latest == changed.json()["draft_revision"]
    resolved = send(logged_client, first, "# merged", replace_draft=latest)
    assert resolved.status_code == 200
    assert Draft.objects.get().source == "# merged" and not Submission.objects.exists()
    current = form(logged_client)
    assert current["draft_revision"] == resolved.json()["draft_revision"]
    if action != "draft":
        result = send(logged_client, current, "# new submission", action)
        assert result.status_code == 202
        job = Submission.objects.get()
        assert job.source == Draft.objects.get().source == "# new submission"
        assert job.mode == action and job.budget_state == "reserved"
        assert result.json()["draft_revision"] == form(logged_client)["draft_revision"]


def test_same_code_retry_and_account_version_boundaries(catalog, logged_client, user, other_user):
    empty = form(logged_client)
    version = ProblemVersion.objects.get(problem_id="sum-positive")
    saved = send(logged_client, empty, "")
    current = form(logged_client)
    assert empty["draft_revision"] != current["draft_revision"] == saved.json()["draft_revision"]
    assert send(logged_client, empty, "").status_code == 200
    job = Submission.objects.create(
        user=user, version=version, source="# historical", mode="submit", source_digest="a" * 64
    )
    edit = form(logged_client, reverse("edit_submission", args=[job.pk]))
    assert edit["draft_revision"] == current["draft_revision"]
    assert (
        form(logged_client, "/problems/sensor-analysis-report/")["draft_revision"]
        != empty["draft_revision"]
    )
    source = "# private\n" + "🧮" * 19990
    assert send(logged_client, current, source).status_code == 200
    assert send(logged_client, edit, "# historical").status_code == 409
    logged_client.force_login(other_user)
    assert form(logged_client)["draft_revision"] != empty["draft_revision"]
    assert source not in logged_client.get(PAGE).content.decode()
    own = send(logged_client, form(logged_client), "# mine")
    assert own.status_code == 200
    conflict = send(logged_client, edit, "# still mine")
    assert conflict.status_code == 409
    assert conflict.json()["draft_conflict"]["source"] == "# mine"
    assert Draft.objects.get(user=user).source == source


def test_native_validation_does_not_refresh_a_stale_page(catalog, logged_client):
    stale = form(logged_client)
    remote = "</code><script>untrusted()</script>"
    local = "\n# my unsaved code\n"
    saved = send(logged_client, stale, remote)
    invalid = send(logged_client, stale, "x" * 20001, native=True)
    assert invalid.status_code == 400
    assert invalid.context["draft_revision"] == stale["draft_revision"]
    conflict = send(logged_client, stale, local, native=True)
    assert conflict.status_code == 409 and conflict.context["source"] == local
    assert conflict.context["draft_revision"] == stale["draft_revision"]
    assert b"&lt;/code&gt;&lt;script&gt;" in conflict.content
    assert remote.encode() not in conflict.content
    token = saved.json()["draft_revision"]
    assert f'name="replace_draft" value="{token}"' in conflict.content.decode()
    assert send(logged_client, stale, local, native=True, replace_draft=token).status_code == 302
    assert Draft.objects.get().source == local


def test_rejected_submission_preserves_saved_draft(catalog, logged_client, settings):
    settings.JUDGE_ENABLED = False
    initial = form(logged_client)
    assert send(logged_client, initial, "# denied", "submit").status_code == 503
    assert not Draft.objects.exists()
    assert send(logged_client, initial, "# saved").status_code == 200
    before = Draft.objects.get()
    stale = send(logged_client, initial, "# denied", "run", native=True)
    assert stale.status_code == 503 and stale.context["source"] == "# denied"
    assert stale.context["draft_revision"] == initial["draft_revision"]
    assert send(logged_client, initial, "# denied").status_code == 409
    response = send(logged_client, form(logged_client), "# denied", "run", native=True)
    assert response.status_code == 503 and response.context["source"] == "# denied"
    after = Draft.objects.get()
    assert (before.source, before.updated_at) == (after.source, after.updated_at)
    assert not Submission.objects.exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="PostgreSQL writer concurrency")
@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("action", ["draft", "submit"])
def test_simultaneous_saves_only_one_wins(catalog, user, ready, existing, action):
    if existing:
        version = ProblemVersion.objects.get(problem_id="sum-positive")
        Draft.objects.create(user=user, version=version, source="initial")
    barrier = Barrier(2, timeout=15)

    def save(source):
        try:
            client = Client()
            client.force_login(user)
            data = form(client)
            barrier.wait()
            reply = send(client, data, source, action)
            return reply.status_code, source, reply.json()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        winner, loser = sorted(pool.map(save, ["one", "two"]))
    assert (winner[0], loser[0]) == (200 if action == "draft" else 202, 409)
    assert Draft.objects.get().source == winner[1] == loser[2]["draft_conflict"]["source"]
    if action == "submit":
        job = Submission.objects.get()
        assert job.source == winner[1] and job.budget_state == "reserved"
    else:
        assert not Submission.objects.exists()
