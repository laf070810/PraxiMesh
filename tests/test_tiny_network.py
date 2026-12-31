"""Check the small network examples independently of the submitted Python."""

import json
import os
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command

from core.content import digest
from core.models import KnowledgeNode
from judge.backends import configured_sandbox
from judge.evaluator import evaluate

SLUGS = ("relu-layer", "two-layer-prediction", "minibatch-update")


@pytest.fixture(scope="module")
def network():
    data = json.loads((settings.CONTENT_ROOT / "candidates/tiny-network.json").read_bytes())
    assert tuple(p["id"] for p in data["problems"]) == SLUGS
    return data["problems"]


def dot(row, x):
    return sum(w * t for w, t in zip(row, x, strict=True))


def signals(x, model):
    return [dot(w, x) + b for w, b in zip(model["W"], model["b"], strict=True)]


def predict(x, model, gates):
    active = [z if on else 0 for z, on in zip(signals(x, model), gates, strict=True)]
    return dot(model["v"], active) + model["c"]


def check_step(xs, targets, model, rate, answer):
    # Freeze the original gates, including a closed gate at the kink. With only
    # one parameter varying the prediction is affine, so the loss is quadratic.
    # The symmetric difference at ±1 is therefore the exact derivative.
    gates = [[z > 0 for z in signals(x, model)] for x in xs]

    def loss(parameters):
        errors = (
            predict(x, parameters, mask) - y for x, y, mask in zip(xs, targets, gates, strict=True)
        )
        return sum(e * e for e in errors) / Fraction(len(xs))

    def check(parameter, actual, path):
        if isinstance(parameter, (dict, list)):
            if isinstance(parameter, dict):
                assert parameter.keys() == actual.keys()
            else:
                assert len(parameter) == len(actual)
            for k in parameter if isinstance(parameter, dict) else range(len(parameter)):
                check(parameter[k], actual[k], (*path, k))
            return
        perturbed = deepcopy(model)
        container = perturbed
        for key in path[:-1]:
            container = container[key]
        container[path[-1]] += 1
        plus = loss(perturbed)
        container[path[-1]] -= 2
        gradient = (plus - loss(perturbed)) / 2
        assert float(parameter - rate * gradient) == float(actual), path

    check(model, answer, ())


def test_review_every_example_with_exact_arithmetic(network):
    assert [len(p["tests"]) for p in network] == [10, 10, 11]
    for problem in network:
        assert sum(case["public"] for case in problem["tests"]) == 3
        for case in problem["tests"]:
            args = json.loads(json.dumps(case["args"]), parse_float=Fraction)
            expected = case["expected"]
            if problem["id"] == "relu-layer":
                x, rows, biases = args
                assert expected == [max(0, z) for z in signals(x, dict(W=rows, b=biases))]
            elif problem["id"] == "two-layer-prediction":
                x, model = args
                assert expected == predict(x, model, [z > 0 for z in signals(x, model)])
            else:
                check_step(*args, expected)


@pytest.mark.sandbox
@pytest.mark.skipif(os.environ.get("RUN_SANDBOX_TESTS") != "1", reason="Needs a real judge")
def test_real_network_solutions(network):
    sandbox = configured_sandbox()
    sandbox.preflight()
    variants = json.loads(
        Path(__file__).with_name("tiny_network_incorrect_solutions.json").read_bytes()
    )
    assert set(variants) == set(SLUGS)
    assert [len(variants[k]) for k in SLUGS] == [3, 3, 4]
    for problem in network:
        slug = problem["id"]
        for mode, count in [("run", 3), ("submit", len(problem["tests"]))]:
            result = evaluate(problem, problem["reference"], mode, sandbox)
            assert result["verdict"] == "accepted", (slug, mode, result["verdict"])
            assert result["passed"] == result["total"] == count
        for variant in variants[slug]:
            result = evaluate(problem, variant["source"], "submit", sandbox)
            assert result["verdict"] == "wrong_answer", (slug, variant["mistake"])


def test_bilingual_path_and_private_tests(catalog, client, network):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    path = "tiny-neural-network"
    steps = KnowledgeNode.objects.get(pk=path).data["steps"]
    assert [s["target"] for s in steps[1::2]] == ["gradient-step", *SLUGS]
    for lang, title in (
        ("zh-hans", "从零训练一个小型神经网络"),
        ("en", "Train a small neural network from scratch"),
    ):
        client.defaults["HTTP_ACCEPT_LANGUAGE"] = lang
        page = client.get(f"/learn/{path}/")
        assert title in page.content.decode()
        rows = client.get("/practice/", {"path": path}).context["page"]
        assert {c["id"] for c in rows} == {"gradient-step", *SLUGS}
        for lesson, problem in zip(steps[2::2], network, strict=True):
            exercise = f"/problems/{problem['id']}/"
            tutorial = f"/learn/{lesson['target']}/"
            assert tutorial.encode() in page.content and exercise.encode() in page.content
            assert exercise.encode() in client.get(tutorial).content
            response = client.get(exercise)
            assert tutorial.encode() in response.content
            assert response.context["problem"]["content_language"] == lang
            public = client.get(f"/api/v1/problems/{problem['id']}/").json()
            assert public["source_digest"] == digest(problem)
            assert len(public["public_tests"]) == 3
            for body in (str(public), response.content.decode()):
                assert problem["reference"] not in body
                assert all(t["name"] not in body for t in problem["tests"] if not t["public"])


def test_switches_only_appear_with_the_reviewed_tutorial(catalog, client):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    node = KnowledgeNode.objects.get(pk="tutorial-xor-lights")
    url = f"/learn/{node.pk}/"
    for lang, heading in (("zh-hans", "哪条路能点亮灯？"), ("en", "Which path lights the lamp?")):
        response = client.get(url, HTTP_ACCEPT_LANGUAGE=lang)
        assert heading in response.content.decode()
        assert b'class="xor-lab" hidden' in response.content
    assert b"xor-lab" not in client.get("/learn/tutorial-relu-gate/").content
    node.data = {**node.data, "body": "A different example"}
    node.save()
    changed = client.get(url)
    assert b"A different example" in changed.content and b"xor-lab" not in changed.content
    node.published = False
    node.save()
    assert client.get(url).status_code == 404
