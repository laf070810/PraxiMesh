"""Check the lesson's arithmetic and geometry in a live tab or an offline file."""

from playwright.sync_api import expect


def exercise_pixels(page, artifacts, name):
    lab = page.locator(".pixels-lab")
    expect(lab).to_be_visible()
    english = name.startswith("en")
    expect(lab.locator("h2")).to_have_text(
        "Trace one pixel through the filter" if english else "自己算一格，再看整张图"
    )
    inputs = lab.locator("[data-image] button")
    outputs = lab.locator("[data-response] button")
    padding = lab.locator("select[data-padding]")
    stride = lab.locator("select[data-stride]")
    pattern = lab.locator("select[data-pattern]")
    modes = lab.locator("[data-view]")
    center = lab.locator("[data-center]")
    patch = lab.locator("[data-patch] span")
    calc = lab.locator("[data-calc]")
    expect(inputs).to_have_count(30)
    expect(outputs).to_have_text(["0", "0", "+6", "+6", "0", "0"] * 5)
    expect(patch).to_have_text(["2", "2", "8"] * 3)
    expect(calc).to_have_text(["8 − 2 = +6", "2 − 2 = 0", "6 + 0 = 6"])
    expect(inputs.nth(14)).to_have_class("center")
    expect(outputs.nth(14)).to_have_attribute("aria-pressed", "true")

    def check_controls():
        assert lab.evaluate("""lab => {
            const controls = [...lab.querySelectorAll("button, select")].filter(x=>!x.closest("[hidden]"));
            if (controls.length < 40) return false;
            const boxes = controls.map(x => x.getBoundingClientRect());
            return controls.every(x => x.scrollWidth <= x.clientWidth+1) &&
                boxes.every(b => b.x >= -1 && b.right <= innerWidth+1 && b.width >= 27 && b.height>=32) &&
                lab.scrollWidth <= lab.clientWidth+1;
        }""")

    check_controls()
    lab.screenshot(path=artifacts / f"pixels-{name}.png")

    # A changed center contributes to its neighbors but never to its own difference.
    inputs.first.focus()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    expect(inputs.nth(14)).to_be_focused()
    page.keyboard.press("Space")
    expect(inputs.nth(14)).to_have_text("8")
    expect(inputs.nth(14)).to_be_focused()
    expect(outputs.nth(13)).to_have_text("+6")
    expect(outputs.nth(14)).to_have_text("+6")
    expect(outputs.nth(15)).to_have_text("0")
    expect(lab.locator(".pixel-change")).to_have_count(2)
    expect(lab.locator("[data-summary]")).to_contain_text("2 in all" if english else "共 2 格")
    page.keyboard.press("Tab")
    expect(outputs.nth(14)).to_be_focused()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Enter")
    expect(lab.locator("[data-difference]")).to_have_text(
        "Previously 6, now 0." if english else "改动前为 6，现在为 0。"
    )
    expect(lab.locator("[data-undo]")).to_be_visible()
    check_controls()
    lab.screenshot(path=artifacts / f"pixel-change-{name}.png")
    page.keyboard.press("End")
    page.keyboard.press("Enter")
    expect(outputs.nth(17)).to_be_focused()
    expect(center).to_contain_text("column 5" if english else "第 5 列")
    padding.select_option("zero")
    expect(outputs.nth(17)).to_have_text("−8")
    expect(calc.first).to_have_text("0 − 8 = −8")
    expect(lab.locator("[data-border-note]")).to_be_visible()
    expect(lab.locator(".pixels-patch .outside")).to_have_count(3)

    stride.select_option("2")
    expect(outputs).to_have_count(9)
    expect(lab.locator(".pixel-change")).to_have_count(0)
    expect(lab.locator("[data-summary]")).to_contain_text("0 in all" if english else "共 0 格")
    expect(outputs.nth(5)).to_have_attribute("aria-pressed", "true")
    expect(center).to_contain_text("column 4" if english else "第 4 列")
    padding.select_option("edge")
    lab.locator("[data-undo]").press("Enter")
    expect(inputs.nth(14)).to_be_focused()
    expect(inputs.nth(14)).to_have_text("2")
    expect(lab.locator("[data-summary]")).to_be_hidden()
    expect(lab.locator("[data-difference]")).to_be_hidden()
    pattern.select_option("horizontal")
    modes.nth(1).press("Enter")
    expect(outputs).to_have_text(["0"] * 3 + ["+6"] * 3 + ["0"] * 3)
    expect(calc.nth(1)).to_have_text("8 − 2 = +6")

    stride.select_option("1")
    pattern.select_option("stairs")
    modes.last.press("Enter")
    outputs.nth(14).press("Space")
    expect(calc).to_have_text(["8 − 2 = +6", "2 − 8 = −6", "6 + 6 = 12"])
    expect(outputs.nth(14)).to_have_text("12")
    expect(lab.locator("[data-strength-key]")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")

    pattern.select_option("dot")
    stride.select_option("3")
    expect(outputs).to_have_text(["0"] * 4)
    lab.locator("[data-reset]").press("Enter")
    expect(outputs).to_have_text(["0", "0", "+6", "+6", "0", "0"] * 5)
    expect(outputs.nth(14)).to_have_attribute("aria-pressed", "true")
    expect(modes.first).to_have_attribute("aria-pressed", "true")
    expect(lab.locator("[data-border-note]")).to_be_hidden()
