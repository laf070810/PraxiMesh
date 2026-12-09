import os
import socket
import stat
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from judge import container_create
from judge.container_service import LocalEngine
from judge.gpu_command import CommandFailure
from tests.test_container_journal import REQUEST


def test_expired_publication_revokes_only_permission_that_was_never_sent(tmp_path, monkeypatch):
    path = tmp_path / "docker.sock"
    states = []
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(path))
        listener.listen(3)
        engine = LocalEngine(path)

        def record(request):
            states.append(("issued", request["client"]))
            monkeypatch.setattr(
                container_create, "time", SimpleNamespace(monotonic=lambda: float("inf"))
            )
            return lambda: states.append(("unsent", request["client"]))

        with pytest.raises(CommandFailure, match="deadline"):
            engine.run("container", "create", record_creation=record)
    assert len(states) == 2 and states[0][0] == "issued" and states[1] == ("unsent", states[0][1])


@pytest.mark.parametrize("allow", [True, False])
def test_real_child_waits_for_durable_permission_and_uses_the_pinned_socket(
    tmp_path, monkeypatch, allow
):
    path = tmp_path / "docker.sock"
    marker = tmp_path / "called"
    cli = tmp_path / "docker"
    cli.write_text(
        "#!/usr/bin/env python3\n"
        "import os,sys,stat\n"
        "from pathlib import Path\n"
        "address=sys.argv[sys.argv.index('--host')+1].removeprefix('unix://')\n"
        "assert address.startswith('/proc/self/fd/')\n"
        "s=os.stat(address);assert stat.S_ISSOCK(s.st_mode)\n"
        f"Path({str(marker)!r}).write_text(f'{{os.getpid()}} {{s.st_dev}} {{s.st_ino}}')\n"
    )
    cli.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    requests = []
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(path))
        listener.listen(3)
        engine = LocalEngine(path)

        def record(request):
            assert not marker.exists()
            assert request["socket"] == list(engine.identity)
            assert container_create.process_identity(request["client"][0])[0] == request["client"]
            requests.append(request)
            if not allow:
                raise OSError("fixed journal write failure")

        if allow:
            engine.run("container", "create", record_creation=record)
            assert list(map(int, marker.read_text().split())) == [
                requests[0]["client"][0],
                *engine.identity,
            ]
        else:
            with pytest.raises(OSError, match="journal write failure"):
                engine.run("container", "create", record_creation=record)
            assert not marker.exists()
        assert len(requests) == 1
        assert stat.S_ISSOCK(path.stat().st_mode)


@pytest.mark.parametrize(
    "change,expected",
    [
        ("both-gone", True),
        ("reused-pids", True),
        ("client-alive", False),
        ("daemon-alive", False),
        ("same-socket", False),
        ("same-daemon", False),
        ("unknown-peer", False),
        ("unidentified-original", False),
        ("different-boot", False),
        ("different-pid-namespace", False),
    ],
)
def test_absence_requires_original_client_and_daemon_to_have_ended(monkeypatch, change, expected):
    request = dict(REQUEST)
    context = {k: request[k] for k in ("boot", "pid_namespace")}
    engine = type("Engine", (), {"identity": (8, 25), "check_socket": lambda self: None})()
    if change == "same-socket":
        engine.identity = tuple(request["socket"])
    if change == "unidentified-original":
        request["daemon"] = None
    if change == "different-boot":
        context["boot"] = "32387a29-732a-4110-9868-335b3dc86164"
    if change == "different-pid-namespace":
        context["pid_namespace"] = [9, 110]
    monkeypatch.setattr(container_create, "process_context", lambda: context)

    @contextmanager
    def pinned(_engine):
        yield 3, "/proc/self/fd/3"

    monkeypatch.setattr(container_create, "pinned_socket", pinned)
    peer = {"same-daemon": request["daemon"], "unknown-peer": None}.get(change, [141, 700])
    monkeypatch.setattr(container_create, "daemon_process", lambda _address: peer)

    def process(pid):
        if change == "reused-pids":
            return [pid, 900], b"dockerd"
        if change in {"client-alive", "daemon-alive"}:
            original = request[change.split("-")[0]]
            if original[0] == pid:
                return original, b"dockerd"
        raise FileNotFoundError

    monkeypatch.setattr(container_create, "process_identity", process)
    assert container_create.request_ended(engine, request) is expected
