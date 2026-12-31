import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.lesson_packs import arguments, extend


class Command(BaseCommand):
    help = "Preview or add reviewed lessons without replacing the site's existing catalog."

    def add_arguments(self, parser):
        arguments(parser)
        parser.add_argument("--output", type=Path, help="Write the plan to a new JSON file")

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            result = extend(options["packs"], apply=options["apply"])
            report = json.dumps(result, sort_keys=True)
            if options["output"]:
                with options["output"].open("x", encoding="utf-8") as stream:
                    stream.write(report + "\n")
                return
        except (ValueError, OSError) as exc:
            raise CommandError(str(exc)) from exc
        return report
