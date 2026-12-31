"""Check the plotted data and numbers against a closed form on every slider step."""

import math

from playwright.sync_api import expect


def weighted_fit(page, artifacts, tag):
    lab = page.locator(".fit-lab")
    expect(lab).to_be_visible()
    slider = lab.get_by_role("slider")
    double = lab.get_by_role("checkbox")
    curve = lab.locator(".fit-current")
    bars = lab.locator("[data-points] path")
    expect(bars).to_have_count(5)

    def check(t, scale):
        weight = 1 / t**2
        a = 2 / (2 + 3 * weight)
        b = 2 - a
        sd = scale * math.sqrt((4 + weight) / (20 + 30 * weight))
        chi = 18 * weight / (2 + 3 * weight) / scale**2
        expect(lab.locator("[data-weight]")).to_have_text(f"{weight:.3f}")
        expect(lab.locator("[data-intercept]")).to_have_text(f"{a:.3f}")
        expect(lab.locator("[data-slope]")).to_have_text(f"{b:.3f} ± {sd:.3f}")
        expect(lab.locator("[data-chi]")).to_have_text(f"{chi:.3f}")
        for key, y in (("y1", a), ("y2", a + 4 * b)):
            assert math.isclose(float(curve.get_attribute(key)), 201 - 14 * y)
        for i, bar in enumerate(bars.all()):
            pixel_height = bar.evaluate("el=>el.getBBox().height")
            assert pixel_height == 28 * scale * (1 if i < 4 else t)

    check(1, 1)
    slider.press("Home")
    for i in range(7):
        if i:
            slider.press("ArrowRight")
        ratio = 0.5 + i * 0.25
        check(ratio, 1)
        double.press("Space")
        check(ratio, 2)
        double.press("Space")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    for row in lab.locator("dl > div").all():
        assert row.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    lab.screenshot(path=artifacts / f"fit-{tag}.png")
    lab.locator("[data-reset]").press("Enter")
    check(1, 1)
    expect(double).not_to_be_checked()


def online_fit(browser, page, base, language, width, artifacts):
    url = base + "/learn/tutorial-fit-weights/?experiment=1"
    assert page.goto(url).status == 200
    expect(page.locator(".fit-lab")).to_be_hidden()
    expect(page.locator(".article-body")).to_contain_text("1.273")
    page.locator('a[href="/problems/weighted-line-fit/"]').first.press("Enter")
    link = page.locator('a[href="/learn/tutorial-fit-weights/?experiment=1"]')
    expect(link).to_have_attribute("target", "_blank")
    expect(link).to_have_attribute("rel", "noopener")
    with browser.new_page(locale=language, viewport={"width": width, "height": 900}) as tab:
        tab.goto(url)
        expect(tab.locator(".fit-lab h2")).to_have_text(
            "Which point pulls the line?" if language == "en" else "哪个点牵着直线走？"
        )
        weighted_fit(tab, artifacts, f"{language}-{width}")
    return True
