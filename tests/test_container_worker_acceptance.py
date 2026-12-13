"""Cleanup of the disposable PostgreSQL fixture, without a live device."""

import json
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from scripts import container_worker_acceptance as acceptance

TOKEN = "px-container-worker-123456789abc"
OWNER = f"{acceptance.OWNER_LABEL}={TOKEN}"
ID = "a" * 64


def test_database_create_is_a_single_private_loopback_request(monkeypatch, tmp_path):
    engine = Mock()
    send = Mock(return_value=(ID + "\n").encode())
    monkeypatch.setattr(acceptance, "command", send)
    monkeypatch.setattr(acceptance, "available_loopback_port", lambda: 15433)
    env = tmp_path / "postgres.env"
    assert acceptance.create_postgres(engine, TOKEN, env) == ID
    send.assert_called_once()
    client, args = send.call_args.args
    assert client is engine and send.call_args.kwargs == {"timeout": 60}
    assert args[:3] == ["container", "create", "--pull=never"]
    assert args[-1] == acceptance.POSTGRES
    assert args[args.index("--label") + 1] == OWNER
    assert args[args.index("--env-file") + 1] == str(env)
    assert args[args.index("--publish") + 1] == "127.0.0.1:15433:5432"
    send.return_value = ID[:12].encode()
    with pytest.raises(ValueError, match="ID"):
        acceptance.create_postgres(engine, TOKEN, env)
    assert send.call_count == 2


@pytest.fixture
def database():
    return {
        "Id": ID,
        "Name": "/" + TOKEN + "-postgres",
        "Config": {"Labels": {acceptance.OWNER_LABEL: TOKEN}, "Image": acceptance.POSTGRES},
        "State": {"Status": "created", "Running": False},
        "HostConfig": {"NetworkMode": TOKEN + "-admin"},
        "Mounts": [
            {"Type": "volume", "Name": TOKEN + "-data", "Destination": "/var/lib/postgresql/data"}
        ],
    }


def reply(value):
    return SimpleNamespace(stdout=value.encode())


def test_late_create_can_only_remove_the_verified_unstarted_container(monkeypatch, database):
    sleep = Mock()
    monkeypatch.setattr(acceptance, "time", SimpleNamespace(monotonic=lambda: 1, sleep=sleep))
    engine = Mock()
    engine.run.side_effect = [reply(""), reply(ID), reply(json.dumps([database])), reply(ID)]
    removed = acceptance.remove_test_containers(engine, TOKEN, [], pending_postgres=True)
    assert removed == [ID]
    lookup = call("container", "ls", "-aq", "--no-trunc", "--filter", "label=" + OWNER)
    assert engine.run.call_args_list == [
        lookup,
        lookup,
        call("container", "inspect", ID),
        call("container", "rm", ID),
    ]
    sleep.assert_called_once()


@pytest.mark.parametrize(
    "field", ["Id", "Name", "Labels", "Image", "State", "NetworkMode", "Mounts"]
)
def test_unknown_or_started_container_is_left_alone(database, field):
    if field in ("Labels", "Image"):
        database["Config"][field] = {} if field == "Labels" else "another image"
    elif field == "State":
        database[field] = {"Status": "running", "Running": True}
    elif field == "NetworkMode":
        database["HostConfig"][field] = "another network"
    elif field == "Mounts":
        database[field][0]["Name"] = "a different volume"
    else:
        database[field] = "b" * 64
    engine = Mock()
    engine.run.side_effect = [reply(ID), reply(json.dumps([database]))]
    with pytest.raises(ValueError, match="Unexpected"):
        acceptance.remove_test_containers(engine, TOKEN, [], pending_postgres=True)
    assert [c.args[1] for c in engine.run.call_args_list] == ["ls", "inspect"]


@pytest.mark.parametrize("result", [ID[:12], ID + "\n" + "b" * 64])
def test_ambiguous_identity_does_not_authorize_cleanup(result):
    engine = Mock()
    engine.run.return_value = reply(result)
    with pytest.raises(ValueError, match="Ambiguous"):
        acceptance.remove_test_containers(engine, TOKEN, [], pending_postgres=True)
    engine.run.assert_called_once()


def test_missing_container_stops_cleanup_at_the_original_deadline(monkeypatch):
    clock = SimpleNamespace(monotonic=Mock(side_effect=[1, 30.9, 31]), sleep=Mock())
    monkeypatch.setattr(acceptance, "time", clock)
    engine = Mock()
    engine.run.return_value = reply("")
    with pytest.raises(TimeoutError, match="unconfirmed"):
        acceptance.remove_test_containers(engine, TOKEN, [], pending_postgres=True)
    assert [c.args[1] for c in engine.run.call_args_list] == ["ls", "ls"]
    clock.sleep.assert_called_once_with(pytest.approx(0.1))


def test_normal_cleanup_confirms_the_original_id_before_stopping_a_container(database):
    database["State"] = {"Status": "running", "Running": True}
    database["Id"] = "b" * 64
    engine = Mock()
    engine.run.side_effect = [reply(ID), reply(json.dumps([database]))]
    with pytest.raises(ValueError, match="ownership"):
        acceptance.remove_test_containers(engine, TOKEN, [ID], pending_postgres=False)
    assert [c.args[1] for c in engine.run.call_args_list] == ["ls", "inspect"]
