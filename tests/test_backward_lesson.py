"""The first backward pass augments one published tutorial and keeps its identity."""

from django.conf import settings
from django.core.management import call_command

from core.models import KnowledgeNode, Submission
from learning.models import TutorialReading
from localization.models import KnowledgeTranslation
from scripts.browser_acceptance import frozen_browser_features

SLUG = "tutorial-first-backward-pass"
LESSON = f"/learn/{SLUG}/"


def test_only_the_reviewed_article_teaches_this_batch(catalog, logged_client):
    assert logged_client.get(LESSON).status_code == 404
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    for lang, heading in (("zh-hans", "把误差传回去"), ("en", "Trace the error backward")):
        response = logged_client.get(LESSON, HTTP_ACCEPT_LANGUAGE=lang)
        body = response.content.decode()
        assert heading in body and 'class="backward-lab" hidden' in body
        assert "backward-lab." in body and "/problems/minibatch-update/" in body
        assert "0.25" in response.context["node"]["body"]
    assert b"backward-lab" not in logged_client.get("/learn/tutorial-xor-lights/").content
    node = KnowledgeNode.objects.get(pk=SLUG)
    node.data = {**node.data, "body": "A different batch"}
    node.save()
    revised = logged_client.get(LESSON).content
    assert b"A different batch" in revised and b"backward-lab" not in revised
    node.published = False
    node.save()
    assert logged_client.get(LESSON).status_code == 404
    assert not TutorialReading.objects.exists() and not Submission.objects.exists()


def test_check_backward_pass_only_for_releases_that_include_it():
    assert frozen_browser_features({})["BROWSER_BACKWARD_LAB"] == "0"
    files = {"templates/learning/backward_lab.html": "a" * 64}
    assert frozen_browser_features(files)["BROWSER_BACKWARD_LAB"] == "1"


def test_home_and_concept_search_keep_current_links_only(catalog, client):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    assert b'href="/learn/?kind=interactive#tutorials"' in client.get("/").content
    first = LESSON + "?experiment=1"
    query = {"kind": "interactive", "domain": "deep-learning", "q": "反向传播"}
    result = client.get("/learn/", query, HTTP_ACCEPT_LANGUAGE="en")
    assert [item["id"] for item in result.context["page"]] == [SLUG]
    assert first.encode() in result.content
    for url, demo_first in ((first, True), (LESSON, False)):
        body = client.get(url).content
        assert body.count(b'class="backward-lab" hidden') == 1
        assert (
            body.index(b'class="backward-lab"') < body.index(b'class="article-body"')
        ) == demo_first
    # Concept expansion is specific to interactive search.
    assert not client.get("/learn/", {**query, "kind": "tutorial"}).context["page"]
    translation = KnowledgeTranslation.objects.get(snapshot__node_id="backpropagation")
    query["q"] = translation.fields["summary"]
    assert first.encode() in client.get("/learn/", query).content
    translation.published = False
    translation.save()
    assert first.encode() not in client.get("/learn/", query).content
    KnowledgeNode.objects.filter(pk="backpropagation").update(published=False)
    assert first.encode() not in client.get("/learn/", {**query, "q": "反向传播"}).content
    KnowledgeNode.objects.filter(kind="tutorial").update(published=False)
    assert b"?kind=interactive" not in client.get("/").content
