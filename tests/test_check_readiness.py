"""Public monitoring checks for CPU-only sites, shared GPUs and individual exercises."""

import json
import subprocess
import sys
from email.message import Message
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

from scripts import check_readiness as probe
from scripts import public_site

SERVER = "https://practice.example.org"
HEALTH = {"status": "ok", "evaluation": "available", "gpu_evaluation": "unavailable"}


def test_cli_needs_only_the_standard_library(tmp_path):
    result = subprocess.run(
        [sys.executable, "-IS", str(Path(probe.__file__).resolve()), "--help"],
        cwd=tmp_path,
        capture_output=True,
        timeout=15,
        check=True,
    )
    for option in (b"--require-cpu", b"--require-gpu", b"--problem"):
        assert option in result.stdout


@pytest.mark.parametrize(
    "arguments",
    [
        ["--server", SERVER],
        ["--server", "https://user:PRIVATE@host", "--require-gpu"],
        ["--server", SERVER + "/?token=PRIVATE", "--require-cpu"],
        ["--server", SERVER, "--problem", "sum-positive", "--problem", "../PRIVATE"],
        ["--server", SERVER, "--require-cpu", "--problem", "name?key=PRIVATE"],
        ["--server", SERVER, "--problem", "x" * 81],
    ],
)
def test_invalid_arguments_never_contact_the_site(arguments, monkeypatch, capsys):
    fetch = Mock()
    monkeypatch.setattr(probe, "fetch", fetch)
    with pytest.raises(SystemExit) as stopped:
        probe.main(arguments)
    assert stopped.value.code == 2
    fetch.assert_not_called()
    assert "PRIVATE" not in capsys.readouterr().err


@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        (["--require-cpu"], 0),
        (["--require-gpu"], 1),
        (["--require-cpu", "--require-gpu"], 1),
        (["--problem", "sum-positive"], 0),
        (["--require-cpu", "--problem", "numpy-attention"], 1),
    ],
)
def test_only_requested_features_need_to_be_ready(flags, expected, monkeypatch, capsys):
    def fetch(server, path):
        assert server == SERVER
        if path == "/health/":
            return json.dumps(HEALTH | {"note": "PRIVATE"})
        assert path in ("/problems/sum-positive/readiness/", "/problems/numpy-attention/readiness/")
        return json.dumps(
            {"version_id": 1, "available": "sum-positive" in path, "message": "PRIVATE"}
        )

    monkeypatch.setattr(probe, "fetch", fetch)
    assert probe.main(["--server", SERVER + "/", *flags]) == expected
    captured = capsys.readouterr()
    assert not captured.err and "PRIVATE" not in captured.out
    report = json.loads(captured.out)
    assert report["ok"] is (expected == 0)
    assert report["health"] == {"evaluation": "available", "gpu_evaluation": "unavailable"}


def test_unpublished_problem_and_offline_worker_are_distinct(monkeypatch, capsys):
    def fetch(server, path):
        if path == "/health/":
            return json.dumps(HEALTH)
        if path == "/problems/withdrawn/readiness/":
            raise ValueError("HTTP 404 PRIVATE")
        return json.dumps({"available": False, "version_id": 23})

    request = Mock(side_effect=fetch)
    monkeypatch.setattr(probe, "fetch", request)
    args = ["--problem", "withdrawn", "--problem", "waiting", "--problem", "waiting"]
    assert probe.main(["--server", SERVER, *args]) == 1
    assert request.call_count == 3
    report = json.loads(capsys.readouterr().out)
    assert report["problems"] == {
        "withdrawn": None,
        "waiting": {"available": False, "version_id": 23},
    }


def test_gpu_checks_are_independent_of_cpu_and_anonymous(monkeypatch):
    def read(request, timeout):
        assert request.get_method() == "GET" and request.data is None
        assert request.headers == {"Accept": "application/json", "Cache-control": "no-cache"}
        if request.full_url == SERVER + "/health/":
            data = {"status": "ok", "gpu_evaluation": "available", "evaluation": "unavailable"}
        else:
            assert request.full_url == SERVER + "/problems/cuda-vector-add/readiness/"
            data = {"available": True, "version_id": 27, "message": "Ready"}
        response = BytesIO(json.dumps(data).encode())
        response.status = 200
        response.headers = Message()
        response.headers["Content-Type"] = "application/json; charset=utf-8"
        return response

    monkeypatch.setattr(public_site, "build_opener", lambda *args: Mock(open=read))
    assert probe.check(SERVER, gpu=True, problems=["cuda-vector-add"])["ok"]
    assert not probe.check(SERVER, cpu=True, gpu=True)["ok"]


@pytest.mark.parametrize(
    "body",
    [
        b"not-json",
        b"[]",
        b'{"status":"ok","evaluation":"available"}',
        b'{"status":"ok","evaluation":"available","gpu_evaluation":"unknown"}',
        b'{"status":"ok","evaluation":"available","gpu_evaluation":false}',
        b'{"status":"failed","status":"ok","evaluation":"available","gpu_evaluation":"available"}',
        b"[" * 5000,
    ],
)
def test_invalid_health_stops_before_problem_checks(body, monkeypatch):
    fetch = Mock(return_value=body)
    monkeypatch.setattr(probe, "fetch", fetch)
    assert probe.check(SERVER, problems=["task"]) == {"health": None, "ok": False, "problems": {}}
    fetch.assert_called_once_with(SERVER, "/health/")


@pytest.mark.parametrize(
    "row",
    [
        {"available": 1, "version_id": 1},
        {"available": "true", "version_id": 1},
        {"available": True, "version_id": True},
        {"available": True, "version_id": 0},
        {"available": True},
    ],
)
def test_problem_needs_a_boolean_and_a_version(monkeypatch, row):
    monkeypatch.setattr(probe, "fetch", Mock(side_effect=[json.dumps(HEALTH), json.dumps(row)]))
    report = probe.check(SERVER, problems=["task"])
    assert not report["ok"] and report["problems"] == {"task": None}


@pytest.mark.parametrize("failure", ["redirect", "timeout", "html", "oversize", "http"])
def test_no_credentials_redirects_or_unverified_response_output(failure, monkeypatch, capsys):
    def opener(proxy, redirect):
        assert proxy.proxies == {}
        response = BytesIO(b"PRIVATE" * (public_site.MAX_RESPONSE if failure == "oversize" else 1))
        response.status = 200
        response.headers = Message()
        response.headers["Content-Type"] = "text/html" if failure == "html" else "application/json"

        def read(request, timeout):
            assert request.full_url == SERVER + "/health/"
            assert request.get_method() == "GET" and request.data is None
            assert timeout == 6
            if failure == "timeout":
                raise TimeoutError("PRIVATE")
            if failure == "http":
                raise HTTPError(SERVER, 503, "PRIVATE", {}, None)
            if failure == "redirect":
                redirect.redirect_request(request, None, 302, "PRIVATE", {}, SERVER + "/login/")
                pytest.fail("Unexpected redirect")
            return response

        return Mock(open=read)

    monkeypatch.setattr(public_site, "build_opener", opener)
    assert probe.main(["--server", SERVER, "--require-cpu"]) == 1
    captured = capsys.readouterr()
    assert not captured.err
    assert json.loads(captured.out) == {"ok": False, "health": None, "problems": {}}
