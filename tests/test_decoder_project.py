"""Publication, discovery and private progress for the decoder project."""

import pytest
from django.conf import settings
from django.core.management import call_command
from django.test import Client

from core.content import digest
from core.lesson_packs import DECODER, extend
from core.models import KnowledgeNode, ProblemVersion
from projects.models import Project
from scripts.browser_acceptance import frozen_browser_features
from tests.test_learning import current, job, next_version

PATH = "/learn/decoder-inference/"
DETAIL = "/projects/mini-transformer/revisions/1/"
EXERCISES = ("causal-attention", "token-layer-norm", "decoder-block", "cached-decoder-step")


@pytest.fixture
def installed(catalog):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    call_command("project_import", str(settings.CONTENT_ROOT / "projects.json"))
    return Project.objects.get(pk=DECODER, published=True).current


@pytest.mark.parametrize("lang", ["zh-hans", "en"])
def test_decoder_links_and_pinned_translations(lang, installed, client):
    client.defaults["HTTP_ACCEPT_LANGUAGE"] = lang
    plan = client.get(DETAIL)
    assert plan.context["project"]["content_language"] == lang
    assert client.get(PATH).context["node"]["content_language"] == lang
    for criteria in (
        {"project": DECODER},
        {"path": "decoder-inference"},
        {"domain": "language-models"},
    ):
        page = client.get("/practice/", criteria).context["page"]
        assert {c["id"] for c in page} == set(EXERCISES)
    path = KnowledgeNode.objects.get(pk="decoder-inference").data["steps"]
    assert [row["target"] for row in path[1::2]] == list(EXERCISES)
    for index, (stage, slug) in enumerate(zip(plan.context["stages"], EXERCISES, strict=True)):
        problem = current(slug)
        fixed = installed.data["stages"][index]
        assert problem.revision == fixed["problem_revision"]
        assert digest(problem.data) == fixed["problem_digest"] == problem.digest
        detail = client.get(f"{DETAIL}stages/{stage['key']}/")
        assert detail.context["stage"]["title"] == stage["title"]
        assert detail.context["problem"]["content_language"] == lang
        assert f"/problems/{slug}/" in detail.content.decode()
        lesson = f"/learn/{path[index * 2]['target']}/"
        assert client.get(lesson).context["node"]["content_language"] == lang
        exercise = client.get(f"/problems/{slug}/")
        assert lesson in exercise.content.decode()
        assert exercise.context["problem"]["content_language"] == lang
        api = client.get(f"/api/v1/problems/{slug}/").json()
        assert len(api["public_tests"]) == 3
        hidden = [t["name"] for t in problem.data["tests"] if not t["public"]]
        for view in (str(api), detail.content.decode(), exercise.content.decode()):
            assert not any(name in view for name in hidden)
            assert problem.data["reference"] not in view
    assert [s["key"] for s in plan.context["stages"][-1]["recommended"]] == ["block"]


def test_progress_follows_each_version_after_a_revision(installed, user, logged_client):
    def counts(client):
        return (client.get(PATH).context["completed"], client.get(DETAIL).context["completed"])

    version = current(EXERCISES[-1])
    job(user, version, mode="run")
    job(user, version, verdict="wrong_answer")
    assert counts(logged_client) == (0, 0)
    passed = job(user, version)
    assert counts(logged_client) == (1, 1)
    other = Client()
    assert str(passed.pk) not in other.get(DETAIL).content.decode()
    assert str(passed.pk) not in other.get(PATH).content.decode()
    revised = next_version(version)
    assert counts(logged_client) == (0, 1)
    old = logged_client.get(DETAIL + "stages/increment/")
    assert old.context["stage"]["archived"]
    job(user, revised)
    assert counts(logged_client) == (1, 1)


def test_adding_only_the_project_retains_all_published_versions(catalog):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    before = list(ProblemVersion.objects.order_by("pk").values_list("pk", "digest"))
    preview = extend([DECODER])[DECODER]
    assert preview["projects"]["add"] == [DECODER]
    assert not preview["nodes"]["add"] and not preview["problems"]["add"]
    assert not Project.objects.exists()
    assert extend([DECODER], apply=True)[DECODER] == preview
    assert list(ProblemVersion.objects.order_by("pk").values_list("pk", "digest")) == before
    assert extend([DECODER], apply=True)[DECODER]["projects"]["keep"] == [DECODER]


def test_mask_and_attention_are_distinct_interactive_examples(installed, client):
    page = client.get(
        "/learn/", {"kind": "interactive", "domain": "deep-learning", "q": "attention"}
    )
    assert {node["id"] for node in page.context["page"]} == {
        "tutorial-attention-shapes",
        "tutorial-causal-mask",
    }
    lesson = KnowledgeNode.objects.get(pk="tutorial-causal-mask")
    url = f"/learn/{lesson.pk}/"
    for language, heading in (
        ("en", "Can the last token change the past?"),
        ("zh-hans", "最后一个词能改变前面吗？"),
    ):
        body = client.get(url, HTTP_ACCEPT_LANGUAGE=language).content.decode()
        assert heading in body and 'class="causal-lab" hidden' in body
    lesson.data = dict(lesson.data, body="Different scores")
    lesson.save()
    assert b"causal-lab" not in client.get(url).content
    assert frozen_browser_features({})["BROWSER_CAUSAL_LAB"] == "0"
    assert frozen_browser_features({})["BROWSER_DECODER_PROJECT"] == "0"
    assert (
        frozen_browser_features({"tests/test_decoder_project.py": "a" * 64})[
            "BROWSER_DECODER_PROJECT"
        ]
        == "1"
    )
    assert (
        frozen_browser_features({"templates/learning/causal_lab.html": "a" * 64})[
            "BROWSER_CAUSAL_LAB"
        ]
        == "1"
    )
