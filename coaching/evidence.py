"""Bounded, read-only multidimensional evidence from the trusted result projection."""

from collections import Counter
from datetime import timedelta

from django.utils import timezone

from coaching.models import LearningPlan
from core.discovery import EVALUATORS
from core.models import KnowledgeNode, Submission
from core.result_evidence import InvalidResult, verified_evidence
from localization.presentation import VERDICTS, localized_graph, localized_problem_cards

MAX_RECORDS = 500
REVIEW_DAYS = 30
DIFFICULTY_ORDER = {"入门": 0, "基础": 1, "进阶": 2}


def recent_versions(user):
    """Return verified results by version within the shared coaching window."""
    # Apply the limit before selecting a subject. Changing filters must not
    # introduce an older result into the same version's review.
    jobs = list(
        Submission.objects.filter(
            user=user,
            mode="submit",
            status="finished",
            version__problem__published=True,
            version__problem__current__isnull=False,
        )
        .select_related("version__problem")
        .defer("source")
        .order_by("-finished_at", "-created_at", "-id")[: MAX_RECORDS + 1]
    )
    versions = {}
    rejected = 0
    for job in jobs[:MAX_RECORDS]:
        try:
            metrics = verified_evidence(job)
        except (InvalidResult, TypeError, ValueError):
            rejected += 1
            continue
        row = versions.setdefault(
            job.version_id,
            {
                "version": job.version,
                "latest_id": job.pk,
                "latest_at": job.finished_at,
                "latest_verdict": metrics["verdict"],
                "latest_label": VERDICTS[metrics["verdict"]],
                "accepted": False,
                "last_pass_id": None,
                "formal_results": 0,
            },
        )
        if metrics["verdict"] == "accepted" and not row["accepted"]:
            row["accepted"] = True
            row["last_pass_id"] = job.pk
        row["formal_results"] += 1
    return versions, len(jobs), rejected


def _summary(group):
    kinds = Counter(c["kind"] for c in group)
    return {
        "distinct_problems": len({c["problem_id"] for c in group}),
        "versions": len(group),
        "accepted_problems": len({c["problem_id"] for c in group if c["accepted"]}),
        "current_passes": sum(c["accepted"] and not c["archived"] for c in group),
        "difficulties": sorted(Counter(c["difficulty"] for c in group).items()),
        "kinds": [(EVALUATORS[key], count) for key, count in sorted(kinds.items())],
        "recent_failure_versions": sum(c["failure_after_accept"] for c in group),
        "stale_versions": sum(c["stale"] for c in group),
    }


def build(user, *, now=None, subject=""):
    sources = list(KnowledgeNode.objects.filter(published=True, kind__in=("domain", "concept")))
    nodes = localized_graph(sources)
    if subject and subject not in nodes:
        return None
    domains = {node.pk for node in sources if node.kind == "domain"}
    domains_by_concept = {
        node.pk: domains.intersection(node.data.get("domains", ()))
        for node in sources
        if node.kind == "concept"
    }
    since = (now or timezone.now()) - timedelta(days=REVIEW_DAYS)
    versions, examined, rejected = recent_versions(user)
    cards = []
    problems = [row.pop("version") for row in versions.values()]
    for version, public in localized_problem_cards(problems):
        row = versions[version.pk]
        concepts = set(public["concepts"]) & domains_by_concept.keys()
        subjects = concepts.union(*(domains_by_concept[key] for key in concepts))
        cards.append(
            {
                **row,
                "version_id": version.pk,
                "problem_id": version.problem_id,
                "problem": public,
                "revision": version.revision,
                "archived": version.problem.current_id != version.pk,
                "subjects": subjects,
                "difficulty": public["difficulty_label"],
                "kind": public["evaluator"],
                "kind_label": EVALUATORS[public["evaluator"]],
                "stale": row["latest_at"] < since,
                "failure_after_accept": row["accepted"] and row["latest_verdict"] != "accepted",
            }
        )

    groups = {"domain": [], "concept": []}
    for node in sources:
        group = [c for c in cards if node.pk in c["subjects"]]
        groups[node.kind].append({"id": node.pk, "node": nodes[node.pk], **_summary(group)})

    active = LearningPlan.objects.filter(user=user, active=True).first()
    goal_ids = {row["id"] for row in active.targets} if active else set()
    selected = [c for c in cards if subject in c["subjects"]] if subject else cards
    return {
        "goals": [row for row in groups["concept"] if row["id"] in goal_ids],
        "cards": selected,
        "concepts": groups["concept"],
        "domains": groups["domain"],
        "subject": nodes.get(subject),
        "summary": _summary(selected),
        "limited": examined > MAX_RECORDS,
        "examined": min(examined, MAX_RECORDS),
        "excluded": rejected,
        "record_limit": MAX_RECORDS,
        "review_days": REVIEW_DAYS,
    }
