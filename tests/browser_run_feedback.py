"""Read real public Run results in the problem editor and on the full page."""

import os
import re

from playwright.sync_api import expect


def open_run_record(page):
    """Continue a full-page journey on both current and archived releases."""
    feature = os.environ.get("BROWSER_INLINE_RUN")
    panel = page.locator("#run-feedback")
    if feature == "0" or (feature is None and not panel.count()):
        return
    expect(panel).to_have_attribute("data-outcome", re.compile("passed|failed"), timeout=180000)
    link = page.locator("#run-link")
    expect(link).to_have_attribute("rel", "noopener")
    page.goto(link.evaluate("a => a.href"))


def check_runs(browser, storage, base, fill, artifacts):
    address = base + "/problems/sum-positive/"
    post = address + "submit/"
    wrong = "def solve(values):\n    return sum(values)"
    answer = "def solve(values):\n    return sum(x for x in values if x > 0)"
    with browser.new_context(storage_state=storage, viewport={"width": 1366, "height": 768}) as ctx:
        page = ctx.new_page()
        calls = []
        page.on("request", lambda r: calls.append(r.method) if r.url == post else None)
        page.goto(address)
        code = page.locator(".cm-content[contenteditable]")
        panel = page.locator("#run-feedback")
        state = page.locator("#run-state")
        link = page.locator("#run-link")
        run = page.locator('button[name="mode"][value="run"]')
        fill(page, wrong)
        original = code.element_handle()
        code.press("Control+End")
        # Interrupt only the first read, leaving the real POST and worker untouched.
        page.route("**/run-feedback/", lambda route: route.abort(), times=1)
        with page.expect_response(post) as first:
            code.press("Control+Enter")
        assert first.value.status == 202
        receipt = first.value.json()
        expect(state).to_have_text("暂时无法读取结果")
        expect(code).to_be_focused()
        expect(link).to_have_attribute("href", receipt["url"])
        expect(page.locator('[name="submission_key"]')).to_have_value(
            receipt["next_submission_key"]
        )
        expect(page.locator(".editor-budget summary")).to_have_text(
            receipt["editor_budget"]["summary"]
        )
        with page.expect_request(base + receipt["run_feedback_url"]) as lookup:
            page.locator("#run-refresh").press("Enter")
        assert lookup.value.method == "GET"
        expect(state).to_have_text("答案有误", timeout=180000)
        expect(panel.locator(".run-failure code")).to_have_text("solve([-3, 2, 0, 5])")
        expect(panel.locator(".answer-values dd")).to_have_text(["7", "4"])
        assert page.url == address and calls == ["POST"]
        page.screenshot(path=artifacts / "run-difference-zh.png")
        code.press("Control+End")
        page.keyboard.insert_text("2")
        expect(page.locator("#run-modified")).to_be_visible()
        code.press("Control+z")
        expect(page.locator("#source")).to_have_value(wrong)
        expect(page.locator("#run-modified")).to_be_hidden()
        page.locator("#run-toggle").press("Enter")
        expect(page.locator("#run-details")).to_be_hidden()
        with page.expect_popup() as popup:
            link.click()
        expect(popup.value).to_have_url(base + receipt["url"])
        expect(popup.value.locator(".answer-values dd")).to_have_text(["7", "4"])
        popup.value.close()

        # Delay the actual last response until another Run has completed.
        page.evaluate("""() => {
            const original = window.fetch;
            const gate = new Promise(resolve => { window.releaseRead = resolve; });
            window.fetch = async (...args) => {
                const response = await original(...args);
                if (response.url.endsWith('/run-feedback/') &&
                    (await response.clone().json()).status === 'finished') {
                    window.fetch = original;
                    document.documentElement.dataset.heldRun = "yes";
                    await gate;
                }
                return response;
            };
        }""")
        run.click()
        expect(page.locator("html")).to_have_attribute("data-held-run", "yes", timeout=180000)
        fill(page, answer)
        expect(page.locator("#run-modified")).to_be_visible()
        with page.expect_response(post) as latest:
            code.press("Control+Enter")
        expect(state).to_have_text("通过", timeout=180000)
        page.evaluate("window.releaseRead()")
        expect(code).to_be_focused()
        assert code.evaluate("(el, old) => el === old", original)
        expect(link).to_have_attribute("href", latest.value.json()["url"])
        expect(page.locator("#run-details")).to_be_hidden()
        page.locator("#run-toggle").press("Enter")
        expect(panel.locator(".run-pass")).to_have_count(2)
        expect(panel.locator(".answer-values")).to_have_count(0)
        expect(page.locator("#source")).to_have_value(answer)
        assert calls == ["POST"] * 3
        page.screenshot(path=artifacts / "run-passed-zh.png")

        ctx.add_cookies([{"name": "django_language", "value": "en", "url": base}])
        page.set_viewport_size({"width": 320, "height": 640})
        page.goto(address)
        fill(page, wrong)
        page.locator('a[href="#editor-panel"]').first.click()
        run.click()
        expect(state).to_have_text("Wrong answer", timeout=180000)
        expect(panel.locator(".answer-values dt")).to_have_text(
            ["Expected value", "Returned value"]
        )
        expect(panel).to_be_in_viewport()
        expect(run).to_be_in_viewport()
        layout = panel.evaluate("""panel => {
            const top = id => panel.querySelector(id).getBoundingClientRect().top;
            const details = panel.querySelector('#run-details');
            return {
                headerOffset: Math.abs(top('#run-toggle') - top('#run-link')),
                contentHeight: details.scrollHeight,
                visibleHeight: details.clientHeight,
            };
        }""")
        assert layout["headerOffset"] < 4, layout
        assert layout["contentHeight"] == layout["visibleHeight"], layout
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=artifacts / "run-difference-en-320.png")
        fill(page, answer)
        page.locator('button[name="mode"][value="submit"]').click()
        expect(page.locator(".result-panel:not([data-poll-url]) h2")).to_have_text(
            "Accepted", timeout=180000
        )
        assert calls == ["POST"] * 5
    print("Verified inline Run, retry, late replies, mobile editing and formal Submit", flush=True)
