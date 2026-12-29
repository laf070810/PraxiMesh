import json
import os
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts import compose_upgrade_resources as resources
from scripts import upgrade_compose as upgrade


@pytest.mark.parametrize("change", ["append", "replace", "remove"])
def test_release_pair_preserves_each_published_migration(monkeypatch, tmp_path, change):
    source_path, target_path = tmp_path / "source", tmp_path / "target"
    migration = "core/migrations/0001_initial.py"
    source = {
        "source_id": "a" * 64,
        "judge": {"bundle_sha256": "c" * 64},
        "source_files": {migration: "d" * 64},
    }
    new = {migration: "d" * 64, "core/migrations/0002_new.py": "e" * 64}
    if change == "replace":
        new[migration] = "a" * 64
    if change == "remove":
        del new[migration]
    target = {"source_files": new}
    monkeypatch.setattr(
        upgrade, "verify", lambda path, digest: {source_path: source, target_path: target}[path]
    )
    monkeypatch.setattr(upgrade, "validate_spec", lambda spec: spec)
    saved = {
        "release": str(source_path),
        "release_sha256": "b" * 64,
        "bootstrap": {"source_id": "a" * 64, "release_sha256": "b" * 64, "wasi_sha256": "c" * 64},
    }
    if change == "append":
        assert upgrade.release_pair(saved, target_path, "f" * 64) == (source, target)
    else:
        with pytest.raises(upgrade.UpgradeError, match="source migration"):
            upgrade.release_pair(saved, target_path, "f" * 64)


class Engine:
    def __init__(self, path):
        self.path = Path(path)
        self.identity = (1, 2)

    def verify(self):
        return {"ID": "original-daemon"}


@pytest.fixture
def copy_trial(tmp_path, monkeypatch):
    """Keep the real stage selection, archive publication, lock and command parser."""
    cluster = {
        "database": "px_test_one",
        "site": "test",
        "system_identifier": "1234",
        "container": "restore",
        "users": 2,
        "drafts": 1,
        "submissions": 3,
        "problems": 29,
        "migrations": 1,
    }
    source = upgrade.StageSource(
        bootstrap={"site_id": "test", "instance": "test", "generation": "one", "database": {}},
        web_secret="private",
        directory=tmp_path / "original",
        source_release={"images": {"web": "old"}, "platform": "linux/amd64", "source_id": "old"},
        target_release={"images": {"web": "new"}, "platform": "linux/amd64", "source_id": "new"},
        socket="/original.sock",
        provenance={"source_release": "a" * 64},
        confirm=Mock(),
    )
    reports = {
        role: {
            "database": cluster["database"],
            "migrations": [["core", "0001"]],
            "data_sha256": "d" * 64,
        }
        for role in ("source", "target")
    }
    requests = {}

    def migrate(resources, pg, role, image, request, timeout):
        requests[role] = request.copy()
        return reports[role]

    session = Mock(engine=Engine(source.socket))
    monkeypatch.setattr(upgrade, "stage_source", lambda opts: source)
    monkeypatch.setattr(upgrade, "UpgradeResources", Mock(return_value=session))
    monkeypatch.setattr(upgrade, "imported_images", Mock())
    monkeypatch.setattr(upgrade, "verify_backup", Mock(return_value=cluster))
    monkeypatch.setattr(upgrade, "start_database", Mock(return_value="postgres"))
    monkeypatch.setattr(upgrade, "run_migrations", migrate)
    monkeypatch.setattr(upgrade, "copy_cluster", lambda *args: args[-1].write(b"database-copy"))
    output = tmp_path / "trial"

    def run(*flags):
        origin = ["--state", str(tmp_path / "site")]
        if source.cluster:
            origin = ["--recovery-record", str(tmp_path / "record")]
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "upgrade_compose.py",
                "stage",
                *origin,
                "--backup",
                str(tmp_path / "backup"),
                "--backup-sha256",
                "b" * 64,
                "--release",
                str(tmp_path / "new"),
                "--sha256",
                "c" * 64,
                "--output",
                str(output),
                *flags,
            ],
        )
        return upgrade.main()

    return SimpleNamespace(
        run=run, source=source, reports=reports, requests=requests, output=output, session=session
    )


@pytest.mark.parametrize("record", [True, False])
def test_require_unchanged_data_compares_different_applications(copy_trial, record, capsys):
    trial = copy_trial
    if record:
        trial.source.cluster = "1234"
        trial.source.frozen_data_sha256 = "d" * 64
    assert trial.run("--require-unchanged-data") == 0
    assert trial.requests["source"]["compare_data"] is True
    assert trial.requests["target"]["expected_target_data_sha256"] == "d" * 64
    result = json.loads(capsys.readouterr().out)
    assert result["data_sha256"] == "d" * 64 and result["live_cutover"] is False
    assert result == json.loads((trial.output / "result.json").read_bytes())
    assert (trial.output / "cluster.tar").read_bytes() == b"database-copy"
    trial.source.confirm.assert_called_once()
    trial.session.cleanup.assert_called_once()


@pytest.mark.parametrize(
    "role,digest",
    [("source", None), ("source", "Not a digest"), ("target", 1), ("target", "f" * 64)],
)
def test_invalid_or_changed_data_stops_before_publishing(copy_trial, role, digest, capsys):
    trial = copy_trial
    trial.reports[role]["data_sha256"] = digest
    assert trial.run("--require-unchanged-data") == 1
    assert ("target" in trial.requests) == (role == "target")
    error = capsys.readouterr()
    assert not error.out and "private" not in error.err and str(digest) not in error.err
    assert not any(
        (trial.output / name).exists()
        for name in ("result.json", "candidate.partial.tar", "cluster.tar")
    )
    trial.session.cleanup.assert_called_once()


def test_cross_version_data_migrations_remain_possible_by_default(copy_trial):
    trial = copy_trial
    for report in trial.reports.values():
        report.pop("data_sha256")
    assert trial.run() == 0
    assert "compare_data" not in trial.requests["source"]
    assert "expected_target_data_sha256" not in trial.requests["target"]
    assert "data_sha256" not in json.loads((trial.output / "result.json").read_bytes())


def test_portable_same_release_still_requires_equal_data_by_default(copy_trial):
    trial = copy_trial
    trial.source.cluster = "1234"
    trial.source.provenance["source_release"] = "c" * 64
    trial.reports["target"]["data_sha256"] = "e" * 64
    assert trial.run() == 1
    assert trial.requests["target"]["expected_target_data_sha256"] == "d" * 64
    assert not (trial.output / "cluster.tar").exists()


@pytest.mark.parametrize(
    "change", ["live", "different_application", "no_proof", "other_spec", "migration", None]
)
def test_rotation_uses_only_the_verified_isolated_target(copy_trial, monkeypatch, change):
    trial = copy_trial
    trial.source.cluster = "1234"
    trial.source.provenance["source_release"] = "c" * 64
    options = SimpleNamespace(
        state=trial.output.parent / "live" if change == "live" else None,
        output=trial.output,
        release=trial.source.directory,
        sha256="c" * 64,
        timeout=30,
        backup=trial.output.parent / "cluster.tar",
        backup_sha256="b" * 64,
        restore_credentials={"owner_password": "temporary-test-password"},
    )
    spec = {"database": options.restore_credentials}
    monkeypatch.setattr(upgrade, "replacement_spec", lambda *args: spec)
    monkeypatch.setattr(
        upgrade, "same_frozen_application", lambda *args: change != "different_application"
    )
    expected = upgrade.configuration_digest(spec)
    if change != "no_proof":
        trial.reports["target"]["rotated_configuration_sha256"] = (
            "a" * 64 if change == "other_spec" else expected
        )
    if change == "migration":
        trial.reports["target"]["migrations"] = [["core", "9999"]]
    copied = []

    def copy(engine, pg, config, timeout, stream):
        copied.append(config)
        stream.write(b"database-copy")

    monkeypatch.setattr(upgrade, "copy_cluster", copy)
    if change:
        with pytest.raises(upgrade.UpgradeError):
            upgrade.stage(options)
        assert not copied and not (trial.output / "cluster.tar").exists()
    else:
        result = upgrade.stage(options)
        assert copied == [spec["database"]]
        assert result["rotated_configuration_sha256"] == expected
        assert "restore_credentials" not in trial.requests["source"]
        assert trial.requests["target"]["restore_credentials"] == options.restore_credentials
        assert trial.requests["target"]["expected_target_data_sha256"] == "d" * 64
        for name in ("result.json", "inputs.json"):
            assert b"temporary-test-password" not in (trial.output / name).read_bytes()


def test_copied_operation_or_replaced_lock_cannot_clean_original_objects(tmp_path, monkeypatch):
    monkeypatch.setattr(resources, "LocalEngine", Engine)
    output = tmp_path / "source"
    with resources.locked_directory(output, create=True) as locked:
        original = resources.UpgradeResources(output, locked, "/original.sock")
        with pytest.raises(BlockingIOError), resources.locked_directory(output):
            pytest.fail("operation locks must exclude competing cleanup")
        destination = tmp_path / "copied"
        shutil.copytree(output, destination)
        with resources.locked_directory(destination) as copied:
            with pytest.raises(resources.UpgradeError, match="original directory"):
                resources.UpgradeResources(destination, copied)
        assert original.objects == {}
    (output / "operation.lock").rename(output / "previous.lock")
    os.close(os.open(output / "operation.lock", os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600))
    with resources.locked_directory(output) as changed:
        with pytest.raises(resources.UpgradeError, match="original directory"):
            resources.UpgradeResources(output, changed)


@pytest.mark.parametrize(
    "condition", ["create-unconfirmed", "replacement", "orphaned-volume", "foreign-reference"]
)
def test_cleanup_does_not_modify_an_unconfirmed_recovery_resource(tmp_path, monkeypatch, condition):
    monkeypatch.setattr(resources, "LocalEngine", Engine)
    name = "px-pg-restore-" + "a" * 32
    identifier, other, volume = "b" * 64, "c" * 64, "d" * 64
    commands = []

    def run(*args):
        commands.append(args)
        assert args[0] in {"ps", "volume"}
        last = args[-1]
        output = b""
        if last.startswith("name=^/") and condition != "orphaned-volume":
            output = (other if condition == "replacement" else identifier).encode()
        if last == "id=" + identifier and condition in {"replacement", "foreign-reference"}:
            output = identifier.encode()
        if args[:2] == ("volume", "ls"):
            output = volume.encode()
        if last == "volume=" + volume:
            output = (identifier + "\n" + other).encode()
        return SimpleNamespace(stdout=output)

    with resources.locked_directory(tmp_path / "op", create=True) as locked:
        stage = resources.UpgradeResources(tmp_path / "op", locked, "/original.sock")
        stage.engine.run = run
        stage.observe_restore(name, None, None)
        if condition != "create-unconfirmed":
            stage.observe_restore(name, identifier, volume)
        monkeypatch.setattr(
            resources,
            "recovery_volume",
            lambda *a: (volume, {"Running": False, "Status": "exited"}),
        )
        with pytest.raises(resources.UpgradeError):
            stage.cleanup()
        assert all("rm" not in c and "stop" not in c for c in commands)
        assert json.loads(stage.path.read_text())["objects"] == stage.objects
