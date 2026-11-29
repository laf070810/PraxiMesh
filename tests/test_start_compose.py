import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import start_compose


@pytest.mark.parametrize("partial", [["--release", "/some/release"], ["--sha256", "a" * 64]])
def test_custom_release_requires_its_own_digest(tmp_path, partial):
    with pytest.raises(SystemExit) as failure:
        start_compose.main(
            ["--state", str(tmp_path / "site"), "--docker-socket", "/unused", *partial]
        )
    assert failure.value.code == 2 and not (tmp_path / "site").exists()


@pytest.mark.parametrize("gpu,kind", [(None, "cpu"), ("GPU-selected", "four-image")])
@pytest.mark.parametrize("oci", [False, True])
def test_first_install_selects_the_reviewed_local_package(tmp_path, monkeypatch, gpu, kind, oci):
    status = (
        [["driver-type", "io.containerd.snapshotter.v1"]]
        if oci
        else [["Backing Filesystem", "xfs"]]
    )
    options = SimpleNamespace(state=tmp_path / "site", gpu=gpu, docker_socket="chosen-socket")

    def engine(socket):
        assert socket == options.docker_socket
        return SimpleNamespace(verify=lambda: {"DriverStatus": status})

    monkeypatch.setattr(start_compose, "LocalEngine", engine)
    monkeypatch.setattr(start_compose, "ROOT", tmp_path)
    variant = kind + ("-oci" if oci else "")
    package = tmp_path / "var/releases" / f"2026-11-29-cuda-optimization-{variant}-1"
    digest = start_compose.PACKAGES[variant]
    with pytest.raises(start_compose.StartupInputError, match=digest):
        start_compose.select_release(options)
    assert not options.state.exists()
    package.mkdir(parents=True)
    assert start_compose.select_release(options) == (package, digest)


@pytest.mark.parametrize("rows", [None, ["unknown"], [["driver-type", "unknown"]]])
def test_unknown_store_preserves_the_unprepared_site(tmp_path, monkeypatch, rows):
    options = SimpleNamespace(state=tmp_path / "site", gpu=None, docker_socket="socket")
    monkeypatch.setattr(
        start_compose,
        "LocalEngine",
        lambda _: SimpleNamespace(verify=lambda: {"DriverStatus": rows}),
    )
    with pytest.raises(start_compose.StartupInputError, match="--release and --sha256"):
        start_compose.select_release(options)
    assert not options.state.exists()


@pytest.mark.parametrize("upgraded", [False, True])
def test_repeated_start_uses_the_installed_generation(tmp_path, monkeypatch, upgraded):
    state = tmp_path / "private-site"
    state.mkdir(mode=0o700)
    saved = {"release": str(tmp_path / "old"), "release_sha256": "a" * 64}
    path = state / "installation.json"
    path.write_text(json.dumps(saved))
    path.chmod(0o600)
    current = {"release": str(tmp_path / "applied"), "release_sha256": "b" * 64}

    def selected(directory, original):
        assert directory == state and original == saved
        return current if upgraded else None

    monkeypatch.setattr(start_compose, "current_generation", selected)
    expected = current if upgraded else saved
    assert start_compose.select_release(SimpleNamespace(state=state)) == (
        Path(expected["release"]),
        expected["release_sha256"],
    )


@pytest.mark.parametrize("fail", [False, True])
def test_start_executes_only_the_prepared_launcher(tmp_path, monkeypatch, fail, capsys):
    commands = []

    def prepare(options):
        assert options.release == tmp_path / "custom" and options.sha256 == "a" * 64
        assert options.ai and options.gpu == "GPU-selected" and options.port == 8010
        if fail:
            raise ValueError("private failure details")
        return {"state": str(options.state), "start_command": "unused shell string"}

    monkeypatch.setattr(start_compose, "prepare", prepare)
    monkeypatch.setattr(
        start_compose.subprocess, "run", lambda args, *, check: commands.append((args, check))
    )
    state = tmp_path / "site with space"

    def published(args, *, text):
        assert args == ["sh", str(state / "compose.sh"), "port", "web", "8000"] and text
        return "0.0.0.0:8010\n"

    monkeypatch.setattr(start_compose.subprocess, "check_output", published)
    result = start_compose.main(
        [
            "--state",
            str(state),
            "--docker-socket",
            "/chosen/socket",
            "--port",
            "8010",
            "--release",
            str(tmp_path / "custom"),
            "--sha256",
            "a" * 64,
            "--ai",
            "--gpu",
            "GPU-selected",
        ]
    )
    output = capsys.readouterr()
    if fail:
        assert result != 0 and not commands and "private failure details" not in output.err
    else:
        assert result == 0 and commands == [
            (["sh", str(state / "compose.sh"), "up", "--build", "--detach"], True)
        ]
        assert json.loads(output.out)["health_url"] == "http://127.0.0.1:8010/health/"


@pytest.mark.parametrize(
    "bind,requested,published,expected",
    [
        ("127.0.0.1", 0, "127.0.0.1:32771", "http://127.0.0.1:32771/health/"),
        ("0.0.0.0", 0, "0.0.0.0:0", None),
        ("127.0.0.1", 8010, "0.0.0.0:8010", None),
        ("127.0.0.1", 8010, "127.0.0.1:8011", None),
        ("127.0.0.1", 0, "", None),
    ],
)
def test_report_uses_the_published_endpoint(monkeypatch, bind, requested, published, expected):
    monkeypatch.setattr(start_compose.subprocess, "check_output", lambda *a, **kw: published)
    if expected:
        assert start_compose.health_url("launcher", bind, requested) == expected
    else:
        with pytest.raises(start_compose.StartupInputError):
            start_compose.health_url("launcher", bind, requested)
