"""Public offline copies follow the same filters and publication rules as Learn."""

import re
from html import unescape

import pytest
from django.conf import settings
from django.core.management import call_command
from django.test import Client

from core.models import KnowledgeNode
from learning.interactive import EXAMPLES
from learning.models import TutorialReading
from localization.models import KnowledgeTranslation
from scripts.browser_acceptance import frozen_browser_features

ALL = "/learn/?kind=interactive&download=html"
MASK = "tutorial-causal-mask"
EN = {"HTTP_ACCEPT_LANGUAGE": "en-US"}


@pytest.fixture
def lessons(catalog):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))


def test_lesson_download_on_second_page_includes_both_pages(lessons, client):
    first = client.get("/learn/", {"kind": "interactive"}, **EN)
    page = first.context["page"]
    assert page.has_next()
    second = client.get("/learn/", {"kind": "interactive", "page": 2}, **EN)
    assert second.context["page"].number == 2
    ids = [lesson["id"] for response in (first, second) for lesson in response.context["page"]]
    assert len(ids) == len(EXAMPLES) and set(ids) == set(EXAMPLES)
    for response in (first, second):
        text = response.content.decode()
        assert f"Download all {len(ids)} lessons" in text
        link = unescape(re.search(r'data-download-lessons download\s+href="([^"]+)"', text)[1])
        assert link == ALL
        bundle = client.get(link, **EN)
        assert re.findall(r'<article id="([^"]+)">', bundle.content.decode()) == ids


def test_download_matches_filtered_results_in_order(lessons, client):
    query = {"kind": "interactive", "domain": "deep-learning", "q": "Attention"}
    response = client.get("/learn/", query, **EN)
    link = unescape(
        re.search(r'data-download-lessons download\s+href="([^"]+)"', response.content.decode())[1]
    )
    assert "domain=deep-learning" in link and "q=Attention" in link
    expected = [item["id"] for item in response.context["page"]]
    assert set(expected) == {MASK, "tutorial-attention-shapes"}
    file = client.get(link, **EN)
    assert file.status_code == 200
    assert file["Content-Disposition"] == 'attachment; filename="praximesh-lessons-en.html"'
    assert (
        file["Content-Type"] == "application/octet-stream" and "no-store" in file["Cache-Control"]
    )
    page = file.content.decode()
    assert '<html lang="en">' in page
    assert re.findall(r'<article id="([^"]+)">', page) == expected
    assert page.count("<script nonce=") == 2
    assert "spectrum-lab" not in page and "data:text/csv" not in page
    assert client.get(link + "&page=999", **EN).content.count(b"<article id=") == 2


def test_partial_site_and_saved_links_follow_publication(catalog, client):
    assert client.get(ALL).content.count(b"<article id=") == 1
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    assert client.get(ALL).content.count(b"<article id=") == len(EXAMPLES)
    link = ALL + "&q=" + MASK
    assert client.get(link).status_code == 200
    node = KnowledgeNode.objects.get(pk=MASK)
    node.data = {**node.data, "body": "Revised tutorial"}
    node.save()
    assert client.get(link).status_code == 404
    assert MASK.encode() not in client.get(ALL).content
    KnowledgeNode.objects.filter(pk__in=EXAMPLES).update(published=False)
    assert client.get(ALL).status_code == 404
    assert b"data-download-lessons" not in client.get("/learn/?kind=interactive").content
    assert client.post(ALL).status_code == 405
    assert client.get("/learn/?kind=tutorial&download=html").status_code == 404


def test_translation_withdrawal_and_html_escaping(lessons, client):
    translation = KnowledgeTranslation.objects.get(snapshot__node_id=MASK, published=True)
    link = ALL + "&q=" + MASK
    fields = {**translation.fields, "body": "New text </script><script>bad()</script>"}
    KnowledgeTranslation.objects.filter(pk=translation.pk).update(fields=fields)
    body = client.get(link, **EN).content.decode()
    assert "New text &lt;/script&gt;" in body and "<script>bad()" not in body
    KnowledgeTranslation.objects.filter(pk=translation.pk).update(published=False)
    body = client.get(link, **EN).content.decode()
    assert "New text" not in body and 'class="translation-fallback"' in body
    assert '<div lang="zh-hans">' in body
    assert KnowledgeNode.objects.get(pk=MASK).data["title"] in body


def test_download_omits_request_and_private_records(lessons, user, logged_client):
    saved = logged_client.get(ALL + "&marker=private-browser-marker")
    assert saved.status_code == 200
    body = saved.content.decode()
    assert "praximesh-lessons-zh-hans.html" in saved["Content-Disposition"]
    assert "private-browser-marker" not in body and "csrfmiddlewaretoken" not in body
    assert "default-src 'none'" in body and "data:text/csv" in body
    assert "<form" not in body and "def solve(" not in body
    assert not TutorialReading.objects.filter(user=user).exists()
    guest = Client().get(ALL)
    assert guest.status_code == 200

    def normalize(html):
        return re.sub(r'nonce[-="]+[a-zA-Z0-9_-]+', "nonce", html)

    assert normalize(body) == normalize(guest.content.decode())


def test_single_tutorial_link_never_falls_back_to_another_edition(lessons, logged_client, user):
    url = f"/learn/{MASK}/"
    link = url + "?download=html"
    assert b"data-download-lesson" in logged_client.get(url).content
    file = logged_client.get(link)
    assert f"praximesh-{MASK}-zh-hans.html" in file["Content-Disposition"]
    assert file.content.count(b"<article id=") == 1 and b"<nav" not in file.content
    assert "试试下面的例子" in file.content.decode()
    assert b"causal-lab" in file.content and b"attention-lab" not in file.content
    assert not TutorialReading.objects.filter(user=user).exists()
    assert logged_client.get("/learn/vectors/?download=html").status_code == 404
    node = KnowledgeNode.objects.get(pk=MASK)
    node.data = {**node.data, "body": "Replacement text"}
    node.save()
    assert b"data-download-lesson" not in logged_client.get(url).content
    assert logged_client.get(link).status_code == 404
    KnowledgeNode.objects.filter(pk=MASK).update(published=False)
    assert logged_client.get(link).status_code == 404


def test_download_check_follows_the_packaged_feature():
    key = "BROWSER_DOWNLOAD_LESSONS"
    assert frozen_browser_features({})[key] == "0"
    assert frozen_browser_features({"learning/offline.py": "1" * 64})[key] == "1"
