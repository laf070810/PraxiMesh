"""Identify a previously verified PostgreSQL backup source across a Docker restart."""

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from core.compose_bootstrap import Bootstrap
from judge.container_service import HEX_ID, LocalEngine
from scripts.compose_backup_archive import private_directory, require_digest
from scripts.compose_backup_nfs import NfsBackup, NfsSite, PinnedNfsSite
from scripts.compose_generation import current_generation
from scripts.compose_postgres_backup import (
    BackupError,
    cluster_identity,
    postgres_instance,
    prepared_installation,
)
from scripts.compose_site_services import SiteServices
from scripts.compose_upgrade_resources import locked_directory
from scripts.deploy_database import write_private_backup
from scripts.deploy_gpu_oom import observe_daemon
from scripts.prepare_compose import read_private
from scripts.release import sha256

SOURCE_FIELDS = {
    1: {"schema", "source", "system_identifier"},
    2: {"schema", "source", "system_identifier", "nfs"},
}


def _digest(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _directory(path):
    path = Path(path)
    if not path.is_absolute() or path.resolve() != path or not path.is_dir():
        raise BackupError("Cannot confirm the original Docker storage directory.")
    info = path.lstat()
    return [str(path), info.st_dev, info.st_ino]


def _backup_runtime(info):
    # Docker restores an unset DNS list as [] after daemon restart. Only
    # normalize these three empty lists here, never deployment snapshots.
    host = info["HostConfig"].copy()
    for key in ("Dns", "DnsOptions", "DnsSearch"):
        if host.get(key) == []:
            host[key] = None
    return SiteServices.snapshot(info | {"HostConfig": host})["runtime"]


def _container(engine, name, destination, volume):
    info = json.loads(engine.run("container", "inspect", name).stdout)[0]
    identifier = info["Id"]
    status = info["State"]
    if (
        not HEX_ID.fullmatch(identifier)
        or info["Name"] != "/" + name
        or not status["Running"]
        or status["Paused"]
        or status["Restarting"]
    ):
        raise BackupError("The registered backup container is not running.")
    data = json.loads(engine.run("volume", "inspect", volume).stdout)[0]
    mounts = [m for m in info["Mounts"] if m["Destination"] == destination]
    if (
        len(mounts) != 1
        or mounts[0]["Type"] != "volume"
        or mounts[0]["Name"] != volume
        or data["Name"] != volume
        or mounts[0]["Source"] != data["Mountpoint"]
    ):
        raise BackupError("The registered backup volume changed.")
    stable = {
        "id": identifier,
        "image": info["Image"],
        "runtime": _backup_runtime(info),
        "volume": {k: data[k] for k in ("Name", "Driver", "CreatedAt", "Labels", "Options")},
        "directory": _directory(data["Mountpoint"]),
    }
    return stable, (identifier, status["StartedAt"])


@dataclass(frozen=True, repr=False)
class Observation:
    # Only the fingerprint is expected to survive a daemon restart.
    fingerprint: str
    peer: dict
    postgres: tuple[str, str, int]
    web: tuple[str, str] | None


def _observe(state, saved, generation, engine, nfs=None):
    """No database connection or container exec until the pinned source matches."""
    info = engine.verify()
    if (
        info["ID"] != saved["engine_id"]
        or str(engine.path) != saved["socket"]
        or os.path.lexists(state / "maintenance.json")
    ):
        raise BackupError("The site is in maintenance or the original Docker engine is missing.")
    peer = observe_daemon(engine)
    root = Path(info["DockerRootDir"])
    if root.lstat().st_uid != os.getuid():
        raise BackupError("Unexpected Docker storage owner.")
    spec = saved["bootstrap"]
    initial = "px-" + spec["instance"]
    project = generation["project"] if generation else initial
    volume = generation["postgres"]["volume"] if generation else project + "-database"
    pg, startup = _container(engine, project + "-postgres", "/var/lib/postgresql/data", volume)
    endpoint = postgres_instance(engine, spec, generation)
    if startup != endpoint[:2]:
        raise BackupError("The PostgreSQL service changed during inspection.")
    web = web_start = None
    if saved["ai"]:
        web, web_start = _container(engine, project + "-web", "/ai", initial + "-ai")
    site = nfs.registered_site(state, saved, generation) if nfs else _directory(state)
    identity = _digest(
        {
            "host": os.uname().nodename,
            "operator": peer["peer"][1:],
            "executable": sha256(Path("/proc", str(peer["peer"][0]), "exe")),
            "engine": [info["ID"], info["Driver"], peer["version"], peer["oom_score_adj"]],
            "storage": _directory(root),
            "site": site,
            "installation": saved,
            "generation": generation,
            "postgres": pg,
            "web": web,
        }
    )
    if observe_daemon(engine) != peer:
        raise BackupError("The Docker daemon restarted during source verification.")
    return Observation(identity, peer, endpoint, web_start)


@dataclass(frozen=True, repr=False)
class BackupSource:
    engine: LocalEngine
    observation: Observation
    cluster: str
    nfs: NfsSite | None = None

    def check(self, state, saved, generation):
        if _observe(state, saved, generation, self.engine, self.nfs) != self.observation:
            raise BackupError("The Docker process, container or volume changed during backup.")

    def confirm(self, state, path, digest):
        if hashlib.sha256(read_private(path)).hexdigest() != digest:
            raise BackupError("The source record changed during verification.")
        saved, _, _ = prepared_installation(state)
        selected = self.nfs.generation if self.nfs else current_generation
        self.check(state, saved, selected(state, saved))

    @property
    def web_id(self):
        if not self.observation.web:
            raise BackupError("This backup source did not register a tutor volume.")
        return self.observation.web[0]


def pin_source(state, output, *, nfs_mount=None, nfs_source=None):
    """Issue an operator-held record only through the original installation socket."""
    if (nfs_mount is None) != (nfs_source is None):
        raise BackupError("Provide both the NFS mount point and the server export.")
    private_directory(output.parent)
    if output.is_relative_to(state) or os.path.lexists(output):
        raise BackupError("Use a new source record outside the installation.")
    with locked_directory(state, lock_name="prepare.lock") as locked:
        saved, original, _ = prepared_installation(state)
        generation = current_generation(state, saved)
        nfs = None
        if nfs_mount is not None:
            nfs = PinnedNfsSite.register(state, locked, nfs_mount, nfs_source)
            nfs.registered_site(state, saved, generation)
        engine = LocalEngine(saved["socket"])
        if list(engine.identity) != saved["socket_identity"]:
            raise BackupError("Register the backup source before the original Docker restart.")
        observation = _observe(state, saved, generation, engine)
        if saved["ai"]:
            services = SiteServices(state, saved, engine, generation=generation)
            web = services.inspect(observation.web[0])
            services.validate_member(
                web, "web", services.model["services"]["web"], services.hashes["web"]
            )
        site = Bootstrap(saved["bootstrap"], state_directory=state / "bootstrap")
        site.database.host, site.database.port = "127.0.0.1", observation.postgres[2]
        with site.state.locked(), site.database.operation_lock():
            cluster = cluster_identity(site)
        locked()
        if (
            prepared_installation(state)[1] != original
            or current_generation(state, saved) != generation
        ):
            raise BackupError("The installation changed during registration.")
        BackupSource(engine, observation, cluster, nfs).check(state, saved, generation)
        data = {"schema": 1, "source": observation.fingerprint, "system_identifier": cluster}
        if nfs:
            data.update(schema=2, nfs=nfs.record)
        raw = (json.dumps(data, sort_keys=True) + "\n").encode()
        write_private_backup(output, lambda stream: stream.write(raw))
        return {"source_sha256": hashlib.sha256(raw).hexdigest()}


def load_source(state, saved, generation, path, expected, *, nfs=None):
    """Resolve the registered generation before connecting to the database."""
    require_digest(expected)
    private_directory(path.parent)
    raw = read_private(path)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise BackupError("The backup source record differs from its trusted digest.")
    data = json.loads(raw)
    if (
        type(data) is not dict
        or type(data.get("schema")) is not int
        or set(data) != SOURCE_FIELDS.get(data["schema"])
        or not isinstance(data["source"], str)
        or not HEX_ID.fullmatch(data["source"])
        or not isinstance(data["system_identifier"], str)
        or not re.fullmatch(r"[1-9][0-9]{0,19}", data["system_identifier"])
    ):
        raise BackupError("Invalid backup source record.")
    if data["schema"] == 2:
        if nfs is not None:
            raise BackupError("Do not combine a pinned NFS source with a release record.")
        nfs = PinnedNfsSite(state, data["nfs"])
    elif nfs and (
        not isinstance(nfs, NfsBackup)
        or nfs.operation["system_identifier"] != data["system_identifier"]
    ):
        raise BackupError("The registered cluster differs from the release record.")
    current = (nfs.generation if nfs else current_generation)(state, saved)
    if generation is not None and generation != current:
        raise BackupError("The selected generation changed before backup.")
    engine = LocalEngine(saved["socket"])
    observation = _observe(state, saved, current, engine, nfs)
    if observation.fingerprint != data["source"]:
        raise BackupError(
            "The current Docker storage, site or containers differ from the registered source."
        )
    return BackupSource(engine, observation, data["system_identifier"], nfs)
