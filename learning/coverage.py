"""Group the learner's existing current-version records without reading submissions again."""

from collections import Counter
from urllib.parse import urlencode

from django.http import Http404
from django.utils.translation import gettext

from core.discovery import EVALUATORS
from localization.presentation import DIFFICULTIES


def _query(evaluator, difficulty):
    return urlencode(
        [
            (key, value)
            for key, value in (("evaluator", evaluator), ("difficulty", difficulty))
            if value
        ]
    )


def _change(card):
    # _practice keeps the latest verified pass and failure, newest first.
    pair = card["latest_results"]
    if len(pair) != 2 or pair[0]["result_at"] == pair[1]["result_at"]:
        return ""
    return "corrected" if pair[0]["passed"] else "retry"


def practice_coverage(cards, query, *, path, subject):
    evaluator = query.get("evaluator", "")
    difficulty = query.get("difficulty", "")
    state = query.get("state", "")
    if (evaluator and evaluator not in EVALUATORS) or (
        difficulty and difficulty not in DIFFICULTIES
    ):
        raise Http404

    totals, passed, trying, counts = Counter(), Counter(), Counter(), Counter()
    selected = []
    for card in cards:
        kind, level = card["evaluator"], card["difficulty"]
        for key in ((kind, level), (kind, ""), ("", level)):
            totals[key] += 1
            passed[key] += card["completed"]
            trying[key] += card["state"] == "attempted"
        if (evaluator and kind != evaluator) or (difficulty and level != difficulty):
            continue
        counts[""] += 1
        counts[card["state"]] += 1
        card["change"] = _change(card)
        if card["change"]:
            counts[card["change"]] += 1
        if not state or state in (card["state"], card["change"]):
            selected.append(card)

    def cell(kind, level):
        return {
            "query": _query(kind, level),
            "selected": (kind, level) == (evaluator, difficulty),
            "total": totals[kind, level],
            "passed": passed[kind, level],
            "trying": trying[kind, level],
        }

    rows = [
        {
            "evaluator": kind,
            "label": label,
            "overall": cell(kind, ""),
            "levels": [
                {"difficulty": level, "label": name, **cell(kind, level)}
                for level, name in DIFFICULTIES.items()
            ],
        }
        for kind, label in EVALUATORS.items()
        if totals[kind, ""]
    ]
    columns = [
        {"difficulty": level, "label": name, **cell("", level)}
        for level, name in DIFFICULTIES.items()
    ]
    group = _query(evaluator, difficulty)
    anchor = "#records" if group or not subject else ""

    def parameters(key):
        return "&".join(part for part in (group, f"state={key}" if key else "") if part)

    def filter_url(key):
        params = parameters(key)
        return ("?" + params if params else path) + anchor

    filters = {
        key: (label, counts[key], filter_url(key))
        for key, label in (
            ("", gettext("全部")),
            ("new", gettext("未尝试")),
            ("attempted", gettext("尝试中")),
            ("completed", gettext("已通过")),
            ("corrected", gettext("后来改对")),
            ("retry", gettext("重做未通过")),
        )
    }
    if state not in filters:
        raise Http404
    if not counts["corrected"] and not counts["retry"] and state not in ("corrected", "retry"):
        # Keep counts in the evidence even when no pair is available to compare.
        visible_filters = {k: v for k, v in filters.items() if k not in ("corrected", "retry")}
    else:
        visible_filters = filters

    # Stable problem ID order breaks ties and keeps untouched exercises together.
    selected.sort(
        key=lambda c: (c["last_result_at"] is not None, c["last_result_at"]), reverse=True
    )
    return selected, {
        "coverage_rows": rows,
        "coverage_columns": columns,
        "group_query": group,
        "progress_anchor": anchor,
        "progress_query": parameters(state),
        "group_type": EVALUATORS.get(evaluator),
        "group_level": DIFFICULTIES.get(difficulty),
        "progress_state": state,
        "filters": filters,
        "visible_filters": visible_filters,
    }
