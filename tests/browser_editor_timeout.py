"""Keep real requests in Chromium while withholding their confirmation from the editor."""

from browser_drafts import hold_response
from playwright.sync_api import expect


def stalled_run(page, url, job_id, artifacts):
    """The real replay returned 200, but the page is still reading the JSON body."""
    button = page.locator('button[name="mode"][value="run"]')
    field = page.locator("#source")
    text = field.input_value()
    key = page.locator('[name="submission_key"]')
    initial = key.input_value()
    code = page.locator(".cm-content")
    addition = "# editing during a retry"
    with hold_response(page, url, body=True):
        with page.expect_response(url) as response:
            button.click()
        assert response.value.status == 200 and response.value.json()["id"] == job_id
        expect(button).to_be_disabled()
        code.press("Control+End")
        page.keyboard.insert_text(addition)
        expect(field).to_have_value(text + addition)
        expect(page.locator("#editor-status")).to_contain_text("代码已有修改", timeout=20000)
        expect(button).to_be_enabled()
        page.screenshot(path=artifacts / "editor-run-timeout.png")
    # Releasing a late reply must neither navigate nor replace the editor state.
    expect(field).to_have_value(text + addition)
    expect(page.locator("#last-submission")).to_be_hidden()
    assert key.input_value() == initial
    code.press("Control+z")
    expect(field).to_have_value(text)
    print("Stalled Run kept its request key, later edits and undo history", flush=True)


def stalled_save(browser, state, base, fill, artifacts):
    """Check the form before any response arrives and after a later save wins."""
    address = base + "/problems/sum-positive/"
    endpoint = address + "draft/"
    with browser.new_context(storage_state=state, viewport={"width": 320, "height": 640}) as ctx:
        ctx.add_cookies([{"name": "django_language", "value": "en", "url": base}])
        page = ctx.new_page()
        page.clock.install()
        page.goto(address)
        save = page.locator('[data-action="draft"]')
        submit = page.locator('button[name="mode"][value="submit"]')
        available = submit.is_enabled()
        status = page.locator("#editor-status")
        revision = page.locator('[name="draft_revision"]')
        initial = revision.input_value()
        calls = []
        page.on("request", lambda r: calls.append(r.method) if r.url == endpoint else None)
        fill(page, "# first save")
        with hold_response(page, endpoint):
            with page.expect_response(endpoint) as reply:
                save.click()
            assert reply.value.status == 200
            page.clock.fast_forward(5000)
            expect(save).to_be_disabled()
            page.clock.fast_forward(11000)
            expect(save).to_be_enabled()
            expect(status).to_contain_text("Your save hasn't been confirmed")
            assert submit.is_enabled() == available
            assert revision.input_value() == initial and calls == ["POST"]
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=artifacts / "editor-save-timeout-en.png")
            # Confirm the same draft, then save a new one before releasing the first reply.
            save.click()
            expect(status).to_have_text("Draft saved privately")
            fill(page, "# newer save")
            with page.expect_response(endpoint) as newest:
                save.click()
            assert newest.value.status == 200
            latest = newest.value.json()["draft_revision"]
            assert latest != initial
            expect(revision).to_have_value(latest)
        expect(revision).to_have_value(latest)
        assert calls == ["POST"] * 3
        page.reload()
        expect(page.locator("#source")).to_have_value("# newer save")
    print("Stalled save recovered without an automatic request or stale overwrite", flush=True)
