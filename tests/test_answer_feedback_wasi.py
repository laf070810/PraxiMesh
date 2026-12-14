"""Read the actual controller comparison after an isolated, receipt-checked execution."""

import json
import os
from pathlib import Path

import pytest

from core.management.commands.sandbox_check import check_receipt
from judge.backends import configured_sandbox
from judge.evaluator import evaluate

pytestmark = [
    pytest.mark.sandbox,
    pytest.mark.skipif(
        os.environ.get("RUN_SANDBOX_TESTS") != "1" or os.environ.get("JUDGE_BACKEND") != "wasi",
        reason="Requires a configured WASI worker with a current startup receipt",
    ),
]


@pytest.fixture(scope="module")
def backend():
    sandbox = configured_sandbox()
    check_receipt(sandbox.preflight())
    return sandbox


@pytest.fixture
def exercises():
    content = json.loads(Path("content/starter.json").read_bytes())
    return {p["id"]: p for p in content["problems"]}


@pytest.mark.parametrize(
    "slug,source,detail",
    [
        (
            "sum-positive",
            "def solve(values): return -1",
            {"kind": "number", "path": [], "actual": "-1"},
        ),
        (
            "js-run-length",
            "function solve(a) { return [[2,2],[1,0],[2,1]]; }",
            {"kind": "number", "path": [1, 1], "actual": "0"},
        ),
        (
            "sensor-analysis-report",
            """print('{"mean":1.5,"variance":5.25,"integral":13.5,"range_sums":[6,2,-4,1]}')""",
            {"kind": "number", "path": ["range_sums", 2], "actual": "-4"},
        ),
        ("bounded-queue-api", None, {"kind": "operation", "index": 3}),
    ],
)
def test_real_public_wrong_answer(backend, exercises, slug, source, detail):
    problem = exercises[slug]
    if source is None:
        source = problem["reference"].replace("return self._values[0]", "return -12345")
    for mode in ("run", "submit"):
        result = evaluate(problem, source, mode, backend)
        assert result["verdict"] == "wrong_answer" and result["passed"] == 0
        assert result["public_cases"][0]["difference"] == detail
        assert "-12345" not in str(result)


def test_real_private_failure_does_not_report_any_part_of_the_failed_value(backend, exercises):
    problem = exercises["sum-positive"]
    source = """def solve(values):
    if values == [-3, 2, 0, 5]:
        return 7
    if not values:
        return 0
    return -789654"""
    public = evaluate(problem, source, "run", backend)
    assert public["verdict"] == "accepted" and public["passed"] == 2
    result = evaluate(problem, source, "submit", backend)
    assert result["verdict"] == "wrong_answer" and result["passed"] == 2
    assert result["public_cases"] == public["public_cases"]
    assert "-789654" not in str(result) and "difference" not in str(result)
    assert problem["tests"][2]["name"] not in str(result)
