"""Local launcher ownership only. No browser, database service or judge runs here."""

import signal
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts import browser_acceptance


@pytest.mark.parametrize(
    "phase,services",
    [("setup", 0), ("runserver", 1), ("judge_worker", 2), ("health", 2)],
)
def test_termination_cleans_owned_site(monkeypatch, tmp_path, phase, services):
    original = signal.getsignal(signal.SIGTERM)
    monkeypatch.setattr(sys, "argv", ["browser_acceptance.py", "--judge"])
    monkeypatch.setenv("BROWSER_ARTIFACTS", str(tmp_path))
    keep = tmp_path / "previous-run"
    keep.write_text("unrelated")
    site = None
    children = []

    def interrupt(*args, **kwargs):
        signal.raise_signal(signal.SIGTERM)

    def run(cmd, *, env, **kwargs):
        nonlocal site
        site = Path(env["SQLITE_PATH"]).parent
        assert site.name.startswith("praximesh-browser-")
        if phase == "setup":
            interrupt()

    def launch(cmd, **kwargs):
        child = Mock()
        child.poll.return_value = None
        child.terminate.side_effect = interrupt  # A repeated signal during cleanup.
        children.append(child)
        if cmd[2] == phase:
            interrupt()
        return child

    monkeypatch.setattr(browser_acceptance.subprocess, "run", run)
    monkeypatch.setattr(browser_acceptance.subprocess, "Popen", launch)
    port = Mock()
    port.getsockname.return_value = ("127.0.0.1", 8765)
    monkeypatch.setattr(
        browser_acceptance, "socket", SimpleNamespace(socket=lambda: nullcontext(port))
    )
    opener = Mock()
    opener.open.side_effect = interrupt
    monkeypatch.setattr(browser_acceptance.urllib.request, "build_opener", lambda *_: opener)

    with pytest.raises(SystemExit) as stopped:
        browser_acceptance.main()
    assert stopped.value.code == 143 and signal.getsignal(signal.SIGTERM) == original
    assert site and not site.exists()
    assert keep.read_text() == "unrelated"
    assert len(children) == services
    for child in children:
        child.terminate.assert_called_once_with()
        child.wait.assert_called_once_with(timeout=5)
