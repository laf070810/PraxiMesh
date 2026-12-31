"""Independent checks for the causal decoder and its incremental interface."""

import json
import math
import os
import statistics
from pathlib import Path

import pytest
from django.conf import settings

from judge.backends import configured_sandbox
from judge.evaluator import evaluate
from judge.results import matches

SLUGS = ("causal-attention", "token-layer-norm", "decoder-block", "cached-decoder-step")


@pytest.fixture(scope="module")
def decoder():
    file = settings.CONTENT_ROOT / "candidates/mini-transformer.json"
    problems = json.loads(file.read_bytes())["problems"]
    assert tuple(p["id"] for p in problems) == SLUGS
    assert [len(p["tests"]) for p in problems] == [10, 10, 11, 11]
    assert all(sum(t["public"] for t in p["tests"]) == 3 for p in problems)
    return problems


def test_project_references_and_mistakes_fixture(decoder):
    mistakes = json.loads(
        Path(__file__).with_name("mini_transformer_incorrect_solutions.json").read_bytes()
    )
    assert set(mistakes) == set(SLUGS)
    assert [len(mistakes[key]) for key in SLUGS] == [4, 3, 5, 5]
    for problem in decoder:
        codes = {row["source"] for row in mistakes[problem["id"]]}
        assert len(codes) == len(mistakes[problem["id"]])
        assert problem["reference"] not in codes


@pytest.mark.sandbox
@pytest.mark.skipif(os.environ.get("RUN_SANDBOX_TESTS") != "1", reason="Needs a real judge")
def test_real_decoder_solutions(decoder):
    sandbox = configured_sandbox()
    sandbox.preflight()
    mistakes = json.loads(
        Path(__file__).with_name("mini_transformer_incorrect_solutions.json").read_bytes()
    )
    for problem in decoder:
        for mode, count in [("run", 3), ("submit", len(problem["tests"]))]:
            result = evaluate(problem, problem["reference"], mode, sandbox)
            assert result["verdict"] == "accepted", (problem["id"], mode, result["verdict"])
            assert result["passed"] == result["total"] == count
        for error in mistakes[problem["id"]]:
            result = evaluate(problem, error["source"], "submit", sandbox)
            assert result["verdict"] == "wrong_answer", (problem["id"], error["mistake"])

    # Feed the returned cache into the next isolated call. Check each output row
    # against the independently specified full-sequence result, including ties.
    block, step = decoder[-2:]
    for case in block["tests"]:
        xs, model = case["args"]
        past = {"K": [], "V": []}
        for x, row in zip(xs, case["expected"], strict=True):
            reply = sandbox.execute(step["reference"], "solve", [x, past, model])
            assert reply.verdict == "ok"
            expected = {key: [*past[key], linear(model[key], normalized(x))] for key in ("K", "V")}
            assert matches(reply.value, {"logits": row, "cache": expected}, step["comparison"])
            past = reply.value["cache"]


def normalized(x):
    scale = math.sqrt(statistics.pvariance(x) + 1e-5)
    mean = statistics.fmean(x)
    return [(v - mean) / scale for v in x]


def linear(matrix, x):
    return [math.fsum(a * b for a, b in zip(row, x, strict=True)) for row in matrix]


def weighted_average(q, keys, values):
    # Combine one point at a time, rescaling only the running sum when a new
    # maximum arrives. No attention matrix or softmax vector is materialized.
    peak = -math.inf
    total = 0.0
    numerator = [0.0] * len(values[0])
    for key, value in zip(keys, values, strict=True):
        score = linear([key], q)[0] / math.sqrt(len(q))
        top = max(score, peak)
        old, new = math.exp(peak - top), math.exp(score - top)
        numerator = [old * a + new * b for a, b in zip(numerator, value, strict=True)]
        total = old * total + new
        peak = top
    return [s / total for s in numerator]


def decode_prefix(inputs, model, past):
    rows = [normalized(x) for x in inputs]
    cache = {key: past[key] + [linear(model[key], row) for row in rows] for key in ("K", "V")}
    q = linear(model["Q"], rows[-1])
    context = weighted_average(q, cache["K"], cache["V"])
    y = [x + value for x, value in zip(inputs[-1], linear(model["O"], context), strict=True)]
    hidden = [max(0.0, x) for x in linear(model["up"], normalized(y))]
    residual = [a + b for a, b in zip(y, linear(model["down"], hidden), strict=True)]
    return {"cache": cache, "logits": linear(model["head"], normalized(residual))}


def test_review_all_rows_and_cache_entries(decoder):
    tolerance = {"kind": "numeric", "absolute": 1e-10, "relative": 1e-10}
    for problem in decoder:
        for case in problem["tests"]:
            args = case["args"]
            if problem["id"] == "causal-attention":
                q, k, v = args
                actual = [
                    weighted_average(query, k[:end], v[:end])
                    for end, query in enumerate(q, start=1)
                ]
            elif problem["id"] == "token-layer-norm":
                actual = [normalized(row) for row in args[0]]
            elif problem["id"] == "decoder-block":
                xs, model = args
                actual = [
                    decode_prefix(xs[:end], model, {"K": [], "V": []})["logits"]
                    for end in range(1, len(xs) + 1)
                ]
            else:
                x, past, model = args
                actual = decode_prefix([x], model, past)
            assert matches(actual, case["expected"], tolerance), (problem["id"], case["name"])


def test_worked_examples_and_causality(decoder):
    mask, norm, block, step = (problem["tests"] for problem in decoder)
    assert mask[0]["expected"] == [[2], [4], [36]]
    assert mask[3]["expected"] == [[2], [4], [0]]
    assert norm[0]["expected"][0] == norm[0]["expected"][1]
    assert norm[1]["expected"] == [[0, 0, 0]]
    assert block[3]["args"][0] == block[4]["args"][0][:-1]
    assert block[3]["expected"] == block[4]["expected"][:-1]
    assert step[0]["expected"]["cache"] == step[1]["args"][1]
    assert block[1]["expected"] == [row["expected"]["logits"] for row in step[:2]]
