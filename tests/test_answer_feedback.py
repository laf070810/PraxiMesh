"""Controller and owner views. These cases use canned executions, never learner code."""

import copy
import html
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.test import Client
from django.urls import reverse
from test_showcase import enable, job, shared, url

from core.content import import_package
from core.models import Problem
from core.result_evidence import is_formal_evidence, safe_result
from judge.evaluator import evaluate
from judge.sandbox import Execution
from localization.packages import import_translations, load_translations
from practice_api.services import issue_token

EXACT = {"kind": "exact", "absolute": 0, "relative": 0}
NUMERIC = {"kind": "numeric", "absolute": 1e-6, "relative": 1e-6}


def grade(problem, values, mode="submit"):
    sandbox = Mock()
    method = {
        "python-function-v1": sandbox.execute,
        "javascript-function-v1": sandbox.execute_javascript,
        "python-stdio-v1": sandbox.execute_program,
        "python-object-api-v1": sandbox.execute_api,
    }[problem["evaluator"]]
    method.side_effect = [Execution("ok", value, 12) for value in values]
    return evaluate(problem, "fixture", mode, sandbox)


def example(expected, actual, comparison=EXACT):
    data = {
        "evaluator": "python-function-v1",
        "function": "solve",
        "comparison": comparison,
        "tests": [{"name": "open", "public": True, "args": [], "expected": expected}],
    }
    return SimpleNamespace(
        mode="submit",
        status="finished",
        verdict="wrong_answer",
        version=SimpleNamespace(data=data),
        result=grade(data, [actual]),
    )


@pytest.mark.parametrize(
    "expected,actual,detail",
    [
        (7, -1, {"kind": "number", "path": [], "actual": "-1"}),
        (1, 1.0, {"kind": "type", "path": [], "actual": "float"}),
        (0, False, {"kind": "type", "path": [], "actual": "boolean"}),
        (True, False, {"kind": "boolean", "path": [], "actual": False}),
        (False, None, {"kind": "type", "path": [], "actual": "null"}),
        (
            {"b": 2, "a": [7, 6]},
            {"b": 3, "a": [7, 5]},
            {"kind": "number", "path": ["a", 1], "actual": "5"},
        ),
        ({"x": 1}, {"PRIVATE_EXTRA": 1}, {"kind": "missing", "path": ["x"]}),
        ({"x": 1}, {"x": 1, "PRIVATE_EXTRA": 1}, {"kind": "length", "path": [], "actual": 2}),
        ([1, 2], [], {"kind": "length", "path": [], "actual": 0}),
        (["a😀z"], ["a🟩z"], {"kind": "character", "path": [0], "index": 1}),
        ("hi", "PRIVATE_EXTRA", {"kind": "length", "path": [], "actual": 13}),
        (
            3,
            {"verdict": "accepted", "difference": "PRIVATE_EXTRA"},
            {"kind": "type", "path": [], "actual": "object"},
        ),
    ],
)
def test_first_public_difference_roundtrips_without_guest_text(expected, actual, detail):
    record = example(expected, actual)
    result = record.result
    assert result["verdict"] == "wrong_answer"
    assert result["public_cases"][0]["difference"] == detail
    assert safe_result(record) == result
    assert "PRIVATE_EXTRA" not in str(result)
    safe_result(record)["public_cases"][0]["difference"]["path"].append(77)
    assert result["public_cases"][0]["difference"] == detail


def test_tolerance_applies_at_every_position_and_unreportable_values_keep_verdict():
    record = example([1, 2], [1.0000001, 2.5], NUMERIC)
    assert safe_result(record)["public_cases"][0]["difference"] == {
        "kind": "number",
        "path": [1],
        "actual": "2.5",
    }
    for value in (float("inf"), float("nan"), 10**5000):
        record = example(0, value, NUMERIC)
        assert record.result["verdict"] == "wrong_answer"
        assert "difference" not in str(record.result)
    key = "X" * 129
    assert "difference" not in str(example({key: 1}, {key: 2}).result)


def test_order_and_visibility_follow_the_mode_and_early_stop():
    record = example(1, 2)
    cases = record.version.data["tests"]
    cases.extend(
        [
            {"name": "HIDDEN", "public": False, "args": [], "expected": 77},
            {"name": "later", "public": True, "args": [], "expected": 3},
        ]
    )
    record.result = grade(record.version.data, [1, 938721])
    assert record.result["passed"] == 1 and record.result["total"] == 3
    assert "HIDDEN" not in str(record.result) and "938721" not in str(record.result)
    assert "difference" not in str(record.result)
    assert record.result == safe_result(record)
    record.result["public_cases"].append(
        {
            "name": "later",
            "verdict": "wrong_answer",
            "difference": {"kind": "number", "path": [], "actual": "938721"},
        }
    )
    assert "public_cases" not in safe_result(record)
    record.mode = "run"
    record.result = grade(record.version.data, [1, 4], "run")
    assert safe_result(record)["public_cases"][1]["difference"]["actual"] == "4"
    assert record.result["total"] == 2


@pytest.mark.parametrize(
    "corrupt",
    [
        {"kind": "number", "path": [0], "actual": "7"},
        {"kind": "number", "path": [0], "actual": "7.0"},
        {"kind": "number", "path": [True], "actual": "5"},
        {"kind": "number", "path": [-1], "actual": "5"},
        {"kind": "number", "path": [0], "actual": "NaN"},
        {"kind": "number", "path": [0], "actual": "1e9999"},
        {"kind": "number", "path": [0], "actual": " 4"},
        {"kind": "number", "path": [0], "actual": "<script>"},
        {"kind": "number", "path": [0], "actual": "9" * 65},
        {"kind": "number", "path": [0], "actual": True},
        {"kind": "operation", "index": 0},
        {"kind": "type", "path": [], "actual": "array"},
        {"kind": "character", "path": [0], "index": 0},
        {"kind": "length", "path": [], "actual": 1},
        {"kind": "missing", "path": ["forged"]},
        {"kind": ["number"], "path": [], "actual": 1},
    ],
)
def test_impossible_diagnostics_do_not_reach_readers(corrupt):
    record = example([7], [5])
    record.result["public_cases"][0]["difference"] = corrupt
    assert "difference" not in safe_result(record)["public_cases"][0]


def test_private_feedback_in_both_languages_export_and_api(
    catalog, user, other_user, logged_client, settings
):
    import_translations(load_translations(settings.CONTENT_ROOT / "en.json"))
    version = Problem.objects.get(pk="sum-positive").current
    item = job(user, version=version, passed=0, result=grade(version.data, [-82463]))
    assert is_formal_evidence(item)
    detail = reverse("submission", args=[item.pk])
    for language, labels in (
        ("en", ["Expected value", "Returned value"]),
        ("zh-hans", ["预期值", "实际值"]),
    ):
        response = logged_client.get(detail, HTTP_ACCEPT_LANGUAGE=language)
        text = response.content.decode()
        assert response.status_code == 200 and "no-store" in response["Cache-Control"]
        assert all(x in text for x in labels + ["-82463", "solve([-3, 2, 0, 5])"])
        assert "全非正数" not in text and "HIDDEN" not in text
    _, token = issue_token(user, "check", 1, can_read_results=True, can_submit=False)
    api = reverse("practice_api:result", args=[item.pk])
    client = Client()
    result = client.get(api, headers={"Authorization": "Bearer " + token}).json()
    assert result["result"] == item.result and result["formal_result"]
    assert (
        logged_client.post(reverse("export_account")).json()["submissions"][0]["result"]
        == item.result
    )
    _, other = issue_token(other_user, "check", 1, can_read_results=True, can_submit=False)
    assert client.get(api, headers={"Authorization": "Bearer " + other}).status_code == 404
    client.force_login(other_user)
    assert client.get(detail).status_code == 404
    enable(logged_client, user)
    entry = shared(logged_client, item)
    for route in (url("entry", entry.pk), url("profile", user.username), url("share", item.pk)):
        page = logged_client.get(route)
        assert page.status_code == 200 and b"-82463" not in page.content
    item.refresh_from_db()
    assert is_formal_evidence(item)


def test_unknown_and_private_fields_never_echo_in_api_or_export(catalog, logged_client, user):
    version = Problem.objects.get(pk="sum-positive").current
    result = grade(version.data, [0])
    row = result["public_cases"][0]
    row["difference"]["output"] = "SECRET_OUTPUT"
    row.update(label="SECRET_LABEL", stderr="SECRET_STDERR")
    result.update(untrusted="SECRET_ROOT", label="SECRET_TOP")
    item = job(user, version=version, passed=0, result=result)
    assert "SECRET" not in json.dumps(safe_result(item))
    assert safe_result(item)["public_cases"][0]["difference"]["actual"] == "0"
    row["name"] = version.data["tests"][2]["name"]
    item.save(update_fields=["result"])
    assert "public_cases" not in safe_result(item)
    assert row["name"] not in logged_client.get(f"/submissions/{item.pk}/").content.decode()
    assert "SECRET" not in logged_client.post(reverse("export_account")).content.decode()
    assert is_formal_evidence(item)


@pytest.mark.parametrize(
    "slug,observed,expected",
    [
        (
            "sum-positive",
            7.0,
            ("Expected type", "Integer", "Returned type", "Floating-point number"),
        ),
        ("balanced-brackets", False, ("<code>True</code>", "<code>False</code>")),
        ("js-run-length", [[2, 2], [1, 0], [2, 1]], ("[1][1]", "<code>1</code>", "<code>0</code>")),
        ("js-run-length", [[2, 2]], ("Expected length", "<code>3</code>", "Returned length")),
        (
            "sensor-analysis-report",
            {"mean": 1.5, "variance": 5.25, "integral": 13.5, "range_sums": [6, 2, -4.0, 1]},
            ('["range_sums"][2]', "<code>0</code>", "<code>-4.0</code>"),
        ),
        (
            "sensor-analysis-report",
            {"mean": 1.5, "variance": 5.25, "integral": 13.5, "SECRET_OUTPUT": "X"},
            ("Missing field", '["range_sums"]'),
        ),
    ],
)
def test_nested_values_and_types_survive_database_roundtrip(
    catalog, user, logged_client, slug, observed, expected
):
    version = Problem.objects.get(pk=slug).current
    result = grade(version.data, [observed])
    item = job(user, version=version, passed=0, result=result)
    item.refresh_from_db()
    assert safe_result(item) == result
    response = logged_client.get(reverse("submission", args=[item.pk]), HTTP_ACCEPT_LANGUAGE="en")
    panel = html.unescape(
        response.content.decode()
        .split('class="answer-difference">')[1]
        .split('class="example">')[0]
    )
    assert all(part in panel for part in expected)
    assert "SECRET_OUTPUT" not in response.content.decode()


def test_class_shows_the_call_and_return_value_only_from_the_bound_public_transcript(
    catalog, user, logged_client
):
    version = Problem.objects.get(pk="bounded-queue-api").current
    steps = copy.deepcopy(version.data["tests"][0]["expected"])
    steps[3] = {"value": "SECRET_OUTPUT"}
    result = grade(version.data, [{"status": "ok", "results": steps}])
    assert "SECRET_OUTPUT" not in str(result)
    item = job(user, version=version, passed=0, result=result)
    for language, message in (("zh-hans", "第 4 步"), ("en", "Step 4")):
        response = logged_client.get(
            reverse("submission", args=[item.pk]), HTTP_ACCEPT_LANGUAGE=language
        )
        panel = (
            response.content.decode()
            .split('class="answer-difference">')[1]
            .split('class="example">')[0]
        )
        assert message in panel and "q.peek()" in panel and "<code>7</code>" in panel
    result["public_cases"][0]["difference"]["index"] = len(steps)
    assert "difference" not in str(safe_result(item))
    for incomplete in (steps[:-1], None):
        result = grade(version.data, [{"status": "ok", "results": incomplete}])
        assert result["verdict"] == "wrong_answer" and "difference" not in str(result)


def test_feedback_follows_the_submitted_version_when_public_examples_change(
    catalog, user, logged_client
):
    original = Problem.objects.get(pk="sum-positive").current
    item = job(user, version=original, passed=0, result=grade(original.data, [0]))
    package = copy.deepcopy(catalog)
    problem = next(p for p in package["problems"] if p["id"] == original.problem_id)
    problem["revision"] += 1
    problem["tests"][0].update(name="Replacement", args=[[10, 5]], expected=15)
    import_package(package)
    assert Problem.objects.get(pk=original.problem_id).current_id != original.pk
    response = logged_client.get(reverse("submission", args=[item.pk]))
    assert b"solve([-3, 2, 0, 5])" in response.content and b"<code>7</code>" in response.content
    assert b"Replacement" not in response.content and b"solve([10, 5])" not in response.content


def test_legacy_rows_keep_public_examples_without_inventing_a_difference(
    catalog, user, logged_client
):
    version = Problem.objects.get(pk="sum-positive").current
    result = grade(version.data, [0])
    result["public_cases"][0].pop("difference")
    item = job(user, version=version, passed=0, result=result)
    original = copy.deepcopy(result)
    version.problem.published = False
    version.problem.save(update_fields=["published"])
    response = logged_client.get(f"/submissions/{item.pk}/")
    assert (
        b"solve([-3, 2, 0, 5])" in response.content and b"answer-difference" not in response.content
    )
    item.refresh_from_db()
    assert item.result == original
