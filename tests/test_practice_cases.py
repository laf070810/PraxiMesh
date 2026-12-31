"""Private, one-run examples for downloaded exercises."""

import json
import os
import stat
import subprocess
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.content import digest, load_catalog, public_execution, public_problem
from scripts import practice


@pytest.fixture(scope="module")
def exercises():
    return {p["id"]: p for p in load_catalog()["problems"]}


def public_package(problem):
    version = SimpleNamespace(data=problem)
    return {
        "format": 1,
        "version_id": 13,
        "source_digest": digest(problem),
        "problem": public_problem(version),
        "public_tests": [
            {k: v for k, v in row.items() if k != "public"}
            for row in public_execution(version)["tests"]
        ],
        "formal_result": False,
    }


@pytest.fixture
def downloaded(exercises, tmp_path, monkeypatch):
    client = practice.Client("https://example.test")
    package = public_package(exercises["sum-positive"])
    monkeypatch.setattr(client, "request", lambda path: package)
    directory = tmp_path / "exercise"
    practice.download(client, "sum-positive", directory)
    return client, directory


def test_each_wasi_contract_selects_only_local_rows(exercises, tmp_path):
    seen = set()
    path = tmp_path / "mine.json"
    for problem in exercises.values():
        evaluator = problem["evaluator"]
        if evaluator == "cuda-kernel-v1" or evaluator in seen:
            continue
        package = public_package(problem)
        rows = package["public_tests"][:1]
        path.write_text(json.dumps(rows))
        selected = practice.custom_package(package, path)
        assert selected == {**package, "public_tests": rows}
        assert package == public_package(problem)
        path.write_text(json.dumps([{**rows[0], "public": False}]))
        with pytest.raises(practice.PracticeError):
            practice.custom_package(package, path)
        seen.add(evaluator)
    assert seen == set(practice.CONTRACTS) - {"cuda-kernel-v1"}


def test_copy_cases_needs_only_metadata_and_never_overwrites(exercises, tmp_path):
    directory = tmp_path / "exercise"
    directory.mkdir()
    original = public_package(exercises["js-run-length"])
    metadata = json.dumps({"server": "https://example.test", "package": original})
    (directory / "exercise.json").write_text(metadata)
    path = tmp_path / "cases.json"
    result = subprocess.run(
        [sys.executable, "-IS", practice.__file__, "copy-cases", directory, path],
        cwd=tmp_path,
        capture_output=True,
        check=True,
    )
    assert json.loads(result.stdout) == {
        "version_id": 13,
        "examples": len(original["public_tests"]),
        "formal_result": False,
    }
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert practice.custom_package(original, path) == original
    path.write_text("my changes")
    link = tmp_path / "link"
    link.symlink_to(path)
    for target in (path, link, directory / "exercise.json"):
        with pytest.raises(practice.PracticeError, match="already exists"):
            practice.copy_cases(directory, target)
    assert path.read_text() == "my changes"
    assert (directory / "exercise.json").read_text() == metadata


def test_copy_accepts_every_cpu_exercise_and_rejects_cuda(exercises, tmp_path):
    for slug, problem in exercises.items():
        package = public_package(problem)
        (tmp_path / "exercise.json").write_text(
            json.dumps({"server": "https://example.test", "package": package})
        )
        path = tmp_path / f"{slug}.json"
        if problem["language"] == "cuda":
            with pytest.raises(practice.PracticeError, match="CPU"):
                practice.copy_cases(tmp_path, path)
            assert not path.exists()
        else:
            practice.copy_cases(tmp_path, path)
            assert practice.custom_package(package, path) == package
    example = Path("docs/examples/sum-positive-cases.json")
    assert (
        len(
            practice.custom_package(public_package(exercises["sum-positive"]), example)[
                "public_tests"
            ]
        )
        == 3
    )


@pytest.mark.parametrize(
    "rows",
    [
        {},
        [],
        [None],
        [{"name": " ", "args": [], "expected": 0}],
        [{"name": "dup", "args": [], "expected": 0}] * 2,
        [{"name": str(i), "args": [], "expected": 0} for i in range(101)],
        [{"name": "wrong shape", "stdin": "", "expected": 0}],
        [{"name": "private", "args": [], "expected": 0, "function": "other"}],
        [{"name": "long", "args": ["x" * 100000], "expected": 0}],
        [{"name": "long", "args": [], "expected": "x" * 32000}],
    ],
)
def test_invalid_cases_stop_before_opening_sandbox(downloaded, tmp_path, rows, monkeypatch):
    _, directory = downloaded
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(rows))
    monkeypatch.setattr("judge.wasi.WasiSandbox", lambda *_: pytest.fail("Unexpected WASI run"))
    with pytest.raises(practice.PracticeError):
        practice.local_test(directory, "missing", "a" * 64, cases=path)


def test_invalid_file_and_javascript_numbers(exercises, tmp_path):
    package = public_package(exercises["js-run-length"])
    path = tmp_path / "cases.json"
    for raw in (
        b"\xff",
        b" " * (practice.MAX_RESPONSE + 1),
        b'[{"name":"a","name":"b","args":[],"expected":[]}]',
        b'[{"name":"a","args":[9007199254740993],"expected":[]}]',
        b'[{"name":"a","args":[],"expected":[9007199254740993]}]',
    ):
        path.write_bytes(raw)
        with pytest.raises(practice.PracticeError):
            practice.custom_package(package, path)
    path.write_text(json.dumps(package["public_tests"]))
    link = tmp_path / "link"
    link.symlink_to(path)
    with pytest.raises(practice.PracticeError):
        practice.custom_package(package, link)


def test_bad_case_file_is_not_printed_or_used_for_submission(downloaded, monkeypatch, capsys):
    client, directory = downloaded
    path = directory / "private.json"
    path.write_text('[{"name":"keep this private"}]')
    args = ["test", str(directory), "--bundle", "unused", "--bundle-sha256", "a" * 64]
    assert practice.main([*args, "--cases", str(path)]) == 2
    captured = capsys.readouterr()
    assert "--cases" in captured.err and "private" not in captured.err and not captured.out
    monkeypatch.setattr(client, "request", lambda url, **kwargs: kwargs["payload"])
    assert practice.submit(client, directory, "token", uuid.uuid4(), "submit") == {
        "version_id": 13,
        "source": (directory / "solution.py").read_text(),
        "mode": "submit",
    }
    (directory / "exercise.json").write_text("{}")
    path.write_text('[{"name":"valid","args":[[]],"expected":0}]')
    with pytest.raises(practice.PracticeError, match="metadata"):
        practice.local_test(directory, "missing", "a" * 64, cases=path)


@pytest.mark.sandbox
def test_wrong_custom_answer_stops_and_reports_difference(downloaded, exercises, tmp_path, capsys):
    if os.environ.get("RUN_SANDBOX_TESTS") != "1" or os.environ.get("JUDGE_BACKEND") != "wasi":
        pytest.skip("Explicit verified WASI bundle required")
    _, directory = downloaded
    (directory / "solution.py").write_text(exercises["sum-positive"]["reference"])
    meta = (directory / "exercise.json").read_bytes()
    path = tmp_path / "mine.json"
    rows = [
        {"name": "空列表", "args": [[]], "expected": 0},
        {"name": "wrong expectation", "args": [[-2, 3]], "expected": 1},
        {"name": "later", "args": [[9]], "expected": 9},
    ]
    path.write_text(json.dumps(rows))
    args = [
        "test",
        str(directory),
        "--bundle",
        os.environ["JUDGE_WASI_BUNDLE"],
        "--bundle-sha256",
        os.environ["JUDGE_WASI_SHA256"],
        "--cases",
        str(path),
    ]
    assert practice.main(args) == 1
    output = json.loads(capsys.readouterr().out)
    assert output["formal_result"] is False and output["version_id"] == 13
    result = output["result"]
    assert "public_cases" not in result
    assert result["verdict"] == "wrong_answer" and result["passed"] == 1 and result["total"] == 3
    assert [case["name"] for case in result["custom_cases"]] == ["空列表", "wrong expectation"]
    assert result["custom_cases"][1]["difference"]["actual"] == "3"
    assert meta == (directory / "exercise.json").read_bytes()
    assert json.loads(path.read_text()) == rows
