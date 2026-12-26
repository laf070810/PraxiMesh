"""Check the age and calendar coverage of encrypted backups without decryption."""

import json
import os
import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from judge.sandbox import SandboxUnavailable
from scripts.compose_backup_archive import BackupError, copy_or_hash, private_directory
from scripts.prepare_compose import read_private

NAME = "praximesh-%Y%m%dT%H%M%SZ.tar.gpg"
ARCHIVE = r"praximesh-[0-9]{8}T[0-9]{6}Z\.tar\.gpg"
PAIR = re.compile(ARCHIVE + r"(?:\.json)?")
CHECKSUM = re.compile(ARCHIVE + r"\.sha256")


def checksum_directory(directory, checksums):
    """Two trees are required. Do not infer a trusted copy from a sibling JSON file."""
    private_directory(checksums)
    if (
        directory.is_relative_to(checksums)
        or checksums.is_relative_to(directory)
        or directory.samefile(checksums)
    ):
        raise BackupError("Keep the checksum directory separate from the backup directory.")
    return checksums.stat()


def _names(directory, checksums=None):
    private_directory(directory)
    names = {
        path.name.removesuffix(".json") for path in directory.iterdir() if PAIR.fullmatch(path.name)
    }
    if checksums is not None:
        checksum_directory(directory, checksums)
        # Include an orphan checksum even if both files in the backup directory vanished.
        names.update(
            path.name.removesuffix(".sha256")
            for path in checksums.iterdir()
            if CHECKSUM.fullmatch(path.name)
        )
    return names


def _created(name):
    try:
        return datetime.strptime(name, NAME).replace(tzinfo=UTC)
    except ValueError:
        raise BackupError("Invalid date in an encrypted backup filename.") from None


def checksum_line(name, digest):
    return f"{digest}  {name}\n".encode("ascii")


def _problem(directory, name, checksums=None):
    try:
        receipt = json.loads(read_private(directory / (name + ".json")))
    except FileNotFoundError:
        return "missing_receipt"
    except (ValueError, RecursionError, OSError, SandboxUnavailable):
        return "invalid_receipt"
    if (
        type(receipt) is not dict
        or set(receipt) != {"file", "sha256", "verified"}
        or receipt["file"] != name
        or receipt["verified"] is not True
    ):
        return "invalid_receipt"
    try:
        digest = copy_or_hash(directory / name)
    except FileNotFoundError:
        return "missing_archive"
    except (BackupError, OSError, SandboxUnavailable):
        return "invalid_archive"
    if receipt["sha256"] != digest:
        return "checksum_mismatch"
    if checksums is not None:
        path = checksums / (name + ".sha256")
        expected = checksum_line(name, digest)
        try:
            if path.lstat().st_size != len(expected):
                return "invalid_checksum"
            if read_private(path) != expected:
                return "separate_checksum_mismatch"
        except FileNotFoundError:
            return "missing_checksum"
        except (OSError, SandboxUnavailable):
            return "invalid_checksum"
    return None


def check_latest(directory, max_hours, now, *, checksums=None):
    names = _names(directory, checksums)
    if not names:
        raise BackupError("No encrypted backup found.")
    name = max(names)
    age = (now - _created(name)).total_seconds()
    if age < 0 or age > max_hours * 3600:
        raise BackupError("The newest backup is expired or dated in the future.")
    before = _stamps(directory, name, checksums)
    issue = _problem(directory, name, checksums)
    if before != _stamps(directory, name, checksums) or names != _names(directory, checksums):
        raise BackupError("The backup inventory changed. Retry the check.")
    if issue in ("missing_archive", "missing_receipt"):
        raise BackupError("The latest backup or its receipt is missing.")
    if issue in {"missing_checksum", "invalid_checksum", "separate_checksum_mismatch"}:
        raise BackupError("The latest backup lacks a matching separate checksum.")
    if issue:
        raise BackupError("The latest backup does not match its receipt.")
    return {"file": name, "age_seconds": int(age), "checksum_ok": True}


def _stamp(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _stamps(directory, name, checksums):
    pair = (_stamp(directory / name), _stamp(directory / (name + ".json")))
    if checksums is not None:
        return (*pair, _stamp(checksums / (name + ".sha256")))
    return pair


def _inventory(directory, zone, start, end, now, checksums):
    entries = {}
    for name in sorted(_names(directory, checksums)):
        created = _created(name)
        day = created.astimezone(zone).date()
        if start <= day <= end:
            if created > now:
                raise BackupError("A backup in the selected period is dated in the future.")
            entries[name] = (day, _stamps(directory, name, checksums))
    return entries


def audit_history(directory, days, now, *, timezone="UTC", through=None, checksums=None):
    """Count local calendar dates, including both endpoints, across DST changes."""
    if type(days) is not int or days <= 0:
        raise BackupError("Use a positive number of days.")
    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise BackupError("Use an installed time zone such as UTC or Asia/Shanghai.") from None
    today = now.astimezone(zone).date()
    try:
        end = date.fromisoformat(through) if through is not None else today - timedelta(days=1)
        if end > today or (through is not None and end.isoformat() != through):
            raise ValueError
        start = end - timedelta(days=days - 1)
    except (OverflowError, ValueError):
        raise BackupError(
            "Choose a valid date range ending on or before today (YYYY-MM-DD)."
        ) from None

    original = directory.lstat()
    separate = checksum_directory(directory, checksums) if checksums is not None else None
    entries = _inventory(directory, zone, start, end, now, checksums)
    covered = set()
    issues = []
    for name, (day, _) in entries.items():
        problem = _problem(directory, name, checksums)
        if problem:
            issues.append({"file": name, "issue": problem})
        else:
            covered.add(day)
    # A rotation or a newly published pair must not silently mix two scans.
    if (
        entries != _inventory(directory, zone, start, end, now, checksums)
        or not os.path.samestat(original, directory.lstat())
        or (checksums is not None and not os.path.samestat(separate, checksums.lstat()))
    ):
        raise BackupError("The backup inventory changed during the audit. Retry the check.")

    missing = [
        day.isoformat()
        for day in (start + timedelta(days=i) for i in range(days))
        if day not in covered
    ]
    return {
        "complete": not (missing or issues),
        "timezone": zone.key,
        "from": start.isoformat(),
        "through": end.isoformat(),
        "covered_days": len(covered),
        "valid_backups": len(entries) - len(issues),
        "missing_days": missing,
        "issues": issues,
    }
