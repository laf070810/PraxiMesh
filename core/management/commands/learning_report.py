"""Print an operator-only learning report without writing a snapshot."""

import json

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from learning.report import InvalidMonth, learning_report


class Command(BaseCommand):
    help = "Print site-wide practice, feedback, judging and review totals for a UTC month."

    def add_arguments(self, parser):
        parser.add_argument("--month", required=True, help="Current or past UTC month (YYYY-MM)")
        parser.add_argument(
            "--paths-now",
            action="store_true",
            help="Also check current path enrollments against all past passing submissions.",
        )

    def handle(self, *args, **options):
        try:
            result = learning_report(
                options["month"], now=timezone.now(), paths_now=options["paths_now"]
            )
        except InvalidMonth as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, sort_keys=True, allow_nan=False))
