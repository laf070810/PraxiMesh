"""Site totals for a UTC month. Only the operator command uses cross-account data."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from itertools import groupby
from operator import attrgetter

from django.db.models import Count, Q

from community.models import Post, State
from core.models import Enrollment, KnowledgeNode, Problem, Submission
from core.result_evidence import VERDICTS, is_formal_evidence
from organizations.models import OrganizationEvent


def _fraction(count, total):
    return count / total if total else None


class InvalidMonth(ValueError):
    pass


def _month_bounds(month, now):
    """Both a previous month and an exclusive upper bound must be representable."""
    try:
        start = datetime.strptime(month, "%Y-%m").replace(tzinfo=UTC)
        previous = (start - timedelta(days=1)).replace(day=1)
        stop = (start + timedelta(days=32)).replace(day=1)
    except (OverflowError, ValueError) as exc:
        raise InvalidMonth("Use a UTC month in YYYY-MM format.") from exc
    if start.date().isoformat()[:7] != month or start > now:
        raise InvalidMonth("Use a current or past UTC month in YYYY-MM format.")
    return previous, start, stop


def _candidates(now):
    # Keep the all-site query separate from evidence_jobs(user) used by the UI.
    return (
        Submission.objects.filter(
            mode="submit", status="finished", verdict__in=VERDICTS, finished_at__lte=now
        )
        .select_related("version")
        .defer("source")
        .order_by("user_id", "version_id", "finished_at", "pk")
    )


def _practice(previous, start, stop, now):
    candidates = _candidates(now).filter(finished_at__gte=previous, finished_at__lt=stop)
    active = prior = returning = submissions = 0
    tried = repeated = passed = initially_failed = corrected = 0
    for _, learner in groupby(candidates.iterator(chunk_size=64), attrgetter("user_id")):
        earlier = current = False
        for _, attempts in groupby(learner, attrgetter("version_id")):
            first = first_pass = None
            count = 0
            for job in attempts:
                if not is_formal_evidence(job):
                    continue
                if job.finished_at < start:
                    earlier = True
                    continue
                count += 1
                first = first or job.finished_at
                if job.verdict == "accepted" and first_pass is None:
                    first_pass = job.finished_at
            if count:
                current = True
                submissions += count
                tried += 1
                repeated += count > 1
                passed += first_pass is not None
                # A simultaneous success and failure cannot prove a correction.
                initially_failed += first_pass != first
                corrected += first_pass is not None and first_pass > first
        active += current
        prior += earlier
        returning += current and earlier
    return {
        "learners": active,
        "previous_learners": prior,
        "returning_learners": returning,
        "return_fraction": _fraction(returning, prior),
        "formal_submissions": submissions,
        "learner_versions": {
            "attempted": tried,
            "repeated": repeated,
            "passed": passed,
            "pass_fraction": _fraction(passed, tried),
            "initially_failed": initially_failed,
            "corrected": corrected,
            "correction_fraction": _fraction(corrected, initially_failed),
        },
    }


def _paths_now(now):
    versions = dict(
        Problem.objects.filter(published=True, current__isnull=False).values_list(
            "pk", "current_id"
        )
    )
    required = {}
    for key, path in KnowledgeNode.objects.filter(kind="path", published=True).values_list(
        "pk", "data"
    ):
        tasks = {
            versions[s["target"]]
            for s in path["steps"]
            if s["kind"] == "problem" and s["target"] in versions
        }
        if tasks:
            required[key] = tasks

    joined = defaultdict(list)
    enrollments = Enrollment.objects.filter(path_id__in=required, created_at__lte=now)
    for learner, path in enrollments.values_list("user_id", "path_id").iterator():
        joined[learner].append(required[path])
    total = sum(map(len, joined.values()))
    complete = 0
    if total:
        jobs = _candidates(now).filter(
            user_id__in=enrollments.values("user_id"),
            version_id__in=set().union(*required.values()),
            verdict="accepted",
        )
        for learner, rows in groupby(jobs.iterator(chunk_size=64), attrgetter("user_id")):
            passed = set()
            for job in rows:
                if job.version_id not in passed and is_formal_evidence(job):
                    passed.add(job.version_id)
            complete += sum(items <= passed for items in joined[learner])
    return {
        "enrollments": total,
        "completed": complete,
        "completion_fraction": _fraction(complete, total),
    }


def _reviews(start, stop, now):
    events = OrganizationEvent.objects.filter(
        target_kind="package_revision",
        action__in=("submit", "cancel", "approve", "reject"),
        created_at__lt=stop,
        created_at__lte=now,
    ).order_by()
    # Include the submission even when review was requested before this month.
    decided = events.filter(created_at__gte=start, action__in=("approve", "reject"))
    history = (
        events.filter(target_id__in=decided.values("target_id"))
        .order_by("organization_id", "target_id", "created_at", "pk")
        .values_list("organization_id", "target_id", "action", "created_at")
    )
    approved = rejected = timed = 0
    elapsed = timedelta()
    for _, revision in groupby(history.iterator(), lambda row: row[:2]):
        sent = None
        for _, _, action, at in revision:
            if at >= start and action in ("approve", "reject"):
                approved += action == "approve"
                rejected += action == "reject"
                if sent is not None:
                    elapsed += at - sent
                    timed += 1
            # A withdrawal or decision closes this round, even before the window.
            sent = at if action == "submit" else None
    return {
        "approved": approved,
        "rejected": rejected,
        "timed_decisions": timed,
        "mean_wait_seconds": elapsed.total_seconds() / timed if timed else None,
    }


def learning_report(month, *, now, paths_now=False):
    now = now.astimezone(UTC)
    previous, start, stop = _month_bounds(month, now)
    finished = Submission.objects.filter(
        status="finished", finished_at__gte=start, finished_at__lt=stop, finished_at__lte=now
    ).aggregate(
        finished=Count("pk"), internal_errors=Count("pk", filter=Q(verdict="internal_error"))
    )
    finished["internal_error_fraction"] = _fraction(
        finished["internal_errors"], finished["finished"]
    )
    report = {
        "month": month,
        "as_of_utc": now.isoformat(),
        "month_in_progress": now < stop,
        "practice": _practice(previous, start, stop, now),
        "evaluations": finished,
        "published_feedback": Post.objects.filter(
            kind=Post.Kind.FEEDBACK,
            state=State.PUBLISHED,
            created_at__gte=start,
            created_at__lt=stop,
            created_at__lte=now,
        ).count(),
        "package_reviews": _reviews(start, stop, now),
    }
    if paths_now:
        report["paths_now"] = _paths_now(now)
    return report
