"""The concept map shows published dependencies and private current-version passes."""

from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from coaching.models import LearningPlan
from core.models import KnowledgeNode, Problem
from learning.concept_map import _layers
from localization.models import KnowledgeTranslation
from tests.test_learning import current, job, next_version

MAP = "/concept-map/"
GOAL = "scaled-dot-product-attention"


def tiles(response):
    return {t["node"]["id"]: t for group in response.context["levels"] for t in group}


def test_shared_foundations_are_not_duplicated_and_keep_all_direct_edges(db, client):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    client.defaults["HTTP_ACCEPT_LANGUAGE"] = "en"
    response = client.get(MAP, {"goal": GOAL, "focus": "softmax"})
    assert response.status_code == 200
    assert response.context["goal"]["title"] == "Scaled dot-product attention"
    assert response.context["focus"]["title"] == "Numerically stable softmax"
    assert response.content.count(b'data-key="vectors"') == 1
    assert b"data-map-plan" not in response.content
    assert b"?goal=normalization" in response.content
    assert b'href="/learn/tutorial-attention-shapes/?experiment=1"' in response.content
    levels = response.context["levels"]
    assert [[item["node"]["id"] for item in level] for level in levels] == [
        ["functions"],
        ["sequences"],
        ["vectors"],
        ["matrices", "softmax"],
        ["matrix-multiplication"],
        [GOAL],
    ]
    assert {n["id"] for n in tiles(response)["matrix-multiplication"]["requires"]} == {
        "matrices",
        "vectors",
    }
    assert [e["node"]["id"] for e in response.context["required"]] == ["vectors"]
    assert [e["node"]["id"] for e in response.context["recommended"]] == ["normalization"]
    reverse_links = response.context["required_by"]
    assert any(e["node"]["id"] == GOAL and e["in_map"] for e in reverse_links)
    assert client.get("/learn/vectors/").content.count(b"/concept-map/?goal=vectors") == 1
    assert b"/concept-map/?goal=vectors" in client.get("/problems/dot-product/").content

    KnowledgeTranslation.objects.filter(snapshot__node_id="vectors", published=True).update(
        published=False
    )
    fallback = client.get(MAP, {"goal": GOAL, "focus": "vectors"})
    assert fallback.context["focus"]["translation_fallback"]
    assert "向量与点积".encode() in fallback.content
    assert b"Vectors and the dot product" not in fallback.content


def test_changes_to_the_graph_never_disclose_withdrawn_concepts(catalog, client):
    options = {"goal": "softmax", "focus": "vectors"}
    assert not client.get(MAP, options).context["changed"]
    KnowledgeNode.objects.filter(pk="vectors").update(published=False)
    page = client.get(MAP, options)
    assert page.context["changed"] and page.context["focus"]["id"] == "softmax"
    assert list(tiles(page)) == ["softmax"]
    assert b"goal=vectors" not in page.content and b'data-key="vectors"' not in page.content
    assert client.get(MAP, {"goal": "vectors"}).status_code == 404
    assert client.get(MAP, {"goal": "programming"}).status_code == 404
    assert client.get(MAP, {"goal": "python-to-numerical"}).status_code == 404
    assert client.post(MAP, options).status_code == 405
    item = KnowledgeNode.objects.get(pk="normalization")
    item.kind = "tutorial"
    item.data = {**item.data, "kind": item.kind}
    item.save()
    assert not client.get(MAP, options).context["recommended"]
    KnowledgeNode.objects.filter(kind="concept").update(published=False)
    empty = client.get(MAP)
    assert empty.status_code == 200 and b'id="map-goal"' not in empty.content


def test_current_passes_only_and_one_problem_can_support_two_concepts(
    catalog, logged_client, user, other_user
):
    version = current("dot-product")
    params = {"goal": "vectors"}
    job(other_user, version)
    job(user, version, mode="run")
    job(user, version, verdict="wrong_answer")
    invalid = job(user, version)
    invalid.result = {}
    invalid.save(update_fields=["result"])
    assert tiles(logged_client.get(MAP, params))["vectors"]["passed"] == 0
    job(user, version)
    job(user, version)
    answer = logged_client.get(MAP, params)
    assert "no-store" in answer["Cache-Control"]
    assert b"PRIVATE SUBMISSION SOURCE" not in answer.content
    assert b"/submissions/" not in answer.content
    assert tiles(answer)["vectors"]["passed"] == tiles(answer)["sequences"]["passed"] == 1
    assert tiles(answer)["functions"]["passed"] == 0
    assert b"data-map-plan" in answer.content
    assert b"data-map-plan" not in Client().get(MAP, params).content
    revised = next_version(version)
    assert tiles(logged_client.get(MAP, params))["vectors"]["passed"] == 0
    job(user, revised)
    assert tiles(logged_client.get(MAP, params))["vectors"]["passed"] == 1
    Problem.objects.filter(pk=version.problem_id).update(published=False)
    assert tiles(logged_client.get(MAP, params))["vectors"]["passed"] == 0


def test_opening_the_plan_form_only_preselects_a_published_target(catalog, logged_client, user):
    url = reverse("coaching:goals")
    form = logged_client.get(url, {"target": "vectors"}).context["form"]
    assert form["targets"].value() == ["vectors"]
    assert not LearningPlan.objects.exists()
    assert (
        logged_client.post(url + "?target=vectors", {"targets": ["functions"]}).status_code == 302
    )
    plan = LearningPlan.objects.get(user=user)
    assert [row["id"] for row in plan.targets] == ["functions"]
    KnowledgeNode.objects.filter(pk="vectors").update(published=False)
    assert not logged_client.get(url, {"target": "vectors"}).context["form"]["targets"].value()
    plan.refresh_from_db()
    assert plan.active and LearningPlan.objects.count() == 1


def test_query_count_does_not_grow_with_the_number_of_relations(catalog, client):
    for goal in ("functions", "gradient-descent"):
        with CaptureQueriesContext(connection) as queries:
            page = client.get(MAP, {"goal": goal}, HTTP_ACCEPT_LANGUAGE="en")
        assert page.status_code == 200
        assert len(queries) <= 4
        assert all(q["sql"].lstrip().startswith("SELECT") for q in queries)


def test_deep_dependency_chain_and_invalid_loop():
    graph = {n: [n - 1] for n in range(1, 1800)}
    graph[0] = []
    assert _layers(1799, graph) == [[key] for key in range(1800)]
    graph[1] = [0, 2]
    assert not _layers(1799, graph)
