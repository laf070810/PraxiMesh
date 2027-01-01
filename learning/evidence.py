"""Private practice summaries derived from verified submissions to current exercises."""

from collections import Counter
from datetime import timedelta

from django.utils import timezone
from django.utils.translation import gettext

from core.discovery import EVALUATORS
from core.models import KnowledgeNode, Problem
from core.result_evidence import evidence_jobs, is_formal_evidence
from localization.presentation import DIFFICULTIES, localized_graph, localized_problem_cards
from localization.presentation import VERDICTS as LABELS

RECENT_DAYS = 30


def _subjects():
    nodes = localized_graph(
        KnowledgeNode.objects.filter(published=True, kind__in=("domain", "concept"))
    )
    return nodes, {key: node for key, node in nodes.items() if node["kind"] == "concept"}


def _members(subject, concepts):
    if subject["kind"] == "concept":
        return {subject["id"]}
    return {key for key, concept in concepts.items() if subject["id"] in concept["domains"]}


def _practice(user, concepts, since, *, members=None, current_only=False):
    versions = [
        p.current
        for p in Problem.objects.filter(published=True, current__isnull=False).select_related(
            "current"
        )
        if members is None or members.intersection(p.current.data["concepts"])
    ]
    cards = {
        version.pk: {
            "id": version.problem_id,
            "title": display["title"],
            "translation_fallback": display["translation_fallback"],
            "revision": version.revision,
            "difficulty": display["difficulty"],
            "difficulty_label": display["difficulty_label"],
            "evaluator": display["evaluator"],
            "evaluator_label": EVALUATORS[display["evaluator"]],
            "concepts": set(display["concepts"]) & concepts.keys(),
            "attempts": 0,
            "accepted_attempts": 0,
            "recent_errors": Counter(),
            "last_result_at": None,
            "last_verdict": None,
            "latest_results": [],
        }
        for version, display in localized_problem_cards(versions)
    }
    jobs = evidence_jobs(user)
    if current_only:
        jobs = jobs.filter(version_id__in=cards.keys())

    archived = 0
    recent_errors = []
    # Newest first, with submission ID as the tiebreaker. Keep at most two
    # result links per version and ten recent errors, never submitted source.
    for record in jobs.iterator(chunk_size=100):
        if not is_formal_evidence(record):
            continue
        card = cards.get(record.version_id)
        if card is None:
            archived += 1
            continue
        passed = record.verdict == "accepted"
        card["attempts"] += 1
        card["accepted_attempts"] += passed
        if card["last_result_at"] is None:
            card["last_result_at"] = record.finished_at
            card["last_verdict"] = record.verdict
        if not any(row["passed"] == passed for row in card["latest_results"]):
            card["latest_results"].append(
                {
                    "id": record.pk,
                    "passed": passed,
                    "label": LABELS[record.verdict],
                    "result_at": record.finished_at,
                }
            )
        if not passed and record.finished_at >= since:
            card["recent_errors"][record.verdict] += 1
            if len(recent_errors) < 10:
                recent_errors.append(
                    {
                        "id": record.pk,
                        "problem": card["title"],
                        "translation_fallback": card["translation_fallback"],
                        "revision": card["revision"],
                        "label": LABELS[record.verdict],
                        "result_at": record.finished_at,
                    }
                )
    for card in cards.values():
        card["completed"] = card["accepted_attempts"] > 0
        card["state"] = (
            "completed" if card["completed"] else "attempted" if card["attempts"] else "new"
        )
    return list(cards.values()), recent_errors, archived


def summarize(items):
    errors = Counter()
    for item in items:
        errors.update(item["recent_errors"])
    return {
        "problems": len(items),
        "attempted": sum(item["attempts"] > 0 for item in items),
        "completed": sum(item["completed"] for item in items),
        "attempts": sum(item["attempts"] for item in items),
        "accepted_attempts": sum(item["accepted_attempts"] for item in items),
        "recent_errors": [
            {"verdict": verdict, "label": LABELS[verdict], "count": count}
            for verdict, count in sorted(errors.items())
        ],
        "difficulty_evidence": [
            {"difficulty": DIFFICULTIES.get(difficulty, difficulty), "count": count}
            for difficulty, count in sorted(
                Counter(item["difficulty"] for item in items if item["completed"]).items()
            )
        ],
    }


def subject_evidence(user, slug, *, now=None):
    nodes, concepts = _subjects()
    subject = nodes.get(slug)
    if slug is not None and not subject:
        return None
    since = (now or timezone.now()) - timedelta(days=RECENT_DAYS)
    members = _members(subject, concepts) if subject else None
    cards, _, _ = _practice(user, concepts, since, members=members, current_only=True)
    return {"subject": subject, "cards": cards, "summary": summarize(cards)}


def build_evidence(user, *, now=None):
    since = (now or timezone.now()) - timedelta(days=RECENT_DAYS)
    nodes, concepts = _subjects()
    cards, recent_errors, archived = _practice(user, concepts, since)

    def group_rows(kind):
        rows = []
        for key, node in nodes.items():
            if node["kind"] != kind:
                continue
            members = _members(node, concepts)
            rows.append(
                {
                    "id": key,
                    "title": node["title"],
                    "translation_fallback": node["translation_fallback"],
                    **summarize([card for card in cards if card["concepts"] & members]),
                }
            )
        return rows

    evidenced_concepts = set().union(*(card["concepts"] for card in cards if card["completed"]))
    recommendations = []
    recommended = set()

    def recommend(card, kind, reason):
        if card["id"] not in recommended:
            recommended.add(card["id"])
            recommendations.append({"problem": card, "kind": kind, "reason": reason})

    # Recent concrete failures precede generic suggestions, even if a problem
    # also has an older AC. This recommends practice without claiming weakness.
    for card in cards:
        if card["recent_errors"] and card["last_verdict"] != "accepted":
            recommend(
                card,
                gettext("复习"),
                gettext("当前版本最近一次正式结果为「%(verdict)s」，可复查边界与约束。")
                % {"verdict": LABELS[card["last_verdict"]]},
            )
    for card in cards:
        if card["completed"]:
            continue
        for concept_id in sorted(card["concepts"]):
            for edge in concepts[concept_id]["relations"]:
                target = edge["target"]
                if edge["kind"] not in {"required", "recommended"} or target in evidenced_concepts:
                    continue
                if target not in concepts:
                    continue
                prerequisite = next(
                    (
                        candidate
                        for candidate in cards
                        if candidate["id"] != card["id"]
                        and target in candidate["concepts"]
                        and not candidate["completed"]
                    ),
                    None,
                )
                if prerequisite:
                    recommend(
                        prerequisite,
                        gettext("前置练习"),
                        gettext(
                            "「%(problem)s」涉及「%(concept)s」；其前置「%(target)s」尚无当前题正式通过记录。可先练习，也可以跳过。"
                        )
                        % {
                            "problem": card["title"],
                            "concept": concepts[concept_id]["title"],
                            "target": concepts[target]["title"],
                        },
                    )
        if card["attempts"]:
            reason = gettext("当前版本已有 %(attempts)s 次正式结果，尚无通过记录。") % {
                "attempts": card["attempts"]
            }
        else:
            reason = gettext("当前版本尚无正式评测记录，可以从公开样例开始。")
        recommend(card, gettext("继续练习"), reason)
    for card in cards:
        if card["completed"] and card["last_result_at"] < since:
            recommend(
                card,
                gettext("间隔复习"),
                gettext("当前版本已有通过记录，最近正式结果距今超过 %(days)s 天；可尝试独立重做。")
                % {"days": RECENT_DAYS},
            )

    return {
        "summary": summarize(cards),
        "domains": group_rows("domain"),
        "concepts": group_rows("concept"),
        "recommendations": recommendations,
        "recent_errors": recent_errors,
        "recent_days": RECENT_DAYS,
        "archived_attempts": archived,
    }
