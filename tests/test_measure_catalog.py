"""Checks for the read-only sampling command, without a running deployment."""

import json
import subprocess
import sys
from collections import Counter
from email.message import Message
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

from scripts import measure_catalog as timings

ORIGIN = "http://127.0.0.1:8010"
HEALTH = {"status": "ok", "evaluation": "available", "gpu_evaluation": "unavailable"}


def test_script_help_works_outside_the_project(tmp_path):
    result = subprocess.run(
        [sys.executable, "-I", str(Path(timings.__file__).resolve()), "--help"],
        cwd=tmp_path,
        capture_output=True,
        check=True,
        timeout=15,
    )
    assert b"--server" in result.stdout and b"--rounds" in result.stdout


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
    response = BytesIO(b"x" * (timings.MAX_RESPONSE + 1))
    response.status = 200
    response.headers = Message()
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    opener = Mock()
    opener.open.return_value = response
    monkeypatch.setattr(timings, "build_opener", lambda *args: opener)
    with pytest.raises(ValueError, match="too large"):
        timings.fetch(ORIGIN, "/practice/", "en")
    (req,) = opener.open.call_args.args
    assert req.get_method() == "GET" and req.data is None
    assert req.headers == {"Cookie": "django_language=en"}
    assert response.closed


def test_health_failure_does_not_emit_response_or_continue(monkeypatch):
    error = HTTPError(ORIGIN, 503, "internal details", {}, None)
    client = Mock()
    client.open.side_effect = error
    monkeypatch.setattr(timings, "build_opener", lambda *args: client)
    with pytest.raises(ValueError, match="HTTP 503 on /health/") as failure:
        timings.measure(ORIGIN, 50)
    assert "internal details" not in str(failure.value)
    client.open.assert_called_once()
