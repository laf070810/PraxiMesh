"""Verify the same Gunicorn configuration used by direct and proxied sites."""

import runpy
from pathlib import Path

import pytest
from gunicorn.config import Config


@pytest.mark.parametrize("proxy", [None, "0", "1"])
def test_only_tls_proxy_deployments_close_idle_upstreams(monkeypatch, proxy):
    if proxy is None:
        monkeypatch.delenv("TRUST_TLS_PROXY", raising=False)
    else:
        monkeypatch.setenv("TRUST_TLS_PROXY", proxy)
    source = Path(__file__).resolve().parents[1] / "gunicorn.conf.py"
    settings = runpy.run_path(str(source))
    config = Config()
    direct = config.keepalive
    for key, value in settings.items():
        if key in config.settings:
            config.set(key, value)
    assert config.keepalive == (0 if proxy == "1" else direct)
    assert config.forwarded_allow_ips == []
    assert config.threads == 2
