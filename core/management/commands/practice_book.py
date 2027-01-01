"""Build a bilingual download for classrooms with intermittent connectivity."""

import base64
import io
import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import URLValidator
from django.template.loader import render_to_string
from django.utils.translation import override

from core.management.commands.concept_preview import public_catalog, render_map
from learning.interactive import EXAMPLES
from learning.offline import render_lessons


def site_origin(value):
    if not value:
        return ""
    try:
        URLValidator(schemes=["http", "https"])(value)
        parts = urlsplit(value)
        if (
            parts.username is not None
            or not parts.hostname
            or parts.netloc.endswith(":")
            or parts.port == 0
            or parts.path not in ("", "/")
            or any(c in value for c in "?#\\")
            or any(ord(c) <= 32 for c in value)
        ):
            raise ValueError
    except (ValueError, ValidationError) as exc:
        raise CommandError("Use just an HTTP or HTTPS site origin for --site.") from exc
    return value.removesuffix("/")


def reading_paths(nodes, cards):
    """Keep the published step order and link shared exercises to every path."""
    exercises = {card["id"]: card for card in cards}
    paths = []
    for node in nodes.values():
        if node["kind"] != "path":
            continue
        steps = []
        for step in node["steps"]:
            slug = step["target"]
            if step["kind"] == "problem":
                card = exercises[slug]
                card["paths"].append({"id": node["id"], "title": node["title"]})
                steps.append({"id": slug, "title": card["title"], "exercise": True})
            else:
                steps.append({**nodes[slug], "interactive": slug in EXAMPLES})
        paths.append({**node, "steps": steps})
    return paths


def exercise_card(problem, concepts):
    extension = {"python": "py", "javascript": "js", "cuda": "cu"}[problem["language"]]
    return {
        **problem,
        "topics": [concepts[key] for key in problem["concepts"]],
        "paths": [],
        "filename": f"{problem['id']}-v{problem['revision']}.{extension}",
        "download": base64.b64encode(problem["starter"].encode("utf-8")).decode("ascii"),
    }


def write_language(archive, language, site):
    nodes, problems = public_catalog(language, include_paths=True, include_examples=True)
    concepts = {key: item for key, item in nodes.items() if item["kind"] == "concept"}
    lessons = [nodes[slug] for slug in EXAMPLES]
    levels = ("入门", "基础", "进阶")
    cards = [
        exercise_card(problem, concepts)
        for problem in sorted(problems, key=lambda p: levels.index(p["difficulty"]))
    ]
    static = settings.BASE_DIR / "static"
    with override(language):
        index = render_to_string(
            "learning/practice_book.html",
            {
                "language": language,
                "site": site,
                "lessons": lessons,
                "concept_count": len(concepts),
                "cards": cards,
                "paths": reading_paths(nodes, cards),
                "levels": levels,
                "languages": sorted({p["language"] for p in problems}),
                "nonce": secrets.token_urlsafe(24),
                "css": (static / "practice-book.css").read_text(encoding="utf-8"),
                "js": (static / "practice-book.js").read_text(encoding="utf-8"),
            },
        )
    archive.writestr("index.html" if language == "zh-hans" else "index-en.html", index)
    archive.writestr(f"map-{language}.html", render_map(language, nodes, problems))
    archive.writestr(f"lessons-{language}.html", render_lessons(lessons, language))


class Command(BaseCommand):
    help = "Export a bilingual ZIP of learning paths, exercises, concept maps and lessons from this checkout."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--output", type=Path, required=True)
        parser.add_argument("--site", default="", help="Optional site origin for editor links")

    def handle(self, *args, **options):
        site = site_origin(options["site"])
        path = options["output"]
        try:
            # Finish both languages before opening the destination.
            bundle = io.BytesIO()
            with ZipFile(bundle, "w", compression=ZIP_DEFLATED) as archive:
                for language in ("zh-hans", "en"):
                    write_language(archive, language, site)
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "wb") as output:
                output.write(bundle.getbuffer())
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Saved {path}. Extract the ZIP and open index.html or index-en.html.")
