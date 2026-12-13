"""Private, portable application settings for one PostgreSQL physical backup."""

import hashlib
import json
import re
from pathlib import Path

from core.compose_bootstrap import validate_spec
from judge.container_service import HEX_ID
from scripts.deploy_database import write_private_backup
from scripts.prepare_compose import read_private


class RecoveryRecordError(ValueError):
    """An error that can be printed without disclosing the private settings."""


def initial_runtime(saved, release):
    """Keep the cluster's original bootstrap separate from the receiving image set."""
    if "restore" not in saved:
        return saved["bootstrap"]
    restore = saved["restore"]
    record = load_record(Path(saved["state"]) / "restore-source.json", restore["record_sha256"])
    expected = {
        "source_id": release["source_id"],
        "release_sha256": saved["release_sha256"],
        "wasi_sha256": release["judge"]["bundle_sha256"],
    }
    if (
        restore.get("schema") != 1
        or type(restore["schema"]) is not int
        or restore["runtime"] != expected
        or any(record[k] != saved[k] for k in ("bootstrap", "web_secret", "worker_secret"))
    ):
        raise RecoveryRecordError("Restored installation differs from its verified source.")
    return expected


def validate(record):
    keys = {
        "schema",
        "bootstrap",
        "web_secret",
        "worker_secret",
        "release_sha256",
        "backup_sha256",
        "system_identifier",
        "data_sha256",
    }
    if (
        type(record) is not dict
        or set(record) != keys
        or type(record["schema"]) is not int
        or record["schema"] != 1
        or any(
            not isinstance(record[key], str) or not HEX_ID.fullmatch(record[key])
            for key in ("release_sha256", "backup_sha256")
        )
        or not isinstance(record["system_identifier"], str)
        or not re.fullmatch(r"[1-9][0-9]{0,19}", record["system_identifier"])
        or record["data_sha256"] is not None
        and (
            not isinstance(record["data_sha256"], str)
            or not HEX_ID.fullmatch(record["data_sha256"])
        )
        or any(
            not isinstance(record[key], str) or not 50 <= len(record[key]) <= 1024
            for key in ("web_secret", "worker_secret")
        )
    ):
        raise RecoveryRecordError("Invalid portable recovery record.")
    try:
        validate_spec(record["bootstrap"])
    except (TypeError, KeyError, ValueError, RuntimeError):
        raise RecoveryRecordError("Invalid original bootstrap specification.") from None
    return record


def verify_location(path):
    if not path.is_absolute() or path.resolve() != path:
        raise RecoveryRecordError("Use a canonical absolute path for the private recovery record.")


def write_record(path, saved, release_sha256, backup, *, data_sha256=None):
    verify_location(path)
    spec = saved["bootstrap"]
    if (
        backup["site"] != spec["site_id"]
        or backup["database"] != f"px_{spec['instance']}_{spec['generation']}"
    ):
        raise RecoveryRecordError("The backup and original installation differ.")
    record = validate(
        {
            "schema": 1,
            "bootstrap": spec,
            "web_secret": saved["web_secret"],
            "worker_secret": saved["worker_secret"],
            "release_sha256": release_sha256,
            "backup_sha256": backup["sha256"],
            "system_identifier": backup["system_identifier"],
            "data_sha256": data_sha256,
        }
    )
    raw = (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode()
    try:
        existing = read_private(path)
    except FileNotFoundError:
        write_private_backup(path, lambda stream: stream.write(raw))
    else:
        if existing != raw:
            raise RecoveryRecordError("A different recovery record already occupies this path.")
    return {"file": str(path), "sha256": hashlib.sha256(raw).hexdigest()}


def load_record(path, expected_sha256):
    verify_location(path)
    if not isinstance(expected_sha256, str) or not HEX_ID.fullmatch(expected_sha256):
        raise RecoveryRecordError("Provide the trusted SHA-256 of the private recovery record.")
    raw = read_private(path)
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise RecoveryRecordError("The private recovery record does not match its trusted digest.")
    return validate(json.loads(raw))
