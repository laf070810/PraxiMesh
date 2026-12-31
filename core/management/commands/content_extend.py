import json

from django.core.management.base import BaseCommand, CommandError

from core.lesson_packs import arguments, extend


class Command(BaseCommand):
    help = "Preview or add reviewed lessons without replacing the site's existing catalog."

    def add_arguments(self, parser):
        arguments(parser)

    def handle(self, *args, **options):
        try:
            result = extend(options["packs"], apply=options["apply"])
        except (ValueError, OSError) as exc:
            raise CommandError(str(exc)) from exc
        return json.dumps(result, sort_keys=True)
