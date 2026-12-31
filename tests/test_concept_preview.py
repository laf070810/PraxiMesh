"""Offline concept maps project public text from the checkout, with no application database."""

import re
import stat
from html import unescape

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from core.content import load_catalog
from core.management.commands import concept_preview


@pytest.mark.parametrize("language", ["zh-hans", "en"])
def test_entire_sample_map_is_offline_and_keeps_all_exercise_sources_private(tmp_path, language):
    catalog = load_catalog()
    concepts = {node["id"] for node in catalog["nodes"] if node["kind"] == "concept"}
    out = tmp_path / "concepts.html"
    call_command("concept_preview", language=language, goal="vectors", output=out)
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    page = out.read_text()
    assert f'<html lang="{language}">' in page and 'data-initial="vectors"' in page
    assert ("Vectors and the dot product" if language == "en" else "向量与点积") in page
    assert set(re.findall(r'data-route="([^"]+)"', page)) == concepts
    assert set(re.findall(r'data-about="([^"]+)"', page)) == concepts
    assert set(re.findall(r'data-exercise="([^"]+)"', page)) == {
        task["id"] for task in catalog["problems"]
    }
    assert "default-src 'none'" in page and " src=" not in page and "<form" not in page
    assert page.count("<script nonce=") == 1
    assert "data-map-plan" not in page and "data-map-practice" not in page
    assert all(link.startswith("#") for link in re.findall(r'href="([^"]*)"', page))
    text = unescape(page)
    for task in catalog["problems"]:
        assert task["reference"].strip() not in text
    with pytest.raises(CommandError):
        call_command("concept_preview", output=out)
    assert out.read_text() == page


def test_reject_bad_target_and_changed_translation_before_creating_file(tmp_path, monkeypatch):
    out = tmp_path / "english.html"
    with pytest.raises(CommandError, match="concept ID"):
        call_command("concept_preview", goal="tutorial-stale-edit", output=out)
    assert not out.exists()
    translations = concept_preview._english()
    translation = next(row for (_, slug, _), row in translations.items() if slug == "note-service")
    translation["source_revision"] += 1
    monkeypatch.setattr(concept_preview, "_english", lambda: translations)
    with pytest.raises(CommandError, match="note-service"):
        call_command("concept_preview", language="en", output=out)
    assert not out.exists()


def test_map_escapes_tutorial_and_exercise_text(monkeypatch):
    translations = concept_preview._english()
    sample = "</details><script>unexpected()</script>"
    for (_, key, _), row in translations.items():
        if key == "tutorial-stale-edit":
            row["fields"]["body"] = sample
        if key == "note-service":
            row["fields"]["statement"] = sample
    monkeypatch.setattr(concept_preview, "_english", lambda: translations)
    page = concept_preview.render_preview("en")
    assert sample not in page
    assert page.count("&lt;script&gt;unexpected()&lt;/script&gt;") >= 2
