"""Fixed maintenance program sent to the verified Web image for an isolated database copy."""

import hashlib
import json
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from urllib.parse import quote

from core.compose_bootstrap import Bootstrap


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
            raw = json.dumps(
                db._signature(site.name), sort_keys=True, separators=(",", ":")
            ).encode()
            result["data_sha256"] = hashlib.sha256(raw).hexdigest()
            if expected_data and result["data_sha256"] != expected_data:
                raise ValueError(
                    "The restored application data differs from the expected snapshot."
                )
        if role == "target":
            db.grant(site.name)
            db._verify_permissions(site.name, connected=True)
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
