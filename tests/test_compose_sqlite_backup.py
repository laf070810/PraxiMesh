"""SQLite backup checks that need a journal or a deliberately incomplete transfer."""

import hashlib
import io
import json
import os
import sqlite3
import tarfile
from contextlib import nullcontext

import pytest

from scripts import compose_sqlite_backup as backup


def database(path):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE core_queuelock (id INTEGER PRIMARY KEY, pause_token TEXT)")
    db.execute("INSERT INTO core_queuelock VALUES (1, 'paused')")
    db.execute("CREATE TABLE core_submission (status TEXT)")
    db.commit()
    return db


def test_validation_reads_committed_wal_without_changing_the_snapshot(tmp_path):
    path = tmp_path / backup.DATABASE
    db = database(path)
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA wal_autocheckpoint=0")
        # Both the admission state and a historical result exist only in the WAL.
        db.execute("UPDATE core_queuelock SET pause_token='restored-token'")
        db.execute("INSERT INTO core_submission VALUES ('finished')")
        db.commit()
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w") as tar:
            tar.add(tmp_path, arcname=".")
        before = archive.getvalue()
        copy = tmp_path / "validation"
        copy.mkdir()
        archive.seek(0)
        backup.inventory(archive, database_dir=copy)
        backup.check_database(copy / backup.DATABASE)
        with sqlite3.connect(copy / backup.DATABASE) as received:
            assert received.execute("SELECT pause_token FROM core_queuelock").fetchone() == (
                "restored-token",
            )
            assert received.execute("SELECT status FROM core_submission").fetchall() == [
                ("finished",)
            ]
        assert archive.getvalue() == before
        assert db.execute("SELECT status FROM core_submission").fetchall() == [("finished",)]
    finally:
        db.close()


@pytest.mark.parametrize(
    "token,status", [(None, "finished"), ("paused", "queued"), ("paused", "running")]
)
def test_backup_requires_a_persistently_drained_queue(tmp_path, token, status):
    path = tmp_path / backup.DATABASE
    db = database(path)
    with db:
        db.execute("UPDATE core_queuelock SET pause_token=?", (token,))
        db.execute("INSERT INTO core_submission VALUES (?)", (status,))
    db.close()
    with pytest.raises(backup.BackupError, match="Drain evaluation"):
        backup.check_database(path)


def volume(name, content):
    result = io.BytesIO()
    with tarfile.open(fileobj=result, mode="w") as archive:
        root = tarfile.TarInfo(".")
        root.type = tarfile.DIRTYPE
        root.mode = 0o700
        root.uid = root.gid = 65532
        archive.addfile(root)
        item = tarfile.TarInfo("./" + name)
        item.uid = item.gid = 65532
        item.mode = 0o600
        item.size = len(content)
        archive.addfile(item, io.BytesIO(content))
    return result.getvalue()


@pytest.mark.parametrize("content", [b"", b"a" * 49, b"a" * 65 + b"\n", b"\xff" * 64])
def test_unusable_key_requires_the_original_explicit_configuration(content):
    entries = backup.inventory(io.BytesIO(volume(backup.KEY, content)))
    with pytest.raises(backup.BackupError, match=backup.KEY):
        backup.stored_signing_key(entries, None)
    assert backup.stored_signing_key(entries, "configured") is None


def test_both_archives_checked_before_copying_either(tmp_path, monkeypatch):
    ai = volume(backup.KEY, b"X" * 80)
    stored = hashlib.sha256(b"A" * 80).hexdigest()
    for name, data in (("ai-credentials", ai), ("app-data", b"damaged content")):
        file = tmp_path / (name + ".tar")
        file.write_bytes(data)
        file.chmod(0o600)
    manifest = {
        "services": {role: {"image": "sha256:" + "b" * 64} for role in ("web", "worker", "tutor")},
        "x-praximesh-sqlite-backup": {
            "format": 1,
            "signing_key": stored,
            "stored_key": stored,
            "archives": {"ai-credentials": hashlib.sha256(ai).hexdigest(), "app-data": "f" * 64},
        },
    }
    file = tmp_path / "backup.json"
    file.write_text(json.dumps(manifest))
    file.chmod(0o600)
    state = (
        {"web": backup.Container("a" * 64, "sha256:" + "b" * 64, "", "")},
        {"/data": "test-data", "/ai": "test-ai"},
        None,
    )
    monkeypatch.setattr(backup, "project_state", lambda *args, **kwargs: state)
    monkeypatch.setattr(backup, "reserve_target", lambda *args: nullcontext())
    monkeypatch.setattr(backup, "read_volume", lambda *args, **kwargs: {})
    monkeypatch.setattr(
        backup, "docker", lambda *a, **kw: pytest.fail("Unexpected write to target")
    )
    with pytest.raises(backup.BackupError, match="archive digest mismatch: app-data"):
        backup.restore("test", tmp_path, hashlib.sha256(file.read_bytes()).hexdigest())


def test_created_backup_files_are_private_independent_of_umask(tmp_path):
    prior = os.umask(0)
    try:
        with backup.new_file(tmp_path / "backup.json") as f:
            f.write(b"test")
        assert (tmp_path / "backup.json").stat().st_mode & 0o777 == 0o600
        with pytest.raises(FileExistsError):
            backup.new_file(tmp_path / "backup.json")
    finally:
        os.umask(prior)
