"""Build and verify a private, immutable Web/WASI-worker release.

This prepares and imports deployment artifacts. It never starts a service,
migrates a database, enables evaluation or publishes to a registry.
"""

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid
from contextlib import ExitStack
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from judge.sandbox import policy_digest  # noqa: E402
from judge.wasi import WasiSandbox  # noqa: E402
from judge.wasi_policy import TARGET  # noqa: E402

SOURCE_DIRS = {
    "challenges",
    "core",
    "learning",
    "community",
    "practice_api",
    "showcase",
    "localization",
    "projects",
    "organizations",
    "coaching",
    "locale",
    "judge",
    "praximesh",
    "content",
    "static",
    "frontend",
    "templates",
    "scripts",
    "deploy",
    "docs",
    "tests",
    "vendor",
    ".github",
}
SOURCE_FILES = {
    "PRD.md",
    "README.md",
    "LICENSES.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "CHANGELOG.md",
    "Dockerfile",
    "requirements.lock",
    "requirements-judge.lock",
    "uv.lock",
    "pyproject.toml",
    "manage.py",
    "gunicorn.conf.py",
    "compose.yaml",
    ".dockerignore",
    ".gitignore",
    ".python-version",
}
# Development guidance is captured when present without invalidating older releases.
OPTIONAL_SOURCE_FILES = {
    "AGENTS.md",
    "compose.ai.yaml",
    "package.json",
    "package-lock.json",
    ".gitattributes",
}
MAX_SOURCE_BYTES = 40 * 1024 * 1024
MAX_SOURCE_ARCHIVE_BYTES = MAX_SOURCE_BYTES + 4 * 1024 * 1024
MAX_IMAGE_BYTES = 4 * 1024 * 1024 * 1024
NUMERICAL_CPU_STARTUP_SECONDS = 600
HEX = re.compile(r"[a-f0-9]{64}")
IMAGE = re.compile(r"sha256:[a-f0-9]{64}")


class ReleaseError(ValueError):
    pass


def initial_content_commands(manifest):
    """Explicit demo-catalog installation, compatible with frozen older images."""
    files = manifest["source_files"]
    content = ["content_import"]
    if "content/en.json" in files:
        if "localization/management/commands/translation_import.py" not in files:
            raise ReleaseError("Translation content requires its reviewed importer")
        content += ["--translations", "/app/content/en.json"]
    commands = [content]
    if "content/projects.json" in files:
        if "projects/management/commands/project_import.py" not in files:
            raise ReleaseError("Project content requires its reviewed importer")
        commands.append(["project_import", "/app/content/projects.json"])
    if "content/challenges.json" in files:
        if "challenges/management/commands/challenge_import.py" not in files:
            raise ReleaseError("Challenge content requires its reviewed importer")
        commands.append(["challenge_import", "/app/content/challenges.json"])
    return commands


def cpu_startup_seconds(manifest):
    """Observation time for a frozen CPU worker's full suite, independent of learner limits."""
    if "judge/numpy_probes.py" in manifest.get("source_files", {}):
        return NUMERICAL_CPU_STARTUP_SECONDS
    return 300


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity(files):
    return hashlib.sha256(
        json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def allowed_source(name):
    path = PurePosixPath(name)
    return (
        not path.is_absolute()
        and str(path) == name
        and ".." not in path.parts
        and (
            name in SOURCE_FILES | OPTIONAL_SOURCE_FILES
            or (len(path.parts) > 1 and path.parts[0] in SOURCE_DIRS)
        )
        and not any(
            part.startswith(".env") or part in {"__pycache__", ".git"} for part in path.parts
        )
        and path.suffix not in {".pyc", ".pyo", ".key", ".pem", ".sqlite3", ".db"}
        and (path.suffix != ".env" or name == "deploy/images.env")
        and ".sqlite3" not in path.name
    )


def snapshot(source, destination):
    """Copy once, then hash the captured bytes; never build from live directories."""
    files = {}
    candidates = [source / name for name in SOURCE_FILES]
    candidates.extend(
        source / name
        for name in OPTIONAL_SOURCE_FILES
        if (source / name).exists() or (source / name).is_symlink()
    )
    for name in SOURCE_DIRS:
        directory = source / name
        if directory.is_symlink():
            raise ReleaseError("Source directory symlinks are forbidden")
        candidates.extend(directory.rglob("*"))
    for path in sorted(candidates):
        relative = path.relative_to(source).as_posix()
        if "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}:
            continue
        if path.is_symlink():
            raise ReleaseError(f"Source symlink forbidden: {relative}")
        if path.is_dir():
            continue
        if not path.is_file() or not allowed_source(relative):
            raise ReleaseError(f"Unsupported source entry: {relative}")
        if path.stat().st_size > 10 * 1024 * 1024:
            raise ReleaseError("Source file exceeds release size limit")
        data = path.read_bytes()
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        # Docker preserves nested source directory modes. A private caller's
        # umask must not hide commands/migrations from the non-root runtime.
        # Keep the enclosing workspace private; normalize only source parents.
        for parent in PurePosixPath(relative).parents:
            if parent != PurePosixPath("."):
                (destination / parent).chmod(0o755)
        target.write_bytes(data)
        target.chmod(0o644)
        files[relative] = hashlib.sha256(data).hexdigest()
    if not SOURCE_FILES <= files.keys():
        raise ReleaseError("Required release source files are missing")
    if sum((destination / name).stat().st_size for name in files) > MAX_SOURCE_BYTES:
        raise ReleaseError("Source snapshot exceeds release size limit")
    return files


def source_archive(snapshot_root, files, output):
    with (
        output.open("xb") as raw,
        gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed,
    ):
        with tarfile.open(fileobj=compressed, mode="w") as archive:
            for name in sorted(files):
                data = (snapshot_root / name).read_bytes()
                member = tarfile.TarInfo(name)
                member.size = len(data)
                member.mode = 0o644
                archive.addfile(member, io.BytesIO(data))


def docker(*args, **kwargs):
    return subprocess.run(["docker", *args], check=True, timeout=900, **kwargs)


def image_configs(manifest):
    """Content identities of the roles across both Docker storage formats."""
    if manifest.get("format") in (3, 4):
        return manifest["image_configs"]
    return manifest["images"]


def inspect_images(manifest, *, runner=None):
    runner = runner or docker
    for role, expected in manifest["images"].items():
        output = runner("image", "inspect", expected, capture_output=True).stdout
        info = json.loads(output)[0]
        if manifest.get("format") in (3, 4):
            from scripts.release_oci import MANIFEST

            reference = info.get("Descriptor") or {}
            if reference.get("digest") != expected or reference.get("mediaType") != MANIFEST:
                raise ReleaseError("Imported OCI role does not have its frozen platform manifest")
        if role in {"gpu_worker", "gpu_task"}:
            from scripts.release_gpu import check_image

            if info["Id"] != expected or info["Architecture"] != "amd64" or info["Os"] != "linux":
                raise ReleaseError("GPU image identity or platform mismatch")
            try:
                check_image(role, info["Config"], manifest["gpu"])
            except ValueError as error:
                raise ReleaseError(str(error)) from None
            continue
        labels = info["Config"].get("Labels") or {}
        required = {
            "org.praximesh.source": manifest["source_id"],
            "org.praximesh.role": role,
            "org.praximesh.wasi": manifest["judge"]["bundle_sha256"],
            "org.praximesh.policy": manifest["judge"]["policy_sha256"],
        }
        if (
            info["Id"] != expected
            or info["Architecture"] != "amd64"
            or info["Os"] != "linux"
            or info["Config"]["User"] != "65532:65532"
            or any(labels.get(key) != value for key, value in required.items())
        ):
            raise ReleaseError("Imported image identity, role or nonroot configuration mismatch")
        environment = dict(item.split("=", 1) for item in info["Config"].get("Env", []))
        if environment.get("JUDGE_WASI_SHA256") != manifest["judge"]["bundle_sha256"]:
            raise ReleaseError("Image evaluation artifact configuration mismatch")


def publish_release(package, output):
    """Select one publisher and expose the manifest after both verified payloads."""
    output.mkdir(mode=0o700)
    linked = []
    directory_identity = output.lstat()
    try:
        for name in ("images.tar", "source.tar.gz", "release.json"):
            os.link(package / name, output / name)
            linked.append(name)
    except OSError:
        try:
            if os.path.samestat(directory_identity, output.lstat()):
                for name in reversed(linked):
                    path = output / name
                    if os.path.samestat((package / name).stat(), path.lstat()):
                        path.unlink()
                if not any(output.iterdir()):
                    output.rmdir()
        except OSError:
            pass
        raise


def build(bundle, bundle_sha256, output, *, gpu=None):
    from scripts.release_oci import uses_containerd

    if os.path.lexists(output):
        raise ReleaseError("Refusing to overwrite a release")
    if gpu is not None:
        from scripts.release_gpu import check_engine

        check_engine(gpu, docker)
    status = json.loads(
        docker("info", "--format", "{{json .DriverStatus}}", capture_output=True).stdout
    )
    # Older classic storage drivers may publish no driver-specific status rows.
    native = uses_containerd([] if status is None else status)
    bundle_info = WasiSandbox(bundle, bundle_sha256).verify_bundle()
    output.parent.mkdir(parents=True, exist_ok=True)
    logs = ROOT / "test-results"
    logs.mkdir(exist_ok=True)
    log_path = logs / ("release-build-" + uuid.uuid4().hex[:12] + ".log")
    with (
        tempfile.TemporaryDirectory(prefix=".praximesh-release-", dir=output.parent) as temporary,
        ExitStack() as builds,
    ):
        work = Path(temporary)
        context, package = work / "source", work / "release"
        context.mkdir()
        package.mkdir(mode=0o700)
        files = snapshot(ROOT, context)
        if files["judge/wasi_policy.py"] != bundle_info["engine_policy"]:
            raise ReleaseError("Interpreter does not match the captured engine policy")
        shutil.copytree(bundle, context / "runtime/wasi")
        WasiSandbox(context / "runtime/wasi", bundle_sha256).verify_bundle()
        source_id = identity(files)
        policy = policy_digest(context)
        images = {}
        with log_path.open("wb") as log:
            for role in ["web", "worker"]:
                print(f"Building {role} from captured source {source_id[:16]}", flush=True)
                iidfile = work / (role + ".iid")
                docker(
                    "build",
                    "--target",
                    role,
                    "--iidfile",
                    str(iidfile),
                    "--build-arg",
                    "WASI_SHA256=" + bundle_sha256,
                    "--label",
                    "org.praximesh.source=" + source_id,
                    "--label",
                    "org.praximesh.role=" + role,
                    "--label",
                    "org.praximesh.wasi=" + bundle_sha256,
                    "--label",
                    "org.praximesh.policy=" + policy,
                    str(context),
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
                images[role] = iidfile.read_text().strip()
        gpu_identity = None
        if gpu is not None:
            from scripts.release_gpu import build_images, validate_metadata, verify_contracts

            gpu_logs = log_path.with_suffix(".gpu")
            gpu_logs.mkdir(mode=0o700)
            result = builds.enter_context(build_images(context, work, gpu, docker, gpu_logs))
            if (
                type(result) is not dict
                or set(result) != {"images", "gpu"}
                or set(result["images"]) != {"gpu_worker", "gpu_task"}
            ):
                raise ReleaseError("GPU builder returned an unexpected image inventory")
            gpu_identity = result["gpu"]
            capture = validate_metadata(gpu_identity, files)
            verify_contracts(
                gpu_identity, {name: (context / name).read_bytes() for name in capture}
            )
            images.update(result["images"])
        source_archive(context, files, package / "source.tar.gz")
        if native:
            from scripts.release_native import save_images

            images, configs = save_images(docker, images, work, package / "images.tar")
        else:
            docker("image", "save", "--output", str(package / "images.tar"), *images.values())
        manifest = {
            "format": (2 if gpu_identity else 1) + (2 if native else 0),
            "platform": "linux/amd64",
            "source_id": source_id,
            "source_files": files,
            "images": images,
            "judge": {
                "backend": "wasi",
                "target": TARGET,
                "bundle_sha256": bundle_sha256,
                "policy_sha256": policy,
            },
            "payloads": {
                name: {"sha256": sha256(package / name), "bytes": (package / name).stat().st_size}
                for name in ["source.tar.gz", "images.tar"]
            },
        }
        if gpu_identity:
            manifest["gpu"] = gpu_identity
        if native:
            manifest["image_configs"] = configs
        (package / "release.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
        digest = sha256(package / "release.json")
        verify(package, digest)
        if native:
            docker("image", "load", "--input", str(package / "images.tar"))
        inspect_images(manifest)
        publish_release(package, output)
    print(f"Release directory: {output}")
    print(f"RELEASE_SHA256={digest}")
    print(f"Build log: {log_path}")
    return digest


def verify_source(path, files, *, capture=()):
    seen, size = set(), 0
    contents = {}
    # Bound decompression before tarfile parses extended/PAX headers as well.
    with gzip.open(path, "rb") as compressed:
        expanded = compressed.read(MAX_SOURCE_ARCHIVE_BYTES + 1)
    if len(expanded) > MAX_SOURCE_ARCHIVE_BYTES:
        raise ReleaseError("Source archive expansion exceeds release size limit")
    with tarfile.open(fileobj=io.BytesIO(expanded), mode="r:") as archive:
        for member in archive:
            if (
                not member.isfile()
                or not allowed_source(member.name)
                or member.name in seen
                or member.name not in files
                or not 0 <= member.size <= 10 * 1024 * 1024
            ):
                raise ReleaseError("Unsafe or unexpected source archive entry")
            size += member.size
            if size > MAX_SOURCE_BYTES:
                raise ReleaseError("Source archive exceeds release size limit")
            with archive.extractfile(member) as data:
                if member.name in capture:
                    contents[member.name] = data.read()
                    digest = hashlib.sha256(contents[member.name]).hexdigest()
                else:
                    digest = hashlib.file_digest(data, "sha256").hexdigest()
                if digest != files[member.name]:
                    raise ReleaseError("Archived source content mismatch")
            seen.add(member.name)
    if seen != set(files):
        raise ReleaseError("Source archive is incomplete")
    return contents


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ReleaseError("Duplicate JSON field")
        result[key] = value
    return result


def verify_image_archive(path, images, *, frozen_roles=False, oci_images=None):
    """Check configs and layers without relying on an existing daemon layer cache."""
    with tarfile.open(path, "r:") as archive:
        members = archive.getmembers()
        if (
            len(members) > 10000
            or len({member.name for member in members}) != len(members)
            or any(
                PurePosixPath(member.name).is_absolute()
                or ".." in PurePosixPath(member.name).parts
                or str(PurePosixPath(member.name)) != member.name.rstrip("/")
                or not (member.isfile() or member.isdir())
                for member in members
            )
        ):
            raise ReleaseError("Unsafe or duplicate Docker archive entries")
        member = archive.getmember("manifest.json")
        if not member.isfile() or member.size > 100000:
            raise ReleaseError("Invalid Docker archive manifest")
        with archive.extractfile(member) as stream:
            entries = json.load(stream, object_pairs_hook=unique_fields)
        if not isinstance(entries, list) or len(entries) != len(images):
            raise ReleaseError("Docker archive image count differs from the release")
        found = set()
        configs = {}
        layer_hashes = {}
        for entry in entries:
            if type(entry) is not dict:
                raise ReleaseError("Invalid Docker archive manifest entry")
            if frozen_roles and entry.get("RepoTags") not in (None, []):
                raise ReleaseError("GPU release archives must not replace mutable image tags")
            name = entry["Config"]
            if PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts:
                raise ReleaseError("Unsafe Docker image config path")
            member = archive.getmember(name)
            if not member.isfile() or member.size > 1024 * 1024:
                raise ReleaseError("Invalid Docker image config")
            with archive.extractfile(member) as stream:
                raw = stream.read()
            image = "sha256:" + hashlib.sha256(raw).hexdigest()
            found.add(image)
            config = json.loads(raw, object_pairs_hook=unique_fields)
            configs[image] = config
            if config["rootfs"]["type"] != "layers" or len(entry["Layers"]) != len(
                config["rootfs"]["diff_ids"]
            ):
                raise ReleaseError("Docker image layer inventory mismatch")
            for layer, expected in zip(entry["Layers"], config["rootfs"]["diff_ids"], strict=True):
                if PurePosixPath(layer).is_absolute() or ".." in PurePosixPath(layer).parts:
                    raise ReleaseError("Unsafe Docker layer path")
                if layer not in layer_hashes:
                    member = archive.getmember(layer)
                    if not member.isfile() or member.size > MAX_IMAGE_BYTES:
                        raise ReleaseError("Invalid Docker layer")
                    with archive.extractfile(member) as stream:
                        layer_hashes[layer] = (
                            "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
                        )
                if layer_hashes[layer] != expected:
                    raise ReleaseError("Docker layer content differs from its image config")
        if found != set(images.values()) or len(found) != len(images):
            raise ReleaseError("Docker archive image identities differ from the release")
        if oci_images is not None:
            from scripts.release_oci import verify_layout

            verify_layout(archive, images, oci_images)
        return configs


def verify(directory, expected_sha256):
    """No extraction or Docker actions occur before the trusted digest is checked."""
    if not HEX.fullmatch(expected_sha256):
        raise ReleaseError("An independently trusted manifest SHA-256 is required")
    names = {"release.json", "source.tar.gz", "images.tar"}
    if (
        directory.is_symlink()
        or not directory.is_dir()
        or {p.name for p in directory.iterdir()} != names
    ):
        raise ReleaseError("Unexpected release directory contents")
    for name in names:
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise ReleaseError("Release payloads must be regular files")
    path = directory / "release.json"
    if path.stat().st_size > 1024 * 1024 or sha256(path) != expected_sha256:
        raise ReleaseError("Release manifest digest mismatch")
    try:
        manifest = json.loads(path.read_text(), object_pairs_hook=unique_fields)
        if type(manifest) is not dict:
            raise ReleaseError("Release manifest must be an object")
        gpu = manifest.get("format") in (2, 4)
        native_oci = manifest.get("format") in (3, 4)
        if (
            set(manifest)
            != {"format", "platform", "source_id", "source_files", "images", "judge", "payloads"}
            | ({"gpu"} if gpu else set())
            | ({"image_configs"} if native_oci else set())
            or type(manifest["format"]) is not int
            or manifest["format"] not in {1, 2, 3, 4}
            or manifest["platform"] != "linux/amd64"
        ):
            raise ReleaseError("Unsupported release format/platform")
        files = manifest["source_files"]
        if (
            not isinstance(files, dict)
            or not SOURCE_FILES <= files.keys()
            or len(files) > 2000
            or any(
                not allowed_source(name) or not HEX.fullmatch(digest)
                for name, digest in files.items()
            )
            or identity(files) != manifest["source_id"]
        ):
            raise ReleaseError("Invalid source inventory")
        roles = {"web", "worker"} | ({"gpu_worker", "gpu_task"} if gpu else set())
        for key in ("images", "image_configs") if native_oci else ("images",):
            references = manifest[key]
            if (
                type(references) is not dict
                or set(references) != roles
                or len(set(references.values())) != len(roles)
                or any(not IMAGE.fullmatch(image) for image in references.values())
            ):
                raise ReleaseError("Images must be pinned by immutable image ID")
        judge = manifest["judge"]
        if (
            set(judge) != {"backend", "target", "bundle_sha256", "policy_sha256"}
            or judge["backend"] != "wasi"
            or judge["target"] != TARGET
            or not HEX.fullmatch(judge["bundle_sha256"])
            or not HEX.fullmatch(judge["policy_sha256"])
        ):
            raise ReleaseError("Unsupported evaluation identity")
        if set(manifest["payloads"]) != names - {"release.json"}:
            raise ReleaseError("Unexpected payload inventory")
        for name, info in manifest["payloads"].items():
            payload = directory / name
            maximum = MAX_IMAGE_BYTES if name == "images.tar" else MAX_SOURCE_ARCHIVE_BYTES
            if (
                set(info) != {"bytes", "sha256"}
                or not 0 < info["bytes"] <= maximum
                or payload.stat().st_size != info["bytes"]
                or not HEX.fullmatch(info["sha256"])
                or sha256(payload) != info["sha256"]
            ):
                raise ReleaseError("Release payload digest/size mismatch")
        capture = ()
        if gpu:
            from scripts.release_gpu import validate_metadata, verify_contracts

            capture = validate_metadata(manifest["gpu"], files)
        contents = verify_source(directory / "source.tar.gz", files, capture=capture)
        configs = verify_image_archive(
            directory / "images.tar",
            image_configs(manifest),
            frozen_roles=gpu or native_oci,
            oci_images=manifest["images"] if native_oci else None,
        )
        if gpu:
            verify_contracts(manifest["gpu"], contents)
        if gpu or native_oci:
            verify_archived_roles(manifest, configs)
    except ReleaseError:
        raise
    except (KeyError, TypeError, ValueError, OSError, tarfile.TarError) as error:
        raise ReleaseError("Malformed release artifact") from error
    return manifest


def verify_archived_roles(manifest, configs):
    from scripts.release_gpu import check_image

    for role, image in image_configs(manifest).items():
        info = configs[image]
        if info.get("architecture") != "amd64" or info.get("os") != "linux":
            raise ReleaseError("Archived image platform mismatch")
        config = info["config"]
        if type(config) is not dict:
            raise ReleaseError("Archived image configuration must be an object")
        if role in {"gpu_worker", "gpu_task"}:
            check_image(role, config, manifest["gpu"])
        else:
            labels = config.get("Labels") or {}
            expected = {
                "org.praximesh.source": manifest["source_id"],
                "org.praximesh.role": role,
                "org.praximesh.wasi": manifest["judge"]["bundle_sha256"],
                "org.praximesh.policy": manifest["judge"]["policy_sha256"],
            }
            environment = dict(item.split("=", 1) for item in config.get("Env", []))
            if (
                config.get("User") != "65532:65532"
                or any(labels.get(k) != v for k, v in expected.items())
                or environment.get("JUDGE_WASI_SHA256") != manifest["judge"]["bundle_sha256"]
            ):
                raise ReleaseError("Archived Web/CPU worker role or policy mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    builder = commands.add_parser("build")
    builder.add_argument("--bundle", type=Path, required=True)
    builder.add_argument("--bundle-sha256", required=True)
    builder.add_argument("--output", type=Path, required=True)
    for name in (
        "docker-socket",
        "docker-cli-archive",
        "runtime-archive",
        "nvrtc-archive",
        "management-library-dir",
    ):
        builder.add_argument(
            "--gpu-" + name,
            type=Path,
            help="Build the matching GPU release; all five GPU options are required.",
        )
    for action in ["verify", "load", "for-containerd"]:
        command = commands.add_parser(action)
        command.add_argument("--release", type=Path, required=True)
        command.add_argument("--sha256", required=True)
        if action == "verify":
            command.add_argument(
                "--commit", help="Also match every source file to this full local Git commit ID."
            )
        if action == "for-containerd":
            command.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    try:
        if options.action == "build":
            gpu = {
                name: getattr(options, "gpu_" + name)
                for name in (
                    "docker_socket",
                    "docker_cli_archive",
                    "runtime_archive",
                    "nvrtc_archive",
                    "management_library_dir",
                )
            }
            if any(gpu.values()) and not all(gpu.values()):
                raise ReleaseError("Supply all five GPU build options together")
            build(
                options.bundle.resolve(),
                options.bundle_sha256,
                options.output.absolute(),
                gpu={k: v.absolute() for k, v in gpu.items()} if any(gpu.values()) else None,
            )
        elif options.action == "for-containerd":
            from scripts.release_oci import convert

            digest = convert(options.release, options.sha256, options.output)
            print(f"Release directory: {options.output}")
            print(f"RELEASE_SHA256={digest}")
        else:
            manifest = verify(options.release, options.sha256)
            if options.action == "verify" and options.commit is not None:
                from scripts.release_commit import verify_commit

                verify_commit(ROOT, options.commit, manifest["source_files"])
                print(f"Matched {len(manifest['source_files'])} files to commit {options.commit}")
            if options.action == "load":
                docker("image", "load", "--input", str(options.release / "images.tar"))
                inspect_images(manifest)
            print("Verified release " + options.sha256)
            print(
                json.dumps(
                    {"source_id": manifest["source_id"], "images": manifest["images"]}, indent=2
                )
            )
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Release operation failed: {error}\n")


if __name__ == "__main__":
    main()
