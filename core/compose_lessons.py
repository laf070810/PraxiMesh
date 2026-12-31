"""Run the frozen content extension command only on a ready PostgreSQL Compose site."""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from core.compose_bootstrap import MAX_SPEC, Bootstrap
from core.lesson_packs import PACKS, arguments
from scripts.deploy_database import DeploymentDatabaseError


def on_ready_site(site, packs, *, apply=False):
    if not packs or not set(packs).issubset(PACKS) or len(packs) != len(set(packs)):
        raise ValueError("Unknown or duplicate lesson")
    with site.state.locked(), site.database.operation_lock():
        if not site.state.check() or site.journal() != ("ready", len(site.commands())):
            raise DeploymentDatabaseError("Expected a ready installation")
        site.database.require_owned(site.name)
        site.database._require_roles()
        site.database._verify_permissions(site.name, connected=True)
        site.manage(("migrate", "--check", "--noinput"))
        command = ["content_extend", *packs]
        if apply:
            command.append("--apply")
        # Bootstrap.manage discards both output streams. Its exact source is
        # checked against earlier installations before any maintenance action.
        with tempfile.TemporaryDirectory(prefix="praximesh-lessons-") as private:
            report = Path(private) / "lessons.json"
            site.manage((*command, "--output", str(report)))
            return json.loads(report.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    arguments(parser)
    options = parser.parse_args()
    try:
        encoded = os.environ.get("PRAXIMESH_COMPOSE_BOOTSTRAP", "")
        if not 1 <= len(encoded.encode()) <= MAX_SPEC:
            raise ValueError("Prepared bootstrap settings are required")
        site = Bootstrap(json.loads(encoded))
        report = on_ready_site(site, options.packs, apply=options.apply)
    except Exception:
        sys.exit(
            "Could not verify the installation or add the selected lessons. Check the catalog and preview again."
        )
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
