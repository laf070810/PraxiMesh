"""Link a learner's current plan to verified submissions made since it was created."""

from collections import Counter

from coaching.models import LearningPlan
from core.content import digest
from core.models import ProblemVersion
from core.result_evidence import evidence_jobs, is_formal_evidence
from localization.presentation import localized_problem_cards


def _results(plan, versions):
    """Keep the first pass or, for an unfinished exercise, the latest verified error."""
    results = {}
    jobs = (
        evidence_jobs(plan.user_id)
        .filter(
            version_id__in=versions.keys(),
            created_at__gte=plan.created_at,
            finished_at__gte=plan.created_at,
        )
        .select_related(None)
        .order_by("finished_at", "pk")
    )
    for job in jobs.iterator(chunk_size=100):
        key = job.version_id
        if results.get(key, {}).get("passed"):
            continue
        job.version = versions[key]
        if is_formal_evidence(job):
            results[key] = {"id": job.pk, "passed": job.verdict == "accepted"}
    return results


def for_plan(plan):
    """Resolve pinned tasks for an already authorized plan without modifying the snapshot."""
    pins = {row["version_id"]: row["digest"] for row in plan.suggestions}
    versions = {
        v.pk: v
        for v in ProblemVersion.objects.filter(
            pk__in=pins.keys(), problem__published=True, problem__current__isnull=False
        ).select_related("problem")
        if v.digest == pins[v.pk] and digest(v.data) == v.digest
    }
    problems = {v.pk: card for v, card in localized_problem_cards(list(versions.values()))}
    results = _results(plan, versions) if plan.active else {}
    rows = []
    counts = Counter()
    upcoming = None
    for suggestion in plan.suggestions:
        pk = suggestion["version_id"]
        version = versions.get(pk)
        skipped = pk in plan.skipped
        archived = version is not None and version.problem.current_id != pk
        result = results.get(pk)
        if result and result["passed"]:
            status = "passed"
        elif not version or archived:
            status = "unavailable"
        elif skipped:
            status = "skipped"
        else:
            status = "remaining"
        counts[status] += 1
        row = {
            **suggestion,
            "problem": problems.get(pk),
            "skipped": skipped,
            "archived": archived,
            "result": result,
            "status": status,
        }
        if status == "remaining" and upcoming is None:
            upcoming = row
        rows.append(row)
    if not plan.active or not rows:
        return rows, None
    return rows, {
        "id": plan.pk,
        "total": len(rows),
        "passed": counts["passed"],
        "remaining": counts["remaining"],
        "unavailable": counts["unavailable"],
        "skipped": counts["skipped"],
        "upcoming": upcoming,
    }


def active_for(user, *, after=None):
    if not user.is_authenticated:
        return None
    if after is not None and (after.user_id != user.pk or not is_formal_evidence(after)):
        return None
    plan = LearningPlan.objects.filter(user=user, active=True).first()
    if not plan:
        return None
    if after is not None and (
        after.created_at < plan.created_at
        or after.finished_at < plan.created_at
        or not any(s["version_id"] == after.version_id for s in plan.suggestions)
    ):
        return None
    rows, progress = for_plan(plan)
    if after is not None and not any(
        row["version_id"] == after.version_id and row["problem"] for row in rows
    ):
        return None
    return progress
