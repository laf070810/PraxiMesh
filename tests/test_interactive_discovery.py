from django.conf import settings
from django.core.management import call_command

from core.models import KnowledgeNode
from scripts.browser_acceptance import frozen_browser_features

TUTORIALS = {
    "tutorial-stale-edit",
    "tutorial-staging",
    "tutorial-frame-race",
    "tutorial-edge-filter",
    "tutorial-rover-horizon",
    "tutorial-fit-weights",
    "tutorial-causal-mask",
    "tutorial-mass-window",
    "tutorial-first-backward-pass",
    "tutorial-attention-shapes",
    "tutorial-route-ties",
    "tutorial-statistics-to-gradient",
    "tutorial-xor-lights",
}


def results(client, **filters):
    response = client.get("/learn/", {"kind": "interactive", **filters})
    assert response.status_code == 200
    page = response.context["page"]
    ids = [node["id"] for node in page]
    while page.has_next():
        response = client.get(
            "/learn/", {"kind": "interactive", **filters, "page": page.next_page_number()}
        )
        assert response.status_code == 200
        page = response.context["page"]
        ids.extend(node["id"] for node in page)
    assert len(ids) == len(set(ids)) == page.paginator.count
    return set(ids)


def test_every_link_opens_the_corresponding_lesson(catalog, client):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    assert results(client) == TUTORIALS
    assert results(client, domain="deep-learning", q="Trace the shapes") == {
        "tutorial-attention-shapes"
    }
    assert not results(client, domain="programming", q="tutorial-attention-shapes")
    assert not results(client, kind="interactive-lab")
    for slug in TUTORIALS:
        assert results(client, kind="tutorial", q=slug) == {slug}
        lesson = client.get(f"/learn/{slug}/")
        example = lesson.context["example"]
        assert f'class="{example.component}-lab" hidden' in lesson.content.decode()


def test_old_and_partial_catalogs_only_offer_available_examples(catalog, client):
    # The starter catalog has the regression lesson, but no deep learning or observatory.
    assert results(client) == {"tutorial-statistics-to-gradient"}
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    assert client.get("/learn/").context["interactive_count"] == len(TUTORIALS)
    node = KnowledgeNode.objects.get(pk="tutorial-attention-shapes")
    original = node.data
    node.data = {**original, "body": "An updated article"}
    node.save()
    assert results(client) == TUTORIALS - {node.pk}
    assert results(client, kind="tutorial", q=node.pk) == {node.pk}
    changed = client.get(f"/learn/{node.pk}/")
    assert changed.context["example"] is None and b"attention-lab" not in changed.content
    node.data = original
    node.save()
    assert results(client) == TUTORIALS
    KnowledgeNode.objects.filter(pk__in=TUTORIALS).update(published=False)
    learn = client.get("/learn/")
    assert not learn.context["interactive_count"]
    assert b"interactive-shortcut" not in learn.content
    assert b'value="interactive"' not in learn.content
    assert not results(client)
    assert b'value="interactive" selected' in client.get("/learn/?kind=interactive").content


def test_browser_checks_require_the_interactive_index():
    assert frozen_browser_features({})["BROWSER_INTERACTIVE_TUTORIALS"] == "0"
    assert (
        frozen_browser_features({"learning/interactive.py": "a" * 64})[
            "BROWSER_INTERACTIVE_TUTORIALS"
        ]
        == "1"
    )
