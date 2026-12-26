"""Read installed log limits separately from probing the Docker driver."""

import copy
import fcntl
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts import compose_logs as logs
from scripts.compose_site_services import SiteServices

PRIVATE = "site-private-marker"
IMAGE = "sha256:" + "e" * 64


@pytest.fixture
def site(monkeypatch, tmp_path):
    tmp_path.chmod(0o700)
    lock = tmp_path / "prepare.lock"
    lock.touch(mode=0o600)
    members = {}
    specs = {}
    for role in ("web", "worker", "bootstrap", "postgres", "tutor", "gpu-worker"):
        options = logs.settings(role)
        specs[role] = (
            {}
            if role in ("postgres", "tutor")
            else {"logging": {"driver": "local", "options": options}}
        )
        members[role] = {
            "Id": role + PRIVATE,
            "Image": IMAGE,
            "State": {"Status": "running", "StartedAt": "first", "Running": True},
            "Mounts": [],
            "Config": {"Env": [PRIVATE]},
            "HostConfig": {"LogConfig": {"Type": "local", "Config": options.copy()}},
        }
    generation = {"id": "g1", "release_sha256": "b" * 64}
    services = SimpleNamespace(
        model={"services": specs},
        inventory=lambda: copy.deepcopy(members),
        snapshot=SiteServices.snapshot,
        generation=generation,
        release={"images": {"web": IMAGE}},
    )
    install = SimpleNamespace(
        saved={"release_sha256": "a" * 64},
        digest=PRIVATE,
        engine=object(),
        services=services,
        current_pointer=lambda: {"id": generation["id"]} if services.generation else None,
    )
    monkeypatch.setattr(logs, "SiteMaintenance", lambda *_: install)
    probe = Mock(side_effect=AssertionError("Unexpected container creation"))
    monkeypatch.setattr(logs, "probe_rotation", probe)
    return SimpleNamespace(
        path=tmp_path,
        lock=lock,
        members=members,
        install=install,
        probe=probe,
        args=["--state", str(tmp_path)],
    )


def test_read_only_reports_active_generation_and_driver_without_copying_secrets(site, capsys):
    site.members["postgres"]["HostConfig"]["LogConfig"] = {
        "Type": PRIVATE,
        "Config": {"token": PRIVATE, "max-size": PRIVATE, "max-file": False},
    }
    assert logs.main(site.args) == 0
    output = capsys.readouterr()
    assert not output.err and PRIVATE not in output.out
    report = json.loads(output.out)
    assert "probes" not in report and report["release_sha256"] == "b" * 64
    assert report["services"]["postgres"] == {
        "source": "daemon",
        "driver": "other",
        "max_size": None,
        "max_files": None,
        "matches_profile": False,
    }
    assert report["services"]["web"] == {
        "source": "compose",
        "driver": "local",
        "max_size": "10m",
        "max_files": 2,
        "matches_profile": True,
    }
    site.probe.assert_not_called()


def test_first_install_does_not_test_absent_services(site):
    site.install.services.generation = None
    del site.members["gpu-worker"], site.members["tutor"]
    site.probe.side_effect = None
    site.probe.return_value = {"retained": 4}
    report = logs.check(site.path, probe=True)
    assert report["release_sha256"] == "a" * 64
    assert len(report["probes"]) == site.probe.call_count == 2
    assert set(report["services"]) == set(site.members)


def test_cannot_start_writers_by_abbreviating_an_option(site):
    with pytest.raises(SystemExit) as exc:
        logs.main([*site.args, "--probe"])
    assert exc.value.code == 2
    site.probe.assert_not_called()


def test_one_per_profile_uses_original_engine_and_releases_the_site_lock(site, monkeypatch):
    seen = []

    def command(engine, args, timeout):
        assert engine is site.install.engine and args == ("wait", "own-id") and timeout == 90
        return b"0\n"

    def probe(run, image, role, *, exact_options):
        with site.lock.open("rb") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert image == IMAGE and exact_options
        assert run("wait", "own-id", private=True, timeout=90) == "0"
        seen.append(logs.settings(role))
        return {"written": 20, "retained": 13, "first": 7, "last": 19}

    monkeypatch.setattr(logs, "command", command)
    site.probe.side_effect = probe
    report = logs.check(site.path, probe=True)
    assert len(seen) == len(report["probes"]) == 3
    assert sorted(r for group in report["probes"] for r in group["services"]) == sorted(
        site.members
    )
    for group, options in zip(report["probes"], seen, strict=True):
        assert group["first"] == 7
        assert all(logs.settings(name) == options for name in group["services"])
    assert PRIVATE not in json.dumps(report)


@pytest.mark.parametrize(
    "key,value", [("max-file", "4"), ("max-size", "9m"), ("tag", PRIVATE), ("compress", "false")]
)
def test_unreviewed_effective_options_stop_all_writers(site, capsys, key, value):
    site.members["worker"]["HostConfig"]["LogConfig"]["Config"][key] = value
    assert logs.main([*site.args, "--probe-rotation"]) == 1
    result = capsys.readouterr()
    assert not result.out and "No probes started" in result.err and PRIVATE not in result.err
    site.probe.assert_not_called()


@pytest.mark.parametrize("problem", ["maintenance", "lock", "web-image", "role", "missing"])
def test_bad_ownership_prevents_testing(site, problem, capsys):
    if problem == "maintenance":
        (site.path / "maintenance.json").symlink_to("missing")
    elif problem == "lock":
        site.lock.unlink()
    elif problem == "role":
        site.members[PRIVATE] = site.members["web"]
    elif problem == "web-image":
        site.members["web"]["Image"] = "sha256:" + "0" * 64
    else:
        del site.members["postgres"]["HostConfig"]["LogConfig"]
    assert logs.main([*site.args, "--probe-rotation"]) == 1
    result = capsys.readouterr()
    assert not result.out and result.err and PRIVATE not in result.err
    site.probe.assert_not_called()


@pytest.mark.parametrize(
    "change", ["restart", "replace", "config", "version", "lock", "maintenance", "exception"]
)
def test_change_during_writes_discards_all_results(site, capsys, change):
    def probe(*args, **kwargs):
        if site.probe.call_count == 1:
            if change == "restart":
                site.members["worker"]["State"]["StartedAt"] = "second"
            elif change == "replace":
                site.members["web"]["Id"] = "other"
            elif change == "config":
                site.members["postgres"]["Config"]["Env"] = ["other"]
            elif change == "version":
                site.install.services.generation["id"] = "g2"
            elif change == "lock":
                site.lock.rename(site.path / "original.lock")
                site.lock.touch(mode=0o600)
            elif change == "maintenance":
                (site.path / "maintenance.json").touch()
            else:
                raise RuntimeError(PRIVATE)
        return {"written": 20}

    site.probe.side_effect = probe
    assert logs.main([*site.args, "--probe-rotation"]) == 1
    result = capsys.readouterr()
    assert not result.out and result.err and PRIVATE not in result.err
