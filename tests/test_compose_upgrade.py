import json
import os
import shutil
from pathlib import Path
from types import SimpleNamespace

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
