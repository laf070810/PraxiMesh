"""Real private files, original locks, immutable sources and role separation."""

import hashlib
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.compose_bootstrap import configuration_digest
from core.compose_bootstrap_state import InstallationState, initialize
from scripts import prepare_compose
from scripts.deploy_database import DeploymentDatabaseError
from scripts.prepare_compose import (
    application_environment,
    dotenv,
    make_installation,
    publish,
    sources,
)


def test_only_reviewed_compose_template_pairs_are_interchangeable(tmp_path, monkeypatch):
    postgres, tutor = prepare_compose.TEMPLATE_PATHS
    files = {
        path: hashlib.sha256((prepare_compose.ROOT / path).read_bytes()).hexdigest()
        for path in prepare_compose.COMPATIBLE_FILES
    }
    logging = b'    logging:\n      driver: local\n      options: {max-size: 10m, max-file: "3"}\n'
    pg = (prepare_compose.ROOT / postgres).read_bytes()
    ai = (prepare_compose.ROOT / tutor).read_bytes()
    assert pg.count(logging) == ai.count(logging) == 1
    old = pg.replace(logging, b"")
    old_ai = hashlib.sha256(ai.replace(logging, b"")).hexdigest()
    previous = hashlib.sha256(old).hexdigest()
    earlier = hashlib.sha256(old.replace(b"start_period: 10m", b"start_period: 5m")).hexdigest()
    current = (files[postgres], files[tutor])
    assert prepare_compose.REVIEWED_TEMPLATES == {
        (earlier, old_ai),
        (previous, old_ai),
        current,
    }
    monkeypatch.setattr(prepare_compose, "verify", lambda *_: {"source_files": files})
    monkeypatch.setattr(prepare_compose, "verify_source", lambda *_, **__: {})

    def check(pair):
        files[postgres], files[tutor] = pair
        prepare_compose.frozen_release(tmp_path, "a" * 64)

    for pair in prepare_compose.REVIEWED_TEMPLATES:
        check(pair)
    for pair in (
        (previous, current[1]),
        (earlier, current[1]),
        (current[0], old_ai),
        (
            hashlib.sha256(pg.replace(b"read_only: true", b"read_only: false")).hexdigest(),
            current[1],
        ),
        (current[0], hashlib.sha256(ai.replace(b'file: "3"', b'file: "9"')).hexdigest()),
    ):
        with pytest.raises(ValueError, match="protocol"):
            check(pair)
    del files["core/compose_bootstrap.py"]
    with pytest.raises(ValueError, match="protocol"):
        check((previous, old_ai))


@pytest.mark.parametrize("existing", [False, True])
def test_uninspectable_archive_preserves_site_and_reports_the_failed_step(
    tmp_path, monkeypatch, capsys, existing
):
    state = tmp_path / "site"
    release = {
        "source_id": "b" * 64,
        "judge": {"bundle_sha256": "c" * 64},
        "images": {"web": "sha256:" + "d" * 64},
    }
    path = tmp_path / "release"
    engine = SimpleNamespace(
        path=tmp_path / "docker.sock",
        identity=(12, 34),
        verify=lambda: {"ID": "original-engine"},
        check_socket=lambda: None,
    )
    options = SimpleNamespace(
        state=state,
        release=path,
        sha256="a" * 64,
        bind="0.0.0.0",
        port=8000,
        postgres_port=0,
        ai=False,
        gpu=None,
        empty=False,
    )
    monkeypatch.setattr(prepare_compose, "frozen_release", lambda *args: (release, {}))
    monkeypatch.setattr(prepare_compose, "LocalEngine", lambda socket: engine)
    if existing:
        state.mkdir(mode=0o700)
        saved = make_installation(options, release, engine, engine.verify())
        prepare_compose.create_json(state / "installation.json", saved)
        publish(state / "prepare.lock", b"")
        publish(state / "web.env", b"private original configuration")

    def snapshot():
        return {p.name: (p.stat().st_ino, p.read_bytes()) for p in state.iterdir()}

    before = snapshot() if existing else {}
    calls = []

    def docker(command, **kwargs):
        action = command[5:]
        calls.append(action)
        return SimpleNamespace(
            returncode=int(action[:2] == ["image", "inspect"]),
            stderr=b"private daemon diagnostic",
        )

    monkeypatch.setattr(prepare_compose.subprocess, "run", docker)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "prepare_compose.py",
            "--release",
            str(path),
            "--sha256",
            options.sha256,
            "--state",
            str(state),
            "--docker-socket",
            str(engine.path),
        ],
    )
    assert prepare_compose.main() == 1
    assert calls == [
        ["load", "--input", str(path / "images.tar")],
        ["image", "inspect", release["images"]["web"]],
    ]
    assert state.exists() is existing
    if existing:
        assert snapshot() == before
    error = capsys.readouterr().err
    assert "image store" in error and "release ID" in error
    assert "private daemon diagnostic" not in error


def test_original_host_binding_survives_reopen_and_excludes_another_holder(tmp_path):
    directory = tmp_path / "bootstrap"
    initialize(directory, "a" * 64)
    with InstallationState(directory, "a" * 64).locked() as first:
        assert first.check() is False
        with pytest.raises(BlockingIOError), InstallationState(directory, "a" * 64).locked():
            pytest.fail("A second holder entered the original lock")
        first.bind()
    with InstallationState(directory, "a" * 64).locked() as reopened:
        assert reopened.check() is True


def test_idle_wait_preserves_partial_installation_and_never_rebinds_it(tmp_path, monkeypatch):
    state = tmp_path / "site"
    device = "GPU-00000000-0000-4000-8000-000000000001"
    release = {"source_id": "b" * 64, "judge": {"bundle_sha256": "c" * 64}, "gpu": {}}
    engine = SimpleNamespace(
        path=tmp_path / "docker.sock", identity=(12, 34), verify=lambda: {"ID": "engine"}
    )
    options = SimpleNamespace(
        state=state,
        release=tmp_path / "release",
        sha256="a" * 64,
        bind="127.0.0.1",
        port=8010,
        postgres_port=15432,
        docker_socket=str(engine.path),
        ai=False,
        gpu=device,
        empty=False,
        wait_gpu=60,
        idle_for=15,
        slurm_idle=True,
    )
    monkeypatch.setattr(prepare_compose, "frozen_release", lambda *a: (release, {"app.py": b""}))
    monkeypatch.setattr(prepare_compose, "LocalEngine", lambda _: engine)
    monkeypatch.setattr(prepare_compose, "imported_images", lambda *a: None)
    monkeypatch.setattr(prepare_compose, "installation_files", lambda *a: {})
    monkeypatch.setattr(prepare_compose, "resolved_model", lambda *a: b"{}")
    calls = []

    def wait(selected, manifest, **kwargs):
        assert selected == device and manifest == release
        assert kwargs == {"seconds": 60, "idle_for": 15, "slurm": True}
        calls.append("wait")
        if len(calls) == 1:
            raise prepare_compose.GPUAvailabilityError("occupied")

    def configure(saved, *args, completed):
        assert saved["gpu"] == device and not completed
        calls.append("initialize")
        return 0

    monkeypatch.setattr(prepare_compose, "wait_for_idle", wait)
    monkeypatch.setattr(prepare_compose, "gpu_configuration", configure)
    with pytest.raises(prepare_compose.GPUAvailabilityError, match="occupied"):
        prepare_compose.prepare(options)
    assert calls == ["wait"] and not (state / "prepared.json").exists()
    original = {
        path: (path.stat().st_ino, path.read_bytes()) for path in state.rglob("*") if path.is_file()
    }
    assert (
        state / "installation.json" in original and state / "bootstrap/bootstrap.lock" in original
    )
    options.gpu = device[:-1] + "2"
    with pytest.raises(ValueError, match="current GPU selection"):
        prepare_compose.prepare(options)
    options.gpu = device
    assert prepare_compose.prepare(options)["prepared"]
    with pytest.raises(prepare_compose.GPUAvailabilityError, match="recover-gpu"):
        prepare_compose.prepare(options)
    assert calls == ["wait", "wait", "initialize"]
    for path, expected in original.items():
        assert (path.stat().st_ino, path.read_bytes()) == expected


@pytest.mark.parametrize(
    "defect", ["identity", "state", "lock", "configuration", "moved-directory"]
)
def test_missing_or_changed_host_identity_cannot_reinitialize_it(tmp_path, defect):
    directory = tmp_path / "bootstrap"
    initialize(directory, "a" * 64)
    with InstallationState(directory, "a" * 64).locked() as state:
        state.bind()
    digest = "a" * 64
    if defect == "configuration":
        digest = "b" * 64
    elif defect == "moved-directory":
        # Copying identity bytes to a new directory cannot claim the old inode.
        import shutil

        target = tmp_path / "replacement"
        shutil.copytree(directory, target)
        directory = target
    else:
        name = {"identity": "identity.json", "state": "state.json", "lock": "bootstrap.lock"}[
            defect
        ]
        (directory / name).unlink()
    with (
        pytest.raises((DeploymentDatabaseError, FileNotFoundError)),
        InstallationState(directory, digest).locked(),
    ):
        pytest.fail("Changed installation identity was accepted")


def test_replacing_original_lock_during_publication_is_detected(tmp_path):
    directory = tmp_path / "bootstrap"
    initialize(directory, "a" * 64)
    with pytest.raises(DeploymentDatabaseError, match="lock changed"):
        with InstallationState(directory, "a" * 64).locked() as state:
            (directory / "bootstrap.lock").rename(directory / "original.lock")
            fd = os.open(directory / "bootstrap.lock", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            state.bind()
    assert json.loads((directory / "state.json").read_text())["bound"] is False


def test_completed_environment_is_never_replaced_or_recreated(tmp_path):
    path = tmp_path / "web.env"
    original = b"PRIVATE_KEY='original-secret'\n"
    publish(path, original)
    publish(path, original, existing=True)
    assert path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError, match="changed"):
        publish(path, b"PRIVATE_KEY='replacement'\n", existing=True)
    assert path.read_bytes() == original
    path.unlink()
    with pytest.raises(ValueError, match="missing"):
        publish(path, original, existing=True)
    assert not path.exists()


def test_frozen_source_modes_ignore_umask_without_widening_private_installation(tmp_path):
    directory = tmp_path / "source"
    original = os.umask(0o077)
    try:
        contents = {"core/management/commands/example.py": b"# Frozen reviewed source\n"}
        sources(directory, contents, existing=False)
        sources(directory, contents, existing=True)
    finally:
        os.umask(original)
    assert directory.stat().st_mode & 0o777 == 0o700
    assert (directory / "core/management/commands").stat().st_mode & 0o777 == 0o755
    assert (directory / "core/management/commands/example.py").stat().st_mode & 0o777 == 0o644
    (directory / "unknown.txt").write_text("Unrelated file")
    with pytest.raises(ValueError, match="Unexpected files"):
        sources(directory, contents, existing=True)
    assert (directory / "unknown.txt").read_text() == "Unrelated file"


def test_prepared_role_files_do_not_disclose_database_owner_or_other_role_secrets(tmp_path):
    options = SimpleNamespace(
        state=tmp_path,
        release=Path("/frozen/release"),
        sha256="a" * 64,
        bind="0.0.0.0",
        port=8000,
        postgres_port=15432,
        ai=True,
        gpu=None,
        empty=False,
    )
    release = {"source_id": "b" * 64, "judge": {"bundle_sha256": "c" * 64}}
    engine = SimpleNamespace(path=Path("/private/docker.sock"), identity=(12, 34))
    saved = make_installation(options, release, engine, {"ID": "test-private-daemon"})
    assert len(configuration_digest(saved["bootstrap"])) == 64
    web = dotenv(application_environment(saved, "web"))
    worker = dotenv(application_environment(saved, "worker"))
    database = saved["bootstrap"]["database"]
    for value in (web, worker):
        assert database["owner_password"].encode() not in value
        assert saved["bootstrap"]["application_secret"].encode() not in value
    assert database["worker_password"].encode() not in web
    assert database["web_password"].encode() not in worker
    assert saved["web_secret"].encode() not in worker
    assert b"COACHING_TOKEN" not in worker


@pytest.mark.parametrize(
    "name,value", [("INVALID-NAME", "x"), ("TOKEN", "x\ny"), ("TOKEN", "x\0y")]
)
def test_environment_cannot_inject_additional_fields(name, value):
    with pytest.raises(ValueError):
        dotenv({name: value})


@pytest.mark.parametrize(
    "defect",
    [
        "project",
        "extra-service",
        "missing-check",
        "web",
        "bootstrap",
        "worker",
        "gpu-check",
        "external-database",
        "wrong-db-port",
    ],
)
def test_mismatching_resolved_model_is_rejected_before_publication(tmp_path, monkeypatch, defect):
    """Parser-result rejection only; this model supplies no runtime evidence."""
    release = {
        "images": {
            "web": "sha256:" + "1" * 64,
            "worker": "sha256:" + "2" * 64,
            "gpu_worker": "sha256:" + "3" * 64,
        }
    }
    saved = {
        "bootstrap": {"instance": "model1"},
        "gpu": "selected-physical-uuid",
        "ai": False,
        "postgres_port": 15432,
    }
    model = {
        "name": "px-model1",
        "services": {
            "postgres": {
                "ports": [
                    {
                        "host_ip": "127.0.0.1",
                        "target": 5432,
                        "published": "15432",
                        "protocol": "tcp",
                    }
                ]
            },
            "web": {"image": release["images"]["web"]},
            "bootstrap": {"image": release["images"]["web"]},
            "worker": {"image": release["images"]["worker"]},
            "gpu-worker": {"image": release["images"]["gpu_worker"]},
            "gpu-check": {"image": release["images"]["gpu_worker"]},
        },
    }
    if defect == "project":
        model["name"] = "unrelated"
    elif defect == "extra-service":
        model["services"]["unrelated"] = {}
    elif defect == "missing-check":
        del model["services"]["gpu-check"]
    elif defect == "external-database":
        model["services"]["postgres"]["ports"][0]["host_ip"] = "0.0.0.0"
    elif defect == "wrong-db-port":
        model["services"]["postgres"]["ports"][0]["published"] = "5432"
    else:
        model["services"][defect]["image"] = "sha256:" + "0" * 64
    monkeypatch.setattr(
        prepare_compose,
        "image_operation",
        lambda *a, **kw: SimpleNamespace(stdout=json.dumps(model).encode()),
    )
    with pytest.raises(ValueError, match="Resolved"):
        prepare_compose.resolved_model(None, saved, release, tmp_path)
    assert not list(tmp_path.iterdir())
