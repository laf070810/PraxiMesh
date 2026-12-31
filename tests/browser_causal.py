"""Compare visible-prefix and full attention in the same three-row example."""

from playwright.sync_api import expect


def exercise_causal_mask(page, artifacts, name):
    lab = page.locator(".causal-lab")
    expect(lab).to_be_visible()
    en = page.locator("html").get_attribute("lang") == "en"
    expect(lab.locator("h2")).to_have_text(
        "Can the last token change the past?" if en else "最后一个词能改变前面吗？"
    )
    output = lab.locator("[data-result]")
    cells = lab.locator("[data-weight]")
    slider = lab.get_by_role("slider")
    mask = lab.get_by_role("checkbox")
    expect(cells).to_have_text(["1", "—", "—", "1/2", "1/2", "—", "1/3", "1/3", "1/3"])
    expect(output).to_have_text(["2", "4", "36"])
    slider.press("Home")
    expect(output).to_have_text(["2", "4", "0"])
    slider.press("ArrowRight")
    expect(output).to_have_text(["2", "4", "1"])
    lab.locator('[data-set="-8"]').press("Enter")
    expect(lab.locator("[data-sum]")).to_have_text("(2 + 6) / 2 = 4")
    lab.screenshot(path=artifacts / f"mask-{name}.png")
    mask.press("Space")
    expect(mask).to_be_focused()
    expect(cells).to_have_text(["1/3"] * 9)
    expect(output).to_have_text(["0", "0", "0"])
    expect(lab.locator("[data-sum]")).to_have_text("(2 + 6 + (−8)) / 3 = 0")
    expect(lab.locator("[data-exposed]")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    lab.locator('[data-set="100"]').click()
    expect(output).to_have_text(["36", "36", "36"])
    mask.check()
    expect(output).to_have_text(["2", "4", "36"])
