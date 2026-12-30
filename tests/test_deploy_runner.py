"""Deployment dispatch checks. These tests never access the installed production site."""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from scripts import deploy, deploy_runner
from scripts.deploy_acceptance import ROOT, InstalledRunner, parse_options
from tests.test_deploy import private_config  # noqa: F401

DIGEST = "1b" * 32
BASE = {
    "DEPLOY_EVENT": "workflow_dispatch",
    "DEPLOY_DEFAULT_BRANCH": "main",
    "DEPLOY_REF": "refs/heads/main",
    "DEPLOY_ENABLED": "true",
    "DEPLOY_ACTION": "status",
    "RELEASE_SHA256": "",
    "INITIAL_CONTENT": "false",
}


def test_workflow_passes_inputs_as_data_to_only_the_installed_launcher():
    # Check the fixed step and its input mapping without executing YAML on a runner.
    lines = (ROOT / ".github/workflows/deploy.yml").read_text().splitlines()
    assert "  workflow_dispatch:" in lines
    assert "permissions: {}" in lines
    assert "    environment: production" in lines
    assert "    runs-on: [self-hosted, linux, x64, praximesh-deploy]" in lines
    assert (
        "    if: github.ref == format('refs/heads/{0}', github.event.repository.default_branch) && vars.PRAXIMESH_DEPLOY_ENABLED == 'true'"
        in lines
    )
    assert not any("uses:" in line for line in lines)
    assert [line.strip() for line in lines if "run:" in line] == [
        "run: /srv/praximesh/controller/.venv/bin/python -IB /srv/praximesh/controller/scripts/deploy_runner.py"
    ]
    start = lines.index("        env:") + 1
    assert lines[start : lines.index("        shell: bash")] == [
        "          DEPLOY_EVENT: ${{ github.event_name }}",
        "          DEPLOY_REF: ${{ github.ref }}",
        "          DEPLOY_DEFAULT_BRANCH: ${{ github.event.repository.default_branch }}",
        "          DEPLOY_ENABLED: ${{ vars.PRAXIMESH_DEPLOY_ENABLED }}",
        "          DEPLOY_ACTION: ${{ inputs.action }}",
        "          RELEASE_SHA256: ${{ inputs.release_sha256 }}",
        "          INITIAL_CONTENT: ${{ toJSON(inputs.initial_content) }}",
    ]


@pytest.mark.parametrize(
    "change",
    [
        {"DEPLOY_EVENT": "push"},
        {"DEPLOY_EVENT": "pull_request"},
        {"DEPLOY_REF": "refs/tags/main"},
        {"DEPLOY_REF": "refs/heads/Main"},
        {"DEPLOY_REF": "refs/heads/main/next"},
        {"DEPLOY_DEFAULT_BRANCH": "", "DEPLOY_REF": "refs/heads/"},
        {"DEPLOY_ENABLED": "True"},
        {"DEPLOY_ENABLED": "false"},
        {"DEPLOY_ENABLED": "true "},
        {"DEPLOY_ACTION": "init"},
        {"DEPLOY_ACTION": "serve-proxy"},
        {"DEPLOY_ACTION": "recover", "INITIAL_CONTENT": "true"},
        {"DEPLOY_ACTION": "recover", "RELEASE_SHA256": DIGEST},
        {"INITIAL_CONTENT": "true"},
        {"RELEASE_SHA256": DIGEST},
        {"DEPLOY_ACTION": "apply", "RELEASE_SHA256": DIGEST, "INITIAL_CONTENT": "1"},
        {"DEPLOY_ACTION": "apply"},
        {"DEPLOY_ACTION": "apply", "RELEASE_SHA256": DIGEST.upper()},
        {"DEPLOY_ACTION": "apply", "RELEASE_SHA256": DIGEST + "\n"},
        {"DEPLOY_ACTION": "apply", "RELEASE_SHA256": "../" + DIGEST},
    ],
)
def test_reject_ambiguous_dispatch_inputs(tmp_path, change):
    with pytest.raises(SystemExit):
        deploy_runner.operation(tmp_path, BASE | change)


@pytest.mark.parametrize("name", sorted(BASE.keys() - {"RELEASE_SHA256"}))
def test_missing_dispatch_context_is_rejected(tmp_path, name):
    inputs = BASE.copy()
    del inputs[name]
    with pytest.raises(SystemExit):
        deploy_runner.operation(tmp_path, inputs)


@pytest.mark.parametrize(
    "action,initial",
    [("status", False), ("recover", False), ("apply", True), ("apply", False)],
)
def test_installed_launcher_hands_off_to_the_sibling_controller(tmp_path, action, initial):
    scripts = tmp_path / "controller/scripts"
    scripts.mkdir(parents=True)
    entry = scripts / "deploy_runner.py"
    shutil.copyfile(ROOT / "scripts/deploy_runner.py", entry)
    # The stand-in only reports invocation details and a distinctive exit code.
    (scripts / "deploy.py").write_text(
        "import os, sys, json\n"
        "print(json.dumps([sys.argv[1:],os.getcwd(),sys.flags.isolated,sys.dont_write_bytecode]))\n"
        "raise SystemExit(23)\n"
    )
    cwd = tmp_path / "workspace"
    cwd.mkdir()
    (cwd / "deploy.py").write_text("raise AssertionError()")
    inputs = {
        **BASE,
        "DEPLOY_DEFAULT_BRANCH": "release/stable",
        "DEPLOY_REF": "refs/heads/release/stable",
        "DEPLOY_ACTION": action,
        "RELEASE_SHA256": DIGEST if action == "apply" else "",
        "INITIAL_CONTENT": "true" if initial else "false",
        "PYTHONPATH": str(cwd),
        "GITHUB_WORKSPACE": str(cwd),
        "DEPLOY_ROOT": str(cwd),
    }
    command = [sys.executable, "-IB", str(entry)]

    def invoke(*arguments, **updates):
        return subprocess.run(
            [*command, *arguments],
            cwd=cwd,
            env=inputs | updates,
            capture_output=True,
            timeout=10,
        )

    result = invoke()
    assert result.returncode == 23 and not result.stderr
    argv, current, isolated, no_bytecode = json.loads(result.stdout)
    assert current == str(scripts.parent) and isolated and no_bytecode
    expected = [
        "--config",
        str(tmp_path / "config.json"),
        "--state",
        str(tmp_path / "state"),
        action,
    ]
    if action == "apply":
        expected += ["--release", str(tmp_path / "releases" / DIGEST), "--sha256", DIGEST]
        if initial:
            expected.append("--initial-content")
    assert argv == expected
    for invalid in (
        invoke("--state", str(cwd)),
        invoke(DEPLOY_REF="refs/heads/Release/stable"),
        invoke(RELEASE_SHA256="private-input"),
    ):
        assert invalid.returncode == 1 and not invalid.stdout
        assert b"private-input" not in invalid.stderr


def test_rehearsal_runner_reads_the_real_status_without_mutating_it(private_config, monkeypatch):  # noqa: F811
    _, config = private_config
    with tempfile.TemporaryDirectory(prefix="px-runner-") as directory:
        root = Path(directory)
        caddy = root / "caddy"
        caddy.write_text("fixture only")
        caddy.chmod(0o700)
        config["proxy"]["caddy"] = str(caddy)
        path = root / "config.json"
        path.write_text(json.dumps(config))
        path.chmod(0o600)
        options = parse_options(
            [
                "--release",
                str(root / "fixture"),
                "--manifest-sha256",
                DIGEST,
                "--caddy",
                str(caddy),
            ]
        )
        runner = InstalledRunner(root, options)
        failed = runner.status()
        state = root / "state"
        assert failed.returncode == 1 and not failed.stdout and not state.exists()
        controller = deploy.Deployment(config, state)
        monkeypatch.setattr(controller, "networks", lambda: None)
        monkeypatch.setattr(controller.proxy, "prepare", lambda: None)
        with controller.locked():
            controller.init()
            assert runner.status().returncode == 1
        original = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in state.iterdir()}
        result = runner.status()
        assert result.returncode == 0 and not result.stderr
        assert json.loads(result.stdout) == {
            "instance": "example",
            "phase": "initialized",
            "current_generation": None,
            "current_release": None,
            "gpu_attachment": None,
        }
        assert original == {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in state.iterdir()}
        assert (
            str(root).encode() not in result.stdout
            and config["database"]["owner_password"].encode() not in result.stdout
        )
        assert runner.inputs("status") == BASE
        with pytest.raises(ValueError):
            runner.inputs("apply", "--release", str(root), "--sha256", DIGEST)
        with pytest.raises(ValueError):
            runner.inputs("recover", "--initial-content")
