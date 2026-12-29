"""Restoration must preserve the old data identity and allocate new host resources."""

import json
import secrets
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from core.compose_bootstrap import configuration_digest
from core.compose_bootstrap_state import InstallationState
from scripts import compose_restore_storage as storage
from scripts import restore_compose as restore
from scripts import upgrade_compose
from scripts.compose_backup_archive import BackupError
from scripts.compose_recovery_record import RecoveryRecordError, initial_runtime, write_record
from scripts.compose_upgrade_database import PASSWORDS, replacement_spec
from scripts.prepare_compose import installation_files, make_installation, read_private
from scripts.release import sha256


@pytest.fixture
def destination(tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    state, decoded = tmp_path / "receiver", tmp_path / "decoded"
    state.mkdir(mode=0o700)
    decoded.mkdir(mode=0o700)
    stage = state / "stage"
    stage.mkdir(mode=0o700)
    archive = stage / "cluster.tar"
    archive.write_bytes(b"staged cluster")
    archive.chmod(0o600)
    options = SimpleNamespace(
        state=state,
        release=tmp_path / "release",
        source_release=tmp_path / "original",
        sha256="1" * 64,
        archive_sha256="2" * 64,
        empty=False,
        bind="127.0.0.1",
        port=8000,
        postgres_port=15432,
        ai=False,
        gpu=None,
        timeout=900,
        docker_socket=str(tmp_path / "dest.sock"),
    )
    old_release = {"source_id": "3" * 64, "judge": {"bundle_sha256": "4" * 64}}
    target = {
        "source_id": "5" * 64,
        "judge": {"bundle_sha256": "6" * 64},
        "images": {"web": "a" * 64, "worker": "b" * 64},
    }
    old_engine = SimpleNamespace(path=tmp_path / "old.sock", identity=(7, 8))
    saved = make_installation(options, old_release, old_engine, {"ID": "old"})
    del options.empty  # The restore CLI gets the initialization policy from the archive.
    spec = saved["bootstrap"]
    backup = {
        "site": spec["site_id"],
        "database": f"px_{spec['instance']}_{spec['generation']}",
        "sha256": "7" * 64,
        "system_identifier": "123456789",
    }
    record = write_record(decoded / "recovery.json", saved, "8" * 64, backup)
    proof = {
        "record_sha256": record["sha256"],
        "release_sha256": "8" * 64,
        "backup_sha256": backup["sha256"],
        "ai": False,
    }
    staged = {
        **backup,
        "stage": "migrated-copy",
        "added_migrations": [],
        "source_release": proof["release_sha256"],
        "target_release": options.sha256,
        "source_backup": proof["backup_sha256"],
        "recovery_record_sha256": proof["record_sha256"],
        "counts": {"users": 3, "problems": 29, "drafts": 2, "submissions": 7},
        "data_sha256": "9" * 64,
        "backup": str(archive),
        "sha256": sha256(archive),
    }
    engine = SimpleNamespace(
        path=tmp_path / "dest.sock", identity=(1, 2), verify=lambda: {"ID": "new"}
    )
    identity = ("new", (1, 2))
    checks = []
    volume = SimpleNamespace(name="dest", confirm=lambda obj: checks.append("volume"))

    def create(obj, current, operation):
        assert obj is engine
        assert current["instance"] == spec["instance"] and current["site_id"] == spec["site_id"]
        assert configuration_digest(current) == staged.get(
            "rotated_configuration_sha256", configuration_digest(spec)
        )
        assert json.loads(read_private(state / "restore-intent.json"))["operation"] == operation
        checks.append("created")
        return volume

    def verify(socket, path, digest, timeout, *, expected_engine, new_volume):
        assert socket == engine.path and new_volume is volume and expected_engine == identity
        assert path == archive and sha256(path) == digest
        assert not (state / "installation.json").exists()
        checks.append("verified")
        return {**backup, "verified": True, **staged["counts"]}

    monkeypatch.setattr(restore, "require_empty", lambda *args: checks.append("engine"))
    monkeypatch.setattr(restore.NewVolume, "create", create)
    monkeypatch.setattr(restore, "verify_backup", verify)
    args = (
        options,
        engine,
        identity,
        decoded,
        proof,
        target,
        staged,
        lambda: checks.append("lock"),
    )
    return SimpleNamespace(
        args=args,
        saved=saved,
        options=options,
        engine=engine,
        target=target,
        staged=staged,
        proof=proof,
        state=state,
        archive=archive,
        checks=checks,
    )


@pytest.fixture
def credentials():
    return {key: secrets.token_urlsafe(48) for key in (*PASSWORDS, "application_secret")}


def test_rotation_binds_the_verified_new_cluster_and_keeps_only_new_keys(destination, credentials):
    d = destination
    d.options.rotate_secrets = True
    previous = d.saved["bootstrap"]
    spec = replacement_spec(previous, credentials)
    d.staged["rotated_configuration_sha256"] = configuration_digest(spec)
    restore.install(*d.args, credentials=credentials)
    saved = json.loads(read_private(d.state / "installation.json"))
    assert initial_runtime(saved, d.target)["source_id"] == d.target["source_id"]
    assert saved["bootstrap"] == spec
    assert all(previous["database"][k] != spec["database"][k] for k in PASSWORDS)
    assert previous["application_secret"] != spec["application_secret"]
    assert all(saved[k] != d.saved[k] for k in ("web_secret", "worker_secret"))
    assert saved["web_secret"] != saved["worker_secret"]
    record = json.loads(read_private(d.state / "restore-source.json"))
    assert record["backup_sha256"] == d.staged["sha256"]
    assert record["data_sha256"] == d.staged["data_sha256"]
    assert record["release_sha256"] == d.options.sha256
    intent = json.loads(read_private(d.state / "restore-intent.json"))
    assert intent["rotated_secrets"] is True
    assert intent["source_record_sha256"] == d.proof["record_sha256"]
    assert all(secret not in str(intent) for secret in credentials.values())
    with InstallationState(d.state / "bootstrap", configuration_digest(spec)).locked() as binding:
        assert binding.check()


@pytest.mark.parametrize("change", ["missing", "different", "unexpected", "lost_request"])
def test_rotation_requires_matching_proof_before_allocating_volumes(
    destination, credentials, change
):
    d = destination
    d.options.rotate_secrets = change != "unexpected"
    if change != "missing":
        d.staged["rotated_configuration_sha256"] = "0" * 64
    with pytest.raises(BackupError):
        restore.install(
            *d.args, credentials=None if change in ("unexpected", "lost_request") else credentials
        )
    assert not d.checks and d.archive.exists()
    assert not (d.state / "installation.json").exists()


@pytest.mark.parametrize("change", ["extra", "old", "missing", "duplicate", "short"])
def test_rotated_spec_only_accepts_distinct_fresh_secrets(destination, credentials, change):
    spec = destination.saved["bootstrap"]
    if change == "extra":
        credentials["site_id"] = "9" * 32
    elif change == "old":
        credentials["web_password"] = spec["database"]["owner_password"]
    elif change == "missing":
        del credentials["worker_password"]
    elif change == "duplicate":
        credentials["owner_password"] = credentials["web_password"]
    else:
        credentials["application_secret"] = "short"
    with pytest.raises(ValueError):
        replacement_spec(spec, credentials)


def test_recovered_site_reuses_database_and_sessions_with_new_docker_binding(
    destination, monkeypatch
):
    d = destination
    restore.install(*d.args)
    saved = json.loads(read_private(d.state / "installation.json"))
    for key in ("bootstrap", "web_secret", "worker_secret"):
        assert saved[key] == d.saved[key]
    assert saved["engine_id"] == "new" and saved["socket_identity"] == [1, 2]
    assert saved["release_sha256"] == d.options.sha256
    assert d.checks == ["engine", "lock", "created", "verified", "engine", "volume", "lock"]
    assert not d.archive.exists()
    directory = d.state / "bootstrap"
    with InstallationState(directory, configuration_digest(saved["bootstrap"])).locked() as state:
        assert state.check()
    model = installation_files(saved, d.target, d.state)
    assert b"/var/lib/postgresql/data/cluster" in model["postgres.env"]
    for name in ("web.env", "worker.env"):
        assert d.target["judge"]["bundle_sha256"].encode() in model[name]
    monkeypatch.setattr(upgrade_compose, "verify_releases", lambda *args: (d.target, {}))
    assert upgrade_compose.release_pair(saved, d.options.release, d.options.sha256)[0] == d.target
    (d.state / "restore-source.json").write_bytes(b"changed")
    with pytest.raises(RecoveryRecordError, match="digest"):
        installation_files(saved, d.target, d.state)
    with pytest.raises(RecoveryRecordError, match="digest"):
        upgrade_compose.release_pair(saved, d.options.release, d.options.sha256)


@pytest.mark.parametrize(
    "change", ["runtime", "web_secret", "worker_secret", "bootstrap", "schema"]
)
def test_restore_metadata_cannot_rebind_another_credential_or_image(destination, change):
    d = destination
    restore.install(*d.args)
    saved = json.loads(read_private(d.state / "installation.json"))
    if change == "runtime":
        d.target["source_id"] = "a" * 64
    elif change == "schema":
        saved["restore"]["schema"] = True
    elif change == "bootstrap":
        saved["bootstrap"]["initial_content"] = False
    else:
        saved[change] = "different"
    with pytest.raises(RecoveryRecordError):
        initial_runtime(saved, d.target)


@pytest.mark.parametrize("change", ["socket", "engine", "cluster", "record", "failed", "counts"])
def test_restore_failure_never_publishes_an_installation(destination, change, monkeypatch):
    d = destination
    if change == "socket":
        d.engine.identity = (11, 22)
    elif change == "engine":
        d.engine.verify = lambda: {"ID": "other"}
    elif change == "cluster":
        d.staged["system_identifier"] = "99999"
    elif change == "record":
        d.proof["record_sha256"] = "a" * 64
    else:
        result = {**d.staged, **d.staged["counts"], "verified": change != "failed", "users": 1}
        monkeypatch.setattr(restore, "verify_backup", lambda *a, **k: result)
    with pytest.raises((BackupError, RecoveryRecordError)):
        restore.install(*d.args)
    assert "created" not in d.checks or change in ("failed", "counts")
    assert d.archive.read_bytes() == b"staged cluster"
    assert not (d.state / "installation.json").exists()
    assert not (d.state / "compose.sh").exists()


@pytest.mark.parametrize(
    "change", ["added_migrations", "source_backup", "target_release", "data_sha256"]
)
def test_unchanged_application_must_pass_the_data_comparison(destination, change, monkeypatch):
    d = destination
    monkeypatch.setattr(restore, "stage", lambda options: d.staged)
    d.staged[change] = ["new"] if change == "added_migrations" else "changed"
    with pytest.raises(BackupError):
        restore.stage_copy(d.options, d.args[3], d.proof)
    assert not d.checks


@pytest.mark.parametrize("present", ["ps", "volume", "network", None])
def test_isolated_receiver_requires_no_existing_objects(present):
    def run(role, *args):
        return SimpleNamespace(stdout=b"occupied" if role == present else b"")

    engine = SimpleNamespace(run=run)
    if present:
        with pytest.raises(BackupError):
            storage.require_empty(engine)
    else:
        storage.require_empty(engine)


@pytest.mark.parametrize("problem", ["image", "gpu", None])
def test_storage_conversion_cannot_change_the_application(destination, problem, monkeypatch):
    d = destination
    source, target = object(), {}
    d.options.gpu = "requested" if problem == "gpu" else None
    monkeypatch.setattr(restore, "verify_releases", lambda *args: (source, target))
    monkeypatch.setattr(restore, "same_frozen_application", lambda *args: problem != "image")
    monkeypatch.setattr(restore, "frozen_release", lambda *args: d.checks.append("frozen"))
    if problem:
        with pytest.raises(BackupError):
            restore.same_release(d.options, d.proof["release_sha256"])
        assert not d.checks
    else:
        assert restore.same_release(d.options, d.proof["release_sha256"]) is target
        assert d.checks == ["frozen"]


@pytest.mark.parametrize(
    "problem", [None, "same_name", "path", "started", "mount", "peer", "network", "changed"]
)
def test_volume_is_pinned_before_any_backup_bytes_are_passed(tmp_path, problem):
    operation = "b" * 32
    spec = {"instance": "c" + "5" * 12, "site_id": "4" * 32}
    directory = tmp_path / "volume"
    directory.mkdir()
    name = "px-" + spec["instance"] + "-database"
    destination_path = "/var/lib/postgresql/data"
    label = "org.praximesh.restore"
    container = "8" * 64
    commands = []
    labels = {}

    def run(*args):
        commands.append(args[0])
        if args[:2] == ("volume", "create"):
            labels.update(kv.split("=", 1) for kv in args[3:-1:2])
            if problem == "same_name":
                labels[label] = "other"
            return SimpleNamespace(stdout=name.encode())
        if args[:2] == ("volume", "inspect"):
            value = {
                "Name": name,
                "Driver": "local",
                "Options": None,
                "Labels": labels,
                "Mountpoint": str(directory),
                "CreatedAt": "original",
            }
        elif args[0] == "create":
            if problem == "path":
                directory.rename(tmp_path / "old")
                directory.mkdir()
            return SimpleNamespace(stdout=container.encode())
        else:
            assert args == ("container", "inspect", container)
            value = {
                "Id": container,
                "State": {"Status": "running" if problem == "started" else "created"},
                "HostConfig": {
                    "NetworkMode": "bridge" if problem == "network" else "none",
                    "ReadonlyRootfs": True,
                    "AutoRemove": True,
                    "Privileged": False,
                    "Binds": None,
                    "CapAdd": None,
                    "CapDrop": ["ALL"],
                },
                "Config": {
                    "Labels": {label: "other" if problem == "peer" else operation},
                    "User": "postgres",
                },
                "Mounts": [
                    {
                        "Name": "other" if problem == "mount" else name,
                        "Source": str(directory),
                        "Type": "volume",
                        "Destination": destination_path,
                        "RW": True,
                    }
                ],
            }
        return SimpleNamespace(stdout=json.dumps([value]).encode())

    engine = SimpleNamespace(run=run, path=tmp_path / "docker.sock", check_socket=lambda: None)
    reached = []

    def write():
        volume = storage.NewVolume.create(engine, spec, operation)
        with volume.writer(engine, "client", ["--network=none"], destination_path) as (cmd, _):
            assert cmd[-1] == container and "start" in cmd
            reached.append(True)
            if problem == "changed":
                labels[label] = "other"

    if problem:
        with pytest.raises(BackupError):
            write()
        assert bool(reached) == (problem == "changed")
    else:
        write()
        assert reached
    assert "rm" not in commands


def test_existing_state_is_rejected_before_docker_access(tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    monkeypatch.setattr(restore, "LocalEngine", lambda *args: pytest.fail("engine access"))
    options = SimpleNamespace(
        state=tmp_path,
        bind="127.0.0.1",
        port=0,
        postgres_port=0,
        gpu=None,
        timeout=1,
        archive_sha256="1" * 64,
        sha256="2" * 64,
        work_dir=tmp_path,
    )
    with pytest.raises(BackupError, match="new destination"):
        restore.restore(options)


@pytest.mark.parametrize("change", ["owner", "daemon", "socket", None])
def test_device_wait_cannot_switch_to_another_volume(destination, change, monkeypatch):
    d = destination
    restore.install(*d.args)
    saved = json.loads(read_private(d.state / "installation.json"))
    intent = json.loads(read_private(d.state / "restore-intent.json"))
    if change == "owner":
        intent["instance"] = "other"
        (d.state / "restore-intent.json").write_text(json.dumps(intent))
    elif change == "daemon":
        d.engine.verify = lambda: {"ID": "replaced"}
    elif change == "socket":
        d.engine.identity = (7, 8)
    found = []
    monkeypatch.setattr(
        storage, "_volume_identity", lambda engine, name, labels: found.append((name, labels))
    )
    if change:
        with pytest.raises(BackupError):
            storage.confirm_restored_volumes(d.state, saved, d.engine)
        assert not found
    else:
        storage.confirm_restored_volumes(d.state, saved, d.engine)
        assert len(found) == 1 and found[0][0] == "px-" + intent["instance"] + "-database"
        assert found[0][1]["org.praximesh.restore"] == intent["operation"]


@pytest.mark.parametrize("rotate", [False, True])
def test_invalid_tutor_secret_is_not_sent_to_a_writer(tmp_path, rotate):
    path = tmp_path / "secret"
    path.write_bytes(b"x" * 64)
    path.chmod(0o600)
    digest = sha256(path)
    path.write_bytes(b"y" * 64)
    with pytest.raises(BackupError, match="credential changed"):
        storage.install_tutor(None, None, None, path, digest, rotate=rotate)


@pytest.mark.parametrize("rotate", [False, True])
def test_tutor_secret_is_only_replaced_on_request(tmp_path, monkeypatch, rotate):
    path = tmp_path / "secret"
    original = b"x" * 64
    path.write_bytes(original)
    path.chmod(0o600)
    volume = SimpleNamespace(writer=lambda *args: nullcontext((["writer"], {})))

    def send(command, **kwargs):
        assert command == ["writer"]
        assert 50 <= len(kwargs["input"]) <= 256
        assert (kwargs["input"] != original) is rotate
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(storage.subprocess, "run", send)
    storage.install_tutor(None, volume, "image", path, sha256(path), rotate=rotate)
    assert path.read_bytes() == original


@pytest.mark.parametrize("status", [17, 18])
def test_failed_destination_cannot_use_partial_verification_output(status):
    from scripts.compose_postgres_backup import verification_result

    result = SimpleNamespace(
        returncode=status,
        stdout=json.dumps(
            {"read_only": True, "database": "px_c" + "1" * 12 + "_" + "2" * 12}
        ).encode(),
    )
    with pytest.raises(BackupError, match="empty|reservations"):
        verification_result(result)


def test_restore_cli_defaults_to_a_private_unstarted_destination(monkeypatch, tmp_path, capsys):
    observed = []

    def stop(options):
        observed.append(options)
        raise RuntimeError("do not echo private input")

    args = []
    for flag in ("archive", "key-file", "state", "source-release", "release", "work-dir"):
        args.extend(["--" + flag, str(tmp_path / flag)])
    args.extend(["--archive-sha256", "a" * 64, "--sha256", "b" * 64, "--docker-socket", "/unused"])
    monkeypatch.setattr(restore, "restore", stop)
    args.extend(["--port", "5554", "--postgres-port", "5555"])
    assert restore.main(args) == 1
    captured = capsys.readouterr()
    assert (
        not captured.out
        and "private input" not in captured.err
        and str(tmp_path) not in captured.err
    )
    assert observed[0].bind == "127.0.0.1"
    assert not observed[0].gpu and not observed[0].ai
    assert not observed[0].rotate_secrets
    assert restore.main([*args, "--rotate-secrets"]) == 1
    assert observed[1].rotate_secrets
