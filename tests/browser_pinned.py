"""Read the active pinned exercise through the same controls as a learner."""

from playwright.sync_api import expect


def check_pinned_statement(page, evaluator, *, english=False):
    area = page.locator(".pinned-statement")
    expect(area.locator(".pinned-format .badge")).to_contain_text("Python")
    expect(
        area.get_by_role("heading", name="Practice goals" if english else "练习目标", exact=True)
    ).to_be_visible()
    expect(area.locator('.prerequisite-list a[href="/learn/sequences/"]')).to_be_visible()
    details = area.locator("details")
    toggle = details.locator("summary")
    expect(toggle).to_have_text("Runtime requirements" if english else "运行条件")
    expect(details.locator("code")).to_be_hidden()
    toggle.press("Enter")
    expect(details.locator("code")).to_have_text(evaluator)
    expect(details.locator("code")).to_be_visible()
    expect(details.locator("p")).to_be_visible()
    assert page.locator("body").evaluate("e => e.scrollWidth <= innerWidth")
    toggle.press("Space")
    expect(details.locator("code")).to_be_hidden()
