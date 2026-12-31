"""English text for the exact project and challenge revisions shipped with the app."""

from functools import cache

from django.conf import settings
from django.utils.translation import get_language

from core.content import ContentError
from localization.packages import exact_keys, load_translations

SECTIONS = {"projects": ("integration_goal", "stages"), "challenges": ("rules", "tasks")}


def validate_text(row, names):
    if any(not isinstance(row[name], str) or not row[name].strip() for name in names):
        raise ContentError("Activity translations require nonempty text.")


@cache
def activity_catalog(path):
    """This file is a release asset. Never read text from user-supplied paths."""
    if not path.is_file():
        return {}
    data = load_translations(path)
    exact_keys(data, set(SECTIONS))
    catalog = {}
    for kind, (detail, children) in SECTIONS.items():
        if not isinstance(data[kind], list):
            raise ContentError("Expected a list of activity translations.")
        for row in data[kind]:
            fields = {"title", "summary", detail}
            exact_keys(row, fields | {"id", "source_revision", "source_digest", children})
            validate_text(row, fields | {"id", "source_digest"})
            if type(row["source_revision"]) is not int or row["source_revision"] < 1:
                raise ContentError("Invalid activity revision.")
            if not isinstance(row[children], dict) or not row[children]:
                raise ContentError("Expected translated stages or tasks.")
            for item in row[children].values():
                exact_keys(item, {"title", "description"})
                validate_text(item, ("title", "description"))
            key = (kind, row["id"], row["source_revision"], row["source_digest"])
            if key in catalog:
                raise ContentError("Duplicate activity translation.")
            catalog[key] = row
    return catalog


def english_text(kind, slug, revision, digest):
    catalog = activity_catalog(settings.CONTENT_ROOT / "activities-en.json")
    return catalog.get((kind, slug, revision, digest))


def activity_text(kind, revision, *, cards=()):
    """Translate only the display fields of a revision and its rendered children."""
    detail, children = SECTIONS[kind]
    source = revision.data
    identifier = revision.project_id if kind == "projects" else revision.challenge_id
    translated = english_text(kind, identifier, revision.revision, revision.digest)
    if translated and translated[children].keys() != {part["id"] for part in source[children]}:
        translated = None
    english = (get_language() or "").split("-")[0] == "en"
    if english and translated:
        entries = translated[children]
        for card in cards:
            entry = entries[card["key"]]
            card["title"] = entry["title"]
            card["description"] = entry["description"]
            for dependency in card.get("recommended", []):
                dependency["title"] = entries[dependency["key"]]["title"]
    text = translated if english and translated else source
    return {
        "title": text["title"],
        "summary": text["summary"],
        detail: text[detail],
        "content_language": "en" if english and translated else "zh-hans",
        "has_english": bool(translated),
        "translation_fallback": english and not translated,
    }
