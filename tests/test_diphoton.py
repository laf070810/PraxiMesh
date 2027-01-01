"""Exercise the synthetic diphoton analysis without running solution code on the host."""

import csv
import json
import math
import os
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

import pytest
from django.conf import settings

from judge.backends import configured_sandbox
from judge.evaluator import evaluate

SLUGS = ("diphoton-mass", "mass-histogram", "sideband-yield")


@pytest.fixture(scope="module")
def lessons():
    return json.loads((settings.CONTENT_ROOT / "candidates/diphoton.json").read_bytes())


def totals(masses, edges):
    assert 2 <= len(edges) <= 33 and len(masses) <= 256
    assert all(0 <= m <= 1_000_000 for m in masses + edges)
    assert all(a < b for a, b in pairwise(edges))
    return {
        "underflow": sum(m < edges[0] for m in masses),
        "counts": [sum(a <= m < b for m in masses) for a, b in pairwise(edges)],
        "overflow": sum(m >= edges[-1] for m in masses),
    }


def check_yield(args, answer):
    edges, counts, lo, hi = args
    assert len(edges) == len(counts) + 1 and 1 <= lo < hi < len(counts) <= 32
    assert all(type(n) is int and 0 <= n <= 1_000_000 for n in edges + counts)
    totals([], edges)
    inside = range(lo, hi)
    widths = [b - a for a, b in pairwise(edges)]
    left_right = sum(w for i, w in enumerate(widths) if i not in inside)
    density = Fraction(sum(n for i, n in enumerate(counts) if i not in inside), left_right)
    background = sum(density * widths[i] for i in inside)
    # A linear contrast of independent Poisson counts has one squared weight per bin.
    outside = -Fraction(sum(widths[i] for i in inside), left_right)
    weights = [1 if i in inside else outside for i in range(len(counts))]
    estimate = sum(w * n for w, n in zip(weights, counts, strict=True))
    variance = sum(w**2 * n for w, n in zip(weights, counts, strict=True))
    assert answer["background"] == float(background)
    assert answer["signal"] == float(estimate)
    assert math.isclose(answer["sigma"], math.sqrt(variance), rel_tol=1e-14)


def test_synthetic_events_and_counting_errors(lessons):
    assert [p["id"] for p in lessons["problems"]] == list(SLUGS)
    assert [len(p["tests"]) for p in lessons["problems"]] == [11, 10, 11]
    for problem in lessons["problems"]:
        assert sum(case["public"] for case in problem["tests"]) == 3
        for case in problem["tests"]:
            args, expected = case["args"], case["expected"]
            if problem["id"] == "diphoton-mass":
                for energy, *p in args:
                    assert 1 <= energy <= 1_000_000 and len(p) == 3
                    assert energy**2 == sum(t**2 for t in p)
                energy, *p = [a + b for a, b in zip(*args, strict=True)]
                assert expected == math.sqrt(energy**2 - sum(x**2 for x in p))
            elif problem["id"] == "mass-histogram":
                assert expected == totals(*args)
            else:
                check_yield(args, expected)


def test_worked_example_follows_the_same_events(lessons):
    _, histogram, yield_problem = lessons["problems"]
    example = histogram["tests"][2]
    masses, edges = example["args"]
    assert len(masses) == 22
    with (settings.BASE_DIR / "static/diphoton-pairs-v1.csv").open(newline="") as sample:
        rows = csv.reader(sample)
        assert next(rows) == "event,E1,px1,py1,pz1,E2,px2,py2,pz2".split(",")
        reconstructed = {}
        for row in rows:
            event, e1, x1, y1, z1, e2, x2, y2, z2 = map(int, row)
            assert event not in reconstructed
            assert 0 < e1 <= 1_000_000 and e1**2 == x1**2 + y1**2 + z1**2
            assert 0 < e2 <= 1_000_000 and e2**2 == x2**2 + y2**2 + z2**2
            reconstructed[event] = math.sqrt(2 * (e1 * e2 - x1 * x2 - y1 * y2 - z1 * z2))
    assert sorted(reconstructed.values()) == masses
    assert example["expected"] == {"counts": [3, 1, 6, 8, 1, 3], "underflow": 0, "overflow": 0}
    for case, limits, error in zip(
        yield_problem["tests"][:2], [(120, 140), (110, 150)], [3.81, 4.32], strict=True
    ):
        a, counts, lo, hi = case["args"]
        assert a == edges and counts == example["expected"]["counts"]
        assert (edges[lo], edges[hi]) == limits
        assert case["expected"]["signal"] == 12
        assert round(case["expected"]["sigma"], 2) == error


@pytest.mark.sandbox
@pytest.mark.skipif(os.environ.get("RUN_SANDBOX_TESTS") != "1", reason="Needs a real judge")
def test_real_diphoton_solutions(lessons):
    sandbox = configured_sandbox()
    sandbox.preflight()
    mistakes = json.loads(
        Path(__file__).with_name("diphoton_incorrect_solutions.json").read_bytes()
    )
    assert set(mistakes) == set(SLUGS)
    assert [len(mistakes[k]) for k in SLUGS] == [4, 4, 5]
    for problem in lessons["problems"]:
        slug = problem["id"]
        for mode, size in [("run", 3), ("submit", len(problem["tests"]))]:
            result = evaluate(problem, problem["reference"], mode, sandbox)
            assert result["verdict"] == "accepted", (slug, mode, result["verdict"])
            assert result["passed"] == result["total"] == size
        for variant in mistakes[slug]:
            result = evaluate(problem, variant["source"], "submit", sandbox)
            assert result["verdict"] == "wrong_answer", (
                slug,
                variant["mistake"],
                result["verdict"],
            )


def test_course_keeps_old_ids_and_translates_only_the_reviewed_versions(catalog, client, lessons):
    from django.core.management import call_command

    from core.content import compose_package, digest, import_package
    from core.models import KnowledgeNode, Problem, ProblemVersion

    root = settings.CONTENT_ROOT
    parts = ("cuda", "numpy-attention", "cuda-optimization", "observatory", "tiny-network")
    old = compose_package(root / "starter.json", [root / f"candidates/{p}.json" for p in parts])
    assert digest(old) == "b90e37c7c01dbd04ece8eb816360fe110cf8962b372758d695ede0d7f4374034"
    import_package(old)
    prior = dict(Problem.objects.values_list("pk", "current_id"))
    for _ in range(2):
        call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    assert dict(Problem.objects.filter(pk__in=prior).values_list("pk", "current_id")) == prior
    assert Problem.objects.count() == ProblemVersion.objects.count() == 56
    path = KnowledgeNode.objects.get(pk="diphoton-spectrum")
    assert [s["target"] for s in path.data["steps"][1::2]] == ["dot-product", *SLUGS]
    for language, heading in [
        ("zh-hans", "从两束光子到一张质量谱"),
        ("en", "From two photons to a mass spectrum"),
    ]:
        locale = {"HTTP_ACCEPT_LANGUAGE": language}
        assert heading in client.get(f"/learn/{path.pk}/", **locale).content.decode()
        for problem in lessons["problems"]:
            slug = problem["id"]
            page = client.get(f"/problems/{slug}/", **locale)
            assert page.context["problem"]["content_language"] == language
            public = client.get(f"/api/v1/problems/{slug}/", **locale).json()
            assert public["source_digest"] == digest(problem)
            assert len(public["public_tests"]) == 3
            for text in (str(public), page.content.decode()):
                assert problem["reference"] not in text
                assert not any(t["name"] in text for t in problem["tests"] if not t["public"])


def test_add_only_this_course_to_a_starter_site(catalog, client):
    from core.content import ContentError
    from core.lesson_packs import DIPHOTON, extend
    from core.models import KnowledgeNode, Problem

    existing = dict(Problem.objects.values_list("pk", "current_id"))
    preview = extend([DIPHOTON])
    assert len(preview[DIPHOTON]["nodes"]["add"]) == 9
    assert preview[DIPHOTON]["problems"]["add"] == list(SLUGS)
    assert not KnowledgeNode.objects.filter(pk="diphoton-spectrum").exists()
    assert extend([DIPHOTON], apply=True) == dict(preview, mode="apply")
    assert extend([DIPHOTON], apply=True)[DIPHOTON]["problems"]["keep"] == list(SLUGS)
    assert dict(Problem.objects.filter(pk__in=existing).values_list("pk", "current_id")) == existing
    assert Problem.objects.count() == len(existing) + 3
    assert (
        b"signal yield"
        in client.get("/problems/sideband-yield/", HTTP_ACCEPT_LANGUAGE="en").content
    )
    KnowledgeNode.objects.filter(pk="mass-spectra").update(published=False)
    with pytest.raises(ContentError):
        extend([DIPHOTON], apply=True)
    assert not KnowledgeNode.objects.get(pk="mass-spectra").published


def test_window_uses_only_the_original_lesson(catalog, client):
    from django.core.management import call_command

    from core.models import KnowledgeNode
    from scripts.browser_acceptance import frozen_browser_features

    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    slug = "tutorial-mass-window"
    query = {"kind": "interactive", "q": "Sideband subtraction", "domain": "high-energy-physics"}
    results = client.get("/learn/", query)
    assert [node["id"] for node in results.context["page"]] == [slug]
    url = f"/learn/{slug}/?experiment=1"
    assert url.encode() in results.content
    body = client.get(url, HTTP_ACCEPT_LANGUAGE="en").content
    assert body.index(b'class="spectrum-lab"') < body.index(b'class="article-body"')
    assert b'download="diphoton-pairs-v1.csv"' in body
    assert b"/problems/sideband-yield/" in body
    article = KnowledgeNode.objects.get(pk=slug)
    article.data = {**article.data, "body": "Different binning"}
    article.save()
    changed = client.get(url)
    assert b"Different binning" in changed.content
    assert b"spectrum-lab" not in changed.content and b"diphoton-pairs" not in changed.content
    assert not client.get("/learn/", query).context["page"]
    article.published = False
    article.save()
    assert client.get(url).status_code == 404
    marker = "templates/learning/spectrum_lab.html"
    assert frozen_browser_features({})["BROWSER_SPECTRUM_LAB"] == "0"
    assert frozen_browser_features({marker: "a" * 64})["BROWSER_SPECTRUM_LAB"] == "1"
