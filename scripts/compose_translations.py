"""Publish source-matched translation packages from the prepared Compose bootstrap service."""

import argparse
import json
import os
import sys
from pathlib import Path

from core.compose_bootstrap import MAX_SPEC, Bootstrap
from scripts.deploy_database import DB_OPTIONS


class TranslationUpdateError(ValueError):
    """An operator-facing error safe to display outside the private container."""


def package_path(name):
    root = Path("/translations")
    path = root / name
    if Path(name).is_absolute() or path.suffix != ".json" or path.resolve() != path:
        raise TranslationUpdateError("Select a JSON file under the read-only /translations mount.")
    if not path.is_file():
        raise TranslationUpdateError("A selected translation file is missing.")
    return path


def import_packages(paths):
    from django.db import transaction

    from core.content import ContentError
    from localization.packages import import_translations, load_translations

    counts = {"nodes": 0, "problems": 0}
    with transaction.atomic():
        for path in paths:
            try:
                added = import_translations(load_translations(path))
            except ContentError as error:
                raise TranslationUpdateError(str(error)) from error
            for key in counts:
                counts[key] += added[key]
    return counts


def publish(names):
    paths = [package_path(name) for name in names]
    encoded = os.environ.get("PRAXIMESH_COMPOSE_BOOTSTRAP", "")
    if not encoded or len(encoded) > MAX_SPEC:
        raise TranslationUpdateError("The prepared bootstrap configuration is required.")
    site = Bootstrap(json.loads(encoded))
    with site.state.locked(), site.database.operation_lock():
        if not site.state.check() or site.journal() != ("ready", len(site.commands())):
            raise TranslationUpdateError("The selected installation has not finished bootstrap.")
        site.database.require_owned(site.name)
        site.database._require_roles()
        site.database._verify_permissions(site.name, connected=True)
        site.manage(("migrate", "--check", "--noinput"))
        os.environ.update(
            DJANGO_SETTINGS_MODULE="praximesh.settings",
            PRAXIMESH_MODE="local",
            APP_SECRET_KEY=site.spec["application_secret"],
            DATABASE_URL=site.database.url(site.name, "owner"),
            DB_SSLMODE="disable",
            PGOPTIONS=DB_OPTIONS,
            JUDGE_ENABLED="0",
            JUDGE_GPU_DEVICES="",
            COACHING_ENABLED="0",
        )
        import django

        django.setup()
        return import_packages(paths)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packages", nargs="+", metavar="PACKAGE")
    try:
        counts = publish(parser.parse_args().packages)
    except TranslationUpdateError as error:
        sys.exit(str(error))
    except Exception:
        sys.exit("Could not verify the installation or apply the selected translation files.")
    print(json.dumps(counts))


if __name__ == "__main__":
    main()
