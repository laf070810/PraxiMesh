import copy
import hashlib
import json
import os
import subprocess
import uuid
from types import SimpleNamespace

import pytest

from scripts.compose_generation import (
    current_generation,
    generation_model,
    load_generation,
    model_bytes,
)
from scripts.compose_site_release import ComposeRelease
from scripts.compose_site_services import SiteServices
from scripts.compose_upgrade_resources import UpgradeError
from scripts.prepare_compose import compose_launcher


@pytest.mark.parametrize("explicit_logs", [False, True])
def test_generation_uses_original_database_name_and_private_state_with_distinct_images(
    tmp_path, explicit_logs
):
    saved = {"gpu": "GPU-a", "ai": True, "bootstrap": {"database": {"container": "old-pg"}}}
    services = {
        r: {"image": "old", "container_name": "old-" + r, "environment": {}, "volumes": []}
        for r in ("postgres", "bootstrap", "worker", "web", "gpu-check", "gpu-worker")
    }
    for r in ("web", "postgres"):
        services[r]["ports"] = [{"host_ip": "127.0.0.1", "published": "0"}]
    services["postgres"]["networks"] = {"database": None, "frontend": None}
    services["gpu-worker"]["volumes"] = [
        {"type": "bind", "source": "/private/original-node", "target": "/var/lib/praximesh-control"}
    ]
    services["tutor"] = {"build": {"context": "/old/site"}, "network_mode": "service:web"}
    if explicit_logs:
        for role in ("postgres", "tutor"):
            services[role]["logging"] = {
                "driver": "local",
                "options": {"max-size": "10m", "max-file": "3"},
            }
    base = {
        "name": "old",
        "services": services,
        "networks": {"database": {"name": "oldnet"}},
        "volumes": {
            "ai-credentials": {"name": "original-ai"},
            "database-data": {"name": "old-data"},
        },
    }
    original = copy.deepcopy(base)
    release = {
        "images": {"web": "new-web", "worker": "new-cpu", "gpu_worker": "new-gpu"},
        "judge": {"bundle_sha256": "new-bundle"},
    }
    generation = {
        "project": "new-project",
        "web_port": 8040,
        "postgres_port": 5438,
        "postgres": {"volume": "target-volume", "pgdata": "verified-pgdata"},
        "tutor_image": "original-tutor",
    }
    model = generation_model(base, saved, release, generation, tmp_path)
    pg = model["services"]["postgres"]
    assert base == original
    assert pg.get("logging") == services["postgres"].get("logging")
    assert (
        pg["container_name"] == "new-project-postgres"
        and pg["environment"]["PGDATA"] == "verified-pgdata"
    )
    assert (
        pg["networks"]["database"]["aliases"] == ["old-pg"]
        and pg["ports"][0]["published"] == "5438"
    )
    assert (
        model["services"]["web"]["image"] == "new-web"
        and model["services"]["web"]["ports"][0]["published"] == "8040"
    )
    assert model["services"]["worker"]["environment"]["JUDGE_WASI_SHA256"] == "new-bundle"
    assert (
        model["services"]["gpu-worker"]["volumes"][:-1]
        == original["services"]["gpu-worker"]["volumes"]
    )
    assert model["services"]["gpu-worker"]["volumes"][-1]["source"] == str(tmp_path / "worker.json")
    assert model["volumes"] == {
        "database-data": {"external": True, "name": "target-volume"},
        "ai-credentials": {"external": True, "name": "original-ai"},
    }
    assert model["services"]["tutor"] == {
        **({"logging": services["tutor"]["logging"]} if explicit_logs else {}),
        "image": "original-tutor",
        "network_mode": "service:web",
        "pull_policy": "never",
    }


def test_selected_generation_is_pinned_to_private_manifest_and_original_installation(tmp_path):
    state = tmp_path
    spec = {"bootstrap": {"site_id": "site", "instance": "c1"}, "ai": False}
    original = b"original-installation"
    (state / "installation.json").write_bytes(original)
    uid = str(uuid.uuid4())
    path = state / "generations" / uid
    path.mkdir(parents=True, mode=0o700)
    model = b"frozen model"
    (path / "compose.json").write_bytes(model)
    st = path.stat()
    data = {
        "schema": 1,
        "id": uid,
        "project": "px-c1-g" + uuid.UUID(uid).hex[:12],
        "site": "site",
        "release": str(tmp_path / "frozen"),
        "release_sha256": "a" * 64,
        "model_sha256": hashlib.sha256(model).hexdigest(),
        "installation_sha256": hashlib.sha256(original).hexdigest(),
        "directory_identity": [st.st_dev, st.st_ino],
        "web_port": 8000,
        "postgres_port": 9000,
        "tutor_image": None,
        "postgres": {
            "container": "b" * 64,
            "volume": "c" * 64,
            "name": "px-pg-restore-" + "a" * 32,
            "pgdata": "/var/lib/postgresql/data/cluster",
        },
    }
    raw = model_bytes(data)
    (path / "generation.json").write_bytes(raw)
    pointer = {"schema": 1, "id": uid, "sha256": hashlib.sha256(raw).hexdigest()}
    assert current_generation(state, spec) is None
    (state / "current-release.json").write_bytes(model_bytes(pointer))
    for f in (
        path / "compose.json",
        path / "generation.json",
        state / "installation.json",
        state / "current-release.json",
    ):
        f.chmod(0o600)
    assert current_generation(state, spec) == data
    with pytest.raises(ValueError):
        load_generation(state, spec, pointer | {"sha256": "e" * 64})
    (path / "compose.json").write_bytes(b"changed")
    with pytest.raises(ValueError, match="model changed"):
        current_generation(state, spec)


def test_launcher_rejects_a_stale_project_even_after_the_maintenance_lock_is_released(tmp_path):
    saved = {"socket": "/private/socket", "bootstrap": {"instance": "c1"}, "gpu": None}
    lock = tmp_path / "prepare.lock"
    lock.touch(mode=0o600)
    model = tmp_path / "generations" / "example" / "compose.json"
    model.parent.mkdir(parents=True)
    docker = tmp_path / "docker"
    docker.write_text("#!/bin/sh\nexit 0\n")
    docker.chmod(0o700)
    env = {"PATH": str(tmp_path) + ":" + os.environ["PATH"]}

    def run(**kwargs):
        return subprocess.run(
            ["sh", "-s"],
            input=compose_launcher(saved, tmp_path, guarded=True, **kwargs),
            env=env,
            capture_output=True,
        ).returncode

    assert run() == 0
    (tmp_path / "current-release.json").write_text("new generation\n")
    assert run() != 0
    (model.parent / "pointer.json").write_text("old generation\n")
    assert run(project="new", model=model) != 0
    (model.parent / "pointer.json").write_text("new generation\n")
    assert run(project="new", model=model) == 0


@pytest.mark.parametrize(
    "score,killer,other,accepted",
    [
        (200, None, "original", True),
        (200, False, "original", True),
        (0, None, "original", False),
        (201, None, "original", False),
        (200, True, "original", False),
        (200, None, "different", False),
    ],
)
def test_candidate_first_start_keeps_peer_score_and_every_other_runtime_field(
    score, killer, other, accepted
):
    before = {
        "Id": "a" * 64,
        "State": {"Status": "created", "Running": False, "StartedAt": "0"},
        "HostConfig": {"OomScoreAdj": 0, "OomKillDisable": False, "NetworkMode": "original"},
        "Config": {},
        "Mounts": [],
    }
    runtime = SiteServices.snapshot(before)
    now = copy.deepcopy(before)
    now["State"].update(Status="running", Running=True, StartedAt="now")
    now["HostConfig"].update(OomScoreAdj=score, OomKillDisable=killer, NetworkMode=other)
    op = ComposeRelease.__new__(ComposeRelease)
    op.target = SimpleNamespace(snapshot=SiteServices.snapshot)
    op.op = {
        "members": {"worker": runtime},
        "oom": {
            "engine": str(uuid.uuid4()),
            "socket": [1, 2],
            "peer": [234, 1001, 1001],
            "start_ticks": 133,
            "oom_score_adj": 200,
            "version": "1",
        },
    }
    if accepted:
        assert op.member("worker", now) is now
    else:
        with pytest.raises(UpgradeError):
            op.member("worker", now)


def test_exposure_decision_can_only_recover_the_selected_target():
    op = ComposeRelease.__new__(ComposeRelease)
    op.op = {"decision": "target"}
    observed = []
    op.load_target = lambda: observed.append("load-target")
    op.expose = lambda: observed.append("finish-target")
    op.source = SimpleNamespace(recover=lambda: pytest.fail("restored the stale source"))
    op.recover()
    assert observed == ["load-target", "finish-target"]


def test_failed_migration_records_rollback_before_reopening_the_source():
    op = ComposeRelease.__new__(ComposeRelease)
    op.op = {"decision": None, "target": None}
    observed = []
    op.source = SimpleNamespace(
        save=lambda: observed.append(op.op["decision"]), recover=lambda: observed.append("reopen")
    )
    op.recover()
    assert observed == ["source", "reopen"]


def test_apply_retry_on_current_release_requires_the_original_completed_receipt(tmp_path):
    path = tmp_path / "window"
    path.mkdir(mode=0o700)
    st = path.stat()
    op = ComposeRelease.__new__(ComposeRelease)
    op.op = None
    pointer = {"id": "chosen"}
    op.source = SimpleNamespace(
        record=None,
        services=SimpleNamespace(generation={"release_sha256": "target"}),
        locked=lambda: ["original-lock"],
        digest="original",
        current_pointer=lambda: pointer,
    )
    options = SimpleNamespace(
        output=path, release=tmp_path / "release", sha256="target", paused_token=None
    )
    result = {"phase": "active", "operation": "once"}
    record = {
        "schema": 2,
        "id": "once",
        "identity": ["original-lock"],
        "installation": "original",
        "output": str(path),
        "output_identity": [st.st_dev, st.st_ino],
        "previous_pause": None,
        "transition": {
            "decision": "target",
            "target": pointer,
            "release": str(options.release),
            "sha256": "target",
            "result": result,
        },
    }
    receipt = path / "release.json"
    receipt.write_text(json.dumps(record))
    receipt.chmod(0o600)
    assert op.apply(options) == result
    record["transition"]["decision"] = "source"
    receipt.write_text(json.dumps(record))
    with pytest.raises(UpgradeError):
        op.apply(options)


@pytest.mark.parametrize("change", ["none", "hostname", "network", "other"])
def test_first_tutor_start_only_inherits_the_original_web_hostname(change):

    ids = {"web": "1" * 64, "tutor": "2" * 64}
    created = {}
    for role, identifier in ids.items():
        created[role] = {
            "Id": identifier,
            "State": {"Status": "created", "Running": False, "StartedAt": "original"},
            "HostConfig": {
                "OomScoreAdj": 0,
                "OomKillDisable": False,
                "NetworkMode": "container:" + ids["web"] if role == "tutor" else "private",
            },
            "Config": {"Hostname": identifier[:12], "Domainname": ""},
            "Mounts": [],
        }
    now = copy.deepcopy(created)
    for obj in now.values():
        obj["State"].update(Running=True, Status="running", StartedAt="new")
        obj["HostConfig"].update(OomScoreAdj=200, OomKillDisable=None)
    now["tutor"]["Config"]["Hostname"] = now["web"]["Config"]["Hostname"]
    if change == "hostname":
        now["tutor"]["Config"]["Hostname"] = "unrelated"
    if change == "network":
        now["tutor"]["HostConfig"]["NetworkMode"] = "container:" + "3" * 64
    if change == "other":
        now["tutor"]["Config"]["Domainname"] = "unrelated"
    op = ComposeRelease.__new__(ComposeRelease)
    op.op = {
        "members": {r: SiteServices.snapshot(i) for r, i in created.items()},
        "oom": {
            "engine": str(uuid.uuid4()),
            "socket": [1, 2],
            "peer": [210, 1001, 1001],
            "start_ticks": 313,
            "oom_score_adj": 200,
            "version": "1",
        },
    }
    op.target = SimpleNamespace(
        snapshot=SiteServices.snapshot,
        model={"services": {"tutor": {"network_mode": "service:web"}}},
        inspect=lambda i: now["web"] if i == ids["web"] else now["tutor"],
    )
    if change == "none":
        assert op.member("tutor") == now["tutor"]
    else:
        with pytest.raises(UpgradeError):
            op.member("tutor")
