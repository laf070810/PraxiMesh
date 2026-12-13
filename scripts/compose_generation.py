"""A versioned Compose model keeps the original logical database, secrets and GPU node."""

import copy
import hashlib
import json
import os
import re
import uuid
from pathlib import Path

from judge.container_journal import private
from judge.container_service import HEX_ID
from scripts.compose_gpu_selection import selection_uuid
from scripts.prepare_compose import read_private

CURRENT = "current-release.json"


def model_bytes(model):
    return (json.dumps(model, sort_keys=True, indent=2) + "\n").encode()


def selected_gpu(saved, generation):
    if generation and "gpu_binding" in generation:
        if not saved["gpu"]:
            raise ValueError("A CPU-only installation cannot select a GPU generation.")
        return selection_uuid(generation["gpu_binding"])
    return saved["gpu"]


def generation_model(base, saved, release, generation, directory):
    """Project a fully resolved, verified base model onto the selected new data volume."""
    model = copy.deepcopy(base)
    project = generation["project"]
    model["name"] = project
    services = model["services"]
    for name, service in services.items():
        if "container_name" in service:
            service["container_name"] = f"{project}-{name}"
    for key, network in model["networks"].items():
        network["name"] = project + "-" + key
    for name, role in (("bootstrap", "web"), ("web", "web"), ("worker", "worker")):
        services[name]["image"] = release["images"][role]
    for name in ("web", "worker"):
        services[name]["environment"]["JUDGE_WASI_SHA256"] = release["judge"]["bundle_sha256"]
    if saved["gpu"]:
        binding = generation.get("gpu_binding")
        if binding:
            services["web"]["environment"]["JUDGE_GPU_DEVICES"] = selected_gpu(saved, generation)
            device = "/dev/nvidia" + str(binding["observer"]["minor"])
            devices = services["gpu-worker"]["devices"]
            physical = [item for item in devices if item["source"] != "/dev/nvidiactl"]
            if len(devices) != 2 or len(physical) != 1:
                raise ValueError("Unexpected original GPU device mapping.")
            physical[0].update(source=device, target=device)
        for name in ("gpu-check", "gpu-worker"):
            services[name]["image"] = release["images"]["gpu_worker"]
            files = ("worker.json", "mounts.json") if binding else ("worker.json",)
            for filename in files:
                services[name]["volumes"].append(
                    {
                        "type": "bind",
                        "source": str(directory / filename),
                        "target": "/var/lib/praximesh-control/" + filename,
                        "read_only": True,
                        "bind": {"create_host_path": False},
                    }
                )
    pg = services["postgres"]
    pg["environment"]["PGDATA"] = generation["postgres"]["pgdata"]
    # The original logical DNS name is embedded in credentials, the bootstrap
    # identity, and the GPU worker's private configuration.
    pg["networks"]["database"] = {"aliases": [saved["bootstrap"]["database"]["container"]]}
    pg["ports"][0]["published"] = str(generation["postgres_port"])
    services["web"]["ports"][0]["published"] = str(generation["web_port"])
    model["volumes"]["database-data"] = {"external": True, "name": generation["postgres"]["volume"]}
    if saved["ai"]:
        model["volumes"]["ai-credentials"] = {
            "external": True,
            "name": base["volumes"]["ai-credentials"]["name"],
        }
        del services["tutor"]["build"]
        services["tutor"]["image"] = generation["tutor_image"]
        services["tutor"]["pull_policy"] = "never"
    return model


def generation_directory(state, identifier):
    if not isinstance(identifier, str) or str(uuid.UUID(identifier)) != identifier:
        raise ValueError("Invalid Compose generation ID.")
    return state / "generations" / identifier


def _generation_files(state, saved, pointer):
    """Check the private files. The caller must also verify the directory identity."""
    if (
        type(pointer) is not dict
        or set(pointer) != {"schema", "id", "sha256"}
        or type(pointer["schema"]) is not int
        or pointer["schema"] != 1
    ):
        raise ValueError("Unexpected active Compose generation pointer.")
    directory = generation_directory(state, pointer["id"])
    if directory.resolve() != directory:
        raise ValueError("The active Compose generation directory changed.")
    private(directory.lstat(), directory=True)
    raw = read_private(directory / "generation.json")
    if (
        not HEX_ID.fullmatch(pointer["sha256"])
        or hashlib.sha256(raw).hexdigest() != pointer["sha256"]
    ):
        raise ValueError("The active Compose generation record changed.")
    data = json.loads(raw)
    st = directory.stat()
    if (
        type(data.get("schema")) is not int
        or data["schema"] != 1
        or data["id"] != pointer["id"]
        or data["site"] != saved["bootstrap"]["site_id"]
        or data["installation_sha256"]
        != hashlib.sha256(read_private(state / "installation.json")).hexdigest()
        or data["project"]
        != "px-" + saved["bootstrap"]["instance"] + "-g" + uuid.UUID(data["id"]).hex[:12]
        or not HEX_ID.fullmatch(data["release_sha256"])
        or not HEX_ID.fullmatch(data["model_sha256"])
        or not all(
            type(data[key]) is int and 1 <= data[key] <= 65535
            for key in ("web_port", "postgres_port")
        )
    ):
        raise ValueError("Invalid active Compose generation or installation binding.")
    if bool(saved["ai"]) != bool(data.get("tutor_image")) or (
        saved["ai"] and not re.fullmatch(r"sha256:[0-9a-f]{64}", data["tutor_image"])
    ):
        raise ValueError("The generation lacks its original tutor image identity.")
    pg = data["postgres"]
    if (
        not HEX_ID.fullmatch(pg["container"])
        or not HEX_ID.fullmatch(pg["volume"])
        or not re.fullmatch("px-pg-restore-[0-9a-f]{32}", pg["name"])
        or pg["pgdata"] != "/var/lib/postgresql/data/cluster"
    ):
        raise ValueError("Invalid PostgreSQL generation volume identity.")
    release = Path(data["release"])
    if not release.is_absolute() or release.resolve() != release:
        raise ValueError("The active release path changed.")
    if hashlib.sha256(read_private(directory / "compose.json")).hexdigest() != data["model_sha256"]:
        raise ValueError("The active Compose generation model changed.")
    return data, st


def load_generation(state, saved, pointer):
    data, st = _generation_files(state, saved, pointer)
    if data["directory_identity"] != [st.st_dev, st.st_ino]:
        raise ValueError("Invalid active Compose generation or installation binding.")
    return data


def current_generation(state, saved):
    path = state / CURRENT
    if not os.path.lexists(path):
        return None
    return load_generation(state, saved, json.loads(read_private(path)))
