"""Record disposable upgrade containers before starting them and clean only their original IDs."""

import fcntl
import json
import os
import re
import uuid
from contextlib import contextmanager

from judge.container_journal import private
from judge.container_service import HEX_ID, LocalEngine
from scripts.compose_postgres_backup import POSTGRES, recovery_volume
from scripts.deploy import atomic_json
from scripts.prepare_compose import read_private

LABEL = "org.praximesh.compose-upgrade"
ROLES = ("postgres", "source", "target")


class UpgradeError(ValueError):
    """Safe operator-facing error."""


@contextmanager
def locked_directory(path, *, create=False, lock_name="operation.lock"):
    if not path.is_absolute() or path != path.resolve():
        raise UpgradeError("Use a canonical absolute private upgrade directory.")
    if create:
        path.mkdir(mode=0o700)
    directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    if create:
        flags |= os.O_CREAT | os.O_EXCL
    fd = None
    try:
        private(os.fstat(directory), directory=True)
        fd = os.open(lock_name, flags, 0o600, dir_fd=directory)
        private(os.fstat(fd))
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

        def identity():
            current = path.lstat()
            lock = (path / lock_name).lstat()
            private(current, directory=True)
            private(lock)
            if not os.path.samestat(current, os.fstat(directory)) or not os.path.samestat(
                lock, os.fstat(fd)
            ):
                raise UpgradeError("The original upgrade directory or lock changed.")
            return [str(path), current.st_dev, current.st_ino, lock.st_dev, lock.st_ino]

        identity()
        yield identity
        identity()
    finally:
        if fd is not None:
            os.close(fd)
        os.close(directory)


class UpgradeResources:
    def __init__(self, directory, locked_identity, socket=None, *, postgres_peer=None):
        self.path = directory / "resources.json"
        self.locked_identity = locked_identity
        existing = socket is None
        if existing:
            self.record = json.loads(read_private(self.path))
            socket = self.record["socket"]
        self.engine = LocalEngine(socket)
        identity = {
            "schema": 1,
            "directory_identity": locked_identity(),
            "socket": str(self.engine.path),
            "socket_identity": list(self.engine.identity),
            "engine": self.engine.verify()["ID"],
        }
        if not existing:
            self.record = {**identity, "operation": uuid.uuid4().hex, "objects": {}}
            if postgres_peer is not None:
                self.record["postgres_peer"] = postgres_peer
            self.save()
        if any(self.record.get(k) != v for k, v in identity.items()) or not re.fullmatch(
            "[0-9a-f]{32}", self.record["operation"]
        ):
            raise UpgradeError(
                "Upgrade cleanup requires the original directory, lock and Docker daemon."
            )
        self.objects = self.record["objects"]
        self.peer = self.record.get("postgres_peer")
        if self.peer is not None and (
            not isinstance(self.peer, str)
            or not HEX_ID.fullmatch(self.peer)
            or set(self.objects) - {"target"}
        ):
            raise UpgradeError("Invalid independent candidate database binding.")
        if set(self.objects) - set(ROLES) - {"restore"}:
            raise UpgradeError("Unknown object in the upgrade record.")

    def save(self):
        self.locked_identity()
        atomic_json(self.path, self.record)

    def observe_restore(self, name, identifier, volume):
        if not re.fullmatch("px-pg-restore-[0-9a-f]{32}", name):
            raise UpgradeError("Unexpected recovery container name.")
        old = self.objects.get("restore")
        if old and (old["name"] != name or old["id"] is not None):
            raise UpgradeError("The upgrade already has a recovery container.")
        self.objects["restore"] = {"name": name, "id": identifier, "volume": volume}
        self.save()

    def create(self, role, image, arguments, command):
        if role not in ROLES or role in self.objects or (self.peer and role != "target"):
            raise UpgradeError("Unexpected or already registered upgrade role.")
        nonce = self.record["operation"]
        name = f"px-upgrade-{nonce}-{role}"
        entry = {"id": None, "name": name, "image": image}
        self.objects[role] = entry
        self.save()
        result = self.engine.run(
            "create",
            "--name",
            name,
            "--label",
            LABEL + "=" + nonce,
            "--label",
            LABEL + ".role=" + role,
            *arguments,
            image,
            *command,
        )
        identifier = result.stdout.decode("ascii").strip()
        if not HEX_ID.fullmatch(identifier):
            raise UpgradeError("Docker did not return the new upgrade container ID.")
        entry["id"] = identifier
        self.save()
        self.inspect(role)
        return identifier

    def inspect(self, role):
        self.locked_identity()
        entry = self.objects[role]
        identifier = entry["id"]
        if not isinstance(identifier, str) or not HEX_ID.fullmatch(identifier):
            raise UpgradeError("Upgrade container creation was not confirmed.")
        obj = json.loads(self.engine.run("container", "inspect", identifier).stdout)[0]
        nonce = self.record["operation"]
        host, config = obj["HostConfig"], obj["Config"]
        pg = role == "postgres"
        mode = "none" if pg else "container:" + (self.peer or self.objects["postgres"]["id"])
        volumes = [
            (m["Destination"], m.get("Name")) for m in obj["Mounts"] if m["Type"] == "volume"
        ]
        expected = [("/var/lib/postgresql/data", self.objects["restore"]["volume"])] if pg else []
        if (
            obj["Id"] != identifier
            or obj["Name"] != "/" + f"px-upgrade-{nonce}-{role}"
            or config["Labels"].get(LABEL) != nonce
            or config["Labels"].get(LABEL + ".role") != role
            or config["Image"] != entry["image"]
            or (pg and entry["image"] != POSTGRES)
            or (not pg and obj["Image"] != entry["image"])
            or config["User"] != ("postgres" if pg else "65532:65532")
            or host["NetworkMode"] != mode
            or not host["ReadonlyRootfs"]
            or host["Privileged"]
            or host["CapAdd"]
            or host["CapDrop"] != ["ALL"]
            or not {"no-new-privileges"}
            <= set(host["SecurityOpt"] or ())
            <= {"no-new-privileges", "label=disable"}
            or host["PidMode"]
            or host["RestartPolicy"]["Name"] not in {"", "no"}
            or host["PortBindings"]
            or host["Binds"]
            or host["Devices"]
            or host["DeviceRequests"]
            or volumes != expected
            or any(
                m["Type"] != "volume" and (m["Type"], m["Destination"]) != ("tmpfs", "/tmp")
                for m in obj["Mounts"]
            )
        ):
            raise UpgradeError("The recorded upgrade container or its isolation changed.")
        return obj

    def volume_users(self, *expected):
        volume = self.objects["restore"]["volume"]
        if not isinstance(volume, str) or not HEX_ID.fullmatch(volume):
            raise UpgradeError("Invalid recorded recovery volume.")
        refs = (
            self.engine.run("ps", "-aq", "--no-trunc", "--filter", "volume=" + volume)
            .stdout.decode()
            .split()
        )
        if sorted(refs) != sorted(expected):
            raise UpgradeError("The recovery volume has unexpected container references.")

    def require_volume_removed(self, volume):
        if volume is not None and (
            not isinstance(volume, str)
            or not HEX_ID.fullmatch(volume)
            or self.engine.run(
                "volume", "ls", "-q", "--filter", "name=^" + volume + "$"
            ).stdout.strip()
        ):
            raise UpgradeError("Unconfirmed recovery volume retained.")

    def cleanup(self):
        for role in ("target", "source", "postgres", "restore"):
            self.locked_identity()
            if role not in self.objects:
                continue
            entry = self.objects[role]
            identifier = entry["id"]
            name = entry["name"]
            if role == "restore":
                if not re.fullmatch("px-pg-restore-[0-9a-f]{32}", name):
                    raise UpgradeError("Invalid recorded restore name.")
            elif name != f"px-upgrade-{self.record['operation']}-{role}":
                raise UpgradeError("Invalid recorded upgrade name.")
            named = self.engine.run(
                "ps", "-aq", "--no-trunc", "--filter", "name=^/" + name + "$"
            ).stdout.split()
            if identifier is not None and (
                not isinstance(identifier, str) or not HEX_ID.fullmatch(identifier)
            ):
                raise UpgradeError("Invalid recorded container ID.")
            found = (
                identifier
                and self.engine.run(
                    "ps", "-aq", "--no-trunc", "--filter", "id=" + identifier
                ).stdout.split()
            )
            if not found and not named:
                if role == "restore":
                    self.require_volume_removed(entry["volume"])
                continue
            if not identifier or named != [identifier.encode()] or found != named:
                raise UpgradeError("Unconfirmed or replaced upgrade container retained.")
            if role == "restore":
                volume, state = recovery_volume(self.engine, identifier, name)
                if volume != entry["volume"]:
                    raise UpgradeError("The recorded upgrade volume changed.")
                self.volume_users(identifier)
            else:
                state = self.inspect(role)["State"]
            if state["Running"]:
                self.engine.run("stop", "--time", "5", identifier)
            if role == "restore":
                _, state = recovery_volume(self.engine, identifier, name)
            else:
                state = self.inspect(role)["State"]
            if state["Status"] not in {"created", "exited"}:
                raise UpgradeError("Could not confirm the upgrade container stopped.")
            self.engine.run(
                "container", "rm", *(["--volumes"] if role == "restore" else []), identifier
            )
            if role == "restore":
                self.require_volume_removed(volume)
