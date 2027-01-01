"""CI annotations expose committed test identities, not runtime report payloads."""

import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from unittest.mock import Mock

import pytest

from scripts import ci_diagnostics


def test_compose_start_diagnostic_exposes_only_a_known_location_or_fixed_reason():
    from scripts.compose_acceptance import compose_start_annotation

    private = "private-build-detail"
    for name, expected in (
        ("Dockerfile", "Dockerfile"),
        ("tutor.Dockerfile", "deploy/tutor.Dockerfile"),
    ):
        output = f"{name}:2\n\n--------------------\n2 | >>> RUN {private}\n"
        assert compose_start_annotation(output) == (
            f"::error file={expected},line=2,title=Compose image build::"
            "BuildKit reported a failure at this instruction."
        )
    for marker in ("subdir/Dockerfile:2", "Dockerfile:9999", "#6 Dockerfile:2"):
        assert compose_start_annotation(f"{marker}\n--------------------\n{private}") is None
    for output, reason in (
        ("port is already allocated", "The published host port was already allocated."),
        ("address already in use", "A requested address was already in use."),
        ("is unhealthy", "A required Compose service reported unhealthy."),
        ("failed to solve", "BuildKit failed before the services became ready."),
    ):
        assert (
            compose_start_annotation(f"{private} {output}")
            == f"::error title=Compose startup::{reason}"
        )


def git(root, *arguments):
    return subprocess.check_output(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "user.name=Acceptance fixture",
            "-c",
            "user.email=fixture@example.test",
            *arguments,
        ],
        stderr=subprocess.DEVNULL,
        text=True,
    ).strip()


def test_https_browser_failure_exposes_only_the_committed_module(repository):
    root, _ = repository
    browser = root / "tests/browser_example.py"
    browser.write_text("# Public browser check\n# A later assertion\n")
    git(root, "add", "--", "tests/browser_example.py")
    git(root, "commit", "-qm", "Browser fixture")
    revision = git(root, "rev-parse", "HEAD")
    error = subprocess.CalledProcessError(
        1, [sys.executable, str(browser), "private-token"], stderr=b"private configuration"
    )
    assert ci_diagnostics.https_failure_locations(error, root, revision) == [
        ("tests/browser_example.py", 1)
    ]
    marker = root / "test-results/child-line"
    marker.write_bytes(b"2\n")
    ci_diagnostics.attach_browser_failure_line(error, marker)
    assert ci_diagnostics.https_failure_locations(error, root, revision) == [
        ("tests/browser_example.py", 2)
    ]
    marker.write_bytes(b"999999\n")
    ci_diagnostics.attach_browser_failure_line(error, marker)
    assert ci_diagnostics.https_failure_locations(error, root, revision) == [
        ("tests/browser_example.py", 1)
    ]
    browser.write_text("# Changed local file\n")
    assert ci_diagnostics.https_failure_locations(error, root, revision) == []


def test_child_failure_file_only_records_the_real_assertion_line(tmp_path, monkeypatch):
    marker = tmp_path / "browser.line"
    monkeypatch.setenv("PRAXIMESH_BROWSER_FAILURE_LINE", str(marker))

    def fail():
        raise RuntimeError("private output")

    with pytest.raises(RuntimeError, match="private output"):
        ci_diagnostics.run_browser_check(fail)
    assert marker.read_text() == f"{fail.__code__.co_firstlineno + 1}\n"
    marker.write_bytes(b"existing file")
    with pytest.raises(RuntimeError, match="private output"):
        ci_diagnostics.run_browser_check(fail)
    assert marker.read_bytes() == b"existing file"


@pytest.mark.parametrize(
    "caller_name, helper_name",
    [
        ("browser_gpu_results", "browser_cuda_editor"),
        ("browser_editor", "browser_workspace"),
        ("browser_discovery", "browser_fit"),
    ],
)
def test_browser_actions_failure_reports_only_verified_call_and_helper(
    repository, monkeypatch, capsys, caller_name, helper_name
):
    root, _ = repository
    caller = root / f"tests/{caller_name}.py"
    helper = root / f"tests/{helper_name}.py"
    caller.write_text("def main():\n    check_editor()\n")
    helper.write_text("def check_editor():\n    assert False\n")
    git(root, "add", "--", "tests")
    git(root, "commit", "-qm", "Browser diagnostic fixture")
    revision = git(root, "rev-parse", "HEAD")
    monkeypatch.setattr(ci_diagnostics, "ROOT", root)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_SHA", revision)
    monkeypatch.delenv("PRAXIMESH_BROWSER_FAILURE_LINE", raising=False)

    def check_editor():
        raise AssertionError("private browser state\n::error::injected")

    def main():
        check_editor()

    # Give the traceback known file locations without loading code from the checkout.
    check_editor.__code__ = check_editor.__code__.replace(co_filename=str(helper), co_firstlineno=1)
    main.__code__ = main.__code__.replace(co_filename=str(caller), co_firstlineno=1)

    def check_failure():
        with pytest.raises(AssertionError, match="private browser state"):
            ci_diagnostics.run_browser_check(main)
        return capsys.readouterr().out.splitlines()

    expected = [
        f"::error file=tests/{name}.py,line=2,title=Browser acceptance::"
        "The browser check failed at this line."
        for name in (caller_name, helper_name)
    ]
    assert check_failure() == expected
    helper.write_text("private worktree changes\n")
    assert check_failure() == expected[:1]
    monkeypatch.setenv("GITHUB_SHA", "bad revision")
    assert check_failure() == []
    monkeypatch.setenv("GITHUB_SHA", revision)
    monkeypatch.delenv("GITHUB_ACTIONS")
    assert check_failure() == []


@pytest.mark.parametrize("contents", [None, b"0\n", b"2\nprivate", b"9999999\n"])
def test_incomplete_child_location_keeps_the_original_failure(tmp_path, contents):
    marker = tmp_path / "child-line"
    if contents is not None:
        marker.write_bytes(contents)
    error = subprocess.CalledProcessError(1, ["browser"])
    ci_diagnostics.attach_browser_failure_line(error, marker)
    assert not hasattr(error, "browser_check_line")


@pytest.mark.parametrize("script", ["browser_numpy", "browser_smoke"])
def test_https_journey_uses_a_private_marker_per_script(monkeypatch, tmp_path, script):
    from scripts import production_acceptance

    def fail(*cmd, env, timeout):
        assert env["PRAXIMESH_BROWSER_FAILURE_LINE"] == str(tmp_path / f"{script}.line")
        (tmp_path / f"{script}.line").write_text("17\n")
        raise subprocess.CalledProcessError(9, cmd, stderr=b"private data")

    monkeypatch.setattr(production_acceptance, "run", fail)
    with pytest.raises(subprocess.CalledProcessError) as failure:
        production_acceptance.browser_journey(f"tests/{script}.py", tmp_path, env={})
    assert failure.value.returncode == 9 and failure.value.browser_check_line == 17


def test_discovery_script_identifies_the_failed_operation_without_exposing_output(tmp_path):
    pytest.importorskip("playwright.sync_api")
    script = ci_diagnostics.ROOT / "tests/browser_discovery.py"
    # Force a specific failure before starting Chromium or contacting a site.
    private = tmp_path / "private-test-name"
    private.write_bytes(b"occupied")
    marker = tmp_path / "location"
    result = subprocess.run(
        [sys.executable, str(script)],
        cwd=tmp_path,
        env=dict(
            os.environ,
            BROWSER_ARTIFACTS=str(private),
            PRAXIMESH_BROWSER_FAILURE_LINE=str(marker),
        ),
        capture_output=True,
        timeout=15,
    )
    assert result.returncode == 1 and b"FileExistsError" in result.stderr
    line = script.read_text().splitlines().index("    artifacts.mkdir(parents=True, exist_ok=True)")
    assert marker.read_bytes() == f"{line + 1}\n".encode("ascii")
    assert private.read_bytes() == b"occupied"


def test_https_smoke_script_reports_its_own_location_without_response_text(tmp_path, monkeypatch):
    pytest.importorskip("playwright.sync_api")
    from scripts import production_acceptance

    # Fail before launching a browser. Use a separate output directory for the
    # expected command failure, as production acceptance does for each site.
    script = ci_diagnostics.ROOT / "tests/browser_smoke.py"
    monkeypatch.setattr(production_acceptance, "ROOT", tmp_path)
    inherited = tmp_path / "inherited"
    env = dict(
        os.environ,
        BROWSER_ARTIFACTS=str(tmp_path),
        BROWSER_URL="http://127.0.0.1:1",
        BROWSER_TEST_SPKI="invalid-pin",
        PRAXIMESH_BROWSER_FAILURE_LINE=str(inherited),
    )
    with pytest.raises(subprocess.CalledProcessError) as failure:
        production_acceptance.browser_journey(str(script), tmp_path, env=env)
    assert failure.value.returncode == 1
    line = failure.value.browser_check_line
    assert "pins are permitted only for loopback HTTPS" in script.read_text().splitlines()[line - 1]
    assert (tmp_path / "browser_smoke.line").read_text() == f"{line}\n"
    assert not inherited.exists()


def test_local_browser_runner_reports_failed_module_without_command_arguments(
    repository, monkeypatch, capsys
):
    root, _ = repository
    runner = root / "scripts/browser_acceptance.py"
    runner.parent.mkdir(exist_ok=True)
    runner.write_text("def main():\n    run_browser()\n")
    script = root / "tests/browser_editor.py"
    script.write_text("# Browser entry point\n")
    git(root, "add", "--", "scripts", "tests")
    git(root, "commit", "-qm", "Local browser fixture")
    monkeypatch.setattr(ci_diagnostics, "ROOT", root)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_SHA", git(root, "rev-parse", "HEAD"))
    monkeypatch.delenv("PRAXIMESH_BROWSER_FAILURE_LINE", raising=False)
    failure = subprocess.CalledProcessError(1, [sys.executable, str(script), "private-argument"])

    def main():
        raise failure

    main.__code__ = main.__code__.replace(co_filename=str(runner), co_firstlineno=1)
    with pytest.raises(subprocess.CalledProcessError) as original:
        ci_diagnostics.run_browser_check(main)
    assert original.value is failure
    output = capsys.readouterr().out
    assert "file=scripts/browser_acceptance.py,line=2" in output
    assert "file=tests/browser_editor.py,line=1" in output
    assert "private-argument" not in output


def test_https_assertion_maps_to_the_in_process_check(monkeypatch):
    from scripts import production_acceptance

    root = ci_diagnostics.ROOT
    monkeypatch.setattr(
        ci_diagnostics,
        "committed_source",
        lambda root, revision, filename: (root / filename).read_bytes(),
    )
    client = Mock()
    client.request.return_value = 503, {}, b"private body"
    with pytest.raises(AssertionError) as observed:
        production_acceptance.check_practice_readiness(client, ready=True)
    locations = ci_diagnostics.https_failure_locations(observed.value, root, "a" * 40)
    assert len(locations) == 1
    filename, line = locations[0]
    assert filename == "scripts/production_acceptance.py"
    assert "assert status == 200" in (root / filename).read_text().splitlines()[line - 1]


def test_https_latency_location_requires_the_same_committed_helper(monkeypatch):
    from scripts import production_acceptance

    root = ci_diagnostics.ROOT
    source = (root / "scripts/latency.py").read_bytes()
    monkeypatch.setattr(ci_diagnostics, "committed_source", lambda *args: source)
    with pytest.raises(IndexError) as observed:
        production_acceptance.percentiles([])
    (where,) = ci_diagnostics.https_failure_locations(observed.value, root, "a" * 40)
    filename, line = where
    assert filename == "scripts/latency.py"
    assert "ordered[" in (root / filename).read_text().splitlines()[line - 1]
    source = b"# uncommitted helper\n" + source
    assert ci_diagnostics.https_failure_locations(observed.value, root, "a" * 40) == []


@pytest.mark.parametrize(
    "status,media,body,kind",
    [
        (500, "text/html; charset=utf-8", b"<html>private payload</html>", "HTML"),
        (502, "application/private", b"private details", "other"),
        (503, "text/plain", b"", "empty"),
    ],
)
def test_https_unreadable_submission_reports_only_safe_response_metadata(status, media, body, kind):
    from scripts.production_acceptance import Client, SubmissionResponseError

    client = Client.__new__(Client)
    client.version = "1"
    client.request = lambda *args: (status, {"Content-Type": media}, body)
    with pytest.raises(SubmissionResponseError) as failed:
        client.submit("private synthetic source")
    assert (
        str(status) in failed.value.public_description and kind in failed.value.public_description
    )
    assert "private" not in failed.value.public_description


def test_https_valid_worker_outage_response_is_preserved():
    from scripts.production_acceptance import Client

    client = Client.__new__(Client)
    client.version = "1"
    client.request = lambda *args: (
        503,
        {"Content-Type": "application/json"},
        b'{"error":"offline"}',
    )
    assert client.submit("synthetic source") == (503, {"error": "offline"})


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / "repository"
    root.mkdir()
    (root / "tests").mkdir()
    (root / "test-results").mkdir()
    (root / "tests/test_public.py").write_text(
        "# This committed source is parsed, never imported.\n"
        "raise RuntimeError('source must never execute')\n\n"
        "def test_public():\n    pass\n\n"
        "class TestGroup:\n    def test_member(self):\n        pass\n"
    )
    git(root, "init", "--quiet")
    git(root, "add", "--", "tests/test_public.py")
    git(root, "commit", "--quiet", "-m", "Public fixture")
    return root, git(root, "rev-parse", "HEAD")


def report(root, cases):
    suite = ET.Element("testsuite", tests=str(len(cases)))
    for name, classname, outcome in cases:
        case = ET.SubElement(suite, "testcase", name=name, classname=classname)
        if outcome:
            ET.SubElement(
                case, outcome, message="PRIVATE_EXCEPTION_VALUE"
            ).text = "PRIVATE_TRACEBACK"
        ET.SubElement(case, "system-out").text = "PRIVATE_OUTPUT"
    path = root / "test-results/pytest.xml"
    ET.ElementTree(suite).write(path)
    return path


def test_failure_locations_come_from_the_commit_and_strip_parameter_values(repository, capsys):
    root, revision = repository
    path = report(
        root,
        [
            ("test_public[PRIVATE_PARAMETER]", "tests.test_public", "failure"),
            ("test_member[OTHER_SECRET]", "tests.test_public.TestGroup", "error"),
        ],
    )
    assert ci_diagnostics.report_failures(path, root, revision) == 1
    output = capsys.readouterr().out
    assert "file=tests/test_public.py,line=4" in output and "test_public failed" in output
    assert "file=tests/test_public.py,line=8" in output and "test_member failed" in output
    assert "PRIVATE" not in output and "OTHER_SECRET" not in output


def test_worktree_and_new_head_cannot_supply_private_case_names(repository, capsys):
    root, revision = repository
    (root / "tests/test_public.py").write_text("def test_PRIVATE_DYNAMIC_NAME():\n    pass\n")
    git(root, "add", "--", "tests/test_public.py")
    git(root, "commit", "--quiet", "-m", "Changed fixture")
    path = report(root, [("test_PRIVATE_DYNAMIC_NAME", "tests.test_public", "failure")])
    assert ci_diagnostics.report_failures(path, root, revision) == 1
    output = capsys.readouterr().out
    assert "file=tests/test_public.py,line=1" in output
    assert "PRIVATE" not in output and "committed module failed" in output


def test_git_replacement_cannot_supply_private_case_names(repository, capsys):
    root, revision = repository
    (root / "tests/test_public.py").write_text("def test_PRIVATE_REPLACEMENT():\n    pass\n")
    git(root, "add", "--", "tests/test_public.py")
    git(root, "commit", "--quiet", "-m", "Replacement fixture")
    git(root, "replace", revision, git(root, "rev-parse", "HEAD"))
    path = report(root, [("test_PRIVATE_REPLACEMENT", "tests.test_public", "failure")])
    assert ci_diagnostics.report_failures(path, root, revision) == 1
    output = capsys.readouterr().out
    assert "file=tests/test_public.py,line=1" in output
    assert "PRIVATE" not in output and "committed module failed" in output


@pytest.mark.parametrize(
    "name,classname",
    [
        ("test_public[SECRET%0A::warning::injected]", "tests.test_public"),
        ("PRIVATE_NAME", "tests.missing_PRIVATE_MODULE"),
        ("PRIVATE_NAME", "../../PRIVATE_PATH"),
        ("PRIVATE_NAME", "tests.test_public%0A::warning::PRIVATE"),
    ],
)
def test_report_metadata_cannot_inject_commands_or_private_values(
    repository, capsys, name, classname
):
    root, revision = repository
    path = report(root, [(name, classname, "failure")])
    assert ci_diagnostics.report_failures(path, root, revision) == 1
    output = capsys.readouterr().out
    assert "PRIVATE" not in output and "SECRET" not in output and "::warning" not in output


def test_passes_and_skips_do_not_publish_report_contents(repository, capsys):
    root, revision = repository
    path = report(
        root,
        [
            ("test_public[PRIVATE_PARAMETER]", "tests.test_public", None),
            ("test_public[PRIVATE_PARAMETER]", "tests.test_public", "skipped"),
        ],
    )
    assert ci_diagnostics.report_failures(path, root, revision) == 0
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    "change",
    [
        "missing",
        "outside",
        "symlink",
        "oversized",
        "entity",
        "encoded-entity",
        "invalid",
        "revision",
    ],
)
def test_invalid_reports_fail_without_printing_their_contents(
    repository, capsys, monkeypatch, change
):
    root, revision = repository
    path = report(root, [("test_public", "tests.test_public", "failure")])
    if change == "missing":
        path.unlink()
    elif change == "outside":
        target = root / "PRIVATE.xml"
        path.rename(target)
        path = target
    elif change == "symlink":
        target = root / "PRIVATE.xml"
        path.rename(target)
        path.symlink_to(target)
    elif change == "oversized":
        monkeypatch.setattr(ci_diagnostics, "MAX_REPORT_BYTES", 4)
    elif change == "entity":
        path.write_text('<!DOCTYPE testsuite [<!ENTITY secret "PRIVATE">]><testsuite/>')
    elif change == "encoded-entity":
        path.write_bytes(
            '<!DOCTYPE testsuite [<!ENTITY secret "PRIVATE">]><testsuite/>'.encode("utf-16")
        )
    elif change == "invalid":
        path.write_text("PRIVATE_INVALID_XML")
    else:
        revision = "PRIVATE_REVISION"
    assert ci_diagnostics.report_failures(path, root, revision) == 2
    assert "PRIVATE" not in capsys.readouterr().out


def test_parameter_failures_are_deduplicated(repository, capsys):
    root, revision = repository
    path = report(
        root, [(f"test_public[secret-{i}]", "tests.test_public", "failure") for i in range(30)]
    )
    assert ci_diagnostics.report_failures(path, root, revision) == 1
    assert capsys.readouterr().out.count("::error") == 1
