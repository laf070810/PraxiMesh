"""Choose one optional reading and one exercise for a verified private result."""

from coaching import evidence
from core.models import KnowledgeNode, Problem
from learning.interactive import interactive_example
from localization.presentation import localized_node, localized_problem, problem_knowledge

DIFFICULTIES = {"入门": 0, "基础": 1, "进阶": 2}


def _tutorial(concepts):
    if not concepts:
        return None
    # Prefer a close match. Ties follow the order of concepts in the exercise,
    # independent of which translated titles happen to be available.
    order = {concept["id"]: i for i, concept in enumerate(concepts)}
    best = None
    for node in KnowledgeNode.objects.filter(published=True, kind="tutorial").iterator():
        shared = order.keys() & set(node.data["concepts"])
        if shared:
            key = (-len(shared), min(order[k] for k in shared), node.pk)
            if best is None or key < best[0]:
                best = (key, node)
    if best is None:
        return None
    lesson = localized_node(best[1])
    return {"lesson": lesson, "example": interactive_example(lesson["id"], lesson)}


def _warmup(version, prerequisites, records):
    if not prerequisites:
        return None
    covered = set()
    for record in records.values():
        other = record["version"]
        if record["accepted"] and other.problem.current_id == other.pk:
            covered.update(other.data["concepts"])
    links = {}
    for position, edge in enumerate(prerequisites):
        target = edge["target"]
        if target["id"] in covered:
            continue
        use = min(edge["uses"], key=lambda item: item["kind"] != "required")
        links[target["id"]] = ((use["kind"] != "required", position), target, use)
    if not links:
        return None

    problems = (
        Problem.objects.filter(published=True, current__isnull=False)
        .exclude(pk=version.problem_id)
        .select_related("current")
    )
    source = version.data
    best = None
    for problem in problems.iterator(chunk_size=100):
        data = problem.current.data
        if data["language"] != source["language"]:
            continue
        difficulty = DIFFICULTIES[data["difficulty"]]
        if difficulty > DIFFICULTIES[source["difficulty"]]:
            continue
        shared = links.keys() & set(data["concepts"])
        if not shared:
            continue
        rank, target, use = min((links[key] for key in shared), key=lambda item: item[0])
        # Prefer a focused exercise over a harder project that also uses the concept.
        key = (
            rank,
            difficulty,
            data["concepts"].index(target["id"]),
            problem.current_id not in records,
            len(data["concepts"]),
            problem.pk,
        )
        if best is None or key < best[0]:
            best = (key, problem.current, target, use)
    if best is None:
        return None
    _, candidate, target, use = best
    return {
        "problem": localized_problem(candidate, summary_only=True),
        "target": target,
        "use": use,
        "previous": records.get(candidate.pk, {}).get("latest_id"),
    }


def next_steps(job):
    """The caller has verified this attempt. Never substitute a different revision."""
    records, examined, _ = evidence.recent_versions(job.user_id)
    current = records.get(job.version_id, {})
    passed = current.get("last_pass_id")
    steps = {
        "pass_id": passed,
        "limited": examined > evidence.MAX_RECORDS,
        "limit": evidence.MAX_RECORDS,
    }
    if job.version.problem.current_id == job.version_id:
        links = problem_knowledge(job.version.data["concepts"])
        steps["reading"] = _tutorial(links["concepts"])
        if not passed:
            steps["warmup"] = _warmup(job.version, links["prerequisites"], records)
    return steps
