"""Private, single-case CPU jobs and owner-only feedback."""

import json
import os
from types import SimpleNamespace

import pytest
from django.conf import settings
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client
from django.urls import reverse

from core import queue
from core.content import load_catalog
from core.management.commands.judge_worker import evaluate_job
from core.management.commands.sandbox_check import check_receipt
from core.models import Draft, Problem, Submission
from core.resources import BUDGET_POLICY, CALLS_PER_CASE, reservation_units, usage
from core.result_evidence import is_formal_evidence, safe_result
from core.self_tests import result_cases
from core.views import states
from judge.backends import configured_sandbox
from judge.custom_cases import FIELDS, InvalidCase, example_text, prepare
from judge.sandbox import Execution
from localization.presentation import localized_problem
from practice_api.services import issue_token
from tests.test_draft_conflicts import PAGE, form, send
from tests.test_draft_conflicts import ready as ready

RAW = '{"args":[[-7, -3, 9]], "expected":9}'
SOURCE = "def solve(values): return sum(values)"


@pytest.fixture(scope="module")
def exercises():
    return {p["id"]: p for p in load_catalog()["problems"]}


def test_all_cpu_starters_are_public_and_cannot_choose_an_evaluator(exercises):
    assert set(FIELDS) == set(CALLS_PER_CASE)
    for problem in exercises.values():
        evaluator = problem["evaluator"]
        if evaluator == "cuda-kernel-v1":
            with pytest.raises(InvalidCase):
                prepare(problem, RAW)
            continue
        text = example_text(problem)
        row = json.loads(text)
        first = next(case for case in problem["tests"] if case["public"])
        if evaluator == "python-ml-linear-v1":
            assert row.pop("limits_from") == 1
        assert row == {key: first[key] for key in FIELDS[evaluator]}
        row = json.loads(text)
        for number, public in enumerate((c for c in problem["tests"] if c["public"]), 1):
            selected = prepare(problem, example_text(problem, number))["tests"][0]
            assert all(selected[key] == public[key] for key in FIELDS[evaluator])
        result = prepare(problem, text)
        assert "reference" not in result and len(result["tests"]) == 1
        assert result["tests"][0]["public"] and result["evaluator"] == evaluator
        if "dataset" in first:
            assert result["tests"][0]["dataset"]["digest"] != first["dataset"]["digest"]
        for field in (
            "public",
            "name",
            "tests",
            "function",
            "entrypoint",
            "evaluator",
            "dataset",
            "comparison",
            "thresholds",
        ):
            with pytest.raises(InvalidCase):
                prepare(problem, json.dumps({**row, field: "PRIVATE"}))


@pytest.mark.parametrize(
    "raw",
    [
        "[]",
        "{}",
        '{"args":[],"args":[],"expected":1}',
        '{"args":1,"expected":2}',
        '{"args":["\\u0000"],"expected":0}',
        '{"args":[1e9999],"expected":0}',
        '{"args":[], "expected":NaN}',
        '{"args":["\\ud800"],"expected":null}',
        '{"args":[], "expected":0,"public":true}',
        '{"args":[],"expected":0}' + " " * 16384,
        '{"args":' + "[" * 35 + "]" * 35 + ',"expected":0}',
    ],
)
def test_invalid_or_unbounded_case_never_enqueues(catalog, logged_client, ready, user, raw):
    before = usage(user)
    rejected = send(logged_client, form(logged_client), SOURCE, "custom", custom_case=raw)
    assert rejected.status_code == 400 and "error" in rejected.json()
    assert not Submission.objects.exists() and not Draft.objects.exists() and usage(user) == before


def test_limits_follow_public_order_without_revealing_or_accepting_hidden_thresholds(exercises):
    data = exercises["train-linear-model"]
    exposed = [row for row in data["tests"] if row["public"]]
    closed = [row for row in data["tests"] if not row["public"]]
    reordered = {**data, "tests": [closed[0], exposed[0], *closed[1:], exposed[1]]}
    text = example_text(reordered, 2)
    assert prepare(reordered, text)["tests"][0]["thresholds"] == exposed[1]["thresholds"]
    raw = json.loads(text)
    for value in (None, False, True, 0, -1, 1.0, 3, "1", [1]):
        with pytest.raises(InvalidCase):
            prepare(reordered, json.dumps({**raw, "limits_from": value}))
    with pytest.raises(InvalidCase):
        prepare(reordered, json.dumps({**raw, "thresholds": {"mae": 1e5, "mse": 1e5}}))


def test_unsafe_js_numbers_and_oversized_escaped_requests(exercises):
    data = exercises["js-run-length"]
    with pytest.raises(InvalidCase):
        prepare(data, '{"args":[[]],"expected":9007199254740993}')
    with pytest.raises(InvalidCase, match="wire"):
        prepare(
            data,
            json.dumps({"args": ["🧮" * 2000], "expected": []}, ensure_ascii=False),
            source="🧮" * 20000,
        )


def test_custom_case_idempotency_conflicts_and_private_export(
    catalog, logged_client, user, other_user, ready
):
    fields = form(logged_client)
    one = send(logged_client, fields, SOURCE, "custom", custom_case=RAW)
    assert one.status_code == 202
    job = Submission.objects.get()
    assert job.mode == "custom" and job.custom_case == RAW and job.budget_units == 1
    assert Draft.objects.get().source == SOURCE
    assert usage(user)["reserved"] == 1
    again = send(logged_client, fields, SOURCE, "custom", custom_case=RAW)
    assert again.status_code == 200 and again.json()["id"] == str(job.pk)
    for mode, text in [("custom", RAW.replace("9}", "0}")), ("run", RAW), ("submit", RAW)]:
        conflict = send(logged_client, fields, SOURCE, mode, custom_case=text)
        assert conflict.status_code == 409 and conflict.json()["next_submission_key"]
    assert Submission.objects.count() == 1 and usage(user)["reserved"] == 1
    job = queue.claim()
    assert queue.begin_execution(job)
    evaluated = evaluate_job(
        job, SimpleNamespace(execute=lambda *a: Execution("ok", -1, 1)), lambda: None
    )
    assert queue.finish(job, evaluated, {})
    job.refresh_from_db()
    assert usage(user)["consumed"] == 1
    result = safe_result(job)
    assert result["custom_cases"][0]["difference"]["actual"] == "-1"
    assert "public_cases" not in result and not is_formal_evidence(job)
    assert states(user) == ({}, set())
    url = one.json()["run_feedback_url"]
    reply = logged_client.get(url)
    assert reply.status_code == 200 and "no-store" in reply["Cache-Control"]
    assert "预期值" in reply.json()["details"] and "<code>9</code>" in reply.json()["details"]
    assert "只运行公开样例" not in reply.json()["details"]
    assert logged_client.get(one.json()["url"]).status_code == 200
    stranger = Client()
    assert stranger.get(url).status_code == 401
    stranger.force_login(other_user)
    for address in (url, one.json()["url"], one.json()["url"] + "edit/"):
        assert stranger.get(address).status_code == 404
    _, token = issue_token(user, "private", 1, can_read_results=True, can_submit=False)
    assert (
        Client()
        .get(
            reverse("practice_api:result", args=[job.pk]),
            headers={"Authorization": "Bearer " + token},
        )
        .status_code
        == 404
    )
    record = logged_client.post(reverse("export_account")).json()["submissions"][0]
    assert record["custom_case"] == RAW and record["result"] == result
    assert stranger.post(reverse("export_account")).json()["submissions"] == []
    job.version.problem.published = False
    job.version.problem.save(update_fields=["published"])
    assert logged_client.get(one.json()["url"] + "edit/").status_code == 302
    assert "<code>9</code>" in logged_client.get(url).json()["details"]
    user.delete()
    assert not Submission.objects.exists()


def test_regular_modes_ignore_custom_text_and_cannot_gain_it_in_storage(
    catalog, logged_client, ready
):
    for mode in ("run", "submit"):
        response = send(logged_client, form(logged_client), SOURCE, mode, custom_case="PRIVATE")
        assert response.status_code == 202
        job = Submission.objects.get(pk=response.json()["id"])
        assert job.custom_case is None
        assert job.budget_units == reservation_units(job.version, mode)
        with pytest.raises(IntegrityError), transaction.atomic():
            Submission.objects.filter(pk=job.pk).update(custom_case=RAW)
    assert "custom_case" not in logged_client.post(reverse("export_account")).content.decode()


def test_no_script_rejection_preserves_code_and_input_and_escapes_both(
    catalog, logged_client, ready
):
    marker = "</textarea><script>PRIVATE</script>"
    response = send(
        logged_client, form(logged_client), SOURCE, "custom", native=True, custom_case=marker
    )
    assert response.status_code == 400
    body = response.content.decode()
    assert marker not in body and "&lt;script&gt;PRIVATE" in body
    assert SOURCE in body and 'id="self-test" open' in body
    assert not Submission.objects.exists()
    assert b'id="custom-case"' not in Client().get(PAGE).content


def test_nonmatching_reservation_or_data_do_not_reach_executor(catalog, logged_client, ready):
    assert (
        send(logged_client, form(logged_client), SOURCE, "custom", custom_case=RAW).status_code
        == 202
    )
    job = queue.claim()
    for text, units in [("invalid", 1), (RAW, 2)]:
        job.custom_case = text
        job.budget_units = units
        report = evaluate_job(job, None, lambda: pytest.fail("No valid custom input"))
        assert report["verdict"] == "internal_error"
    assert queue.finish(job, report, {})
    job.refresh_from_db()
    assert job.budget_state == "released"


def test_draft_conflict_and_csrf(catalog, logged_client, user, ready):
    fields = form(logged_client)
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(user)
    assert (
        strict.post(
            PAGE + "submit/", {"mode": "custom", "source": SOURCE, "custom_case": RAW}
        ).status_code
        == 403
    )
    assert send(logged_client, fields, "# saved elsewhere").status_code == 200
    response = send(logged_client, fields, SOURCE, "custom", custom_case=RAW)
    assert response.status_code == 409 and "draft_conflict" in response.json()
    assert not Submission.objects.exists() and usage(user)["reserved"] == 0
    assert Draft.objects.get().source == "# saved elsewhere"


def test_private_pass_does_not_change_progress_or_make_an_attempt_shareable(
    catalog, logged_client, ready, user
):
    from showcase.services import SharingError, result_metrics

    raw = '{"args":[[23]],"expected":0}'
    receipt = send(logged_client, form(logged_client), SOURCE, "custom", custom_case=raw)
    assert receipt.status_code == 202
    job = queue.claim()
    assert queue.begin_execution(job)
    result = evaluate_job(
        job, SimpleNamespace(execute=lambda *a: Execution("ok", 0, 5)), lambda: None
    )
    assert queue.finish(job, result, {})
    job.refresh_from_db()
    assert job.verdict == "accepted" and not is_formal_evidence(job)
    assert states(user) == ({}, set()) and usage(user)["consumed"] == 1
    coverage = logged_client.get("/learning/progress/")
    assert coverage.context["summary"]["attempts"] == 0
    assert coverage.context["filters"]["new"][1] == coverage.context["summary"]["problems"]
    assert str(job.pk) not in coverage.content.decode() and b"[[23]]" not in coverage.content
    with pytest.raises(SharingError):
        result_metrics(job)
    assert not logged_client.get(reverse("coaching:diagnosis", args=[job.pk])).context["verified"]
    assert "custom_cases" in safe_result(job)
    job.result["public_cases"][0]["name"] = "unknown"
    assert "custom_cases" not in safe_result(job)
    job.custom_case = "invalid"
    assert safe_result(job) == {}


def test_source_and_case_survive_a_version_change_before_submission(catalog, logged_client, ready):
    fields = form(logged_client)
    Problem.objects.filter(pk="sum-positive").update(published=False)
    page = send(logged_client, fields, SOURCE, "custom", native=True, custom_case=RAW)
    assert page.status_code == 404 and page.context["custom_case"] == RAW
    assert page.context["source"] == SOURCE and not Submission.objects.exists()


@pytest.mark.sandbox
@pytest.mark.skipif(
    os.environ.get("RUN_SANDBOX_TESTS") != "1" or os.environ.get("JUDGE_BACKEND") != "wasi",
    reason="Requires a verified WASI worker",
)
def test_real_single_case_calls_and_private_projection_for_every_cpu_contract(db):
    sandbox = configured_sandbox()
    identity = sandbox.preflight()
    check_receipt(identity)
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    checked = set()
    for slug in (
        "sum-positive",
        "js-run-length",
        "sensor-analysis-report",
        "bounded-queue-api",
        "train-linear-model",
        "weighted-line-fit",
        "approved-ledger-report",
        "numpy-scaled-dot-product-attention",
    ):
        version = Problem.objects.get(pk=slug).current
        data = version.data
        key = data["evaluator"]
        if key == "python-numpy-function-v1" and "numpy" not in identity:
            continue
        checked.add(key)
        # Use a different example from the one initially offered to the learner.
        custom_case = example_text(data, 2)
        assert json.loads(custom_case) != json.loads(example_text(data))
        # Worker execution and owner projection, with a local heartbeat counter.
        task = SimpleNamespace(
            mode="custom",
            version=version,
            source=data["reference"],
            custom_case=custom_case,
            budget_policy=BUDGET_POLICY,
            budget_state="reserved",
            budget_units=reservation_units(version, "custom"),
        )
        starts = []
        task.result = evaluate_job(task, sandbox, lambda calls=starts: calls.append(1))
        assert task.result["verdict"] == "accepted", slug
        assert starts and task.result["passed"] == task.result["total"] == 1
        task.budget_state = "consumed"
        task.verdict = "accepted"
        task.status = "finished"
        assert not is_formal_evidence(task)
        result = safe_result(task)
        assert result["custom_cases"][0]["verdict"] == "accepted"
        assert len(result_cases(task, result, localized_problem(version))) == 1
        if key == "python-ml-linear-v1":
            relaxed = result["custom_cases"][0]
            task.custom_case = json.dumps({**json.loads(custom_case), "limits_from": 1})
            stricter = evaluate_job(task, sandbox, lambda: None)
            assert stricter["verdict"] == "wrong_answer"
            strict = stricter["public_cases"][0]
            assert relaxed["metrics"] == strict["metrics"]
            assert (
                strict["thresholds"]["mse"]
                < strict["metrics"]["mse"]
                <= relaxed["thresholds"]["mse"]
            )
    assert checked == set(FIELDS) - (
        {"python-numpy-function-v1"} if "numpy" not in identity else set()
    )
