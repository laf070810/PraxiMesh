"""Cross-check the observatory lessons and their independent Python exercises."""

import json
import math
import os
from itertools import combinations, pairwise, product
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command

from core.content import compose_package, digest, import_package
from core.models import KnowledgeNode, Problem, ProblemVersion
from judge.backends import configured_sandbox
from judge.evaluator import evaluate

BASE = ("cuda", "numpy-attention", "cuda-optimization")
SLUGS = ("observing-nights", "supply-routes", "telescope-windows")


@pytest.fixture(scope="module")
def observatory():
    path = settings.CONTENT_ROOT / "candidates/observatory.json"
    return {p["id"]: p for p in json.loads(path.read_bytes())["problems"]}


def schedule_total(slots):
    """Enumerate subsets in chronological order, independent of the prefix recurrence."""
    if len(slots) > 15:
        # The longest calendars have a closed form or permit every booking.
        assert all(a[1] <= b[0] for a, b in pairwise(slots))
        return sum(s[2] for s in slots)
    best = 0
    for flags in product((False, True), repeat=len(slots)):
        used = [slot for take, slot in zip(flags, slots, strict=True) if take]
        if all(a[1] <= b[0] for a, b in pairwise(used)):
            best = max(best, sum(s[2] for s in used))
    return best


def route_costs(grid):
    """Enumerate whole paths by choosing which steps go down."""
    down, right = len(grid) - 1, len(grid[0]) - 1
    if down + right > 12:
        assert all(cost == 0 for row in grid for cost in row)
        return [0, math.comb(down + right, down)]
    fees = []
    for indices in combinations(range(down + right), down):
        i = j = 0
        path = [grid[i][j]]
        for k in range(down + right):
            if k in indices:
                i += 1
            else:
                j += 1
            path.append(grid[i][j])
        if -1 not in path:
            fees.append(sum(path))
    return [min(fees), fees.count(min(fees))] if fees else [-1, 0]


@pytest.mark.parametrize("slug", SLUGS)
def test_expected_results_without_running_reference(observatory, slug):
    for case in observatory[slug]["tests"]:
        (data,) = case["args"]
        if slug == "observing-nights" and len(data) > 15:
            assert len(set(data)) == 1 and data[0] > 0
            answer = ((len(data) + 1) // 2) * data[0]
        elif slug == "observing-nights":
            answer = schedule_total([(i, i + 2, score) for i, score in enumerate(data)])
        elif slug == "supply-routes":
            answer = route_costs(data)
        else:
            answer = schedule_total(sorted(data))
        assert case["expected"] == answer, case["name"]


@pytest.mark.sandbox
@pytest.mark.skipif(os.environ.get("RUN_SANDBOX_TESTS") != "1", reason="Needs a real judge")
def test_real_observatory_solutions(observatory):
    sandbox = configured_sandbox()
    sandbox.preflight()
    mistakes = json.loads(
        Path(__file__).with_name("observatory_incorrect_solutions.json").read_bytes()
    )
    assert set(mistakes) == set(observatory) == set(SLUGS)
    for slug, problem in observatory.items():
        for mode in ("run", "submit"):
            result = evaluate(problem, problem["reference"], mode, sandbox)
            assert result["verdict"] == "accepted", (slug, mode)
            assert (
                result["passed"]
                == result["total"]
                == sum(1 for case in problem["tests"] if mode == "submit" or case["public"])
            )
        assert len(mistakes[slug]) == 3
        for variant in mistakes[slug]:
            result = evaluate(problem, variant["source"], "submit", sandbox)
            assert result["verdict"] == "wrong_answer", (slug, variant["mistake"])


def test_new_path_adds_only_its_own_ids_and_is_bilingual(catalog, client, observatory):
    root = settings.CONTENT_ROOT
    old = compose_package(root / "starter.json", [root / f"candidates/{n}.json" for n in BASE])
    assert digest(old) == "935bfd45e44a1aa6729949871b612476f760731b966133558da55e9b812bc159"
    import_package(old)
    previous = dict(Problem.objects.values_list("pk", "current_id"))
    for _ in range(2):
        call_command("content_import", translations=str(root / "en.json"))
    assert dict(Problem.objects.filter(pk__in=previous).values_list("pk", "current_id")) == previous
    assert Problem.objects.count() == ProblemVersion.objects.count() == 60
    assert KnowledgeNode.objects.filter(published=True, kind="path").count() == 18
    for node in old["nodes"]:
        assert KnowledgeNode.objects.get(pk=node["id"], published=True).data == node
    steps = KnowledgeNode.objects.get(pk="observatory-planning").data["steps"]
    assert [s["target"] for s in steps[1::2]] == list(SLUGS)
    for lang, name in (
        ("zh-hans", "观测站里的动态规划"),
        ("en", "Dynamic programming at the observatory"),
    ):
        client.defaults["HTTP_ACCEPT_LANGUAGE"] = lang
        path = client.get("/learn/observatory-planning/")
        assert name in path.content.decode()
        page = client.get("/practice/", {"path": "observatory-planning"})
        assert {c["id"] for c in page.context["page"]} == set(SLUGS)
        for i, slug in enumerate(SLUGS):
            exercise = f"/problems/{slug}/"
            tutorial = f"/learn/{steps[i * 2]['target']}/"
            assert tutorial.encode() in path.content and exercise.encode() in path.content
            assert exercise.encode() in client.get(tutorial).content
            response = client.get(exercise)
            assert tutorial.encode() in response.content
            assert response.context["problem"]["content_language"] == lang
            public = client.get(f"/api/v1/problems/{slug}/").json()
            problem = observatory[slug]
            assert public["source_digest"] == digest(problem)
            assert len(public["public_tests"]) == 3
            for payload in (str(public), response.content.decode()):
                assert problem["reference"] not in payload
                assert all(t["name"] not in payload for t in problem["tests"] if not t["public"])


def test_map_is_bound_to_its_worked_example(catalog, client):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    node = KnowledgeNode.objects.get(pk="tutorial-route-ties")
    url = f"/learn/{node.pk}/"
    for lang, heading in (("zh-hans", "试一试，封掉一格"), ("en", "Try closing a cell")):
        page = client.get(url, HTTP_ACCEPT_LANGUAGE=lang)
        assert heading in page.content.decode() and b"route-map" in page.content
        assert b'class="route-lab" hidden' in page.content
    assert b"route-map" not in client.get("/learn/tutorial-night-plans/").content
    node.data = {**node.data, "body": "Another map"}
    node.save()
    article = client.get(url)
    assert b"Another map" in article.content and b"route-map" not in article.content
    node.published = False
    node.save()
    assert client.get(url).status_code == 404
