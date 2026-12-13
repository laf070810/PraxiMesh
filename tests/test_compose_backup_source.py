"""A source registered with the original daemon is valid only for read-only backups."""

import copy
import json
import os
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from core.compose_bootstrap import configuration_digest
from core.compose_bootstrap_state import InstallationState, initialize
from scripts import compose_backup_nfs as nfs
from scripts import compose_backup_source as source
from scripts import compose_postgres_backup as physical
from scripts.compose_postgres_backup import BackupError
from scripts.release import sha256


@pytest.fixture
def installed(tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    state, storage = tmp_path / "site", tmp_path / "data"
    state.mkdir(mode=0o700)
    storage.mkdir()
    (state / "prepare.lock").touch(mode=0o600)
    saved = {
        "state": str(state),
        "ai": True,
        "socket_identity": [5, 19],
        "engine_id": "original",
        "socket": str(tmp_path / "docker.sock"),
        "bootstrap": {"instance": "c123456789abc", "site_id": "a" * 32},
        "web_secret": "never-include-this",
    }
    info = {"ID": "original", "DockerRootDir": str(storage), "Driver": "original-driver"}
    peer = {
        "peer": [os.getpid(), os.getuid(), os.getgid()],
        "version": "original",
        "oom_score_adj": 0,
        "start_ticks": 1,
        "socket": [5, 19],
    }
    instance = "px-c123456789abc"
    containers, volumes = {}, {}
    for role, dest, suffix in (
        ("web", "/ai", "ai"),
        ("postgres", "/var/lib/postgresql/data", "database"),
    ):
        name = instance + "-" + role
        volume = instance + "-" + suffix
        path = storage / volume
        path.mkdir()
        volumes[volume] = {
            "Name": volume,
            "Mountpoint": str(path),
            "Driver": "local",
            "CreatedAt": "original",
            "Labels": {"site": saved["bootstrap"]["site_id"]},
            "Options": {},
        }
        containers[name] = {
            "Id": ("1" if role == "web" else "2") * 64,
            "Name": "/" + name,
            "Image": "original-" + role,
            "Config": {"Env": ["SECRET=do-not-print"]},
            "HostConfig": {"Dns": None, "DnsOptions": None, "DnsSearch": None, "CapAdd": None},
            "State": {"Running": True, "StartedAt": "first", "Paused": False, "Restarting": False},
            "Mounts": [
                {
                    "Destination": dest,
                    "Type": "volume",
                    "Source": str(path),
                    "Name": volume,
                    "RW": True,
                }
            ],
        }

    def run(kind, action, name):
        assert action == "inspect"
        data = {"container": containers, "volume": volumes}[kind][name]
        return SimpleNamespace(stdout=json.dumps([data]).encode())

    engine = SimpleNamespace(
        path=tmp_path / "docker.sock", verify=lambda: info, run=run, identity=(5, 19)
    )
    db_calls = []
    db = SimpleNamespace(operation_lock=nullcontext)

    def postgres(*_):
        obj = containers[instance + "-postgres"]
        return obj["Id"], obj["State"]["StartedAt"], 15432

    def cluster(site):
        db_calls.append(site)
        return "123456789"

    class Services:
        snapshot = staticmethod(source.SiteServices.snapshot)
        hashes = {"web": "expected"}
        model = {"services": {"web": {}}}

        def __init__(self, *a, **kw):
            pass

        def inspect(self, identifier):
            web = containers[instance + "-web"]
            assert identifier == web["Id"]
            return web

        def validate_member(self, web, role, model, digest):
            assert role == "web" and digest == self.hashes["web"]

    for module in (source, physical):
        monkeypatch.setattr(module, "LocalEngine", lambda path: engine)
        monkeypatch.setattr(module, "prepared_installation", lambda path: (saved, b"private", {}))
        monkeypatch.setattr(module, "cluster_identity", cluster)
        monkeypatch.setattr(module, "postgres_instance", postgres)
        monkeypatch.setattr(
            module,
            "Bootstrap",
            lambda spec, **kw: SimpleNamespace(
                database=db,
                spec=spec,
                state=SimpleNamespace(locked=nullcontext, check=lambda: True),
            ),
        )
    monkeypatch.setattr(source, "SiteServices", Services)
    monkeypatch.setattr(source, "observe_daemon", lambda e: copy.deepcopy(peer))
    return SimpleNamespace(
        state=state,
        saved=saved,
        info=info,
        engine=engine,
        peer=peer,
        db_calls=db_calls,
        record=tmp_path / "source.json",
        web=containers[instance + "-web"],
        pg=containers[instance + "-postgres"],
        volume=volumes[instance + "-database"],
        tutor=volumes[instance + "-ai"],
    )


def register_and_restart(site):
    digest = source.pin_source(site.state, site.record)["source_sha256"]
    assert sha256(site.record) == digest
    assert site.record.stat().st_mode & 0o777 == 0o600
    assert b"do-not-print" not in site.record.read_bytes()
    assert b"never-include-this" not in site.record.read_bytes()
    site.db_calls.clear()
    site.engine.identity = (5, 20)
    site.peer.update(start_ticks=2, socket=[5, 20])
    site.web["State"]["StartedAt"] = site.pg["State"]["StartedAt"] = "second"
    return digest


def test_restart_accepts_only_previously_registered_source(installed):
    s = installed
    digest = register_and_restart(s)
    with pytest.raises(BackupError, match="original Docker"):
        physical.backup(s.state, s.state.parent / "db.tar", 40)
    with pytest.raises(BackupError, match="original Docker"):
        source.pin_source(s.state, s.state.parent / "another.json")
    granted = source.load_source(s.state, s.saved, None, s.record, digest)
    granted.check(s.state, s.saved, None)
    granted.confirm(s.state, s.record, digest)
    assert granted.web_id == s.web["Id"] and granted.cluster == "123456789"
    assert not s.db_calls
    assert s.saved["socket_identity"] == [5, 19]


@pytest.fixture
def nfs_installation(installed, monkeypatch):
    s = installed
    s.mount = s.state.parent
    s.export = "files:/projects"
    s.mount_id = 100
    bootstrap = s.state / "bootstrap"
    digest = configuration_digest(s.saved["bootstrap"])
    initialize(bootstrap, digest)
    with InstallationState(bootstrap, digest).locked() as binding:
        binding.bind()

    def mounted(state, mount, export):
        if mount != s.mount or export != s.export or state != s.state:
            raise BackupError("Wrong export")
        return s.mount_id, state.stat().st_dev

    monkeypatch.setattr(nfs, "mount_identity", mounted)
    return s


@pytest.mark.parametrize("ai", [False, True])
def test_register_nfs_without_an_upgrade_then_restart(nfs_installation, ai):
    s = nfs_installation
    s.saved["ai"] = ai
    options = {"nfs_mount": s.mount, "nfs_source": s.export}
    registered = source.pin_source(s.state, s.record, **options)
    digest = registered["source_sha256"]
    assert sha256(s.record) == digest
    assert s.record.stat().st_mode & 0o777 == 0o600
    assert not any(v in s.record.read_text() for v in ("do-not-print", "never-include-this"))
    data = json.loads(s.record.read_bytes())
    assert data["schema"] == 2 and data["nfs"]["current"] is None
    assert data["nfs"]["lock"] == (s.state / "bootstrap/bootstrap.lock").stat().st_ino
    assert data["nfs"]["installation"][-1] == (s.state / "prepare.lock").stat().st_ino
    s.db_calls.clear()
    s.mount_id += 1
    s.engine.identity = (5, 20)
    s.peer.update(start_ticks=2, socket=[5, 20])
    s.web["State"]["StartedAt"] = s.pg["State"]["StartedAt"] = "second"
    bound = source.load_source(s.state, s.saved, None, s.record, digest)
    bound.confirm(s.state, s.record, digest)
    with pytest.raises(BackupError, match="original Docker"):
        source.pin_source(s.state, s.mount / "new.json", **options)
    s.pg["Id"] = "f" * 64
    with pytest.raises(BackupError, match="registered source"):
        source.load_source(s.state, s.saved, None, s.record, digest)
    s.mount_id += 1
    with pytest.raises(BackupError):
        bound.check(s.state, s.saved, None)
    assert not s.db_calls


@pytest.mark.parametrize("change", ["mount", "export", "partial", "lock", "remount"])
def test_bad_nfs_registration_never_publishes(nfs_installation, change, monkeypatch):
    s = nfs_installation
    options = {"nfs_mount": s.mount, "nfs_source": s.export}
    if change == "mount":
        options["nfs_mount"] = s.mount.parent
    elif change == "export":
        options["nfs_source"] = "files:/unknown"
    elif change == "partial":
        del options["nfs_source"]
    else:

        def changed_cluster(site):
            if change == "remount":
                s.mount_id += 1
            else:
                lock = s.state / "bootstrap/bootstrap.lock"
                lock.rename(lock.with_suffix(".previous"))
                lock.touch(mode=0o600)
            return "123456789"

        monkeypatch.setattr(source, "cluster_identity", changed_cluster)
    with pytest.raises(BackupError):
        source.pin_source(s.state, s.record, **options)
    assert not s.record.exists()


def test_source_record_must_still_match_when_publishing(installed):
    s = installed
    digest = register_and_restart(s)
    bound = source.load_source(s.state, s.saved, None, s.record, digest)
    s.record.write_bytes(b"unrelated")
    with pytest.raises(BackupError, match="record changed"):
        bound.confirm(s.state, s.record, digest)


def test_source_without_ai_does_not_need_a_web_container(installed):
    s = installed
    s.saved["ai"] = False
    s.web["State"]["Running"] = False
    digest = register_and_restart(s)
    bound = source.load_source(s.state, s.saved, None, s.record, digest)
    bound.confirm(s.state, s.record, digest)
    with pytest.raises(BackupError, match="tutor"):
        _ = bound.web_id


def test_restart_preserves_only_the_two_empty_dns_representations(installed):
    s = installed
    digest = register_and_restart(s)
    for container in (s.web, s.pg):
        container["HostConfig"].update(Dns=[], DnsOptions=[], DnsSearch=[])
    checked = source.load_source(s.state, s.saved, None, s.record, digest)
    checked.check(s.state, s.saved, None)
    for key in ("Dns", "DnsOptions", "DnsSearch"):
        s.web["HostConfig"][key] = ["changed"]
        with pytest.raises(BackupError):
            source.load_source(s.state, s.saved, None, s.record, digest)
        del s.web["HostConfig"][key]
        with pytest.raises(BackupError):
            source.load_source(s.state, s.saved, None, s.record, digest)
        s.web["HostConfig"][key] = []
    s.pg["HostConfig"]["CapAdd"] = []
    with pytest.raises(BackupError):
        source.load_source(s.state, s.saved, None, s.record, digest)


@pytest.mark.parametrize(
    "change",
    [
        "digest",
        "daemon",
        "operator",
        "executable",
        "version",
        "release",
        "volume",
        "web",
        "postgres",
        "image",
        "mount",
        "environment",
        "tutor",
        "maintenance",
        "storage",
    ],
)
def test_replaced_source_rejected_before_database_access(installed, change, monkeypatch):
    s = installed
    digest = register_and_restart(s)
    if change == "digest":
        digest = "0" * 64
        monkeypatch.setattr(
            source, "LocalEngine", lambda path: pytest.fail("unexpected Docker call")
        )
    elif change == "daemon":
        s.info["ID"] = "replacement"
    elif change == "operator":
        s.peer["peer"][2] += 1
    elif change == "executable":
        monkeypatch.setattr(source, "sha256", lambda p: "3" * 64)
    elif change == "version":
        s.peer["version"] = "different"
    elif change == "release":
        s.saved["release_sha256"] = "b" * 64
    elif change == "volume":
        s.volume["CreatedAt"] = "replacement"
    elif change == "tutor":
        s.tutor["Labels"] = {}
    elif change == "web":
        s.web["Id"] = "4" * 64
    elif change == "postgres":
        s.pg["Id"] = "5" * 64
    elif change == "mount":
        s.pg["Mounts"][0]["Source"] = "/another"
    elif change == "environment":
        s.web["Config"]["Env"] = []
    elif change == "image":
        s.web["Image"] = "new"
    elif change == "maintenance":
        (s.state / "maintenance.json").touch()
    elif change == "storage":
        old = s.state.parent / "data"
        old.rename(old.with_name("original"))
        old.mkdir()
        for v in (s.volume, s.tutor):
            (old / v["Name"]).mkdir()
    with pytest.raises(BackupError):
        source.load_source(s.state, s.saved, None, s.record, digest)
    assert not s.db_calls


@pytest.mark.parametrize("change", ["web", "postgres", "daemon", "cluster"])
def test_a_second_restart_within_the_backup_must_not_authorize_a_copy(
    installed, monkeypatch, change
):
    s = installed
    digest = register_and_restart(s)
    bound = source.load_source(s.state, s.saved, None, s.record, digest)
    if change == "cluster":
        monkeypatch.setattr(physical, "cluster_identity", lambda site: "22222222")
    elif change == "daemon":
        s.peer["start_ticks"] += 1
    else:
        (s.web if change == "web" else s.pg)["State"]["StartedAt"] = "third"
    monkeypatch.setattr(physical, "copy_cluster", lambda *a: pytest.fail("unexpected copy"))
    with pytest.raises(BackupError):
        physical.backup(s.state, s.state.parent / "db.tar", 40, source=bound)
