"""Read-only, UTC calendar of one learner's verified formal results."""

from calendar import Calendar
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from typing import NamedTuple
from uuid import UUID

from django.core.paginator import Paginator
from django.utils.dates import WEEKDAYS_ABBR

from core.models import ProblemVersion
from core.result_evidence import evidence_jobs, is_formal_evidence
from localization.presentation import VERDICTS, localized_problem_cards


class Attempt(NamedTuple):
    pk: UUID
    version_id: int
    finished: datetime
    verdict: str
    previous_error: "Attempt | None"


def month_of(day):
    return day.isoformat()[:7]


def _collect(user, start, stop, now):
    # Keep only compact result links. Never retain the job, source or test data.
    by_day = defaultdict(list)
    attempted, passed = set(), set()
    pending = {}
    corrections = []
    jobs = (
        evidence_jobs(user)
        .filter(
            finished_at__gte=datetime.combine(start, time.min, UTC),
            finished_at__lt=datetime.combine(stop, time.min, UTC),
            finished_at__lte=now,
        )
        .order_by("finished_at", "pk")
    )
    for job in jobs.iterator(chunk_size=64):
        if not is_formal_evidence(job):
            continue
        problem = job.version.problem_id
        attempted.add(problem)
        when = job.finished_at.astimezone(UTC)
        # Only the first pass after a failure is a correction. Equal finish
        # times have a stable display order but cannot prove a before/after.
        previous = None
        if job.verdict == "accepted":
            passed.add(problem)
            prior = pending.pop(job.version_id, None)
            if prior and prior.finished < when:
                previous = prior
        entry = Attempt(job.pk, job.version_id, when, job.verdict, previous)
        by_day[when.date()].append(entry)
        if previous:
            corrections.append(entry)
        if job.verdict != "accepted":
            pending[job.version_id] = entry
    return by_day, corrections, len(attempted), len(passed)


def _rows(attempts):
    # Match the exact revision, including historic and withdrawn exercises.
    versions = list(
        ProblemVersion.objects.filter(pk__in={a.version_id for a in attempts}).select_related(
            "problem"
        )
    )
    cards = {}
    for version, public in localized_problem_cards(versions):
        problem = version.problem
        cards[version.pk] = {
            "title": public["title"],
            "content_language": public["content_language"],
            "translation_fallback": public["translation_fallback"],
            "revision": version.revision,
            "archived": not problem.published or problem.current_id != version.pk,
        }
    return [
        {
            **cards[a.version_id],
            "attempt": a,
            "label": VERDICTS[a.verdict],
        }
        for a in attempts
    ]


def month_activity(user, *, anchor, selected, corrected, page, now):
    today = now.astimezone(UTC).date()
    start = anchor.replace(day=1)
    stop = (start + timedelta(days=31)).replace(day=1)
    data, corrections, problems, passed = _collect(user, start, stop, now)
    if not selected and not corrected:
        selected = max(data, default=today if start <= today < stop else None)

    def cell(number):
        if number == 0:
            return None
        day = start.replace(day=number)
        entries = data.get(day, ())
        return {
            "date": day,
            "count": len(entries),
            "accepted": sum(a.verdict == "accepted" for a in entries),
            "today": day == today,
            "selected": day == selected,
        }

    days = Calendar().monthdayscalendar(start.year, start.month)
    results = corrections if corrected else data.get(selected, [])
    # Fix the chosen date in pagination links if the current month gains a result.
    records = Paginator(results[::-1], 10).get_page(page)
    return {
        "month": month_of(start),
        "previous_month": month_of(start - timedelta(days=1)) if start > date.min else None,
        "next_month": month_of(stop) if stop <= today else None,
        "current_month": month_of(today),
        "weekdays": WEEKDAYS_ABBR.values(),
        "weeks": [[cell(n) for n in week] for week in days],
        "active_days": len(data),
        "attempts": sum(map(len, data.values())),
        "problems": problems,
        "passed": passed,
        "correction_count": len(corrections),
        "corrected": corrected,
        "selected": selected,
        "page": records,
        "records": _rows(records.object_list),
        "results_query": f"month={month_of(start)}&show=corrected"
        if corrected
        else f"day={selected}",
    }
