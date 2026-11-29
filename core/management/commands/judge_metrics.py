"""Read-only operational aggregates for installed sites."""

import json
from datetime import timedelta
from math import floor

from django.core.management.base import BaseCommand
from django.db.models import Case, Count, Max, Min, Q, Value, When
from django.utils import timezone

from core.models import GPUDevice, QueueLock, Submission, WorkerHealth
from core.queue import CPU_HEARTBEAT_CLOCK_SKEW
from core.resources import BUDGET_POLICY, GPU_BUDGET_POLICY

WINDOW = timedelta(hours=1)


def seconds_since(now, timestamp):
    return floor((now - timestamp).total_seconds()) if timestamp is not None else None


def queue_metrics(now):
    queued = Q(status=Submission.Status.QUEUED)
    running = Q(status=Submission.Status.RUNNING)
    finished = Q(status=Submission.Status.FINISHED)
    platform_error = finished & Q(verdict="internal_error")
    queues = {
        name: {
            "queued": 0,
            "running": 0,
            "oldest_queued_seconds": None,
            "finished": 0,
            "internal_errors": 0,
            "internal_error_fraction": None,
            "internal_errors_by_execution": {"before_start": 0, "after_start": 0, "unknown": 0},
        }
        for name in ("cpu", "gpu", "unclassified")
    }
    rows = (
        Submission.objects.filter(
            queued | running | (finished & Q(finished_at__range=(now - WINDOW, now)))
        )
        .order_by()
        .values(
            lane=Case(
                When(budget_policy=BUDGET_POLICY, then=Value("cpu")),
                When(budget_policy=GPU_BUDGET_POLICY, then=Value("gpu")),
                default=Value("unclassified"),
            )
        )
        .annotate(
            queued=Count("pk", filter=queued),
            running=Count("pk", filter=running),
            oldest=Min("created_at", filter=queued),
            finished=Count("pk", filter=finished),
            internal_errors=Count("pk", filter=platform_error),
            errors_after_start=Count("execution_started_at", filter=platform_error),
        )
    )
    for row in rows:
        lane = row.pop("lane")
        row["oldest_queued_seconds"] = seconds_since(now, row.pop("oldest"))
        row["internal_error_fraction"] = (
            row["internal_errors"] / row["finished"] if row["finished"] else None
        )
        phases = queues[lane]["internal_errors_by_execution"]
        phases["after_start"] = row.pop("errors_after_start")
        # Legacy submissions never recorded the execution boundary.
        without_marker = "unknown" if lane == "unclassified" else "before_start"
        phases[without_marker] = row["internal_errors"] - phases["after_start"]
        queues[lane].update(row)
    return queues


def heartbeat_metrics(query, now, clock_skew, **aggregates):
    latest_allowed = now + clock_skew
    summary = query.aggregate(
        records=Count("pk"),
        latest=Max("checked_at", filter=Q(checked_at__lte=latest_allowed)),
        future_heartbeats=Count("pk", filter=Q(checked_at__gt=latest_allowed)),
        **aggregates,
    )
    summary["latest_heartbeat_age_seconds"] = seconds_since(now, summary.pop("latest"))
    return summary


class Command(BaseCommand):
    help = "Report aggregate queue, worker heartbeat and last-hour failure metrics as JSON."

    def handle(self, *args, **options):
        now = timezone.now()
        report = {
            "observed_at": now.isoformat(),
            "window_seconds": int(WINDOW.total_seconds()),
            "paused": QueueLock.objects.filter(pk=1, pause_token__isnull=False).exists(),
            "queues": queue_metrics(now),
            "cpu": heartbeat_metrics(WorkerHealth.objects, now, CPU_HEARTBEAT_CLOCK_SKEW),
            "gpu": heartbeat_metrics(
                GPUDevice.objects,
                now,
                timedelta(0),
                reservations=Count("pk", filter=Q(job_id__isnull=False)),
                quarantined=Count("pk", filter=Q(state=GPUDevice.State.QUARANTINED)),
            ),
        }
        self.stdout.write(json.dumps(report, sort_keys=True))
