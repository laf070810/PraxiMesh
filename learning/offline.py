"""Create a self-contained classroom from the selected public tutorials."""

import secrets
from urllib.parse import quote_from_bytes

from django.conf import settings
from django.http import Http404, HttpResponse
from django.template.loader import render_to_string
from django.utils.translation import get_language, override

from core.content import ContentError
from learning.interactive import interactive_example


def download_lessons(tutorials):
    if not tutorials:
        raise Http404
    language = "en" if (get_language() or "").split("-")[0] == "en" else "zh-hans"
    name = tutorials[0]["id"] if len(tutorials) == 1 else "lessons"
    return HttpResponse(
        render_lessons(tutorials, language).encode("utf-8"),
        content_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="praximesh-{name}-{language}.html"',
            "Cache-Control": "no-store",
        },
    )


def render_lessons(tutorials, language):
    static = settings.BASE_DIR / "static"
    styles = [(static / "lesson-preview.css").read_text(encoding="utf-8")]
    scripts = []
    lessons = []
    for node in tutorials:
        slug = node["id"]
        example = interactive_example(slug, node)
        if not example:
            raise ContentError(f"Unrecognized tutorial revision: {slug}")
        lessons.append(
            {
                "id": slug,
                "title": node["title"],
                "body": node["body"],
                "attribution": node["attribution"],
                "license": node["license"],
                "template": example.template,
                "content_language": node["content_language"],
                "translation_fallback": node.get("translation_fallback", False),
            }
        )
        if example.component == "spectrum":
            events = (static / "diphoton-pairs-v1.csv").read_bytes()
            lessons[-1]["csv_url"] = "data:text/csv;charset=utf-8," + quote_from_bytes(events)
        # Only application-owned files are inserted as raw CSS and JavaScript.
        styles.append((static / f"{example.asset}.css").read_text(encoding="utf-8"))
        scripts.append((static / f"{example.asset}.js").read_text(encoding="utf-8"))
    with override(language):
        return render_to_string(
            "learning/lesson_preview.html",
            {
                "language": language,
                "nonce": secrets.token_urlsafe(24),
                "lessons": lessons,
                "styles": "\n".join(styles),
                "scripts": scripts,
            },
        )
