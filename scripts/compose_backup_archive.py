"""Private archive format for the PostgreSQL Compose backup and its recovery record."""

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
from contextlib import contextmanager

from judge.container_journal import private
from judge.container_service import HEX_ID
from judge.sandbox import SandboxUnavailable
from scripts.compose_postgres_backup import BackupError
from scripts.compose_recovery_record import load_record
from scripts.prepare_compose import read_private
from scripts.release import sha256

CLUSTER = "cluster.tar"
RECORD = "recovery.json"
TUTOR = "preview-secret.key"
MANIFEST = "manifest.json"
LIMITS = {CLUSTER: None, RECORD: 65536, TUTOR: 256, MANIFEST: 4096}


def private_directory(path):
    if not path.is_absolute() or path.resolve() != path:
        raise BackupError("Use an absolute directory without symbolic links.")
    try:
        private(path.lstat(), directory=True)
    except (OSError, SandboxUnavailable):
        raise BackupError("Expected an existing, owned directory with mode 0700.") from None


@contextmanager
def private_output(path):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        yield stream


def copy_or_hash(path, destination=None):
    """Hash a private file while optionally capturing those same bytes."""
    private_directory(path.parent)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    digest = hashlib.sha256()
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(fd)
        if (
            not stat.S_ISREG(before.st_mode)
            or before.st_uid != os.getuid()
            or stat.S_IMODE(before.st_mode) != 0o600
            or before.st_nlink != 1
            or not before.st_size
        ):
            raise BackupError("Expected a private, nonempty backup file with mode 0600.")
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            if destination is not None:
                destination.write(chunk)
        if (
            not os.path.samestat(before, path.lstat())
            or before.st_mtime_ns != os.fstat(fd).st_mtime_ns
        ):
            raise BackupError("Backup file changed while reading.")
    return digest.hexdigest()


def read_key(path):
    private_directory(path.parent)
    try:
        raw = read_private(path)
    except (OSError, SandboxUnavailable):
        raise BackupError("Expected a private, single-link backup key with mode 0600.") from None
    if not re.fullmatch(rb"[!-~]{50,256}\n?", raw):
        raise BackupError("Expected one line with a generated backup key.")
    return raw


def crypt(source, destination, key, timeout, *, decrypt=False):
    """Use an isolated keyring. No key in argv, environment, cache or diagnostics."""
    args = [
        "gpg",
        "--no-options",
        "--batch",
        "--no-autostart",
        "--homedir",
        str(source.parent),
        "--pinentry-mode",
        "loopback",
        "--passphrase-fd",
        "0",
        "--no-symkey-cache",
        "--output",
        "-",
    ]
    if decrypt:
        args += ["--decrypt"]
    else:
        # Explicit S2K count avoids a gpg-agent query on unattended hosts.
        args += ["--cipher-algo", "AES256", "--s2k-count", "65011712", "--symmetric"]
    try:
        with private_output(destination) as output:
            subprocess.run(
                [*args, str(source)],
                env={"PATH": os.environ.get("PATH", os.defpath), "LC_ALL": "C"},
                input=key,
                stdout=output,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=timeout,
            )
    except (OSError, subprocess.SubprocessError):
        raise BackupError(
            "GnuPG failed. Check the key, available space and GnuPG installation."
        ) from None


def write_snapshot(work, project, release, hashes):
    metadata = {"project": project, "release_sha256": release, "sha256": hashes, "verified": True}
    with private_output(work / MANIFEST) as stream:
        stream.write(json.dumps(metadata, sort_keys=True).encode())
    with private_output(work / "snapshot.tar") as raw, tarfile.open(fileobj=raw, mode="w") as tar:
        for name in [*hashes, MANIFEST]:
            with (work / name).open("rb") as source:
                entry = tarfile.TarInfo(name)
                entry.size = os.fstat(source.fileno()).st_size
                entry.mode = 0o600
                tar.addfile(entry, source)


def read_snapshot(archive, destination):
    """Copy only named regular members. Never apply archived permissions or paths."""
    destination.mkdir(mode=0o700)
    found = set()
    with tarfile.open(archive, mode="r:") as tar:
        for entry in tar:
            name = entry.name
            if (
                name not in LIMITS
                or name in found
                or entry.type not in (tarfile.REGTYPE, tarfile.AREGTYPE)
                or entry.sparse is not None
                or entry.size <= 0
                or (LIMITS[name] is not None and entry.size > LIMITS[name])
            ):
                raise BackupError("Invalid or duplicate backup member.")
            with tar.extractfile(entry) as stream, private_output(destination / name) as out:
                shutil.copyfileobj(stream, out, 1024 * 1024)
            found.add(name)
    if not {MANIFEST, RECORD, CLUSTER} <= found:
        raise BackupError("The encrypted backup is incomplete.")
    manifest = json.loads(read_private(destination / MANIFEST))
    hashes = {name: sha256(destination / name) for name in found - {MANIFEST}}
    if (
        type(manifest) is not dict
        or set(manifest) != {"project", "release_sha256", "sha256", "verified"}
        or manifest["verified"] is not True
        or hashes != manifest["sha256"]
    ):
        raise BackupError("Archive contents differ from the backup manifest.")
    record = load_record(destination / RECORD, hashes[RECORD])
    project = "px-" + record["bootstrap"]["instance"]
    if (
        not re.fullmatch(re.escape(project) + r"(-g[0-9a-f]{12})?", manifest["project"])
        or record["release_sha256"] != manifest["release_sha256"]
        or record["backup_sha256"] != hashes[CLUSTER]
    ):
        raise BackupError("The recovery record and the backup do not match.")
    if TUTOR in found and not re.fullmatch(rb"[!-~]{50,256}", read_private(destination / TUTOR)):
        raise BackupError("Invalid local tutor credential.")
    return record, hashes


def require_digest(value):
    if type(value) is not str or not HEX_ID.fullmatch(value):
        raise BackupError("Provide a trusted lowercase SHA-256 digest.")
