"""Back up stopped SQLite Compose volumes and restore them into a new, unstarted project."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tarfile
from contextlib import ExitStack, contextmanager
from pathlib import Path, PurePosixPath
from typing import NamedTuple

VOLUMES = {"/data": "app-data", "/ai": "ai-credentials"}
DATABASE = "praximesh.sqlite3"
KEY = "preview-secret.key"
HEX = re.compile(r"[0-9a-f]{64}")


class BackupError(ValueError):
    pass


class Container(NamedTuple):
    id: str
    image: str
    started_at: str
    finished_at: str


class FileEntry(NamedTuple):
    uid: int
    gid: int
    mode: int
    sha256: str | None
    valid_key: bool


def docker(*arguments, stdin=None, stdout=subprocess.PIPE):
    result = subprocess.run(
        ["docker", *arguments], stdin=stdin, stdout=stdout, stderr=subprocess.PIPE
    )
    if result.returncode:
        raise BackupError(f"Docker {arguments[0]} failed. Check the selected engine and project.")
    return result.stdout


def project_state(project, *, restore):
    ids = (
        docker("ps", "-aq", "--no-trunc", "--filter", f"label=com.docker.compose.project={project}")
        .decode()
        .split()
    )
    if not ids:
        raise BackupError("Stop the source project or create the restore project first.")
    containers, mounts = {}, {}
    explicit_key = None
    required = "created" if restore else "exited"
    for obj in json.loads(docker("inspect", *ids)):
        labels = obj["Config"]["Labels"]
        role = labels.get("com.docker.compose.service")
        if obj["Id"] not in ids or not re.fullmatch(r"sha256:[0-9a-f]{64}", obj["Image"]):
            raise BackupError(
                "Docker did not return the original container and immutable image IDs."
            )
        if (
            labels.get("com.docker.compose.project") != project
            or role not in {"web", "worker", "tutor"}
            or role in containers
            or obj["State"]["Status"] != required
        ):
            raise BackupError(f"Expected one SQLite container per service, all {required}.")
        containers[role] = Container(
            obj["Id"],
            obj["Image"],
            obj["State"]["StartedAt"],
            obj["State"]["FinishedAt"],
        )
        mounts[role] = {
            m["Destination"]: m["Name"]
            for m in obj["Mounts"]
            if m["Type"] == "volume" and m["Destination"] in VOLUMES
        }
        if role == "web":
            env = dict(item.split("=", 1) for item in obj["Config"]["Env"])
            if env.get("SQLITE_PATH") != "/data/praximesh.sqlite3" or env.get("DATABASE_URL"):
                raise BackupError("Select the default SQLite Compose site.")
            if env.get("APP_SECRET_KEY"):
                if len(env["APP_SECRET_KEY"]) < 50:
                    raise BackupError("The configured application signing key is too short.")
                explicit_key = hashlib.sha256(env["APP_SECRET_KEY"].encode()).hexdigest()
    web = mounts.get("web", {})
    ai = "tutor" in containers
    if (
        set(containers) != ({"web", "worker", "tutor"} if ai else {"web", "worker"})
        or set(web) != (set(VOLUMES) if ai else {"/data"})
        or mounts["worker"] != {"/data": web["/data"]}
        or (ai and mounts["tutor"] != {"/ai": web["/ai"]})
    ):
        raise BackupError(
            "Expected an application volume and, for a local tutor, its credential volume."
        )
    for path, name in web.items():
        volume = json.loads(docker("volume", "inspect", name))[0]
        labels = volume.get("Labels") or {}
        if (
            volume["Name"] != name
            or labels.get("com.docker.compose.project") != project
            or labels.get("com.docker.compose.volume") != VOLUMES[path]
            or docker("ps", "-q", "--filter", "volume=" + name).strip()
        ):
            raise BackupError("The volume must belong to this project and have no running users.")
    return containers, web, explicit_key


def private(path, directory=False):
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise BackupError("Use an owner-only backup directory and owner-only regular backup files.")


def new_file(path):
    return open(path, "x+b", opener=lambda name, flags: os.open(name, flags, 0o600))


def checksum(stream):
    stream.seek(0)
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(block)
    stream.seek(0)
    return digest.hexdigest()


def check_volume_database(stream, image):
    stream.seek(0)
    validator = Path(__file__).with_name("compose_sqlite_check.py").read_text(encoding="utf-8")
    # The temporary disk volume can hold a database larger than /dev/shm.
    # The helper has no site mounts, Docker socket, network or application environment.
    result = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--interactive",
            "--pull=never",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user=65532:65532",
            "--volume=/tmp",
            "--entrypoint=/usr/local/bin/python",
            image,
            "-I",
            "-S",
            "-c",
            validator,
        ],
        stdin=stream,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if result.returncode == 21:
        raise BackupError("Drain evaluation before stopping and backing up the source project.")
    if result.returncode == 22:
        raise BackupError("The SQLite snapshot failed its schema, integrity or foreign key check.")
    if result.returncode:
        raise BackupError("Docker could not complete the SQLite check in the original Web image.")


def inventory(stream, *, empty=False):
    entries = {}
    with tarfile.open(fileobj=stream, mode="r|") as archive:
        for member in archive:
            path = PurePosixPath(member.name)
            name = str(path)
            if (
                path.is_absolute()
                or ".." in path.parts
                or name in entries
                or not (member.isdir() or member.isfile())
            ):
                raise BackupError(
                    "Expected distinct regular files and directories in the volume archive."
                )
            if empty and name != ".":
                raise BackupError("Restore requires entirely empty target volumes.")
            content = None
            valid_key = name == KEY and member.size >= 50 and member.isfile()
            if member.isfile():
                with archive.extractfile(member) as file:
                    digest = hashlib.sha256()
                    while block := file.read(1024 * 1024):
                        digest.update(block)
                        if valid_key:
                            valid_key = block.isascii() and not any(
                                c.isspace() for c in block.decode("ascii")
                            )
                    content = digest.hexdigest()
            entries[name] = FileEntry(member.uid, member.gid, member.mode, content, valid_key)
    if "." not in entries or entries["."].sha256 is not None:
        raise BackupError("Missing volume root in Docker archive.")
    return entries


def private_entry(entries, name):
    row = entries.get(name)
    if (
        not row
        or (row.uid, row.gid) != (65532, 65532)
        or row.mode & 0o077
        or not row.sha256
        or (name == KEY and not row.valid_key)
    ):
        raise BackupError(f"Missing or invalid private volume file: {name}")
    return row.sha256


def stored_signing_key(entries, supplied):
    # An explicitly configured key takes priority over an old volume key.
    # A receiver can fall back to the file only if the application can read it.
    try:
        return private_entry(entries, KEY)
    except BackupError:
        if not supplied:
            raise
        return None


def read_volume(web, path, *, empty=False):
    with subprocess.Popen(
        ["docker", "cp", "-a", f"{web}:{path}/.", "-"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as process:
        try:
            result = inventory(process.stdout, empty=empty)
        finally:
            process.stdout.close()
        if process.wait():
            raise BackupError("Docker could not read the stopped volume.")
        return result


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def backup(project, directory):
    state = project_state(project, restore=False)
    containers, mounts, supplied = state
    directory.mkdir(mode=0o700)
    hashes, stored_key = {}, None
    for path in sorted(mounts):
        name = VOLUMES[path]
        with new_file(directory / (name + ".tar")) as stream:
            docker("cp", "-a", f"{containers['web'].id}:{path}/.", "-", stdout=stream)
            os.fsync(stream.fileno())
            hashes[name] = checksum(stream)
            if path == "/data":
                files = inventory(stream)
                private_entry(files, DATABASE)
                check_volume_database(stream, containers["web"].image)
                stored_key = stored_signing_key(files, supplied)
            else:
                private_entry(inventory(stream), KEY)
    if state != project_state(project, restore=False):
        raise BackupError("Source containers or volumes changed during backup.")
    # The verified manifest doubles as a Compose override for the original
    # image IDs. Compose ignores the extension containing backup metadata.
    info = {
        "services": {role: {"image": container.image} for role, container in containers.items()},
        "x-praximesh-sqlite-backup": {
            "format": 1,
            "source_project": project,
            "archives": hashes,
            "signing_key": supplied or stored_key,
            "stored_key": stored_key,
        },
    }
    raw = (json.dumps(info, sort_keys=True, indent=2) + "\n").encode()
    pending = directory / ".backup.json.tmp"
    with new_file(pending) as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    pending.rename(directory / "backup.json")
    sync_directory(directory)
    sync_directory(directory.parent)
    return hashlib.sha256(raw).hexdigest()


@contextmanager
def reserve_target(web, image):
    # Docker creates this name exclusively across clients of the same engine.
    # The guard has no site mounts and is never started.
    name = "praximesh-sqlite-restore-" + web
    try:
        created = docker(
            "create",
            "--name",
            name,
            "--label",
            "org.praximesh.sqlite-restore.web=" + web,
            "--network",
            "none",
            "--read-only",
            "--entrypoint",
            "/bin/true",
            image,
        )
    except BackupError as error:
        raise BackupError(
            f"Could not reserve the restore target. Check Docker and guard {name}."
        ) from error
    guard = created.decode().strip()
    if not HEX.fullmatch(guard):
        raise BackupError("Could not identify the restore guard.")
    try:
        yield
    finally:
        docker("rm", "--volumes", guard)


def restore(project, directory, expected):
    private(directory, directory=True)
    private(directory / "backup.json")
    raw = (directory / "backup.json").read_bytes()
    if not HEX.fullmatch(expected) or hashlib.sha256(raw).hexdigest() != expected:
        raise BackupError("Backup manifest digest mismatch.")
    manifest = json.loads(raw)
    info = manifest.get("x-praximesh-sqlite-backup") if isinstance(manifest, dict) else None
    if (
        not isinstance(info, dict)
        or type(info.get("format")) is not int
        or info["format"] != 1
        or not isinstance(info.get("archives"), dict)
        or not isinstance(info.get("signing_key"), str)
        or not HEX.fullmatch(info["signing_key"])
        or "stored_key" not in info
    ):
        raise BackupError("Unsupported backup manifest.")
    state = project_state(project, restore=True)
    containers, mounts, supplied = state
    if set(info["archives"]) != {VOLUMES[p] for p in mounts}:
        raise BackupError("Create the target with the same local tutor selection as the backup.")
    if manifest.get("services") != {
        role: {"image": container.image} for role, container in containers.items()
    }:
        raise BackupError("Create the target with the original service images from backup.json.")
    if (supplied or info["stored_key"]) != info["signing_key"]:
        raise BackupError("Supply the original APP_SECRET_KEY when creating the restore project.")
    web = containers["web"].id
    with reserve_target(web, containers["web"].image), ExitStack() as opened:
        volumes = {}
        for path in sorted(mounts):
            name = VOLUMES[path]
            archive = directory / (name + ".tar")
            private(archive)
            stream = opened.enter_context(archive.open("rb"))
            if checksum(stream) != info["archives"][name]:
                raise BackupError(f"Backup archive digest mismatch: {name}")
            files = inventory(stream)
            if path == "/data":
                private_entry(files, DATABASE)
                if stored_signing_key(files, supplied) != info["stored_key"]:
                    raise BackupError(
                        "The archived signing key does not match the backup manifest."
                    )
            else:
                private_entry(files, KEY)
            read_volume(web, path, empty=True)
            volumes[path] = (stream, files)
        if state != project_state(project, restore=True):
            raise BackupError("Target containers or volumes changed before restoring.")
        for path, (stream, files) in volumes.items():
            stream.seek(0)
            docker("cp", "-a", "-", web + ":" + path + "/", stdin=stream)
            if read_volume(web, path) != files:
                raise BackupError(
                    "Restored contents, ownership or permissions differ from the backup."
                )
        if state != project_state(project, restore=True):
            raise BackupError("Target containers or volumes changed during restore.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("backup", "restore"):
        command = commands.add_parser(action)
        command.add_argument("project", help="Existing SQLite Compose project name")
        command.add_argument(
            "directory", type=Path, help="Private backup directory (new for backup)"
        )
        if action == "restore":
            command.add_argument("--sha256", required=True, help="Trusted backup.json SHA-256")
    args = parser.parse_args(argv)
    try:
        if args.action == "backup":
            print("BACKUP_SHA256=" + backup(args.project, args.directory))
        else:
            restore(args.project, args.directory, args.sha256)
            print("Contents and permissions verified. The restore project is still stopped.")
    except (ValueError, OSError, KeyError, tarfile.TarError) as error:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            trace = error.__traceback__
            while trace.tb_next and trace.tb_next.tb_frame.f_code.co_filename == __file__:
                trace = trace.tb_next
            print(
                f"::error file=scripts/compose_sqlite_backup.py,line={trace.tb_lineno}::"
                f"SQLite Compose {args.action} failed at this check.",
                file=sys.stderr,
            )
        parser.exit(1, f"SQLite Compose {args.action} failed: {error}\n")


if __name__ == "__main__":
    main()
