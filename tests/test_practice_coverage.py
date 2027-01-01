"""Group only the viewer's verified attempts at the current published revision."""

from datetime import UTC, datetime, timedelta
from html import unescape
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.translation import override

from core.content import public_problem
from core.models import KnowledgeNode, Problem, Submission
from learning.evidence import subject_evidence
from localization.models import ProblemTranslation
from tests.gpu_evidence_fixtures import job_fixture, version_fixture
from tests.test_learning import current, job, next_version

ALL = "/learning/progress/"
DOMAIN = ALL + "programming/"
CONCEPT = ALL + "functions/"
PYTHON = "python-function-v1"
SINCE = datetime(2025, 1, 1, tzinfo=UTC)
DAY = timedelta(days=1)


def cell(page, evaluator, level):
    row = next(row for row in page.context["coverage_rows"] if row["evaluator"] == evaluator)
    return next(col for col in row["levels"] if col["difficulty"] == level)


def test_access_and_summaries_follow_the_current_catalog(catalog, user, logged_client):
    assert reverse("learning:coverage") == ALL
    assert Client().get(ALL).status_code == 302
    assert logged_client.post(ALL).status_code == 405
    for entry in ["/me/", "/learning/", DOMAIN, CONCEPT]:
        assert f'href="{ALL}"' in logged_client.get(entry).content.decode()
    for key, value in [("state", "bad"), ("difficulty", "Expert"), ("evaluator", "shell")]:
        assert logged_client.get(ALL, {key: value}).status_code == 404
    first = logged_client.get(ALL)
    assert first.status_code == 200 and first["Cache-Control"] == "no-store"
    total = first.context["summary"]["problems"]
    assert total == len(catalog["problems"])
    assert sum(col["total"] for col in first.context["coverage_columns"]) == total
    assert sum(row["overall"]["total"] for row in first.context["coverage_rows"]) == total
    for row in first.context["coverage_rows"]:
        assert row["overall"]["total"] == sum(c["total"] for c in row["levels"])
    assert not any(col["passed"] for col in first.context["coverage_columns"])
    assert cell(first, "javascript-function-v1", "进阶")["total"] == 0
    html = unescape(first.content.decode())
    assert cell(first, "javascript-function-v1", "进阶")["query"] not in html
    assert cell(first, PYTHON, "入门")["query"] in html
    assert html.index('id="coverage"') < html.index('id="records"')
    subject = logged_client.get(CONCEPT).content.decode()
    assert subject.index('href="#coverage"') < subject.index('class="card practice-record"')
    assert subject.index('class="card practice-record"') < subject.index('id="coverage"')
    assert 'data-state="corrected"' not in subject and 'data-state="retry"' not in subject

    Problem.objects.update(published=False)
    empty = logged_client.get(ALL)
    assert empty.context["summary"]["problems"] == 0 and b'id="coverage"' not in empty.content


def test_active_scope_counts_shared_exercises_once_and_filters_by_group(
    catalog, logged_client, user
):
    vector = current("dot-product")
    job(user, vector, at=SINCE)
    job(user, vector, at=SINCE + DAY)
    job(user, at=SINCE, verdict="wrong_answer")
    query = {"evaluator": PYTHON, "difficulty": vector.data["difficulty"], "state": "completed"}
    for url in (ALL, DOMAIN, ALL + "numerical/", ALL + "machine-learning/", ALL + "vectors/"):
        response = logged_client.get(url, query)
        assert response.status_code == 200
        col = cell(response, PYTHON, vector.data["difficulty"])
        assert col["selected"] and col["passed"] == 1
        assert response.context["filters"][""][1] == col["total"]
        assert response.context["filters"]["completed"][1] == 1
        (row,) = response.context["page"]
        assert row["id"] == "dot-product" and row["accepted_attempts"] == 2
        assert row["change"] == ""
    assert cell(logged_client.get(ALL), PYTHON, "入门")["trying"] == 1
    for params in ({"evaluator": PYTHON}, {"difficulty": vector.data["difficulty"]}):
        response = logged_client.get(ALL, params)
        assert all(all(p[k] == v for k, v in params.items()) for p in response.context["page"])
        assert response.context["filters"]["completed"][1] == 1


def test_compare_latest_opposite_outcomes_only_within_one_account_and_version(
    catalog, logged_client, user, other_user
):
    first = job(user, verdict="wrong_answer", at=SINCE)
    failure = job(user, verdict="syntax_error", at=SINCE + DAY)
    passed = job(user, at=SINCE + DAY * 66)
    job(user, verdict="internal_error", at=SINCE + DAY * 67)
    job(user, verdict="wrong_answer", at=SINCE + DAY * 68, mode="run")
    job(user, verdict="", at=SINCE + DAY * 69, status="queued")
    bad = job(user, verdict="wrong_answer", at=SINCE + DAY * 70)
    Submission.objects.filter(pk=bad.pk).update(result={})
    peer = job(other_user, verdict="wrong_answer", at=SINCE + DAY * 71)
    corrected = logged_client.get(CONCEPT, {"state": "corrected"})
    assert corrected.context["filters"]["retry"][1] == 0
    assert corrected.context["filters"]["completed"][1] == 1
    (card,) = corrected.context["page"]
    assert card["attempts"] == 3 and card["accepted_attempts"] == 1
    body = corrected.content.decode()
    compare = reverse("source_diff", args=[failure.pk, passed.pk])
    assert compare in body and str(first.pk) not in body and str(peer.pk) not in body
    assert "PRIVATE SUBMISSION SOURCE" not in body and str(bad.pk) not in body
    assert logged_client.get(compare).status_code == 200
    retry = job(user, verdict="runtime_error", at=SINCE + DAY * 72)
    response = logged_client.get(ALL, {"state": "retry"})
    assert (
        response.context["filters"]["completed"][1] == response.context["filters"]["retry"][1] == 1
    )
    assert response.context["filters"]["corrected"][1] == 0
    assert reverse("source_diff", args=[passed.pk, retry.pk]) in response.content.decode()
    logged_client.force_login(other_user)
    peer_page = logged_client.get(CONCEPT)
    assert peer_page.context["filters"]["attempted"][1] == 1
    assert str(passed.pk) not in peer_page.content.decode()
    assert logged_client.get(compare).status_code == 404


def test_simultaneous_results_are_not_an_ordered_comparison(catalog, logged_client, user):
    for verdict in ["wrong_answer", "accepted", "wrong_answer"]:
        job(user, at=SINCE, verdict=verdict)
    page = logged_client.get(ALL, {"state": "completed"})
    assert page.context["filters"]["corrected"][1] == page.context["filters"]["retry"][1] == 0
    assert b"coverage-compare" not in page.content and b"sum-positive" in page.content


def test_replacement_withdrawal_and_language_fallback(catalog, logged_client, user):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    first = current()
    job(user, first, verdict="wrong_answer")
    job(user, first)
    en = Client(HTTP_ACCEPT_LANGUAGE="en")
    en.force_login(user)
    assert "Corrected" in en.get(ALL, {"state": "corrected"}).content.decode()
    ProblemTranslation.objects.filter(version=first).update(published=False)
    assert "Chinese original" in en.get(ALL, {"state": "corrected"}).content.decode()
    new = next_version(first)
    job(user, new, verdict="wrong_answer")
    page = logged_client.get(CONCEPT)
    assert (
        page.context["filters"]["attempted"][1] == 1 and page.context["summary"]["completed"] == 0
    )
    assert not any(page.context["filters"][key][1] for key in ("corrected", "retry"))
    Problem.objects.filter(pk=first.problem_id).update(published=False)
    assert logged_client.get(ALL).context["summary"]["attempts"] == 0
    KnowledgeNode.objects.filter(pk="functions").update(published=False)
    assert logged_client.get(CONCEPT).status_code == 404


def test_verified_cuda_scores_share_the_same_table_without_timing_or_raw_source(
    user, logged_client
):
    version = version_fixture()
    job_fixture(user, version, mode="run")
    valid = job_fixture(user, version)
    broken = job_fixture(user, version)
    Submission.objects.filter(pk=broken.pk).update(result={})
    page = logged_client.get(ALL, {"evaluator": "cuda-kernel-v1"})
    assert page.context["filters"]["completed"][1] == 1 and page.context["summary"]["attempts"] == 1
    html = page.content.decode()
    assert str(valid.pk) in html and str(broken.pk) not in html
    assert "PRIVATE_LEARNER_SOURCE" not in html and valid.evaluation_fingerprint not in html


def test_pagination_keeps_the_group_and_excludes_unknown_parameters(catalog, logged_client):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    args = {"evaluator": PYTHON, "difficulty": "基础", "state": "new"}
    seen = set()
    page = logged_client.get(ALL, {**args, "unrelated": "DO-NOT-COPY"})
    assert page.context["page"].paginator.num_pages >= 2
    while True:
        row = page.context["page"]
        for card in row:
            assert (
                card["id"] not in seen
                and card["evaluator"] == PYTHON
                and card["difficulty"] == "基础"
            )
            seen.add(card["id"])
        if not row.has_next():
            break
        html = page.content.decode().split('class="pagination"', 1)[1].split("</nav>", 1)[0]
        assert "DO-NOT-COPY" not in html
        href = html.rsplit('href="', 1)[1].split('"')[0].replace("&amp;", "&")
        assert urlsplit(href).fragment == "records"
        assert parse_qs(urlsplit(href).query) == {
            k: [str(v)] for k, v in {**args, "page": row.next_page_number()}.items()
        }
        page = logged_client.get(ALL + href.split("#")[0])
    assert len(seen) == cell(page, PYTHON, "基础")["total"]


def test_private_lookup_does_not_construct_examples_or_query_per_exercise(catalog, user):
    job(user)
    with (
        override("en"),
        CaptureQueriesContext(connection) as queries,
        patch("localization.presentation.public_problem", wraps=public_problem) as statement,
    ):
        result = subject_evidence(user, None)
    assert result["summary"]["completed"] == 1
    assert len(queries) <= 5
    assert not any('"source"' in q["sql"] for q in queries)
    statement.assert_not_called()
