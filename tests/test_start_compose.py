import errno
import fcntl
import json
import re
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import start_compose

SERIES = {
    "cpu": "2027-01-01-rover-61692c5",
    "four-image": "2027-01-01-rover-61692c5",
}


def published_packages():
    guide = start_compose.ROOT / "docs/acceptance-compose-postgres.md"
    # Older releases have their own tables. Only the current one guides a new install.
    section = guide.read_text(encoding="utf-8").split('<a id="current-package">', 1)[1]
    table = section.split("\n## ", 2)[1]
    rows = re.findall(
        r"^\| (经典|containerd) \| (CPU|CPU 和单卡 CUDA) \| `([\w.-]+)` \| `([a-f0-9]{64})` \|$",
        table,
        re.MULTILINE,
    )
    choices = {(store, mode): (name, digest) for store, mode, name, digest in rows}
    assert len(rows) == len(choices) == len(start_compose.PACKAGES) == 4
    assert len({digest for _, digest in choices.values()}) == 4
    return choices


@pytest.mark.parametrize("oci", [False, True])
@pytest.mark.parametrize("explicit", [False, True])
def test_packages_reports_the_two_new_install_choices_before_copying(
    tmp_path, monkeypatch, capsys, oci, explicit
):
    published = published_packages()
    monkeypatch.setattr(start_compose, "ROOT", tmp_path)
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/selected")
    args = ["packages"]
    if explicit:
        args += ["--docker-socket", "/isolated/docker.sock"]
    calls = []

    def engine(socket_path):
        calls.append(socket_path)
        rows = [["driver-type", "io.containerd.snapshotter.v1"]] if oci else []
        return SimpleNamespace(verify=lambda: {"DriverStatus": rows})

    def unexpected(*_args, **_kwargs):
        pytest.fail("Package lookup must not read an installation, reserve ports or start services")

    monkeypatch.setattr(start_compose, "LocalEngine", engine)
    for operation in ("saved_installation", "selected_ports", "prepare", "start_services"):
        monkeypatch.setattr(start_compose, operation, unexpected)
    assert start_compose.main(args) == 0
    assert calls == ["/isolated/docker.sock" if explicit else "/selected/docker.sock"]
    store = "containerd" if oci else "经典"
    expected = {"image_store": "containerd" if oci else "classic"}
    for mode, label in (("cpu", "CPU"), ("cuda", "CPU 和单卡 CUDA")):
        name, digest = published[store, label]
        expected[mode] = {"release": str(tmp_path / "var/releases" / name), "sha256": digest}
    assert json.loads(capsys.readouterr().out) == expected
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("extra", [[], ["--state", "/existing"], ["--ai"], ["--gpu", "0"]])
def test_packages_rejects_missing_socket_and_start_options(monkeypatch, extra):
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setattr(start_compose, "LocalEngine", lambda *_: pytest.fail("Engine contacted"))
    socket = ["--docker-socket", "/unused"] if extra else []
    with pytest.raises(SystemExit) as failure:
        start_compose.main(["packages", *socket, *extra])
    assert failure.value.code == 2


@pytest.mark.parametrize("fault", ["unknown", "socket", "limits"])
def test_packages_cannot_guess_a_store_or_leak_engine_errors(monkeypatch, capsys, fault):
    def verify():
        if fault == "socket":
            raise OSError("private path")
        if fault == "limits":
            raise start_compose.SandboxUnavailable("private settings")
        return {"DriverStatus": [["driver-type", "unknown"]]}

    monkeypatch.setattr(start_compose, "LocalEngine", lambda _: SimpleNamespace(verify=verify))
    assert start_compose.main(["packages", "--docker-socket", "/unused"]) == 1
    captured = capsys.readouterr()
    assert not captured.out and "private" not in captured.err
    assert ("unknown" if fault == "unknown" else "--docker-socket") in captured.err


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
    published = published_packages()
    monkeypatch.setattr(start_compose, "ROOT", tmp_path)
    variant = kind + ("-oci" if oci else "")
    package = tmp_path / "var/releases" / f"{SERIES[kind]}-{variant}"
    name, digest = published["containerd" if oci else "经典", "CPU 和单卡 CUDA" if gpu else "CPU"]
    assert name == package.name
    with pytest.raises(start_compose.StartupInputError, match=digest):
        start_compose.select_release(options, None)
    assert not options.state.exists()
    package.mkdir(parents=True)
    assert start_compose.select_release(options, None) == (package, digest)


@pytest.mark.parametrize("oci", [False, True])
@pytest.mark.parametrize("gpu", [None, "GPU-00000000-0000-4000-8000-000000000001"])
def test_no_substitution_when_only_a_different_release_is_present(tmp_path, monkeypatch, oci, gpu):
    options = SimpleNamespace(state=tmp_path / "site", gpu=gpu, docker_socket="chosen-socket")
    rows = [["driver-type", "io.containerd.snapshotter.v1"]] if oci else []
    engine = SimpleNamespace(verify=lambda: {"DriverStatus": rows})
    monkeypatch.setattr(start_compose, "LocalEngine", lambda _: engine)
    monkeypatch.setattr(start_compose, "ROOT", tmp_path)
    releases = tmp_path / "var/releases"
    suffix = "-oci" if oci else ""
    kind = "four-image" if gpu else "cpu"
    selected = f"{SERIES[kind]}-{kind}{suffix}"
    # The previous version for the requested variant and the other three
    # recommended packages are present. None can replace the missing package.
    previous = "2026-12-31-guest-status-7f0d408" if gpu else "2027-01-01-projects-bcbe7da"
    (releases / f"{previous}-{kind}{suffix}").mkdir(parents=True)
    for name, _ in start_compose.PACKAGES.values():
        if name != selected:
            (releases / name).mkdir()
    with pytest.raises(start_compose.StartupInputError) as failure:
        start_compose.select_release(options, None)
    assert str(releases / selected) + " " in str(failure.value)
    assert not options.state.exists()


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

    def run(args, *, check, stdout, input):
        assert stdout is sys.stderr and input is None
        commands.append((args, check))

    monkeypatch.setattr(start_compose.subprocess, "run", run)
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
    assert calls == [
        (
            ["sh", str(launcher), "up", "--no-build", "--detach"],
            {"check": True, "input": None, "stdout": sys.stderr},
        )
    ]


@pytest.fixture
def prepared_launcher(tmp_path):
    launcher = tmp_path / "compose.sh"
    for file in (launcher, tmp_path / "compose.json", tmp_path / "prepare.lock"):
        file.touch(mode=0o600)
    return launcher


@pytest.mark.parametrize("ai", [False, True])
def test_proxy_names_only_reach_the_optional_tutor_build(prepared_launcher, monkeypatch, ai):
    for key in start_compose.PROXY_NAMES:
        monkeypatch.delenv(key, raising=False)
        monkeypatch.delenv(key.lower(), raising=False)
    marker = "http://private-proxy.invalid:3157"
    monkeypatch.setenv("HTTPS_PROXY", marker)
    monkeypatch.setenv("no_proxy", "example.invalid")
    monkeypatch.setenv("OTHER_PRIVATE_OPTION", marker)
    calls = []
    monkeypatch.setattr(start_compose.subprocess, "run", lambda cmd, **kw: calls.append((cmd, kw)))
    start_compose.start_services(prepared_launcher, ai=ai)
    command = ["sh", str(prepared_launcher)]
    if ai:
        build, options = calls.pop(0)
        assert build == [*command, "--file", "-", "build", "tutor"]
        assert json.loads(options.pop("input")) == {
            "services": {"tutor": {"build": {"args": {"HTTPS_PROXY": None, "no_proxy": None}}}}
        }
        assert options == {"check": True, "stdout": sys.stderr}
    assert calls == [
        (
            [*command, "up", "--no-build" if ai else "--build", "--detach"],
            {"check": True, "input": None, "stdout": sys.stderr},
        )
    ]


@pytest.mark.parametrize(
    "change",
    [
        "build",
        "prepare.lock",
        "compose.sh",
        "compose.json",
        "maintenance.json",
        "current-release.json",
    ],
)
def test_changed_or_failed_tutor_build_never_starts_services(
    prepared_launcher, monkeypatch, change
):
    state = prepared_launcher.parent
    lock = state / "prepare.lock"
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid")
    calls = []

    def during_build(command, **kwargs):
        calls.append(command)
        assert command[-2:] == ["build", "tutor"] and kwargs["check"]
        with lock.open("rb") as other, pytest.raises(BlockingIOError):
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if change == "build":
            raise subprocess.CalledProcessError(1, command)
        if change == "prepare.lock":
            lock.rename(state / "old.lock")
            lock.touch(mode=0o600)
        else:
            (state / change).write_text("changed")

    monkeypatch.setattr(start_compose.subprocess, "run", during_build)
    failure = (
        subprocess.CalledProcessError if change == "build" else start_compose.StartupInputError
    )
    with pytest.raises(failure):
        start_compose.start_services(prepared_launcher, ai=True)
    assert len(calls) == 1
    with lock.open("rb") as other:
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)


def test_exclusive_maintenance_lock_prevents_build(prepared_launcher, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("Started Compose"))
    with prepared_launcher.with_name("prepare.lock").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            start_compose.start_services(prepared_launcher, ai=True)


def test_build_progress_is_separate_from_startup_json(prepared_launcher, monkeypatch, capfd):
    prepared_launcher.write_text(
        'case "$1" in\n'
        '  --file) cat >/dev/null; echo "building tutor";;\n'
        '  up) echo "starting services";;\n'
        '  port) echo "127.0.0.1:8010";;\n'
        "  *) exit 1;;\n"
        "esac\n"
    )
    state = prepared_launcher.parent
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid")
    monkeypatch.setattr(start_compose, "saved_installation", lambda _: None)
    monkeypatch.setattr(start_compose, "prepare", lambda _: {"state": str(state)})
    result = start_compose.main(
        [
            "--state",
            str(state),
            "--docker-socket",
            "/unused",
            "--release",
            str(state / "bundle"),
            "--sha256",
            "a" * 64,
            "--bind",
            "127.0.0.1",
            "--port",
            "8010",
            "--postgres-port",
            "15432",
            "--ai",
        ]
    )
    output = capfd.readouterr()
    assert result == 0
    assert json.loads(output.out)["health_url"] == "http://127.0.0.1:8010/health/"
    assert output.err.splitlines() == ["building tutor", "starting services"]
