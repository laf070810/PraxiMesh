"""Checks for the read-only sampling command, without a running deployment."""

import json
import subprocess
import sys
from collections import Counter
from email.message import Message
from http.client import HTTPResponse
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

from scripts import measure_catalog as timings
from scripts import public_site

ORIGIN = "http://127.0.0.1:8010"
HEALTH = {"status": "ok", "evaluation": "available", "gpu_evaluation": "unavailable"}


def test_script_help_works_outside_the_project(tmp_path):
    result = subprocess.run(
        [sys.executable, "-IS", str(Path(timings.__file__).resolve()), "--help"],
        cwd=tmp_path,
        capture_output=True,
        check=True,
        timeout=15,
    )
    assert b"--server" in result.stdout and b"--rounds" in result.stdout


def test_catalog_and_https_timings_use_the_same_nearest_rank():
    from scripts import production_acceptance

    assert production_acceptance.percentiles is timings.percentiles
    assert timings.percentiles([i / 100 + 0.00009 for i in range(100, 0, -1)]) == {
        "p50": 0.5001,
        "p95": 0.9501,
        "p99": 0.9901,
    }


@pytest.mark.parametrize(
    "bad",
    [
        "file:///tmp/catalog",
        "http://user:password@localhost/",
        "https://example.org/path",
        "http://localhost/?token=bad",
        "http://localhost/#bad",
        "https://local host",
        "http://localhost:",
        "http://localhost:65536/",
    ],
)
def test_expects_origin_without_credentials_or_path(bad):
    with pytest.raises(ValueError):
        timings.site_origin(bad)


def test_round_limits_before_contacting_site(monkeypatch):
    fetch = Mock()
    monkeypatch.setattr(timings, "fetch", fetch)
    for rounds in (0, 51):
        with pytest.raises(ValueError, match="rounds"):
            timings.measure(ORIGIN, rounds)
    fetch.assert_not_called()


@pytest.mark.parametrize(
    "server",
    [
        "https://example.org:8443",
        "http://127.0.0.1",
        "http://127.0.0.1.example.org:8010",
        "http://localhost:8010",
        "http://[::1]:8010",
    ],
)
def test_local_bursts_require_explicit_loopback_before_any_request(monkeypatch, server):
    fetch = Mock()
    monkeypatch.setattr(timings, "fetch", fetch)
    with pytest.raises(ValueError, match="127.0.0.1"):
        timings.measure(server, 1, local_bursts=True)
    fetch.assert_not_called()


def test_local_bursts_are_balanced_and_never_catch_up_after_a_slow_batch(monkeypatch):
    calls = Counter()
    sleeps = []
    elapsed = [0]
    batch = set()

    def read(server, path, language):
        calls[path, language] += 1
        if calls[path, language] == 1:
            return 100  # Warmup.
        batch.add((path, language))
        return 0.1

    def sleep(seconds):
        assert len(batch) == 8 and len({path for path, _ in batch}) == 4
        batch.clear()
        sleeps.append(seconds)
        elapsed[0] += seconds

    def now():
        if batch and not sleeps:
            elapsed[0] += 1.5
        return elapsed[0]

    health = Mock(return_value=json.dumps(HEALTH).encode())
    monkeypatch.setattr(timings, "time", Mock(monotonic=now, sleep=sleep))
    monkeypatch.setattr(timings, "fetch", health)
    monkeypatch.setattr(timings, "read_page", read)
    report = timings.measure(ORIGIN, 50, local_bursts=True)
    assert report["requests"] == 7200 and report["seconds"] == 900.5
    assert len(calls) == 18 and set(calls.values()) == {401}
    assert sleeps == [0] + [1] * 899
    assert health.call_count == 31
    assert report["latency_seconds"]["p95"] == 0.1
    assert report["bursts"]["count"] == 900 and report["bursts"]["clients"] == 8
    assert report["bursts"]["over_one_second"] == 1


def test_fixed_pairs_exclude_warmup_and_report_every_health_sample(monkeypatch):
    calls = Counter()
    sleeps = []
    clock = [0.0]

    def read(server, path, language):
        assert server == ORIGIN
        calls[path, language] += 1
        if calls[path, language] == 1:
            return 100
        return 0.1 if language == "en" else 0.2

    def sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr(timings, "time", Mock(monotonic=lambda: clock[0], sleep=sleep))
    monkeypatch.setattr(timings, "read_page", read)
    health = Mock(return_value=json.dumps(HEALTH).encode())
    monkeypatch.setattr(timings, "fetch", health)
    report = timings.measure(ORIGIN + "/", 50)
    assert len(calls) == 18 and set(calls.values()) == {51}
    assert report["requests"] == 900 and sleeps == [2] * 450
    assert "bursts" not in report
    assert report["seconds"] == 900
    assert report["health"] == {"evaluation_available": 31, "gpu_evaluation_unavailable": 31}
    assert health.call_count == 31
    assert report["latency_seconds"] == {"p50": 0.1, "p95": 0.2, "p99": 0.2}
    assert report["languages_seconds"]["zh-hans"]["p50"] == 0.2
    assert report["languages_seconds"]["en"]["p95"] == 0.1
    assert set(report["pages_seconds"]) == timings.PAGES.keys()


def test_catalog_or_locale_mismatch_stops_before_the_first_timed_pair(monkeypatch):
    wrong_locale = b'<html lang="en"><main id="main"><a href="/practice/">'
    monkeypatch.setattr(
        timings, "fetch", Mock(side_effect=[json.dumps(HEALTH).encode(), wrong_locale])
    )
    with pytest.raises(ValueError, match="zh-hans"):
        timings.measure(ORIGIN, 1)
    page = b'<html lang="en"><main id="main"><a href="/problems/argmax-first/">'
    monkeypatch.setattr(timings, "fetch", Mock(return_value=page))
    with pytest.raises(ValueError, match="/practice/"):
        timings.read_page(ORIGIN, "/practice/", "en")


def test_get_uses_only_language_cookie_and_bounds_the_response(monkeypatch):
    response = BytesIO(b"x" * (public_site.MAX_RESPONSE + 1))
    response.status = 200
    response.headers = Message()
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    opener = Mock()
    opener.open.return_value = response
    monkeypatch.setattr(public_site, "build_opener", lambda *args: opener)
    with pytest.raises(ValueError, match="too large"):
        timings.fetch(ORIGIN, "/practice/", "en")
    (req,) = opener.open.call_args.args
    assert req.get_method() == "GET" and req.data is None
    assert req.headers == {"Cookie": "django_language=en"}
    assert response.closed


def http_response(monkeypatch, headers, body):
    socket = Mock()
    socket.makefile.return_value = BytesIO(
        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n" + headers + b"\r\n" + body
    )
    response = HTTPResponse(socket)
    response.begin()
    monkeypatch.setattr(
        public_site, "build_opener", lambda *args: Mock(open=Mock(return_value=response))
    )
    return response


@pytest.mark.parametrize(
    "headers",
    [
        b"Content-Length: 128\r\n",
        b"Content-Length: PRIVATE\r\n",
        b"Content-Length: 2\r\nContent-Length: 128\r\n",
    ],
)
def test_bounded_read_rejects_incomplete_or_ambiguous_responses(monkeypatch, headers):
    response = http_response(monkeypatch, headers, b"{}")
    with pytest.raises(ValueError, match="response length") as failure:
        public_site.fetch(ORIGIN, "/health/")
    assert response.closed and "PRIVATE" not in str(failure.value)


@pytest.mark.parametrize(
    "headers,body",
    [
        (b"Content-Length: 2\r\n", b"{}"),
        (b"", b"{}"),
        (b"Transfer-Encoding: chunked\r\n", b"2\r\n{}\r\n0\r\n\r\n"),
    ],
)
def test_public_monitor_accepts_complete_http_responses(monkeypatch, headers, body):
    response = http_response(monkeypatch, headers, body)
    assert public_site.fetch(ORIGIN, "/health/") == b"{}"
    assert response.closed


def test_health_failure_does_not_emit_response_or_continue(monkeypatch):
    error = HTTPError(ORIGIN, 503, "internal details", {}, None)
    client = Mock()
    client.open.side_effect = error
    monkeypatch.setattr(public_site, "build_opener", lambda *args: client)
    with pytest.raises(ValueError, match="HTTP 503 on /health/") as failure:
        timings.measure(ORIGIN, 50)
    assert "internal details" not in str(failure.value)
    client.open.assert_called_once()
