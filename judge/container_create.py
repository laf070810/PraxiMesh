"""Bind one Docker create to its original socket, CLI process and private journal."""

import os
import socket
import stat
import struct
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from judge.gpu_command import CommandFailure, run_command
from judge.sandbox import SandboxUnavailable

# The child keeps its PID when it execs Docker. EOF also covers the parent dying
# before its durable dispatch record was published.
WAIT_FOR_DISPATCH = """\
import os, sys
fd = int(sys.argv[1])
permitted = os.read(fd, 1) == b"G"
os.close(fd)
if not permitted:
    sys.exit(1)
os.execvp(sys.argv[2], sys.argv[2:])
"""


def process_context():
    if not os.path.samestat(os.stat("/proc/self"), os.stat(f"/proc/{os.getpid()}")):
        raise SandboxUnavailable(
            "Docker control processes require the current PID namespace's procfs"
        )
    namespace = os.stat("/proc/self/ns/pid")
    return {
        "boot": str(uuid.UUID(Path("/proc/sys/kernel/random/boot_id").read_text().strip())),
        "pid_namespace": [namespace.st_dev, namespace.st_ino],
    }


def process_identity(pid):
    data = Path(f"/proc/{pid}/stat").read_bytes()
    prefix, _, fields = data.rpartition(b") ")
    number, name = prefix.split(b" (", 1)
    if int(number) != pid or not fields:
        raise SandboxUnavailable("Cannot identify the original Docker control process")
    return [pid, int(fields.split()[19])], name


def daemon_process(address):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
        peer.settimeout(2)
        peer.connect(address)
        pid, uid, _gid = struct.unpack(
            "3i", peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
        )
        if pid <= 1 or uid != os.getuid():
            return None
        try:
            identity, name = process_identity(pid)
            with Path(f"/proc/{pid}/cmdline").open("rb") as command:
                program = os.path.basename(command.read(4096).partition(b"\0")[0])
            if name != b"dockerd" or program != b"dockerd" or process_identity(pid)[0] != identity:
                return None
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            return None
        return identity


@contextmanager
def pinned_socket(engine):
    engine.check_socket()
    fd = os.open(engine.path, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        if not stat.S_ISSOCK(info.st_mode) or (info.st_dev, info.st_ino) != engine.identity:
            raise SandboxUnavailable("Docker create socket identity changed")
        yield fd, f"/proc/self/fd/{fd}"
    finally:
        os.close(fd)


def pair(value, minimum):
    return (
        type(value) is list
        and len(value) == 2
        and all(type(n) is int and n >= minimum for n in value)
    )


def validate_request(request):
    try:
        valid = (
            type(request) is dict
            and set(request) == {"boot", "pid_namespace", "socket", "client", "daemon"}
            and str(uuid.UUID(request["boot"])) == request["boot"]
            and pair(request["pid_namespace"], 0)
            and pair(request["socket"], 0)
            and pair(request["client"], 1)
            and (request["daemon"] is None or pair(request["daemon"], 1))
            and request["client"] != request["daemon"]
        )
    except (ValueError, TypeError, AttributeError):
        valid = False
    if not valid:
        raise SandboxUnavailable("Invalid durable Docker create request")


def run_create(engine, arguments, *, config, env, deadline, on_tick, record):
    if arguments[:2] != ("container", "create"):
        raise ValueError("Only a task container creation can use a dispatch record")
    with pinned_socket(engine) as (sock_fd, address):
        context = process_context()
        context.update(socket=list(engine.identity), daemon=daemon_process(address))
        read_fd, release_fd = os.pipe2(os.O_CLOEXEC)
        try:

            def dispatch(pid):
                client, _ = process_identity(pid)
                request = {**context, "client": client}
                validate_request(request)
                revoke_unsent = record(request)
                if time.monotonic() >= deadline:
                    if revoke_unsent is not None:
                        revoke_unsent()
                    raise CommandFailure("Private runtime command exceeded its deadline")
                try:
                    os.write(release_fd, b"G")
                except BrokenPipeError:
                    if revoke_unsent is not None:
                        revoke_unsent()
                    raise

            return run_command(
                [
                    sys.executable,
                    "-I",
                    "-S",
                    "-c",
                    WAIT_FOR_DISPATCH,
                    str(read_fd),
                    "docker",
                    "--config",
                    config,
                    "--host",
                    "unix://" + address,
                    *arguments,
                ],
                env=env,
                deadline=deadline,
                seconds=4,
                on_tick=on_tick,
                max_output=256 * 1024,
                pass_fds=(read_fd, sock_fd),
                on_spawn=dispatch,
            )
        finally:
            os.close(release_fd)
            os.close(read_fd)


def request_ended(engine, request):
    """A missing name alone cannot attest to the outcome of an unacknowledged create."""
    validate_request(request)
    current = process_context()
    if (
        request["daemon"] is None
        or any(request[k] != value for k, value in current.items())
        or request["socket"] == list(engine.identity)
    ):
        return False
    with pinned_socket(engine) as (_fd, address):
        peer = daemon_process(address)
        if peer is None or peer == request["daemon"]:
            return False
        for original in (request["client"], request["daemon"]):
            try:
                actual, _ = process_identity(original[0])
            except (FileNotFoundError, ProcessLookupError):
                continue
            if actual == original:
                return False
        engine.check_socket()
    return True
