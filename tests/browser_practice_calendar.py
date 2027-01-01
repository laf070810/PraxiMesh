"""Trace one synthetic account's real NumPy failure, pass and private code diff."""

from urllib.parse import urlsplit

from browser_community import expect_login_redirect
from playwright.sync_api import expect


def check_calendar(page, visitor, base, wrong_url, artifacts):
    passed = urlsplit(page.url).path
    failed = urlsplit(wrong_url).path
    compare = failed + "diff/" + passed.rstrip("/").rsplit("/", 1)[1] + "/"
    expect_login_redirect(visitor, base, base + "/learning/activity/")
    for lang, width, title in [
        ("zh-hans", 1366, "练习日历"),
        ("en", 320, "Practice calendar"),
    ]:
        with page.context.browser.new_context(
            storage_state=page.context.storage_state(),
            viewport={"width": width, "height": 840},
            java_script_enabled=False,
        ) as context:
            context.add_cookies([{"name": "django_language", "value": lang, "url": base}])
            tab = context.new_page()
            tab.goto(base + "/me/")
            tab.locator('main a[href="/learning/activity/"]').press("Enter")
            expect(tab.locator("h1")).to_have_text(title)
            expect(tab.locator(".month-totals dd").nth(1)).to_have_text("2")
            expect(tab.locator(".month-totals dd").last).to_have_text("1 / 1")
            month = tab.locator('input[name="month"]').input_value()
            tab.locator(".month-controls a").first.press("Enter")
            expect(tab.locator(".month-totals dd").nth(1)).to_have_text("0")
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
            tab.locator('input[name="month"]').fill(month)
            tab.locator(".month-controls button").press("Enter")
            tab.locator("td a[aria-current]").press("Enter")
            expect(tab.locator(".activity-record h3 a").first).to_have_attribute("href", passed)
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert tab.locator("table").evaluate(
                "el => [...el.querySelectorAll('th, td')].every(c => c.scrollWidth <= c.clientWidth)"
            )
            tab.locator(".activity-layout").screenshot(path=artifacts / f"calendar-{lang}.png")
            tab.locator(".corrections-link").press("Enter")
            expect(tab.locator(".activity-record")).to_have_count(1)
            expect(tab.locator(f'.activity-actions a[href="{failed}"]')).to_be_visible()
            link = tab.locator(".activity-compare")
            expect(link).to_have_attribute("href", compare)
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
            link.press("Enter")
            expect(tab.locator(".code-diff")).to_be_visible()
