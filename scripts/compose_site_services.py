"""Inspect and operate the original services of a prepared standalone Compose site."""

import copy
import hashlib
import json
import os
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from judge.container_environment import validate_environment
from judge.container_journal import private
from judge.container_processes import host_pid_security_options
from judge.container_service import HEX_ID
from judge.gpu_device_lock import DeviceLock
from judge.gpu_monitor import identify, query
from judge.smi_inventory import inventory
from scripts.compose_generation import (
    current_generation,
    generation_directory,
    generation_model,
    model_bytes,
    selected_gpu,
)
from scripts.compose_gpu_selection import GPUOccupied, known_devices, lock_identity
from scripts.compose_upgrade_resources import UpgradeError
from scripts.deploy_gpu_config import require_removed_journal
from scripts.deploy_gpu_readiness import archived_artifacts, require_published_artifacts
from scripts.prepare_compose import (
    compose_client_environment,
    compose_launcher,
    frozen_release,
    gpu_configuration,
    gpu_worker_settings,
    installation_files,
    previous_launchers,
    read_private,
    resolved_model,
    sources,
)
from scripts.release_native import METADATA_LIMIT, check_descriptor, parse, platform_identity
from scripts.release_oci import INDEX, PLATFORM, uses_containerd


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def compose_image_matches(engine, role, info, image):
    """Bind a tutor's Compose platform label to the original local OCI index."""
    identity = info["Image"]
    label = info["Config"]["Labels"].get("com.docker.compose.image")
    if image["Id"] != identity:
        return False
    if label == identity:
        return True
    if role != "tutor":
        return False
    try:
        index = image["Descriptor"]
        descriptor = info["ImageManifestDescriptor"]
        check_descriptor(index, (INDEX,), METADATA_LIMIT)
        digest, size = platform_identity(descriptor)
        if (
            index["digest"] != identity
            or not index["size"]
            or not size
            or descriptor.get("platform") != PLATFORM
            or info.get("Platform") != "linux"
            or label != digest
            or not uses_containerd(engine.verify()["DriverStatus"])
        ):
            return False
        # Resolve through the parent. A matching image found separately by tag
        # or child ID would not prove that it belongs to this particular index.
        result = engine.run("image", "inspect", "--platform=linux/amd64", identity)
        (selected,) = parse(result.stdout)
        return (
            selected["Id"] == digest
            and selected["Descriptor"] == descriptor
            and selected["Os"] == image["Os"] == "linux"
            and selected["Architecture"] == image["Architecture"] == "amd64"
            and selected["Config"] == image["Config"]
            and selected["RootFS"] == image["RootFS"]
        )
    except (KeyError, TypeError, ValueError):
        return False


def command(engine, args, timeout, *, data=None):
    with tempfile.TemporaryDirectory(prefix="px-compose-maintain-") as client:
        engine.check_socket()
        result = subprocess.run(
            ["docker", "--config", client, "--host", "unix://" + str(engine.path), *args],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=compose_client_environment(client, engine.path),
            timeout=timeout,
        )
        engine.check_socket()
    if result.returncode:
        raise UpgradeError(
            "A Compose maintenance command failed. The recorded operation is retained."
        )
    return result.stdout


def replace_private(path, previous, data):
    if read_private(path) != previous:
        raise UpgradeError("Original private Compose file changed before replacement.")
    fd, name = tempfile.mkstemp(prefix=".maintenance-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if read_private(path) != previous:
            raise UpgradeError("Original private Compose file changed during replacement.")
        os.replace(name, path)
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        Path(name).unlink(missing_ok=True)


class SiteServices:
    def __init__(self, state, saved, engine, *, generation="current", check_launcher=True):
        self.state, self.saved, self.engine = state, saved, engine
        if generation == "current":
            generation = current_generation(state, saved)
        self.generation = generation
        initial, initial_source = frozen_release(Path(saved["release"]), saved["release_sha256"])
        sources(state / "source", initial_source, existing=True)
        minor = None
        self.node_identity = None
        if saved["gpu"]:
            self.original_device = saved["gpu"]
            self.mounts_file = state / "gpu/mounts.json"
            self.mounts = read_private(self.mounts_file)
            self.worker_file = state / "gpu/worker.json"
            self.worker_config = read_private(self.worker_file)
            minor = json.loads(self.mounts)["device_observer"]["minor"]
        for name, data in installation_files(saved, initial, state, minor).items():
            if read_private(state / name) != data:
                raise UpgradeError("An original Compose environment file changed.")
        raw = resolved_model(engine, saved, initial, state)
        if read_private(state / "compose.json") != raw:
            raise UpgradeError("The original resolved Compose model changed.")
        self.base_model = json.loads(raw)
        self.model = self.base_model
        self.project = "px-" + saved["bootstrap"]["instance"]
        self.model_file = state / "compose.json"
        self.release, contents = initial, initial_source
        if generation:
            self.project = generation["project"]
            directory = generation_directory(state, generation["id"])
            self.release, contents = frozen_release(
                Path(generation["release"]), generation["release_sha256"]
            )
            sources(directory / "source", contents, existing=True)
            self.model = generation_model(
                self.base_model, saved, self.release, generation, directory
            )
            self.model_file = directory / "compose.json"
            if read_private(self.model_file) != model_bytes(self.model):
                raise UpgradeError("Active Compose model differs from its frozen generation.")
        if saved["gpu"]:
            gpu_configuration(saved, initial, engine, state / "gpu", completed=True)
            if generation:
                if "gpu_binding" in generation:
                    binding = generation["gpu_binding"]
                    device = selected_gpu(saved, generation)
                    self.saved = saved | {"gpu": device}
                    self.mounts_file = directory / "mounts.json"
                    expected = json.loads(self.mounts) | {"device_observer": binding["observer"]}
                    self.mounts = read_private(self.mounts_file)
                    if (
                        self.mounts != model_bytes(expected)
                        or device not in known_devices(state, saved["gpu"])
                        or binding["lock"] != lock_identity(state, device)
                        or binding["observer"]["target"]["driver"]
                        != self.release["gpu"]["driver"]["driver_version"]
                    ):
                        raise UpgradeError("The selected physical GPU binding changed.")
                self.worker_file = directory / "worker.json"
                self.worker_config = read_private(self.worker_file)
                if json.loads(self.worker_config) != gpu_worker_settings(self.saved, self.release):
                    raise UpgradeError("GPU settings differ from the frozen generation.")
            if (
                json.loads(self.mounts)["device_observer"]["library"]
                != self.release["gpu"]["management"]
            ):
                raise UpgradeError(
                    "The frozen release requires different GPU host management artifacts."
                )
            self.artifacts = archived_artifacts(self.release, contents)
            self.node_identity = self.node_binding()
        self.command = ["compose", "--project-name", self.project, "--file", str(self.model_file)]
        if saved["gpu"]:
            self.command += ["--profile", "gpu", "--profile", "check"]
        result = command(engine, [*self.command, "config", "--hash", "*"], 30)
        self.hashes = dict(line.split() for line in result.decode().splitlines())
        self.guarded = compose_launcher(
            saved, state, guarded=True, project=self.project, model=self.model_file
        )
        self.launchers = previous_launchers(
            saved, state, project=self.project, model=self.model_file
        )
        self.launchers.add(self.guarded)
        if check_launcher and read_private(state / "compose.sh") not in self.launchers:
            raise UpgradeError("The original Compose launcher changed.")

    def guard_launcher(self):
        path = self.state / "compose.sh"
        old = read_private(path)
        if old not in self.launchers:
            raise UpgradeError("The Compose launcher no longer identifies this generation.")
        if old != self.guarded:
            replace_private(path, old, self.guarded)

    def original_gpu(self):
        if (
            read_private(self.mounts_file) != self.mounts
            or read_private(self.worker_file) != self.worker_config
            or self.node_binding() != self.node_identity
        ):
            raise UpgradeError("Original GPU mount or worker configuration changed.")
        return json.loads(self.mounts)["device_observer"]

    def node_binding(self):
        root = self.state / "gpu"
        return {
            "mounts": hashlib.sha256(self.mounts).hexdigest(),
            "worker": hashlib.sha256(self.worker_config).hexdigest(),
            "installation": hashlib.sha256(
                read_private(root / "journal/installation.json")
            ).hexdigest(),
            "lock": lock_identity(self.state, self.saved["gpu"]),
        }

    def require_idle_device(self):
        observer = self.original_gpu()
        device = self.saved["gpu"]
        if identify(device) != observer["target"]:
            raise UpgradeError("The original GPU identity changed.")
        if inventory(query("-i", device, "-q", "-x").encode(), observer):
            raise GPUOccupied("The original GPU is occupied. Leave its processes running.")

    def verify_gpu_environment(self, device):
        validate_environment(device["environment"], device["fingerprint"])
        info = self.engine.verify()
        if info["ID"] != self.saved["engine_id"]:
            raise UpgradeError("Original GPU daemon changed during readiness observation.")
        require_published_artifacts(
            device["environment"], self.release, self.original_gpu(), self.artifacts, info
        )

    def inspect(self, identifier):
        if not HEX_ID.fullmatch(identifier):
            raise UpgradeError("Invalid recorded Compose container ID.")
        info = json.loads(self.engine.run("container", "inspect", identifier).stdout)[0]
        if info["Id"] != identifier:
            raise UpgradeError("The recorded Compose container no longer exists.")
        return info

    def inventory(self):
        identifiers = (
            self.engine.run(
                "ps",
                "-aq",
                "--no-trunc",
                "--filter",
                "label=com.docker.compose.project=" + self.project,
            )
            .stdout.decode()
            .split()
        )
        found = {}
        for identifier in identifiers:
            info = self.inspect(identifier)
            labels = info["Config"]["Labels"]
            role = labels.get("com.docker.compose.service")
            service = self.model["services"].get(role)
            if not service or role in found:
                raise UpgradeError("Unexpected container in the original Compose project.")
            found[role] = info
        expected = set(self.model["services"]) - {"gpu-check"}
        if not expected <= set(found):
            raise UpgradeError("A service from the original Compose project is missing.")
        if "gpu-check" in found and found["gpu-check"]["State"]["Running"]:
            raise UpgradeError("A GPU preflight is still running.")
        for role, info in found.items():
            expected_hash = self.hashes[role]
            if role == "tutor":
                network = "container:" + found["web"]["Id"]
                if info["HostConfig"]["NetworkMode"] != network:
                    raise UpgradeError("The tutor is not using the original Web network namespace.")
                # Compose hashes the resolved container ID when it creates this service.
                model = copy.deepcopy(self.model)
                if model["services"][role].get("network_mode") != "service:web":
                    raise UpgradeError("Unexpected tutor networking in the frozen Compose model.")
                model["services"][role]["network_mode"] = network
                with tempfile.TemporaryDirectory(prefix="px-tutor-model-") as temporary:
                    path = Path(temporary) / "compose.json"
                    path.write_text(json.dumps(model))
                    args = [
                        "compose",
                        "--project-directory",
                        str(self.model_file.parent),
                        "--project-name",
                        self.project,
                        "--file",
                        str(path),
                        "--profile",
                        "gpu",
                        "--profile",
                        "check",
                        "config",
                        "--hash",
                        "tutor",
                    ]
                    output = command(self.engine, args, 30).decode().split()
                    if len(output) != 2 or output[0] != "tutor":
                        raise UpgradeError("Could not verify the tutor Compose hash.")
                    expected_hash = output[1]
            self.validate_member(info, role, self.model["services"][role], expected_hash)
        return found

    def validate_member(self, info, role, service, expected_hash):
        cfg, host = info["Config"], info["HostConfig"]
        labels = cfg["Labels"]
        name = service.get("container_name", self.project + "-" + role + "-1")
        image = json.loads(self.engine.run("image", "inspect", info["Image"]).stdout)[0]
        base = image["Config"]
        env = dict(entry.split("=", 1) for entry in base.get("Env") or [])
        env.update(service.get("environment", {}))
        cmd = base.get("Cmd") if service.get("command") is None else service["command"]
        entry = (
            base.get("Entrypoint") if service.get("entrypoint") is None else service["entrypoint"]
        )
        reference = service.get("image") or self.project + "-" + role
        if not service.get("image"):
            named = (
                self.engine.run("image", "inspect", "--format", "{{.Id}}", reference)
                .stdout.decode()
                .strip()
            )
            if named != info["Image"]:
                raise UpgradeError("The original Compose build image changed.")
        if (
            info["Name"] != "/" + name
            or labels.get("com.docker.compose.project") != self.project
            or labels.get("com.docker.compose.config-hash") != expected_hash
            or not compose_image_matches(self.engine, role, info, image)
            or labels.get("com.docker.compose.project.config_files") != str(self.model_file)
            or labels.get("com.docker.compose.oneoff", "").lower() != "false"
            or cfg["Image"] != reference
            or any(labels.get(k) != v for k, v in service.get("labels", {}).items())
            or cfg["User"] != service.get("user", base.get("User", ""))
            or cfg.get("Cmd") != cmd
            or cfg.get("Entrypoint") != entry
            or dict(e.split("=", 1) for e in cfg["Env"]) != env
            or host["Privileged"]
            or host["ReadonlyRootfs"] != service.get("read_only", False)
            or host["RestartPolicy"]["Name"] != service.get("restart", "no")
            or host["PidMode"] != service.get("pid", "")
        ):
            raise UpgradeError("A Compose service differs from its prepared runtime contract.")
        expected_mounts = {}
        for item in service.get("volumes", []):
            kind, source = item["type"], item["source"]
            if kind == "volume":
                source = self.model["volumes"][source]["name"]
            expected_mounts[item["target"]] = (kind, source, not item.get("read_only", False))
        mounts = {
            m["Destination"]: (
                m["Type"],
                m["Name"] if m["Type"] == "volume" else m["Source"],
                m["RW"],
            )
            for m in info["Mounts"]
            if m["Type"] != "tmpfs"
        }
        if mounts != expected_mounts:
            raise UpgradeError("The original service mount or volume changed.")
        self.check_isolation(info, service)

    def check_isolation(self, info, service):
        host = info["HostConfig"]
        security = set(service.get("security_opt") or [])
        if service.get("pid") == "host":
            host_pid_security_options(self.engine.verify())
            security.add("label=disable")
        devices = {
            (d["PathOnHost"], d["PathInContainer"], d["CgroupPermissions"])
            for d in host.get("Devices") or []
        }
        expected_devices = {
            (d["source"], d["target"], d["permissions"]) for d in service.get("devices") or []
        }
        networks = {self.model["networks"][n]["name"] for n in service.get("networks") or {}}
        tmpfs = {s.split(":", 1)[0] for s in service.get("tmpfs") or []}
        if (
            set(host.get("CapAdd") or []) != set(service.get("cap_add") or [])
            or set(host.get("CapDrop") or []) != set(service.get("cap_drop") or [])
            or set(host.get("SecurityOpt") or []) != security
            or host.get("DeviceRequests")
            or host.get("DeviceCgroupRules")
            or devices != expected_devices
            or host["Memory"] != int(service.get("mem_limit", 0))
            or host.get("PidsLimit") != service.get("pids_limit")
            or ("memswap_limit" in service and host["MemorySwap"] != int(service["memswap_limit"]))
            or host.get("NanoCpus", 0) != int(service.get("cpus", 0) * 10**9)
            or (service.get("runtime") and host["Runtime"] != service["runtime"])
            or set(host.get("Tmpfs") or {}) != tmpfs
            or set(info["NetworkSettings"]["Networks"]) != networks
        ):
            raise UpgradeError(
                "The service limits, isolation or networks differ from the prepared model."
            )
        ports = host.get("PortBindings") or {}
        if set(ports) != {str(p["target"]) + "/" + p["protocol"] for p in service.get("ports", [])}:
            raise UpgradeError("The published service ports changed.")
        for item in service.get("ports", []):
            mapped = ports[str(item["target"]) + "/" + item["protocol"]]
            expected = str(item["published"])
            if (
                len(mapped) != 1
                or mapped[0]["HostIp"] != item["host_ip"]
                or (
                    mapped[0]["HostPort"] != expected
                    and not (expected == "0" and mapped[0]["HostPort"] == "")
                )
            ):
                raise UpgradeError("The published service port binding changed.")

    @staticmethod
    def snapshot(info):
        return {
            "id": info["Id"],
            "started": info["State"]["StartedAt"],
            "running": info["State"]["Running"],
            "runtime": fingerprint(
                [
                    info["Config"],
                    info["HostConfig"],
                    sorted(info["Mounts"], key=lambda m: m["Destination"]),
                ]
            ),
        }

    @contextmanager
    def device_guard(self):
        device = self.saved["gpu"]
        if not device:
            yield
            return
        directory = self.state / "gpu"
        self.original_gpu()
        mounts = json.loads(self.mounts)
        locks, journal = directory / "locks", directory / "journal"
        guard = DeviceLock(locks, device)
        lockfile = locks / guard.filename
        old = lockfile.lstat()
        private(old)
        with guard as held:
            if not os.path.samestat(old, lockfile.lstat()):
                raise UpgradeError("The original GPU lock changed.")
            fd = os.open(journal, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                installation = json.loads(read_private(journal / "installation.json"))
                if (
                    mounts["locks"] != [locks.stat().st_dev, locks.stat().st_ino]
                    or mounts["journal"] != [os.fstat(fd).st_dev, os.fstat(fd).st_ino]
                    or installation["engine"] != mounts["engine"]
                    or installation["lock_namespace"] != mounts["locks"]
                ):
                    raise UpgradeError("The original GPU journal or lock namespace changed.")
                known = known_devices(self.state, self.original_device)
                require_removed_journal(fd, held.device_uuid, installation, other_devices=known)
                yield
                held.assert_held()
                require_removed_journal(fd, held.device_uuid, installation, other_devices=known)
            finally:
                os.close(fd)
