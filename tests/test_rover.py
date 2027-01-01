"""Independent ticket and occupancy checks. Only WASI executes exercise code."""

import json
import os
from fractions import Fraction
from functools import cache
from pathlib import Path

import pytest
from django.conf import settings

from core.content import compose_package, digest
from judge.backends import configured_sandbox
from judge.evaluator import evaluate
from localization.packages import translated_fields

SLUGS = ("action-return", "policy-value", "rover-planner")


@pytest.fixture(scope="module")
def problems():
    data = json.loads((settings.CONTENT_ROOT / "candidates/rover.json").read_bytes())
    entries = data["problems"]
    assert tuple(p["id"] for p in entries) == SLUGS
    assert [len(p["tests"]) for p in entries] == [10, 12, 12]
    assert all(sum(x["public"] for x in p["tests"]) == 3 for p in entries)
    return entries


def mistakes():
    return json.loads(Path(__file__).with_name("rover_incorrect_solutions.json").read_bytes())


def test_chinese_and_english_candidates_stand_on_their_own(problems):
    root = settings.CONTENT_ROOT
    bundle = compose_package(root / "starter.json", [root / "candidates/rover.json"])
    translated = json.loads((root / "candidates/rover-en.json").read_bytes())
    for kind, count in [("nodes", 9), ("problems", 3)]:
        source = {p["id"]: p for p in bundle[kind]}
        assert len({p["id"] for p in translated[kind]}) == count
        for row in translated[kind]:
            item = source[row["id"]]
            assert row["source_digest"] == digest(item)
            translated_fields(row["fields"], item, problem=kind == "problems")
    variants = mistakes()
    assert tuple(variants) == SLUGS
    for p, count in zip(problems, (6, 6, 8), strict=True):
        sources = {v["source"] for v in variants[p["id"]]}
        assert len(sources) == count and p["reference"] not in sources


def tickets(rows, states):
    result = []
    for w, reward, target in rows:
        assert all(type(x) is int for x in (w, reward, target))
        assert w > 0 and -20 <= reward <= 20 and 0 <= target < states
        result.extend([(reward, target)] * w)
    assert len(result) == 4
    return result


def expand(model, days):
    assert 1 <= len(model) <= 8 and all(len(actions) <= 4 for actions in model)
    assert type(days) is int and 0 <= days <= 12
    return [[tickets(action, len(model)) for action in actions] for actions in model]


def test_ticket_mean_includes_reward_and_destination(problems):
    for case in problems[0]["tests"]:
        rows, future = case["args"]
        assert 1 <= len(future) <= 8 and all(type(x) is int and abs(x) <= 40 for x in future)
        draws = tickets(rows, len(future))
        assert sum(r + future[s] for r, s in draws) == 4 * case["expected"]


def test_fixed_policy_by_forward_probability_flow(problems):
    # Propagate probability mass from each possible start, adding the day's
    # earnings before discarding paths that terminate.
    for case in problems[1]["tests"]:
        model, policy, days = case["args"]
        states = expand(model, days)
        for i, actions in zip(policy, states, strict=True):
            assert type(i) is int
            assert 0 <= i < len(actions) if actions else i == -1
        assert len(case["expected"]) == len(states)
        for start, expected in enumerate(case["expected"]):
            total = 0
            mass = {start: Fraction(1)}
            for _ in range(days):
                next_mass = {}
                for s, probability in mass.items():
                    if states[s]:
                        for r, t in states[s][policy[s]]:
                            total += r * probability / 4
                            next_mass[t] = next_mass.get(t, 0) + probability / 4
                mass = next_mass
            assert total == expected, (case["name"], start)


def best_actions(states, days):
    # Compare exact rational returns from a recursive tree of possible trips.
    @cache
    def visit(s, left):
        if not states[s] or not left:
            return Fraction(0), -1
        options = []
        for i, action in enumerate(states[s]):
            gains = [r + visit(t, left - 1)[0] for r, t in action]
            options.append((sum(gains) / 4, -i))
        value, index = max(options)
        return value, -index

    return [[visit(s, h)[1] for s in range(len(states))] for h in range(1, days + 1)]


def test_best_actions_by_remaining_days_and_small_gaps(problems):
    for case in problems[2]["tests"]:
        model, days = case["args"]
        assert all(type(index) is int for row in case["expected"] for index in row)
        assert best_actions(expand(model, days), days) == case["expected"], case["name"]
    assert problems[2]["tests"][0]["expected"] == [[0, 0], [1, 1]]
    assert problems[1]["tests"][0]["expected"] == [4.75, 7]
    assert problems[0]["tests"][0]["expected"] == 5.5


@pytest.mark.sandbox
@pytest.mark.skipif(os.environ.get("RUN_SANDBOX_TESTS") != "1", reason="Needs a real judge")
def test_real_rover_solutions(problems):
    sandbox = configured_sandbox()
    sandbox.preflight()
    variants = mistakes()
    for p in problems:
        for mode, total in [("run", 3), ("submit", len(p["tests"]))]:
            result = evaluate(p, p["reference"], mode, sandbox)
            assert result["verdict"] == "accepted", (p["id"], mode, result["verdict"])
            assert result["passed"] == result["total"] == total
        for variant in variants[p["id"]]:
            result = evaluate(p, variant["source"], "submit", sandbox)
            assert result["verdict"] == "wrong_answer", (
                p["id"],
                variant["mistake"],
                result["verdict"],
            )


def test_rover_path_and_experiment_follow_the_published_revision(catalog, client):
    from core.lesson_packs import ROVER, extend
    from core.models import KnowledgeNode
    from scripts.browser_acceptance import frozen_browser_features

    url = "/learn/tutorial-rover-horizon/"
    assert client.get(url).status_code == 404
    assert frozen_browser_features({})["BROWSER_ROVER_LAB"] == "0"
    marker = {"templates/learning/rover_lab.html": "a" * 64}
    assert frozen_browser_features(marker)["BROWSER_ROVER_LAB"] == "1"
    extend([ROVER], apply=True)
    search = client.get("/practice/", {"domain": "reinforcement-learning", "q": "rover"})
    assert {row["id"] for row in search.context["page"]} == {"rover-planner"}
    for language, heading in (
        ("en", "What should the rover do today?"),
        ("zh-hans", "探测车今天做什么？"),
    ):
        client.cookies["django_language"] = language
        choices = client.get("/practice/", {"path": "rover-expedition"})
        assert {item["id"] for item in choices.context["page"]} == set(SLUGS)
        assert heading in client.get(url).content.decode()
        download = client.get(url, {"download": "html"})
        assert heading in download.content.decode()
        assert b"def solve(" not in download.content
        assert b"rover-lab" in download.content
    lesson = KnowledgeNode.objects.get(pk="tutorial-rover-horizon")
    lesson.data = {**lesson.data, "body": "Different rewards"}
    lesson.save()
    assert b"rover-lab" not in client.get(url).content
    assert client.get(url, {"download": "html"}).status_code == 404
    KnowledgeNode.objects.filter(pk=lesson.pk).update(published=False)
    assert client.get(url).status_code == 404
    path = client.get("/learn/rover-expedition/")
    assert url not in path.content.decode() and b"/problems/rover-planner/" in path.content
