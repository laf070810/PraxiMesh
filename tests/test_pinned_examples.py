"""Learners can read the public contract of any pinned problem through each entry point."""

import json
import re
from html import unescape

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import translation

from challenges.catalog import import_package as import_challenges
from core.content import import_package, load_catalog
from core.discovery import EVALUATORS
from core.models import KnowledgeNode, Problem
from localization.packages import import_translations, load_translations
from localization.presentation import problem_knowledge
from organizations import services
from organizations.models import PublicationLock
from projects.catalog import import_package as import_projects

PROBLEMS = {
    "train-linear-model": ("features", "mse", "mae"),
    "weighted-line-fit": ("sigma", "weighted-public"),
    "approved-ledger-report": ("invoice-a", "approved"),
    "cuda-vector-add": ("[1.5, -2, 0, 3]", "[4.0, 2.0, 0.0, 0.0]"),
    "cuda-matrix-product": ("[7, 8, 9, 10, 11, 12]", "[58.0, 64.0, 139.0, 154.0]"),
    "numpy-scaled-dot-product-attention": ("4.924234",),
    "bounded-queue-api": ("put",),
    "sensor-analysis-report": ("range_sums",),
    "js-run-length": ("[[2, 2]",),
    "sum-positive": ("[-3, 2, 0, 5]",),
}


@pytest.fixture
def pinned(settings, user):
    PublicationLock.objects.get_or_create(pk=1)
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    versions = {row.pk: row.current for row in Problem.objects.select_related("current")}
    tasks, units = [], []
    for slug in PROBLEMS:
        version = versions[slug]
        fields = {"title": slug, "description": "Pinned task", "problem": slug}
        tasks.append(
            {
                **fields,
                "id": slug,
                "problem_revision": version.revision,
                "problem_digest": version.digest,
            }
        )
        units.append(
            {**fields, "key": slug, "revision": version.revision, "digest": version.digest}
        )
    plan = {"id": "examples", "revision": 1, "title": "Examples", "summary": "Contract examples"}
    stages = [
        {**task, "final": i == len(tasks) - 1, "recommended": [tasks[i - 1]["id"]] if i else []}
        for i, task in enumerate(tasks)
    ]
    import_projects(
        {
            "schema_version": 1,
            "projects": [{**plan, "integration_goal": "Review all cases", "stages": stages}],
        }
    )
    import_challenges(
        {
            "schema_version": 1,
            "challenges": [
                {
                    **plan,
                    "rules": "Practice each task",
                    "starts_at": "2026-01-01T00:00:00Z",
                    "ends_at": "2027-01-01T00:00:00Z",
                    "tasks": tasks,
                }
            ],
        }
    )
    org = services.create_organization(user, "examples", "Examples institution", "Private course")
    course = services.save_course(
        user, org.pk, "examples", {"title": "Course", "summary": "Private units", "units": units}
    )
    services.course_action(user, org.pk, course.pk, course.digest, "publish")
    return versions, (org.pk, course.course_id, course.revision)


def examples(response):
    return [
        unescape(text).strip()
        for text in re.findall(r"<pre>(.*?)</pre>", response.content.decode(), re.S)
    ]


def task_urls(slug, course):
    return (
        reverse("projects:stage", args=["examples", 1, slug]),
        reverse("challenges:task", args=["examples", 1, slug]),
        reverse("organizations:course_unit", args=[*course, slug]),
    )


@pytest.mark.parametrize("language", ["zh-CN", "en-US"])
def test_goals_and_prerequisite_roles_match_across_all_four_pages(pinned, logged_client, language):
    _, course = pinned
    slug = "train-linear-model"
    english = language == "en-US"
    logged_client.defaults["HTTP_ACCEPT_LANGUAGE"] = language
    for url in (reverse("problem", args=[slug]), *task_urls(slug, course)):
        response = logged_client.get(url)
        assert response.status_code == 200
        page = response.content.decode()
        assert ("Practice goals" if english else "练习目标") in page
        assert all(outcome in unescape(page) for outcome in response.context["problem"]["outcomes"])
        assert page.count('href="/learn/vectors/"') == 1
        assert (
            "Required for Matrix multiplication"
            if english
            else "学习「矩阵乘法与收缩维度」的必要前置"
        ) in page
        assert (
            "Recommended before One gradient step"
            if english
            else "学习「平方损失的一步梯度下降」的建议前置"
        ) in page
        assert 'href="/learn/functions/"' not in page  # An indirect dependency.


def test_original_concepts_follow_the_pin_but_links_follow_publication(pinned, logged_client):
    _, course = pinned
    slug = "train-linear-model"
    package = load_catalog()
    data = next(p for p in package["problems"] if p["id"] == slug)
    data.update(revision=data["revision"] + 1, concepts=["functions"])
    import_package(package)
    current = logged_client.get(reverse("problem", args=[slug])).content.decode()
    assert 'href="/learn/functions/"' in current
    assert "prerequisite-list" not in current
    links = task_urls(slug, course)
    for url in links:
        page = logged_client.get(url).content.decode()
        assert 'href="/learn/vectors/"' in page and 'href="/learn/gradient-descent/"' in page
    KnowledgeNode.objects.filter(pk__in=["vectors", "gradient-descent"]).update(published=False)
    for url in links:
        page = logged_client.get(url).content.decode()
        assert (
            'href="/learn/vectors/"' not in page and 'href="/learn/gradient-descent/"' not in page
        )
        assert "一步梯度下降" not in page and "向量与点积" not in page
        assert 'href="/learn/sequences/"' in page


def test_withdrawn_prerequisite_translation_falls_back_in_each_context(
    pinned, logged_client, settings
):
    _, course = pinned
    package = load_translations(settings.CONTENT_ROOT / "en.json")
    node = next(n for n in package["nodes"] if n["id"] == "vectors")
    node.update(revision=2, published=False)
    import_translations(dict(package, nodes=[node], problems=[]))
    slug = "train-linear-model"
    for url in (reverse("problem", args=[slug]), *task_urls(slug, course)):
        page = logged_client.get(url, HTTP_ACCEPT_LANGUAGE="en").content.decode()
        match = re.search(r'<dt><a href="/learn/vectors/">(.+?)</dt>', page, re.S)
        assert match, url
        term = match[1]
        assert 'lang="zh-hans">向量与点积' in term
        assert "Chinese original" in term and "Vectors and the dot product" not in term
        assert "Recommended before One gradient step" in page


def test_one_hop_uses_batched_public_titles_only(catalog, django_assert_num_queries):
    concept = KnowledgeNode.objects.get(pk="gradient-descent")
    concept.data["relations"].append({"kind": "related", "target": "functions"})
    concept.save(update_fields=["data"])
    ids = ["gradient-descent", "regression-metrics", "matrix-multiplication"]
    with translation.override("en"), django_assert_num_queries(3):
        knowledge = problem_knowledge(ids)
    assert [node["id"] for node in knowledge["concepts"]] == ids
    rows = knowledge["prerequisites"]
    assert {row["target"]["id"] for row in rows} == {
        "regression-metrics",
        "vectors",
        "matrices",
        "sequences",
        "population-statistics",
    }
    for node in knowledge["concepts"] + [row["target"] for row in rows]:
        assert set(node) == {"id", "title", "translation_fallback", "content_language"}


@pytest.mark.parametrize("language", ["zh-CN", "en-US"])
def test_pinned_examples_and_grading_match_practice(pinned, client, user, language, settings):
    settings.JUDGE_BACKEND = "wasi"
    versions, course = pinned
    client.force_login(user)
    client.defaults["HTTP_ACCEPT_LANGUAGE"] = language
    for slug, markers in PROBLEMS.items():
        practice = client.get(reverse("problem", args=[slug]))
        assert practice.status_code == 200
        public = examples(practice)
        version = versions[slug]
        cases = [case for case in version.data["tests"] if case["public"]]
        assert len(public) == len(cases) and all(marker in public[0] for marker in markers), slug
        criteria = re.search(r'<p class="grading-criteria">([^<]+)</p>', practice.content.decode())[
            1
        ]
        if slug == "sensor-analysis-report":
            assert json.loads(public[0].splitlines()[-1]) == cases[0]["expected"]
        comparison = version.data["comparison"]
        if comparison["kind"] == "float":
            tolerances = re.findall(r"[0-9]+(?:[.][0-9]+)?(?:[eE][+-]?[0-9]+)?", criteria)
            assert list(map(float, tolerances)) == [comparison["absolute"], comparison["relative"]]
        for url in task_urls(slug, course):
            response = client.get(url)
            assert response.status_code == 200 and examples(response) == public, url
            if response.resolver_match.namespace == "projects":
                heading = "Evaluation conditions" if language == "en-US" else "评测条件"
            else:
                heading = "Evaluation rules" if language == "en-US" else "评测标准"
            assert f"<h3>{heading}</h3>" in response.content.decode()
            assert criteria in response.content.decode(), url
            body = unescape(response.content.decode())
            assert str(practice.context["problem"]["difficulty_label"]) in body
            assert str(EVALUATORS[version.data["evaluator"]]) in body
            assert version.data["evaluator"] in body
            assert practice.context["runtime_description"] in body, url
            assert (
                not {"reference", "tests", "source_search", "starter"}
                & response.context["problem"].keys()
            )
            for case in version.data["tests"]:
                if not case["public"]:
                    assert case["name"] not in body
            assert version.data["reference"] not in body


def test_archived_specialist_examples_follow_the_pin_and_withdrawal(pinned, logged_client):
    _, course = pinned
    slug = "train-linear-model"
    urls = task_urls(slug, course)
    package = load_catalog()
    data = next(problem for problem in package["problems"] if problem["id"] == slug)
    data["revision"] += 1
    old_difficulty = data["difficulty"]
    data["difficulty"] = "入门" if old_difficulty != "入门" else "进阶"
    example = next(case for case in data["tests"] if case["public"])
    old_name = example["name"].encode()
    example["name"] = "Replacement public example"
    import_package(package)
    current = logged_client.get(reverse("problem", args=[slug]))
    assert example["name"].encode() in current.content
    assert current.context["problem"]["difficulty"] == data["difficulty"]
    for url in urls:
        response = logged_client.get(url)
        assert response.status_code == 200 and old_name in response.content
        assert example["name"].encode() not in response.content
        assert old_difficulty.encode() in response.content
        assert current.context["runtime_description"].encode() not in response.content
        assert "你可以直接做题".encode() not in response.content
        assert b"python-ml-linear-v1" in response.content
    Problem.objects.filter(pk=slug).update(published=False)
    for url in urls:
        assert logged_client.get(url).status_code == 404


def test_pinned_unit_requires_current_membership(pinned, client, other_user):
    _, course = pinned
    client.force_login(other_user)
    response = client.get(
        reverse("organizations:course_unit", args=[*course, "train-linear-model"])
    )
    assert response.status_code == 404
    assert b"affine-public" not in response.content
