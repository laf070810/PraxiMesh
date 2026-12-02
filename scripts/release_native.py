"""Package the Linux/amd64 images built on a Docker containerd store."""

import gzip
import hashlib
import json
import tarfile
import tempfile
import zlib
from contextlib import nullcontext

from scripts.release import IMAGE, MAX_IMAGE_BYTES, unique_fields
from scripts.release_oci import (
    CONFIG,
    INDEX,
    LAYER,
    MANIFEST,
    PLATFORM,
    blob_path,
    content_id,
    read_member,
    role_metadata,
    write_metadata,
)

GZIP_LAYER = LAYER + "+gzip"
METADATA_LIMIT = 1024 * 1024


def parse(data):
    return json.loads(data, object_pairs_hook=unique_fields)


def check_descriptor(value, media_types, limit):
    if (
        not isinstance(value, dict)
        or value.get("mediaType") not in media_types
        or not isinstance(value.get("digest"), str)
        or not IMAGE.fullmatch(value["digest"])
        or type(value.get("size")) is not int
        or not 0 <= value["size"] <= limit
    ):
        raise ValueError("Invalid image descriptor in Docker build export")


def metadata_blob(archive, desc, media):
    check_descriptor(desc, (media,), METADATA_LIMIT)
    data = read_member(archive, blob_path(desc["digest"]), desc["size"])
    if len(data) != desc["size"] or content_id(data) != desc["digest"]:
        raise ValueError("Docker build export metadata differs from its descriptor")
    return data


def platform_identity(desc):
    check_descriptor(desc, (MANIFEST,), METADATA_LIMIT)
    # A single-manifest build can omit the index's optional platform field.
    # The config inside that exact manifest must also declare Linux/amd64.
    if desc.get("platform", PLATFORM) != PLATFORM:
        raise ValueError("A Linux/amd64 platform manifest is required")
    return desc["digest"], desc["size"]


def read_roles(archive, platforms):
    """Bind each original build result to its exact config and ordered stored layers."""
    members = archive.getmembers()
    files = {m.name for m in members if m.isfile()}
    directories = {m.name for m in members if m.isdir() and m.name in {"blobs", "blobs/sha256"}}
    if len(members) > 10000 or len(files | directories) != len(members):
        raise ValueError("Unexpected or duplicate Docker build export members")
    index = parse(read_member(archive, "index.json", METADATA_LIMIT))
    if (
        parse(read_member(archive, "oci-layout", 1000)) != {"imageLayoutVersion": "1.0.0"}
        or index["schemaVersion"] != 2
        or index["mediaType"] != INDEX
        or sorted(map(platform_identity, index["manifests"]))
        != sorted(map(platform_identity, platforms.values()))
        or len({d["digest"] for d in platforms.values()}) != len(platforms)
    ):
        raise ValueError("Docker build export does not contain the selected platform manifests")

    expected = {"index.json", "manifest.json", "oci-layout"}
    roles, config_data, layers, legacy = {}, {}, {}, {}
    for role, platform in platforms.items():
        leaf = parse(metadata_blob(archive, platform, MANIFEST))
        if leaf["schemaVersion"] != 2 or leaf["mediaType"] != MANIFEST:
            raise ValueError("Invalid platform image manifest")
        raw = metadata_blob(archive, leaf["config"], CONFIG)
        config = parse(raw)
        identity = leaf["config"]["digest"]
        if (
            config["os"] != "linux"
            or config["architecture"] != "amd64"
            or config["rootfs"]["type"] != "layers"
            or identity in config_data
        ):
            raise ValueError("Duplicate or incompatible platform image configuration")
        config_data[identity] = raw
        expected.update((blob_path(platform["digest"]), blob_path(identity)))
        diff_ids = config["rootfs"]["diff_ids"]
        roles[role] = identity, len(raw), diff_ids
        paths = []
        for desc, diff_id in zip(leaf["layers"], diff_ids, strict=True):
            check_descriptor(desc, (LAYER, GZIP_LAYER), MAX_IMAGE_BYTES)
            if not isinstance(diff_id, str) or not IMAGE.fullmatch(diff_id):
                raise ValueError("Invalid layer DiffID in Docker build export")
            key = desc["digest"]
            if layers.setdefault(key, (desc, diff_id)) != (desc, diff_id):
                raise ValueError("Shared Docker build layer has conflicting identities")
            paths.append(blob_path(key))
        expected.update(paths)
        legacy[blob_path(identity)] = paths
    entries = parse(read_member(archive, "manifest.json", METADATA_LIMIT))
    if (
        files != expected
        or len(entries) != len(roles)
        or any(entry.get("RepoTags") not in (None, []) for entry in entries)
        or {entry["Config"]: entry["Layers"] for entry in entries} != legacy
    ):
        raise ValueError("Docker build export file or role inventory mismatch")
    return roles, config_data, layers


def unpack_layer(archive, desc, diff_id, output, remaining):
    member = archive.getmember(blob_path(desc["digest"]))
    if not member.isfile() or member.size != desc["size"]:
        raise ValueError("Docker build layer size differs from its descriptor")
    with archive.extractfile(member) as stored:
        if "sha256:" + hashlib.file_digest(stored, "sha256").hexdigest() != desc["digest"]:
            raise ValueError("Docker build layer differs from its stored digest")
        stored.seek(0)
        reader = (
            gzip.GzipFile(fileobj=stored)
            if desc["mediaType"] == GZIP_LAYER
            else nullcontext(stored)
        )
        digest, size = hashlib.sha256(), 0
        with reader as decoded:
            while chunk := decoded.read(min(1024 * 1024, remaining - size + 1)):
                size += len(chunk)
                if size > remaining:
                    raise ValueError(
                        "Uncompressed Docker build layers exceed the release size limit"
                    )
                digest.update(chunk)
                output.write(chunk)
    if "sha256:" + digest.hexdigest() != diff_id:
        raise ValueError("Uncompressed Docker build layer differs from its DiffID")
    return size


def normalize(source, target, platforms):
    """Stream only verified raw layers into the existing format 3/4 layout."""
    if source.stat().st_size > MAX_IMAGE_BYTES:
        raise ValueError("Docker build export exceeds the release size limit")
    try:
        with tarfile.open(source, "r:") as archive:
            roles, config_data, layers = read_roles(archive, platforms)
            with tarfile.open(target, "x:") as result:
                write_metadata(result, {blob_path(k): v for k, v in config_data.items()})
                remaining = MAX_IMAGE_BYTES - sum(map(len, config_data.values()))
                sizes = {}
                for desc, diff_id in layers.values():
                    with tempfile.TemporaryFile(dir=target.parent) as raw:
                        size = unpack_layer(archive, desc, diff_id, raw, remaining)
                        remaining -= size
                        if diff_id in sizes:
                            continue
                        if diff_id in config_data:
                            raise ValueError("Layer and configuration identities overlap")
                        sizes[diff_id] = size
                        raw.seek(0)
                        member = tarfile.TarInfo(blob_path(diff_id))
                        member.size = size
                        result.addfile(member, raw)
                images, metadata = role_metadata(roles, sizes)
                write_metadata(result, metadata)
    except (
        KeyError,
        IndexError,
        TypeError,
        EOFError,
        gzip.BadGzipFile,
        zlib.error,
        tarfile.TarError,
    ) as error:
        raise ValueError("Malformed Docker platform image export") from error
    return images, {role: config[0] for role, config in roles.items()}


def save_images(docker, built, work, target):
    platforms = {}
    for role, identity in built.items():
        if not IMAGE.fullmatch(identity):
            raise ValueError("Expected an immutable Docker build ID")
        raw = docker("image", "inspect", "--platform=linux/amd64", identity, capture_output=True)
        (info,) = parse(raw.stdout)
        desc = info["Descriptor"]
        resolved, _ = platform_identity(desc)
        if info["Id"] != resolved or (info["Os"], info["Architecture"]) != ("linux", "amd64"):
            raise ValueError("Docker did not resolve the build ID to its Linux/amd64 manifest")
        platforms[role] = desc
    source = work / "docker-platform-images.tar"
    docker("image", "save", "--platform=linux/amd64", "--output", str(source), *built.values())
    return normalize(source, target, platforms)
