"""Prepare a new, stopped PostgreSQL Compose site from a verified encrypted backup."""

import argparse
import json
import os
import secrets
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.compose_bootstrap import configuration_digest  # noqa: E402
from core.compose_bootstrap_state import InstallationState, initialize  # noqa: E402
from judge.container_preparation import create_json  # noqa: E402
from judge.container_service import LocalEngine  # noqa: E402
from scripts.compose_backup_archive import (  # noqa: E402
    CLUSTER,
    RECORD,
    TUTOR,
    BackupError,
    copy_or_hash,
    private_directory,
    require_digest,
)
from scripts.compose_encrypted_backup import copy_private, open_archive  # noqa: E402
from scripts.compose_gpu_availability import GPUAvailabilityError, add_gpu_wait  # noqa: E402
from scripts.compose_postgres_backup import verify_backup  # noqa: E402
from scripts.compose_recovery_record import RecoveryRecordError, load_record, write_record  # noqa: E402
from scripts.compose_restore_storage import NewVolume, install_tutor, require_empty  # noqa: E402
from scripts.compose_upgrade_database import PASSWORDS, replacement_spec  # noqa: E402
from scripts.compose_upgrade_resources import UpgradeError, locked_directory  # noqa: E402
from scripts.prepare_compose import (  # noqa: E402
    frozen_release,
    host_settings,
    prepare,
    validate_site_options,
)
from scripts.start_compose import selected_ports  # noqa: E402
from scripts.upgrade_compose import same_frozen_application, stage, verify_releases  # noqa: E402


def same_release(options, original):
    source, target = verify_releases(
        options.source_release, original, options.release, options.sha256
    )
    if not same_frozen_application(source, target):
        raise BackupError("Restore the same frozen application first. Upgrade separately.")
    if options.gpu and "gpu" not in target:
        raise BackupError("The original application does not include GPU images.")
    frozen_release(options.release, options.sha256)
    return target


def stage_copy(options, decoded, proof, *, credentials=None):
    # Use only the portable record. The original installation may be lost.
    result = stage(
        argparse.Namespace(
            state=None,
            recovery_record=decoded / RECORD,
            record_sha256=proof["record_sha256"],
            backup=decoded / CLUSTER,
            backup_sha256=proof["backup_sha256"],
            source_release=options.source_release,
            release=options.release,
            sha256=options.sha256,
            docker_socket=options.docker_socket,
            output=options.state / "stage",
            timeout=options.timeout,
            restore_credentials=credentials,
        )
    )
    if (
        result["stage"] != "migrated-copy"
        or result["added_migrations"]
        or result["source_release"] != proof["release_sha256"]
        or result["target_release"] != options.sha256
        or result["source_backup"] != proof["backup_sha256"]
        or result["recovery_record_sha256"] != proof["record_sha256"]
        or result["backup"] != str(options.state / "stage" / CLUSTER)
    ):
        raise BackupError("The staged copy differs from the selected backup and release.")
    require_digest(result.get("data_sha256"))
    return result


def bind_record(path, source, original, proof, staged, target_sha256, credentials):
    """Bind the receiver to the exact configuration used by its verified snapshot."""
    if credentials is None:
        if "rotated_configuration_sha256" in staged:
            raise BackupError("Unexpected credential rotation.")
        copy_private(source, path)
        return proof["record_sha256"]
    spec = replacement_spec(original["bootstrap"], credentials)
    if staged.get("rotated_configuration_sha256") != configuration_digest(spec):
        raise BackupError("The isolated copy did not confirm the new credentials.")
    saved = {
        "bootstrap": spec,
        "web_secret": secrets.token_urlsafe(64),
        "worker_secret": secrets.token_urlsafe(64),
    }
    record = write_record(path, saved, target_sha256, staged, data_sha256=staged["data_sha256"])
    return record["sha256"]


def install(
    options,
    engine,
    identity,
    decoded,
    proof,
    target,
    staged,
    locked,
    *,
    tutor_sha256=None,
    credentials=None,
):
    state = options.state
    record_path = state / "restore-source.json"
    original = load_record(decoded / RECORD, proof["record_sha256"])
    spec = original["bootstrap"]
    database = f"px_{spec['instance']}_{spec['generation']}"
    if (
        original["system_identifier"] != staged["system_identifier"]
        or original["backup_sha256"] != proof["backup_sha256"]
        or original["release_sha256"] != proof["release_sha256"]
        or staged["site"] != spec["site_id"]
        or staged["database"] != database
    ):
        raise BackupError("The recovered cluster does not match the original installation.")
    if bool(getattr(options, "rotate_secrets", False)) != (credentials is not None):
        raise BackupError("The requested credential policy changed.")
    record_sha256 = bind_record(
        record_path, decoded / RECORD, original, proof, staged, options.sha256, credentials
    )
    record = load_record(record_path, record_sha256)
    spec = record["bootstrap"]
    info = engine.verify()
    if (info["ID"], engine.identity) != identity:
        raise BackupError("The destination Docker engine changed during staging.")
    require_empty(engine)
    operation = uuid.uuid4().hex
    create_json(
        state / "restore-intent.json",
        {
            "operation": operation,
            "engine": info["ID"],
            "instance": spec["instance"],
            "archive_sha256": options.archive_sha256,
            "source_record_sha256": proof["record_sha256"],
            "rotated_secrets": credentials is not None,
            "data_sha256": staged["data_sha256"],
        },
    )
    locked()
    volume = NewVolume.create(engine, spec, operation)
    archive = Path(staged["backup"])
    installed = verify_backup(
        engine.path,
        archive,
        staged["sha256"],
        options.timeout,
        expected_engine=identity,
        new_volume=volume,
    )
    if (
        installed["verified"] is not True
        or any(installed[key] != staged[key] for key in ("database", "site", "system_identifier"))
        or any(installed[k] != n for k, n in staged["counts"].items())
    ):
        raise BackupError("Destination database differs from the validated staging copy.")
    volumes = [volume]
    if options.ai:
        tutor = NewVolume.create(engine, spec, operation, tutor=True)
        install_tutor(
            engine,
            tutor,
            target["images"]["web"],
            decoded / TUTOR,
            tutor_sha256,
            rotate=credentials is not None,
        )
        volumes.append(tutor)
    require_empty(engine, [v.name for v in volumes])
    for v in volumes:
        v.confirm(engine)
    if (
        engine.verify()["ID"] != identity[0]
        or load_record(record_path, record_sha256) != record
        or load_record(decoded / RECORD, proof["record_sha256"]) != original
    ):
        raise BackupError("The destination or recovery record changed during restore.")
    if copy_or_hash(archive) != staged["sha256"]:
        raise BackupError("The staged copy changed during restore.")
    archive.unlink()
    # Binding before publishing installation.json prevents a lost target
    # volume from being treated as a new site with an empty user database.
    digest = configuration_digest(spec)
    initialize(state / "bootstrap", digest)
    with InstallationState(state / "bootstrap", digest).locked() as binding:
        binding.bind()
    saved = host_settings(options, engine, info)
    saved.update({k: record[k] for k in ("bootstrap", "web_secret", "worker_secret")})
    saved["restore"] = {
        "schema": 1,
        "record_sha256": record_sha256,
        "runtime": {
            "source_id": target["source_id"],
            "release_sha256": options.sha256,
            "wasi_sha256": target["judge"]["bundle_sha256"],
        },
    }
    locked()
    create_json(state / "installation.json", saved)
    options.empty = not spec["initial_content"]


def restore(options):
    validate_site_options(options)
    require_digest(options.archive_sha256)
    require_digest(options.sha256)
    private_directory(options.work_dir)
    if options.timeout <= 0 or os.path.lexists(options.state):
        raise BackupError("Use a positive timeout and a new destination directory.")
    engine = LocalEngine(options.docker_socket)
    identity = (engine.verify()["ID"], engine.identity)
    require_empty(engine)
    with tempfile.TemporaryDirectory(dir=options.work_dir, prefix="px-portable-") as tmp:
        decoded = Path(tmp) / "decoded"
        print("Verifying the encrypted backup on the destination engine.", file=sys.stderr)
        proof, hashes = open_archive(
            options.archive,
            options.archive_sha256,
            options.key_file,
            Path(tmp),
            options.docker_socket,
            options.timeout,
            expected_engine=identity,
            require_idle=True,
        )
        if options.ai and not proof["ai"]:
            raise BackupError("The archive has no local tutor credential to restore.")
        target = same_release(options, proof["release_sha256"])
        credentials = None
        if options.rotate_secrets:
            credentials = {key: secrets.token_urlsafe(48) for key in PASSWORDS}
            credentials["application_secret"] = secrets.token_urlsafe(64)
        with locked_directory(options.state, create=True, lock_name="prepare.lock") as locked:
            print("Comparing application data, sequences and migration history.", file=sys.stderr)
            staged = stage_copy(options, decoded, proof, credentials=credentials)
            print("Restoring data into new, isolated volumes.", file=sys.stderr)
            install(
                options,
                engine,
                identity,
                decoded,
                proof,
                target,
                staged,
                locked,
                tutor_sha256=hashes.get(TUTOR),
                credentials=credentials,
            )
    print("Database restored. Preparing the stopped Compose site.", file=sys.stderr)
    result = prepare(options)
    return {
        **result,
        "counts": staged["counts"],
        "release_sha256": options.sha256,
        "port": options.port,
        "postgres_port": options.postgres_port,
        "ai": options.ai,
        "rotated_secrets": options.rotate_secrets,
        "data_sha256": staged["data_sha256"],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "key-file", "work-dir", "state", "source-release", "release"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--archive-sha256", required=True)
    parser.add_argument("--sha256", required=True, help="Destination release SHA-256")
    parser.add_argument("--docker-socket", required=True)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--postgres-port", type=int, default=0)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--ai", action="store_true", help="Restore local tutoring")
    parser.add_argument(
        "--rotate-secrets",
        action="store_true",
        help="Replace database, Django and local tutor secrets. Users must sign in again.",
    )
    parser.add_argument("--gpu", help="Explicitly select an idle physical GPU UUID")
    add_gpu_wait(parser)
    options = parser.parse_args(argv)
    try:
        with selected_ports(options, None):
            result = restore(options)
    except (BackupError, RecoveryRecordError, UpgradeError, GPUAvailabilityError) as error:
        print(error, file=sys.stderr)
        return 1
    except Exception as error:
        print(
            f"Site restore failed ({type(error).__name__}). Preserve the destination.",
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
