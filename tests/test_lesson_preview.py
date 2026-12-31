"""The offline reader uses reviewed tutorial data, never a running site."""

import stat

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from core.management.commands import lesson_preview
from learning.interactive import EXAMPLES


@pytest.mark.parametrize(
    "lang, title, intro",
    [
        ("zh-hans", "两份误差，为什么偏置没变？", "只用一个隐藏单元"),
        ("en", "Two errors, yet the bias stays put", "Use just one hidden unit"),
    ],
)
def test_offline_lessons_without_database(tmp_path, lang, title, intro):
    path = tmp_path / "book.html"
    call_command("lesson_preview", "--language", lang, "--output", str(path))
    page = path.read_text()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert f'<html lang="{lang}">' in page
    assert title in page and intro in page
    assert "default-src 'none'" in page
    assert page.count("<script nonce=") == page.count("<article id=") == len(EXAMPLES)
    assert "<link " not in page and " src=" not in page
    for key, example in EXAMPLES.items():
        assert f'href="#{key}"' in page
        assert f'class="{example.component}-lab" hidden' in page
    assert "def solve(" not in page and "def main(" not in page
    assert "<form " not in page
    with pytest.raises(CommandError):
        call_command("lesson_preview", "--output", str(path))
    assert path.read_text() == page


def test_only_text_from_a_matching_english_revision_is_included(tmp_path, monkeypatch):
    translations = lesson_preview.english_lessons()
    monkeypatch.setattr(lesson_preview, "english_lessons", lambda: translations)
    row = translations["tutorial-first-backward-pass"]
    row["fields"]["body"] = "</style><script>unexpected()</script>"
    page = lesson_preview.render_preview("en")
    assert "&lt;script&gt;unexpected()&lt;/script&gt;" in page
    assert "<script>unexpected()" not in page
    row["source_digest"] = "a" * 64
    path = tmp_path / "stale.html"
    with pytest.raises(CommandError, match="tutorial-first-backward-pass"):
        call_command("lesson_preview", "--output", str(path), "--language", "en")
    assert not path.exists()


def test_example_digest_is_checked_before_writing(tmp_path, monkeypatch):
    name = "tutorial-first-backward-pass"
    monkeypatch.setitem(EXAMPLES, name, EXAMPLES[name]._replace(digest="0" * 64))
    path = tmp_path / "changed.html"
    with pytest.raises(CommandError, match="Unrecognized tutorial revision"):
        call_command("lesson_preview", "--output", str(path))
    assert not path.exists()
