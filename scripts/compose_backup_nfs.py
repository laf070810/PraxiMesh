"""Read registered backup sources across verified NFS remounts."""

import hashlib
import json
import os
import re
from abc import ABC, abstractmethod
from contextlib import contextmanager
from pathlib import Path

from core.compose_bootstrap import configuration_digest
from judge.container_journal import private
from scripts.compose_backup_archive import BackupError, private_directory, require_digest
from scripts.compose_generation import CURRENT, _generation_files
from scripts.compose_upgrade_resources import locked_directory
from scripts.prepare_compose import read_private


def _mount_field(value):
    # mountinfo quotes literal spaces, tabs, newlines and backslashes in path fields.
    return re.sub(r"\\(040|011|012|134)", lambda m: chr(int(m[1], 8)), value)


def mount_identity(state, mount, source):
    """Match the actual Linux mount, including when autofs covers the same path."""
    if (
        not mount.is_absolute()
        or mount.resolve() != mount
        or mount not in state.parents
        or not source
        or ":/" not in source
    ):
        raise BackupError("Provide the original NFS mount point and server export.")
    device = state.stat().st_dev
    number = f"{os.major(device)}:{os.minor(device)}"
    matches = []
    for row in Path("/proc/self/mountinfo").read_text().splitlines():
        left, right = row.split(" - ", 1)
        fields = left.split()
        kind, origin = right.split()[:2]
        path = Path(_mount_field(fields[4]))
        if mount in path.parents and (state.is_relative_to(path) or path.is_relative_to(state)):
            raise BackupError("Unexpected nested mount in the backup installation.")
        if (
            path == mount
            and kind in ("nfs", "nfs4")
            and _mount_field(origin) == source
            and fields[2:4] == [number, "/"]
        ):
            matches.append(fields[0])
    if len(matches) != 1 or mount.stat().st_dev != device:
        raise BackupError("The original NFS export or its mount point changed.")
    return matches[0], device


class NfsSite(ABC):
    """Compare the current mount with the installation recorded before a reboot."""

    def __init__(self, state, mount, source, original):
        self.state = state
        self.mount, self.source = mount, source
        self.original = original
        self.identity = mount_identity(state, mount, source)
        self.bootstrap = state / "bootstrap"
        self.lock = (self.bootstrap / "bootstrap.lock").lstat()
        private(self.lock)
        self.check_installation()

    def check_installation(self):
        original = self.original
        _, device = self.identity
        private_directory(self.state)
        directory = self.state.lstat()
        lock = (self.state / "prepare.lock").lstat()
        private(lock)
        if (
            type(original) is not list
            or len(original) != 5
            or any(type(n) is not int or n < 0 for n in original[1:])
            or original[0] != str(self.state)
            or original[1] != original[3]
            or directory.st_dev != device
            or lock.st_dev != device
            or directory.st_ino != original[2]
            or lock.st_ino != original[4]
            or mount_identity(self.state, self.mount, self.source) != self.identity
            or os.path.lexists(self.state / "maintenance.json")
        ):
            raise BackupError("The active release, original installation or lock changed.")

    def read_generation(self, state, saved, expected):
        self.check_installation()
        if state != self.state:
            raise BackupError("The registered installation changed.")
        self.check_bootstrap(configuration_digest(saved["bootstrap"]))
        if expected is None:
            if os.path.lexists(state / CURRENT):
                raise BackupError("The registered site now selects another release.")
            return None
        pointer = json.loads(read_private(state / CURRENT))
        if pointer != expected:
            raise BackupError("The release record does not select the active generation.")
        data, directory = _generation_files(state, saved, pointer)
        if directory.st_dev != self.identity[1] or data["directory_identity"] != [
            self.original[1],
            directory.st_ino,
        ]:
            raise BackupError("The original generation directory or release changed.")
        return data

    @abstractmethod
    def generation(self, state, saved):
        """Return only the release selected by the trusted record."""

    def registered_site(self, state, saved, generation):
        if self.generation(state, saved) != generation:
            raise BackupError("The active release changed during backup.")
        return self.original[:3]

    def check_bootstrap(self, digest):
        private_directory(self.bootstrap)
        directory = self.bootstrap.stat()
        lock = (self.bootstrap / "bootstrap.lock").lstat()
        private(lock)
        original = json.loads(read_private(self.bootstrap / "identity.json"))
        bound = json.loads(read_private(self.bootstrap / "state.json"))
        if (
            directory.st_dev != self.identity[1]
            or lock.st_dev != directory.st_dev
            or not os.path.samestat(lock, self.lock)
            or type(original.get("schema")) is not int
            or original
            != {
                "schema": 1,
                "configuration": digest,
                "device": self.original[1],
                "inode": directory.st_ino,
            }
            or type(bound.get("schema")) is not int
            or bound.get("bound") is not True
            or bound != {"schema": 1, "bound": True}
        ):
            raise BackupError("The original bound initialization directory or lock changed.")


class NfsBackup(NfsSite):
    """A version 1 source needs a separately trusted completed release record."""

    def __init__(self, state, mount, source, record, digest):
        require_digest(digest)
        private_directory(record.parent)
        self.record, self.digest = record, digest
        self.operation = self._operation()
        super().__init__(state, mount, source, self.operation["identity"])

    def _operation(self):
        raw = read_private(self.record)
        if hashlib.sha256(raw).hexdigest() != self.digest:
            raise BackupError("The original release record differs from its trusted digest.")
        operation = json.loads(raw)
        transition = operation["transition"]
        result = transition["result"]
        if (
            operation["schema"] != 2
            or operation["phase"] != "frozen"
            or transition["decision"] != "target"
            or result["phase"] != "active"
            or result["operation"] != operation["id"]
            or not transition["target"]
        ):
            raise BackupError("A completed release is required for this backup source.")
        return operation

    def generation(self, state, saved):
        if self._operation() != self.operation:
            raise BackupError("The registered installation changed.")
        transition = self.operation["transition"]
        data = self.read_generation(state, saved, transition["target"])
        if (
            data["installation_sha256"] != self.operation["installation"]
            or data["source_operation"] != self.operation["id"]
            or data["project"] != transition["result"]["project"]
            or data["release_sha256"] != transition["sha256"]
        ):
            raise BackupError("The original generation directory or release changed.")
        return data


class PinnedNfsSite(NfsSite):
    """A version 2 source pins the export and both locks at registration."""

    @classmethod
    def register(cls, state, locked, mount, source):
        identity = mount_identity(state, mount, source)
        bootstrap = state / "bootstrap"
        pointer = state / CURRENT
        record = {
            "mount": str(mount),
            "source": source,
            "installation": locked(),
            "bootstrap": bootstrap.lstat().st_ino,
            "lock": (bootstrap / "bootstrap.lock").lstat().st_ino,
            "current": json.loads(read_private(pointer)) if os.path.lexists(pointer) else None,
        }
        site = cls(state, record)
        if site.identity != identity or site.original[1] != identity[1]:
            raise BackupError("The NFS mount changed during registration.")
        return site

    def __init__(self, state, record):
        if (
            type(record) is not dict
            or set(record) != {"mount", "source", "installation", "bootstrap", "lock", "current"}
            or type(record["mount"]) is not str
            or type(record["source"]) is not str
            or any(type(record[k]) is not int or record[k] < 0 for k in ("bootstrap", "lock"))
            or (record["current"] is not None and type(record["current"]) is not dict)
        ):
            raise BackupError("Invalid NFS backup registration.")
        self.record = record
        super().__init__(state, Path(record["mount"]), record["source"], record["installation"])

    def check_bootstrap(self, digest):
        super().check_bootstrap(digest)
        if (
            self.bootstrap.lstat().st_ino != self.record["bootstrap"]
            or self.lock.st_ino != self.record["lock"]
        ):
            raise BackupError("The registered initialization directory or lock changed.")

    def generation(self, state, saved):
        return self.read_generation(state, saved, self.record["current"])


class BoundBackupState:
    """Only read an already bound cluster. This object cannot initialize or bind one."""

    def __init__(self, nfs, digest):
        self.nfs, self.digest = nfs, digest
        self.guard = None

    @contextmanager
    def locked(self):
        with locked_directory(self.nfs.bootstrap, lock_name="bootstrap.lock") as locked:
            self.guard = locked
            try:
                self.check()
                yield self
                self.check()
            finally:
                self.guard = None

    def check(self):
        if self.guard is None:
            raise BackupError("The original bootstrap lock is required.")
        self.guard()
        self.nfs.check_installation()
        self.nfs.check_bootstrap(self.digest)
        return True
