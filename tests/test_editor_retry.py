"""A missing acknowledgement must not turn one click into two reservations."""

import hashlib
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connection, connections
from django.test import Client
from django.urls import reverse

from core.models import Draft, Problem, ProblemVersion, Submission
from core.queue import AdmissionError
from core.resources import usage
from practice_api.models import SubmissionRequest
from practice_api.services import submit_once
from tests.test_draft_conflicts import PAGE, form, send
from tests.test_draft_conflicts import ready as ready

SOURCE = "def solve(values):\n    return 0  # 🧮\n"


@pytest.mark.parametrize("mode", ["run", "submit"])
def test_repeated_form_recovers_job_without_reserving_again(
    catalog, logged_client, ready, user, mode
):
    fields = form(logged_client)
    first = send(logged_client, fields, SOURCE, mode)
    assert first.status_code == 202
    retry = send(logged_client, fields, SOURCE, mode)
    assert retry.status_code == 200
    assert retry.json()["url"] == first.json()["url"]
    assert retry.json()["id"] == first.json()["id"]
    assert retry.json()["draft_revision"] == first.json()["draft_revision"]
    assert retry["Cache-Control"] == "no-store"
    job = Submission.objects.get()
    assert job.source == SOURCE and job.mode == mode
    assert usage(user)["reserved"] == job.budget_units
    budget = usage(user)
    amount = f"{budget['remaining']} / {budget['limit']}"
    assert amount in retry.json()["editor_budget"]["summary"]
    assert amount in retry.json()["editor_budget"]["details"]
    assert first.json()["editor_budget"] == logged_client.get(PAGE).context["editor_budget"]
    assert SubmissionRequest.objects.get().submission_id == job.pk
    # An acknowledged request must not coalesce deliberate repeats.
    fields["submission_key"] = first.json()["next_submission_key"]
    again = send(logged_client, fields, SOURCE, mode)
    assert again.status_code == 202 and again.json()["id"] != first.json()["id"]
    assert usage(user)["reserved"] == 2 * job.budget_units


@pytest.mark.parametrize("state", ["offline", "revised", "withdrawn"])
def test_retry_does_not_require_current_admission_or_replace_newer_draft(
    catalog, logged_client, ready, settings, state
):
    fields = form(logged_client)
    reply = send(logged_client, fields, SOURCE, "submit")
    assert reply.status_code == 202
    assert send(logged_client, form(logged_client), "# newer").status_code == 200
    draft = Draft.objects.get()
    problem = Problem.objects.get(pk="sum-positive")
    if state == "offline":
        settings.JUDGE_ENABLED = False
    elif state == "withdrawn":
        problem.published = False
        problem.save()
    else:
        problem.current = ProblemVersion.objects.create(
            problem=problem, revision=99, data=problem.current.data, digest="a" * 64
        )
        problem.save()
    retry = send(logged_client, fields, SOURCE, "submit", native=True)
    assert retry.status_code == 302 and retry["Location"] == reply.json()["url"]
    replay = send(logged_client, fields, SOURCE, "submit")
    assert replay.json()["draft_revision"] == reply.json()["draft_revision"]
    assert Submission.objects.count() == 1
    after = Draft.objects.get()
    assert (after.source, after.updated_at) == ("# newer", draft.updated_at)
    if state == "offline":
        stale = {**fields, "draft_revision": replay.json()["draft_revision"]}
        assert send(logged_client, stale, "# changed").status_code == 409
    else:
        assert "editor_budget" not in replay.json()


def test_rate_limited_native_retry_keeps_original_key(catalog, logged_client, ready, monkeypatch):
    fields = form(logged_client)
    first = send(logged_client, fields, SOURCE, "run")
    with monkeypatch.context() as limited:
        limited.setattr("core.views.consume", lambda *args: False)
        retry = send(logged_client, fields, SOURCE, "run", native=True)
        assert retry.status_code == 429
        assert str(retry.context["submission_key"]) == fields["submission_key"]
    confirmed = send(logged_client, fields, SOURCE, "run", native=True)
    assert confirmed["Location"] == first.json()["url"]
    assert Submission.objects.count() == 1


def test_replay_requires_csrf_and_post(catalog, user, ready):
    client = Client(enforce_csrf_checks=True)
    client.force_login(user)
    fields = form(client)
    assert send(client, fields, SOURCE, "submit").status_code == 202
    fields.pop("csrfmiddlewaretoken")
    assert send(client, fields, SOURCE, "submit").status_code == 403
    assert client.get(PAGE + "submit/", fields).status_code == 405
    assert Submission.objects.count() == 1


def test_request_write_failure_rolls_back_draft_and_reservation(
    catalog, logged_client, ready, user, monkeypatch
):
    from django.db import IntegrityError

    fields = form(logged_client)

    def fail(**kwargs):
        raise IntegrityError("request record unavailable")

    monkeypatch.setattr(SubmissionRequest.objects, "create", fail)
    with pytest.raises(IntegrityError, match="request record unavailable"):
        send(logged_client, fields, SOURCE, "submit")
    assert not Submission.objects.exists() and not Draft.objects.exists()
    assert usage(user)["reserved"] == 0


@pytest.mark.parametrize("change", ["version", "source", "mode", "slug"])
def test_key_cannot_be_repurposed(catalog, logged_client, ready, change):
    fields = form(logged_client)
    assert send(logged_client, fields, SOURCE, "submit").status_code == 202
    data = {**fields, "source": SOURCE, "mode": "submit"}
    path = PAGE
    if change == "slug":
        path = "/problems/sensor-analysis-report/"
    else:
        data[change] = {"version": "999", "mode": "run", "source": SOURCE + " "}[change]
    result = logged_client.post(path + "submit/", data, HTTP_ACCEPT="application/json")
    assert result.status_code == 409
    assert result.json()["next_submission_key"] != fields["submission_key"]
    assert "id" not in result.json() and "url" not in result.json()
    if change == "source":
        native = logged_client.post(path + "submit/", data, HTTP_ACCEPT="text/html")
        assert native.status_code == 409 and native.context["source"] == data["source"]
        assert str(native.context["submission_key"]) != fields["submission_key"]
    assert Submission.objects.count() == SubmissionRequest.objects.count() == 1
    assert Draft.objects.get().source == SOURCE


def test_invalid_key_refused_and_old_forms_unchanged(catalog, logged_client, ready):
    fields = form(logged_client)
    assert uuid.UUID(fields.pop("submission_key")).version == 4
    for key in ("", "oops", [str(uuid.uuid4()), str(uuid.uuid4())]):
        result = send(logged_client, fields, SOURCE, "run", submission_key=key)
        assert result.status_code == 400
    assert not Submission.objects.exists() and not Draft.objects.exists()
    for _ in range(2):
        response = send(logged_client, fields, SOURCE, "run")
        assert response.status_code == 202 and "next_submission_key" not in response.json()
    assert Submission.objects.count() == 2 and not SubmissionRequest.objects.exists()


def test_web_and_token_keys_cannot_replay_each_other(catalog, logged_client, ready, user):
    fields = form(logged_client)
    payload = ["sum-positive", int(fields["version"]), SOURCE, "submit"]
    key = uuid.UUID(fields["submission_key"])
    api_job, _ = submit_once(user, key, *payload)
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    assert SubmissionRequest.objects.get().request_digest == hashlib.sha256(raw).hexdigest()
    collision = send(logged_client, fields, SOURCE, "submit")
    assert collision.status_code == 409 and str(api_job.pk) not in collision.content.decode()
    assert not Draft.objects.exists()
    other_key = collision.json()["next_submission_key"]
    assert (
        send(logged_client, fields, SOURCE, "submit", submission_key=other_key).status_code == 202
    )
    with pytest.raises(AdmissionError) as failure:
        submit_once(user, uuid.UUID(other_key), *payload)
    assert failure.value.status == 409
    assert Submission.objects.count() == 2


def test_key_is_private_exported_and_removed(catalog, logged_client, ready, other_user):
    fields = form(logged_client)
    original = send(logged_client, fields, SOURCE, "run").json()
    other = Client()
    other.force_login(other_user)
    assert other.get(original["url"]).status_code == 404
    assert other.post(reverse("export_account")).json()["practice_api"]["submission_requests"] == []
    independent = send(other, form(other), SOURCE, "run", submission_key=fields["submission_key"])
    assert independent.status_code == 202 and independent.json()["id"] != original["id"]
    rows = logged_client.post(reverse("export_account")).json()["practice_api"][
        "submission_requests"
    ]
    assert len(rows) == 1 and rows[0]["key"] == fields["submission_key"]
    assert rows[0]["submission"] == original["id"]
    logged_client.post(
        reverse("delete_account"), {"password": "Test-passphrase-9621", "confirm": "DELETE"}
    )
    assert SubmissionRequest.objects.get().user == other_user
    assert Submission.objects.get().user == other_user


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="PostgreSQL writer concurrency")
@pytest.mark.parametrize("same", [True, False])
def test_concurrent_retry(catalog, logged_client, user, ready, same):
    fields = form(logged_client)
    barrier = Barrier(2, timeout=15)

    def submit(source):
        try:
            client = Client()
            client.force_login(user)
            barrier.wait()
            result = send(client, fields, source, "submit")
            return result.status_code, result.json()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(submit, [SOURCE, SOURCE if same else "# other"]))
    assert sorted(status for status, body in responses) == ([200, 202] if same else [202, 409])
    job = Submission.objects.get()
    assert {body.get("id") for status, body in responses if status != 409} == {str(job.id)}
    assert Draft.objects.get().source == job.source
    assert usage(user)["reserved"] == job.budget_units
    assert SubmissionRequest.objects.get().submission == job
