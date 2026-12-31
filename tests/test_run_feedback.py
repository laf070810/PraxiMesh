"""The editor reads only its own public Run, including after a catalog change."""

import pytest
from django.test import Client
from django.urls import reverse

from core.models import Draft, Submission
from core.resources import usage
from tests.test_answer_feedback import grade
from tests.test_draft_conflicts import form, send
from tests.test_draft_conflicts import ready as ready


@pytest.fixture
def run(catalog, logged_client, ready):
    response = send(logged_client, form(logged_client), "# PRIVATE SOURCE", "run")
    assert response.status_code == 202
    job = Submission.objects.get()
    url = response.json()["run_feedback_url"]
    assert url == reverse("run_feedback", args=[job.id])
    return job, url


def test_lookup_is_read_only_private_and_limited_to_run(run, logged_client, other_user):
    job, url = run
    other = Client()
    assert other.get(url).status_code == 401
    other.force_login(other_user)
    assert other.get(url).status_code == 404
    assert logged_client.post(url).status_code == 405
    draft = Draft.objects.get()
    before = usage(job.user)
    for status in ("queued", "running"):
        job.status = status
        job.save(update_fields=["status"])
        response = logged_client.get(url)
        assert "no-store" in response["Cache-Control"]
        assert response.json() == {
            "id": str(job.id),
            "version_id": job.version_id,
            "status": status,
            "label": job.get_status_display(),
        }
    assert Submission.objects.count() == 1
    assert Draft.objects.get().updated_at == draft.updated_at
    assert usage(job.user) == before
    job.mode = "submit"
    job.save(update_fields=["mode"])
    assert logged_client.get(url).status_code == 404


def finish(job, values):
    job.result = grade(job.version.data, values, mode="run")
    job.verdict = job.result["verdict"]
    job.status = "finished"
    job.save(update_fields=["status", "verdict", "result"])


def test_run_uses_saved_version_and_shared_public_difference(run, logged_client):
    job, url = run
    finish(job, [-81234])
    problem = job.version.problem
    problem.published = False
    problem.save(update_fields=["published"])
    for language, labels in (
        ("en", ("Expected value", "Returned value")),
        ("zh-hans", ("预期值", "实际值")),
    ):
        response = logged_client.get(url, HTTP_ACCEPT_LANGUAGE=language)
        assert response.status_code == 200 and "no-store" in response["Cache-Control"]
        body = response.json()
        assert body["accepted"] is False and body["status"] == "finished"
        assert "solve([-3, 2, 0, 5])" in body["details"]
        assert all(label in body["details"] for label in (*labels, "<code>7</code>", "-81234"))
        assert "PRIVATE SOURCE" not in str(body) and "全非正数" not in str(body)
        assert all(
            case["name"] not in str(body)
            for case in job.version.data["tests"]
            if not case["public"]
        )


def test_invalid_diagnostic_and_untrusted_text_never_become_markup(run, logged_client):
    job, url = run
    finish(job, [-1])
    case = job.result["public_cases"][0]
    case["difference"]["actual"] = "<script>PRIVATE</script>"
    job.result["label"] = "PRIVATE"
    job.save(update_fields=["result"])
    body = logged_client.get(url).json()
    assert "PRIVATE" not in str(body) and "answer-values" not in body["details"]
    assert "run-failure" in body["details"]
    case["name"] = "<img src=x onerror=PRIVATE>"
    job.save(update_fields=["result"])
    assert "PRIVATE" not in str(logged_client.get(url).json())


def test_accepted_examples_and_form_fallback(run, logged_client):
    job, url = run
    finish(job, [7, 0])
    body = logged_client.get(url).json()
    assert body["accepted"] is True and body["details"].count("run-pass") == 2
    assert "2 / 2" in body["details"]
    response = send(logged_client, form(logged_client), "# native", "run", native=True)
    assert response.status_code == 302 and response.url.startswith("/submissions/")
    response = send(logged_client, form(logged_client), "# formal", "submit")
    assert response.status_code == 202 and "run_feedback_url" not in response.json()
