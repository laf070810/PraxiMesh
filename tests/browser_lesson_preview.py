"""Open the two locally generated lessons files with the browser network disabled."""

import os
import sys
from pathlib import Path

from browser_causal import exercise_causal_mask
from browser_concept_map import check_offline
from browser_fit import weighted_fit
from browser_notes import exercise_notes
from browser_paging import exercise_paging
from browser_pixels import exercise_pixels
from browser_rover import exercise_rover
from browser_runtime import launch_chromium
from browser_spectrum import exercise_spectrum
from browser_staging import exercise_staging
from playwright.sync_api import expect, sync_playwright


def check_page(page, file, language, width, artifacts):
    requests = []
    errors = []
    url = file.as_uri()
    page.on("request", lambda request: requests.append(request.url))
    page.on("pageerror", lambda error: errors.append(type(error).__name__))
    page.goto(url)
    expect(page.locator("html")).to_have_attribute("lang", language)
    expect(page.locator("article > section:visible")).to_have_count(13)
    expect(page.locator("nav a")).to_have_count(13)
    page.locator('a[href="#tutorial-edge-filter"]').press("Enter")
    exercise_pixels(page, artifacts, f"{language}-offline-{width}")
    page.locator('a[href="#tutorial-rover-horizon"]').press("Enter")
    exercise_rover(page, artifacts, f"{language}-offline-{width}")
    page.locator('a[href="#tutorial-frame-race"]').press("Enter")
    exercise_paging(page, artifacts, f"{language}-offline-{width}")
    page.locator('a[href="#tutorial-stale-edit"]').press("Enter")
    exercise_notes(page, artifacts, f"{language}-offline-{width}")
    page.locator('a[href="#tutorial-fit-weights"]').press("Enter")
    weighted_fit(page, artifacts, f"offline-{language}-{width}")
    page.locator('a[href="#tutorial-staging"]').press("Enter")
    exercise_staging(page, artifacts, f"{language}-offline-{width}")
    page.locator('a[href="#tutorial-causal-mask"]').press("Enter")
    exercise_causal_mask(page, artifacts, f"offline-{language}-{width}")
    page.locator('a[href="#tutorial-mass-window"]').press("Enter")
    exercise_spectrum(page, artifacts, f"offline-{language}-{width}")
    page.locator('a[href="#tutorial-first-backward-pass"]').press("Enter")
    assert page.url == url + "#tutorial-first-backward-pass"
    lab = page.locator(".backward-lab")
    expect(lab.locator("[data-loss]")).to_have_text("1 → 0.6953125")
    lab.locator('[data-batch="second"]').click()
    expect(lab.locator("[data-loss]")).to_have_text("1 → 2.25")
    for _ in range(3):
        lab.get_by_role("slider").press("ArrowLeft")
    expect(lab.locator("[data-loss]")).to_have_text("1 → 0.36")
    lab.locator("[data-reset]").click()
    page.locator(".gradient-lab [data-forward]").click()
    expect(page.locator(".gradient-lab [data-step]")).to_have_text("2")
    page.locator(".xor-grid button").nth(1).click()
    page.locator(".xor-lab input").check()
    expect(page.locator(".xor-lab [data-y]")).to_have_text(["0", "-1", "1", "0"])
    attention = page.locator(".attention-lab")
    before = attention.locator("[data-output]").inner_text()
    attention.get_by_role("slider").last.press("End")
    assert before != attention.locator("[data-output]").inner_text()
    page.locator('.route-lab [data-map="ties"]').click()
    page.locator(".route-grid button").nth(4).click()
    expect(page.locator(".route-lab [data-count]")).to_have_text("2")
    for summary in page.locator(".lesson-text summary").all():
        summary.click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors and requests == [url]
    page.locator('a[href="#top"]').last.press("Enter")
    page.screenshot(path=artifacts / f"offline-{language}-{width}.png")


def main(directory):
    artifacts = Path(os.environ["BROWSER_ARTIFACTS"])
    with sync_playwright() as playwright:
        browser = launch_chromium(playwright)
        try:
            for language in ("zh-hans", "en"):
                check_offline(browser, directory, language, artifacts)
                file = (directory / f"lessons-{language}.html").resolve(strict=True)
                for width in (320, 1366):
                    with browser.new_page(
                        offline=True, viewport={"width": width, "height": 900}
                    ) as page:
                        check_page(page, file, language, width, artifacts)
                with browser.new_page(offline=True, java_script_enabled=False) as plain:
                    plain.goto(file.as_uri())
                    expect(plain.locator("article > section:visible")).to_have_count(0)
                    article = plain.locator("#tutorial-first-backward-pass")
                    article.locator("summary").press("Enter")
                    expect(article.locator("p").last).to_be_visible()
                    expect(article.locator("details")).to_contain_text("0.25")
        finally:
            browser.close()
    print("Concept maps and thirteen interactive tutorials worked offline in both languages")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
