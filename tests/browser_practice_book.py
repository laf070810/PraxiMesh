"""Open the book just exported by the interface acceptance run, with no network."""

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from browser_runtime import launch_chromium
from playwright.sync_api import expect, sync_playwright


def check_controls(page):
    # A native select can clip its text even when the page fits the viewport.
    for width in (320, 361, 366, 390, 760, 761, 900, 901, 1366):
        page.set_viewport_size({"width": width, "height": 840})
        available = page.locator("#filters input, #filters select").evaluate_all(
            """fields => fields.map(field => {
              const style = getComputedStyle(field);
              const measure = document.createElement("canvas").getContext("2d");
              measure.font = style.font;
              const labels = field.options
                  ? Array.from(field.options, option => option.text)
                  : [field.placeholder];
              const widest = Math.max(...labels.map(label => measure.measureText(label).width));
              return field.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)
                  - widest - (field.options ? 21 : 0);
            })"""
        )
        assert len(available) == 3 and min(available) >= 0, (width, available)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def check_index(page, index, locale, artifacts):
    errors = []
    requests = []
    page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
    page.on(
        "request", lambda req: requests.append(req.url) if not req.url.startswith("file:") else None
    )
    page.goto(index.as_uri())
    expect(page.locator("#filters")).to_be_visible()
    expect(page.locator("html")).to_have_attribute("lang", locale)
    expect(page.locator("details")).to_have_count(53)
    expect(page.locator(".jumps a")).to_have_count(11)
    expect(page.locator("a.code")).to_have_count(53)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator(".jumps b").evaluate_all(
        "items=>items.every(b=>b.offsetHeight<=37 && b.offsetWidth>30)"
    )
    assert page.locator(".over span").evaluate_all(
        "items=>items.every(b=>b.offsetTop===items[0].offsetTop)"
    )
    page.screenshot(path=artifacts / f"practice-book-{locale}-{page.viewport_size['width']}.png")
    if page.viewport_size["width"] == 1366:
        check_controls(page)
    page.fill("#q", "WRITEBACK-PAGER")
    expect(page.locator("#total")).to_have_text("1 / 53")
    match = page.locator('details[data-exercise="writeback-pager"]')
    match.locator("summary").press("Enter")
    expect(match.locator(".exercise-id")).to_have_text("writeback-pager")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    match.locator("summary").press("Enter")
    page.locator("#clear").press("Enter")
    page.select_option("#language", "cuda")
    expect(page.locator("#total")).to_have_text("2 / 53")
    page.fill("#q", "zzzz-no-match")
    expect(page.locator("#empty")).to_be_visible()
    page.locator("#clear").press("Enter")
    page.select_option("#language", "python")
    page.select_option("#level", "入门")
    page.fill("#q", "正数" if locale == "zh-hans" else "positive")
    row = page.locator('[data-exercise="sum-positive"]')
    row.locator("summary").press("Enter")
    expect(row.locator("a.code")).to_have_attribute(
        "href", "http://127.0.0.1:8010/problems/sum-positive/"
    )
    row.locator("nav a").first.press("Enter")
    expect(page.locator('.map-detail:visible [data-exercise="sum-positive"]')).to_be_visible()
    page.goto(index.as_uri())
    page.locator('a[href$="#tutorial-fit-weights"]').press("Enter")
    expect(page.locator("#tutorial-fit-weights .fit-lab")).to_be_visible()
    page.goto(index.as_uri())
    page.locator(".languages a").press("Enter")
    expect(page.locator("html")).to_have_attribute(
        "lang", "en" if locale == "zh-hans" else "zh-hans"
    )
    assert not requests and not errors, (requests, errors)


def main(archive):
    artifacts = Path(os.environ["BROWSER_ARTIFACTS"])
    with TemporaryDirectory() as root, ZipFile(archive) as z, sync_playwright() as pw:
        for name in (
            "index.html",
            "index-en.html",
            "map-en.html",
            "map-zh-hans.html",
            "lessons-en.html",
            "lessons-zh-hans.html",
        ):
            (Path(root) / name).write_bytes(z.read(name))
        browser = launch_chromium(pw)
        try:
            for lang, name in [("zh-hans", "index.html"), ("en", "index-en.html")]:
                index = Path(root) / name
                for width in [320, 1366]:
                    with browser.new_page(
                        offline=True, viewport=dict(width=width, height=840)
                    ) as page:
                        check_index(page, index, lang, artifacts)
                with browser.new_page(offline=True, java_script_enabled=False) as plain:
                    plain.goto(index.as_uri())
                    expect(plain.locator("#filters")).not_to_be_visible()
                    row = plain.locator('[data-exercise="sum-positive"]')
                    row.locator("summary").press("Enter")
                    expect(row.locator(".description")).to_be_visible()
        finally:
            browser.close()
    print("Bilingual practice book works offline with filters, links and plain HTML.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
