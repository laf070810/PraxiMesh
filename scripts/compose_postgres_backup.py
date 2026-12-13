"""Back up one prepared Compose site's PostgreSQL cluster to a private tar file."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.compose_bootstrap import Bootstrap  # noqa: E402
from judge.container_journal import private  # noqa: E402
from judge.container_service import HEX_ID, LocalEngine  # noqa: E402
from scripts.compose_recovery_record import (  # noqa: E402
    RecoveryRecordError,
    verify_location,
    write_record,
)
from scripts.deploy_database import loopback_port, write_private_backup  # noqa: E402
from scripts.prepare_compose import read_private  # noqa: E402
from scripts.production_acceptance import POSTGRES  # noqa: E402

# All writes are inside an automatically removed, network-isolated PostgreSQL
# container. Verify the exact bytes there before unpacking or opening the copy.
VERIFY_BACKUP = """
set -eu
umask 077
for executable in tar sha256sum pg_verifybackup pg_waldump pg_ctl psql; do
    command -v "$executable" >/dev/null || exit 15
done
if [ "${2:-}" = install ]; then
    existing=$(ls -A "$PGDATA") || exit 17
    [ -z "$existing" ] || exit 17
fi
work=$(mktemp -d "$PGDATA/verify.XXXXXXXX")
cat > "$work/cluster.tar"
printf '%s  %s\\n' "$1" "$work/cluster.tar" | sha256sum -c - >/dev/null || exit 10
mkdir "$work/data"
tar -xf "$work/cluster.tar" -C "$work/data" || exit 11
rm "$work/cluster.tar"
pg_verifybackup "$work/data" >/dev/null || exit 12
printf 'local all postgres peer\\n' > /tmp/verify-pg_hba.conf
pg_ctl -D "$work/data" -l /tmp/verify-postgres.log -w -t 60 -o \
  "-c listen_addresses='' -c unix_socket_directories=/tmp -c hba_file=/tmp/verify-pg_hba.conf -c default_transaction_read_only=on" start >/dev/null || exit 13
export PGHOST=/tmp PGUSER=postgres
database=$(psql -XqAtw -d postgres -c "SELECT min(datname::text) FROM pg_database
  WHERE datname NOT IN ('postgres','template0','template1')
  HAVING count(*)=1 AND bool_and(datname ~ '^px_c[0-9a-f]{12}_[0-9a-f]{12}$')")
[ -n "$database" ] || exit 14
prefix=${database%_*}
instance=${prefix#px_}
site=$(psql -XqAtw -d postgres -v ON_ERROR_STOP=1 -v schema="px_bootstrap_$instance" -v db="$database" <<'SQL'
SELECT (regexp_match(obj_description(n.oid,'pg_namespace'), '^praximesh compose bootstrap v1 site=([0-9a-f]{32})$'))[1]
FROM pg_namespace n, :"schema".installation i
WHERE n.nspname=:'schema' AND pg_get_userbyid(n.nspowner)=current_user
  AND i.id=1 AND i.phase='ready' AND i.database_name=:'db' AND i.configuration ~ '^[0-9a-f]{64}$';
SQL
) || exit 14
[ -n "$site" ] || exit 14
psql -XqAtw --dbname="$database" -v ON_ERROR_STOP=1 -v site="$site" -v instance="$instance" <<'SQL' || exit 14
SELECT json_build_object('system_identifier', (SELECT system_identifier::text FROM pg_control_system()),
    'site', :'site',
    'database', current_database(), 'read_only', current_setting('transaction_read_only')='on',
    'migrations', (SELECT count(*) FROM django_migrations), 'users', (SELECT count(*) FROM auth_user),
    'problems', (SELECT count(*) FROM core_problem), 'drafts', (SELECT count(*) FROM core_draft),
    'submissions', (SELECT count(*) FROM core_submission))
FROM pg_database d WHERE d.datname=current_database() AND pg_get_userbyid(d.datdba)=current_user
  AND shobj_description(d.oid,'pg_database')='praximesh deployment v1 instance='||:'instance'||' site='||:'site'||' object=database'
  AND has_table_privilege('px_'||:'instance'||'_web','auth_user','SELECT')
  AND NOT has_table_privilege('px_'||:'instance'||'_worker','auth_user','SELECT');
SQL
if [ "${2:-}" = install ] || [ "${2:-}" = idle ]; then
    # Never transfer queued code or a physical reservation to a fresh controller.
    idle=$(psql -XqAtw --dbname="$database" -v ON_ERROR_STOP=1 <<'SQL'
SELECT NOT EXISTS (SELECT 1 FROM public.core_submission WHERE status IN ('queued','running'))
   AND NOT EXISTS (SELECT 1 FROM public.core_gpudevice
                   WHERE job_id IS NOT NULL OR reservation_token IS NOT NULL);
SQL
    ) || exit 18
    [ "$idle" = t ] || exit 18
fi
pg_ctl -D "$work/data" -w -m fast stop >/dev/null
if [ "${2:-}" = keep ] || [ "${2:-}" = install ]; then
    [ ! -e "$PGDATA/cluster" ] && mv "$work/data" "$PGDATA/cluster" && rmdir "$work" || exit 16
fi
"""


class BackupError(ValueError):
    """Operator-facing diagnostic containing only fixed text."""


def postgres_instance(engine, spec, generation=None):
    project = generation["project"] if generation else "px-" + spec["instance"]
    name = project + "-postgres" if generation else spec["database"]["container"]
    container = json.loads(engine.run("container", "inspect", name).stdout)[0]
    identifier = container["Id"]
    volume_name = generation["postgres"]["volume"] if generation else project + "-database"
    labels = container["Config"]["Labels"]
    destination = "/var/lib/postgresql/data"
    mounts = container["Mounts"]
    image = json.loads(engine.run("image", "inspect", "--format", "{{json .Id}}", POSTGRES).stdout)
    if (
        not re.fullmatch(r"[0-9a-f]{64}", identifier)
        or container["Name"] != "/" + name
        or not container["State"]["Running"]
        or container["State"]["Restarting"]
        or container["State"]["Paused"]
        or container["Image"] != image
        or container["Config"]["Image"] != POSTGRES
        or labels.get("com.docker.compose.project") != project
        or labels.get("com.docker.compose.service") != "postgres"
        or labels.get("org.praximesh.site") != spec["site_id"]
        or labels.get("org.praximesh.role") != "postgres"
        or len(mounts) != 1
        or mounts[0]["Destination"] != destination
        or mounts[0]["Type"] != "volume"
        or mounts[0]["Name"] != volume_name
    ):
        raise BackupError("The running PostgreSQL container differs from this installation.")
    volume = json.loads(engine.run("volume", "inspect", volume_name).stdout)[0]
    if volume["Name"] != volume_name or mounts[0]["Source"] != volume["Mountpoint"]:
        raise BackupError("The PostgreSQL volume differs from this installation.")
    if generation:
        keeper = generation["postgres"]
        retained, state = recovery_volume(engine, keeper["container"], keeper["name"])
        users = (
            engine.run("ps", "-aq", "--no-trunc", "--filter", "volume=" + volume_name)
            .stdout.decode()
            .split()
        )
        if (
            retained != volume_name
            or state["Status"] != "exited"
            or state["ExitCode"] != 0
            or state["StartedAt"] != keeper["started"]
            or sorted(users) != sorted((identifier, keeper["container"]))
        ):
            raise BackupError(
                "The active PostgreSQL generation or its original volume holder changed."
            )
    elif (
        volume["Labels"].get("org.praximesh.site") != spec["site_id"]
        or volume["Labels"].get("com.docker.compose.project") != project
    ):
        raise BackupError("The PostgreSQL volume differs from this installation.")
    port = loopback_port(engine.run("port", identifier, "5432/tcp").stdout.decode())
    return identifier, container["State"]["StartedAt"], port


def cluster_identity(site):
    if not site.state.check() or site.journal() != ("ready", len(site.commands())):
        raise BackupError("The original database initialization must be complete.")
    with site.database.connection(site.name) as connection:
        databases = {row[0] for row in connection.execute("SELECT datname FROM pg_database")}
        if databases != {"postgres", "template0", "template1", site.name}:
            raise BackupError("Physical backup requires a dedicated installation cluster.")
        return str(
            connection.execute("SELECT system_identifier FROM pg_control_system()").fetchone()[0]
        )


def copy_cluster(engine, identifier, database, timeout, target):
    with tempfile.TemporaryDirectory(prefix="px-backup-client-") as client:
        command = [
            "docker",
            "--config",
            client,
            "--host",
            "unix://" + str(engine.path),
            "exec",
            "--env",
            "PGPASSWORD",
            identifier,
            "timeout",
            "-s",
            "TERM",
            "-k",
            "5",
            str(timeout),
            "pg_basebackup",
            "--host=127.0.0.1",
            "--port=5432",
            "--username=" + database["owner_user"],
            "--no-password",
            "--format=tar",
            "--pgdata=-",
            "--wal-method=fetch",
            "--manifest-checksums=SHA256",
            "--checkpoint=fast",
        ]
        engine.check_socket()
        result = subprocess.run(
            command,
            env={
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "PGPASSWORD": database["owner_password"],
            },
            stdin=subprocess.DEVNULL,
            stdout=target,
            stderr=subprocess.DEVNULL,
            timeout=timeout + 10,
        )
    if result.returncode == 127:
        raise BackupError(
            "The pinned PostgreSQL container is missing its backup tools. Check its image cache."
        )
    if result.returncode:
        raise BackupError("PostgreSQL physical backup did not finish.")


def prepared_installation(state):
    if not state.is_absolute() or state.resolve() != state:
        raise BackupError("Use the original absolute private installation directory.")
    private(state.lstat(), directory=True)
    original = read_private(state / "installation.json")
    completed = json.loads(read_private(state / "prepared.json"))
    saved = json.loads(original)
    if (
        saved["schema"] != 1
        or saved["state"] != str(state)
        or completed != {"schema": 1, "installation": hashlib.sha256(original).hexdigest()}
    ):
        raise BackupError("The original completed installation is required.")
    return saved, original, completed


def backup(state, output, timeout, *, recovery_record=None, source=None):
    if not output.is_absolute() or output.is_relative_to(state):
        raise BackupError("Use an absolute original installation and a separate private output.")
    if recovery_record is not None:
        verify_location(recovery_record)
        if recovery_record == output or recovery_record.is_relative_to(state):
            raise BackupError("Keep the recovery record separate from the backup and installation.")
        if os.path.lexists(recovery_record):
            raise BackupError("Choose a new recovery record for this online backup.")
    saved, original, completed = prepared_installation(state)
    from scripts.compose_generation import current_generation

    if os.path.lexists(state / "maintenance.json"):
        raise BackupError("Use the final snapshot of the recorded maintenance operation.")
    nfs = source.nfs if source is not None else None
    selected = nfs.generation if nfs else current_generation
    generation = selected(state, saved)
    engine = LocalEngine(saved["socket"]) if source is None else source.engine
    if source is not None:
        source.check(state, saved, generation)
    elif (
        engine.verify()["ID"] != saved["engine_id"]
        or list(engine.identity) != saved["socket_identity"]
    ):
        raise BackupError("The original Docker daemon and socket are required.")
    site = Bootstrap(saved["bootstrap"], state_directory=state / "bootstrap")
    if nfs:
        from scripts.compose_backup_nfs import BoundBackupState

        site.state = BoundBackupState(nfs, site.digest)
    with site.state.locked():
        if not site.state.check():
            raise BackupError("This installation has no bound PostgreSQL cluster.")
        instance = postgres_instance(engine, site.spec, generation)
        if source is not None and instance != source.observation.postgres:
            raise BackupError("The registered database endpoint changed before backup.")
        site.database.host, site.database.port = "127.0.0.1", instance[2]
        with site.database.operation_lock():
            system_id = cluster_identity(site)
            if source is not None and system_id != source.cluster:
                raise BackupError("The registered PostgreSQL cluster changed.")
            copied = None

            def stream(target):
                nonlocal copied
                copy_cluster(engine, instance[0], site.database.config, timeout, target)
                if source is not None:
                    source.check(state, saved, generation)
                if (
                    postgres_instance(engine, site.spec, generation) != instance
                    or cluster_identity(site) != system_id
                    or selected(state, saved) != generation
                    or os.path.lexists(state / "maintenance.json")
                    or read_private(state / "installation.json") != original
                    or json.loads(read_private(state / "prepared.json")) != completed
                ):
                    raise BackupError("PostgreSQL changed during backup.")
                copied = os.fstat(target.fileno())

            write_private_backup(output, stream)
    descriptor = os.open(output, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as archive:
        if not os.path.samestat(os.fstat(archive.fileno()), copied):
            raise BackupError("Published backup was replaced before its digest was read.")
        digest = hashlib.file_digest(archive, "sha256").hexdigest()
        current = output.stat(follow_symlinks=False)
        if not os.path.samestat(current, copied) or current.st_mtime_ns != copied.st_mtime_ns:
            raise BackupError("Published backup changed while its digest was read.")
    result = {
        "file": str(output),
        "bytes": copied.st_size,
        "sha256": digest,
        "system_identifier": system_id,
        "database": site.name,
        "site": site.spec["site_id"],
    }
    if recovery_record is not None:
        result["recovery_record"] = write_record(
            recovery_record, saved, (generation or saved)["release_sha256"], result
        )
    return result


def recovery_volume(engine, identifier, name):
    container = json.loads(engine.run("container", "inspect", identifier).stdout)[0]
    mounts = [m for m in container["Mounts"] if m["Type"] == "volume"]
    unexpected_mounts = [
        m
        for m in container["Mounts"]
        if m["Type"] != "volume" and (m["Type"] != "tmpfs" or m["Destination"] != "/tmp")
    ]
    if (
        container["Id"] != identifier
        or container["Name"] != "/" + name
        or container["Config"]["Labels"].get("org.praximesh.restore-copy") != name
        or container["Config"]["Image"] != POSTGRES
        or container["Config"]["User"] != "postgres"
        or container["HostConfig"]["NetworkMode"] != "none"
        or not container["HostConfig"]["ReadonlyRootfs"]
        or container["HostConfig"]["AutoRemove"]
        or container["HostConfig"]["Binds"]
        or unexpected_mounts
        or len(mounts) != 1
        or mounts[0]["Destination"] != "/var/lib/postgresql/data"
        or not HEX_ID.fullmatch(mounts[0]["Name"])
    ):
        raise BackupError("The recovery container or its fresh PostgreSQL volume differs.")
    return mounts[0]["Name"], container["State"]


@contextmanager
def verification_command(engine, client, arguments, keep_copy, observe_copy=None):
    docker = ["docker", "--config", client, "--host", "unix://" + str(engine.path)]
    if not keep_copy:
        yield [*docker, "run", "--rm", *arguments], {}
        return
    name = "px-pg-restore-" + uuid.uuid4().hex
    if observe_copy:
        observe_copy(name, None, None)
    print("Creating isolated recovery container " + name, file=sys.stderr, flush=True)
    created = engine.run(
        "create",
        "--name",
        name,
        "--label",
        "org.praximesh.restore-copy=" + name,
        *arguments,
        "keep",
    )
    identifier = created.stdout.decode("ascii").strip()
    if not HEX_ID.fullmatch(identifier):
        raise BackupError("Docker did not return the new recovery container ID.")
    volume, state = recovery_volume(engine, identifier, name)
    if state["Status"] != "created":
        raise BackupError("The new recovery container was already started.")
    kept = {"container": identifier, "volume": volume, "pgdata": "/var/lib/postgresql/data/cluster"}
    if observe_copy:
        observe_copy(name, identifier, volume)
    print(f"Recovery container {identifier}, volume {volume}", file=sys.stderr, flush=True)
    try:
        yield [*docker, "start", "--attach", "--interactive", identifier], kept
        actual, state = recovery_volume(engine, identifier, name)
        if actual != volume or state["Status"] != "exited" or state["ExitCode"] != 0:
            raise BackupError("The verified recovery container did not exit cleanly.")
    except BaseException:
        # Docker refuses removal of a running container. Never force an ambiguous copy.
        try:
            actual, state = recovery_volume(engine, identifier, name)
            if actual == volume and state["Status"] in {"created", "exited"}:
                engine.run("container", "rm", "--volumes", identifier)
            else:
                print("Recovery container retained: " + identifier, file=sys.stderr)
        except Exception:
            print("Check the original recovery container: " + identifier, file=sys.stderr)
        raise


def verification_result(result):
    errors = {
        10: "Backup bytes differ from the trusted SHA-256.",
        11: "The archive could not be unpacked.",
        12: "PostgreSQL backup manifest or WAL verification failed.",
        13: "The isolated PostgreSQL copy did not start.",
        14: "The restored application database could not be read.",
        15: "The pinned PostgreSQL image is missing its verification tools. Check its image cache.",
        16: "The verified cluster could not be kept in its new volume.",
        17: "The destination database volume must be empty.",
        18: "Check pending submissions and device reservations before restoring this site.",
    }
    if result.returncode:
        raise BackupError(
            errors.get(result.returncode, "Isolated backup verification did not finish.")
        )
    if not result.stdout.strip():
        raise BackupError("The restored database owner, site marker or role permissions differ.")
    report = json.loads(result.stdout)
    if not report["read_only"] or not re.fullmatch(
        r"px_c[0-9a-f]{12}_[0-9a-f]{12}", report["database"]
    ):
        raise BackupError("The restored cluster lacks a prepared application database.")
    return report


def verify_backup(
    socket,
    path,
    digest,
    timeout,
    *,
    keep_copy=False,
    observe_copy=None,
    expected_engine=None,
    new_volume=None,
    require_idle=False,
):
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise BackupError("Provide the trusted lowercase SHA-256 of the backup.")
    engine = LocalEngine(socket)
    info = engine.verify()
    if expected_engine is not None and (info["ID"], tuple(engine.identity)) != expected_engine:
        raise BackupError("Local verification requires the original Docker daemon and socket.")
    if new_volume is not None and (keep_copy or observe_copy or not expected_engine):
        raise BackupError("Restoring a new volume requires a dedicated destination engine.")
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with (
        os.fdopen(descriptor, "rb") as source,
        tempfile.TemporaryDirectory(prefix="px-verify-client-") as client,
    ):
        info = os.fstat(source.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o600
        ):
            raise BackupError("Use a private regular backup file owned by the current user.")
        arguments = [
            "--interactive",
            "--pull=never",
            "--network=none",
            "--read-only",
            "--user=postgres",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--tmpfs=/tmp:rw,nosuid,nodev,noexec,mode=1777",
            "--memory=512m",
            "--pids-limit=128",
            "--entrypoint=timeout",
            POSTGRES,
            "-s",
            "TERM",
            "-k",
            "5",
            str(timeout),
            "sh",
            "-c",
            VERIFY_BACKUP,
            "verify-backup",
            digest,
        ]
        if new_volume is not None:
            arguments.append("install")
            operation = new_volume.writer(engine, client, arguments, "/var/lib/postgresql/data")
        else:
            if require_idle:
                if keep_copy:
                    raise BackupError("The idle check uses a disposable database copy.")
                arguments.append("idle")
            operation = verification_command(engine, client, arguments, keep_copy, observe_copy)
        with operation as (command, kept):
            engine.check_socket()
            result = subprocess.run(
                command,
                env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
                stdin=source,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=timeout + 15,
            )
            engine.check_socket()
            report = verification_result(result)
    return {**report, "verified": True, "sha256": digest, **kept}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    create = commands.add_parser(
        "create", help="Copy the bound site's dedicated PostgreSQL cluster"
    )
    create.add_argument("--state", type=Path, required=True)
    create.add_argument("--output", type=Path, required=True)
    create.add_argument(
        "--recovery-record", type=Path, help="Save the private application settings for this backup"
    )
    verify = commands.add_parser(
        "verify", help="Restore and read a copy without publishing any ports"
    )
    verify.add_argument("--docker-socket", required=True)
    verify.add_argument("--backup", type=Path, required=True)
    verify.add_argument("--sha256", required=True)
    verify.add_argument(
        "--keep-copy",
        action="store_true",
        help="Keep the verified, stopped PostgreSQL copy in its own container and volume",
    )
    for command in (create, verify):
        command.add_argument(
            "--timeout", type=int, default=900, help="Operation time limit in seconds"
        )
    options = parser.parse_args()
    if options.timeout <= 0:
        parser.error("Choose a positive backup timeout.")
    try:
        if options.action == "create":
            result = backup(
                options.state,
                options.output,
                options.timeout,
                recovery_record=options.recovery_record,
            )
        else:
            result = verify_backup(
                options.docker_socket,
                options.backup,
                options.sha256,
                options.timeout,
                keep_copy=options.keep_copy,
            )
        print(json.dumps(result))
    except (BackupError, RecoveryRecordError) as error:
        print(error, file=sys.stderr)
        return 1
    except Exception as error:
        print(f"Compose database backup failed ({type(error).__name__}).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
