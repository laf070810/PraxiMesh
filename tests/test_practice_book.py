"""The take-home practice book is built without a database or a running site."""

import re
import stat
from html import unescape
from zipfile import ZipFile

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from core.content import load_catalog
from core.management.commands import concept_preview
from learning.interactive import EXAMPLES


def test_bilingual_book_has_only_local_links_and_public_material(tmp_path):
    path = tmp_path / "book.zip"
    call_command("practice_book", output=path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    catalog = load_catalog()
    slugs = {p["id"] for p in catalog["problems"]}
    with ZipFile(path) as z:
        assert z.testzip() is None
        assert sorted(z.namelist()) == sorted(
            [
                "index.html",
                "index-en.html",
                "map-zh-hans.html",
                "map-en.html",
                "lessons-zh-hans.html",
                "lessons-en.html",
            ]
        )
        pages = {name: z.read(name).decode() for name in z.namelist()}
    for locale, index in (("zh-hans", "index.html"), ("en", "index-en.html")):
        text = pages[index]
        assert f'<html lang="{locale}">' in text
        assert ("Practice handbook" if locale == "en" else "练习手册") in text
        assert len(re.findall("<details data-exercise=", text)) == len(slugs)
        assert set(re.findall(r'<code class="exercise-id">([^<]+)</code>', text)) == slugs
        routes = pages[f"map-{locale}.html"]
        for page in [text, routes]:
            assert set(re.findall('data-exercise="([^"]+)"', page)) == slugs
        assert set(re.findall(r"lessons-[\w-]+[.]html#([\w-]+)", text)) == set(EXAMPLES)
        assert "default-src 'none'" in text and " src=" not in text
        assert 'class="code"' not in text
        assert text.count("<script nonce=") == text.count("<style nonce=") == 1
        for url in re.findall('href="([^"]+)"', text):
            file, _, anchor = url.partition("#")
            assert file or anchor
            destination = pages[file or index]
            if anchor:
                assert f'id="{anchor}"' in destination
    plain = unescape("\n".join(pages.values()))
    for p in catalog["problems"]:
        assert p["reference"].strip() not in plain
    before = path.read_bytes()
    with pytest.raises(CommandError):
        call_command("practice_book", output=path)
    assert before == path.read_bytes()


def test_explicit_site_links_and_escaped_public_text(tmp_path, monkeypatch):
    path = tmp_path / "book.zip"
    public = concept_preview._english()
    sample = "</summary><script>unexpected()</script>"
    row = next(
        v
        for (group, slug, _), v in public.items()
        if group == "problems" and slug == "sum-positive"
    )
    row["fields"]["title"] = sample
    monkeypatch.setattr(concept_preview, "_english", lambda: public)
    call_command("practice_book", site="http://127.0.0.1:8010/", output=path)
    with ZipFile(path) as z:
        text = z.read("index-en.html").decode()
    assert sample not in text and "&lt;script&gt;unexpected()&lt;/script&gt;" in text
    assert {url for url in re.findall('href="([^"]+)"', text) if url.startswith("http")} == {
        f"http://127.0.0.1:8010/problems/{item['id']}/" for item in load_catalog()["problems"]
    }
    assert 'rel="noreferrer noopener"' in text


@pytest.mark.parametrize(
    "site",
    [
        "file:///tmp/example",
        "//example.org",
        "javascript:alert(1)",
        "https://me@example.org",
        "https://example.org/?q=1",
        "https://example.org/#part",
        "https://example.org/demo",
        "https://localhost:0",
        "https://localhost:65536",
        "http://example.org\\test",
    ],
)
def test_invalid_editor_origin_does_not_create_a_book(tmp_path, site):
    path = tmp_path / "output.zip"
    with pytest.raises(CommandError, match="--site"):
        call_command("practice_book", site=site, output=path)
    assert not path.exists()


def test_missing_exact_translation_leaves_no_partial_archive(tmp_path, monkeypatch):
    english = concept_preview._english()
    row = next(
        v
        for (group, slug, _), v in english.items()
        if group == "problems" and slug == "sum-positive"
    )
    row["source_revision"] += 1
    monkeypatch.setattr(concept_preview, "_english", lambda: english)
    path = tmp_path / "book.zip"
    with pytest.raises(CommandError, match="Missing matching translation"):
        call_command("practice_book", output=path)
    assert not path.exists()


def test_full_path_order_and_links_in_both_languages(tmp_path):
    tasks = load_catalog()
    expected = {node["id"]: node for node in tasks["nodes"] if node["kind"] == "path"}
    assert len(expected) == 18
    out = tmp_path / "paths.zip"
    call_command("practice_book", output=out)
    with ZipFile(out) as archive:
        for language, index, alternate in (
            ("zh-hans", "index.html", "index-en.html"),
            ("en", "index-en.html", "index.html"),
        ):
            page = archive.read(index).decode()
            assert page.count('class="book-path"') == len(expected)
            for exercise in tasks["problems"]:
                assert f'href="{alternate}#exercise-{exercise["id"]}"' in page
            for key, node in expected.items():
                section = page.split(f'id="path-{key}">')[1].split("</ol>")[0]
                assert f'href="{alternate}#path-{key}"' in section
                entries = re.findall(r'<li data-step="([^"]+)">(.*?)</li>', section, re.S)
                assert [slug for slug, _ in entries] == [s["target"] for s in node["steps"]]
                for (slug, body), step in zip(entries, node["steps"], strict=True):
                    if step["kind"] == "problem":
                        assert f'href="#exercise-{slug}"' in body
                        question = page.split(f'id="exercise-{slug}"')[1].split("</details>")[0]
                        assert f'href="#path-{key}"' in question
                    else:
                        assert 'class="path-reading"' in body and 'class="path-body"' in body
                        assert (f'href="lessons-{language}.html#{slug}"' in body) == (
                            slug in EXAMPLES
                        )
            note = (
                "探测车的最后一天" if language == "zh-hans" else "The last day of a rover mission"
            )
            assert note in page
            assert "tutorial-four-tickets" in page
            links = page.split('id="exercise-dot-product"')[1].split("</details>")[0]
            assert set(re.findall('href="#path-([^"]+)"', links)) == {
                "python-to-numerical",
                "diphoton-spectrum",
            }


def test_only_handbook_needs_path_translation_and_escapes_its_text(tmp_path, monkeypatch):
    translations = concept_preview._english()
    key = next(k for k in translations if k[1] == "rover-expedition")
    row = translations[key]
    row["fields"]["body"] = "</p><script>unexpected()</script>"
    monkeypatch.setattr(concept_preview, "_english", lambda: translations)
    output = tmp_path / "escaped.zip"
    call_command("practice_book", output=output)
    with ZipFile(output) as archive:
        text = archive.read("index-en.html").decode()
        assert "<script>unexpected()" not in text
        assert "&lt;script&gt;unexpected()&lt;/script&gt;" in text
    translations[("nodes", key[1], "0" * 64)] = translations.pop(key)
    assert key[1] not in concept_preview.public_catalog("en")[0]
    bad = tmp_path / "untranslated.zip"
    with pytest.raises(CommandError, match="Missing matching translation for rover-expedition"):
        call_command("practice_book", output=bad)
    assert not bad.exists()
