"""Display the reviewed English activity while keeping source and evidence intact."""

import json
from copy import deepcopy

import pytest
from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext

from challenges import catalog as challenges
from challenges.models import Challenge, Participation
from core.content import ContentError, digest
from core.models import Problem, Submission
from localization.activities import activity_catalog
from localization.models import ProblemTranslation
from projects import catalog as projects
from projects.models import Project
from scripts.browser_acceptance import frozen_browser_features

PROJECT = "sensor-analysis"
CHALLENGE = "first-regression-2027"
EN = {"HTTP_ACCEPT_LANGUAGE": "en-US"}


def test_exact_source_revisions_and_child_keys():
    index = activity_catalog(settings.CONTENT_ROOT / "activities-en.json")
    expected = set()
    for kind, children, module in (
        ("projects", "stages", projects),
        ("challenges", "tasks", challenges),
    ):
        for plan in module.load_package(settings.CONTENT_ROOT / f"{kind}.json")[kind]:
            key = (kind, plan["id"], plan["revision"], digest(plan))
            expected.add(key)
            assert set(index[key][children]) == {entry["id"] for entry in plan[children]}
    assert index.keys() == expected
    assert frozen_browser_features({})["BROWSER_ACTIVITY_EN"] == "0"
    assert (
        frozen_browser_features({"content/activities-en.json": "a" * 64})["BROWSER_ACTIVITY_EN"]
        == "1"
    )


@pytest.mark.parametrize("change", ["empty", "pin", "time", "duplicate"])
def test_text_package_rejects_ambiguous_or_structural_edits(tmp_path, change):
    data = json.loads((settings.CONTENT_ROOT / "activities-en.json").read_text())
    if change == "empty":
        data["challenges"][0]["rules"] = " "
    elif change == "pin":
        data["projects"][0]["stages"]["statistics"]["problem_revision"] = 7
    elif change == "time":
        data["challenges"][0]["ends_at"] = "2050-01-01T00:00:00Z"
    else:
        data["projects"].append(data["projects"][0])
    path = tmp_path / "activities-en.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ContentError):
        activity_catalog(path)


@pytest.fixture
def activities(catalog):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    projects.import_package(projects.load_package(settings.CONTENT_ROOT / "projects.json"))
    challenges.import_package(challenges.load_package(settings.CONTENT_ROOT / "challenges.json"))
    return Project.objects.get(pk=PROJECT).current, Challenge.objects.get(pk=CHALLENGE).current


def test_project_navigation_keeps_exact_pins_and_prerequisites(activities, client):
    project, _ = activities
    snapshot = deepcopy(project.data)
    assert "Sensor data report" in client.get("/projects/", **EN).content.decode()
    selection = client.get("/practice/", {"project": PROJECT}, **EN)
    assert selection.context["selected_project"]["title"] == "Sensor data report"
    assert selection.context["page"].paginator.count == 4
    detail = client.get(f"/projects/{PROJECT}/", **EN)
    assert b"project-source-language" not in detail.content
    assert "half-open range queries" in detail.context["project"]["integration_goal"]
    stages = detail.context["stages"]
    assert [row["key"] for row in stages] == ["statistics", "ranges", "integration", "report"]
    for stage in stages:
        path = f"/projects/{PROJECT}/revisions/1/stages/{stage['key']}/"
        page = client.get(path, **EN)
        assert page.context["stage"]["title"] == stage["title"]
        assert stage["description"] in page.content.decode()
        assert stage["problem_title"] == page.context["problem"]["title"]
        assert page.context["project"]["content_language"] == "en"
    assert [p["title"] for p in stages[-1]["recommended"]] == [s["title"] for s in stages[:-1]]
    assert "完整传感器分析程序" in client.get(path, HTTP_ACCEPT_LANGUAGE="zh-CN").content.decode()
    project.refresh_from_db()
    assert project.data == snapshot and project.digest == digest(snapshot)


def test_challenge_title_follows_enrolled_revision_after_publication_and_withdrawal(
    activities, user, logged_client
):
    _, original = activities
    participation = Participation.objects.create(user=user, revision=original)
    url = f"/challenges/{CHALLENGE}/"
    index = logged_client.get("/challenges/", **EN)
    assert b"2026 introductory coding challenge" in index.content
    assert b"Train your first regression model" in index.content
    new = dict(original.data, revision=2, rules="新版本规则")
    challenges.import_package({"schema_version": 1, "challenges": [new]})
    current = logged_client.get(url, **EN)
    assert (
        "新版本规则" in current.content.decode() and b"challenge-source-language" in current.content
    )
    assert b"Adjust the slope" not in current.content
    mine = logged_client.get("/challenges/mine/", **EN)
    assert b"Train your first regression model" in mine.content
    fixed = url + "revisions/1/"
    assert fixed in mine.content.decode()
    page = logged_client.get(fixed, **EN)
    assert b"during 2027 (UTC)" in page.content and page.context["completed"] == 0
    for card in page.context["tasks"]:
        task = logged_client.get(f"{fixed}tasks/{card['key']}/", **EN)
        assert task.context["task"]["title"] == card["title"]
        assert task.context["task"]["description"] == card["description"]
        assert task.context["problem"]["title"] == card["problem_title"]
    challenges.withdraw(CHALLENGE, digest(new))
    assert logged_client.get(fixed, **EN).status_code == 404
    assert (
        b"Train your first regression model"
        not in logged_client.get("/challenges/mine/", **EN).content
    )
    assert Participation.objects.get(user=user).joined_at == participation.joined_at
    assert not Submission.objects.exists()


def test_same_identity_and_number_do_not_translate_other_content(catalog, client):
    call_command("content_import")
    data = challenges.load_package(settings.CONTENT_ROOT / "challenges.json")
    data["challenges"][-1]["rules"] = "另一套规则 <script>unsafe()</script>"
    challenges.import_package(data)
    page = client.get(f"/challenges/{CHALLENGE}/", **EN)
    assert "另一套规则 &lt;script&gt;" in page.content.decode()
    assert b"Train your first regression model" not in page.content
    assert b"Adjust the slope" not in page.content
    plan = projects.load_package(settings.CONTENT_ROOT / "projects.json")
    plan["projects"][0]["stages"][0]["description"] = "自建阶段"
    projects.import_package(plan)
    item = client.get("/practice/", {"project": PROJECT}, **EN).context["selected_project"]
    assert item["translation_fallback"] and item["title"] == plan["projects"][0]["title"]
    assert "自建阶段" in client.get(f"/projects/{PROJECT}/", **EN).content.decode()


@pytest.mark.parametrize(
    "url,slug,child,marker",
    [
        (f"/projects/{PROJECT}/", "range-sums", "stages/ranges", "Answer range queries"),
        (f"/challenges/{CHALLENGE}/", "gradient-step", "tasks/adjust", "Adjust the slope"),
    ],
)
def test_problem_translation_and_visibility_are_independent(
    activities, client, url, slug, child, marker
):
    problem = Problem.objects.get(pk=slug)
    with CaptureQueriesContext(connection) as queries:
        page = client.get(url, **EN)
    assert sum('FROM "localization_problemtranslation"' in q["sql"] for q in queries) == 1
    assert b"Chinese original" not in page.content
    ProblemTranslation.objects.filter(version=problem.current).update(published=False)
    page = client.get(url, **EN)
    assert marker in page.content.decode() and b"Chinese original" in page.content
    child_url = f"{url}revisions/1/{child}/"
    fallback = client.get(child_url, **EN)
    assert fallback.context["problem"]["translation_fallback"]
    assert marker in fallback.content.decode()
    Problem.objects.filter(pk=slug).update(published=False)
    assert client.get(child_url, **EN).status_code == 404
    assert child_url not in client.get(url, **EN).content.decode()
