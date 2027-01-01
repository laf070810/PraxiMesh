"""Start a fixed PostgreSQL Compose site, optionally with CUDA assessment and a local CPU tutor."""

import argparse
import fcntl
import json
import os
import socket
import subprocess
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from judge.container_journal import private  # noqa: E402
from judge.container_service import LocalEngine  # noqa: E402
from judge.sandbox import SandboxUnavailable  # noqa: E402
from scripts.compose_generation import CURRENT, current_generation  # noqa: E402
from scripts.compose_gpu_availability import GPUAvailabilityError  # noqa: E402
from scripts.prepare_compose import (  # noqa: E402
    FrozenImageUnavailable,
    add_site_arguments,
    prepare,
    read_private,
    validate_site_options,
)
from scripts.release_oci import uses_containerd  # noqa: E402

# Each entry pins a local directory and its independently reviewed manifest.
# CPU and CUDA releases may finish acceptance at different times.
PACKAGES = {
    "cpu": (
        "2027-01-01-web-cases-c6a0ce3-cpu",
        "39a0b2c08d1d8db607787ec23d918aef1640b5ca7281729fd17f58764038db33",
    ),
    "cpu-oci": (
        "2027-01-01-web-cases-c6a0ce3-cpu-oci",
        "9bb4761a0422574cd415fe68697c1d7ad71887a743aad3773ba50d9029536b57",
    ),
    "four-image": (
        "2027-01-01-web-cases-c6a0ce3-four-image",
        "6ae4d64199c2eec5b4f5996cce25aa4483ce2ac6cdfa38a797055d7a42328553",
    ),
    "four-image-oci": (
        "2027-01-01-web-cases-c6a0ce3-four-image-oci",
        "6690fc0c6f7eb9526c2db8ce11ef254a4610dd1d3cba7d19c1cab372a2633d63",
    ),
}
PROXY_NAMES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")


class StartupInputError(ValueError):
    """An operator-facing message about the published release or the selected image store."""


def saved_installation(state):
    if os.path.lexists(state):
        private(state.lstat(), directory=True)
        return json.loads(read_private(state / "installation.json"))
    return None


def recommended_packages(socket_path):
    """Look up both new-install choices without requiring either archive on disk."""
    info = LocalEngine(socket_path).verify()
    try:
        oci = uses_containerd(info.get("DriverStatus"))
    except ValueError:
        raise StartupInputError(
            "Docker image store is unknown. Supply --release and --sha256 when starting the site."
        ) from None
    suffix = "-oci" if oci else ""
    return "containerd" if oci else "classic", {
        "cpu": PACKAGES["cpu" + suffix],
        "cuda": PACKAGES["four-image" + suffix],
    }


def select_release(options, saved):
    if saved is not None:
        active = current_generation(options.state, saved) or saved
        return Path(active["release"]), active["release_sha256"]

    _, choices = recommended_packages(options.docker_socket)
    directory, digest = choices["cuda" if options.gpu else "cpu"]
    path = ROOT / "var/releases" / directory
    if not path.is_dir():
        raise StartupInputError(
            f"Copy release.json, source.tar.gz and images.tar to {path} "
            f"(release.json SHA-256 {digest}), or supply --release and --sha256 for your own package. "
            "See docs/deployment/compose-postgres.md."
        )
    return path, digest


@contextmanager
def selected_ports(options, saved):
    # Each rootless daemon has its own port allocator. The host kernel sees
    # listeners from all daemons, including services outside this installation.
    used = {options.port, options.postgres_port}
    with ExitStack() as sockets:
        for field, address in (("port", options.bind), ("postgres_port", "127.0.0.1")):
            if getattr(options, field) != 0:
                continue
            if saved is not None:
                setattr(options, field, saved.get(field, 0))
                continue
            while True:
                listener = sockets.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
                listener.bind((address, 0))
                selected = listener.getsockname()[1]
                if selected not in used:
                    break
            used.add(selected)
            setattr(options, field, selected)
        yield


def health_url(launcher, bind, requested_port):
    published = subprocess.check_output(["sh", str(launcher), "port", "web", "8000"], text=True)
    address, _, port = published.strip().rpartition(":")
    if address != bind or not port.isascii() or not port.isdecimal() or not 0 < int(port) <= 65535:
        raise StartupInputError("Compose did not report the site's published IPv4 Web port.")
    if requested_port and int(port) != requested_port:
        raise StartupInputError(
            "Compose reported a different Web port from the site's configuration."
        )
    host = "127.0.0.1" if bind == "0.0.0.0" else bind
    return f"http://{host}:{port}/health/"


def start_services(launcher, *, ai):
    launcher = Path(launcher)
    state = launcher.parent

    def compose(*args, data=None):
        # Buildx can write progress to stdout. Keep it out of the JSON result.
        subprocess.run(["sh", str(launcher), *args], input=data, stdout=sys.stderr, check=True)

    if os.path.lexists(state / CURRENT):
        # The selected generation already pins the tutor by image ID.
        compose("up", "--no-build", "--detach")
        return
    args = [name for key in PROXY_NAMES for name in (key, key.lower()) if os.environ.get(name)]
    if not ai or not args:
        compose("up", "--build", "--detach")
        return

    # Each launcher invocation takes a shared lock. Hold it across both commands
    # so maintenance cannot switch generations in the gap after the build.
    lock = state / "prepare.lock"
    fd = os.open(lock, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        identity = os.fstat(handle.fileno())
        private(identity)
        fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)

        def inputs():
            if (
                not os.path.samestat(identity, lock.lstat())
                or os.path.lexists(state / CURRENT)
                or os.path.lexists(state / "maintenance.json")
            ):
                raise StartupInputError("The installation changed. Check its current release.")
            return read_private(launcher), read_private(state / "compose.json")

        original = inputs()
        # Passing this overlay to 'up' adds stdin to the config_files label on
        # every service, so later maintenance cannot verify the original model.
        overlay = {"services": {"tutor": {"build": {"args": dict.fromkeys(args)}}}}
        compose("--file", "-", "build", "tutor", data=json.dumps(overlay).encode())
        if inputs() != original:
            raise StartupInputError("The prepared launcher or configuration changed during build.")
        compose("up", "--no-build", "--detach")


def show_packages(argv, default_socket):
    parser = argparse.ArgumentParser(
        prog="start_compose.py packages",
        description="Show the recommended CPU and CUDA archives for a new installation. "
        "Checks the rootless Docker engine without reading site state or probing a GPU.",
        allow_abbrev=False,
    )
    parser.add_argument("--docker-socket", default=default_socket, required=default_socket is None)
    options = parser.parse_args(argv)
    try:
        store, choices = recommended_packages(options.docker_socket)
    except StartupInputError as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, ValueError, SandboxUnavailable, subprocess.SubprocessError):
        print(
            "Cannot verify the rootless Docker engine. Check --docker-socket and "
            "the cgroup limits in docs/deployment/operations.md#rootless-cpu.",
            file=sys.stderr,
        )
        return 1
    report = {"image_store": store}
    for mode, (directory, digest) in choices.items():
        report[mode] = {"release": str(ROOT / "var/releases" / directory), "sha256": digest}
    print(json.dumps(report, indent=2))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    default_socket = str(Path(runtime) / "docker.sock") if runtime else None
    if argv and argv[0] == "packages":
        return show_packages(argv[1:], default_socket)
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Run start_compose.py packages [--docker-socket PATH] to find the archives to copy.",
    )
    parser.add_argument("--release", type=Path, help="Use an explicitly selected frozen release")
    parser.add_argument("--sha256", help="Trusted release.json SHA-256 for --release")
    add_site_arguments(parser, default_socket=default_socket)
    options = parser.parse_args(argv)
    if (options.release is None) != (options.sha256 is None):
        parser.error("--release and --sha256 must be supplied together")
    try:
        validate_site_options(options)
        saved = saved_installation(options.state)
        if options.release is None:
            options.release, options.sha256 = select_release(options, saved)
        with selected_ports(options, saved):
            result = prepare(options)
        launcher = Path(result["state"]) / "compose.sh"
        start_services(launcher, ai=options.ai)
        url = health_url(launcher, options.bind, options.port)
    except (StartupInputError, GPUAvailabilityError) as error:
        print(error, file=sys.stderr)
        return 1
    except FrozenImageUnavailable:
        print(
            "Docker could not address the imported release. See docs/deployment/compose-postgres.md#image-store.",
            file=sys.stderr,
        )
        return 1
    except Exception as error:
        print(
            f"Compose startup failed ({type(error).__name__}). "
            f"Check {options.state} and docs/deployment/compose-postgres.md.",
            file=sys.stderr,
        )
        return 1
    print(
        json.dumps(
            {
                "started": True,
                "state": str(options.state),
                "release_sha256": options.sha256,
                "health_url": url,
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
