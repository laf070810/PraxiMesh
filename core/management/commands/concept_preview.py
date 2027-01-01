"""Write a self-contained map of the published example curriculum without a database."""

import os
import secrets
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.template.loader import render_to_string
from django.utils.translation import override

from core.content import ContentError, digest, load_catalog
from core.models import ProblemVersion
from learning.concept_map import build
from localization.packages import DEFAULT_ENGLISH_SUPPLEMENTS, load_translations, translated_fields
from localization.presentation import translated_public_problem


def _english():
    english = {}
    for name in ("en.json", *DEFAULT_ENGLISH_SUPPLEMENTS):
        data = load_translations(settings.CONTENT_ROOT / name)
        if data["locale"] != "en" or data["schema_version"] != 1:
            raise ContentError(f"Unexpected language or schema in {name}")
        for section in ("nodes", "problems"):
            for row in data[section]:
                key = (section, row["id"], row["source_digest"])
                if key in english:
                    raise ContentError(f"Duplicate translation for {row['id']}")
                english[key] = row
    return english


def public_catalog(language, *, include_paths=False, include_examples=False):
    catalog = load_catalog()
    english = _english() if language == "en" else {}
    nodes, cards = {}, []
    kinds = ("concept", "tutorial", "path") if include_paths else ("concept", "tutorial")
    for section, fields in (
        ("nodes", ("kind", "relations", "body", "license", "attribution")),
        ("problems", ("statement", "constraints", "difficulty", "language")),
    ):
        for source in catalog[section]:
            if section == "nodes" and source["kind"] not in kinds:
                continue
            key = source["id"]
            checksum = digest(source)
            text = source
            if language == "en":
                row = english.get((section, key, checksum))
                if not row or (
                    section == "problems" and row["source_revision"] != source["revision"]
                ):
                    raise ContentError(f"Missing matching translation for {key}")
                text = translated_fields(row["fields"], source, problem=section == "problems")
            if include_examples and section == "problems":
                version = ProblemVersion(data=source, digest=checksum)
                problem = translated_public_problem(
                    version, text if language == "en" else None, language
                )
                cards.append(dict(problem, state="new"))
                continue
            public = {
                name: text.get(name, source[name])
                for name in ("id", "title", "summary", "concepts", *fields)
            }
            if section == "nodes":
                if source["kind"] == "path":
                    public["steps"] = [
                        {"kind": step["kind"], "target": step["target"]} for step in source["steps"]
                    ]
                nodes[key] = dict(public, content_language=language, source_digest=checksum)
            else:
                cards.append(dict(public, state="new"))
    return nodes, cards


def render_preview(language, goal=""):
    return render_map(language, *public_catalog(language), goal=goal)


def render_map(language, nodes, cards, goal=""):
    if goal and (goal not in nodes or nodes[goal]["kind"] != "concept"):
        raise ContentError("Choose a published concept ID for --goal.")
    initial = build(nodes, cards, goal=goal)
    maps = [build(nodes, cards, goal=n["id"]) for n in initial["choices"]]
    static = settings.BASE_DIR / "static"

    def assets(*names):
        return "\n".join((static / name).read_text(encoding="utf-8") for name in names)

    with override(language):
        return render_to_string(
            "learning/concept_preview.html",
            {
                "language": language,
                "initial": initial["goal"],
                "routes": maps,
                "nonce": secrets.token_urlsafe(24),
                "css": assets("app.css", "concept-map.css", "concept-preview.css"),
                "js": assets("concept-preview.js", "concept-map.js"),
            },
        )


class Command(BaseCommand):
    help = "Save the sample concept maps, tutorial text and exercise statements for offline study."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--language", choices=("zh-hans", "en"), default="zh-hans")
        parser.add_argument("--goal", default="", help="Initial concept ID")
        parser.add_argument("--output", type=Path, required=True)

    def handle(self, *args, **options):
        path = options["output"]
        try:
            html = render_preview(options["language"], options["goal"])
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(html)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Saved offline concept maps to {path}")
