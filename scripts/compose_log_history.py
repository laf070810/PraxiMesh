"""Measure the time span of Docker log lines without copying their contents."""

import os
import re
import selectors
import subprocess
import tempfile
import time
from datetime import UTC, datetime

from judge.container_service import HEX_ID
from scripts.prepare_compose import compose_client_environment

MAX_BYTES = 128 * 1024 * 1024
READ_SECONDS = 30
PREFIX_BYTES = 31  # 2026-12-30T00:00:00.000000000Z and one space
STAMP = re.compile(rb"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{9}Z ")
BOUND = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def window_utc(start, end):
    """Only forward explicit, second-resolution absolute times to Docker."""

    def parse(value):
        if not BOUND.fullmatch(value):
            raise ValueError
        return datetime.fromisoformat(value).astimezone(UTC).isoformat().replace("+00:00", "Z")

    left, right = parse(start), parse(end)
    if left >= right:
        raise ValueError
    return left, right


class _Lines:
    def __init__(self, window):
        self.window = window
        self.first = self.last = None
        self.count = 0

    def add(self, prefix):
        if not STAMP.fullmatch(prefix):
            raise ValueError("Missing Docker timestamp")
        stamp = prefix[:-1].decode("ascii")
        second = stamp[:19] + "Z"
        datetime.fromisoformat(second)
        if self.window and not self.window[0] <= second < self.window[1]:
            return
        self.count += 1
        if self.first is None or stamp < self.first:
            self.first = stamp
        if self.last is None or stamp > self.last:
            self.last = stamp

    def result(self):
        if not self.count:
            return {"status": "empty", "lines": 0}
        # datetime rounds down to microseconds. Compare all nine digits before
        # reporting a whole second across a boundary.
        duration = datetime.fromisoformat(self.last[:19]) - datetime.fromisoformat(self.first[:19])
        return {
            "status": "ok",
            "lines": self.count,
            "first_utc": self.first,
            "last_utc": self.last,
            "span_seconds": int(duration.total_seconds()) - (self.last[20:29] < self.first[20:29]),
        }


def _read(process, window):
    deadline = time.monotonic() + READ_SECONDS
    remaining = MAX_BYTES
    lines = _Lines(window)
    with selectors.DefaultSelector() as streams:
        # Docker sends stderr records to a different pipe. Drain both and
        # retain at most the timestamp prefix of each unfinished line.
        for stream in (process.stdout, process.stderr):
            streams.register(stream, selectors.EVENT_READ, bytearray())
        while streams.get_map():
            seconds = deadline - time.monotonic()
            if seconds <= 0:
                return {"status": "limit"}
            for key, _ in streams.select(seconds):
                chunk = os.read(key.fd, min(65536, remaining + 1))
                remaining -= len(chunk)
                if remaining < 0:
                    return {"status": "limit"}
                prefix = key.data
                if not chunk:
                    streams.unregister(key.fileobj)
                    if prefix:
                        lines.add(prefix)
                    continue
                for i, part in enumerate(chunk.split(b"\n")):
                    if i:
                        lines.add(prefix)
                        prefix.clear()
                    prefix.extend(part[: PREFIX_BYTES - len(prefix)])
    if process.wait(timeout=max(0, deadline - time.monotonic())):
        return {"status": "unavailable"}
    return lines.result()


def history(engine, identifier, driver, window=None):
    if not HEX_ID.fullmatch(identifier):
        raise ValueError("Expected a complete container ID")
    if driver not in ("local", "json-file"):
        return {"status": "unsupported"}
    args = ["logs", "--timestamps"]
    if window:
        args.extend(["--since", window[0], "--until", window[1]])
    with tempfile.TemporaryDirectory(prefix="px-log-history-") as client:
        engine.check_socket()
        try:
            with subprocess.Popen(
                [
                    "docker",
                    "--config",
                    client,
                    "--host",
                    "unix://" + str(engine.path),
                    *args,
                    identifier,
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=compose_client_environment(client, engine.path),
            ) as child:
                try:
                    return _read(child, window)
                finally:
                    if child.poll() is None:
                        child.kill()
        except subprocess.TimeoutExpired:
            return {"status": "limit"}
        except (OSError, ValueError):
            return {"status": "unavailable"}
        finally:
            engine.check_socket()
