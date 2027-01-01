"""Terminal reports use only the examples that actually went through the controller."""

import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from core.content import load_catalog
from judge.evaluator import VALUE_TYPES, public_difference
from judge.results import LABELS
from scripts import practice
from scripts.practice_report import ENGLISH, TYPES, explain
from tests.test_practice_cases import public_package


def test_all_verdict_and_type_names_have_translations():
    assert set(ENGLISH) == set(LABELS)
    assert set(TYPES) == set(VALUE_TYPES.values())


def example(expected, **detail):
    package = {"problem": {"id": "example"}, "public_tests": [{"expected": expected}]}
    result = {
        "verdict": "wrong_answer",
        "passed": 0,
        "total": 1,
        "public_cases": [{"name": "example", "verdict": "wrong_answer", **detail}],
    }
    return package, result


@pytest.mark.parametrize(
    "expected,actual,fragment",
    [
        ({"row": [5]}, {"row": [-8]}, "['row'][0]  Expected 5  Returned -8"),
        (True, False, "Expected true  Returned false"),
        ([0, 1], [1], "Length  Expected 2  Returned 1"),
        ([0], ["PRIVATE"], "[0] Type  Expected integer  Returned string"),
        ({"value": "PRIVATE"}, {}, "Missing field ['value']"),
        ("a篱笆", "a栅栏", "First different character at position 2"),
    ],
)
def test_only_the_first_public_difference_is_printed(expected, actual, fragment):
    diff = public_difference(actual, expected, {"kind": "exact"})
    text = explain([example(expected, difference=diff)], "en", custom=False)
    assert fragment in text
    assert "PRIVATE" not in text and "Public examples" in text


def test_names_and_fields_cannot_print_terminal_controls_or_add_lines():
    case_name = "x\x1b[31m\r\n\u202e" + "z" * 141 + "PRIVATE"
    key = "one\n\t\x1b[31m"
    package, result = example({key: 3}, difference={"kind": "number", "path": [key], "actual": "1"})
    result["public_cases"][0]["name"] = case_name
    text = explain([(package, result)], "zh-hans", custom=True)
    assert "预期 3  实际 1" in text and "自定义用例" in text
    assert len(text.splitlines()) == 4 and "PRIVATE" not in text
    assert not any(c in text for c in ["\x1b", "\r", "\t", "\u202e"])


@pytest.mark.parametrize(
    "shape,fragment",
    [
        ([2, 2], "预期 2 × 1  实际 2 × 2"),
        ([], "实际 标量"),
        (None, "实际 各行长度不一"),
        ([2, 1], "有限的数"),
    ],
)
def test_missing_numbers_do_not_invent_a_cell(shape, fragment):
    info = {"expected_shape": [2, 1], "returned_shape": shape, "max_abs_error": None}
    text = explain([example(None, numerical=info)], "zh-hans", custom=False)
    assert fragment in text and "[0]" not in text


def test_operation_position_and_runtime_error():
    pair = example(None, difference={"kind": "operation", "index": 2})
    assert "第 3 次操作" in explain([pair], "zh-hans", custom=False)
    row = pair[1]["public_cases"][0]
    del row["difference"]
    row["verdict"] = pair[1]["verdict"] = "runtime_error"
    row["stderr"] = "PRIVATE"
    text = explain([pair], "en", custom=False)
    assert "Runtime error" in text and "PRIVATE" not in text and "Expected" not in text


def test_specialists_show_only_the_failed_check_and_known_reason():
    regression = example(None, thresholds={"mse": 2, "mae": 2}, metrics={"mse": 4, "mae": 2})
    fit = example(None, checks={"parameters": True, "covariance": False, "stationarity": True})
    agent = example(None, reason="incomplete_observation", metrics={"trajectory": ["PRIVATE"]})
    unknown = example(None, reason="PRIVATE")
    rows = [regression, fit, agent, unknown]
    zh = explain(rows, "zh-hans", custom=True)
    en = explain(rows, "en", custom=False)
    assert "MSE 4  上限 2" in zh and "MAE" not in zh and "MSE 4  limit 2" in en
    assert "协方差" in zh and "驻点" not in zh and "Failed checks  covariance" in en
    assert "逐条读取" in zh and "List and read all records" in en
    assert "PRIVATE" not in zh + en


@pytest.fixture(scope="module")
def exercises():
    return {p["id"]: p for p in load_catalog()["problems"]}


def prepare(parent, problem, source):
    fake = SimpleNamespace(
        origin="https://example.test", request=lambda path: public_package(problem)
    )
    directory = parent / problem["id"]
    practice.download(fake, problem["id"], directory)
    (directory / practice.LANGUAGES[problem["language"]]).write_text(source)
    return directory


def test_invalid_last_directory_still_stops_before_running(
    tmp_path, exercises, monkeypatch, capsys
):
    first = prepare(tmp_path, exercises["sum-positive"], "PRIVATE")
    monkeypatch.setattr("judge.wasi.WasiSandbox", lambda *args: pytest.fail("early evaluation"))
    args = [
        "test",
        str(first),
        str(tmp_path / "absent"),
        "--bundle",
        "x",
        "--bundle-sha256",
        "y",
        "--explain",
        "en",
    ]
    assert practice.main(args) == 2
    output = capsys.readouterr()
    assert not output.out and "Exercise 2" in output.err and "PRIVATE" not in output.err


@pytest.mark.sandbox
@pytest.mark.skipif(
    os.environ.get("RUN_SANDBOX_TESTS") != "1" or os.environ.get("JUDGE_BACKEND") != "wasi",
    reason="Requires verified WASI",
)
def test_real_offline_batch_and_private_expected_value(tmp_path, exercises, monkeypatch, capsys):
    monkeypatch.setattr(practice.Client, "request", lambda *a, **kw: pytest.fail("network"))
    python = prepare(tmp_path, exercises["sum-positive"], "def solve(a): return 0")
    js = prepare(tmp_path, exercises["js-run-length"], exercises["js-run-length"]["reference"])
    flags = [
        "--bundle",
        os.environ["JUDGE_WASI_BUNDLE"],
        "--bundle-sha256",
        os.environ["JUDGE_WASI_SHA256"],
    ]
    args = ["test", str(python), str(js), *flags, "--explain", "en"]
    assert practice.main(args) == 1
    report = capsys.readouterr().out
    assert (
        report.index("sum-positive")
        < report.index("Expected 7  Returned 0")
        < report.index("js-run-length")
    )
    assert "Accepted" in report and "Exercises passed 1/2" in report
    cases = tmp_path / "custom.json"
    cases.write_text(
        json.dumps(
            [
                {"name": "先试空列表", "args": [[]], "expected": 0},
                {"name": "再试一个数", "args": [[2]], "expected": 2},
                {"name": "PRIVATE", "args": [[1]], "expected": 1},
            ]
        )
    )
    args = ["test", str(python), *flags, "--cases", str(cases)]
    assert practice.main([*args, "--explain", "zh-hans"]) == 1
    report = capsys.readouterr().out
    assert "第 2 个用例" in report and "再试一个数" in report and "预期 2  实际 0" in report
    assert "PRIVATE" not in report and "1/3" in report
    (python / "solution.py").write_text(exercises["sum-positive"]["reference"])
    assert practice.main([*args, "--explain", "zh-hans"]) == 0
    assert "3/3" in capsys.readouterr().out
    assert practice.main(args) == 0
    raw = json.loads(capsys.readouterr().out)
    assert raw["result"]["passed"] == 3 and "custom_cases" in raw["result"]


@pytest.mark.sandbox
@pytest.mark.skipif(
    os.environ.get("RUN_SANDBOX_TESTS") != "1" or os.environ.get("JUDGE_BACKEND") != "wasi",
    reason="Requires verified WASI with NumPy",
)
def test_real_matrix_as_standalone_command(tmp_path, exercises):
    from judge.wasi import WasiSandbox

    bundle, digest = os.environ["JUDGE_WASI_BUNDLE"], os.environ["JUDGE_WASI_SHA256"]
    if "numpy" not in WasiSandbox(bundle, digest).preflight():
        pytest.skip("NumPy requires a numerical runtime")
    directory = prepare(
        tmp_path,
        exercises["numpy-scaled-dot-product-attention"],
        "def solve(q,k,v): return [v.mean(axis=0).tolist() for _ in q]",
    )
    cmd = [
        sys.executable,
        "-I",
        practice.__file__,
        "test",
        str(directory),
        "--bundle",
        bundle,
        "--bundle-sha256",
        digest,
        "--explain",
        "zh-hans",
    ]
    result = subprocess.run(cmd, cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert result.returncode == 1 and result.stderr == ""
    assert "[1][0]  预期 4.924234314520019  实际 4.0" in result.stdout
    assert "形状 2 × 1" in result.stdout and "最大绝对误差 0.924" in result.stdout


@pytest.mark.sandbox
@pytest.mark.skipif(
    os.environ.get("RUN_SANDBOX_TESTS") != "1" or os.environ.get("JUDGE_BACKEND") != "wasi",
    reason="Requires verified WASI",
)
def test_real_metrics_and_agent_feedback(tmp_path, exercises, capsys):
    variants = json.loads((practice.ROOT / "tests/incorrect_solutions.json").read_bytes())
    dirs = []
    for slug, index in [
        ("train-linear-model", 0),
        ("weighted-line-fit", 2),
        ("approved-ledger-report", 3),
    ]:
        dirs.append(str(prepare(tmp_path, exercises[slug], variants[slug][index]["source"])))
    flags = [
        "--bundle",
        os.environ["JUDGE_WASI_BUNDLE"],
        "--bundle-sha256",
        os.environ["JUDGE_WASI_SHA256"],
    ]
    assert practice.main(["test", *dirs, *flags, "--explain", "en"]) == 1
    report = capsys.readouterr().out
    assert "MSE " in report and "limit" in report
    assert "Failed checks  covariance" in report
    assert "List and read all records before submitting" in report
    assert "Exercises passed 0/3" in report
