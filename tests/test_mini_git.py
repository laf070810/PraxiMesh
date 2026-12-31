"""Cross-check the Mini Git fixtures and run the submitted programs only in WASI."""

import json
import os
from pathlib import Path

import pytest
from django.conf import settings

from core.lesson_packs import MINI_GIT, extend
from core.models import KnowledgeNode, Problem
from judge.backends import configured_sandbox
from judge.evaluator import evaluate
from scripts.browser_acceptance import frozen_browser_features

EXERCISES = ("stage-files", "file-status", "merge-snapshots", "replay-repository")


@pytest.fixture(scope="module")
def exercises():
    file = settings.CONTENT_ROOT / "candidates/mini-git.json"
    rows = json.loads(file.read_bytes())["problems"]
    assert tuple(p["id"] for p in rows) == EXERCISES
    assert [len(p["tests"]) for p in rows] == [10, 10, 12, 12]
    assert all(sum(t["public"] for t in p["tests"]) == 3 for p in rows)
    return rows


def mistakes():
    file = Path(__file__).with_name("mini_git_incorrect_solutions.json")
    return json.loads(file.read_bytes())


def test_mistakes(exercises):
    rows = mistakes()
    assert tuple(rows) == EXERCISES
    assert [len(rows[key]) for key in EXERCISES] == [4, 4, 5, 6]
    for problem in exercises:
        programs = rows[problem["id"]]
        sources = {item["source"] for item in programs}
        assert len(sources) == len(programs)
        assert problem["reference"] not in sources


@pytest.mark.sandbox
@pytest.mark.skipif(os.environ.get("RUN_SANDBOX_TESTS") != "1", reason="Needs a real judge")
def test_real_mini_git_solutions(exercises):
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
            assert result["verdict"] == "wrong_answer", (problem["id"], error["mistake"])


def compare(old, new, addition):
    before, after = set(old), set(new)
    return {
        **dict.fromkeys(after - before, addition),
        **dict.fromkeys(before - after, "D"),
        **dict.fromkeys({p for p in before & after if old[p] != new[p]}, "M"),
    }


def report(head, index, work):
    return {"staged": compare(head, index, "A"), "unstaged": compare(index, work, "?")}


def combine(base, left, right):
    # Apply two sets of edits to the base, removing paths with competing edits.
    edits = [set(compare(base, branch, "A")) for branch in (left, right)]
    conflicts = {p for p in edits[0] & edits[1] if left.get(p) != right.get(p)}
    files = {}
    for path in set(base).union(*edits) - conflicts:
        tree = right if path in edits[1] else left
        if path in tree:
            files[path] = tree[path]
    return {"files": files, "conflicts": sorted(conflicts)}


def replay(base, actions, peer):
    # Reconstruct each path independently by looking back to its last stage,
    # then to its last write before that stage. No live index is maintained.
    assert len(actions) <= 32 and actions.count(["commit"]) <= 6
    paths = set(base) | set(peer)
    for step in actions:
        if step[0] in {"write", "remove"}:
            paths.add(step[1])
        if step[0] == "stage":
            paths.update(step[1])
    assert len(paths) <= 8

    def snapshot(end, staged):
        result = {}
        for path in paths:
            visible = not staged
            value = base.get(path)
            for step in reversed(actions[:end]):
                if step[0] == "stage" and path in step[1]:
                    visible = True
                if visible and step[0] in {"write", "remove"} and step[1] == path:
                    value = step[2] if step[0] == "write" else None
                    break
            if value is not None:
                result[path] = value
        return result

    history = [base]
    for time, action in enumerate(actions):
        if action == ["commit"]:
            saved = snapshot(time, True)
            if saved != history[-1]:
                history.append(saved)
    return {
        "history": history[1:],
        "status": report(history[-1], snapshot(len(actions), True), snapshot(len(actions), False)),
        "merge": combine(base, history[-1], peer),
    }


def test_all_snapshots(exercises):
    stage, status, merge, repository = exercises
    for case in stage["tests"]:
        index, work, paths = case["args"]
        keep = {p: v for p, v in index.items() if p not in paths}
        selected = {p: v for p, v in work.items() if p in paths}
        assert case["expected"] == keep | selected
    for problem, expected in ((status, report), (merge, combine), (repository, replay)):
        for case in problem["tests"]:
            assert case["expected"] == expected(*case["args"]), case["name"]
            if problem is merge:
                base, left, right = case["args"]
                assert case["expected"] == combine(base, right, left)


def test_lesson_pack_alone_is_bilingual_and_keeps_private_tests_private(catalog, client):
    original = dict(Problem.objects.values_list("pk", "current_id"))
    plan = extend([MINI_GIT], apply=True)[MINI_GIT]
    assert set(plan["problems"]["add"]) == set(EXERCISES)
    assert plan["projects"]["add"] == [MINI_GIT]
    assert dict(Problem.objects.filter(pk__in=original).values_list("pk", "current_id")) == original
    for language in ("zh-hans", "en"):
        client.defaults["HTTP_ACCEPT_LANGUAGE"] = language
        for filters in (
            {"domain": "software-engineering"},
            {"project": MINI_GIT},
            {"path": "version-control-lab"},
        ):
            page = client.get("/practice/", filters).context["page"]
            assert {card["id"] for card in page} == set(EXERCISES)
        detail = "/projects/mini-git/revisions/1/"
        project = client.get(detail)
        assert project.context["project"]["content_language"] == language
        for stage, slug in zip(project.context["stages"], EXERCISES, strict=True):
            url = detail + f"stages/{stage['key']}/"
            stage_page = client.get(url)
            assert stage_page.context["problem"]["content_language"] == language
            exercise = client.get(f"/problems/{slug}/")
            assert exercise.context["problem"]["content_language"] == language
            api = client.get(f"/api/v1/problems/{slug}/").json()
            version = Problem.objects.get(pk=slug).current
            assert api["source_digest"] == version.digest
            assert len(api["public_tests"]) == 3
            for text in (str(api), exercise.content.decode(), stage_page.content.decode()):
                assert version.data["reference"] not in text
                assert all(t["name"] not in text for t in version.data["tests"] if not t["public"])

    node = KnowledgeNode.objects.get(pk="tutorial-staging")
    assert b"staging-lab" in client.get("/learn/tutorial-staging/").content
    node.data = {**node.data, "body": "A different tutorial"}
    node.save()
    assert b"staging-lab" not in client.get("/learn/tutorial-staging/").content
    assert frozen_browser_features({})["BROWSER_MINI_GIT"] == "0"
    files = {"templates/learning/staging_lab.html": "1" * 64}
    assert frozen_browser_features(files)["BROWSER_MINI_GIT"] == "1"
