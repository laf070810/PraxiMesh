"""Verify the image lesson from explicit padded rows and independently grouped pixels."""

import json
import os
from itertools import pairwise
from pathlib import Path

import pytest
from django.conf import settings

from core.content import compose_package, digest
from core.management.commands.sandbox_check import check_receipt
from judge.backends import configured_sandbox
from judge.evaluator import evaluate
from localization.packages import translated_fields

SLUGS = ("pixel-patch", "kernel-scan", "pool-switches", "edge-landmarks")


@pytest.fixture(scope="module")
def exercises():
    root = settings.CONTENT_ROOT
    data = json.loads((root / "candidates/image-edges.json").read_bytes())
    assert tuple(p["id"] for p in data["problems"]) == SLUGS
    assert [len(p["tests"]) for p in data["problems"]] == [10, 12, 11, 13]
    return data["problems"]


def mistakes():
    return json.loads(Path(__file__).with_name("image_edges_incorrect_solutions.json").read_bytes())


def test_bilingual_lesson_and_variants(exercises):
    root = settings.CONTENT_ROOT
    bundle = compose_package(root / "starter.json", [root / "candidates/image-edges.json"])
    translations = json.loads((root / "candidates/image-edges-en.json").read_bytes())
    for name, count in [("nodes", 11), ("problems", 4)]:
        originals = {item["id"]: item for item in bundle[name]}
        assert len({item["id"] for item in translations[name]}) == count
        for item in translations[name]:
            source = originals[item["id"]]
            assert digest(source) == item["source_digest"]
            translated_fields(item["fields"], source, problem=name == "problems")
    variants = mistakes()
    assert tuple(variants) == SLUGS
    for p, n in zip(exercises, (5, 7, 6, 8), strict=True):
        assert sum(case["public"] for case in p["tests"]) == 3
        sources = {item["source"] for item in variants[p["id"]]}
        assert len(sources) == n and p["reference"] not in sources


def dimensions(grid, low=0, high=9):
    assert 1 <= len(grid) <= 16 and 1 <= len(grid[0]) <= 16
    assert all(len(row) == len(grid[0]) for row in grid)
    assert all(type(v) is int and low <= v <= high for row in grid for v in row)
    return len(grid), len(grid[0])


def padded(image, mode):
    assert mode in ("zero", "edge")
    if mode == "zero":
        blank = [0] * (len(image[0]) + 2)
        return [blank] + [[0, *row, 0] for row in image] + [blank]
    return [[row[0], *row, row[-1]] for row in [image[0], *image, image[-1]]]


def test_neighborhoods_and_feature_maps(exercises):
    for case in exercises[0]["tests"]:
        image, r, c, mode = case["args"]
        h, w = dimensions(image)
        assert 0 <= r < h and 0 <= c < w
        assert [line[c : c + 3] for line in padded(image, mode)[r : r + 3]] == case["expected"]
    for case in exercises[1]["tests"]:
        image, kernel, stride, mode = case["args"]
        h, w = dimensions(image)
        assert dimensions(kernel, -3, 3) == (3, 3) and stride in (1, 2, 3)
        expanded = padded(image, mode)
        # Add nine weighted, shifted images before subsampling either dimension.
        output = [[0] * w for _ in range(h)]
        for dy, line in enumerate(kernel):
            for dx, value in enumerate(line):
                for r, row in enumerate(expanded[dy : dy + h]):
                    for c, v in enumerate(row[dx : dx + w]):
                        output[r][c] += value * v
        assert [row[::stride] for row in output[::stride]] == case["expected"], case["name"]
    assert exercises[1]["tests"][0]["expected"] == [[0, 6, 6], [0, 6, 6]]


def winners(values, size):
    assert type(size) is int and 1 <= size <= 6
    groups = {}
    for r, line in enumerate(values):
        for c, value in enumerate(line):
            groups.setdefault((r // size, c // size), []).append((-value, r, c))
    return {tile: min(group)[1:] for tile, group in groups.items()}


def test_tile_order_and_signed_gradients(exercises):
    for case in exercises[2]["tests"]:
        values, size = case["args"]
        dimensions(values, -250, 250)
        tiles = winners(values, size)
        rows = {}
        for tile in sorted(tiles):
            r, c = tiles[tile]
            rows.setdefault(tile[0], []).append([values[r][c], r, c])
        assert list(rows.values()) == case["expected"], case["name"]
    for case in exercises[3]["tests"]:
        image, size, threshold = case["args"]
        h, w = dimensions(image)
        assert 1 <= threshold <= 18

        # Adjacent first differences telescope to the two-neighbor difference.
        def steps(line):
            slopes = [0] + [b - a for a, b in pairwise(line)] + [0]
            return [a + b for a, b in pairwise(slopes)]

        gx = [steps(row) for row in image]
        gy = [steps(col) for col in zip(*image, strict=True)]
        strength = [[abs(gx[r][c]) + abs(gy[c][r]) for c in range(w)] for r in range(h)]
        tiles = winners(strength, size)
        peaks = []
        for tile in sorted(tiles):
            r, c = tiles[tile]
            if strength[r][c] >= threshold:
                peaks.append([r, c, gx[r][c], gy[c][r]])
        assert peaks == case["expected"], case["name"]
    assert exercises[3]["tests"][2]["expected"] == [[1, 1, -6, 6]]
    assert exercises[3]["tests"][10]["expected"] == [[2, 0, -9, 5], [0, 5, -9, 4]]


@pytest.mark.sandbox
@pytest.mark.skipif(os.environ.get("RUN_SANDBOX_TESTS") != "1", reason="Needs a real judge")
def test_real_image_solutions(exercises):
    sandbox = configured_sandbox()
    identity = sandbox.preflight()
    if settings.JUDGE_BACKEND == "wasi":
        check_receipt(identity)
    variants = mistakes()
    for p in exercises:
        for mode, total in (("run", 3), ("submit", len(p["tests"]))):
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


def test_image_path_filter_translation_withdrawal_and_download(catalog, client):
    from core.lesson_packs import IMAGE_EDGES, extend
    from core.models import KnowledgeNode
    from scripts.browser_acceptance import frozen_browser_features

    url = "/learn/tutorial-edge-filter/"
    assert client.get(url).status_code == 404
    assert frozen_browser_features({})["BROWSER_PIXELS_LAB"] == "0"
    files = {"templates/learning/pixels_lab.html": "a" * 64}
    assert frozen_browser_features(files)["BROWSER_PIXELS_LAB"] == "1"
    extend([IMAGE_EDGES], apply=True)
    for language, heading in (
        ("en", "Trace one pixel through the filter"),
        ("zh-hans", "自己算一格，再看整张图"),
    ):
        client.cookies["django_language"] = language
        for key, value in [
            ("path", "pixels-to-edges"),
            ("domain", "computer-vision"),
            ("topic", "image-filters"),
        ]:
            filtered = client.get("/practice/", {key: value})
            assert {card["id"] for card in filtered.context["page"]} == set(SLUGS)
        assert heading in client.get(url).content.decode()
        offline = client.get(url, {"download": "html"})
        assert offline.status_code == 200 and heading in offline.content.decode()
        assert b"pixels-lab" in offline.content and b"def solve(" not in offline.content
        assert b"pixel-change" in offline.content
        for term in ("互相关", "cross-correlation"):
            found = client.get("/learn/", {"kind": "interactive", "q": term})
            assert {item["id"] for item in found.context["page"]} == {"tutorial-edge-filter"}
    lesson = KnowledgeNode.objects.get(pk="tutorial-edge-filter")
    lesson.data = {**lesson.data, "body": "New kernel."}
    lesson.save()
    assert b"pixels-lab" not in client.get(url).content
    assert client.get(url, {"download": "html"}).status_code == 404
    KnowledgeNode.objects.filter(pk=lesson.pk).update(published=False)
    assert client.get(url).status_code == 404
    path = client.get("/learn/pixels-to-edges/").content.decode()
    assert url not in path and "/problems/kernel-scan/" in path
