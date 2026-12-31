"""Follow a private plan on the same account as the real NumPy submissions."""

from urllib.parse import urlsplit

from playwright.sync_api import expect


def summary(page, count, total):
    panel = page.locator("[data-plan-progress]")
    bar = panel.locator("progress")
    expect(bar).to_have_attribute("max", str(total))
    expect(bar).to_have_attribute("value", str(count))
    return panel.locator("[data-plan-next]")


def check_titles(page):
    for heading in page.locator("[data-plan-task] h3").all():
        title = heading.locator("span[lang]")
        difference = title.bounding_box()["x"] - heading.bounding_box()["x"]
        assert abs(difference) < 2, (title.inner_text(), difference)


def exercise_plan(page, base, path, artifacts):
    page.goto(base + "/coaching/goals/")
    query = page.get_by_role("searchbox")
    expect(query).to_be_visible()
    choices = page.locator('[name="targets"]')
    for index in range(8):
        choices.nth(index).check()
    expect(choices.nth(8)).to_be_disabled()
    expect(page.locator("[data-limit-reached]")).to_be_visible()
    for index in range(8):
        choices.nth(index).uncheck()
    expect(choices.nth(8)).to_be_enabled()
    goal = page.locator('[name="targets"][value="scaled-dot-product-attention"]')
    query.fill("缩放点积")
    expect(goal).to_be_visible()
    query.fill("Scaled Attention")
    query.press("Enter")
    expect(page).to_have_url(base + "/coaching/goals/")
    goal.press("Space")
    query.fill("no-such-topic")
    expect(page.locator("[data-matches]")).to_have_text("0")
    expect(page.locator("[data-selected]")).to_have_text("1")
    expect(goal).to_be_checked()
    expect(page.locator('[name="targets"]:visible')).to_have_count(1)
    page.locator('main button[type="submit"]').click()
    tasks = page.locator("[data-plan-task]")
    expect(tasks.first).to_be_visible()
    plan = page.url
    total = tasks.count()
    assert 1 < total <= 24
    first = summary(page, 0, total).get_attribute("href")
    assert first != path
    target = page.locator(f'[data-plan-task]:has(a[href="{path}"])')
    expect(target).to_have_count(1)
    version = target.get_attribute("data-plan-task")
    tasks.first.locator('button[formaction$="/skip/"]').press("Enter")
    expect(tasks.first.locator("button:not([formaction])")).to_be_visible()
    assert summary(page, 0, total).get_attribute("href") != first
    tasks.first.locator('button[type="submit"]').press("Enter")
    expect(summary(page, 0, total)).to_have_attribute("href", first)
    check_titles(page)
    page.screenshot(path=artifacts / "plan-zh.png", full_page=True)
    target.locator('a[href*="/tasks/"]').press("Enter")
    expect(page.locator(".pinned-statement .example")).to_have_count(2)
    expect(page.locator(".prerequisite-list")).to_be_visible()
    page.locator(f'main a[href="{path}"]').press("Enter")
    expect(page.locator("#source")).to_be_attached()
    return {"url": plan, "version": version, "total": total, "first": first}


def plan_result(page, base, plan, *, passed, artifacts):
    current = page.url
    total = plan["total"]
    expected = int(passed)
    expect(summary(page, expected, total)).to_have_attribute("href", plan["first"])
    panel = page.locator("[data-plan-progress]")
    panel.locator('a[href^="/coaching/plans/"]').press("Enter")
    expect(page).to_have_url(plan["url"])
    row = page.locator(f'[data-plan-task="{plan["version"]}"]')
    job_id = current.rstrip("/").rsplit("/", 1)[1]
    link = urlsplit(current).path if passed else f"/coaching/diagnosis/{job_id}/"
    expect(row.locator(f'a[href="{link}"]')).to_be_visible()
    if passed:
        page.screenshot(path=artifacts / "plan-passed-zh.png", full_page=True)
        with page.context.browser.new_context(
            storage_state=page.context.storage_state(),
            java_script_enabled=False,
            viewport={"width": 320, "height": 780},
        ) as plain:
            plain.add_cookies([{"name": "django_language", "value": "en", "url": base}])
            tab = plain.new_page()
            tab.goto(base + "/coaching/goals/")
            expect(tab.locator("#goal-search")).to_be_hidden()
            expect(tab.locator('[name="targets"]').last).to_be_enabled()
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
            for path in ("/coaching/", "/me/", urlsplit(plan["url"]).path):
                tab.goto(base + path)
                expect(summary(tab, 1, total)).to_have_attribute("href", plan["first"])
                assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
            check_titles(tab)
            tab.locator("[data-plan-progress]").screenshot(path=artifacts / "plan-en-320.png")
            tab.locator("[data-plan-next]").press("Enter")
            expect(tab).to_have_url(base + plan["first"])
    page.goto(current)
