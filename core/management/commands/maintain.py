from datetime import timedelta

from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from core.models import RateBucket, WorkerHealth
from core.queue import CPU_HEARTBEAT_CLOCK_SKEW, expire_jobs


class Command(BaseCommand):
    help = "Expire abandoned jobs and remove expired rate/session state. Schedule once a minute."

    def add_arguments(self, parser):
        parser.add_argument(
            "--web-only",
            action="store_true",
            help="Clean up submissions, sessions and rate limits using the Web database role.",
        )

    def handle(self, *args, **options):
        expire_jobs()
        now = timezone.now()
        RateBucket.objects.filter(expires_at__lt=now).delete()
        Session.objects.filter(expire_date__lt=now).delete()
        if not options.get("web_only"):
            WorkerHealth.objects.filter(
                Q(checked_at__lt=now - timedelta(minutes=1))
                | Q(checked_at__gt=now + CPU_HEARTBEAT_CLOCK_SKEW),
                ready=True,
            ).update(ready=False)
        self.stdout.write("Maintenance complete.")
