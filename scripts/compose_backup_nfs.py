"""Read an upgraded site's registered backup source after a verified NFS remount."""

import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path

from core.compose_bootstrap import configuration_digest
from judge.container_journal import private
from scripts.compose_backup_archive import BackupError, private_directory, require_digest
from scripts.compose_generation import CURRENT, _generation_files
from scripts.compose_upgrade_resources import locked_directory
from scripts.prepare_compose import read_private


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
        path = Path(fields[4])
        if mount in path.parents and (state.is_relative_to(path) or path.is_relative_to(state)):
            raise BackupError("Unexpected nested mount in the backup installation.")
        if (
            path == mount
            and kind in ("nfs", "nfs4")
            and origin == source
            and fields[2:4] == [number, "/"]
        ):
            matches.append(fields[0])
    if len(matches) != 1 or mount.stat().st_dev != device:
        raise BackupError("The original NFS export or its mount point changed.")
    return matches[0], device


class NfsBackup:
    """Keep live mount checks separate from the signed-off pre-reboot identities."""

    def __init__(self, state, mount, source, record, digest):
        require_digest(digest)
        private_directory(record.parent)
        self.state = state
        self.mount, self.source = mount, source
        self.record, self.digest = record, digest
        self.identity = mount_identity(state, mount, source)
        self.bootstrap = state / "bootstrap"
        self.lock = (self.bootstrap / "bootstrap.lock").lstat()
        private(self.lock)
        self.operation = self._operation()

    def _operation(self):
        raw = read_private(self.record)
        if hashlib.sha256(raw).hexdigest() != self.digest:
            raise BackupError("The original release record differs from its trusted digest.")
        operation = json.loads(raw)
        transition = operation["transition"]
        result = transition["result"]
        original = operation["identity"]
        _, device = self.identity
        private_directory(self.state)
        directory = self.state.lstat()
        lock = (self.state / "prepare.lock").lstat()
        private(lock)
        if (
            operation["schema"] != 2
            or operation["phase"] != "frozen"
            or transition["decision"] != "target"
            or result["phase"] != "active"
            or result["operation"] != operation["id"]
            or len(original) != 5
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
        return operation

    def generation(self, state, saved):
        if state != self.state or self._operation() != self.operation:
            raise BackupError("The registered installation changed.")
        pointer = json.loads(read_private(state / CURRENT))
        transition = self.operation["transition"]
        if pointer != transition["target"]:
            raise BackupError("The release record does not select the active generation.")
        data, directory = _generation_files(state, saved, pointer)
        if (
            directory.st_dev != self.identity[1]
            or data["directory_identity"] != [self.operation["identity"][1], directory.st_ino]
            or data["installation_sha256"] != self.operation["installation"]
            or data["source_operation"] != self.operation["id"]
            or data["project"] != transition["result"]["project"]
            or data["release_sha256"] != transition["sha256"]
        ):
            raise BackupError("The original generation directory or release changed.")
        self.check_bootstrap(configuration_digest(saved["bootstrap"]))
        return data

    def registered_site(self, state, saved, generation):
        if self.generation(state, saved) != generation:
            raise BackupError("The active release changed during backup.")
        return self.operation["identity"][:3]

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
                "device": self.operation["identity"][1],
                "inode": directory.st_ino,
            }
            or type(bound.get("schema")) is not int
            or bound.get("bound") is not True
            or bound != {"schema": 1, "bound": True}
        ):
            raise BackupError("The original bound initialization directory or lock changed.")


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
        self.nfs.check_bootstrap(self.digest)
        return True
