"""Select private input checks from the archived Web and the actual worker profile."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts import release_acceptance as acceptance


def test_older_archive_never_runs_custom_tests(monkeypatch, tmp_path):
    owner = Mock()
    monkeypatch.setattr(
        acceptance.subprocess, "run", lambda *a, **k: pytest.fail("Unexpected journey")
    )
    assert (
        acceptance.check_custom_cases(
            {"templates/run_feedback.html": "a" * 64},
            numpy=True,
            owner_run=owner,
            environment={},
            artifacts=tmp_path,
        )
        is None
    )
    owner.assert_not_called()


@pytest.mark.parametrize("numpy", [True, False])
@pytest.mark.parametrize("problem", ["", "count", "cleanup", "profile", "exit"])
def test_verified_profile_controls_workload_and_rejects_incomplete_evidence(
    tmp_path, monkeypatch, numpy, problem
):
    report = {
        "account_deleted": True,
        "numpy": numpy,
        "jobs": {"custom": 6 if numpy else 5, "run": 1, "submit": 1},
    }
    if problem == "count":
        report["jobs"]["custom"] -= 1
    elif problem == "cleanup":
        report["account_deleted"] = False
    elif problem == "profile":
        report["numpy"] = not numpy
    owner = Mock()

    def child(argv, **options):
        assert argv[1] == "tests/browser_custom_cases.py"
        assert ("--without-numpy" in argv) is (not numpy)
        assert options["env"]["BROWSER_ARTIFACTS"] == str(tmp_path.resolve())
        assert options["env"]["BROWSER_URL"] == "http://127.0.0.1:8001"
        assert options["check"] and options["timeout"] > 0
        assert owner.call_count == 1
        if problem == "exit":
            raise acceptance.subprocess.CalledProcessError(1, argv)
        return SimpleNamespace(stdout=json.dumps(report).encode())

    monkeypatch.setattr(acceptance.subprocess, "run", child)

    def invoke():
        return acceptance.check_custom_cases(
            {"templates/self_test.html": "b" * 64},
            numpy=numpy,
            owner_run=owner,
            environment={"BROWSER_URL": "http://127.0.0.1:8001"},
            artifacts=tmp_path,
        )

    if problem:
        with pytest.raises(
            acceptance.subprocess.CalledProcessError if problem == "exit" else RuntimeError
        ):
            invoke()
    else:
        assert invoke() == report
