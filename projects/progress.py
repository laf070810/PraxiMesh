"""Private progress for the exact problem versions requested by each project."""

from collections import defaultdict

from django.db.models import F

from core.models import Submission
from core.result_evidence import is_formal_evidence
from projects.models import Project, ProjectStage


def published_projects():
    return Project.objects.filter(published=True, current__project_id=F("pk")).select_related(
        "current"
    )


def _passes(user):
    return Submission.objects.filter(
        user=user,
        mode="submit",
        status="finished",
        verdict="accepted",
        started_at__isnull=False,
        finished_at__gte=F("started_at"),
    )


def candidate_projects(user, after=None):
    """Narrow the search before verifying the learner's evidence for each version."""
    if not user.is_authenticated:
        return Project.objects.none()
    if after is not None:
        if (
            after.user_id != user.pk
            or after.verdict != "accepted"
            or not after.version.problem.published
            or after.version.problem.current_id is None
            or not is_formal_evidence(after)
        ):
            return Project.objects.none()
        stages = ProjectStage.objects.filter(problem_version_id=after.version_id)
    else:
        versions = _passes(user).values("version_id")
        stages = ProjectStage.objects.filter(problem_version_id__in=versions)
    return published_projects().filter(current_id__in=stages.values("revision_id"))


def _first_passes(user, versions):
    accepted = {}
    if not user.is_authenticated:
        return accepted
    records = (
        _passes(user).filter(version_id__in=versions).defer("source").order_by("finished_at", "pk")
    )
    for record in records.iterator(chunk_size=200):
        if record.version_id in accepted:
            continue
        record.version = versions[record.version_id]
        if is_formal_evidence(record):
            accepted[record.version_id] = {"id": record.pk, "at": record.finished_at}
            if len(accepted) == len(versions):
                break
    return accepted


def stages_by_revision(revision_ids, user):
    groups = defaultdict(list)
    versions = {}
    stages = ProjectStage.objects.filter(revision_id__in=revision_ids).select_related(
        "problem_version__problem"
    )
    for stage in stages:
        groups[stage.revision_id].append(stage)
        versions[stage.problem_version_id] = stage.problem_version
    accepted = _first_passes(user, versions)
    return {key: _cards(group, accepted) for key, group in groups.items()}


def stage_cards(revision, user):
    return stages_by_revision([revision.pk], user).get(revision.pk, [])


def _cards(stages, accepted):
    names = {stage.key: stage.data["title"] for stage in stages}
    availability = {
        stage.key: stage.problem_version.problem.published
        and stage.problem_version.problem.current_id is not None
        for stage in stages
    }
    cards = []
    for stage in stages:
        version = stage.problem_version
        available = version.problem.published and version.problem.current_id is not None
        cards.append(
            {
                "key": stage.key,
                "position": stage.position + 1,
                "title": stage.data["title"],
                "description": stage.data["description"],
                "final": stage.data["final"],
                "recommended": [
                    {"key": key, "title": names[key], "available": availability[key]}
                    for key in stage.data["recommended"]
                ],
                "problem_id": version.problem_id,
                "problem_revision": version.revision,
                "problem_title": version.data["title"] if available else None,
                "available": available,
                "archived": version.problem.current_id != version.pk,
                "evidence": accepted.get(version.pk),
            }
        )
    return cards


def stage_progress(cards):
    passes = [stage["evidence"] for stage in cards if stage["evidence"]]
    complete = bool(cards) and len(passes) == len(cards)
    upcoming = next(
        (
            stage
            for stage in cards
            if not stage["evidence"] and stage["available"] and not stage["archived"]
        ),
        None,
    )
    return {
        "completed": len(passes),
        "stage_count": len(cards),
        "all_complete": complete,
        "latest_completion": max((item["at"] for item in passes), default=None),
        "next_stage": {k: upcoming[k] for k in ("position", "key", "title")} if upcoming else None,
        "final_result": cards[-1]["evidence"]["id"] if complete else None,
    }
