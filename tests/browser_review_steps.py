"""Follow one real numerical submission before and after passing the same revision."""

from urllib.parse import urlsplit

from playwright.sync_api import expect


def check_warmup(page, base, wrong_url, artifacts):
    diagnosis = page.locator('.workspace-links a[href^="/coaching/diagnosis/"]')
    expected = "行数对了。每行应有 1 个元素，实际有 2 个。"
    expect(page.locator(".result-panel .matrix-hint")).to_contain_text(expected)
    diagnosis.press("Enter")
    recommendations = page.locator("[data-review-steps]")
    expect(recommendations.locator(".metric-list dd")).to_have_text(["2 × 1", "2 × 2"])
    expect(recommendations.locator(".matrix-hint")).to_contain_text(expected)
    expect(recommendations.locator("[data-review-comparison]")).to_have_count(0)
    hint = recommendations.locator(".review-hint")
    expect(hint.locator("p")).to_be_hidden()
    hint.locator("summary").press("Enter")
    expect(hint.locator("p")).to_be_visible()
    page.screenshot(path=artifacts / "review-attention-zh.png", full_page=True)
    url = page.url
    link = '[data-review-warmup] a[href="/problems/matrix-product/"]'
    page.locator(link).press("Enter")
    expect(page.locator("#source")).to_be_attached()
    page.goto(url)
    page.locator("[data-review-tutorial] a").press("Enter")
    expect(page).to_have_url(base + "/learn/tutorial-attention-shapes/?experiment=1")
    expect(page.locator(".attention-lab")).to_be_visible()
    with page.context.browser.new_context(
        java_script_enabled=False,
        storage_state=page.context.storage_state(),
        viewport={"width": 320, "height": 760},
    ) as plain:
        plain.add_cookies([{"name": "django_language", "value": "en", "url": base}])
        tab = plain.new_page()
        tab.goto(url)
        expect(tab.locator(link)).to_contain_text("Multiply matrices")
        expect(tab.locator(".review-samples")).to_contain_text("Expected shape")
        expect(tab.locator(".matrix-hint")).to_contain_text("The row count matches")
        assert tab.evaluate("""() => {
            const left = selector => document.querySelector(selector).getBoundingClientRect().left;
            return document.documentElement.scrollWidth <= innerWidth &&
              ['.review-samples', '.review-return', '.review-options', '.review-hint'].every(
                selector => Math.abs(left(selector) - left('main h1')) < 1
              );
        }""")
        tab.screenshot(path=artifacts / "review-attention-en-320.png", full_page=True)
        tab.locator(link).press("Enter")
        expect(tab).to_have_url(base + "/problems/matrix-product/")
        tab.goto(base + "/learning/")
        tab.locator(".review-result-link").press("Enter")
        expect(tab).to_have_url(url)
        tab.goto(base + "/learning/progress/scaled-dot-product-attention/")
        tab.locator('.record-links a[href^="/coaching/diagnosis/"]').press("Enter")
        expect(tab).to_have_url(url)
    page.goto(wrong_url)


def check_comparison(page, base, wrong_url, path, wrong_source, answer, artifacts):
    passed = page.url
    page.goto(wrong_url)
    page.locator('.workspace-links a[href^="/coaching/diagnosis/"]').press("Enter")
    url = page.url
    expect(page.locator("[data-review-warmup]")).to_have_count(0)
    compare = page.locator("[data-review-comparison] a")
    wrong_id = wrong_url.rstrip("/").rsplit("/", 1)[1]
    expect(compare).to_have_attribute("href", urlsplit(passed).path + f"diff/{wrong_id}/")
    page.screenshot(path=artifacts / "review-compare-zh.png", full_page=True)
    compare.press("Enter")
    expect(page.locator(".code-diff")).to_be_visible()
    page.goto(url)
    page.locator(f'.review-return a[href="{urlsplit(wrong_url).path}edit/"]').press("Enter")
    expect(page.locator("#source")).to_have_value(wrong_source)
    page.goto(url)
    page.locator(f'.review-return a[href="{path}"]').press("Enter")
    expect(page.locator("#source")).to_have_value(answer)
    page.goto(passed)
