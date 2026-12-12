"""Current, private progress for a published learning path."""

from core.models import Enrollment, KnowledgeNode, Problem
from core.result_evidence import evidence_jobs, is_formal_evidence
from learning.models import TutorialReading
from localization.presentation import localized_graph, localized_problem_cards


def reading_digests(user, tutorial_ids):
    if not user.is_authenticated:
        return {}
    return dict(
        TutorialReading.objects.filter(user=user, tutorial_id__in=tutorial_ids).values_list(
            "tutorial_id", "content_digest"
        )
    )


def path_progress(path, cards, tutorials, readings):
    steps = []
    completed = exercise_count = 0
    next_exercise = next_tutorial = first_unread = group_lesson = None
    for step in path["steps"]:
        key = step["target"]
        if step["kind"] == "tutorial":
            item = tutorials.get(key)
            if not item or item["kind"] != "tutorial":
                continue
            read = readings.get(key)
            state = "unread"
            if read is not None:
                state = "read" if read == item["source_digest"] else "updated"
            steps.append({**step, "item": item, "reading_state": state})
            if state != "read":
                first_unread = first_unread or item
                group_lesson = group_lesson or item
            continue

        card = cards.get(key)
        if card:
            steps.append({**step, "item": card})
            exercise_count += 1
            if card["state"] == "completed":
                completed += 1
            elif next_exercise is None:
                next_exercise, next_tutorial = card, group_lesson
        # A withdrawn exercise also ends its tutorial group.
        group_lesson = None

    return {
        "path": path,
        "steps": steps,
        "completed": completed,
        "exercise_count": exercise_count,
        "next_exercise": next_exercise,
        "next_tutorial": next_tutorial if exercise_count else first_unread,
    }


def _path_cards(user, problem_ids):
    """On a result page only read the relevant versions and candidate passing records."""
    versions = [
        problem.current
        for problem in Problem.objects.filter(
            pk__in=problem_ids, published=True, current__isnull=False
        ).select_related("current")
    ]
    passed = set()
    jobs = evidence_jobs(user).filter(
        version_id__in=[version.pk for version in versions], verdict="accepted"
    )
    for job in jobs.iterator(chunk_size=100):
        if job.version_id not in passed and is_formal_evidence(job):
            passed.add(job.version_id)
    return {
        version.problem_id: {
            **card,
            "version_id": version.pk,
            "state": "completed" if version.pk in passed else "new",
        }
        for version, card in localized_problem_cards(versions)
    }


def tracked_paths(user, *, cards=None, after=None):
    """Reuse dashboard cards or show only paths containing a verified, current submission."""
    if after is not None and (
        after.user_id != user.pk
        or after.verdict != "accepted"
        or after.version.problem.current_id != after.version_id
        or not is_formal_evidence(after)
    ):
        return []
    enrollments = (
        Enrollment.objects.filter(user=user, path__published=True, path__kind="path")
        .select_related("path")
        .order_by("-created_at", "-pk")
    )
    paths = [
        entry.path
        for entry in enrollments
        if after is None
        or any(
            step["kind"] == "problem" and step["target"] == after.version.problem_id
            for step in entry.path.data["steps"]
        )
    ]
    if not paths:
        return []
    targets = {"problem": set(), "tutorial": set()}
    for path in paths:
        for step in path.data["steps"]:
            targets[step["kind"]].add(step["target"])
    if cards is None:
        by_id = _path_cards(user, targets["problem"])
        if after is not None:
            card = by_id.get(after.version.problem_id)
            if not card or card["version_id"] != after.version_id or card["state"] != "completed":
                return []
    else:
        by_id = {card["id"]: card for card in cards}
    lessons = localized_graph(
        KnowledgeNode.objects.filter(pk__in=targets["tutorial"], kind="tutorial", published=True)
    )
    readings = reading_digests(user, lessons)
    return [
        path_progress(path, by_id, lessons, readings) for path in localized_graph(paths).values()
    ]
