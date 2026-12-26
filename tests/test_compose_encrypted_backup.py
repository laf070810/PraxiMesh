"""Use real GnuPG and files. Only the site's database and Docker are fixtures."""

import io
import json
import os
import shutil
import stat
import tarfile
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from scripts import compose_encrypted_backup as backups
from scripts.compose_backup_archive import BackupError, read_snapshot, write_snapshot
from scripts.compose_recovery_record import write_record
from scripts.compose_upgrade_resources import locked_directory
from scripts.prepare_compose import make_installation
from scripts.release import sha256

NOW = datetime(2026, 12, 12, 19, 15, tzinfo=UTC)
NAME = "praximesh-20261212T191500Z.tar.gpg"


@pytest.fixture
def site(tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    for name in ("site", "encrypted", "local", "keys"):
        (tmp_path / name).mkdir(mode=0o700)
    args = SimpleNamespace(
        state=tmp_path / "site",
        directory=tmp_path / "encrypted",
        work_dir=tmp_path / "local",
        key_file=tmp_path / "keys" / "backup.key",
        release=tmp_path / "release",
        sha256="b" * 64,
        port=8000,
        postgres_port=15432,
        bind="127.0.0.1",
        gpu=None,
        ai=False,
        empty=False,
        timeout=30,
        docker_socket="isolated",
        extract_to=None,
        source_record=None,
        source_sha256=None,
    )
    release = {"source_id": "c" * 64, "judge": {"bundle_sha256": "d" * 64}}
    engine = SimpleNamespace(path="isolated", identity=(11, 33))
    saved = make_installation(args, release, engine, {"ID": "owned"})
    spec = saved["bootstrap"]
    (args.state / "prepare.lock").touch(mode=0o600)
    verified = []

    def capture(state, output, timeout, *, recovery_record, source=None):
        assert state == args.state and timeout == args.timeout
        output.write_bytes(b"synthetic private database")
        output.chmod(0o600)
        result = {
            "site": spec["site_id"],
            "database": f"px_{spec['instance']}_{spec['generation']}",
            "sha256": sha256(output),
            "system_identifier": "123456789",
        }
        result["recovery_record"] = write_record(
            recovery_record, saved, saved["release_sha256"], result
        )
        return result

    def verify(socket, path, digest, timeout, *, expected_engine, require_idle):
        assert not require_idle
        assert expected_engine == (("owned", (11, 33)) if not verified else None)
        assert socket == "isolated" and path.read_bytes() == b"synthetic private database"
        assert digest == sha256(path)
        verified.append(digest)
        return {
            "verified": True,
            "site": spec["site_id"],
            "database": f"px_{spec['instance']}_{spec['generation']}",
            "system_identifier": "123456789",
            "sha256": digest,
        }

    monkeypatch.setattr(backups, "prepared_installation", lambda path: (saved, b"same", {}))
    monkeypatch.setattr(backups, "backup", capture)
    monkeypatch.setattr(backups, "verify_backup", verify)
    backups.generate_key(args.key_file)
    return args, saved, verified


gpg = pytest.mark.skipif(not shutil.which("gpg"), reason="needs GnuPG")


@gpg
def test_separate_checksum_comes_from_verified_ciphertext_and_survives_lost_receipt(site):
    args, _, verified = site
    args.checksum_dir = args.state.parent / "checksums"
    args.checksum_dir.mkdir(mode=0o700)
    summary = backups.create(args, NOW)
    checksum = args.checksum_dir / (NAME + ".sha256")
    assert stat.S_IMODE(checksum.stat().st_mode) == 0o600
    archive = args.directory / NAME
    assert checksum.read_bytes() == f"{sha256(archive)}  {NAME}\n".encode()
    assert summary == json.loads((args.directory / (NAME + ".json")).read_bytes())
    assert backups.check_latest(args.directory, 36, NOW, checksums=args.checksum_dir)["checksum_ok"]
    (args.directory / (NAME + ".json")).unlink()
    args.archive = archive
    args.sha256, filename = checksum.read_text().split()
    assert filename == archive.name
    assert backups.verify(args)["verified"] and len(verified) == 2
    assert not list(args.work_dir.iterdir())


@gpg
@pytest.mark.parametrize("failure", ["missing", "occupied", "unsafe", "full", "readback"])
def test_separate_failure_keeps_a_recoverable_primary_backup(site, monkeypatch, failure):
    args, saved, _ = site
    args.checksum_dir = args.state.parent / "checksums"
    path = args.checksum_dir / (NAME + ".sha256")
    if failure != "missing":
        args.checksum_dir.mkdir(mode=0o700)
    if failure == "occupied":
        path.write_bytes(b"old")
    if failure == "unsafe":
        args.checksum_dir.chmod(0o755)
    if failure in ("full", "readback"):
        publish = backups.write_private_backup

        def interrupted(target, writer):
            if target != path:
                return publish(target, writer)
            if failure == "full":
                raise OSError(saved["web_secret"])
            return publish(target, lambda f: f.write(b"truncated"))

        monkeypatch.setattr(backups, "write_private_backup", interrupted)

    with pytest.raises(BackupError, match="Separate checksum not confirmed") as exc:
        backups.create(args, NOW)
    archive = args.directory / NAME
    receipt = json.loads((args.directory / (NAME + ".json")).read_bytes())
    assert receipt["sha256"] == sha256(archive) and receipt["verified"]
    assert receipt["sha256"] in str(exc.value) and saved["web_secret"] not in str(exc.value)
    assert backups.check_latest(args.directory, 36, NOW)["checksum_ok"]
    if failure == "occupied":
        assert path.read_bytes() == b"old"
    elif failure != "readback":
        assert not path.exists()
    args.archive, args.sha256 = archive, receipt["sha256"]
    assert backups.verify(args)["verified"]
    assert not list(args.work_dir.iterdir())


@pytest.mark.parametrize(
    "overlap", ["directory", "state", "work_dir", "keys", "nested", "parent", "link"]
)
def test_checksum_directory_must_be_separate(site, overlap):
    args, _, _ = site
    if overlap == "keys":
        args.checksum_dir = args.key_file.parent
    elif overlap == "parent":
        args.checksum_dir = args.directory.parent
    elif overlap == "nested":
        args.checksum_dir = args.directory / "inside"
        args.checksum_dir.mkdir(mode=0o700)
    elif overlap == "link":
        args.checksum_dir = args.directory.parent / "link"
        args.checksum_dir.symlink_to(args.directory)
    else:
        args.checksum_dir = getattr(args, overlap)
    with pytest.raises(BackupError):
        backups.save_checksum(args, NAME, "0" * 64)
    assert not (args.checksum_dir / (NAME + ".sha256")).exists()


@gpg
@pytest.mark.parametrize("ai", [False, True])
def test_roundtrip_includes_the_matching_settings_and_optional_tutor(site, monkeypatch, ai):
    args, saved, verified = site
    saved["ai"] = ai
    token = b"private-tutor" * 6
    if ai:
        monkeypatch.setattr(backups, "tutor_secret", lambda *a: token)
    receipt = backups.create(args, NOW)
    archive = args.directory / NAME
    assert receipt == {"file": NAME, "sha256": sha256(archive), "verified": True}
    assert sorted(x.name for x in args.directory.iterdir()) == [NAME, NAME + ".json"]
    for path in args.directory.iterdir():
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        content = path.read_bytes()
        assert token not in content and saved["web_secret"].encode() not in content
    assert not list(args.work_dir.iterdir())
    assert backups.check_latest(args.directory, 36, NOW)["age_seconds"] == 0
    args.archive = archive
    args.sha256 = receipt["sha256"]
    args.extract_to = args.state.parent / "restored"
    args.state.rename(args.state.with_name("unavailable"))
    result = backups.verify(args)
    assert result["verified"] and result["ai"] is ai
    assert result["release_sha256"] == saved["release_sha256"]
    assert saved["web_secret"] not in json.dumps(result)
    assert len(verified) == 2 and verified[0] == verified[1] == result["backup_sha256"]
    record = args.extract_to / "recovery.json"
    assert json.loads(record.read_bytes())["bootstrap"] == saved["bootstrap"]
    assert sha256(record) == result["record_sha256"]
    assert (args.extract_to / "preview-secret.key").exists() == ai
    if ai:
        assert (args.extract_to / "preview-secret.key").read_bytes() == token
    assert all(stat.S_IMODE(f.stat().st_mode) == 0o600 for f in args.extract_to.iterdir())
    with pytest.raises(BackupError):
        backups.verify(args)
    assert sha256(record) == result["record_sha256"]


@gpg
def test_trust_key_and_incomplete_backups_fail_before_extraction(site):
    args, _, verified = site
    receipt = backups.create(args, NOW)
    archive = args.directory / NAME
    args.archive = archive
    args.extract_to = args.state.parent / "unpacked"
    args.sha256 = "0" * 64
    with pytest.raises(BackupError, match="digest"):
        backups.verify(args)
    args.sha256 = receipt["sha256"]
    args.key_file = args.key_file.with_name("wrong.key")
    backups.generate_key(args.key_file)
    with pytest.raises(BackupError, match="GnuPG"):
        backups.verify(args)
    assert len(verified) == 1 and not args.extract_to.exists()
    with pytest.raises(BackupError):
        backups.create(args, NOW)
    assert sha256(archive) == receipt["sha256"]
    for at in (NOW - timedelta(seconds=1), NOW + timedelta(hours=37)):
        with pytest.raises(BackupError):
            backups.check_latest(args.directory, 36, at)
    newer = args.directory / NAME.replace("1915", "2015")
    newer.touch(mode=0o600)
    with pytest.raises(BackupError):
        backups.check_latest(args.directory, 36, NOW + timedelta(hours=2))
    newer.unlink()
    archive.write_bytes(b"damaged")
    with pytest.raises(BackupError):
        backups.check_latest(args.directory, 36, NOW)
    assert not list(args.work_dir.iterdir())


@gpg
def test_failed_cluster_verification_cannot_publish(site, monkeypatch):
    args, _, _ = site
    original = backups.verify_backup

    def other_cluster(*params, **kwargs):
        return {**original(*params, **kwargs), "system_identifier": "987654321"}

    monkeypatch.setattr(backups, "verify_backup", other_cluster)
    with pytest.raises(BackupError):
        backups.create(args, NOW)
    assert not list(args.directory.iterdir()) and not list(args.work_dir.iterdir())


@pytest.mark.parametrize("bad", ["../escape", "/abs", "other", "duplicate", "symlink", "oversize"])
def test_untrusted_tar_cannot_select_a_destination(tmp_path, bad):
    archive = tmp_path / "test.tar"
    with tarfile.open(archive, "w") as tar:
        info = tarfile.TarInfo(
            "manifest.json" if bad in {"symlink", "duplicate", "oversize"} else bad
        )
        if bad == "symlink":
            info.type = tarfile.SYMTYPE
            info.linkname = "../escape"
        info.size = 1024 * 1024 if bad == "oversize" else 1
        tar.addfile(info, io.BytesIO(bytes(info.size)))
        if bad == "duplicate":
            tar.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(BackupError, match="Invalid or duplicate"):
        read_snapshot(archive, tmp_path / "decoded")
    assert not (tmp_path / "escape").exists()


def test_key_never_overwrites_and_must_remain_private(site):
    args, _, _ = site
    current = args.key_file.read_bytes()
    assert stat.S_IMODE(args.key_file.stat().st_mode) == 0o600
    with pytest.raises(BackupError):
        backups.generate_key(args.key_file)
    assert args.key_file.read_bytes() == current
    args.key_file.chmod(0o644)
    with pytest.raises(BackupError):
        backups.create(args, NOW)
    args.key_file.chmod(0o600)
    os.link(args.key_file, args.key_file.with_name("copy"))
    with pytest.raises(BackupError):
        backups.create(args, NOW)
    assert not list(args.directory.iterdir())


def test_busy_installation_preserves_original_archive(site):
    args, _, verified = site
    previous = args.directory / "keep"
    previous.write_bytes(b"previous")
    with locked_directory(args.state, lock_name="prepare.lock"):
        with pytest.raises(BlockingIOError):
            backups.create(args, NOW)
    assert previous.read_bytes() == b"previous" and not verified
    assert not list(args.work_dir.iterdir())


def test_recovery_inputs_cannot_change_between_capture_and_seal(site, monkeypatch):
    args, saved, _ = site
    generation = {"project": "px-" + saved["bootstrap"]["instance"] + "-g" + "b" * 12}
    sequence = iter([None, generation])
    monkeypatch.setattr(backups, "current_generation", lambda *a: next(sequence))
    with pytest.raises(BackupError, match="changed"):
        backups.create(args, NOW)
    assert not list(args.directory.iterdir()) and not list(args.work_dir.iterdir())


@pytest.mark.parametrize("change", ["cluster", "release", "project", "key"])
def test_inner_record_does_not_trust_even_consistent_file_hashes(site, change):
    args, saved, _ = site
    work = args.work_dir
    project = "px-" + saved["bootstrap"]["instance"] + "-g" + "1" * 12
    release = saved["release_sha256"]
    backups.backup(
        args.state, work / "cluster.tar", args.timeout, recovery_record=work / "recovery.json"
    )
    if change == "cluster":
        (work / "cluster.tar").write_bytes(b"other database")
    elif change == "release":
        release = "e" * 64
    elif change == "project":
        project = "px-other"
    else:
        (work / "preview-secret.key").write_bytes(b"not a tutor key")
    hashes = {path.name: sha256(path) for path in work.iterdir()}
    write_snapshot(work, project, release, hashes)
    with pytest.raises(BackupError):
        read_snapshot(work / "snapshot.tar", work / "decoded")


def test_error_diagnostics_never_include_private_settings(site, monkeypatch, capsys):
    args, saved, _ = site

    def fail(*args, **kwargs):
        raise ValueError(saved["web_secret"])

    monkeypatch.setattr(backups, "backup", fail)
    code = backups.main(
        [
            "create",
            "--state",
            str(args.state),
            "--directory",
            str(args.directory),
            "--work-dir",
            str(args.work_dir),
            "--key-file",
            str(args.key_file),
        ]
    )
    output = capsys.readouterr()
    assert code == 1 and not output.out and saved["web_secret"] not in output.err
    assert not list(args.work_dir.iterdir())


@gpg
def test_export_checks_the_written_copy_before_publishing_manifest(site, monkeypatch):
    args, _, _ = site
    args.sha256 = backups.create(args, NOW)["sha256"]
    args.archive = args.directory / NAME
    args.extract_to = args.state.parent / "restored"
    original = backups.copy_private

    def broken(source, target):
        original(source, target)
        if target.name == "cluster.tar":
            target.write_bytes(b"truncated")

    monkeypatch.setattr(backups, "copy_private", broken)
    with pytest.raises(BackupError, match="export"):
        backups.verify(args)
    assert not (args.extract_to / "manifest.json").exists()
