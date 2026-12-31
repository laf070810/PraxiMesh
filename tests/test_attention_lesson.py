from django.conf import settings
from django.core.management import call_command

from core.models import KnowledgeNode
from scripts.browser_acceptance import frozen_browser_features


def test_experiment_only_appears_on_the_reviewed_lesson(catalog, client):
    call_command("content_import", translations=str(settings.CONTENT_ROOT / "en.json"))
    lesson = KnowledgeNode.objects.get(pk="tutorial-attention-shapes")
    url = f"/learn/{lesson.pk}/"
    for lang, heading in (("zh-hans", "更偏向 2，还是 6？"), ("en", "Closer to 2 or 6?")):
        page = client.get(url, HTTP_ACCEPT_LANGUAGE=lang).content.decode()
        assert heading in page and 'class="attention-lab" hidden' in page
        assert "attention-lab." in page and "/problems/numpy-scaled-dot-product-attention/" in page
    assert b"attention-lab" not in client.get("/learn/scaled-dot-product-attention/").content
    lesson.data = {**lesson.data, "body": "Another example"}
    lesson.save()
    changed = client.get(url).content
    assert b"Another example" in changed and b"attention-lab" not in changed
    lesson.published = False
    lesson.save()
    assert client.get(url).status_code == 404


def test_frozen_lesson_checks_follow_the_package():
    assert frozen_browser_features({})["BROWSER_ATTENTION_LAB"] == "0"
    files = {"templates/learning/attention_lab.html": "a" * 64}
    assert frozen_browser_features(files)["BROWSER_ATTENTION_LAB"] == "1"
