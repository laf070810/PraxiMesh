import errno
import json
import socket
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


@pytest.mark.parametrize(
    "gpu,kind", [(None, "cpu"), ("GPU-00000000-0000-4000-8000-000000000001", "four-image")]
)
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
    package = tmp_path / "var/releases" / f"2026-12-14-workspace-1679534-{variant}"
    digest = start_compose.PACKAGES[variant]
    with pytest.raises(start_compose.StartupInputError, match=digest):
        start_compose.select_release(options, None)
    assert not options.state.exists()
    package.mkdir(parents=True)
    assert start_compose.select_release(options, None) == (package, digest)


@pytest.mark.parametrize("rows", [None, ["unknown"], [["driver-type", "unknown"]]])
def test_unknown_store_preserves_the_unprepared_site(tmp_path, monkeypatch, rows):
    options = SimpleNamespace(state=tmp_path / "site", gpu=None, docker_socket="socket")
    monkeypatch.setattr(
        start_compose,
        "LocalEngine",
        lambda _: SimpleNamespace(verify=lambda: {"DriverStatus": rows}),
    )
    with pytest.raises(start_compose.StartupInputError, match="--release and --sha256"):
        start_compose.select_release(options, None)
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
    assert start_compose.select_release(
        SimpleNamespace(state=state), start_compose.saved_installation(state)
    ) == (
        Path(expected["release"]),
        expected["release_sha256"],
    )


@pytest.mark.parametrize(
    "web,pg,available,expected,addresses",
    [
        (0, 0, [43100, 43101], (43100, 43101), ["0.0.0.0", "127.0.0.1"]),
        (43100, 0, [43100, 43101], (43100, 43101), ["127.0.0.1", "127.0.0.1"]),
        (0, 43100, [43100, 43101], (43101, 43100), ["0.0.0.0", "0.0.0.0"]),
    ],
)
def test_new_automatic_ports_are_selected_on_the_host(
    monkeypatch, web, pg, available, expected, addresses
):
    numbers, bound, opened = iter(available), [], []

    class Listener:
        def __enter__(self):
            opened.append(self)
            return self

        def bind(self, address):
            assert address[1] == 0 and len(opened) == len(bound) + 1
            bound.append(address[0])
            self.port = next(numbers)

        def getsockname(self):
            return "127.0.0.1", self.port

        def __exit__(self, *_args):
            opened.remove(self)

    monkeypatch.setattr(start_compose.socket, "socket", lambda *args: Listener())
    options = SimpleNamespace(port=web, postgres_port=pg, bind="0.0.0.0")
    with start_compose.selected_ports(options, None):
        assert (options.port, options.postgres_port) == expected and bound == addresses
        assert len(opened) == len(addresses)
    assert not opened


@pytest.mark.parametrize(
    "saved,expected",
    [({"port": 8010}, (8010, 0)), ({"port": 0, "postgres_port": 15432}, (0, 15432))],
)
def test_automatic_port_replay_follows_original_bindings(monkeypatch, saved, expected):
    monkeypatch.setattr(
        start_compose.socket, "socket", lambda *args: pytest.fail("Unexpected new port")
    )
    options = SimpleNamespace(port=0, postgres_port=0, bind="127.0.0.1")
    with start_compose.selected_ports(options, saved):
        assert (options.port, options.postgres_port) == expected


def test_shared_node_options_require_the_selected_device(tmp_path, capsys):
    result = start_compose.main(
        ["--state", str(tmp_path / "site"), "--docker-socket", "/unused", "--slurm-idle"]
    )
    assert result == 1 and not (tmp_path / "site").exists()
    assert "explicit --gpu" in capsys.readouterr().err


def test_shared_node_wait_reports_contention_without_calling_compose(tmp_path, monkeypatch, capsys):
    def busy(options):
        assert options.slurm_idle and options.wait_gpu == 30 and options.idle_for == 8
        raise start_compose.GPUAvailabilityError("The selected GPU has external processes.")

    monkeypatch.setattr(start_compose, "prepare", busy)
    monkeypatch.setattr(
        start_compose, "start_services", lambda *a, **k: pytest.fail("started site")
    )
    assert (
        start_compose.main(
            [
                "--state",
                str(tmp_path / "site"),
                "--docker-socket",
                "/unused",
                "--release",
                str(tmp_path / "custom"),
                "--sha256",
                "a" * 64,
                "--postgres-port",
                "15432",
                "--gpu",
                "GPU-00000000-0000-4000-8000-000000000001",
                "--slurm-idle",
                "--wait-gpu",
                "30",
                "--idle-for",
                "8",
            ]
        )
        == 1
    )
    assert "external processes" in capsys.readouterr().err


def test_kernel_ports_remain_reserved_during_preparation():
    options = SimpleNamespace(port=0, postgres_port=0, bind="127.0.0.1")
    with start_compose.selected_ports(options, None):
        assert options.port != options.postgres_port
        for number in (options.port, options.postgres_port):
            with socket.socket() as other, pytest.raises(OSError) as failure:
                other.bind(("127.0.0.1", number))
            assert failure.value.errno == errno.EADDRINUSE
    for number in (options.port, options.postgres_port):
        with socket.socket() as other:
            other.bind(("127.0.0.1", number))


@pytest.mark.parametrize("fail", [False, True])
def test_start_executes_only_the_prepared_launcher(tmp_path, monkeypatch, fail, capsys):
    commands = []
    for key in start_compose.PROXY_NAMES:
        monkeypatch.delenv(key, raising=False)
        monkeypatch.delenv(key.lower(), raising=False)

    def prepare(options):
        assert options.release == tmp_path / "custom" and options.sha256 == "a" * 64
        assert (
            options.ai
            and options.gpu == "GPU-00000000-0000-4000-8000-000000000001"
            and options.port == 8010
        )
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
            "--postgres-port",
            "15432",
            "--release",
            str(tmp_path / "custom"),
            "--sha256",
            "a" * 64,
            "--ai",
            "--gpu",
            "GPU-00000000-0000-4000-8000-000000000001",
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


def test_selected_generation_keeps_its_pinned_tutor_when_proxy_is_set(tmp_path, monkeypatch):
    launcher = tmp_path / "compose.sh"
    (tmp_path / "current-release.json").write_text("{}")
    monkeypatch.setenv("HTTPS_PROXY", "http://private-proxy.invalid:3157")
    calls = []
    monkeypatch.setattr(start_compose.subprocess, "run", lambda cmd, **kw: calls.append((cmd, kw)))
    start_compose.start_services(launcher, ai=True)
    assert calls == [(["sh", str(launcher), "up", "--no-build", "--detach"], {"check": True})]


@pytest.mark.parametrize("ai", [False, True])
def test_proxy_names_only_reach_the_optional_tutor_build(monkeypatch, ai):
    for key in start_compose.PROXY_NAMES:
        monkeypatch.delenv(key, raising=False)
        monkeypatch.delenv(key.lower(), raising=False)
    marker = "http://private-proxy.invalid:3157"
    monkeypatch.setenv("HTTPS_PROXY", marker)
    monkeypatch.setenv("no_proxy", "example.invalid")
    monkeypatch.setenv("OTHER_PRIVATE_OPTION", marker)
    calls = []
    monkeypatch.setattr(start_compose.subprocess, "run", lambda cmd, **kw: calls.append((cmd, kw)))
    start_compose.start_services("/private/site/compose.sh", ai=ai)
    assert len(calls) == 1
    command, options = calls[0]
    assert command == [
        "sh",
        "/private/site/compose.sh",
        *(["--file", "-"] if ai else []),
        "up",
        "--build",
        "--detach",
    ]
    assert options.pop("check") is True
    if ai:
        assert json.loads(options.pop("input")) == {
            "services": {"tutor": {"build": {"args": {"HTTPS_PROXY": None, "no_proxy": None}}}}
        }
    assert not options
