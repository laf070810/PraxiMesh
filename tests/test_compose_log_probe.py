"""Distinguish a complete retained suffix from missing or unbounded logs."""

import json
from unittest.mock import Mock

import pytest

from scripts import compose_log_probe as logs


def output(indexes):
    return "\n".join(f"{index:08d}".ljust(logs.LINE_BYTES - 1, ".") for index in indexes)


def test_accepts_contiguous_tail_with_metadata_overhead():
    assert logs.check_records(output(range(6, 20)), 20, 8, 2) == {
        "written": 20,
        "retained": 14,
        "first": 6,
        "last": 19,
    }


@pytest.mark.parametrize(
    "indexes",
    [range(20), range(12, 20), [], range(5, 19), [*range(6, 10), *range(11, 20)]],
)
def test_detects_missing_rotation_truncation_wrong_end_and_gaps(indexes):
    with pytest.raises(ValueError):
        logs.check_records(output(indexes), 20, 8, 2)


def test_cannot_probe_a_mutable_image_or_unknown_role():
    run = Mock()
    with pytest.raises(ValueError, match="immutable"):
        logs.probe_rotation(run, "web:latest", "web")
    with pytest.raises(ValueError, match="Unknown"):
        logs.probe_rotation(run, "sha256:" + "a" * 64, "other")
    run.assert_not_called()


@pytest.mark.parametrize(
    "failure", ["replacement", "limits", "timeout", "changed", "gpu", "option"]
)
def test_cleanup_only_after_confirming_the_exact_probe(failure):
    commands = []
    cid = "0" * 64
    image = "sha256:" + "1" * 64

    def run(op, *args, private=False, timeout=None):
        assert private
        commands.append((op, args))
        if op == "create":
            assert "--network=none" in args and "--read-only" in args
            assert "--no-healthcheck" in args
            return cid
        assert args[-1] == cid
        if op == "inspect":
            assert args[0] == "--type=container"
            label = next(s for s in commands[0][1] if s.startswith("--label="))
            _, key, token = label.split("=")
            if failure == "changed" and commands[-2][0] == "wait":
                token = "replaced"
            info = {
                "Id": cid,
                "Image": image,
                "Config": {"Labels": {key: token if failure != "replacement" else "other"}},
                "HostConfig": {
                    "NetworkMode": "none",
                    "DeviceRequests": [{"Capabilities": [["gpu"]]}] if failure == "gpu" else [],
                    "LogConfig": {
                        "Type": "local",
                        "Config": {} if failure == "limits" else logs.settings("web"),
                    },
                },
                "Mounts": [],
            }
            if failure == "option":
                info["HostConfig"]["LogConfig"]["Config"]["tag"] = "unexpected"
            return json.dumps([info])
        if op == "wait":
            assert timeout
            raise TimeoutError

    with pytest.raises(TimeoutError if failure == "timeout" else ValueError):
        logs.probe_rotation(run, image, "web", exact_options=True)
    expected = ["create", "inspect"]
    if failure in {"timeout", "changed"}:
        expected += ["start", "wait"]
    if failure != "replacement":
        expected.append("inspect")
    if failure not in {"replacement", "changed"}:
        expected.append("rm")
    assert [op for op, _ in commands] == expected
