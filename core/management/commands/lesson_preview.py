"""Build a stand-alone copy of the interactive tutorials shipped with this checkout."""

import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.content import ContentError, digest, load_catalog
from learning.interactive import EXAMPLES, interactive_example
from learning.offline import render_lessons
from localization.packages import DEFAULT_ENGLISH_SUPPLEMENTS, load_translations, translated_fields


def english_lessons():
    lessons = {}
    for filename in ("en.json", *DEFAULT_ENGLISH_SUPPLEMENTS):
        package = load_translations(settings.CONTENT_ROOT / filename)
        if package.get("locale") != "en" or package.get("schema_version") != 1:
            raise ContentError(f"Expected an English translation package: {filename}")
        for item in package["nodes"]:
            slug = item["id"]
            if slug in EXAMPLES:
                if slug in lessons:
                    raise ContentError(f"Duplicate lesson translation: {slug}")
                lessons[slug] = item
    return lessons


def render_preview(language):
    catalog = {node["id"]: node for node in load_catalog()["nodes"]}
    english = english_lessons() if language == "en" else {}
    tutorials = []
    for slug in EXAMPLES:
        node = catalog.get(slug)
        if not node:
            raise ContentError(f"Missing tutorial: {slug}")
        checksum = digest(node)
        example = interactive_example(slug, {**node, "source_digest": checksum})
        if not example:
            raise ContentError(f"Unrecognized tutorial revision: {slug}")
        text = node
        if language == "en":
            item = english.get(slug)
            if not item or item["source_digest"] != checksum:
                raise ContentError(f"Missing matching English tutorial: {slug}")
            text = translated_fields(item["fields"], node)
        tutorials.append(
            {
                **node,
                **text,
                "source_digest": checksum,
                "content_language": language,
            }
        )
    return render_lessons(tutorials, language)


class Command(BaseCommand):
    help = "Save the built-in interactive tutorials as one offline HTML file without a database."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--language", choices=("zh-hans", "en"), default="zh-hans")
        parser.add_argument("--output", type=Path, required=True)

    def handle(self, *args, **options):
        path = options["output"]
        try:
            page = render_preview(options["language"])
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as output:
                output.write(page)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Saved {len(EXAMPLES)} interactive tutorials to {path}")
