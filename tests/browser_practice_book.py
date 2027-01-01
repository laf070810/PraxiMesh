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
    for width in (320, 361, 366, 390, 540, 541, 760, 761, 900, 901, 960, 961, 1366):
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
        hero = page.locator(".hero")
        assert hero.evaluate("""hero => {
            const plot = hero.querySelector("svg").getBoundingClientRect();
            const links = [...hero.querySelectorAll("nav a")];
            const boxes = links.map(el => el.getBoundingClientRect());
            return boxes.length === 4 &&
                boxes.every(box => innerWidth <= 960 || box.right < plot.left) &&
                (innerWidth <= 540 || [0, 2].every(i => boxes[i].top === boxes[i + 1].top &&
                   boxes[i].bottom === boxes[i + 1].bottom &&
                   boxes[i].right < boxes[i + 1].left));
        }"""), width
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def check_paths(page, index, locale, artifacts):
    english = locale == "en"
    page.locator('.hero a[href="#paths"]').press("Enter")
    paths = page.locator(".book-paths")
    expect(page.locator("#paths")).to_be_focused()
    expect(paths.locator(".book-path")).to_have_count(17)
    route = page.locator('[data-path="rover-expedition"]')
    # Native fragment focus can precede hashchange and opening the path list.
    expect(route.locator(":scope > summary")).to_be_visible()
    route.locator(":scope > summary").press("Enter")
    expect(route.locator("ol")).to_be_visible()
    expect(route.locator("ol > li")).to_have_count(6)
    reading = route.locator('[data-step="tutorial-four-tickets"]')
    reading.locator("summary").press("Enter")
    expect(reading.locator("p")).to_be_visible()
    expect(reading.locator("p")).to_contain_text("5.5")
    expect(route.locator(".path-task")).to_have_count(3)
    titles = route.locator("li strong").evaluate_all(
        "items => items.map(el => el.getBoundingClientRect().left)"
    )
    assert len(titles) == 6 and max(titles) - min(titles) < 1, titles
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    width = page.viewport_size["width"]
    route.screenshot(path=artifacts / f"paths-{locale}-{width}.png")
    reading.locator("summary").press("Enter")

    # A route can lead to a previously hidden card. Keep compatible filters.
    page.select_option("#language", "cuda")
    task = route.locator('a[href="#exercise-rover-planner"]')
    task.press("Enter")
    card = page.locator('[data-exercise="rover-planner"]')
    expect(card.locator(":scope > summary")).to_be_focused()
    expect(card.locator(".description")).to_be_in_viewport()
    expect(card.locator(".cleared-filter")).to_be_visible()
    expect(page.locator("#language")).to_have_value("")
    expect(page.locator("#total")).to_have_text("56 / 56")
    page.select_option("#language", "python")
    expect(card.locator(".cleared-filter")).to_be_hidden()
    card.locator('.path-links a[href="#path-rover-expedition"]').press("Enter")
    expect(route.locator(":scope > summary")).to_be_focused()
    task.press("Enter")
    expect(card.locator(":scope > summary")).to_be_focused()
    expect(page.locator("#language")).to_have_value("python")
    page.go_back()
    expect(route.locator(":scope > summary")).to_be_focused()
    route.locator(".path-intro a").press("Enter")
    expect(page.locator("html")).to_have_attribute("lang", "zh-hans" if english else "en")
    expect(route.locator(":scope > summary")).to_be_focused()
    expect(route.locator("ol")).to_be_visible()
    task.press("Enter")
    expect(card.locator(":scope > summary")).to_be_focused()
    expect(card.locator(".exercise-label a")).to_be_visible()
    card.locator(".exercise-label a").press("Enter")
    expect(page.locator("html")).to_have_attribute("lang", locale)
    expect(card.locator(".description")).to_be_visible()
    expect(card.locator(":scope > summary")).to_be_focused()
    card.locator(".path-links a").press("Enter")
    expect(route.locator(":scope > summary")).to_be_focused()
    expect(route.locator("ol")).to_be_visible()
    lesson = route.locator('[data-step="tutorial-rover-horizon"]')
    lesson.locator("summary").press("Enter")
    lesson.locator(".lab-link").press("Enter")
    expect(page.locator(".rover-lab")).to_be_in_viewport()
    page.locator('.rover-lab [data-choice="1"]').press("Enter")
    expect(page.locator(".rover-calculation b")).to_have_text(["4", "5.5"])
    page.goto(index.as_uri())


def check_plain_path(page):
    page.locator("#paths").press("Enter")
    page.locator("#path-diphoton-spectrum").press("Enter")
    page.locator('[data-path="diphoton-spectrum"] .path-task').first.press("Enter")
    card = page.locator('[data-exercise="dot-product"]')
    expect(card).to_be_in_viewport()
    card.locator(":scope > summary").press("Enter")
    expect(card.locator(".description")).to_be_visible()
    expect(card.locator(".path-links a")).to_have_count(2)
    card.locator('a[href="#path-python-to-numerical"]').press("Enter")
    expect(page.locator("#path-python-to-numerical")).to_be_in_viewport()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def check_material(page, row, locale, artifacts):
    examples = row.locator(".public-examples")
    examples.locator("summary").press("Enter")
    expect(examples.locator(".example strong")).to_have_text(
        ["Mixed signs", "Empty list"] if locale == "en" else ["正负混合", "空列表"]
    )
    expect(examples.locator(".example pre").first).to_contain_text("solve([-3, 2, 0, 5])")
    expect(examples.locator(".grading-criteria")).to_be_visible()
    starter = row.locator(".starter")
    starter.locator("summary").press("Enter")
    text = starter.locator("pre code").text_content()
    assert text.startswith("def solve(values):") and text.endswith("\n")
    with page.expect_download() as pending:
        starter.locator("a[download]").press("Enter")
    assert pending.value.suggested_filename == "sum-positive-v3.py"
    assert pending.value.path().read_bytes() == text.encode("utf-8")
    hint = row.locator(".hint").first
    expect(hint.locator("p")).to_be_hidden()
    hint.locator("summary").press("Enter")
    expect(hint.locator("p")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if artifacts:
        row.screenshot(path=artifacts / f"exercise-{locale}-{page.viewport_size['width']}.png")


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
    expect(page.locator("details[data-exercise]")).to_have_count(56)
    expect(page.locator(".jumps a")).to_have_count(12)
    expect(page.locator("a.code")).to_have_count(56)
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
    check_paths(page, index, locale, artifacts)
    for slug, extension in (("cuda-matrix-product", "cu"), ("js-window-mean", "js")):
        card = page.locator(f'[data-exercise="{slug}"]')
        card.locator(":scope > summary").press("Enter")
        card.locator(".public-examples summary").press("Enter")
        card.locator(".starter summary").press("Enter")
        with page.expect_download() as pending:
            card.locator("a[download]").press("Enter")
        assert pending.value.suggested_filename == f"{slug}-v1.{extension}"
        assert (
            pending.value.path().read_bytes()
            == card.locator(".starter pre code").text_content().encode()
        )
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        card.locator(":scope > summary").press("Enter")
    page.fill("#q", "在这里实现你的解法")
    expect(page.locator("#total")).to_have_text("0 / 56")
    page.fill("#q", "WRITEBACK-PAGER")
    expect(page.locator("#total")).to_have_text("1 / 56")
    match = page.locator('details[data-exercise="writeback-pager"]')
    match.locator(":scope > summary").press("Enter")
    expect(match.locator(".exercise-id")).to_have_text("writeback-pager")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    match.locator(":scope > summary").press("Enter")
    page.locator("#clear").press("Enter")
    page.select_option("#language", "cuda")
    expect(page.locator("#total")).to_have_text("2 / 56")
    page.fill("#q", "zzzz-no-match")
    expect(page.locator("#empty")).to_be_visible()
    page.locator("#clear").press("Enter")
    page.select_option("#language", "python")
    page.select_option("#level", "入门")
    page.fill("#q", "正数" if locale == "zh-hans" else "positive")
    row = page.locator('[data-exercise="sum-positive"]')
    row.locator(":scope > summary").press("Enter")
    check_material(page, row, locale, artifacts)
    expect(row.locator("a.code")).to_have_attribute(
        "href", "http://127.0.0.1:8010/problems/sum-positive/"
    )
    row.locator("nav a").first.press("Enter")
    expect(page.locator('.map-detail:visible [data-exercise="sum-positive"]')).to_be_visible()
    page.goto(index.as_uri())
    page.locator('.jumps a[href$="#tutorial-fit-weights"]').press("Enter")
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
                with browser.new_page(
                    offline=True, java_script_enabled=False, viewport={"width": 320, "height": 700}
                ) as plain:
                    plain.goto(index.as_uri())
                    expect(plain.locator("#filters")).not_to_be_visible()
                    check_plain_path(plain)
                    row = plain.locator('[data-exercise="sum-positive"]')
                    row.locator(":scope > summary").press("Enter")
                    expect(row.locator(".description")).to_be_visible()
                    check_material(plain, row, lang, None)
        finally:
            browser.close()
    print("Bilingual practice book works offline with filters, links and plain HTML.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
