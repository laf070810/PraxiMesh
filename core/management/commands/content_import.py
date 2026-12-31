from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.content import ContentError, import_package, load_catalog


class Command(BaseCommand):
    help = "Atomically publish a complete reviewed content package. Missing IDs are withdrawn."

    def add_arguments(self, parser):
        parser.add_argument("path", nargs="?", help="Full package (default: the reviewed catalog)")
        parser.add_argument(
            "--translations", help="Trusted translation package, imported in the same transaction"
        )

    def handle(self, *args, **options):
        try:
            with transaction.atomic():
                import_package(load_catalog(options["path"]))
                if options["translations"]:
                    from localization.packages import import_translations, load_translations

                    path = Path(options["translations"])
                    import_translations(load_translations(path))
                    if (
                        options["path"] is None
                        and path.resolve() == (settings.CONTENT_ROOT / "en.json").resolve()
                    ):
                        for supplement in (
                            "en-paths.json",
                            "candidates/cuda-en.json",
                            "candidates/numpy-attention-en.json",
                            "candidates/cuda-optimization-en.json",
                            "candidates/observatory-en.json",
                            "candidates/tiny-network-en.json",
                        ):
                            import_translations(
                                load_translations(settings.CONTENT_ROOT / supplement)
                            )
        except (ContentError, ValueError, OSError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("Content imported atomically; existing revisions preserved.")
