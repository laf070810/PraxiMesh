"""Private bookmarks share the Practice filters and leave the editor intact."""

from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect


def check_bookmarks(page, base, artifacts, fill, code):
    problem_url = base + "/problems/sum-positive/"
    endpoint = base + "/learning/bookmarks/sum-positive/"
    requests = []
    marker = "# only in this tab"

    def lose_response(route):
        assert route.request.method == "POST"
        requests.append(route.request.post_data_buffer)
        assert marker.encode() not in requests[-1]
        response = route.fetch()
        assert response.ok and response.json()["bookmarked"]
        route.abort()

    fill(page, code)
    editor = page.locator(".cm-content[contenteditable]")
    editor.press("ControlOrMeta+Home")
    page.keyboard.insert_text(marker + "\n")
    draft = marker + "\n" + code
    button = page.locator(".bookmark-control button")
    page.route(endpoint, lose_response)
    try:
        button.press("Enter")
        expect(page.locator(".bookmark-feedback")).to_contain_text("没有收到收藏确认")
        expect(button).to_have_text("收藏题目")
        expect(page.locator("#source")).to_have_value(draft)
        assert len(requests) == 1
    finally:
        page.unroute(endpoint, lose_response)

    button.press("Enter")
    expect(button).to_have_text("取消收藏")
    expect(page.locator(".bookmark-feedback")).to_be_hidden()
    expect(page).to_have_url(problem_url)
    expect(page.locator("#source")).to_have_value(draft)
    editor.press("ControlOrMeta+z")
    expect(page.locator("#source")).to_have_value(code)

    tab = page.context.new_page()
    try:
        tab.goto(base + "/learning/bookmarks/")
        tab.locator('a[href="/practice/?bookmarked=1&state=incomplete#practice-results"]').press(
            "Enter"
        )
        expect(tab.locator("select[name=state]")).to_have_value("incomplete")
        expect(tab.locator(".problem-row")).to_have_count(1)
        tab.goto(base + "/learning/bookmarks/")
        tab.locator('a[href="/practice/?bookmarked=1"]').press("Enter")
        expect(tab.locator("select[name=bookmarked]")).to_have_value("1")
        expect(tab.locator(".problem-row")).to_have_count(1)
        tab.locator(".filters input[name=q]").fill("正数")
        tab.locator(".filters select[name=language]").select_option("python")
        tab.locator(".filters button").press("Enter")
        expect(tab.locator(".problem-row")).to_have_count(1)
        tab.locator(".problem-list").screenshot(path=artifacts / "bookmarks-zh.png")
        tab.locator(".bookmark-control button").press("Enter")
        expect(tab.locator(".problem-list .empty")).to_be_visible()
        query = parse_qs(urlsplit(tab.url).query)
        assert query == {"bookmarked": ["1"], "q": ["正数"], "language": ["python"]}
        tab.get_by_role("link", name="取消收藏筛选").press("Enter")
        expect(tab.locator(".problem-row")).to_have_count(1)
        expect(tab.locator(".filters input[name=q]")).to_have_value("正数")
        url = tab.url
        catalog = tab.locator(".bookmark-control")
        catalog.locator("button").press("Enter")
        expect(catalog.locator(".bookmark-label")).to_have_text("取消收藏")
        expect(tab).to_have_url(url)
    finally:
        tab.close()

    with page.context.browser.new_context(
        storage_state=page.context.storage_state(),
        java_script_enabled=False,
        viewport={"width": 320, "height": 640},
    ) as plain:
        plain.add_cookies([{"name": "django_language", "value": "en", "url": base}])
        mobile = plain.new_page()
        mobile.goto(base + "/learning/bookmarks/")
        links = mobile.locator(".bookmark-links a")
        expect(links).to_have_count(3)
        boxes = links.evaluate_all(
            "links => links.map(link => link.getBoundingClientRect().toJSON())"
        )
        assert max(box["top"] for box in boxes) - min(box["top"] for box in boxes) < 2, boxes
        assert min(box["height"] for box in boxes) >= 44, boxes
        expect(mobile.locator("main article h2")).to_be_in_viewport(ratio=1)
        mobile.screenshot(path=artifacts / "my-bookmarks-en-320.png")
        mobile.get_by_role("link", name="Not yet passed").press("Enter")
        expect(mobile.locator("select[name=state]")).to_have_value("incomplete")
        expect(mobile.locator("select[name=bookmarked]")).to_have_value("1")
        entry = mobile.locator(".practice-entry")
        expect(entry).to_have_count(1)
        expect(entry.locator(".bookmark-label")).to_have_text("Remove bookmark")
        assert mobile.evaluate("document.documentElement.scrollWidth <= innerWidth")
        action = entry.locator("button")
        box = action.bounding_box()
        assert box["height"] >= 44 and box["width"] >= 44
        assert entry.evaluate(
            """row => row.querySelector('a').getBoundingClientRect().right <=
                 row.querySelector('button').getBoundingClientRect().left"""
        )
        mobile.locator(".problem-list").screenshot(path=artifacts / "bookmarks-en-320.png")
        action.press("Enter")
        expect(mobile.locator(".empty")).to_be_visible()
        mobile.goto(problem_url)
        native = mobile.locator("#source")
        native.fill(draft)
        with plain.expect_page() as created:
            mobile.locator(".bookmark-control button").press("Enter")
        private = created.value
        expect(private).to_have_url(base + "/learning/bookmarks/")
        expect(private.locator("main article")).to_have_count(1)
        expect(native).to_have_value(draft)

    # The original tab still has the same edit buffer and its own confirmed button.
    button.click()
    expect(button).to_have_text("收藏题目")
    expect(page.locator("#source")).to_have_value(code)
