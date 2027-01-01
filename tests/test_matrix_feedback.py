"""One bounded cell in a public numerical result. Only the sandbox test runs code."""

import json
import os
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.conf import settings
from django.core.management import call_command
from django.template.loader import render_to_string
from django.test import Client
from django.urls import reverse
from django.utils.translation import override
from test_showcase import job

from core.content import digest
from core.management.commands.sandbox_check import check_receipt
from core.models import Problem
from core.result_evidence import safe_result
from judge.backends import configured_sandbox
from judge.evaluator import evaluate
from judge.numpy_arrays import feedback
from judge.numpy_wasi import EVALUATOR
from judge.sandbox import Execution
from localization.presentation import localized_public_cases, translated_public_problem

TOLERANCE = {"kind": "numeric", "absolute": 0.01, "relative": 0.01}
TARGET = [[0, 1000, 1], [4, 5, 6]]
RETURNED = [[0.01, 1010, 0], [2, 5, 6]]
CELL = {"kind": "number", "path": [0, 2], "actual": "0"}


def grade(values, expected=TARGET, *, mode="submit", hidden=False):
    cases = [{"public": True, "name": "shown", "args": [], "expected": expected}]
    if hidden:
        cases.append({**cases[0], "name": "PRIVATE", "public": False})
    data = {"tests": cases, "comparison": TOLERANCE, "evaluator": EVALUATOR, "function": "solve"}
    sandbox = Mock()
    sandbox.execute_numpy.side_effect = [Execution("ok", value, 12) for value in values]
    result = evaluate(data, "fixture", mode, sandbox)
    return SimpleNamespace(data=data), result


@pytest.mark.parametrize("mode", ["run", "submit"])
def test_first_failure_in_row_order_differs_from_maximum_error(mode):
    version, result = grade([RETURNED], mode=mode)
    # The first two errors are within absolute and relative tolerance, respectively.
    # The last row contains another failure with a larger absolute error.
    assert result["verdict"] == "wrong_answer"
    (row,) = result["public_cases"]
    assert row["numerical"]["max_abs_error"] == 10.0
    assert row["difference"] == CELL
    assert feedback(version, result, mode) == result
    problem = {**version.data, "examples": version.data["tests"]}
    (case,) = localized_public_cases(version, result, problem)
    grid = case["matrix_failure"]["grid"]
    assert grid["error"] == "1.0" and grid["limit"] == "0.01"
    assert grid["column"] == 2 and grid["row"] == 0
    html = render_to_string("numpy_feedback.html", {"case": case})
    assert "<mark>1</mark>" in html and "[0][2]" in html


@pytest.mark.parametrize(
    "actual",
    [
        TARGET,
        [],
        [1],
        [[1, 2, 3], [4]],
        [[0, 0, 0], [True, 5, 6]],
        [[0, 0, 0], [float("inf"), 5, 6]],
    ],
)
def test_no_cell_for_passes_invalid_shapes_or_unrepresentable_values(actual):
    version, result = grade([actual])
    (row,) = result["public_cases"]
    assert "difference" not in row
    row["difference"] = CELL
    assert "difference" not in feedback(version, result, "submit")["public_cases"][0]


def test_an_oversized_first_value_is_never_skipped_to_report_a_later_failure():
    version, result = grade([[[10**64, 0, 1], [4, 5, 6]]])
    assert "difference" not in feedback(version, result, "submit")["public_cases"][0]
    assert "difference" not in result["public_cases"][0]


def test_hidden_failure_never_produces_a_cell_or_overwrites_the_public_pass():
    version, result = grade([TARGET, RETURNED], hidden=True)
    assert result["verdict"] == "wrong_answer" and result["passed"] == 1
    assert "PRIVATE" not in str(result) and "difference" not in str(result)
    assert feedback(version, result, "submit") == result
    result["public_cases"].append(
        {"name": "PRIVATE", "verdict": "wrong_answer", "difference": CELL}
    )
    with pytest.raises(ValueError):
        feedback(version, result, "submit")


@pytest.mark.parametrize(
    "patch",
    [
        {"kind": "type"},
        {"path": [0]},
        {"path": [0, -1]},
        {"path": [True, 1]},
        {"path": [0, 3]},
        {"path": [2, 0]},
        {"path": [0, "2"]},
        {"path": [0, 2, 0]},
        {"actual": "1.01"},
        {"actual": "1"},
        {"actual": "12"},
        {"actual": "NaN"},
        {"actual": "1e399"},
        {"actual": "false"},
        {"actual": "0.00"},
        {"actual": " 0"},
        {"actual": 0},
        {"actual": "<b>PRIVATE</b>"},
        {"actual": "0" * 65},
    ],
)
def test_invalid_optional_cell_preserves_legacy_diagnostics(patch):
    version, result = grade([RETURNED])
    row = result["public_cases"][0]
    row.pop("difference")
    legacy = deepcopy(result)
    assert feedback(version, result, "submit") == legacy
    row["difference"] = {**CELL, **patch}
    assert feedback(version, result, "submit") == legacy


def test_single_cell_must_account_for_the_whole_error_and_excludes_unknown_fields():
    version, result = grade([[[3.0]]], expected=[[0.0]])
    detail = result["public_cases"][0]["difference"]
    detail.update(extra="PRIVATE", expected="PRIVATE")
    assert "PRIVATE" not in str(feedback(version, result, "submit"))
    detail["actual"] = "1.5"
    assert "difference" not in feedback(version, result, "submit")["public_cases"][0]


@pytest.mark.parametrize("position,indices", [(0, [0, 1, 2]), (3, [2, 3, 4]), (5, [3, 4, 5])])
def test_large_matrix_shows_only_neighboring_expected_values(position, indices):
    target = [[i * 6 + j for j in range(6)] for i in range(6)]
    actual = deepcopy(target)
    actual[position][position] = -12345
    version, result = grade([actual], expected=target)
    problem = {**version.data, "examples": version.data["tests"]}
    (case,) = localized_public_cases(version, result, problem)
    grid = case["matrix_failure"]["grid"]
    assert list(grid["columns"]) == indices
    assert grid["rows"] == [(i, [(j, str(target[i][j])) for j in indices]) for i in indices]
    assert "-12345" not in str(grid["rows"])
    html = render_to_string("numpy_feedback.html", {"case": case})
    assert html.count("<td>") == 9 and html.count("<mark>") == 1


def test_owner_only_review_after_withdrawal(logged_client, user, other_user):
    call_command("content_import")
    problem = Problem.objects.get(pk="numpy-scaled-dot-product-attention")
    version = problem.current
    sandbox = Mock()
    sandbox.execute_numpy.return_value = Execution("ok", [[4.0], [4.0]], 25)
    result = evaluate(version.data, "fixture", "run", sandbox)
    record = job(user, version=version, mode="run", passed=0, result=result)
    problem.published = False
    problem.save(update_fields=["published"])
    record.refresh_from_db()
    assert safe_result(record) == result
    url = reverse("run_feedback", args=[record.pk])
    stranger = Client()
    stranger.force_login(other_user)
    assert stranger.get(url).status_code == 404
    assert stranger.get(reverse("submission", args=[record.pk])).status_code == 404
    for language, label in [
        ("en", "Show nearby expected values"),
        ("zh-hans", "查看这个位置附近的预期值"),
    ]:
        response = logged_client.get(url, HTTP_ACCEPT_LANGUAGE=language)
        assert response.status_code == 200 and "no-store" in response["Cache-Control"]
        details = response.json()["details"]
        assert label in details and "<mark>4.924234314520019</mark>" in details
        assert "[1][0]" in details and "PRIVATE" not in details
    result["public_cases"][0]["difference"]["actual"] = "PRIVATE"
    record.result = result
    record.save(update_fields=["result"])
    html = logged_client.get(url).json()["details"]
    assert "PRIVATE" not in html and "matrix-window" not in html
    assert "最大绝对误差" in html


@pytest.mark.sandbox
@pytest.mark.skipif(os.environ.get("RUN_SANDBOX_TESTS") != "1", reason="Needs a real judge")
def test_ordinary_kernel_scan_mistake_uses_the_same_grid():
    sandbox = configured_sandbox()
    identity = sandbox.preflight()
    if settings.JUDGE_BACKEND == "wasi":
        check_receipt(identity)
    course = json.loads((settings.CONTENT_ROOT / "candidates/image-edges.json").read_bytes())
    problem = next(p for p in course["problems"] if p["id"] == "kernel-scan")
    wrong = json.loads(
        Path(__file__).with_name("image_edges_incorrect_solutions.json").read_bytes()
    )
    source = next(v["source"] for v in wrong["kernel-scan"] if v["mistake"] == "把核旋转半圈")
    version = SimpleNamespace(data=problem, digest=digest(problem))
    public = translated_public_problem(version, None, "zh-hans")
    for mode in ("run", "submit"):
        result = evaluate(problem, source, mode, sandbox)
        assert result["verdict"] == "wrong_answer"
        record = SimpleNamespace(
            version=version, mode=mode, status="finished", verdict="wrong_answer", result=result
        )
        (case,) = localized_public_cases(version, safe_result(record), public)
        assert case["difference"] == {"kind": "number", "path": [0, 1], "actual": "-6"}
        with override("en"):
            html = render_to_string(
                "answer_feedback.html", {"case": case, "comparison": case["comparison"]}
            )
        assert "<mark>6</mark>" in html and "<code>-6</code>" in html
        assert "Allowed error" not in html and html.count("<td>") == 6
