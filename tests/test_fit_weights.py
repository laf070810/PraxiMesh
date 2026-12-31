"""Analytic calibration example and exact tutorial binding."""

import math

import pytest
from django.conf import settings
from django.core.management import call_command

from core.lesson_packs import FIT_WEIGHTS, extend
from core.models import KnowledgeNode, Problem
from judge.scientific import fit_oracle
from scripts.browser_acceptance import frozen_browser_features

SLUG = "tutorial-fit-weights"


@pytest.mark.parametrize("ratio", [0.5, 0.75, 1, 1.25, 1.5, 1.75, 2])
@pytest.mark.parametrize("scale", [1, 2])
def test_five_readings_match_closed_form_and_evaluator(ratio, scale):
    w = 1 / ratio**2
    data = {"x": [0, 1, 2, 3, 4], "y": [1, 2, 3, 4, 8], "sigma": [scale] * 4 + [ratio * scale]}
    answer = fit_oracle(data)
    a, b = answer["parameters"]
    assert a == pytest.approx(2 / (2 + 3 * w))
    assert b == pytest.approx(2 - a)
    assert answer["covariance"][1][1] == pytest.approx(scale**2 * (4 + w) / (20 + 30 * w))
    chi = math.fsum(
        ((a + b * x - y) / s) ** 2
        for x, y, s in zip(data["x"], data["y"], data["sigma"], strict=True)
    )
    assert chi == pytest.approx(18 * w / (2 + 3 * w) / scale**2)


def test_fit_tutorial_link_obeys_edition_and_visibility(catalog, client):
    task = "/problems/weighted-line-fit/"
    article = f"/learn/{SLUG}/"
    link = article + "?experiment=1"
    version = Problem.objects.get(pk="weighted-line-fit").current_id
    assert link not in client.get(task).content.decode()
    assert extend([FIT_WEIGHTS])[FIT_WEIGHTS]["nodes"] == {"add": [SLUG], "keep": []}
    assert not KnowledgeNode.objects.filter(pk=SLUG).exists()
    assert extend([FIT_WEIGHTS], apply=True)[FIT_WEIGHTS]["problems"] == {"add": [], "keep": []}
    assert Problem.objects.get(pk="weighted-line-fit").current_id == version
    assert link in client.get(task).content.decode()
    assert link not in client.get("/problems/train-linear-model/").content.decode()
    en = client.get(link, HTTP_ACCEPT_LANGUAGE="en-US")
    assert b"Which point pulls the line?" in en.content and task in en.content.decode()
    other = KnowledgeNode.objects.get(pk=SLUG)
    KnowledgeNode.objects.filter(pk=SLUG).update(data={**other.data, "body": "Revised calibration"})
    assert b"fit-lab" not in client.get(link).content
    assert link not in client.get(task).content.decode()
    assert client.get(article + "?download=html").status_code == 404
    KnowledgeNode.objects.filter(pk=SLUG).update(data=other.data, published=False)
    assert link not in client.get(task).content.decode()
    assert client.get(link).status_code == 404


def test_public_fit_lesson_can_be_found_in_either_language(catalog, client):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    for query in ["卡方", "parameter covariance"]:
        response = client.get("/learn/", {"q": query, "kind": "interactive"})
        assert SLUG in {n["id"] for n in response.context["page"]}
    assert frozen_browser_features({})["BROWSER_FIT_LAB"] == "0"
    assert (
        frozen_browser_features({"templates/learning/fit_lab.html": "a" * 64})["BROWSER_FIT_LAB"]
        == "1"
    )
