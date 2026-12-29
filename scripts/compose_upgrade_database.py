"""Fixed maintenance program sent to the verified Web image for an isolated database copy."""

import hashlib
import json
import os
import re
import sys
from contextlib import redirect_stderr, redirect_stdout
from urllib.parse import quote

from psycopg import sql

from core.compose_bootstrap import Bootstrap, validate_spec

PASSWORDS = ("owner_password", "web_password", "worker_password")


def replacement_spec(spec, credentials):
    """A restore may replace secrets, never the site, roles or application identity."""
    if not isinstance(credentials, dict) or set(credentials) != {*PASSWORDS, "application_secret"}:
        raise ValueError("Invalid replacement credential fields.")
    previous = {spec["application_secret"], *(spec["database"][k] for k in PASSWORDS)}
    if (
        not all(
            isinstance(v, str) and re.fullmatch(r"[a-zA-Z0-9_-]{64,128}", v)
            for v in credentials.values()
        )
        or len(set(credentials.values())) != len(credentials)
        or previous.intersection(credentials.values())
    ):
        raise ValueError("Expected distinct new installation secrets.")
    return validate_spec(
        {
            **spec,
            "database": {**spec["database"], **{k: credentials[k] for k in PASSWORDS}},
            "application_secret": credentials["application_secret"],
        }
    )


def rotate_database(site, credentials):
    """Update the private bootstrap binding and all three roles in one transaction."""
    db = site.database
    db._require_operation_lock()
    replacement = Bootstrap(replacement_spec(site.spec, credentials))
    replacement.database.host, replacement.database.port = db.host, db.port
    with db._connect("postgres") as control:
        updated = control.execute(
            sql.SQL(
                "UPDATE {}.installation SET configuration=%s WHERE id=1 AND configuration=%s "
                "AND database_name=%s AND phase='ready' AND completed_steps=%s"
            ).format(sql.Identifier(site.schema)),
            (replacement.digest, site.digest, site.name, len(site.commands())),
        )
        if updated.rowcount != 1:
            raise ValueError("Original bootstrap binding changed during recovery.")
        roles = {**db.roles, "owner": db.config["owner_user"]}
        for role, name in roles.items():
            # Let libpq build a SCRAM verifier. Never put a plaintext password in SQL.
            verifier = control.pgconn.encrypt_password(
                credentials[role + "_password"].encode(), name.encode(), b"scram-sha-256"
            ).decode("ascii")
            control.execute(
                sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                    sql.Identifier(name), sql.Literal(verifier)
                )
            )
        db._require_operation_lock()
    return replacement


def data_digest(db, name):
    raw = json.dumps(db._signature(name), sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def migration_state():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    executor = MigrationExecutor(connection)
    loader = executor.loader
    loader.check_consistent_history(connection)
    recorded = set(executor.recorder.applied_migrations())
    known = set(loader.disk_migrations)
    for item in loader.replacements.values():
        known.update(item.replaces)
    if recorded - known:
        raise ValueError("Database contains migrations absent from the frozen application.")
    pending = executor.migration_plan(loader.graph.leaf_nodes())
    return sorted([app, migration] for app, migration in recorded), pending


def maintain(role, request):
    import django
    from django.core.management import call_command
    from django.db import connections

    if role not in {"source", "target"}:
        raise ValueError("Unknown maintenance command.")
    credentials = request.get("restore_credentials")
    if credentials is not None and (
        role != "target" or not request.get("expected_target_data_sha256")
    ):
        raise ValueError("Rotation requires an unchanged restore target.")
    site = Bootstrap(request["spec"])
    db = site.database
    db.host = "127.0.0.1"
    original = db.config
    owner = quote(original["owner_user"], safe="")
    password = quote(original["owner_password"], safe="")
    os.environ.update(
        DJANGO_SETTINGS_MODULE="praximesh.settings",
        PRAXIMESH_MODE="local",
        DATABASE_URL=f"postgresql://{owner}:{password}@127.0.0.1:5432/{site.name}",
        DB_SSLMODE="disable",
        APP_SECRET_KEY=request["web_secret"],
        JUDGE_ENABLED="0",
        JUDGE_GPU_DEVICES="",
        COACHING_ENABLED="0",
    )
    django.setup()
    with db.operation_lock():
        with db._connect("postgres") as control:
            identity = control.execute(
                "SELECT system_identifier::text, to_regnamespace(%s) IS NOT NULL "
                "FROM pg_control_system()",
                (site.schema,),
            ).fetchone()
        if identity != (request["system_identifier"], True):
            raise ValueError("Restored cluster or installation identity differs.")
        if site.journal() != ("ready", len(site.commands())):
            raise ValueError("Original database initialization must be complete.")
        db.require_owned(site.name)
        db._require_roles()
        if role == "source":
            with db._connect("postgres") as control:
                access = {
                    control.execute(
                        "SELECT has_database_privilege(%s,%s,'CONNECT')", (user, site.name)
                    ).fetchone()[0]
                    for user in db.roles.values()
                }
            if len(access) != 1:
                raise ValueError("Runtime CONNECT privileges differ.")
            db._verify_permissions(site.name, connected=access.pop())
        db.freeze(site.name)
        before, pending = migration_state()
        if role == "target":
            if before != request["previous_migrations"]:
                raise ValueError("Source migration history changed before upgrade.")
            call_command("migrate", interactive=False, verbosity=0)
            after, pending = migration_state()
            if not set(map(tuple, before)) <= set(map(tuple, after)):
                raise ValueError("Migration discarded original history.")
        else:
            after = before
        if pending:
            raise ValueError("Frozen application and recorded migration state differ.")
        connections.close_all()
        result = {"database": site.name, "migrations": after}
        expected_data = request.get(
            "expected_data_sha256" if role == "source" else "expected_target_data_sha256"
        )
        if expected_data or request.get("compare_data"):
            result["data_sha256"] = data_digest(db, site.name)
            if expected_data and result["data_sha256"] != expected_data:
                raise ValueError(
                    "The restored application data differs from the expected snapshot."
                )
        if role == "target":
            db.grant(site.name)
            db._verify_permissions(site.name, connected=True)
            if credentials is not None:
                if before != after:
                    raise ValueError("Restore changed the migration history.")
                replacement = rotate_database(site, credentials)
    if credentials is not None:
        updated = replacement.database
        with updated.operation_lock():
            if replacement.journal() != ("ready", len(replacement.commands())):
                raise ValueError("Missing restored bootstrap binding.")
            updated.require_owned(site.name)
            updated._require_roles()
            updated._verify_permissions(site.name, connected=True)
            if data_digest(updated, site.name) != expected_data:
                raise ValueError("Rotating credentials changed application data.")
            result["rotated_configuration_sha256"] = replacement.digest
    return result


if __name__ == "__main__":
    try:
        with open(os.devnull, "w") as muted, redirect_stdout(muted), redirect_stderr(muted):
            report = maintain(sys.argv[1], json.load(sys.stdin))
        print(json.dumps(report))
    except Exception as error:
        # Tracebacks, SQL and exception messages may contain site credentials.
        print("Frozen database maintenance failed (" + type(error).__name__ + ").", file=sys.stderr)
        sys.exit(1)
