"""Follow a shared prerequisite and distinguish sample runs from a current-version pass."""

from playwright.sync_api import expect

GOAL = "scaled-dot-product-attention"
URL = f"/concept-map/?goal={GOAL}"


def check_offline(browser, directory, language, artifacts):
    url = (directory / f"map-{language}.html").resolve(strict=True).as_uri()
    for width in (320, 1366):
        requests = []
        errors = []
        with browser.new_page(offline=True, viewport={"width": width, "height": 850}) as tab:
            tab.on("request", lambda req, seen=requests: seen.append(req.url))
            tab.on("pageerror", lambda exc, seen=errors: seen.append(type(exc).__name__))
            tab.goto(url)
            expect(tab.locator("html")).to_have_attribute("lang", language)
            expect(tab.locator("[data-route]:visible")).to_have_count(1)
            chart = tab.locator("[data-route]:visible")
            panel = tab.locator("[data-about]:visible")
            expect(chart).to_have_attribute("data-route", GOAL)
            expect(chart.locator(".map-lines path")).to_have_count(8)
            chart.locator("[data-key=softmax]").press("Enter")
            expect(panel).to_have_attribute("data-about", "softmax")
            expect(chart.locator("[aria-current]")).to_have_attribute("data-key", "softmax")
            expect(chart.locator(".map-lines [data-highlight]")).to_have_count(4)
            panel.locator("details summary").first.press("Enter")
            expect(panel.locator("details[open] p").first).to_be_visible()
            panel.locator("[data-back]").press("Enter")
            expect(chart).to_be_in_viewport()
            expect(panel).to_have_attribute("data-about", "softmax")
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
            tab.locator(".map-columns").screenshot(
                path=artifacts / f"offline-map-{language}-{width}.png"
            )
            tab.locator("#map-goal").select_option("resource-lifecycle")
            tab.locator(".map-picker button").press("Enter")
            expect(panel).to_have_attribute("data-about", "resource-lifecycle")
            task = panel.locator('[data-exercise="note-service"]')
            task.locator("summary").press("Enter")
            expect(task.locator("p").first).to_contain_text("NoteService")
            tab.go_back()
            expect(panel).to_have_attribute("data-about", "softmax")
            assert not errors and requests == [url], (errors, len(requests))
    with browser.new_page(offline=True, java_script_enabled=False) as tab:
        tab.goto(url)
        tab.locator('nav a[href="#route-vectors"]').press("Enter")
        expect(tab.locator("#route-vectors")).to_be_in_viewport()
        tab.locator("#route-vectors [data-key=vectors]").press("Enter")
        expect(tab.locator("#about-vectors")).to_be_in_viewport()
        expect(tab.locator("#route-vectors .map-parents").first).to_be_visible()


def check_discovery(browser, page, base, language, width, artifacts):
    english = language == "en"
    title = "Scaled dot-product attention" if english else "缩放点积注意力"
    # The guest discovery context has scripts disabled.
    page.goto(base + "/learn/")
    page.locator(".open-map").press("Enter")
    page.locator("#map-goal").select_option(GOAL)
    page.locator(".map-picker button").press("Enter")
    expect(page).to_have_url(base + URL)
    expect(page.locator("#map-focus-title")).to_have_text(title)
    expect(page.locator("[data-map-plan]")).to_have_count(0)
    expect(page.locator(".map-parents")).to_have_count(6)
    expect(page.locator(".map-parents").first).to_be_visible()
    expect(page.locator("[data-key=vectors]")).to_have_count(1)
    page.locator("[data-key=softmax]").press("Enter")
    expect(page.locator("#map-focus")).to_have_attribute("data-focus", "softmax")
    expect(
        page.locator('[data-map-links="recommended"] a[href="?goal=normalization"]')
    ).to_be_visible()
    expect(page.locator("[data-key=normalization]")).to_have_count(0)
    page.locator('[data-map-links="required"] a').press("Enter")
    expect(page.locator("#map-focus-title")).to_have_text(
        "Vectors and the dot product" if english else "向量与点积"
    )
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator('.map-jump a[href="/learn/vectors/"]').press("Enter")
    page.locator(".open-map").press("Enter")
    expect(page.locator("#map-goal")).to_have_value("vectors")

    with browser.new_page(locale=language, viewport={"width": width, "height": 880}) as tab:
        errors = []
        tab.on("pageerror", lambda exc: errors.append(type(exc).__name__))
        tab.goto(base + URL)
        expect(tab.locator("#map-focus-title")).to_have_text(title)
        expect(tab.locator(".map-lines path")).to_have_count(8)
        expect(tab.locator("[data-key]")).to_have_count(7)
        assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
        # Two direct edges skip a level. They must use different sides of the diagram.
        assert tab.locator("svg.map-lines").evaluate("""svg => {
            const jumps = [...svg.querySelectorAll("path")].filter(p => p.getBBox().height > 60);
            return jumps.length === 2 &&
                jumps.some(p => p.getBBox().x < 10) &&
                jumps.some(p => p.getBBox().x + p.getBBox().width > svg.clientWidth - 10);
        }""")
        if width == 320:
            tab.set_viewport_size({"width": 240, "height": 700})
            expect(tab.locator(".map-lines path")).to_have_count(0)
            expect(tab.locator(".map-parents").first).to_be_visible()
            tab.set_viewport_size({"width": width, "height": 880})
            expect(tab.locator(".map-lines path")).to_have_count(8)
        expect(tab.locator(".map-score").first).not_to_contain_text("/")
        softmax = tab.locator("[data-key=softmax]")
        softmax.focus()
        expect(tab.locator(".map-lines path[data-highlight]")).to_have_count(4)
        expect(tab.locator("[data-key=matrices][data-highlight]")).to_have_count(0)
        softmax.press("Enter")
        expect(tab.locator("[data-key=softmax]")).to_have_attribute("aria-current", "true")
        expect(tab.locator(".map-lines path[data-highlight]")).to_have_count(4)
        tab.locator(".map-columns").screenshot(path=artifacts / f"map-{language}-{width}.png")
        tab.locator('[data-map-links="required-by"] a[href*="focus=scaled-"]').press("Enter")
        expect(tab.locator("#map-focus-title")).to_have_text(title)
        task = "/problems/numpy-scaled-dot-product-attention/"
        tab.locator(f'[data-map-practice] a[href="{task}"]').press("Enter")
        expect(tab).to_have_url(base + task)
        with tab.expect_popup() as popup:
            tab.locator(f'.concept-map-links a[href="{URL}"]').press("Enter")
        expect(popup.value.locator("#map-focus-title")).to_have_text(title)
        assert popup.value.evaluate("window.opener === null")
        popup.value.close()
        assert not errors, errors
    return True


def check_passes(page, base, *, passed, artifacts=None):
    tab = page.context.new_page()
    try:
        response = tab.goto(base + URL)
        assert "no-store" in response.headers["cache-control"]
        expect(tab.locator(f'[data-key="{GOAL}"] .map-score')).to_contain_text(f"{int(passed)} / 1")
        if passed:
            expect(tab.locator("[data-map-practice]")).to_contain_text("已通过")
            tab.locator("[data-map]").scroll_into_view_if_needed()
            tab.locator(".map-columns").screenshot(path=artifacts / "concept-pass-zh.png")
            tab.locator("[data-map-plan]").press("Enter")
            expect(tab.locator(f'[name="targets"][value="{GOAL}"]')).to_be_checked()
            expect(tab.locator('[name="targets"]:checked')).to_have_count(1)
    finally:
        tab.close()
