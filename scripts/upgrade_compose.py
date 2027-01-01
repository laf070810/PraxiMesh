"""Rehearse database migrations, maintain a prepared Compose site, and recover its selected release."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.compose_bootstrap import configuration_digest, validate_spec  # noqa: E402
from scripts.compose_generation import current_generation  # noqa: E402
from scripts.compose_gpu_availability import GPUAvailabilityError, add_gpu_wait  # noqa: E402
from scripts.compose_postgres_backup import (  # noqa: E402
    POSTGRES,
    copy_cluster,
    prepared_installation,
    verify_backup,
)
from scripts.compose_recovery_record import (  # noqa: E402
    RecoveryRecordError,
    initial_runtime,
    load_record,
)
from scripts.compose_upgrade_database import replacement_spec  # noqa: E402
from scripts.compose_upgrade_resources import UpgradeError, UpgradeResources, locked_directory  # noqa: E402
from scripts.deploy import atomic_json  # noqa: E402
from scripts.deploy_database import write_private_backup  # noqa: E402
from scripts.prepare_compose import imported_images  # noqa: E402
from scripts.release import image_configs, sha256, verify  # noqa: E402

BRIDGE = Path(__file__).with_name("compose_upgrade_database.py")
ISOLATION = (
    "--pull=never",
    "--read-only",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges",
    "--tmpfs=/tmp:rw,nosuid,nodev,noexec,mode=1777",
    "--memory=512m",
    "--pids-limit=128",
)


def verify_releases(source_directory, source_digest, target_directory, target_digest):
    for path in (source_directory, target_directory):
        if not path.is_absolute() or path.resolve() != path:
            raise UpgradeError("Provide the canonical absolute path to each release.")
    source = verify(source_directory, source_digest)
    if (source_directory, source_digest) == (target_directory, target_digest):
        target = source
    else:
        target = verify(target_directory, target_digest)
    migrations = {
        p: h for p, h in source["source_files"].items() if "/migrations/" in p and p.endswith(".py")
    }
    if not migrations or any(target["source_files"].get(p) != h for p, h in migrations.items()):
        raise UpgradeError("The target changed or removed a source migration.")
    return source, target


def same_frozen_application(first, second):
    """Both manifests have already passed full source, role and layer verification."""
    return (
        all(
            first[name] == second[name]
            for name in ("platform", "source_id", "source_files", "judge")
        )
        and first["payloads"]["source.tar.gz"] == second["payloads"]["source.tar.gz"]
        and first.get("gpu") == second.get("gpu")
        and image_configs(first) == image_configs(second)
    )


def portable_source_runtime(options, source, source_sha256, target):
    directory = getattr(options, "source_runtime_release", None)
    digest = getattr(options, "source_runtime_sha256", None)
    if bool(directory) != bool(digest):
        raise UpgradeError("Supply the source runtime release and its trusted digest together.")
    if directory is not None:
        if not directory.is_absolute() or directory.resolve() != directory:
            raise UpgradeError("Provide the canonical absolute path to the source runtime release.")
        runtime = verify(directory, digest)
        if not same_frozen_application(source, runtime):
            raise UpgradeError(
                "The source runtime does not contain the original frozen application."
            )
        if (runtime["format"] in (3, 4)) != (target["format"] in (3, 4)):
            raise UpgradeError("The source runtime and target need the same Docker image store.")
        return runtime, directory, digest
    if source is target or (source["format"] in (3, 4)) == (target["format"] in (3, 4)):
        return source, options.source_release, source_sha256
    if same_frozen_application(source, target):
        return target, options.release, options.sha256
    raise UpgradeError(
        "Provide the original application's release for the destination image store."
    )


def release_pair(saved, target_directory, target_digest, generation=None):
    active = generation or saved
    source, target = verify_releases(
        Path(active["release"]), active["release_sha256"], target_directory, target_digest
    )
    validate_spec(saved["bootstrap"])
    spec = initial_runtime(saved, source) if not generation else saved["bootstrap"]
    if not generation and (spec["source_id"], spec["release_sha256"], spec["wasi_sha256"]) != (
        source["source_id"],
        saved["release_sha256"],
        source["judge"]["bundle_sha256"],
    ):
        raise UpgradeError("The source release differs from the prepared installation.")
    return source, target


@dataclass(repr=False)
class StageSource:
    bootstrap: dict
    web_secret: str
    directory: Path
    source_release: dict
    target_release: dict
    socket: str
    provenance: dict
    confirm: Callable[[], None]
    cluster: str | None = None
    frozen_data_sha256: str | None = None


def stage_source(options):
    record_path = getattr(options, "recovery_record", None)
    if record_path is not None:
        if options.state is not None:
            raise UpgradeError(
                "Choose either the original installation or a portable recovery record."
            )
        if not options.record_sha256 or not options.source_release or not options.docker_socket:
            raise UpgradeError(
                "Portable recovery requires the record digest, source release and destination socket."
            )
        record = load_record(record_path, options.record_sha256)
        if record["backup_sha256"] != options.backup_sha256:
            raise UpgradeError("The recovery record was written for a different backup.")
        source, target = verify_releases(
            options.source_release, record["release_sha256"], options.release, options.sha256
        )
        spec = record["bootstrap"]
        if record["release_sha256"] == spec["release_sha256"] and (
            source["source_id"] != spec["source_id"]
            or source["judge"]["bundle_sha256"] != spec["wasi_sha256"]
        ):
            raise UpgradeError("The frozen application differs from its original bootstrap.")

        def confirm_record():
            load_record(record_path, options.record_sha256)

        runtime, directory, runtime_sha256 = portable_source_runtime(
            options, source, record["release_sha256"], target
        )
        provenance = {
            "recovery_record_sha256": options.record_sha256,
            "source_release": record["release_sha256"],
        }
        if runtime_sha256 != record["release_sha256"]:
            provenance["source_runtime_release"] = runtime_sha256
        return StageSource(
            bootstrap=spec,
            web_secret=record["web_secret"],
            directory=directory,
            source_release=runtime,
            target_release=target,
            socket=options.docker_socket,
            provenance=provenance,
            confirm=confirm_record,
            cluster=record["system_identifier"],
            frozen_data_sha256=record["data_sha256"],
        )
    if any(
        getattr(options, name, None)
        for name in (
            "record_sha256",
            "source_release",
            "source_runtime_release",
            "source_runtime_sha256",
        )
    ):
        raise UpgradeError("Record and source-release options require a recovery record.")
    saved, original, _ = prepared_installation(options.state)
    generation = current_generation(options.state, saved)
    active = generation or saved
    source, target = release_pair(saved, options.release, options.sha256, generation)

    def confirm_installation():
        if (
            prepared_installation(options.state)[1] != original
            or current_generation(options.state, saved) != generation
        ):
            raise UpgradeError("The source installation changed during migration.")

    return StageSource(
        bootstrap=saved["bootstrap"],
        web_secret=saved["web_secret"],
        directory=Path(active["release"]),
        source_release=source,
        target_release=target,
        socket=options.docker_socket or saved["socket"],
        provenance={
            "installation_sha256": hashlib.sha256(original).hexdigest(),
            "source_release": active["release_sha256"],
        },
        confirm=confirm_installation,
    )


def start_database(resources, restored, timeout):
    resources.volume_users(restored["container"])
    args = [
        *ISOLATION,
        "--network=none",
        "--user=postgres",
        "--volumes-from",
        restored["container"],
        "--stop-signal=SIGINT",
        "--entrypoint=timeout",
    ]
    cmd = [
        "-s",
        "INT",
        "-k",
        "5",
        str(4 * timeout + 150),
        "postgres",
        "-D",
        restored["pgdata"],
        "-c",
        "listen_addresses=127.0.0.1",
        "-c",
        "unix_socket_directories=/tmp",
    ]
    pg = resources.create("postgres", POSTGRES, args, cmd)
    resources.volume_users(restored["container"], pg)
    resources.engine.run("start", pg)
    deadline = time.monotonic() + min(60, timeout)
    while time.monotonic() < deadline:
        if not resources.inspect("postgres")["State"]["Running"]:
            break
        response = resources.engine.run(
            "exec", pg, "pg_isready", "-q", "-h", "127.0.0.1", check=False
        )
        if response.returncode == 0:
            return pg
        time.sleep(0.25)
    raise UpgradeError("The isolated PostgreSQL copy did not open.")


def run_private_command(resources, pg, role, image, request, timeout, program):
    args = [
        *ISOLATION,
        "--interactive",
        "--network=container:" + pg,
        "--user=65532:65532",
        "--entrypoint=timeout",
    ]
    cmd = ["-s", "TERM", "-k", "5", str(timeout), "python", "-c", program, role]
    identifier = resources.create(role, image, args, cmd)
    engine = resources.engine
    with tempfile.TemporaryDirectory(prefix="px-upgrade-client-") as client:
        engine.check_socket()
        result = subprocess.run(
            [
                "docker",
                "--config",
                client,
                "--host",
                "unix://" + str(engine.path),
                "start",
                "--attach",
                "--interactive",
                identifier,
            ],
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
            input=json.dumps(request).encode(),
            capture_output=True,
            timeout=timeout + 15,
        )
        engine.check_socket()
    end = resources.inspect(role)["State"]
    if result.returncode or end["Status"] != "exited" or end["ExitCode"] != 0:
        raise UpgradeError(f"The frozen {role} application failed its private database command.")
    if len(result.stdout) > 256 * 1024:
        raise UpgradeError("Frozen application returned an invalid migration report.")
    return json.loads(result.stdout)


def run_migrations(resources, pg, role, image, request, timeout):
    return run_private_command(resources, pg, role, image, request, timeout, BRIDGE.read_text())


def checked_data_digest(report, expected=None):
    digest = report.get("data_sha256") if isinstance(report, dict) else None
    if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
        raise UpgradeError("The frozen application did not return a valid data digest.")
    if expected is not None and digest != expected:
        raise UpgradeError("The restored application data differs from the expected snapshot.")
    return digest


def stage(options, *, expected_data_sha256=None):
    state, output = options.state, options.output
    if (
        (state and output.is_relative_to(state))
        or not options.backup.is_absolute()
        or options.timeout <= 0
    ):
        raise UpgradeError(
            "Use a separate private output, an absolute backup and a positive timeout."
        )
    if not re.fullmatch("[a-f0-9]{64}", options.backup_sha256):
        raise UpgradeError("Provide the trusted SHA-256 of the source backup.")
    origin = stage_source(options)
    source, target, spec = origin.source_release, origin.target_release, origin.bootstrap
    # This private argument is supplied only by restore_compose, never by the upgrade CLI.
    credentials = getattr(options, "restore_credentials", None)
    copy_spec = spec
    if credentials is not None:
        if state or not origin.cluster or not same_frozen_application(source, target):
            raise UpgradeError("Credential rotation requires a same-application portable restore.")
        copy_spec = replacement_spec(spec, credentials)
    if expected_data_sha256 and origin.frozen_data_sha256 not in {None, expected_data_sha256}:
        raise UpgradeError("The recorded frozen source data digest differs.")
    with locked_directory(output, create=True) as locked:
        resources = UpgradeResources(output, locked, origin.socket)
        engine = resources.engine
        inputs = {
            **origin.provenance,
            "target_release": options.sha256,
            "source_backup": options.backup_sha256,
            "site": spec["site_id"],
        }
        atomic_json(output / "inputs.json", inputs)
        imported_images(engine, source, origin.directory)
        if (origin.directory, inputs.get("source_runtime_release", inputs["source_release"])) != (
            options.release,
            options.sha256,
        ):
            imported_images(engine, target, options.release)
        pending = output / "candidate.partial.tar"
        try:
            restored = verify_backup(
                engine.path,
                options.backup,
                options.backup_sha256,
                options.timeout,
                keep_copy=True,
                observe_copy=resources.observe_restore,
            )
            expected_db = f"px_{spec['instance']}_{spec['generation']}"
            if restored["site"] != spec["site_id"] or restored["database"] != expected_db:
                raise UpgradeError("The backup belongs to a different Compose installation.")
            if origin.cluster is not None and restored["system_identifier"] != origin.cluster:
                raise UpgradeError(
                    "The restored PostgreSQL cluster differs from the recovery record."
                )
            pg = start_database(resources, restored, options.timeout)
            request = {
                "spec": spec,
                "web_secret": origin.web_secret,
                "system_identifier": restored["system_identifier"],
            }
            if expected_data_sha256 or origin.frozen_data_sha256:
                request["expected_data_sha256"] = expected_data_sha256 or origin.frozen_data_sha256
            # An operator can also require unchanged data across an application update.
            compare_data = getattr(options, "require_unchanged_data", False) or (
                origin.cluster is not None
                and (
                    inputs["source_release"] == options.sha256
                    or same_frozen_application(source, target)
                )
            )
            if compare_data:
                request["compare_data"] = True
            before = run_migrations(
                resources, pg, "source", source["images"]["web"], request, options.timeout
            )
            if compare_data:
                request["expected_target_data_sha256"] = checked_data_digest(
                    before, request.get("expected_data_sha256")
                )
            request["previous_migrations"] = before["migrations"]
            if credentials is not None:
                request["restore_credentials"] = credentials
            after = run_migrations(
                resources, pg, "target", target["images"]["web"], request, options.timeout
            )
            if credentials is not None and (
                after.get("rotated_configuration_sha256") != configuration_digest(copy_spec)
                or before["migrations"] != after["migrations"]
            ):
                raise UpgradeError("The restored credentials or migration history differ.")
            if compare_data:
                checked_data_digest(after, request["expected_target_data_sha256"])
            if before["database"] != expected_db or after["database"] != expected_db:
                raise UpgradeError("Frozen application checked a different database.")
            resources.inspect("postgres")
            resources.volume_users(restored["container"], pg)
            write_private_backup(
                pending,
                lambda dest: copy_cluster(engine, pg, copy_spec["database"], options.timeout, dest),
            )
            candidate_digest = sha256(pending)
            verified = verify_backup(engine.path, pending, candidate_digest, options.timeout)
            fields = (
                "database",
                "site",
                "system_identifier",
                "users",
                "drafts",
                "submissions",
                "problems",
            )
            if (
                any(verified[k] != restored[k] for k in fields)
                or restored["migrations"] != len(before["migrations"])
                or verified["migrations"] != len(after["migrations"])
            ):
                raise UpgradeError(
                    "The migrated backup did not preserve the expected site and data."
                )
            origin.confirm()
        finally:
            resources.cleanup()
        # Only the independently restored bytes get a published name. Both links
        # remain identifiable if the process dies before the receipt is committed.
        archive = output / "cluster.tar"
        locked()
        if sha256(pending) != candidate_digest:
            raise UpgradeError("Migrated archive changed after independent verification.")
        os.link(pending, archive)
        result = {
            **inputs,
            "stage": "migrated-copy",
            "backup": str(archive),
            "sha256": candidate_digest,
            "bytes": archive.stat().st_size,
            "system_identifier": verified["system_identifier"],
            "database": expected_db,
            "source_migrations": len(before["migrations"]),
            "target_migrations": len(after["migrations"]),
            "added_migrations": [v for v in after["migrations"] if v not in before["migrations"]],
            "counts": {k: verified[k] for k in ("users", "drafts", "submissions", "problems")},
            "live_cutover": False,
        }
        if compare_data:
            result["data_sha256"] = after["data_sha256"]
        if credentials is not None:
            result["rotated_configuration_sha256"] = after["rotated_configuration_sha256"]
        atomic_json(output / "result.json", result)
        pending.unlink()
        directory_fd = os.open(output, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    upgrade = commands.add_parser(
        "stage", help="Migrate a physical backup into a new verified archive"
    )
    source_options = upgrade.add_mutually_exclusive_group(required=True)
    source_options.add_argument("--state", type=Path)
    source_options.add_argument("--recovery-record", type=Path)
    upgrade.add_argument("--record-sha256", help="Trusted SHA-256 of the private recovery record")
    upgrade.add_argument(
        "--source-release", type=Path, help="Copied original frozen release directory"
    )
    upgrade.add_argument(
        "--source-runtime-release",
        type=Path,
        help="Optional equivalent source application packaged for the destination image store",
    )
    upgrade.add_argument(
        "--source-runtime-sha256", help="Trusted digest of that source runtime release"
    )
    upgrade.add_argument("--backup", required=True, type=Path)
    upgrade.add_argument("--backup-sha256", required=True)
    upgrade.add_argument("--release", required=True, type=Path)
    upgrade.add_argument("--sha256", required=True, help="Trusted SHA-256 of target release.json")
    upgrade.add_argument(
        "--require-unchanged-data",
        action="store_true",
        help="Compare application rows, columns, primary keys and sequences before and after "
        "migration. Use only when the release should leave data unchanged.",
    )
    upgrade.add_argument(
        "--docker-socket", help="Private recovery daemon (default: installation daemon)"
    )
    upgrade.add_argument("--timeout", type=int, default=900)
    cleanup = commands.add_parser(
        "cleanup", help="Remove only this stage's recorded disposable containers and volume"
    )
    for command in (upgrade, cleanup):
        command.add_argument(
            "--output", type=Path, required=True, help="Absolute private stage directory"
        )
    freeze = commands.add_parser(
        "freeze",
        help="Drain and stop the original services and take a verified final database snapshot",
    )
    freeze.add_argument("--state", type=Path, required=True)
    freeze.add_argument(
        "--recovery-record", type=Path, help="Save portable settings for the final snapshot"
    )
    freeze.add_argument(
        "--output", type=Path, required=True, help="New private directory outside the installation"
    )
    freeze.add_argument("--timeout", type=int, default=900)
    freeze.add_argument(
        "--paused-token",
        type=lambda value: str(uuid.UUID(value)),
        help="Preserve an existing admission pause belonging to the operator",
    )
    recover = commands.add_parser(
        "recover",
        help="Restore the source before cutover or finish the selected target after cutover",
    )
    recover.add_argument("--state", type=Path, required=True)
    apply = commands.add_parser(
        "apply", help="Freeze the site and activate a verified release on its migrated data"
    )
    apply.add_argument("--state", type=Path, required=True)
    apply.add_argument(
        "--output",
        type=Path,
        required=True,
        help="New private maintenance directory outside the installation",
    )
    apply.add_argument("--release", type=Path, required=True)
    apply.add_argument(
        "--sha256", required=True, help="Trusted SHA-256 of the target release manifest"
    )
    apply.add_argument("--paused-token", type=lambda v: str(uuid.UUID(v)))
    apply.add_argument("--timeout", type=int, default=900)
    switch = commands.add_parser(
        "switch-gpu", help="Move an existing GPU site to another idle card on this host"
    )
    switch.add_argument("--state", type=Path, default=ROOT / "var/site")
    switch.add_argument("--gpu", required=True, help="Host GPU index or complete physical UUID")
    switch.add_argument(
        "--check-only",
        action="store_true",
        help="Check device occupancy and previous startup records without pausing the site.",
    )
    switch.add_argument("--paused-token", type=lambda v: str(uuid.UUID(v)))
    switch.add_argument("--timeout", type=int, default=900)
    gpu_restart = commands.add_parser(
        "recover-gpu", help="Start only the original exited GPU worker on an open, idle site"
    )
    gpu_restart.add_argument("--state", type=Path, default=ROOT / "var/site")
    gpu_restart.add_argument("--gpu", required=True, help="Original selected index or GPU UUID")
    origin = gpu_restart.add_mutually_exclusive_group(required=True)
    origin.add_argument(
        "--release-record", type=Path, help="Completed upgrade or switch release.json"
    )
    origin.add_argument("--worker-id", help="Original full container ID on a first installation")
    add_gpu_wait(gpu_restart)
    gpu_restart.add_argument(
        "--wait-ready",
        type=int,
        default=0,
        metavar="SECONDS",
        help="After observing the worker running, wait for GPU admission (0-86400, default 0).",
    )
    resume = commands.add_parser(
        "resume", help="Resume a drained current site after checking each actual worker startup"
    )
    resume.add_argument("--state", required=True, type=Path)
    resume.add_argument("--token", required=True, type=lambda value: str(uuid.UUID(value)))
    options = parser.parse_args()
    try:
        if options.action == "stage":
            result = stage(options)
        elif options.action == "recover-gpu":
            from scripts.compose_gpu_restart import recover_gpu

            result = recover_gpu(options)
        elif options.action in {"freeze", "recover", "apply", "resume", "switch-gpu"}:
            from scripts.compose_site_maintenance import maintenance

            result = maintenance(options)
        else:
            with locked_directory(options.output) as locked:
                UpgradeResources(options.output, locked).cleanup()
            result = {"cleaned": True}
        print(json.dumps(result))
    except (UpgradeError, RecoveryRecordError, GPUAvailabilityError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except Exception as error:
        print(f"Compose upgrade {options.action} failed ({type(error).__name__}).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
