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
PAIR = re.compile(r"praximesh-[0-9]{8}T[0-9]{6}Z\.tar\.gpg(?:\.json)?")


def _names(directory):
    private_directory(directory)
    return {
        path.name.removesuffix(".json") for path in directory.iterdir() if PAIR.fullmatch(path.name)
    }


def _created(name):
    try:
        return datetime.strptime(name, NAME).replace(tzinfo=UTC)
    except ValueError:
        raise BackupError("Invalid date in an encrypted backup filename.") from None


def _problem(directory, name):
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
    return None if receipt["sha256"] == digest else "checksum_mismatch"


def check_latest(directory, max_hours, now):
    names = _names(directory)
    if not names:
        raise BackupError("No encrypted backup found.")
    name = max(names)
    age = (now - _created(name)).total_seconds()
    if age < 0 or age > max_hours * 3600:
        raise BackupError("The newest backup is expired or dated in the future.")
    issue = _problem(directory, name)
    if issue in ("missing_archive", "missing_receipt"):
        raise BackupError("The latest backup or its receipt is missing.")
    if issue:
        raise BackupError("The latest backup does not match its receipt.")
    return {"file": name, "age_seconds": int(age), "checksum_ok": True}


def _stamp(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _inventory(directory, zone, start, end, now):
    entries = {}
    for name in sorted(_names(directory)):
        created = _created(name)
        day = created.astimezone(zone).date()
        if start <= day <= end:
            if created > now:
                raise BackupError("A backup in the selected period is dated in the future.")
            entries[name] = (day, _stamp(directory / name), _stamp(directory / (name + ".json")))
    return entries


def audit_history(directory, days, now, *, timezone="UTC", through=None):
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
    entries = _inventory(directory, zone, start, end, now)
    covered = set()
    issues = []
    for name, (day, _, _) in entries.items():
        problem = _problem(directory, name)
        if problem:
            issues.append({"file": name, "issue": problem})
        else:
            covered.add(day)
    # A rotation or a newly published pair must not silently mix two scans.
    if entries != _inventory(directory, zone, start, end, now) or not os.path.samestat(
        original, directory.lstat()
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
