"""Certificate validation and route invariants of the operator's manual TLS reload."""

import hashlib
import json
import ssl
from contextlib import nullcontext

import pytest

from scripts import deploy_proxy, deploy_tls
from scripts.deploy_proxy import DeploymentProxy, ProxyError
from scripts.production_acceptance import issue_test_certificate, pki, run


def test_preflight_verifies_leaf_name_key_and_intermediates(tmp_path):
    _, issuer_key, _, trust = pki(tmp_path)
    intermediate = tmp_path / "intermediate"
    intermediate.mkdir()
    # Sign the fixture CSR as an intermediate, then use that CA to issue the actual leaf.
    extensions = intermediate / "ca.ext"
    extensions.write_text(
        "basicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign\n"
    )
    run(
        "openssl",
        "x509",
        "-req",
        "-in",
        str(tmp_path / "server.csr"),
        "-CA",
        str(tmp_path / "ca.pem"),
        "-CAkey",
        str(tmp_path / "ca.key"),
        "-CAcreateserial",
        "-days",
        "1",
        "-extfile",
        str(extensions),
        "-out",
        str(intermediate / "ca.pem"),
    )
    issuer_key.rename(intermediate / "ca.key")
    new = tmp_path / "site"
    new.mkdir()
    leaf, leaf_key, _ = issue_test_certificate(new, intermediate)
    expected = ssl.PEM_cert_to_DER_cert(leaf.read_text())
    with pytest.raises(ssl.SSLCertVerificationError):
        deploy_tls.verified_leaf(trust, "localhost", leaf, leaf_key)
    chain = leaf.read_text() + (intermediate / "ca.pem").read_text()
    leaf.write_text(chain)
    assert deploy_tls.verified_leaf(trust, "localhost", leaf, leaf_key) == expected
    assert deploy_tls.verified_leaf(trust, "127.0.0.1", leaf, leaf_key) == expected
    with pytest.raises(ssl.SSLCertVerificationError):
        deploy_tls.verified_leaf(trust, "other.example", leaf, leaf_key)
    with pytest.raises(ssl.SSLCertVerificationError):
        deploy_tls.verified_leaf(
            ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT), "localhost", leaf, leaf_key
        )
    with pytest.raises(ssl.SSLError):
        deploy_tls.verified_leaf(trust, "localhost", leaf, intermediate / "ca.key")


@pytest.fixture
def route(tmp_path, monkeypatch):
    cert, key, _, _ = pki(tmp_path)
    caddy = tmp_path / "caddy"
    caddy.touch(mode=0o700)
    proxy = DeploymentProxy(
        {
            "origin": "https://localhost:8123",
            "tls_cert": str(cert),
            "tls_key": str(key),
            "caddy": str(caddy),
        },
        tmp_path / "state",
    )
    proxy.ensure_directory()
    source = proxy._render(8443)
    proxy._persist(source)
    actual = {"mode": "active", "port": 8443}
    etag = '"/config/ original"'
    monkeypatch.setattr(proxy, "_current", lambda: (actual.copy(), etag))
    monkeypatch.setattr(proxy, "_adapt", lambda text, *, validate: {"source": text})
    calls = []

    def post(method, path, body, headers):
        assert (method, path, json.loads(body)) == ("POST", "/config/", {"source": source})
        assert headers == {
            "Content-Type": "application/json",
            "If-Match": etag,
            "Cache-Control": "must-revalidate",
        }
        calls.append(method)

    monkeypatch.setattr(proxy, "_request", post)

    def reload():
        return proxy.reload_tls(cafile=tmp_path / "ca.pem", check_lock=lambda: None)

    return proxy, calls, reload


def test_restart_intent_mismatch_preserves_live_route(route):
    proxy, posts, reload = route
    proxy._persist(proxy._render())
    with pytest.raises(ProxyError, match="restart route"):
        reload()
    assert not posts and proxy._read_restart() == proxy._render()


def test_expired_replacement_is_rejected_before_caddy_reload(route):
    proxy, posts, reload = route
    directory = proxy.tls_cert.parent
    run(
        "openssl",
        "x509",
        "-req",
        "-in",
        str(directory / "server.csr"),
        "-CA",
        str(directory / "ca.pem"),
        "-CAkey",
        str(directory / "ca.key"),
        "-days",
        "0",
        "-extfile",
        str(directory / "server.ext"),
        "-out",
        str(proxy.tls_cert),
    )
    with pytest.raises(ProxyError, match="validity") as failure:
        reload()
    assert isinstance(failure.value.__cause__, ssl.SSLCertVerificationError)
    assert failure.value.__cause__.verify_code == 10  # X509_V_ERR_CERT_HAS_EXPIRED
    assert not posts


def test_changed_key_during_validation_prevents_reload(route, monkeypatch):
    proxy, posts, reload = route

    def swap_key(source, *, validate):
        assert validate
        replacement = proxy.tls_key.with_suffix(".new")
        replacement.write_bytes(proxy.tls_key.read_bytes())
        replacement.replace(proxy.tls_key)
        return {"source": source}

    monkeypatch.setattr(proxy, "_adapt", swap_key)
    with pytest.raises(ProxyError, match="files changed"):
        reload()
    assert not posts


def test_original_lock_is_required_at_the_conditional_write(route):
    proxy, posts, _ = route
    checks = []

    def check():
        checks.append(True)
        if len(checks) == 2:
            raise RuntimeError("Deployment lock changed")

    with pytest.raises(RuntimeError, match="lock changed"):
        proxy.reload_tls(cafile=proxy.tls_cert.parent / "ca.pem", check_lock=check)
    assert not posts


def test_retry_after_lost_ack_requires_verified_listener(route, monkeypatch):
    proxy, posts, reload = route
    restart = proxy.config_path.stat()
    post = proxy._request

    def lost(*args, **kwargs):
        post(*args, **kwargs)
        raise ProxyError("no acknowledgement")

    monkeypatch.setattr(proxy, "_request", lost)
    with pytest.raises(ProxyError, match="no acknowledgement"):
        reload()
    monkeypatch.setattr(proxy, "_request", post)
    monkeypatch.setattr(deploy_proxy, "served_leaf", lambda *args: (b"previous leaf", "date"))
    with pytest.raises(ProxyError, match="did not present"):
        reload()
    leaf = ssl.PEM_cert_to_DER_cert(proxy.tls_cert.read_text())
    monkeypatch.setattr(deploy_proxy, "served_leaf", lambda *args: (leaf, "date"))
    assert reload() == {
        "proxy_mode": "active",
        "certificate_sha256": hashlib.sha256(leaf).hexdigest(),
        "not_after": "date",
    }
    assert posts == ["POST"] * 3
    assert proxy.config_path.stat().st_ino == restart.st_ino
    assert proxy.config_path.stat().st_mtime_ns == restart.st_mtime_ns


@pytest.mark.parametrize(
    ("bind", "address"),
    [("0.0.0.0", "127.0.0.1"), ("::", "::1"), ("::1", "::1"), ("127.0.0.2", "127.0.0.2")],
)
def test_listener_checks_configured_socket_with_original_host(monkeypatch, bind, address):
    def connect(endpoint, *, timeout):
        assert endpoint == (address, 443) and timeout > 0
        return nullcontext("original socket")

    class Peer:
        def wrap_socket(self, raw, *, server_hostname):
            assert raw == "original socket" and server_hostname == "learn.example"
            return nullcontext(self)

        def getpeercert(self, binary_form=False):
            return b"leaf" if binary_form else {"notAfter": "date"}

    monkeypatch.setattr(deploy_tls.socket, "create_connection", connect)
    assert deploy_tls.served_leaf(Peer(), "learn.example", bind, 443) == (b"leaf", "date")
