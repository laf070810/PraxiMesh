from django.core.management.base import BaseCommand, CommandError

from core.content import ContentError, load_catalog


class Command(BaseCommand):
    help = "Validate content without executing any reference or user code."

    def add_arguments(self, parser):
        parser.add_argument("path", nargs="?", help="Full package (default: the reviewed catalog)")

    def handle(self, *args, **options):
        try:
            data = load_catalog(options["path"])
        except (ContentError, ValueError, OSError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            f"Valid: {len(data['nodes'])} nodes, {len(data['problems'])} problems. References and required DAG checked; code not executed."
        )
