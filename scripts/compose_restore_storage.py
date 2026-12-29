"""Populate newly allocated, labeled volumes on an isolated Compose destination."""

import hashlib
import json
import os
import secrets
import subprocess
import tempfile
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from judge.container_service import HEX_ID
from scripts.compose_backup_archive import BackupError
from scripts.prepare_compose import read_private

WRITE_TUTOR = """
import os, re, sys
secret = sys.stdin.buffer.read(257)
if os.listdir('/ai') or not re.fullmatch(rb'[!-~]{50,256}', secret):
    sys.exit(1)
path = '/ai/preview-secret.key'
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
with os.fdopen(fd, 'wb') as f:
    f.write(secret)
    f.flush()
    os.fsync(f.fileno())
with open(path, 'rb') as f:
    if f.read() != secret:
        sys.exit(1)
"""


def require_empty(engine, expected=()):
    """Image caches are fine. Never share a recovery engine with an existing deployment."""
    volumes = engine.run("volume", "ls", "-q").stdout.decode().split()
    if engine.run("ps", "-aq").stdout.strip() or set(volumes) != set(expected):
        raise BackupError("Use a dedicated destination without existing containers or volumes.")
    if engine.run("network", "ls", "-q", "--filter", "type=custom").stdout.strip():
        raise BackupError("The destination has an existing custom network.")


def _volume_identity(engine, name, labels):
    data = json.loads(engine.run("volume", "inspect", name).stdout)[0]
    if (
        data["Name"] != name
        or data["Driver"] != "local"
        or data["Options"]
        or data["Labels"] != labels
    ):
        raise BackupError("The destination volume is not owned by this restore operation.")
    path = Path(data["Mountpoint"])
    if not path.is_absolute() or path.resolve() != path or not path.is_dir():
        raise BackupError("Cannot confirm the destination volume directory.")
    stat = path.lstat()
    return str(path), stat.st_dev, stat.st_ino, data["CreatedAt"]


def _volume_spec(spec, operation, tutor):
    project = "px-" + spec["instance"]
    return project + ("-ai" if tutor else "-database"), {
        "com.docker.compose.project": project,
        "com.docker.compose.volume": "ai-credentials" if tutor else "database-data",
        "org.praximesh.site": spec["site_id"],
        "org.praximesh.restore": operation,
    }


def confirm_restored_volumes(state, saved, engine):
    """Check ownership again on launch and after waiting for the selected GPU."""
    intent = json.loads(read_private(state / "restore-intent.json"))
    operation = intent["operation"]
    spec = saved["bootstrap"]
    if (
        uuid.UUID(hex=operation).hex != operation
        or intent["instance"] != spec["instance"]
        or intent["engine"] != saved["engine_id"]
        or engine.verify()["ID"] != saved["engine_id"]
        or list(engine.identity) != saved["socket_identity"]
    ):
        raise BackupError("The original recovery operation or its destination changed.")
    for tutor in [False, True] if saved["ai"] else [False]:
        name, labels = _volume_spec(spec, operation, tutor)
        _volume_identity(engine, name, labels)


@dataclass(frozen=True)
class NewVolume:
    name: str
    labels: dict
    identity: tuple

    @classmethod
    def create(cls, engine, spec, operation, *, tutor=False):
        name, labels = _volume_spec(spec, operation, tutor)
        args = [part for key, value in labels.items() for part in ("--label", f"{key}={value}")]
        if engine.run("volume", "create", *args, name).stdout.decode().strip() != name:
            raise BackupError("Cannot confirm creation of the destination volume.")
        return cls(name, labels, _volume_identity(engine, name, labels))

    def confirm(self, engine):
        if _volume_identity(engine, self.name, self.labels) != self.identity:
            raise BackupError("The new volume changed during restoration.")

    @contextmanager
    def writer(self, engine, client, arguments, destination):
        # Create before attaching stdin. This pins the volume until the writer
        # exits, including the interval between the final check and start.
        self.confirm(engine)
        identifier = (
            engine.run(
                "create",
                "--rm",
                "--label",
                "org.praximesh.restore=" + self.labels["org.praximesh.restore"],
                "--mount",
                f"type=volume,src={self.name},dst={destination}",
                *arguments,
            )
            .stdout.decode()
            .strip()
        )
        if not HEX_ID.fullmatch(identifier):
            raise BackupError("Missing restore container ID.")
        info = json.loads(engine.run("container", "inspect", identifier).stdout)[0]
        host = info["HostConfig"]
        mounts = [m for m in info["Mounts"] if m["Type"] != "tmpfs"]
        if (
            info["Id"] != identifier
            or info["State"]["Status"] != "created"
            or host["NetworkMode"] != "none"
            or not host["ReadonlyRootfs"]
            or not host["AutoRemove"]
            or host["Privileged"]
            or host["Binds"]
            or host["CapAdd"]
            or host["CapDrop"] != ["ALL"]
            or info["Config"]["User"] != ("65532:65532" if destination == "/ai" else "postgres")
            or info["Config"]["Labels"].get("org.praximesh.restore")
            != self.labels["org.praximesh.restore"]
            or len(mounts) != 1
            or mounts[0]["Type"] != "volume"
            or mounts[0]["Name"] != self.name
            or mounts[0]["Destination"] != destination
            or mounts[0]["Source"] != self.identity[0]
            or not mounts[0]["RW"]
        ):
            raise BackupError("Restore container or destination mount changed before startup.")
        self.confirm(engine)
        yield (
            [
                "docker",
                "--config",
                client,
                "--host",
                "unix://" + str(engine.path),
                "start",
                "--attach",
                "--interactive",
                identifier,
            ],
            {},
        )
        engine.check_socket()
        self.confirm(engine)


def install_tutor(engine, volume, image, source, expected, *, rotate=False):
    secret = read_private(source)
    if hashlib.sha256(secret).hexdigest() != expected:
        raise BackupError("The tutor credential changed after archive verification.")
    if rotate:
        secret = secrets.token_urlsafe(64).encode("ascii")
    args = [
        "--interactive",
        "--pull=never",
        "--network=none",
        "--read-only",
        "--user=65532:65532",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--memory=128m",
        "--pids-limit=16",
        "--entrypoint=python",
        image,
        "-I",
        "-S",
        "-c",
        WRITE_TUTOR,
    ]
    with (
        tempfile.TemporaryDirectory(prefix="px-tutor-restore-") as client,
        volume.writer(engine, client, args, "/ai") as (command, _),
    ):
        result = subprocess.run(
            command,
            input=secret,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
            env={"PATH": os.environ.get("PATH", os.defpath)},
        )
        if result.returncode:
            raise BackupError("The isolated tutor credential restore failed.")
