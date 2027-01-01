"""Take and search notes without replacing an in-progress exercise."""

from playwright.sync_api import expect


def check_notebook(page, base, artifacts, fill, code):
    def open_tab(selector):
        with page.context.expect_page() as opened:
            page.locator(selector).press("Enter")
        return opened.value

    def fits(tab):
        assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert tab.locator(".note-search").evaluate(
            """form => [...form.querySelectorAll('button, input[type=search], select')].every(
                field => field.scrollWidth <= field.clientWidth + 1)"""
        )

    fill(page, code)
    editor = page.locator(".cm-content[contenteditable]")
    editor.press("ControlOrMeta+Home")
    page.keyboard.insert_text("# unsaved\n")
    draft = "# unsaved\n" + code
    expect(page.locator("#source")).to_have_value(draft)
    tab = open_tab('a[href^="/learning/notes/new/?version="]')
    expect(tab.locator("#id_version option:checked")).to_contain_text("只累加正数")
    tab.locator("#id_title").fill("为什么要跳过负数")
    tab.locator("#id_body").fill("试一下边界值。CompareZero 之后再相加。")
    tab.locator("main form button").click()
    expect(tab.locator(".note-body")).to_contain_text("CompareZero")
    tab.close()

    tab = open_tab('a[href="/learning/notes/problem/sum-positive/"]')
    expect(tab.locator("h1")).to_have_text("本题笔记")
    expect(tab.locator(".note-snippet")).to_have_count(0)
    search = tab.get_by_role("searchbox")
    search.fill("comparezero")
    search.press("Enter")
    expect(tab.locator(".note-snippet mark")).to_have_text("CompareZero")
    expect(tab).to_have_url(base + "/learning/notes/problem/sum-positive/")
    fits(tab)
    tab.locator(".section.compact").screenshot(path=artifacts / "exercise-notes-zh.png")
    tab.locator(".notebook-entry h2 a").press("Enter")
    expect(tab.locator(".note-body")).to_contain_text("边界值")
    tab.close()
    expect(page.locator("#source")).to_have_value(draft)
    editor.press("ControlOrMeta+z")
    expect(page.locator("#source")).to_have_value(code)

    with page.context.browser.new_context(
        storage_state=page.context.storage_state(),
        viewport={"width": 320, "height": 820},
        java_script_enabled=False,
    ) as plain:
        plain.add_cookies([{"name": "django_language", "value": "en", "url": base}])
        tab = plain.new_page()
        tab.goto(base + "/learn/tutorial-functions/")
        tab.locator('a[href="/learning/notes/node/tutorial-functions/"]').press("Enter")
        expect(tab.locator(".notebook-entry")).to_have_count(0)
        tab.locator(".note-summary a").press("Enter")
        expect(tab.locator("#id_node option:checked")).to_contain_text("function contract")
        tab.locator("#id_title").fill("First examples")
        tab.locator("#id_body").fill("CompareZero — check the empty list.")
        tab.locator("main form button").press("Enter")
        expect(tab.locator(".note-body")).to_contain_text("empty list")
        tab.goto(base + "/learning/notes/")
        tab.locator("select[name=kind]").select_option("node")
        tab.get_by_role("searchbox").fill("CompareZero")
        tab.locator("#note-search button").press("Enter")
        expect(tab).to_have_url(base + "/learning/notes/")
        expect(tab.locator(".notebook-entry h2")).to_have_text("First examples")
        expect(tab.locator(".note-snippet mark")).to_have_text("CompareZero")
        fits(tab)
        tab.locator(".section.compact").screenshot(path=artifacts / "notebook-en-320.png")
        tab.locator("#note-search a").press("Enter")
        expect(tab.locator(".notebook-entry")).to_have_count(2)
