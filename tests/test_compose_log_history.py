"""Bounded log time summaries using both Docker CLI pipes."""

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts import compose_log_history as logs

CONTAINER = "a" * 64
START = "2026-12-29T23:00:00Z"
END = "2026-12-30T01:00:00Z"
SECRET = "private-log-marker"


@pytest.fixture
def reader(tmp_path, monkeypatch):
    engine = SimpleNamespace(path=tmp_path / "docker.sock", check_socket=Mock())
    monkeypatch.setenv("DOCKER_HOST", "tcp://not-the-site:2375")
    monkeypatch.setenv("DOCKER_CONTEXT", SECRET)
    monkeypatch.setenv("HTTP_PROXY", SECRET)
    real_spawn = subprocess.Popen

    def run(program, *, window=None, driver="local"):
        children = []

        def spawn(args, *, env, **streams):
            client = Path(args[2])
            assert client.is_dir() and not list(client.iterdir())
            host = "unix://" + str(engine.path)
            expected = ["docker", "--config", str(client), "--host", host, "logs", "--timestamps"]
            if window:
                expected.extend(["--since", START, "--until", END])
            assert args == [*expected, CONTAINER]
            assert env["DOCKER_HOST"] == host and env["DOCKER_CONFIG"] == str(client)
            assert set(env) == {"PATH", "LC_ALL", "DOCKER_CONFIG", "DOCKER_HOST"}
            assert streams == {
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
            }
            child = real_spawn(
                [sys.executable, "-ISB", "-c", "import os, time\n" + program], **streams
            )
            children.append((child, client))
            return child

        monkeypatch.setattr(logs.subprocess, "Popen", spawn)
        result = logs.history(engine, CONTAINER, driver, window)
        assert len(children) == 1
        child, client = children[0]
        assert child.poll() is not None and not client.exists()
        assert engine.check_socket.call_count == 2
        assert SECRET not in json.dumps(result)
        return result

    return run


def test_window_requires_offset_and_compares_in_utc():
    assert logs.window_utc("2026-12-30T07:00:00+08:00", "2026-12-29T20:00:00-05:00") == (START, END)


@pytest.mark.parametrize(
    "value",
    [
        END,
        "2026-12-30T09:00:01+08:00",
        "2026-12-30T01:00:00",
        "2026-12-31",
        "2026-02-30T00:00:00Z",
        "2026-12-29T07:00:00+08:61",
        "2026-12-29T23:00:00.123Z",
        "1h",
        "--follow",
    ],
)
def test_invalid_or_non_increasing_bounds_are_rejected(value):
    with pytest.raises(ValueError):
        logs.window_utc(value, END)


def test_mixed_streams_ns_boundary_and_time_like_text(reader, capsys):
    result = reader(
        f"""os.write(1, b'2026-12-30T00:00:02.000000000Z {SECRET}\\n')
os.write(2, b'2026-12-29T23:59:59.000000001Z 1970-01-01T00:00:00.000000000Z {SECRET}\\n')
os.write(1, b'2026-12-30T00:00:01.123456789Z final partial line')"""
    )
    assert result == {
        "status": "ok",
        "first_utc": "2026-12-29T23:59:59.000000001Z",
        "last_utc": "2026-12-30T00:00:02.000000000Z",
        "lines": 3,
        "span_seconds": 2,
    }
    assert capsys.readouterr() == ("", "")


def test_split_prefix_long_binary_line_and_separate_pipes(reader):
    # A partially printed line on stdout must not hold up a full stderr pipe.
    result = reader(
        """os.write(1,b'2026-12-')
os.write(2,b'2026-12-30T00:00:03.000000000Z '+b'\\xff' * 262144 + b'\\n')
os.write(1,b'30T00:00:00.000000000Z private\\rnot-another-line\\n')""",
        driver="json-file",
    )
    assert result["lines"] == 2 and result["span_seconds"] == 3


def test_half_open_window_even_when_cli_includes_boundary_lines(reader):
    result = reader(
        """for stamp in ('2026-12-29T22:59:59.999999999Z',
              '2026-12-29T23:00:00.000000000Z',
              '2026-12-30T00:59:59.999999999Z',
              '2026-12-30T01:00:00.000000000Z'):
    os.write(2, (stamp + ' hidden\\n').encode())""",
        window=(START, END),
    )
    assert result["lines"] == 2 and result["span_seconds"] == 7199
    assert result["first_utc"] == "2026-12-29T23:00:00.000000000Z"
    assert result["last_utc"] == "2026-12-30T00:59:59.999999999Z"


def test_empty_is_not_an_error(reader):
    assert reader("pass") == {"status": "empty", "lines": 0}


@pytest.mark.parametrize(
    "error",
    [
        "raise SystemExit(1)",
        f"os.write(2, b'{SECRET}\\n')",
        "os.write(1, b'2026-02-30T00:00:00.000000000Z invalid\\n')",
        "os.write(1, b'2026-12-30T00:')",
        "os.write(1, b'2026-12-30T00:00:01.12345678XZ bad\\n')",
    ],
)
def test_error_never_returns_a_partial_result(reader, error, capsys):
    assert reader(f"os.write(1, b'2026-12-30T00:00:01.000000000Z {SECRET}\\n')\n" + error) == {
        "status": "unavailable"
    }
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("close", [False, True])
def test_deadline_includes_child_exit(reader, close, monkeypatch):
    monkeypatch.setattr(logs, "READ_SECONDS", 0.15)
    program = ("os.close(1); os.close(2)\n" if close else "") + "time.sleep(10)"
    assert reader(program) == {"status": "limit"}


def test_output_limit_combines_both_pipes(reader, monkeypatch):
    monkeypatch.setattr(logs, "MAX_BYTES", 70)
    result = reader(
        """for fd in (1, 2):os.write(fd, b'2026-12-30T00:00:01.000000000Z hidden\\n')
time.sleep(10)"""
    )
    assert result == {"status": "limit"}


def test_no_remote_driver_or_partial_container_id(monkeypatch):
    monkeypatch.setattr(logs.subprocess, "Popen", Mock(side_effect=AssertionError))
    for driver in ("other", "none", "journald"):
        assert logs.history(None, CONTAINER, driver) == {"status": "unsupported"}
    for name in ("--follow", "web", "a" * 12, CONTAINER + "f"):
        with pytest.raises(ValueError):
            logs.history(None, name, "local")


def test_changed_socket_after_failed_read_is_not_ignored(monkeypatch):
    engine = SimpleNamespace(
        path=Path("/unused"), check_socket=Mock(side_effect=[None, RuntimeError])
    )
    monkeypatch.setattr(logs.subprocess, "Popen", Mock(side_effect=OSError(SECRET)))
    with pytest.raises(RuntimeError):
        logs.history(engine, CONTAINER, "local")
