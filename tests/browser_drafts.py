"""Exercise the real editor endpoints with delayed or lost acknowledgements."""

from contextlib import contextmanager

from browser_run_feedback import open_run_record
from playwright.sync_api import expect


@contextmanager
def hold_response(page, url, *, drop=False, body=False):
    """Keep the actual POST in Chromium, including its TLS checks and cookies."""
    page.evaluate(
        """({url, body}) => {
        const original = window.fetch;
        const gate = new Promise(resolve => { window.releaseReply = resolve; });
        window.fetch = async (input, init) => {
            if (init?.method !== "POST" || new URL(input, location.href).href !== url)
                return original(input, init);
            window.fetch = original;
            const response = await original(input, init);
            // Chromium can leave a small keep-alive body unread until the app
            // consumes it. Drain a copy before Playwright inspects the reply.
            await response.clone().text();
            if (body) {
                const parsed = await response.json();
                response.json = async () => {
                    await gate;
                    return parsed;
                };
                return response;
            }
            if (await gate) throw new TypeError("Test dropped the response");
            return response;
        };
    }""",
        {"url": url, "body": body},
    )
    try:
        yield
    finally:
        page.evaluate("drop => { window.releaseReply(drop); delete window.releaseReply; }", drop)


def retry_run(page, base, artifacts, *, check_timeout=False):
    """Drop a successful response before the editor sees it, then click Run again."""
    url = base + "/problems/sum-positive/submit/"
    run = page.locator('button[name="mode"][value="run"]')
    key = page.locator('[name="submission_key"]')
    initial = key.input_value()
    with hold_response(page, url, drop=True):
        with page.expect_response(url) as first:
            run.click()
        assert first.value.status == 202
        original = first.value.json()
    expect(page.locator("#editor-status")).to_contain_text("不会重复扣额度")
    expect(run).to_be_enabled()
    assert key.input_value() == initial
    page.screenshot(path=str(artifacts / "retry-run.png"))
    if check_timeout:
        from browser_editor_timeout import stalled_run

        stalled_run(page, url, original["id"], artifacts)
    with page.expect_response(url) as retry:
        run.click()
    assert retry.value.status == 200
    open_run_record(page)
    expect(page).to_have_url(base + original["url"])
    return initial, original["id"]


def submit_while_typing(page, base, artifacts):
    """Type during admission and follow the acknowledged job without losing the edit."""
    url = base + "/problems/sum-positive/submit/"
    source = page.locator("#source")
    original = source.input_value()
    key = page.locator('[name="submission_key"]')
    initial = key.input_value()
    budget = page.locator(".editor-budget")
    before = budget.locator("summary").text_content()
    code = page.locator(".cm-content")
    with hold_response(page, url):
        with page.expect_response(url) as result:
            page.locator('button[name="mode"][value="submit"]').click()
        assert result.value.status == 202
        job = result.value.json()
        code.press("Control+End")
        page.keyboard.insert_text("\n# still typing")
    expect(page.locator("#editor-status")).to_contain_text("刚才的修改尚未保存")
    assert initial != key.input_value() == job["next_submission_key"]
    assert before != job["editor_budget"]["summary"]
    expect(budget.locator("summary")).to_have_text(job["editor_budget"]["summary"])
    expect(budget.locator("[data-budget-details]")).to_have_text(job["editor_budget"]["details"])
    link = page.locator("#last-submission")
    expect(link).to_have_attribute("href", job["url"])
    expect(link).to_have_attribute("rel", "noopener")
    link.focus()
    with page.expect_popup() as popup:
        page.keyboard.press("Enter")
    with popup.value as result_page:
        expect(result_page).to_have_url(base + job["url"])
        expect(result_page.get_by_role("heading", name="答案有误", exact=True)).to_be_visible(
            timeout=180000
        )
        assert result_page.evaluate("window.opener === null")
    expect(source).to_have_value(original + "\n# still typing")
    page.screenshot(path=str(artifacts / "submitted-while-typing.png"))
    code.press("Control+z")
    expect(source).to_have_value(original)
    code.press("Control+s")
    expect(page.locator("#editor-status")).to_have_text("草稿已私密保存")
    page.goto(base + job["url"])
    return initial, job["id"]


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
        fill(page, local)
        with hold_response(page, url + "draft/"):
            with page.expect_response(url + "draft/") as delayed:
                editor.press("Control+s")
            assert delayed.value.status == 200
            editor.press("Control+End")
            page.keyboard.insert_text(newer)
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
