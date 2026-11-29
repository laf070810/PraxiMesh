"""Start a fixed PostgreSQL Compose site, optionally with CUDA assessment and a local CPU tutor."""

import argparse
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
from scripts.compose_generation import current_generation  # noqa: E402
from scripts.prepare_compose import (  # noqa: E402
    FrozenImageUnavailable,
    add_site_arguments,
    prepare,
    read_private,
    validate_site_options,
)

# Digests for the published f663a89 application in each supported image store.
PACKAGES = {
    "cpu": "16023070bb9d4f46a469f5499e54567bcccf03c6ad12b2673ba4f56cbc31df9f",
    "four-image": "ac602e3a61d9bb564d83ef16294cb2b00985dea4c78ea547451c82440c2d569d",
    "cpu-oci": "f5b6bb0b67ec5b159e4811c0169b8b63bbc2ee54552c791c9324a0c983701068",
    "four-image-oci": "fe9352d36d4af643b6dd0c97e892e71aa56d1e0670a4cd4124b14efc10f5b7bd",
}
PROXY_NAMES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")


class StartupInputError(ValueError):
    """An operator-facing message about the published release or the selected image store."""


def saved_installation(state):
    if os.path.lexists(state):
        private(state.lstat(), directory=True)
        return json.loads(read_private(state / "installation.json"))
    return None


def select_release(options, saved):
    if saved is not None:
        active = current_generation(options.state, saved) or saved
        return Path(active["release"]), active["release_sha256"]

    info = LocalEngine(options.docker_socket).verify()
    rows = info.get("DriverStatus")
    if not isinstance(rows, list) or not all(
        isinstance(row, list) and len(row) == 2 and all(isinstance(item, str) for item in row)
        for row in rows
    ):
        raise StartupInputError("Docker image store is unknown. Supply --release and --sha256.")
    driver_types = [value for name, value in rows if name == "driver-type"]
    variant = "four-image" if options.gpu else "cpu"
    if driver_types == ["io.containerd.snapshotter.v1"]:
        variant += "-oci"
    elif driver_types:
        raise StartupInputError("Docker image store is unknown. Supply --release and --sha256.")
    path = ROOT / "var/releases" / f"2026-11-29-cuda-optimization-{variant}-1"
    digest = PACKAGES[variant]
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
    command = ["sh", str(launcher)]
    args = [name for key in PROXY_NAMES for name in (key, key.lower()) if os.environ.get(name)]
    up = ["up", "--build", "--detach"]
    if ai and args:
        # Compose resolves these names for this build. The frozen site model and
        # the service environments never need to store the proxy values.
        overlay = {"services": {"tutor": {"build": {"args": dict.fromkeys(args)}}}}
        subprocess.run(
            [*command, "--file", "-", *up], input=json.dumps(overlay).encode(), check=True
        )
    else:
        subprocess.run([*command, *up], check=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, help="Use an explicitly selected frozen release")
    parser.add_argument("--sha256", help="Trusted release.json SHA-256 for --release")
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    add_site_arguments(
        parser, default_socket=str(Path(runtime) / "docker.sock") if runtime else None
    )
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
    except StartupInputError as error:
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
