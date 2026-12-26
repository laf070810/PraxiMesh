"""Read-only checks of daily encrypted Compose backup coverage."""

import hashlib
import json
from datetime import UTC, datetime

import pytest

from scripts import compose_backup_history as history
from scripts import compose_encrypted_backup as backups
from scripts.compose_backup_archive import BackupError

NOW = datetime(2026, 12, 13, 8, tzinfo=UTC)


@pytest.fixture
def directory(tmp_path):
    tmp_path.chmod(0o700)
    return tmp_path


def write_pair(directory, timestamp):
    name = f"praximesh-{timestamp}Z.tar.gpg"
    archive, receipt = directory / name, directory / (name + ".json")
    data = b"opaque archive " + timestamp.encode()
    archive.write_bytes(data)
    receipt.write_text(
        json.dumps(
            {
                "file": name,
                "sha256": hashlib.sha256(data).hexdigest(),
                "verified": True,
            }
        )
    )
    for path in (archive, receipt):
        path.chmod(0o600)
    return archive, receipt


@pytest.fixture
def separate(tmp_path):
    data = tmp_path / "data"
    sums = tmp_path / "sums"
    for part in (data, sums):
        part.mkdir(mode=0o700)
    archive, local = write_pair(data, "20261212T191500")
    extra = sums / (archive.name + ".sha256")
    extra.write_bytes(history.checksum_line(archive.name, json.loads(local.read_bytes())["sha256"]))
    extra.chmod(0o600)
    return archive, local, extra


def test_mismatched_separate_record_detects_joint_replacement(separate):
    archive, local, extra = separate
    assert backups.audit_history(archive.parent, 1, NOW, checksums=extra.parent)["complete"]
    archive.write_bytes(b"replaced archive")
    summary = json.loads(local.read_bytes())
    summary["sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    local.write_text(json.dumps(summary))
    assert backups.audit_history(archive.parent, 1, NOW)["complete"]
    with pytest.raises(BackupError, match="separate checksum"):
        backups.check_latest(archive.parent, 36, NOW, checksums=extra.parent)
    result = backups.audit_history(archive.parent, 1, NOW, checksums=extra.parent)
    assert result["issues"] == [{"file": archive.name, "issue": "separate_checksum_mismatch"}]
    assert result["missing_days"] == ["2026-12-12"]


@pytest.mark.parametrize("change", ["missing", "permission", "renamed", "link", "directory"])
def test_invalid_separate_records_do_not_count_as_coverage(separate, change):
    archive, _, extra = separate
    if change == "missing":
        extra.unlink()
    elif change == "permission":
        extra.chmod(0o644)
    elif change == "renamed":
        extra.write_bytes(extra.read_bytes().replace(b"T191500", b"T191501"))
    elif change == "link":
        original = extra.rename(extra.with_name("original"))
        extra.symlink_to(original)
    else:
        extra.unlink()
        extra.mkdir()
    result = backups.audit_history(archive.parent, 1, NOW, checksums=extra.parent)
    assert not result["complete"] and result["missing_days"] == ["2026-12-12"]
    assert len(result["issues"]) == 1
    assert result["issues"][0]["issue"] == {
        "missing": "missing_checksum",
        "renamed": "separate_checksum_mismatch",
    }.get(change, "invalid_checksum")


def test_latest_cannot_fall_back_if_both_primary_files_disappear(separate):
    archive, local, extra = separate
    older, receipt = write_pair(archive.parent, "20261212T030000")
    previous = extra.parent / (older.name + ".sha256")
    previous.write_bytes(
        history.checksum_line(older.name, json.loads(receipt.read_bytes())["sha256"])
    )
    previous.chmod(0o600)
    archive.unlink()
    local.unlink()
    assert backups.check_latest(archive.parent, 36, NOW)["file"] == older.name
    with pytest.raises(BackupError, match="missing"):
        backups.check_latest(archive.parent, 36, NOW, checksums=extra.parent)
    report = backups.audit_history(archive.parent, 1, NOW, checksums=extra.parent)
    assert not report["complete"] and report["covered_days"] == 1
    assert report["issues"] == [{"file": archive.name, "issue": "missing_receipt"}]


@pytest.mark.parametrize("daily", [False, True])
def test_checksum_replacement_during_scan_is_rejected(separate, monkeypatch, daily):
    archive, _, extra = separate
    copy = history.copy_or_hash

    def replace(path):
        previous = extra.rename(extra.with_name("previous"))
        extra.write_bytes(previous.read_bytes())
        extra.chmod(0o600)
        return copy(path)

    monkeypatch.setattr(history, "copy_or_hash", replace)
    with pytest.raises(BackupError, match="inventory changed"):
        if daily:
            backups.audit_history(archive.parent, 1, NOW, checksums=extra.parent)
        else:
            backups.check_latest(archive.parent, 36, NOW, checksums=extra.parent)


def test_cli_checks_separate_files_only_when_requested(separate, monkeypatch, capsys):
    class Clock:
        @staticmethod
        def now(zone):
            return NOW.astimezone(zone)

    monkeypatch.setattr(backups, "datetime", Clock)
    archive, _, extra = separate
    arguments = [
        "audit",
        "--days",
        "1",
        "--through",
        "2026-12-12",
        "--directory",
        str(archive.parent),
    ]
    extra.unlink()
    assert backups.main(arguments) == 0
    assert json.loads(capsys.readouterr().out)["complete"]
    assert backups.main([*arguments, "--checksum-dir", str(extra.parent)]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["issues"] == [{"file": archive.name, "issue": "missing_checksum"}]
    assert (
        backups.main(
            ["check", "--directory", str(archive.parent), "--checksum-dir", str(extra.parent)]
        )
        == 1
    )
    assert "separate checksum" in capsys.readouterr().err


def test_fresh_latest_backup_can_hide_a_missing_day(directory):
    for at in ("20261210T191500", "20261212T191500", "20261213T070000"):
        write_pair(directory, at)
    assert backups.check_latest(directory, 36, NOW)["checksum_ok"]
    report = backups.audit_history(
        directory, 3, NOW, timezone="Asia/Shanghai", through="2026-12-13"
    )
    assert report["missing_days"] == ["2026-12-12"]
    assert not report["complete"]
    assert report["covered_days"] == 2 and report["valid_backups"] == 3
    assert not report["issues"]


def test_default_ends_yesterday_in_the_timer_zone(directory):
    write_pair(directory, "20261211T160000")
    # Today may have a publication in progress. Neither it nor an older broken
    # archive outside yesterday's window should be read by this daily audit.
    write_pair(directory, "20261212T160000")[0].unlink()
    write_pair(directory, "20261211T155959")[1].unlink()
    local = NOW.replace(day=12, hour=17)
    report = backups.audit_history(directory, 1, local, timezone="Asia/Shanghai")
    assert report == {
        "complete": True,
        "timezone": "Asia/Shanghai",
        "from": "2026-12-12",
        "through": "2026-12-12",
        "covered_days": 1,
        "valid_backups": 1,
        "missing_days": [],
        "issues": [],
    }
    utc = backups.audit_history(directory, 1, local)
    assert utc["through"] == "2026-12-11" and len(utc["issues"]) == 1


@pytest.mark.parametrize(
    "through,stamps,covered",
    [
        ("2026-03-08", ["20260308T045959", "20260309T035959"], 2),
        ("2026-11-01", ["20261101T053000", "20261101T063000"], 1),
    ],
)
def test_calendar_days_across_clock_changes(directory, through, stamps, covered):
    for stamp in stamps:
        write_pair(directory, stamp)
    report = backups.audit_history(directory, 2, NOW, through=through, timezone="America/New_York")
    assert report["covered_days"] == covered
    assert report["valid_backups"] == 2
    assert report["complete"] is (covered == 2)


@pytest.mark.parametrize(
    "defect,issue",
    [
        ("orphaned", "missing_archive"),
        ("partial", "missing_receipt"),
        ("corrupt", "checksum_mismatch"),
        ("shared", "invalid_archive"),
        ("symlink", "invalid_archive"),
        ("directory", "invalid_archive"),
        ("unverified", "invalid_receipt"),
        ("unreadable", "invalid_receipt"),
        ("name", "invalid_receipt"),
        ("broken_json", "invalid_receipt"),
    ],
)
def test_an_extra_valid_copy_cannot_hide_damage(directory, defect, issue):
    archive, receipt = write_pair(directory, "20261212T031500")
    write_pair(directory, "20261212T111500")
    if defect == "orphaned":
        archive.unlink()
    elif defect == "partial":
        receipt.unlink()
    elif defect == "corrupt":
        archive.write_bytes(b"damage")
    elif defect == "shared":
        archive.chmod(0o644)
    elif defect == "symlink":
        target = directory / "do-not-follow"
        archive.rename(target)
        archive.symlink_to(target)
    elif defect == "directory":
        archive.unlink()
        archive.mkdir(mode=0o700)
    elif defect == "unreadable":
        receipt.chmod(0o644)
    elif defect == "broken_json":
        receipt.write_text("private content")
    else:
        info = json.loads(receipt.read_text())
        if defect == "name":
            info["file"] = "private content"
        else:
            info["verified"] = 1
        receipt.write_text(json.dumps(info))
    report = backups.audit_history(directory, 1, NOW)
    assert not report["complete"] and report["missing_days"] == []
    assert report["issues"] == [{"file": archive.name, "issue": issue}]
    assert report["valid_backups"] == report["covered_days"] == 1
    assert "private content" not in json.dumps(report)


def test_two_days_without_any_valid_pair(directory):
    archive, _ = write_pair(directory, "20261211T030000")
    archive.unlink()
    (directory / "private-notes.txt").write_text("private content")
    report = backups.audit_history(directory, 2, NOW)
    assert report["missing_days"] == ["2026-12-11", "2026-12-12"]
    assert report["issues"] == [{"file": archive.name, "issue": "missing_archive"}]
    assert report["valid_backups"] == 0


@pytest.mark.parametrize("change", ["replace", "arrival", "delete"])
def test_inventory_must_be_stable_during_audit(directory, change, monkeypatch):
    _, first = write_pair(directory, "20261212T010000")
    second, _ = write_pair(directory, "20261212T020000")
    original = history.copy_or_hash

    def concurrent(path):
        if path == second:
            if change == "replace":
                new = directory / "replacement"
                new.write_bytes(first.read_bytes())
                new.chmod(0o600)
                new.replace(first)
            elif change == "arrival":
                write_pair(directory, "20261212T030000")
            else:
                first.unlink()
        return original(path)

    monkeypatch.setattr(history, "copy_or_hash", concurrent)
    with pytest.raises(BackupError, match="inventory changed"):
        backups.audit_history(directory, 1, NOW)


@pytest.mark.parametrize(
    "days,options",
    [
        (0, {}),
        (-2, {}),
        (10**20, {}),
        (True, {}),
        (1, {"timezone": "../private"}),
        (1, {"timezone": "Invalid/Missing"}),
        (1, {"through": "2026-02-29"}),
        (1, {"through": "20261212"}),
        (1, {"through": "2026-12-14"}),
    ],
)
def test_invalid_calendar_range_does_not_read_files(directory, days, options, monkeypatch):
    monkeypatch.setattr(history, "_names", lambda d: pytest.fail("unexpected scan"))
    with pytest.raises(BackupError):
        backups.audit_history(directory, days, NOW, **options)


@pytest.mark.parametrize("stamp", ["20260230T031500", "20261213T080001"])
def test_impossible_timestamp_cannot_count_as_a_copy(directory, stamp):
    write_pair(directory, stamp)
    with pytest.raises(BackupError):
        backups.audit_history(directory, 1, NOW, through="2026-12-13")


def test_audit_cli_outputs_machine_readable_gaps_without_keys_or_docker(directory, capsys):
    argv = ["audit", "--directory", str(directory), "--days", "1", "--through", "2020-01-01"]
    assert backups.main(argv) == 1
    assert json.loads(capsys.readouterr().out)["missing_days"] == ["2020-01-01"]
    write_pair(directory, "20200101T031500")
    original = {p.name: p.read_bytes() for p in directory.iterdir()}
    assert backups.main(argv) == 0
    assert json.loads(capsys.readouterr().out)["complete"]
    assert {p.name: p.read_bytes() for p in directory.iterdir()} == original
