"""Use two signed-in pages and the real editor endpoints on an isolated site."""

from playwright.sync_api import expect


def check_conflicts(context, base, artifacts, fill, *, judging):
    url = base + "/problems/sum-positive/"
    local = "def solve(values):\n    return 0\n"
    remote = "# </code><script>throw Error()</script> 🧮\n"
    newer = "# newer draft\n"
    merged = newer + local

    def post(page, button, status, action="draft"):
        with page.expect_response(
            lambda r: r.request.method == "POST" and r.url == url + action + "/"
        ) as reply:
            button.click()
        assert reply.value.status == status, (action, reply.value.status)

    with (
        context.new_page() as desktop,
        context.browser.new_context(
            storage_state=context.storage_state(), viewport={"width": 320, "height": 640}
        ) as phone,
    ):
        desktop.goto(url)
        saved = desktop.locator('[data-action="draft"]')
        phone.add_cookies([{"name": "django_language", "value": "en", "url": base}])
        page = phone.new_page()
        page.goto(url)
        expect(page.locator('input[name="draft_revision"]')).to_have_count(1)
        fill(page, local)
        editor = page.locator(".cm-content")
        original = editor.element_handle()
        fill(desktop, remote)
        post(desktop, saved, 200)
        conflict = page.locator("#draft-conflict")
        summary = conflict.locator("summary")
        replace = conflict.get_by_role("button", name="Replace saved draft with my edits")
        post(page, page.locator('[data-action="draft"]'), 409)
        expect(summary).to_be_focused()
        expect(conflict).to_contain_text("Your draft changed elsewhere")
        if judging:
            for mode in ("run", "submit"):
                post(page, page.locator(f'button[name="mode"][value="{mode}"]'), 409, "submit")
                expect(summary).to_be_focused()
        summary.press("Enter")
        expect(conflict.locator("script")).to_have_count(0)
        assert conflict.locator("code").text_content() == remote
        expect(page.locator("#source")).to_have_value(local)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        replace.focus()
        expect(replace).to_be_in_viewport()
        page.screenshot(path=str(artifacts / "draft-conflict-en-320.png"))

        # The replacement confirmation must refer to the copy just shown.
        fill(desktop, newer)
        post(desktop, saved, 200)
        post(page, replace, 409)
        expect(summary).to_be_focused()
        expect(replace).to_be_hidden()
        summary.press("Enter")
        assert conflict.locator("code").text_content() == newer
        assert editor.evaluate("(el, old) => el === old", original)
        editor.press("Control+Home")
        page.keyboard.insert_text(newer)
        expect(page.locator("#source")).to_have_value(merged)
        editor.press("Control+z")
        expect(page.locator("#source")).to_have_value(local)
        editor.press("Control+y")
        post(page, replace, 200)
        expect(conflict).to_be_hidden()
        expect(page.locator("#editor-status")).to_have_text("Draft saved privately")
        page.reload()
        expect(page.locator("#source")).to_have_value(merged)

        # Hold the real save response until more input has arrived.
        def keep_typing(route):
            response = route.fetch()
            editor.press("Control+End")
            page.keyboard.insert_text(newer)
            route.fulfill(response=response)

        fill(page, local)
        page.route(url + "draft/", keep_typing, times=1)
        with page.expect_response(url + "draft/") as delayed:
            editor.press("Control+s")
        assert delayed.value.status == 200
        button = page.locator('[data-action="draft"]')
        expect(button).to_be_enabled()
        expect(page.locator("#source")).to_have_value(local + newer)
        post(page, button, 200)
        expect(page.locator("#editor-status")).to_have_text("Draft saved privately")

        with context.browser.new_context(
            storage_state=context.storage_state(), java_script_enabled=False
        ) as native:
            tab = native.new_page()
            tab.goto(url)
            expect(tab.locator("#source")).to_have_value(local + newer)
            tab.locator("#source").fill(merged)
            fill(page, remote)
            post(page, button, 200)
            post(tab, tab.locator('[data-action="draft"]'), 409)
            expect(tab.locator("#source")).to_have_value(merged)
            panel = tab.locator("#draft-conflict")
            panel.get_by_text("对照已保存的草稿", exact=True).click()
            assert panel.locator("code").text_content() == remote
            tab.screenshot(path=str(artifacts / "draft-conflict-native-zh.png"))
            post(tab, panel.locator('[name="replace_draft"]'), 302)
            tab.wait_for_url(url)
            expect(tab.locator("#source")).to_have_value(merged)
            expect(tab.locator("#draft-conflict")).to_be_hidden()
    print("Draft conflicts passed in two tabs, during save and without JavaScript", flush=True)
