"""Check stored and uncompressed identities on opaque Docker build exports."""

import gzip
import io
import json
import tarfile

import pytest

from scripts import release
from scripts import release_native as native
from scripts import release_oci as oci


def build_export(path, change=None, with_platform=True):
    files, platforms, legacy = {}, {}, []

    def blob(media, data):
        digest = oci.content_id(data)
        files[oci.blob_path(digest)] = data
        return oci.descriptor(media, digest, len(data))

    shared = b"common base layer"
    for role in ("web", "worker"):
        data = role.encode() * 25
        stored = gzip.compress(data, mtime=0)
        base = blob(oci.LAYER, shared)
        layer = blob(native.GZIP_LAYER, stored)
        if role == "web" and change == "stored":
            files[oci.blob_path(layer["digest"])] = gzip.compress(data, mtime=1)
        diff_ids = [base["digest"], oci.content_id(data)]
        if role == "worker" and change == "diff-id":
            diff_ids.reverse()
        config = blob(
            oci.CONFIG,
            oci.encoded({**oci.PLATFORM, "rootfs": {"type": "layers", "diff_ids": diff_ids}}),
        )
        leaf = blob(
            oci.MANIFEST,
            oci.encoded(
                {
                    "schemaVersion": 2,
                    "mediaType": oci.MANIFEST,
                    "config": config,
                    "layers": [base, layer],
                }
            ),
        )
        platforms[role] = {**leaf, "platform": oci.PLATFORM} if with_platform else leaf
        if change == "platform" and role == "worker":
            platforms[role]["platform"] = {"os": "linux", "architecture": "arm64"}
        legacy.append(
            {
                "Config": oci.blob_path(config["digest"]),
                "RepoTags": None,
                "Layers": [oci.blob_path(d["digest"]) for d in (base, layer)],
            }
        )
    if change == "legacy":
        legacy[1]["Layers"].reverse()
    roots = list(platforms.values())
    if change == "missing-role":
        roots.pop()
    if change == "extra":
        files["additional-member"] = shared
    files.update(
        {
            "index.json": oci.encoded(
                {"schemaVersion": 2, "mediaType": oci.INDEX, "manifests": roots}
            ),
            "manifest.json": oci.encoded(legacy),
            "oci-layout": oci.encoded({"imageLayoutVersion": "1.0.0"}),
        }
    )
    with tarfile.open(path, "x:") as tar:
        oci.write_metadata(tar, files)
    return platforms


@pytest.mark.parametrize("with_platform", [True, False], ids=["indexed-build", "single-manifest"])
def test_native_build_preserves_config_and_raw_layers(tmp_path, with_platform):
    source, output = tmp_path / "docker.tar", tmp_path / "release.tar"
    platforms = build_export(source, with_platform=with_platform)
    images, configs = native.normalize(source, output, platforms)
    verified = release.verify_image_archive(output, configs, oci_images=images)
    with tarfile.open(output) as tar:
        index = json.load(tar.extractfile("index.json"))
        assert {d["digest"] for d in index["manifests"]} == set(images.values())
        for role, digest in configs.items():
            ids = verified[digest]["rootfs"]["diff_ids"]
            assert [tar.extractfile(oci.blob_path(i)).read() for i in ids] == [
                b"common base layer",
                role.encode() * 25,
            ]
            assert platforms[role]["digest"] != images[role]


@pytest.mark.parametrize(
    "change", ["stored", "diff-id", "platform", "legacy", "missing-role", "extra"]
)
def test_native_rejects_mismatched_build_export(tmp_path, change):
    source = tmp_path / "docker.tar"
    platforms = build_export(source, change)
    with pytest.raises(ValueError):
        native.normalize(source, tmp_path / "staging.tar", platforms)


def test_native_layer_obeys_remaining_uncompressed_byte_limit(tmp_path):
    source = tmp_path / "docker.tar"
    platforms = build_export(source)
    with tarfile.open(source) as tar:
        leaf = json.load(tar.extractfile(oci.blob_path(platforms["worker"]["digest"])))
        buf = io.BytesIO()
        with pytest.raises(ValueError, match="size limit"):
            native.unpack_layer(tar, leaf["layers"][-1], oci.content_id(b"worker" * 25), buf, 12)
        assert len(buf.getvalue()) <= 12


def test_release_publication_preserves_an_existing_empty_directory(tmp_path):
    package, output = tmp_path / "verified", tmp_path / "existing"
    package.mkdir()
    output.mkdir()
    for name in ("images.tar", "source.tar.gz", "release.json"):
        (package / name).write_text(name)
    before = output.stat()
    with pytest.raises(FileExistsError):
        release.publish_release(package, output)
    assert output.stat().st_ino == before.st_ino and list(output.iterdir()) == []
