"""Select a physical GPU for another generation of an existing Compose installation."""

import json
import os
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from judge.container_devices import PROFILE, kernel_uvm_major
from judge.container_environment import engine_identity, environment_identity, validate_environment
from judge.container_journal import private
from judge.container_monitor import validate_observer
from judge.gpu_device_lock import GPU_UUID, DeviceLock
from judge.gpu_execution_contract import canonical_digest
from judge.gpu_monitor import identify, query
from judge.sandbox import SandboxUnavailable
from judge.smi_inventory import inventory
from scripts.compose_upgrade_resources import UpgradeError
from scripts.prepare_compose import publish, read_private


class GPUOccupied(UpgradeError):
    """Only a positive process observation can be retried as contention."""


def physical_uuid(selector):
    if GPU_UUID.fullmatch(selector):
        return selector.lower().replace("gpu-", "GPU-", 1)
    if not selector.isascii() or not selector.isdecimal() or len(selector) > 3:
        raise UpgradeError("Choose one GPU index or its complete physical UUID.")
    row = query("-i", selector, "--query-gpu=index,uuid", "--format=csv,noheader").strip()
    index, _, device = row.partition(",")
    if index != str(int(selector)) or not GPU_UUID.fullmatch(device.strip()):
        raise UpgradeError("The selected index did not resolve to one physical GPU.")
    return device.strip()


def idle_observer(device, release):
    target = identify(device)
    observation = query("-i", device, "-q", "-x").encode()
    minor = ET.fromstring(observation).findtext("gpu/minor_number", "")
    if not minor.isascii() or not minor.isdecimal():
        raise UpgradeError("The target GPU has no physical device number.")
    if target["driver"] != release["gpu"]["driver"]["driver_version"]:
        raise UpgradeError("The target driver differs from the installed release.")
    observer = validate_observer(
        {
            "schema": 2,
            "target": target,
            "minor": int(minor),
            "library": release["gpu"]["management"],
        }
    )
    if inventory(observation, observer):
        raise GPUOccupied("The selected GPU is occupied. Leave its processes running.")
    return observer


def _expected_startup_fingerprint(site, observer):
    """Match the adapter's identity from verified release data without running its code."""
    services = site.services
    engine = site.engine.verify()
    if engine["ID"] != services.saved["engine_id"]:
        raise UpgradeError("The original Docker engine changed before GPU selection.")
    target = observer["target"]
    with Path("/proc/devices").open(encoding="ascii") as registry:
        uvm = kernel_uvm_major(registry.read(65537))
    spec = {
        "schema": 1,
        "profile": PROFILE,
        "uuid": target["uuid"],
        "driver": target["driver"],
        "minor": observer["minor"],
        "uvm_major": uvm,
    }
    value = environment_identity(
        target,
        spec,
        services.artifacts | {"engine": engine_identity(engine)},
        execution_digest=services.release["gpu"]["contracts"]["execution"],
    )
    return canonical_digest(value)


def require_compatible_device(site, observer):
    """Reject an incompatible old slot before draining the original site."""
    device = observer["target"]["uuid"]
    with site.database() as (db, _, _):
        with db.connection(site.site.name) as connection:
            connection.execute("SET TRANSACTION READ ONLY")
            row = connection.execute(
                "SELECT environment, fingerprint, "
                "state = 'reserved' OR job_id IS NOT NULL OR reservation_token IS NOT NULL "
                "FROM public.core_gpudevice WHERE id = %s",
                (device,),
            ).fetchone()
    if row is None:
        return
    environment, fingerprint, reserved = row
    if reserved:
        raise UpgradeError("Recover the selected GPU's existing reservation before switching.")
    # The copy starts quarantined. A completed switch cannot carry an active
    # task journal, so an unpublished slot needs an exact environment match.
    if environment == {}:
        if fingerprint != _expected_startup_fingerprint(site, observer):
            raise UpgradeError(
                "The selected GPU has an unfinished startup from a different environment. "
                "Choose another GPU or recover the original environment before switching."
            )
        return
    try:
        validate_environment(environment, fingerprint)
        if environment["target"]["uuid"] != device:
            raise ValueError
    except (KeyError, ValueError, TypeError, SandboxUnavailable):
        raise UpgradeError(
            "The selected GPU's previous container environment cannot be verified. "
            "Check its original installation before switching."
        ) from None


def lock_identity(state, device):
    locks = state / "gpu/locks"
    private(locks.lstat(), directory=True)
    lock = (locks / DeviceLock(locks, device).filename).lstat()
    private(lock)
    return [lock.st_dev, lock.st_ino]


def known_devices(state, original):
    """Keep completed tasks verifiable across switches, including aborted candidates."""
    directory = state / "gpu-selections"
    devices = {original}
    if not os.path.lexists(directory):
        return devices
    private(directory.lstat(), directory=True)
    for path in directory.iterdir():
        if path.suffix != ".json" or not GPU_UUID.fullmatch(path.stem):
            raise UpgradeError("Unknown entry in the GPU selection history.")
        device = path.stem
        if json.loads(read_private(path)) != lock_identity(state, device):
            raise UpgradeError("A previously selected GPU lock changed.")
        devices.add(device)
    return devices


def register_device(state, device):
    directory = state / "gpu-selections"
    directory.mkdir(mode=0o700, exist_ok=True)
    private(directory.lstat(), directory=True)
    identity = lock_identity(state, device)
    publish(directory / (device + ".json"), json.dumps(identity).encode())
    return identity


def selection_uuid(binding):
    if (
        type(binding) is not dict
        or set(binding) != {"observer", "lock"}
        or type(binding["lock"]) is not list
        or len(binding["lock"]) != 2
        or any(type(n) is not int or n < 0 for n in binding["lock"])
    ):
        raise UpgradeError("Invalid GPU selection record.")
    observer = validate_observer(binding["observer"])
    return observer["target"]["uuid"]


def switch_gpu(site, options):
    from scripts.compose_site_release import ComposeRelease

    current = site.services.saved["gpu"]
    if not current:
        raise UpgradeError("Switching requires an existing GPU-enabled Compose installation.")
    check_only = getattr(options, "check_only", False)
    if check_only and site.record:
        raise UpgradeError("Finish the recorded maintenance before checking another GPU.")
    device = physical_uuid(options.gpu)
    if site.record:
        binding = site.record.get("gpu_switch")
        if not binding or selection_uuid(binding) != device:
            raise UpgradeError("Finish the recorded maintenance with its original GPU or recover.")
        options.output = site.output
    else:
        if device == current:
            return {"phase": "unchanged", "gpu": current, "site": site.site.spec["site_id"]}
        if not 0 < options.timeout <= 3600:
            raise UpgradeError("Choose a drain timeout from 1 to 3600 seconds.")
        known_devices(site.state, site.saved["gpu"])
        if check_only:
            observer = idle_observer(device, site.services.release)
            require_compatible_device(site, observer)
            return {"phase": "checked", "gpu": device, "site": site.site.spec["site_id"]}
        with DeviceLock(site.state / "gpu/locks", device) as guard:
            observer = idle_observer(device, site.services.release)
            require_compatible_device(site, observer)
            register_device(site.state, current)
            binding = {"observer": observer, "lock": register_device(site.state, device)}
            guard.assert_held()
        options.output = site.state.parent / ("gpu-switch-" + uuid.uuid4().hex)
        site.begin(options.output, options.paused_token, gpu_switch=binding)
    active = site.services.generation or site.saved
    options.release = Path(active["release"])
    options.sha256 = active["release_sha256"]
    result = ComposeRelease(site).apply(options)
    return {**result, "gpu": device, "output": str(options.output)}
