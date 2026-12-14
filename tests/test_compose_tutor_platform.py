"""The Docker index, the selected platform and the Compose label must agree."""

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.compose_site_services import SiteServices, compose_image_matches
from scripts.compose_upgrade_resources import UpgradeError
from scripts.release_oci import INDEX, MANIFEST, PLATFORM, descriptor

PARENT = "sha256:" + "1" * 64
CHILD = "sha256:" + "2" * 64
OTHER = "sha256:" + "3" * 64


@pytest.fixture
def tutor():
    root = descriptor(INDEX, PARENT, 856)
    linux = descriptor(MANIFEST, CHILD, 2386) | {"platform": PLATFORM.copy()}
    image = {
        "Id": PARENT,
        "Os": "linux",
        "Architecture": "amd64",
        "Descriptor": root,
        "Config": {"Env": ["LANG=C"], "Cmd": ["python", "/compose_tutor.py"]},
        "RootFS": {"Type": "layers", "Layers": [OTHER]},
    }
    selected = copy.deepcopy(image | {"Id": CHILD, "Descriptor": linux})
    engine = SimpleNamespace(
        rows=[["driver-type", "io.containerd.snapshotter.v1"]],
        named=PARENT,
        calls=[],
        selected=[selected],
    )
    engine.verify = lambda: {"DriverStatus": engine.rows}

    def run(*cmd):
        engine.calls.append(cmd)
        if cmd == ("image", "inspect", PARENT):
            out = json.dumps([image])
        elif cmd == ("image", "inspect", "--format", "{{.Id}}", "px-test-tutor"):
            out = engine.named
        else:
            assert cmd == ("image", "inspect", "--platform=linux/amd64", PARENT)
            out = json.dumps(engine.selected)
        return SimpleNamespace(stdout=out.encode())

    engine.run = run
    services = object.__new__(SiteServices)
    services.project = "px-test"
    services.model_file = Path("/test/site/compose.json")
    services.engine = engine
    labels = {
        "com.docker.compose.project": services.project,
        "com.docker.compose.config-hash": "hash",
        "com.docker.compose.image": CHILD,
        "com.docker.compose.project.config_files": str(services.model_file),
        "com.docker.compose.oneoff": "False",
    }
    info = {
        "Name": "/px-test-tutor-1",
        "Image": PARENT,
        "ImageManifestDescriptor": linux,
        "Platform": "linux",
        "Config": copy.deepcopy(image["Config"])
        | {"Labels": labels, "Image": "px-test-tutor", "User": ""},
        "HostConfig": {
            "Privileged": False,
            "ReadonlyRootfs": True,
            "RestartPolicy": {"Name": "no"},
            "PidMode": "",
            "Memory": 0,
        },
        "NetworkSettings": {"Networks": {}},
        "Mounts": [],
    }
    return SimpleNamespace(
        info=info,
        image=image,
        selected=selected,
        engine=engine,
        labels=labels,
        services=services,
    )


@pytest.mark.parametrize("pinned", [True, False])
def test_original_build_and_pinned_generation_keep_index_identity(tutor, pinned):
    model = {"read_only": True}
    if pinned:
        tutor.info["Config"]["Image"] = model["image"] = PARENT
    tutor.services.validate_member(tutor.info, "tutor", model, "hash")
    assert tutor.info["Image"] == PARENT and tutor.labels["com.docker.compose.image"] == CHILD
    assert tutor.engine.calls[-1] == ("image", "inspect", "--platform=linux/amd64", PARENT)


@pytest.mark.parametrize(
    "role", ["worker", "web", "postgres", "bootstrap", "gpu-worker", "gpu-check"]
)
def test_non_tutor_roles_still_require_exact_image_labels(tutor, role):
    assert not compose_image_matches(tutor.engine, role, tutor.info, tutor.image)
    assert not tutor.engine.calls


def test_matching_label_works_without_containerd_or_platform_metadata(tutor):
    tutor.labels["com.docker.compose.image"] = PARENT
    del tutor.info["ImageManifestDescriptor"], tutor.image["Descriptor"]
    tutor.engine.verify = lambda: pytest.fail("No platform lookup for a direct match")
    assert compose_image_matches(tutor.engine, "tutor", tutor.info, tutor.image)
    assert not tutor.engine.calls


@pytest.mark.parametrize(
    "change",
    [
        "other-store",
        "different-index",
        "wrong-media",
        "malformed-label",
        "other-label",
        "missing-platform",
        "wrong-platform",
        "wrong-os",
        "wrong-size",
        "platform-config",
        "layer",
        "wrong-child",
        "container-descriptor",
        "ambiguous",
        "tag",
        "config-files",
        "other-env",
        "changed-command",
        "privileged",
        "stale-image",
    ],
)
def test_index_resolution_cannot_relax_the_service_contract(tutor, change):
    if change == "other-store":
        tutor.engine.rows = [["Backing Filesystem", "xfs"]]
    elif change == "different-index":
        tutor.image["Descriptor"]["digest"] = OTHER
    elif change == "wrong-media":
        tutor.image["Descriptor"]["mediaType"] = MANIFEST
    elif change == "malformed-label":
        tutor.labels["com.docker.compose.image"] = CHILD[:15]
    elif change == "other-label":
        tutor.labels["com.docker.compose.image"] = OTHER
    elif change == "missing-platform":
        del tutor.info["ImageManifestDescriptor"]["platform"]
    elif change == "wrong-platform":
        tutor.info["ImageManifestDescriptor"]["platform"]["architecture"] = "arm64"
    elif change == "wrong-os":
        tutor.selected["Os"] = "windows"
    elif change == "wrong-size":
        tutor.selected["Descriptor"]["size"] += 1
    elif change == "platform-config":
        tutor.selected["Config"]["Env"] = []
    elif change == "layer":
        tutor.selected["RootFS"]["Layers"] = [PARENT]
    elif change == "wrong-child":
        tutor.selected["Id"] = OTHER
    elif change == "container-descriptor":
        tutor.info["ImageManifestDescriptor"]["digest"] = OTHER
    elif change == "ambiguous":
        tutor.engine.selected.append(tutor.selected)
    elif change == "tag":
        tutor.engine.named = OTHER
    elif change == "config-files":
        tutor.labels["com.docker.compose.project.config_files"] += ",-"
    elif change == "other-env":
        tutor.info["Config"]["Env"].append("ANOTHER=1")
    elif change == "changed-command":
        tutor.info["Config"]["Cmd"] = []
    elif change == "privileged":
        tutor.info["HostConfig"]["Privileged"] = True
    elif change == "stale-image":
        tutor.image["Id"] = OTHER
    with pytest.raises(UpgradeError):
        tutor.services.validate_member(tutor.info, "tutor", {"read_only": True}, "hash")
