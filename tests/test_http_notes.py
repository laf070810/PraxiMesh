"""Independently check the HTTP exercises. Submitted programs only run in WASI."""

import json
import os
import re
from collections import defaultdict
from html import unescape
from pathlib import Path

import pytest
from django.conf import settings

from core.content import compose_package, digest
from core.lesson_packs import HTTP_NOTES, extend
from core.models import KnowledgeNode, Problem
from judge.backends import configured_sandbox
from judge.evaluator import evaluate
from localization.packages import translated_fields
from scripts.browser_acceptance import frozen_browser_features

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


def test_extension_project_and_standalone_tasks_share_only_the_public_examples(
    catalog, client, exercises
):
    original = dict(Problem.objects.values_list("pk", "current_id"))
    plan = extend([HTTP_NOTES], apply=True)[HTTP_NOTES]
    translated = json.loads((settings.CONTENT_ROOT / "candidates/http-notes-en.json").read_bytes())
    labels = {row["id"]: row["fields"]["examples"] for row in translated["problems"]}
    assert set(plan["problems"]["add"]) == set(KEYS)
    assert dict(Problem.objects.filter(pk__in=original).values_list("pk", "current_id")) == original
    detail = "/projects/http-notes/revisions/1/"
    for language in ("zh-hans", "en"):
        client.defaults["HTTP_ACCEPT_LANGUAGE"] = language
        for filters in (
            {"domain": "web-development"},
            {"path": "http-notes-lab"},
            {"project": HTTP_NOTES},
            {"topic": "http-resources"},
        ):
            page = client.get("/practice/", filters).context["page"]
            assert {card["id"] for card in page} == set(KEYS)
        project = client.get(detail)
        assert project.context["project"]["content_language"] == language
        for stage, task in zip(project.context["stages"], exercises, strict=True):
            slug = task["id"]
            stage_page = client.get(detail + f"stages/{stage['key']}/")
            problem = client.get(f"/problems/{slug}/")
            api = client.get(f"/api/v1/problems/{slug}/").json()
            assert api["source_digest"] == digest(task)
            public = [t for t in task["tests"] if t["public"]]
            assert api["public_tests"] == [
                {k: v for k, v in case.items() if k != "public"} for case in public
            ]
            assert "reference" not in api and "reference" not in api["problem"]
            assert [row["name"] for row in api["problem"]["examples"]] == [
                t["name"] for t in public
            ]
            for page in (stage_page, problem):
                card = page.context["problem"]
                assert card["content_language"] == language
                assert "reference" not in card and "tests" not in card
                # A case name such as 双引号 also occurs in the statement.
                # Compare the examples themselves, including all operations and expected replies.
                for index, (row, case) in enumerate(zip(card["examples"], public, strict=True)):
                    name = labels[slug][index] if language == "en" else case["name"]
                    assert row["name"] == name
                    assert row["expected"] == case["expected"]
                    field = "operations" if "operations" in case else "args"
                    assert row[field] == case[field]
            for body in (str(api), stage_page.content.decode(), problem.content.decode()):
                assert task["reference"].strip() not in unescape(body)


def test_conflict_demo_is_bound_to_the_reviewed_tutorial(catalog, client):
    assert frozen_browser_features({})["BROWSER_HTTP_NOTES"] == "0"
    files = {"templates/learning/notes_lab.html": "a" * 64}
    assert frozen_browser_features(files)["BROWSER_HTTP_NOTES"] == "1"
    extend([HTTP_NOTES], apply=True)
    node = KnowledgeNode.objects.get(pk="tutorial-stale-edit")
    url = f"/learn/{node.pk}/"
    assert b'class="notes-lab" hidden' in client.get(url).content
    node.data = {**node.data, "body": "Different example"}
    node.save()
    assert b"notes-lab" not in client.get(url).content
    assert client.get(url, {"download": "html"}).status_code == 404
