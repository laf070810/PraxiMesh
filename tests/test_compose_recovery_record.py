import json
from types import SimpleNamespace

import pytest

from scripts import upgrade_compose
from scripts.compose_recovery_record import RecoveryRecordError, load_record, write_record
from scripts.prepare_compose import make_installation


@pytest.fixture
def original(tmp_path):
    release = {"source_id": "a" * 64, "judge": {"bundle_sha256": "b" * 64}}
    options = SimpleNamespace(
        state=tmp_path / "original",
        release=tmp_path / "release",
        sha256="c" * 64,
        empty=False,
        bind="127.0.0.1",
        port=8000,
        postgres_port=15432,
        ai=True,
        gpu=None,
    )
    engine = SimpleNamespace(path=tmp_path / "original.sock", identity=(11, 33))
    saved = make_installation(options, release, engine, {"ID": "original-daemon"})
    spec = saved["bootstrap"]
    backup = {
        "site": spec["site_id"],
        "database": f"px_{spec['instance']}_{spec['generation']}",
        "sha256": "d" * 64,
        "system_identifier": "123456789",
    }
    return saved, backup


def test_record_is_private_movable_and_bound_to_one_backup(tmp_path, original):
    saved, backup = original
    path = tmp_path / "record.json"
    info = write_record(path, saved, "e" * 64, backup, data_sha256="f" * 64)
    assert set(info) == {"file", "sha256"} and path.stat().st_mode & 0o777 == 0o600
    assert write_record(path, saved, "e" * 64, backup, data_sha256="f" * 64) == info
    with pytest.raises(RecoveryRecordError, match="different recovery record"):
        write_record(path, saved, "e" * 64, {**backup, "sha256": "0" * 64})
    moved = path.rename(tmp_path / "copied.json")
    record = load_record(moved, info["sha256"])
    assert record["release_sha256"] == "e" * 64
    assert record["web_secret"] == saved["web_secret"] and record["bootstrap"] == saved["bootstrap"]
    assert str(tmp_path) not in json.dumps(record) and "original-daemon" not in json.dumps(record)
    with pytest.raises(RecoveryRecordError, match="trusted digest"):
        load_record(moved, "a" * 64)
    link = tmp_path / "link"
    link.symlink_to(moved)
    with pytest.raises(RecoveryRecordError, match="canonical"):
        load_record(link, info["sha256"])


def test_portable_stage_only_uses_transferred_files(tmp_path, original, monkeypatch):
    saved, backup = original
    path = tmp_path / "record.json"
    info = write_record(path, saved, saved["release_sha256"], backup)
    release = tmp_path / "transferred-release"
    options = SimpleNamespace(
        state=None,
        recovery_record=path,
        record_sha256=info["sha256"],
        source_release=release,
        release=release,
        sha256=saved["release_sha256"],
        docker_socket="/dest.sock",
        backup_sha256="0" * 64,
    )
    monkeypatch.setattr(
        upgrade_compose, "prepared_installation", lambda *args: pytest.fail("source host access")
    )
    with pytest.raises(upgrade_compose.UpgradeError, match="different backup"):
        upgrade_compose.stage_source(options)
    options.backup_sha256 = backup["sha256"]
    manifest = {
        "source_id": "a" * 64,
        "judge": {"bundle_sha256": "b" * 64},
        "source_files": {"core/migrations/0001_initial.py": "1" * 64},
    }
    verified = []

    def verify(directory, digest):
        verified.append((directory, digest))
        return manifest

    monkeypatch.setattr(upgrade_compose, "verify", verify)
    origin = upgrade_compose.stage_source(options)
    assert verified == [(release, saved["release_sha256"])]
    assert origin.cluster == backup["system_identifier"] and origin.socket == "/dest.sock"
    assert origin.frozen_data_sha256 is None and origin.bootstrap == saved["bootstrap"]
    origin.confirm()
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(RecoveryRecordError, match="trusted digest"):
        origin.confirm()


def storage_variants():
    classic = {
        "format": 2,
        "platform": "linux/amd64",
        "source_id": "a" * 64,
        "source_files": {"manage.py": "b" * 64},
        "judge": {"policy_sha256": "c" * 64},
        "gpu": {"contracts": {"worker": "e" * 64}},
        "payloads": {"source.tar.gz": {"sha256": "f" * 64, "bytes": 128}},
        "images": {
            r: "sha256:" + str(i) * 64
            for i, r in enumerate(("web", "worker", "gpu_worker", "gpu_task"))
        },
    }
    native = {
        **classic,
        "format": 4,
        "image_configs": classic["images"].copy(),
        "images": {r: "sha256:" + str(i + 4) * 64 for i, r in enumerate(classic["images"])},
    }
    return classic, native


@pytest.mark.parametrize("back_to_classic", [False, True])
def test_portable_restore_selects_identical_application_for_destination(tmp_path, back_to_classic):
    source, target = storage_variants()
    if back_to_classic:
        source, target = target, source
    opts = SimpleNamespace(
        source_release=tmp_path / "source", release=tmp_path / "target", sha256="d" * 64
    )
    assert upgrade_compose.portable_source_runtime(opts, source, "a" * 64, target) == (
        target,
        opts.release,
        opts.sha256,
    )


@pytest.mark.parametrize(
    "field", ["platform", "source_id", "source_files", "judge", "gpu", "payloads", "image_configs"]
)
def test_portable_restore_rejects_non_equivalent_source_before_engine_access(
    monkeypatch, tmp_path, field
):
    classic, native = storage_variants()
    altered = {**native, field: {}}
    if field == "payloads":
        altered[field] = {"source.tar.gz": {"sha256": "f" * 64, "bytes": 129}}
    opts = SimpleNamespace(
        source_release=tmp_path / "classic",
        release=tmp_path / "target",
        sha256="a" * 64,
        source_runtime_release=tmp_path / "runtime",
        source_runtime_sha256="d" * 64,
    )
    monkeypatch.setattr(upgrade_compose, "verify", lambda p, d: altered)
    with pytest.raises(upgrade_compose.UpgradeError, match="original frozen application"):
        upgrade_compose.portable_source_runtime(opts, classic, "b" * 64, native)


def test_cross_store_upgrade_requires_verified_runtime_of_original_version(monkeypatch, tmp_path):
    source, runtime = storage_variants()
    target = {**runtime, "source_id": "9" * 64}
    opts = SimpleNamespace(
        source_release=tmp_path / "classic", release=tmp_path / "target", sha256="e" * 64
    )
    with pytest.raises(upgrade_compose.UpgradeError, match="destination image store"):
        upgrade_compose.portable_source_runtime(opts, source, "b" * 64, target)
    opts.source_runtime_release = tmp_path / "native-source"
    with pytest.raises(upgrade_compose.UpgradeError, match="digest together"):
        upgrade_compose.portable_source_runtime(opts, source, "b" * 64, target)
    opts.source_runtime_sha256 = "c" * 64
    checked = []

    def verify(path, digest):
        checked.append((path, digest))
        return runtime

    monkeypatch.setattr(upgrade_compose, "verify", verify)
    assert upgrade_compose.portable_source_runtime(opts, source, "b" * 64, target) == (
        runtime,
        opts.source_runtime_release,
        opts.source_runtime_sha256,
    )
    assert checked == [(opts.source_runtime_release, opts.source_runtime_sha256)]
    with pytest.raises(upgrade_compose.UpgradeError, match="same Docker image store"):
        upgrade_compose.portable_source_runtime(opts, source, "b" * 64, source)
