"""Extend a verified functions bundle with the pinned portable NumPy reactor."""

import argparse
import ctypes
import errno
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import stat
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from judge import numpy_wasi as numpy  # noqa: E402
from judge.wasi import WasiSandbox  # noqa: E402
from judge.wasi_policy import BUNDLE_FILES, WASMTIME_VERSION  # noqa: E402
from scripts.fetch_verified import download  # noqa: E402


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def publish_with_links(source, output):
    """Publish a verified bundle on filesystems without no-replace directory renames."""
    output.mkdir(mode=0o700)
    created = [(output, output.lstat())]
    manifest = source / "manifest.json"
    try:
        for path in sorted(source.rglob("*")):
            if path == manifest:
                continue
            destination = output / path.relative_to(source)
            if path.is_dir():
                destination.mkdir(mode=0o755)
                created.append((destination, destination.lstat()))
                destination.chmod(0o755)
            else:
                os.link(path, destination)
                created.append((destination, path.lstat()))
        output.chmod(0o755)
        # Readers require this manifest. Every payload already names the same
        # inode verified in staging, and no link can replace an existing entry.
        os.link(manifest, output / manifest.name)
    except BaseException:
        for path, original in reversed(created):
            try:
                if os.path.samestat(original, path.lstat()):
                    if stat.S_ISDIR(original.st_mode):
                        path.rmdir()
                    else:
                        path.unlink()
            except OSError:
                # Preserve foreign entries, replaced paths, and the original failure.
                continue
        raise
    shutil.rmtree(source)


def publish_directory(source, output):
    rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if rename is None:
        return publish_with_links(source, output)
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    at_fdcwd, no_replace = -100, 1
    if rename(at_fdcwd, os.fsencode(source), at_fdcwd, os.fsencode(output), no_replace) != 0:
        error = ctypes.get_errno()
        if error in (errno.EINVAL, errno.ENOSYS, errno.EOPNOTSUPP):
            return publish_with_links(source, output)
        raise OSError(error, os.strerror(error), output)


def build(base, digest, output, wheel=None):
    import wasmtime

    if (
        sys.platform != "linux"
        or platform.machine() != "x86_64"
        or importlib.metadata.version("wasmtime") != WASMTIME_VERSION
    ):
        raise ValueError("Use the locked Linux x86_64 Wasmtime build environment.")
    if os.path.lexists(output) or output.resolve().is_relative_to(base.resolve()):
        raise ValueError("Use a new output directory outside the original bundle.")
    previous = WasiSandbox(base, digest).verify_bundle()
    if previous["format"] != 3:
        raise ValueError("A verified base Python and JavaScript functions bundle is required.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".numpy-build-", dir=output.parent) as work:
        temp = Path(work)
        target = temp / "bundle"
        if wheel is None:
            wheel = temp / "upstream.whl"
            download(numpy.WHEEL_URL, wheel, numpy.WHEEL_SHA256, maximum=124000000)
        if wheel.stat().st_size != 123032382 or sha256(wheel) != numpy.WHEEL_SHA256:
            raise ValueError("NumPy wheel differs from its pinned release.")
        files = {}
        for name in BUNDLE_FILES:
            dest = target / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(base / name, dest)
            files[name] = sha256(dest)
            if files[name] != previous["files"][name]:
                raise ValueError("Original functions bundle changed while it was copied.")
        with zipfile.ZipFile(wheel) as package:
            for name, (member, size, expected) in numpy.PORTABLE.items():
                info = package.getinfo(member)
                if info.file_size != size:
                    raise ValueError("Invalid portable NumPy artifact size.")
                dest = target / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                with package.open(info) as src, dest.open("xb") as out:
                    shutil.copyfileobj(src, out)
                files[name] = sha256(dest)
                if files[name] != expected:
                    raise ValueError("Invalid portable NumPy artifact digest.")
        cache = target / numpy.CACHE
        with (
            wasmtime.Engine(numpy.numpy_engine_config()) as engine,
            wasmtime.Module.from_file(engine, str(target / "numpy/python.wasm")) as mod,
        ):
            foreign = [
                (item.module, item.name)
                for item in mod.imports
                if item.module != "wasi_snapshot_preview1"
            ]
            if foreign != [("host", "call")]:
                raise ValueError("Unexpected imports in the pinned NumPy reactor.")
            cache.write_bytes(mod.serialize())
        files[numpy.CACHE] = sha256(cache)
        manifest = previous | {
            "format": 4,
            "numpy": numpy.PROFILE,
            "numpy_policy": sha256(ROOT / "judge/numpy_wasi.py"),
            "files": files,
        }
        (target / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
        for path in target.rglob("*"):
            path.chmod(0o755 if path.is_dir() else 0o644)
        target.chmod(0o755)
        manifest_sha = sha256(target / "manifest.json")
        WasiSandbox(target, manifest_sha).verify_bundle()
        publish_directory(target, output)
        return manifest_sha


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--base-sha256", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--wheel", type=Path, help="Local copy of the pinned wheel for offline builds")
    args = p.parse_args()
    print("JUDGE_WASI_SHA256=" + build(args.base, args.base_sha256, args.output, args.wheel))


if __name__ == "__main__":
    main()
