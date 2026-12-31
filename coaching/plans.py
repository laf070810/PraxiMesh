"""Learner-controlled, version-pinned rule suggestions; never a model inference."""

from collections import defaultdict
from copy import copy
from itertools import zip_longest

from django.contrib.auth import get_user_model
from django.db import transaction
from django.http import Http404

from coaching import evidence, plan_progress
from coaching.models import LearningPlan
from core.content import digest
from core.models import KnowledgeNode, Problem
from localization.models import KnowledgeSnapshot
from localization.presentation import localized_node

MAX_TARGETS = 8
MAX_SUGGESTIONS = 24


class PlanError(ValueError):
    pass


def _choose(targets, order, previous):
    """Reserve direct practice before filling space with prerequisite exercises."""
    ranks = {key: i for i, key in enumerate(order)}
    selected = set(targets)
    covered = set()
    choices = defaultdict(list)
    suggestions = {}
    ordering = {}
    for problem in Problem.objects.filter(published=True, current__isnull=False).select_related(
        "current"
    ):
        version = problem.current
        data = version.data
        bindings = set(data["concepts"]) & ranks.keys()
        if not bindings:
            continue
        record = previous.get(version.pk)
        reason = "goal" if bindings & selected else "prerequisite"
        if record:
            if record["latest_verdict"] != "accepted":
                reason = "recent_result"
            elif record["stale"]:
                reason = "spaced_review"
            else:
                covered.update(bindings)
                continue
        suggestions[version.pk] = {
            "version_id": version.pk,
            "digest": version.digest,
            "concepts": sorted(bindings),
            "reason": reason,
        }
        priority = (
            len(data["concepts"]) - len(bindings),
            evidence.DIFFICULTY_ORDER[data["difficulty"]],
            reason != "recent_result",
            len(data["concepts"]),
            problem.pk,
        )
        ordering[version.pk] = (max(ranks[key] for key in bindings), priority)
        for key in bindings:
            choices[key].append((priority, version.pk))

    chosen = set()

    def include(pk):
        chosen.add(pk)
        covered.update(suggestions[pk]["concepts"])

    for key in targets:
        if choices[key]:
            include(min(choices[key])[1])
    for key in reversed(order):
        if len(chosen) >= MAX_SUGGESTIONS:
            break
        if key not in covered and choices[key]:
            include(min(choices[key])[1])
    # Give each goal another turn before offering a third exercise on any one goal.
    alternatives = [sorted(choices[key]) for key in targets]
    for group in zip_longest(*alternatives):
        for candidate in group:
            if candidate is not None and len(chosen) < MAX_SUGGESTIONS:
                include(candidate[1])
        if len(chosen) == MAX_SUGGESTIONS:
            break
    return [suggestions[pk] for pk in sorted(chosen, key=ordering.get)]


@transaction.atomic
def create(user, target_ids):
    if not user.is_authenticated:
        raise Http404
    if (
        not isinstance(target_ids, list)
        or not 1 <= len(target_ids) <= MAX_TARGETS
        or len(set(target_ids)) != len(target_ids)
    ):
        raise PlanError("invalid_targets")
    get_user_model().objects.select_for_update().get(pk=user.pk)
    nodes = {n.pk: n for n in KnowledgeNode.objects.filter(published=True, kind="concept")}
    if not set(target_ids).issubset(nodes):
        raise PlanError("invalid_targets")
    order = []
    visited = set()

    def prerequisites(key):
        if key in visited:
            return
        visited.add(key)
        for edge in nodes[key].data["relations"]:
            if edge["kind"] in {"required", "recommended"} and edge["target"] in nodes:
                prerequisites(edge["target"])
        order.append(key)

    for key in target_ids:
        prerequisites(key)
    previous = {c["version_id"]: c for c in evidence.build(user)["cards"]}
    suggestions = _choose(target_ids, order, previous)
    LearningPlan.objects.filter(user=user, active=True).update(active=False)
    return LearningPlan.objects.create(
        user=user,
        targets=[{"id": key, "digest": digest(nodes[key].data)} for key in target_ids],
        suggestions=suggestions,
    )


@transaction.atomic
def action(user, pk, operation, version_id=None):
    plan = LearningPlan.objects.select_for_update().filter(pk=pk, user=user).first()
    if plan is None:
        raise Http404
    if operation == "delete":
        plan.delete()
    elif operation == "close":
        plan.active = False
        plan.save(update_fields=["active"])
    elif operation in {"skip", "restore"}:
        if not plan.active or version_id not in [s["version_id"] for s in plan.suggestions]:
            raise PlanError("invalid_suggestion")
        skipped = set(plan.skipped)
        skipped.add(version_id) if operation == "skip" else skipped.discard(version_id)
        plan.skipped = sorted(skipped)
        plan.save(update_fields=["skipped"])
    else:
        raise PlanError("invalid_action")


def target_projection(node, source_digest):
    if node is None:
        return None
    if digest(node.data) != source_digest:
        snapshot = KnowledgeSnapshot.objects.filter(node=node, source_digest=source_digest).first()
        if snapshot is None or digest(snapshot.source_data) != source_digest:
            return None
        node = copy(node)
        node.data = snapshot.source_data
    return localized_node(node)


def present(plan):
    nodes = {
        n.pk: n
        for n in KnowledgeNode.objects.filter(
            pk__in=[t["id"] for t in plan.targets], published=True
        )
    }
    targets = [
        {
            "id": row["id"],
            "digest": row["digest"],
            "node": target_projection(nodes.get(row["id"]), row["digest"]),
            "changed": row["id"] in nodes and digest(nodes[row["id"]].data) != row["digest"],
        }
        for row in plan.targets
    ]
    suggestions, progress = plan_progress.for_plan(plan)
    return {"plan": plan, "targets": targets, "suggestions": suggestions, "active_plan": progress}
