"""Compare the published paging example in the site and offline reader."""

from playwright.sync_api import expect


def exercise_paging(page, output, name):
    lab = page.locator(".paging-lab")
    expect(lab).to_be_visible()
    frames = lab.locator("[data-frames]")
    trace = lab.locator(".paging-trace button")
    position = lab.locator("[data-step]")
    fifo = lab.locator('[data-policy="FIFO"]')
    lru = lab.locator('[data-policy="LRU"]')
    counts = lab.locator("[data-faults]")
    english = name.startswith("en")

    def fits():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert lab.evaluate(
            """el => [el, ...el.querySelectorAll(
              'button, td, th, .paging-queue, .paging-queue span'
            )].every(e=>e.scrollWidth <= e.clientWidth+1)"""
        )

    def queue(track, pages):
        expect(track.locator(".paging-queue span")).to_have_text(pages.split())

    expect(position).to_have_text("5 / 13")
    expect(frames).to_have_value("3")
    expect(lab.locator("[data-total=FIFO]")).to_have_text(["13", "12", "9", "10", "5"])
    expect(lab.locator("[data-total=LRU]")).to_have_text(["13", "12", "9", "8", "5"])
    queue(fifo, "1 2 3")
    queue(lru, "2 0 3")
    expect(fifo.locator("[data-event]")).to_have_text(
        "Fault · Evicted 0" if english else "缺页 · 换出页 0"
    )
    expect(lru.locator("[data-event]")).to_have_text(
        "Fault · Evicted 1" if english else "缺页 · 换出页 1"
    )
    fits()
    lab.screenshot(path=output / f"paging-{name}.png")
    lab.locator("[data-next]").press("Enter")
    expect(counts).to_have_text(["5", "4"])
    expect(lru.locator("[data-event]")).to_have_text("Hit" if english else "命中")
    trace.nth(7).press("Enter")
    queue(fifo, "0 1 4")
    frames.select_option("4")
    expect(position).to_have_text("8 / 13")
    queue(fifo, "1 2 3 4")
    queue(lru, "3 0 1 4")
    lab.locator("[data-end]").press("Enter")
    expect(counts).to_have_text(["10", "8"])
    lab.locator("[data-prev]").press("Enter")
    expect(position).to_have_text("12 / 13")
    lab.locator("[data-start]").click()
    expect(counts).to_have_text(["0", "0"])
    expect(lab.locator(".accessed")).to_have_count(0)
    frames.select_option("5")
    lab.locator("summary").press("Enter")
    field = lab.locator("#paging-input")
    field.fill("99， 41, 33 02 0 33 8")
    field.press("Enter")
    expect(position).to_have_text("0 / 7")
    expect(lab.locator("[data-next]")).to_be_focused()
    lab.locator("[data-end]").press("Enter")
    queue(fifo, "41 33 2 0 8")
    queue(lru, "41 2 0 33 8")
    fits()
    for invalid in ["", "0, ,3", "-1", "100", "00.1", "<b>", "1 " * 25]:
        field.fill(invalid)
        lab.locator("[data-use]").click()
        expect(field).to_have_attribute("aria-invalid", "true")
        expect(lab.locator("[role=alert]")).to_be_visible()
        expect(position).to_have_text("7 / 7")
        queue(lru, "41 2 0 33 8")
    field.fill("99 " * 24)
    lab.locator("[data-use]").click()
    expect(trace).to_have_count(24)
    expect(lab.locator("[role=alert]")).to_be_hidden()
    trace.last.press("Enter")
    expect(counts).to_have_text(["1", "1"])
    fits()
    lab.locator("[data-default]").click()
    expect(position).to_have_text("5 / 13")
    expect(frames).to_have_value("3")
    expect(trace.nth(4)).to_have_attribute("aria-current", "step")
    lab.locator("summary").press("Enter")
