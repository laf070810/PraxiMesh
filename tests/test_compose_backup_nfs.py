"""Real private records and locks, with synthetic mountinfo and daemon observations."""

import json
import os
import uuid
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.compose_bootstrap import configuration_digest
from core.compose_bootstrap_state import InstallationState
from scripts import compose_backup_nfs as nfs
from scripts import compose_backup_source as source
from scripts import compose_encrypted_backup as encrypted
from scripts import compose_postgres_backup as physical
from scripts.compose_generation import current_generation
from scripts.compose_postgres_backup import BackupError
from scripts.deploy_database import DeploymentDatabase, DeploymentDatabaseError
from scripts.prepare_compose import make_installation
from scripts.release import sha256


def write(path, data):
    path.write_text(json.dumps(data))
    path.chmod(0o600)
    return sha256(path)


@pytest.fixture
def site(tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    state = tmp_path / "site"
    state.mkdir(mode=0o700)
    device = state.stat().st_dev
    old = device + 1
    number = f"{os.major(device)}:{os.minor(device)}"
    mount = f"107 23 {number} / {tmp_path} rw - nfs4 server:/export rw"
    rows = [f"23 1 0:8 / {tmp_path} rw - autofs systemd-1 rw", mount]
    read = Path.read_text

    def read_mountinfo(path, *args, **kwargs):
        if path == Path("/proc/self/mountinfo"):
            return "\n".join(rows)
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_mountinfo)
    saved = make_installation(
        SimpleNamespace(
            state=state,
            release=tmp_path / "initial",
            sha256="b" * 64,
            port=8000,
            postgres_port=8001,
            bind="127.0.0.1",
            ai=False,
            gpu=None,
            empty=False,
        ),
        {"source_id": "c" * 64, "judge": {"bundle_sha256": "d" * 64}},
        SimpleNamespace(path="example", identity=(5, 19)),
        {"ID": "original"},
    )
    installation = write(state / "installation.json", saved)
    write(state / "prepared.json", {"schema": 1, "installation": installation})
    lock = state / "prepare.lock"
    lock.touch(mode=0o600)
    bootstrap = state / "bootstrap"
    bootstrap.mkdir(mode=0o700)
    (bootstrap / "bootstrap.lock").touch(mode=0o600)
    identity = {
        "schema": 1,
        "configuration": configuration_digest(saved["bootstrap"]),
        "device": old,
        "inode": bootstrap.stat().st_ino,
    }
    write(bootstrap / "identity.json", identity)
    write(bootstrap / "state.json", {"schema": 1, "bound": True})
    uid = uuid.uuid4()
    directory = state / "generations" / str(uid)
    directory.mkdir(parents=True, mode=0o700)
    generation = {
        "schema": 1,
        "id": str(uid),
        "site": saved["bootstrap"]["site_id"],
        "project": "px-" + saved["bootstrap"]["instance"] + "-g" + uid.hex[:12],
        "release": str(tmp_path / "release"),
        "source_operation": "upgrade",
        "release_sha256": "a" * 64,
        "model_sha256": write(directory / "compose.json", {}),
        "installation_sha256": installation,
        "directory_identity": [old, directory.stat().st_ino],
        "web_port": 8000,
        "postgres_port": 8001,
        "postgres": {
            "container": "b" * 64,
            "volume": "c" * 64,
            "name": "px-pg-restore-" + "a" * 32,
            "pgdata": "/var/lib/postgresql/data/cluster",
        },
    }
    pointer = {
        "schema": 1,
        "id": str(uid),
        "sha256": write(directory / "generation.json", generation),
    }
    write(state / "current-release.json", pointer)
    operation = {
        "schema": 2,
        "id": "upgrade",
        "phase": "frozen",
        "system_identifier": "123456789",
        "installation": installation,
        "identity": [str(state), old, state.stat().st_ino, old, lock.stat().st_ino],
        "transition": {
            "result": {"phase": "active", "operation": "upgrade", "project": generation["project"]},
            "decision": "target",
            "target": pointer,
            "sha256": generation["release_sha256"],
        },
    }
    record = tmp_path / "release.json"
    options = (tmp_path, "server:/export", record, write(record, operation))
    return SimpleNamespace(
        state=state,
        saved=saved,
        options=options,
        rows=rows,
        operation=operation,
        lock=lock,
        bootstrap=bootstrap,
        identity=identity,
        generation=generation,
        directory=directory,
    )


def test_only_the_backup_reader_can_use_the_remounted_generation(site):
    registered = nfs.NfsBackup(site.state, *site.options)
    assert registered.generation(site.state, site.saved) == site.generation
    assert (
        registered.registered_site(site.state, site.saved, site.generation)
        == (site.operation["identity"][:3])
    )
    digest = site.identity["configuration"]
    readonly = nfs.BoundBackupState(registered, digest)
    with pytest.raises(BackupError, match="lock"):
        readonly.check()
    with readonly.locked():
        assert readonly.check()
        assert not hasattr(readonly, "bind")
        with pytest.raises(BlockingIOError), InstallationState(site.bootstrap, digest).locked():
            pytest.fail("Bootstrap lock did not exclude a second operation")
    with pytest.raises(DeploymentDatabaseError), InstallationState(site.bootstrap, digest).locked():
        pytest.fail("Initialization must still require the original device")
    with pytest.raises(ValueError, match="binding"):
        current_generation(site.state, site.saved)
    assert json.loads((site.bootstrap / "identity.json").read_text()) == site.identity


@pytest.mark.parametrize(
    "change",
    [
        "server",
        "export",
        "nested",
        "root",
        "type",
        "mount",
        "record",
        "old-lock",
        "decision",
        "result",
        "operation",
        "wrong-device",
        "installation",
        "pointer",
        "directory",
        "model",
        "bootstrap",
        "unbound",
        "maintenance",
    ],
)
def test_original_records_and_single_mount_required_before_docker(site, change, monkeypatch):
    mount, export, path, digest = site.options
    if change == "server":
        export = "another:/export"
    elif change == "export":
        export = "server:/unexpected"
    elif change == "nested":
        site.rows.append(f"109 107 0:8 / {site.directory} rw - tmpfs tmpfs rw")
    elif change == "root":
        site.rows[1] = site.rows[1].replace(" / ", " /bind ")
    elif change == "type":
        site.rows[1] = site.rows[1].replace("nfs4", "ext4")
    elif change == "mount":
        mount = mount.parent
    elif change == "record":
        digest = "0" * 64
    elif change == "old-lock":
        site.lock.rename(site.lock.with_suffix(".old"))
        site.lock.touch(mode=0o600)
    elif change == "pointer":
        write(site.state / "current-release.json", {})
    elif change == "directory":
        old = site.directory.rename(site.state / "old")
        site.directory.mkdir(mode=0o700)
        for child in old.iterdir():
            child.rename(site.directory / child.name)
    elif change == "model":
        write(site.directory / "compose.json", {"changed": True})
    elif change == "bootstrap":
        write(site.bootstrap / "identity.json", site.identity | {"inode": 1})
    elif change == "unbound":
        write(site.bootstrap / "state.json", {"schema": 1, "bound": False})
    elif change == "maintenance":
        (site.state / "maintenance.json").touch()
    else:
        operation = site.operation
        if change == "decision":
            operation["transition"]["decision"] = "source"
        elif change == "result":
            operation["transition"]["result"]["phase"] = "recovered"
        elif change == "operation":
            operation["id"] = operation["transition"]["result"]["operation"] = "other"
        elif change == "wrong-device":
            operation["identity"][1] = operation["identity"][3] = 0
        elif change == "installation":
            operation["installation"] = "0" * 64
        digest = write(path, operation)
    monkeypatch.setattr(encrypted, "load_source", lambda *a, **k: pytest.fail("source opened"))
    with pytest.raises(ValueError):
        encrypted.capture(
            site.state,
            site.state.parent,
            10,
            path,
            "b" * 64,
            nfs_options=(mount, export, path, digest),
        )


@pytest.mark.parametrize("change", ["lock", "remount", "release"])
def test_second_change_during_backup_rejected(site, change):
    registered = nfs.NfsBackup(site.state, *site.options)
    if change == "remount":
        site.rows[1] = site.rows[1].replace("107 ", "108 ", 1)
    elif change == "lock":
        lock = site.bootstrap / "bootstrap.lock"
        lock.rename(site.state / "old-lock")
        lock.touch(mode=0o600)
    else:
        write(site.options[2], {})
    with pytest.raises(BackupError):
        registered.generation(site.state, site.saved)


def test_source_is_mandatory_and_must_identify_the_original_cluster(site, monkeypatch):
    with pytest.raises(BackupError, match="both trusted"):
        encrypted.capture(site.state, site.state.parent, 10, nfs_options=site.options)
    nfs_site = nfs.NfsBackup(site.state, *site.options)
    record = site.state.parent / "registration.json"
    digest = write(record, {"source": "1" * 64, "system_identifier": "222", "schema": 1})
    monkeypatch.setattr(source, "LocalEngine", lambda path: pytest.fail("Docker opened"))
    with pytest.raises(BackupError, match="cluster"):
        source.load_source(site.state, site.saved, site.generation, record, digest, nfs=nfs_site)


@pytest.mark.parametrize("remount", [False, True])
def test_capture_rechecks_the_original_volume_and_mount_after_copy(site, monkeypatch, remount):
    root = site.state.parent
    registration = root / "source.json"
    cluster = site.operation["system_identifier"]
    fingerprint = "a" * 64
    digest = write(registration, {"source": fingerprint, "system_identifier": cluster, "schema": 1})
    endpoint = ("database-id", "start", 8001)
    engine = SimpleNamespace(identity=(5, 20))

    def inspect(state, saved, generation, current_engine, mount):
        assert current_engine is engine
        assert mount.registered_site(state, saved, generation) == site.operation["identity"][:3]
        return source.Observation(fingerprint, {}, endpoint, None)

    def copy(current_engine, identifier, config, timeout, stream):
        assert identifier == endpoint[0] and current_engine is engine
        # pg_basebackup writes directly to the inherited file descriptor.
        os.write(stream.fileno(), b"synthetic PostgreSQL data")
        if remount:
            site.rows[1] = site.rows[1].replace("107 ", "108 ", 1)

    monkeypatch.setattr(source, "LocalEngine", lambda socket: engine)
    monkeypatch.setattr(source, "_observe", inspect)
    monkeypatch.setattr(physical, "postgres_instance", lambda *args: endpoint)
    monkeypatch.setattr(physical, "copy_cluster", copy)
    monkeypatch.setattr(
        physical, "cluster_identity", lambda app: cluster if app.state.check() else ""
    )
    monkeypatch.setattr(DeploymentDatabase, "operation_lock", lambda db: nullcontext())
    arguments = (site.state, root, 30, registration, digest)
    if remount:
        with pytest.raises(BackupError):
            encrypted.capture(*arguments, nfs_options=site.options)
        assert not (root / "snapshot.tar").exists()
        assert not (root / "recovery.json").exists()
    else:
        _, identity, registered = encrypted.capture(*arguments, nfs_options=site.options)
        assert identity == ("original", (5, 20))
        registered.confirm(site.state, registration, digest)
        assert json.loads((root / "recovery.json").read_text())["system_identifier"] == cluster
        assert (root / "snapshot.tar").is_file()
