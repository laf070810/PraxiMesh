import json
from types import SimpleNamespace

import pytest

from scripts import compose_postgres_backup as backup


@pytest.mark.parametrize(
    "change", [None, "image", "project", "volume", "extra-mount", "restarting"]
)
def test_physical_copy_requires_the_prepared_site_container_and_volume(change):
    site_id = "b" * 32
    project = "px-c123456789abc"
    db_name = project + "-postgres"
    volume_name = project + "-database"
    labels = {"org.praximesh.site": site_id, "com.docker.compose.project": project}
    spec = {"instance": project[3:], "site_id": site_id, "database": {"container": db_name}}
    image_id = "sha256:" + "1" * 64
    container = {
        "Name": "/" + db_name,
        "Id": "2" * 64,
        "Image": image_id,
        "State": {"Running": True, "Paused": False, "Restarting": False, "StartedAt": "initial"},
        "Config": {
            "Image": backup.POSTGRES,
            "Labels": {
                **labels,
                "com.docker.compose.service": "postgres",
                "org.praximesh.role": "postgres",
            },
        },
        "Mounts": [
            {
                "Type": "volume",
                "Destination": "/var/lib/postgresql/data",
                "Name": volume_name,
                "Source": "/volume/data",
            }
        ],
    }
    volume = {"Mountpoint": "/volume/data", "Name": volume_name, "Labels": labels.copy()}
    if change == "image":
        container["Image"] = "sha256:" + "3" * 64
    elif change == "project":
        container["Config"]["Labels"]["com.docker.compose.project"] = "another-project"
    elif change == "volume":
        volume["Labels"]["org.praximesh.site"] = "another-site"
    elif change == "extra-mount":
        container["Mounts"].append({"Destination": "/var/run/postgresql", "Type": "bind"})
    elif change == "restarting":
        container["State"]["Restarting"] = True

    def run(*args):
        replies = {
            ("container", "inspect", db_name): json.dumps([container]).encode(),
            ("image", "inspect", "--format", "{{json .Id}}", backup.POSTGRES): json.dumps(
                image_id
            ).encode(),
            ("volume", "inspect", volume_name): json.dumps([volume]).encode(),
            ("port", container["Id"], "5432/tcp"): b"127.0.0.1:15432\n",
        }
        return SimpleNamespace(stdout=replies[args])

    engine = SimpleNamespace(run=run)
    if change:
        with pytest.raises(backup.BackupError):
            backup.postgres_instance(engine, spec)
    else:
        assert backup.postgres_instance(engine, spec) == (container["Id"], "initial", 15432)


def test_untrusted_digest_is_rejected_before_connecting_to_docker(tmp_path):
    with pytest.raises(backup.BackupError, match="trusted lowercase SHA-256"):
        backup.verify_backup("/unused/socket", tmp_path / "backup.tar", "untrusted", 30)


@pytest.mark.parametrize(
    "state,volume_matches,removes",
    [("exited", True, True), ("running", True, False), ("exited", False, False)],
)
def test_failed_retained_copy_only_removes_its_original_stopped_container(
    tmp_path, monkeypatch, state, volume_matches, removes
):
    identifier, volume = "a" * 64, "b" * 64
    observations = iter(
        [
            (volume, {"Status": "created"}),
            (volume if volume_matches else "c" * 64, {"Status": state}),
        ]
    )
    calls = []

    def run(*args):
        calls.append(args)
        return SimpleNamespace(stdout=identifier.encode())

    engine = SimpleNamespace(path=tmp_path / "docker.sock", run=run)
    monkeypatch.setattr(backup, "recovery_volume", lambda *args: next(observations))
    with pytest.raises(backup.BackupError, match="original failure"):
        with backup.verification_command(engine, str(tmp_path), [], True) as (command, kept):
            assert kept["container"] == identifier and command[-1] == identifier
            raise backup.BackupError("original failure")
    assert calls[0][0] == "create"
    assert calls[1:] == ([("container", "rm", "--volumes", identifier)] if removes else [])
