"""Exercise the CLI against private files and real locks, with services unavailable."""

import fcntl
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import deploy
from tests.test_deploy import private_config  # noqa: F401

PRIVATE = "not-for-workflow-logs"


@pytest.fixture
def controller(private_config, monkeypatch, capsys):  # noqa: F811
    path, config = private_config
    # Keep the proxy socket path short even when pytest uses a long checkout path.
    with tempfile.TemporaryDirectory(prefix="px-status-") as tmp:
        root = Path(tmp).resolve()
        caddy = root / "caddy"
        caddy.write_text("fixture only")
        caddy.chmod(0o700)
        config["proxy"]["caddy"] = str(caddy)
        path.write_text(json.dumps(config))
        state = root / "state"
        host = deploy.Deployment(config, state)
        monkeypatch.setattr(host, "networks", lambda: None)
        monkeypatch.setattr(host.proxy, "prepare", lambda: None)

        def unexpected(*args, **kwargs):
            pytest.fail("Status must not connect to PostgreSQL, Docker, the proxy or the GPU")

        monkeypatch.setattr(deploy, "DeploymentDatabase", unexpected)
        monkeypatch.setattr(deploy, "GPUDeploymentNode", unexpected)
        monkeypatch.setattr(deploy.DeploymentProxy, "probe", unexpected)
        monkeypatch.setattr(deploy.subprocess, "Popen", unexpected)
        monkeypatch.setattr(
            sys, "argv", ["deploy.py", "--config", str(path), "--state", str(state), "status"]
        )

        def query(*, success=True):
            if success:
                deploy.main()
            else:
                with pytest.raises(SystemExit) as failed:
                    deploy.main()
                assert failed.value.code == 1
            out, err = capsys.readouterr()
            for secret in (PRIVATE, config["database"]["owner_password"], str(root)):
                assert secret not in out + err
            if success:
                assert not err
                return json.loads(out)
            assert not out and "deployment.json" in err

        yield SimpleNamespace(
            host=host, query=query, state=state, lock=state / "deployment.lock", journal=host.path
        )


@pytest.fixture
def initialized(controller):
    with controller.host.locked():
        controller.host.init()
    return controller


def test_status_cannot_create_an_installation_or_its_lock(controller):
    controller.query(success=False)
    assert not controller.state.exists()
    controller.state.mkdir(mode=0o700)
    controller.query(success=False)
    assert not list(controller.state.iterdir())
    controller.lock.touch(mode=0o600)
    controller.query(success=False)
    assert list(controller.state.iterdir()) == [controller.lock]


def test_initialized_status_shares_a_read_lock_and_does_not_write(initialized):
    def snapshot():
        return {
            file.name: (file.stat().st_ino, file.stat().st_mtime_ns, file.read_bytes())
            for file in initialized.state.iterdir()
        }

    before = snapshot()
    with initialized.lock.open("rb") as other:
        fcntl.flock(other, fcntl.LOCK_SH | fcntl.LOCK_NB)
        assert initialized.query() == {
            "instance": "example",
            "phase": "initialized",
            "current_generation": None,
            "current_release": None,
            "gpu_attachment": None,
        }
    with initialized.host.locked():
        initialized.query(success=False)
    assert snapshot() == before


@pytest.mark.parametrize("name", ["lock", "journal"])
@pytest.mark.parametrize("problem", ["missing", "symlink", "permissions", "fifo", "linked"])
def test_status_requires_existing_private_files(initialized, name, problem):
    path = getattr(initialized, name)
    saved = path.with_suffix(".saved")
    path.rename(saved)
    if problem == "symlink":
        path.symlink_to(saved)
    elif problem == "permissions":
        saved.rename(path)
        path.chmod(0o644)
    elif problem == "fifo":
        os.mkfifo(path, 0o600)
    elif problem == "linked":
        os.link(saved, path)
    before = sorted(initialized.state.iterdir())
    initialized.query(success=False)
    assert sorted(initialized.state.iterdir()) == before


@pytest.mark.parametrize(
    "phase,current",
    [
        ("prepared", False),
        ("exposing", False),
        ("failed_initial", False),
        ("active", True),
        ("rolled_back", True),
        ("validating", True),
        ("recovering", True),
        ("recovering_current", True),
        ("recovering_previous", True),
        ("needs_recovery", True),
    ],
)
def test_query_returns_only_existing_public_fields(initialized, phase, current):
    generation = {"id": "a" * 12, "release_sha256": "b" * 64, "manifest": PRIVATE}
    state = initialized.host.state | {
        "operation": {"phase": phase, "failure": PRIVATE},
        "current": generation if current else None,
        "gpu_attachment": {"phase": "attached", "binding": PRIVATE},
    }
    deploy.atomic_json(initialized.journal, state)
    assert initialized.query() == {
        "instance": "example",
        "phase": phase,
        "current_generation": generation["id"] if current else None,
        "current_release": generation["release_sha256"] if current else None,
        "gpu_attachment": "attached",
    }


@pytest.mark.parametrize(
    "update",
    [
        {"format": True},
        {"config_digest": PRIVATE},
        {"instance": PRIVATE},
        {"site_id": PRIVATE},
        {"operation": {}},
        {"operation": {"phase": PRIVATE}},
        {"operation": {"phase": "active"}},
        {"current": {"id": "a" * 12, "release_sha256": "b" * 64}},
        {"operation": {"phase": "active"}, "current": {"id": PRIVATE, "release_sha256": "b" * 64}},
        {"operation": {"phase": "active"}, "current": {"id": "a" * 12, "release_sha256": PRIVATE}},
        {"gpu_attachment": {"phase": PRIVATE}},
    ],
)
def test_corrupt_or_unrelated_records_are_not_reported(initialized, update):
    deploy.atomic_json(initialized.journal, initialized.host.state | update)
    before = initialized.journal.read_bytes()
    initialized.query(success=False)
    assert initialized.journal.read_bytes() == before


@pytest.mark.parametrize("name", ["lock", "journal"])
def test_replacement_after_read_discards_the_report(initialized, monkeypatch, name):
    validate = deploy.validate_status

    def replace_after_read(state, instance):
        validate(state, instance)
        path = getattr(initialized, name)
        original = path.with_suffix(".previous")
        path.rename(original)
        path.touch(mode=0o600)
        path.write_bytes(original.read_bytes())

    monkeypatch.setattr(deploy, "validate_status", replace_after_read)
    initialized.query(success=False)
