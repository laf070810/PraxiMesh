"""Build an untagged single-platform OCI index for the verified role images."""

import hashlib
import io
import json
import os
import shutil
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path

MANIFEST = "application/vnd.oci.image.manifest.v1+json"
CONFIG = "application/vnd.oci.image.config.v1+json"
LAYER = "application/vnd.oci.image.layer.v1.tar"
INDEX = "application/vnd.oci.image.index.v1+json"
PLATFORM = {"os": "linux", "architecture": "amd64"}


def uses_containerd(rows):
    if not isinstance(rows, list) or not all(
        isinstance(row, list) and len(row) == 2 and all(isinstance(item, str) for item in row)
        for row in rows
    ):
        raise ValueError("Unknown Docker image store")
    driver_types = [value for name, value in rows if name == "driver-type"]
    if not driver_types:
        return False
    if driver_types == ["io.containerd.snapshotter.v1"]:
        return True
    raise ValueError("Unknown Docker image store")


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def content_id(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def blob_path(identity):
    return "blobs/sha256/" + identity.removeprefix("sha256:")


def descriptor(media, identity, size):
    return {"mediaType": media, "digest": identity, "size": size}


def read_member(archive, name, limit):
    member = archive.getmember(name)
    if not member.isfile() or member.size > limit:
        raise ValueError("Invalid image archive metadata size or type")
    with archive.extractfile(member) as stream:
        return stream.read()


@dataclass
class ImageLayout:
    images: dict
    metadata: dict
    blobs: dict


def role_metadata(configs, layer_sizes):
    """Describe the canonical raw layers and untagged manifests of a release."""
    roots, docker_entries, metadata = {}, {}, {}
    for role, (identity, config_size, diff_ids) in configs.items():
        leaf = encoded(
            {
                "schemaVersion": 2,
                "mediaType": MANIFEST,
                "config": descriptor(CONFIG, identity, config_size),
                "layers": [descriptor(LAYER, digest, layer_sizes[digest]) for digest in diff_ids],
            }
        )
        leaf_id = content_id(leaf)
        metadata[blob_path(leaf_id)] = leaf
        roots[role] = {**descriptor(MANIFEST, leaf_id, len(leaf)), "platform": PLATFORM}
        docker_entries[role] = {
            "Config": blob_path(identity),
            "RepoTags": None,
            "Layers": [blob_path(digest) for digest in diff_ids],
        }
    roles = sorted(roots)
    metadata.update(
        {
            "oci-layout": encoded({"imageLayoutVersion": "1.0.0"}),
            "index.json": encoded(
                {"schemaVersion": 2, "mediaType": INDEX, "manifests": [roots[r] for r in roles]}
            ),
            "manifest.json": encoded([docker_entries[r] for r in roles]),
        }
    )
    return {r: roots[r]["digest"] for r in roles}, metadata


def role_layout(archive, config_ids):
    """Derive both indexes from the configs and ordered diff IDs in the Docker manifest."""
    from scripts.release import IMAGE, MAX_IMAGE_BYTES, unique_fields

    entries = json.loads(
        read_member(archive, "manifest.json", 100000), object_pairs_hook=unique_fields
    )
    by_config = {value: role for role, value in config_ids.items()}
    configs, layer_sizes, blobs = {}, {}, {}
    for entry in entries:
        raw = read_member(archive, entry["Config"], 1024 * 1024)
        identity = content_id(raw)
        role = by_config[identity]
        if role in configs:
            raise ValueError("Duplicate image role")
        diff_ids = json.loads(raw, object_pairs_hook=unique_fields)["rootfs"]["diff_ids"]
        configs[role] = identity, len(raw), diff_ids
        blobs[blob_path(identity)] = entry["Config"]
        for name, diff_id in zip(entry["Layers"], diff_ids, strict=True):
            member = archive.getmember(name)
            if not IMAGE.fullmatch(diff_id) or not member.isfile() or member.size > MAX_IMAGE_BYTES:
                raise ValueError("Invalid image layer")
            blobs.setdefault(blob_path(diff_id), name)
            layer_sizes[diff_id] = member.size
    images, metadata = role_metadata(configs, layer_sizes)
    if configs.keys() != config_ids.keys() or blobs.keys() & metadata.keys():
        raise ValueError("Image role inventory mismatch")
    return ImageLayout(images, metadata, blobs)


def verify_layout(archive, config_ids, images):
    layout = role_layout(archive, config_ids)
    if (
        images != layout.images
        or set(archive.getnames()) != layout.metadata.keys() | layout.blobs.keys()
    ):
        raise ValueError("OCI release descriptors or blob inventory differ from the roles")
    for name, expected in layout.metadata.items():
        if read_member(archive, name, len(expected)) != expected:
            raise ValueError("OCI release metadata does not match its verified configs and layers")


def write_metadata(archive, metadata):
    for name, data in sorted(metadata.items()):
        member = tarfile.TarInfo(name)
        member.size = len(data)
        archive.addfile(member, io.BytesIO(data))


def write_layout(original, target, config_ids):
    with tarfile.open(original, "r:") as archive, tarfile.open(target, "x:") as result:
        layout = role_layout(archive, config_ids)
        for path, original_name in sorted(layout.blobs.items()):
            original_member = archive.getmember(original_name)
            member = tarfile.TarInfo(path)
            member.size = original_member.size
            with archive.extractfile(original_member) as stream:
                result.addfile(member, stream)
        write_metadata(result, layout.metadata)
    return layout.images


def convert(directory, trusted_sha256, output):
    from scripts.release import ReleaseError, publish_release, sha256, verify

    source = verify(directory, trusted_sha256)
    if source["format"] not in (1, 2):
        raise ReleaseError("Conversion requires a classic CPU or four-image release")
    if os.path.lexists(output):
        raise ReleaseError("Choose a new output directory for the containerd release")
    if output.resolve().is_relative_to(directory.resolve()):
        raise ReleaseError("Keep the new release outside the verified source release")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".praximesh-oci-", dir=output.parent) as temp:
        package = Path(temp)
        images = write_layout(directory / "images.tar", package / "images.tar", source["images"])
        shutil.copyfile(directory / "source.tar.gz", package / "source.tar.gz")
        manifest = {
            **source,
            "format": {1: 3, 2: 4}[source["format"]],
            "images": images,
            "image_configs": source["images"],
            "payloads": {
                **source["payloads"],
                "images.tar": {
                    "sha256": sha256(package / "images.tar"),
                    "bytes": (package / "images.tar").stat().st_size,
                },
            },
        }
        (package / "release.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        result = sha256(package / "release.json")
        verify(package, result)
        publish_release(package, output)
    return result
