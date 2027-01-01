"""Pick exercises on a local real site, then read the downloaded index offline."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

from browser_community import launch_arguments
from browser_runtime import launch_chromium
from playwright.sync_api import expect, sync_playwright


def check_actions(page):
    links = page.locator(".practice-actions a")
    assert links.count() >= 2
    assert links.evaluate_all("""links => links.every(link => {
        const box = link.getBoundingClientRect();
        const text = document.createRange();
        text.selectNodeContents(link);
        const lines = [...text.getClientRects()];
        return box.height >= 44 && box.left >= 0 && box.right <= innerWidth &&
            lines.length && lines.every(rect => Math.abs(rect.top - lines[0].top) < 5);
    })""")


def check_page(page, base, locale, width, script, artifacts):
    page.goto(base + "/practice/?language=python&page=2")
    rows = page.locator("a.problem-row")
    expect(rows).to_have_count(12)
    choices = rows.evaluate_all("rows => rows.map(el => el.pathname.split('/').at(-2))")
    check_actions(page)
    page.locator("[data-pack-link]").press("Enter")
    page.wait_for_load_state("load")
    params = parse_qs(urlsplit(page.url).query)
    assert params == {"language": ["python"], "page": ["2"], "pack": ["1"]}
    picker = page.locator(".exercise-pack")
    options = picker.locator('input[type="checkbox"]')
    expect(options).to_have_count(12)
    check_actions(page)
    submit = picker.locator('button[type="submit"]')
    expect(submit).to_contain_text("ZIP")
    if script:
        expect(submit).to_be_disabled()
        picker.locator("[data-pack-select]").press("Enter")
        expect(picker.locator("[data-pack-count]")).to_have_text("12")
        picker.locator("[data-pack-clear]").press("Enter")
        expect(submit).to_be_disabled()
    else:
        expect(picker.locator("[data-pack-bulk]")).to_be_hidden()
    for row in (options.first, options.last):
        row.focus()
        expect(row).to_be_focused()
        page.keyboard.press("Space")
        expect(row).to_be_checked()
    if script:
        expect(picker.locator("[data-pack-count]")).to_have_text("2")
    expect(submit).to_be_enabled()
    backgrounds = picker.locator(".pack-options label").evaluate_all(
        "labels => labels.map(el => getComputedStyle(el).backgroundColor)"
    )
    assert backgrounds[0] == backgrounds[-1] != backgrounds[1]
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert picker.evaluate("""el => [...el.querySelectorAll('label')].every(label=>{
        const box = label.querySelector('input').getBoundingClientRect();
        const title = label.querySelector('strong').getBoundingClientRect();
        return box.width >= 12 && box.height >= 12 && title.left > box.right &&
            Math.abs(title.top - box.top) < 7 && label.scrollWidth <= label.clientWidth;
    })""")
    picker.screenshot(path=artifacts / f"choose-exercises-{locale}-{width}.png")
    with page.expect_download() as pending:
        submit.press("Enter")
    result = pending.value
    try:
        assert result.suggested_filename == "praximesh-exercises.zip"
        with ZipFile(result.path()) as archive:
            names = archive.namelist()
            assert len(names) == 5 and names[-1] == "index.html"
            for slug, i in [(choices[0], 0), (choices[-1], 2)]:
                data = json.loads(archive.read(names[i]))
                question = data["package"]["problem"]
                folder = f"{slug}-v{question['revision']}"
                assert question["id"] == slug and data["server"] == base
                assert names[i : i + 2] == [folder + "/exercise.json", folder + "/solution.py"]
                assert archive.read(names[i + 1]).decode() == question["starter"]
            offline = archive.read("index.html")
    finally:
        result.delete()
    page.locator('#practice-results a[href*="page=2"]').first.press("Enter")
    assert parse_qs(urlsplit(page.url).query) == {"language": ["python"], "page": ["2"]}
    expect(rows).to_have_count(12)
    with TemporaryDirectory() as root:
        index = Path(root) / "index.html"
        index.write_bytes(offline)
        network = []
        page.context.set_offline(True)
        page.on(
            "request",
            lambda r: network.append(r.url) if r.url.startswith(("http:", "https:")) else None,
        )
        page.goto(index.as_uri())
        expect(page.locator("html")).to_have_attribute(
            "lang", "zh-hans" if locale == "zh-CN" else "en"
        )
        expect(page.locator("article")).to_have_count(2)
        batch = page.locator(".batch-command")
        batch.locator("summary").press("Enter")
        command = batch.locator("pre")
        expect(command).to_be_visible()
        expect(command).to_contain_text("./var/exercises/" + choices[0] + "-v")
        expect(command).to_contain_text("./var/exercises/" + choices[-1] + "-v")
        assert command.inner_text().count("./var/exercises/") == 2
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        batch.screenshot(path=artifacts / f"batch-{locale}-{width}.png")
        page.locator("nav a").last.press("Enter")
        item = page.locator("article").last
        assert urlsplit(page.url).fragment == item.get_attribute("id")
        expect(item.locator(".example").first).to_be_visible()
        item.locator("summary").first.press("Enter")
        expect(item.locator("details p").first).to_be_visible()
        item.locator(".local-command summary").press("Enter")
        expect(item.locator(".local-command pre")).to_contain_text("scripts/practice.py test ")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        item.locator("a").last.press("Enter")
        assert urlsplit(page.url).fragment == "top"
        page.screenshot(path=artifacts / f"offline-exercises-{locale}-{width}.png")
        assert not network


def main():
    base = os.environ["BROWSER_URL"].rstrip("/")
    artifacts = Path(os.environ["BROWSER_ARTIFACTS"])
    args = launch_arguments(base, os.environ.get("BROWSER_TEST_SPKI", ""))
    with sync_playwright() as pw:
        with launch_chromium(pw, args=args) as browser:
            for locale, width, script in (
                ("zh-CN", 1366, True),
                ("en-US", 320, True),
                ("zh-CN", 320, False),
                ("en-US", 1366, False),
            ):
                with browser.new_page(
                    locale=locale,
                    viewport={"width": width, "height": 820},
                    java_script_enabled=script,
                ) as page:
                    check_page(page, base, locale, width, script, artifacts)
    print(
        "Selected exercises downloaded and read offline in both languages, with and without JavaScript."
    )


if __name__ == "__main__":
    main()
