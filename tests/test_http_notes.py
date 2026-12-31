"""Independently check the HTTP exercises. Submitted programs only run in WASI."""

import json
import os
import re
from collections import defaultdict
from pathlib import Path

import pytest
from django.conf import settings

from core.content import compose_package, digest
from judge.backends import configured_sandbox
from judge.evaluator import evaluate
from localization.packages import translated_fields

KEYS = ("note-route", "read-note", "conditional-save", "note-service")
ROUTE = re.compile(r"/notes/([a-z][a-z0-9-]{0,11})(?:\?.*)?")
MISSING = [404, {}, None]
DENIED = [412, {}, None]


@pytest.fixture(scope="module")
def exercises():
    root = settings.CONTENT_ROOT
    path = root / "candidates/http-notes.json"
    pack = json.loads(path.read_bytes())
    rows = pack["problems"]
    assert tuple(p["id"] for p in rows) == KEYS
    assert [len(p["tests"]) for p in rows] == [16, 10, 12, 14]
    assert all(sum(t["public"] for t in p["tests"]) == 3 for p in rows)
    return rows


def mistakes():
    return json.loads(Path(__file__).with_name("http_notes_incorrect_solutions.json").read_bytes())


def test_candidate_matches_programming_foundations_and_translation(exercises):
    root = settings.CONTENT_ROOT
    pack = compose_package(root / "starter.json", [root / "candidates/http-notes.json"])
    english = json.loads((root / "candidates/http-notes-en.json").read_bytes())
    for section, size in [("nodes", 11), ("problems", 4)]:
        sources = {p["id"]: p for p in pack[section]}
        assert len(english[section]) == size
        for entry in english[section]:
            source = sources[entry["id"]]
            assert entry["source_digest"] == digest(source)
            translated_fields(entry["fields"], source, problem=section == "problems")
    variants = mistakes()
    assert tuple(variants) == KEYS
    for p, size in zip(exercises, [4, 4, 4, 8], strict=True):
        sources = {item["source"] for item in variants[p["id"]]}
        assert len(sources) == size and p["reference"] not in sources


@pytest.mark.sandbox
@pytest.mark.skipif(os.environ.get("RUN_SANDBOX_TESTS") != "1", reason="Needs a real judge")
def test_real_http_notes(exercises):
    sandbox = configured_sandbox()
    sandbox.preflight()
    variants = mistakes()
    for problem in exercises:
        for mode, count in [("run", 3), ("submit", len(problem["tests"]))]:
            result = evaluate(problem, problem["reference"], mode, sandbox)
            assert result["verdict"] == "accepted", (problem["id"], mode, result["verdict"])
            assert result["passed"] == result["total"] == count
        for error in variants[problem["id"]]:
            result = evaluate(problem, error["source"], "submit", sandbox)
            assert result["verdict"] == "wrong_answer", (
                problem["id"],
                error["mistake"],
                result["verdict"],
            )


def test_function_answers(exercises):
    for case in exercises[0]["tests"]:
        (target,) = case["args"]
        assert len(target) <= 120
        match = ROUTE.fullmatch(target)
        assert case["expected"] == (match[1] if match else None)
    for case in exercises[1]["tests"]:
        table, name = case["args"]
        wanted = MISSING
        if name in table:
            n, body = table[name]
            wanted = [200, {"ETag": json.dumps(str(n))}, body]
        assert case["expected"] == wanted
    for case in exercises[2]["tests"]:
        method, tag, headers = case["args"]
        if tag is None:
            expected = 404 if method == "DELETE" else 201 if "If-None-Match" in headers else 412
        else:
            expected = 204 if headers == {"If-Match": tag} else 412
        assert case["expected"] == expected


def test_service_responses_from_each_names_ordered_write_history(exercises):
    """Count earlier successful writes. A tombstone records deletion without losing history."""
    outcomes = set()
    sizes = []
    for case in exercises[-1]["tests"]:
        history = defaultdict(list)
        instances = set()
        for op, item in zip(case["operations"], case["expected"], strict=True):
            if "new" in op:
                instances.add(op["new"])
                assert item == {"value": None}
                continue
            method, target, headers, text = op["args"]
            match = ROUTE.fullmatch(target)
            assert len(target) <= 120
            if not match:
                assert item == {"value": MISSING}
                continue
            writes = history[op["call"], match[1]]
            current = writes[-1] if writes else None
            serial = sum(value is not None for value in writes)
            tag = json.dumps(str(serial))
            expected = MISSING
            if method == "POST":
                expected = [405, {"Allow": "GET, PUT, DELETE"}, None]
            elif method == "GET":
                if current is not None:
                    expected = [200, {"ETag": tag}, current]
            elif method == "DELETE":
                if current is not None:
                    if headers == {"If-Match": tag}:
                        writes.append(None)
                        expected = [204, {}, None]
                    else:
                        expected = DENIED
            else:
                assert method == "PUT" and isinstance(text, str) and len(text) <= 80
                condition = {"If-None-Match": "*"} if current is None else {"If-Match": tag}
                expected = DENIED
                if headers == condition:
                    writes.append(text)
                    code = 201 if current is None else 204
                    expected = [code, {"ETag": json.dumps(str(serial + 1))}, None]
            outcomes.add(expected[0])
            assert item == {"value": expected}, (case["name"], op)
        sizes.append((len(instances), len(case["operations"])))
    assert outcomes == {200, 201, 204, 404, 405, 412}
    assert max(n for n, _ in sizes) == 8
    assert max(length for _, length in sizes) == 64
