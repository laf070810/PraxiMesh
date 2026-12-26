"""Schedule, verify and unpack encrypted PostgreSQL Compose backups."""

import argparse
import json
import os
import re
import secrets
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from judge.container_service import LocalEngine  # noqa: E402
from scripts.compose_backup_archive import (  # noqa: E402
    CLUSTER,
    MANIFEST,
    RECORD,
    TUTOR,
    BackupError,
    copy_or_hash,
    crypt,
    private_directory,
    private_output,
    read_key,
    read_snapshot,
    require_digest,
    write_snapshot,
)
from scripts.compose_backup_history import (  # noqa: E402
    NAME,
    audit_history,
    check_latest,
    checksum_directory,
    checksum_line,
)
from scripts.compose_backup_nfs import NfsBackup  # noqa: E402
from scripts.compose_backup_source import load_source, pin_source  # noqa: E402
from scripts.compose_generation import current_generation  # noqa: E402
from scripts.compose_postgres_backup import (  # noqa: E402
    backup,
    prepared_installation,
    verify_backup,
)
from scripts.compose_site_services import SiteServices  # noqa: E402
from scripts.compose_upgrade_resources import locked_directory  # noqa: E402
from scripts.deploy_database import write_private_backup  # noqa: E402
from scripts.prepare_compose import read_private  # noqa: E402
from scripts.release import sha256  # noqa: E402

READ_TUTOR = """
import os, stat, sys
fd = os.open('/ai/preview-secret.key', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
s = os.fstat(fd)
if (not stat.S_ISREG(s.st_mode) or s.st_uid != os.getuid() or
    s.st_nlink != 1 or stat.S_IMODE(s.st_mode) != 0o600 or not 50 <= s.st_size <= 256):
    sys.exit(1)
sys.stdout.buffer.write(os.read(fd, 257))
"""


def generate_key(path):
    private_directory(path.parent)
    if os.path.lexists(path):
        raise BackupError("The backup key already exists. Keep the original key.")
    write_private_backup(path, lambda f: f.write(secrets.token_urlsafe(48).encode() + b"\n"))
    return {"created": True}


def tutor_secret(state, saved, generation, source=None):
    if source is not None:
        # The original Web contract was verified at registration. Its exact
        # runtime, full ID, mount and process start must still match this run.
        source.check(state, saved, generation)
        result = source.engine.run("exec", source.web_id, "python", "-I", "-S", "-c", READ_TUTOR)
        source.check(state, saved, generation)
        if not re.fullmatch(rb"[!-~]{50,256}", result.stdout):
            raise BackupError("Invalid local tutor credential.")
        return result.stdout
    engine = LocalEngine(saved["socket"])
    if (
        engine.verify()["ID"] != saved["engine_id"]
        or list(engine.identity) != saved["socket_identity"]
    ):
        raise BackupError("The original site engine is required.")
    site = SiteServices(state, saved, engine, generation=generation)
    web = site.model["services"]["web"]
    container = json.loads(engine.run("container", "inspect", web["container_name"]).stdout)[0]

    def identity(info):
        site.validate_member(info, "web", web, site.hashes["web"])
        status = info["State"]
        if not status["Running"] or status["Paused"] or status["Restarting"]:
            raise BackupError("Start the original Web service before backing up the tutor key.")
        return info["Id"], status["StartedAt"]

    identifier, started = identity(container)
    result = engine.run("exec", identifier, "python", "-I", "-S", "-c", READ_TUTOR)
    if identity(site.inspect(identifier)) != (identifier, started) or not re.fullmatch(
        rb"[!-~]{50,256}", result.stdout
    ):
        raise BackupError("The Web process changed or its tutor key is invalid.")
    return result.stdout


def capture(state, work, timeout, source_record=None, source_sha256=None, *, nfs_options=()):
    with locked_directory(state, lock_name="prepare.lock") as locked:
        original = prepared_installation(state)
        saved = original[0]
        nfs = None
        if any(option is not None for option in nfs_options):
            if not all(nfs_options) or not source_record or not source_sha256:
                raise BackupError(
                    "NFS backup requires the mount, export, release and source records "
                    "and both trusted digests."
                )
            nfs = NfsBackup(state, *nfs_options)
        source = None
        if source_record is not None or source_sha256 is not None:
            if not source_record or not source_sha256:
                raise BackupError("Provide both the backup source record and its trusted SHA-256.")
            source = load_source(state, saved, None, source_record, source_sha256, nfs=nfs)
            nfs = source.nfs
        selected = nfs.generation if nfs else current_generation
        generation = selected(state, saved)
        release = (generation or saved)["release_sha256"]
        project = generation["project"] if generation else "px-" + saved["bootstrap"]["instance"]
        result = backup(
            state, work / CLUSTER, timeout, recovery_record=work / RECORD, source=source
        )
        hashes = {CLUSTER: result["sha256"], RECORD: result["recovery_record"]["sha256"]}
        if saved["ai"]:
            with private_output(work / TUTOR) as stream:
                stream.write(tutor_secret(state, saved, generation, source))
            hashes[TUTOR] = sha256(work / TUTOR)
        locked()
        if (
            prepared_installation(state) != original
            or selected(state, saved) != generation
            or os.path.lexists(state / "maintenance.json")
        ):
            raise BackupError("The site changed during the backup.")
    write_snapshot(work, project, release, hashes)
    # The temporary tar now contains the only plaintext copy we need.
    (work / CLUSTER).unlink()
    identity = source.engine.identity if source is not None else saved["socket_identity"]
    return saved["socket"], (saved["engine_id"], tuple(identity)), source


def verify_snapshot(
    work, socket, key, timeout, *, expected_engine=None, original_digest=None, require_idle=False
):
    decoded = work / "decoded"
    crypt(work / "encrypted.gpg", work / "recovered.tar", key, timeout, decrypt=True)
    if original_digest is not None and original_digest != sha256(work / "recovered.tar"):
        raise BackupError("The decrypted backup differs from the original snapshot.")
    record, hashes = read_snapshot(work / "recovered.tar", decoded)
    spec = record["bootstrap"]
    report = verify_backup(
        socket,
        decoded / CLUSTER,
        hashes[CLUSTER],
        timeout,
        expected_engine=expected_engine,
        require_idle=require_idle,
    )
    if (
        report["verified"] is not True
        or report["sha256"] != hashes[CLUSTER]
        or report["site"] != spec["site_id"]
        or report["system_identifier"] != record["system_identifier"]
        or report["database"] != f"px_{spec['instance']}_{spec['generation']}"
    ):
        raise BackupError("The recovered PostgreSQL cluster does not match its site.")
    return {
        "verified": True,
        "backup_sha256": hashes[CLUSTER],
        "record_sha256": hashes[RECORD],
        "release_sha256": record["release_sha256"],
        "ai": TUTOR in hashes,
    }, hashes


def copy_private(source, target):
    with source.open("rb") as stream:
        write_private_backup(target, lambda out: shutil.copyfileobj(stream, out, 1024 * 1024))


def save_checksum(args, name, digest):
    directory = args.checksum_dir
    original = checksum_directory(args.directory, directory)
    if args.key_file.is_relative_to(directory) or any(
        other.is_relative_to(directory) or directory.is_relative_to(other)
        for other in (args.work_dir, args.state)
    ):
        raise BackupError("Keep checksums separate from the site, plaintext work and key.")
    path = directory / (name + ".sha256")
    line = checksum_line(name, digest)
    write_private_backup(path, lambda f: f.write(line))
    if not os.path.samestat(original, checksum_directory(args.directory, directory)) or (
        read_private(path) != line
    ):
        raise BackupError("Could not confirm the separate checksum.")


def create(args, now):
    private_directory(args.directory)
    private_directory(args.work_dir)
    key = read_key(args.key_file)
    if (
        args.key_file.is_relative_to(args.directory)
        or args.work_dir.is_relative_to(args.directory)
        or args.directory.is_relative_to(args.state)
        or args.state.is_relative_to(args.directory)
        or args.work_dir.is_relative_to(args.state)
    ):
        raise BackupError(
            "Keep plaintext work, site files and the key outside the backup directory."
        )
    name = now.strftime(NAME)
    archive, receipt = args.directory / name, args.directory / (name + ".json")
    if os.path.lexists(archive) or os.path.lexists(receipt):
        raise BackupError("A backup already exists for this timestamp.")
    with tempfile.TemporaryDirectory(dir=args.work_dir, prefix="px-backup-") as tmp:
        work = Path(tmp)
        nfs_options = tuple(
            getattr(args, key, None)
            for key in ("nfs_mount", "nfs_source", "release_record", "release_record_sha256")
        )
        socket, identity, source = capture(
            args.state,
            work,
            args.timeout,
            args.source_record,
            args.source_sha256,
            nfs_options=nfs_options,
        )
        encrypted = work / "encrypted.gpg"
        snapshot = work / "snapshot.tar"
        original_digest = sha256(snapshot)
        crypt(snapshot, encrypted, key, args.timeout)
        snapshot.unlink()
        digest = copy_or_hash(encrypted)
        if source is not None:
            source.confirm(args.state, args.source_record, args.source_sha256)
        verify_snapshot(
            work,
            socket,
            key,
            args.timeout,
            expected_engine=identity,
            original_digest=original_digest,
        )
        if source is not None:
            source.confirm(args.state, args.source_record, args.source_sha256)
        if read_key(args.key_file) != key:
            raise BackupError("The backup key changed during verification.")
        copy_private(encrypted, archive)
        if copy_or_hash(archive) != digest:
            raise BackupError("The published ciphertext differs from the verified backup.")
        summary = {"file": name, "sha256": digest, "verified": True}
        write_private_backup(receipt, lambda f: f.write((json.dumps(summary) + "\n").encode()))
    if getattr(args, "checksum_dir", None) is not None:
        # A full or missing second destination must not prevent the primary backup.
        # Use only the digest from this invocation, never one read from a later copy.
        try:
            save_checksum(args, name, digest)
        except Exception:
            raise BackupError(
                f"Verified backup and JSON receipt saved. Separate checksum not confirmed. "
                f"Keep this record: {digest}  {name}"
            ) from None
    return summary


def open_archive(
    archive, digest, key_file, work, socket, timeout, *, expected_engine=None, require_idle=False
):
    """Read the trusted ciphertext once and retain only its verified decoded files."""
    require_digest(digest)
    key = read_key(key_file)
    encrypted = work / "encrypted.gpg"
    with private_output(encrypted) as stream:
        if copy_or_hash(archive, stream) != digest:
            raise BackupError("Encrypted backup differs from the trusted digest.")
    result = verify_snapshot(
        work, socket, key, timeout, expected_engine=expected_engine, require_idle=require_idle
    )
    encrypted.unlink()
    (work / "recovered.tar").unlink()
    return result


def verify(args):
    require_digest(args.sha256)
    private_directory(args.work_dir)
    if args.extract_to is not None:
        private_directory(args.extract_to.parent)
        if os.path.lexists(args.extract_to):
            raise BackupError("Use a new directory for extracted files.")
    with tempfile.TemporaryDirectory(dir=args.work_dir, prefix="px-restore-") as tmp:
        work = Path(tmp)
        result, hashes = open_archive(
            args.archive, args.sha256, args.key_file, work, args.docker_socket, args.timeout
        )
        if args.extract_to is not None:
            args.extract_to.mkdir(mode=0o700)
            decoded = work / "decoded"
            # Publish the manifest only after reading back each exported file.
            for name, digest in hashes.items():
                target = args.extract_to / name
                copy_private(decoded / name, target)
                if copy_or_hash(target) != digest:
                    raise BackupError("A file changed during export. Retry in a new directory.")
            copy_private(decoded / MANIFEST, args.extract_to / MANIFEST)
            if read_private(decoded / MANIFEST) != read_private(args.extract_to / MANIFEST):
                raise BackupError("Manifest export failed. Retry in a new directory.")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    generate = commands.add_parser("generate-key", help="Generate a new private key file")
    pin = commands.add_parser(
        "pin-source", help="Register the original backup source before a Docker restart"
    )
    pin.add_argument("--state", type=Path, required=True)
    pin.add_argument("--output", type=Path, required=True)
    save = commands.add_parser("create", help="Encrypt and restore-test a new backup")
    restore = commands.add_parser("verify", help="Decrypt and test a transferred backup")
    check = commands.add_parser("check", help="Check latest ciphertext age and checksum")
    audit = commands.add_parser("audit", help="Check encrypted backup coverage by calendar day")
    audit.add_argument("--days", type=int, required=True, help="Number of consecutive days")
    audit.add_argument("--timezone", default="UTC", help="IANA time zone, default UTC")
    audit.add_argument("--through", metavar="YYYY-MM-DD", help="Last day, default yesterday")
    for command in (generate, save, restore):
        command.add_argument("--key-file", type=Path, required=True)
    for command in (save, restore):
        command.add_argument("--work-dir", type=Path, required=True)
        command.add_argument("--timeout", type=int, default=900, help="Per-operation seconds")
    for command in (save, check, audit):
        command.add_argument("--directory", type=Path, required=True)
        command.add_argument(
            "--checksum-dir", type=Path, help="Separate private directory for SHA-256 records"
        )
    save.add_argument("--state", type=Path, required=True)
    save.add_argument(
        "--source-record", type=Path, help="Verify a previously registered backup source"
    )
    save.add_argument("--source-sha256", help="Trusted SHA-256 from pin-source")
    nfs = save.add_argument_group("Upgraded NFS site with a version 1 backup source")
    for command in (pin, nfs):
        command.add_argument("--nfs-mount", type=Path, help="Original absolute NFS mount point")
        command.add_argument("--nfs-source", help="Original server and export, e.g. host:/projects")
    nfs.add_argument("--release-record", type=Path, help="Completed upgrade release.json")
    nfs.add_argument("--release-record-sha256", help="Trusted SHA-256 of the release record")
    restore.add_argument("--archive", type=Path, required=True)
    restore.add_argument("--sha256", required=True)
    restore.add_argument("--docker-socket", required=True)
    restore.add_argument("--extract-to", type=Path, help="Export verified files to a new directory")
    check.add_argument("--max-age-hours", type=int, default=36)
    args = parser.parse_args(argv)
    if getattr(args, "timeout", 1) <= 0 or getattr(args, "max_age_hours", 1) <= 0:
        parser.error("Choose a positive time limit.")
    try:
        now = datetime.now(UTC)
        if args.action == "generate-key":
            result = generate_key(args.key_file)
        elif args.action == "pin-source":
            result = pin_source(
                args.state, args.output, nfs_mount=args.nfs_mount, nfs_source=args.nfs_source
            )
        elif args.action == "create":
            result = create(args, now)
        elif args.action == "verify":
            result = verify(args)
        elif args.action == "audit":
            result = audit_history(
                args.directory,
                args.days,
                now,
                timezone=args.timezone,
                through=args.through,
                checksums=args.checksum_dir,
            )
        else:
            result = check_latest(
                args.directory, args.max_age_hours, now, checksums=args.checksum_dir
            )
    except BlockingIOError:
        print("The installation is busy. Retry after maintenance.", file=sys.stderr)
        return 1
    except BackupError as exc:
        print(exc, file=sys.stderr)
        return 1
    except Exception as exc:
        # Database output and the decrypted recovery record can contain credentials.
        print(f"Backup {args.action} failed ({type(exc).__name__}).", file=sys.stderr)
        return 1
    print(json.dumps(result))
    if args.action == "audit" and not result["complete"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
