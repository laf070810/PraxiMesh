"""Keep guest edits through registration, sign-in, conflicting drafts and real grading."""

import json
import os
import secrets
import uuid
from pathlib import Path

from browser_community import delete_account, export_account, launch_arguments
from browser_drafts import hold_response
from browser_editor import fill
from browser_runtime import launch_chromium
from playwright.sync_api import expect, sync_playwright

PATH = "/problems/sum-positive/"
MARKER = "GUEST_UNSAVED"
FIRST = "# GUEST_UNSAVED 🧮 </code><script>window.leak=true</script>\n"
SOLUTION = "def solve(values):\n    return sum(x for x in values if x > 0)\n# GUEST_UNSAVED"


def check_unavailable_guest(browser, origin):
    """No login, draft, source transfer or navigation when checking a public problem."""
    url = origin + "/problems/cuda-vector-add/"
    check = url + "readiness/"
    with browser.new_page(locale="en-US", viewport={"width": 320, "height": 740}) as page:
        page.goto(url)
        fill(page, FIRST)
        button = page.get_by_role("button", name="Recheck status")
        message = page.locator("#judge-message")
        source = page.locator("#source")
        expect(button).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        requests = []
        page.on("request", lambda r: requests.append((r.method, r.url, r.post_data)))
        page.route(check, lambda route: route.abort(), times=1)
        button.press("Enter")
        expect(message).to_contain_text("Could not check evaluation status")
        expect(source).to_have_value(FIRST)
        # On narrow screens the secondary hint lives under Tools.
        tools = page.locator("#editor-compact-tools")
        tools.press("Enter")
        expect(page.locator("#judge-draft-hint")).to_be_visible()

        # A delayed response from another revision must not report readiness here.
        page.route(
            check,
            lambda route: route.fulfill(
                json={"version_id": -1, "available": True, "message": "wrong revision"}
            ),
            times=1,
        )
        button.press("Enter")
        expect(message).to_contain_text("This problem has changed")
        expect(page.locator("#judge-draft-hint")).to_be_hidden()
        page.route(check, lambda route: route.fulfill(status=404), times=1)
        with page.expect_response(check) as missing:
            button.press("Enter")
        assert missing.value.status == 404
        expect(message).to_contain_text("This problem has changed")
        with page.expect_response(check) as result:
            button.press("Enter")
        assert result.value.status == 200 and result.value.json()["available"] is False
        expect(message).to_have_text(result.value.json()["message"])
        expect(page.locator("#judge-draft-hint")).to_be_visible()
        tools.press("Enter")
        expect(message).to_be_visible()
        expect(page.locator("#editor-status")).to_have_text("Unsaved changes")
        expect(page.locator("#guest-draft")).to_be_hidden()
        expect(page.locator('button[name="mode"]')).to_have_count(0)
        expect(source).to_have_value(FIRST)
        expect(page).to_have_url(url)
        assert requests == [("GET", check, None)] * 4

    with browser.new_page(java_script_enabled=False, locale="zh-CN") as plain:
        plain.goto(url)
        plain.locator("#source").fill(FIRST)
        with plain.context.expect_page() as opened:
            plain.get_by_role("link", name="在新标签页查看评测状态").press("Enter")
        with opened.value as other:
            expect(other).to_have_url(url + "#editor-panel")
            expect(other.locator("#judge-message")).to_be_visible()
            assert MARKER not in other.locator("#source").input_value()
            assert other.evaluate("window.opener === null")
        expect(plain.locator("#source")).to_have_value(FIRST)


def check_guest(page, origin, text):
    requests = []

    def inspect(request):
        if MARKER in request.url or MARKER.encode() in (request.post_data_buffer or b""):
            requests.append(request.method)

    page.context.on("request", inspect)
    page.goto(origin + PATH)
    fill(page, text)
    if text == FIRST:
        page.locator(".editor-actions [data-editor-auth]").tap()
    else:
        page.locator(".cm-content").press("ControlOrMeta+s")
    expect(page.locator("#guest-draft")).to_be_visible()
    expect(page.locator("#guest-check")).to_be_enabled()
    assert not requests
    return requests


def confirm(page, username, text, requests):
    page.bring_to_front()
    check = page.locator("#guest-check")
    # A background tab may stay visible in headless Chromium.
    page.wait_for_function("!document.getElementById('guest-check').disabled")
    if check.is_visible():
        check.click()
    expect(page.locator("#guest-owner bdi")).to_have_text(username)
    expect(page.locator("#source")).to_have_value(text)
    assert page.evaluate("""() => {
        const box = document.querySelector("#guest-draft");
        return box.scrollWidth <= box.clientWidth && ![localStorage, sessionStorage]
          .some(store => JSON.stringify(store).includes("GUEST_UNSAVED"));
    }""")
    assert not requests


def check_registration(page, origin, account, folder):
    sent = check_guest(page, origin, FIRST)
    expect(page.locator("#guest-message")).to_contain_text("登录不会自动保存代码")
    page.screenshot(path=folder / "guest-register-390.png")
    with page.context.expect_page() as opened:
        page.locator("#guest-auth a").last.tap()
    with opened.value as signup:
        signup.locator("#id_username").fill(account["username"])
        assert signup.evaluate("window.opener === null")
        for field in ("#id_password1", "#id_password2"):
            signup.locator(field).fill(account["password"])
        signup.get_by_role("button", name="注册", exact=True).click()
        expect(signup.locator(".recovery-code")).to_be_visible()
        account["created"] = True
        expect(signup.locator(".auth-card")).to_contain_text("切回刚才写代码的标签页")
        assert not export_account(signup, origin)["drafts"]
    confirm(page, account["username"], FIRST, sent)
    url = origin + PATH + "guest-draft/"
    # The draft is committed, but the browser has not received the JSON yet.
    with hold_response(page, url, body=True):
        with page.expect_response(lambda r: r.url == url and r.request.method == "POST") as first:
            page.locator("#guest-save").tap()
        assert first.value.status == 200
        expect(page.locator("#guest-message")).to_contain_text("还没收到保存确认", timeout=20000)
        assert sent == ["POST"]
    expect(page.locator("#guest-save")).to_be_enabled()
    expect(page.locator("#source")).to_have_value(FIRST)
    page.locator("#guest-save").tap()
    expect(page.locator(".user-link")).to_have_text(account["username"])
    expect(page.locator("#source")).to_have_value(FIRST)
    assert sent == ["POST", "POST"]
    with page.context.new_page() as tab:
        data = export_account(tab, origin)
        assert [row["source"] for row in data["drafts"]] == [FIRST] and not data["submissions"]


def resume_saved_draft(browser, mobile, origin, folder):
    """Continue the guest's first save on mobile and in a no-script editor."""
    for language, width, scripts in (("zh-CN", 390, True), ("en-US", 320, False)):
        with browser.new_context(
            storage_state=mobile.storage_state(),
            java_script_enabled=scripts,
            locale=language,
            viewport={"width": width, "height": 790},
        ) as context:
            tab = context.new_page()
            tab.goto(origin + "/me/")
            card = tab.locator(".continue-draft")
            expect(card).to_contain_text(
                "继续上次练习" if scripts else "Pick up where you left off"
            )
            expect(card).to_contain_text("未完成草稿（1）" if scripts else "Unfinished drafts (1)")
            assert card.locator("time").evaluate(
                "el => el.clientHeight <= parseFloat(getComputedStyle(el).lineHeight) + 1"
            )
            assert MARKER not in tab.content()
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
            card.scroll_into_view_if_needed()
            tab.screenshot(path=folder / f"resume-{language}-{width}.png")
            target = card.locator(".button").get_attribute("href")
            card.locator('a[href*="state=unfinished"]').press("Enter")
            expect(tab.locator('[name="state"]')).to_have_value("unfinished")
            row = tab.locator(".problem-row")
            expect(row).to_have_attribute("href", target)
            expect(row.locator("time")).to_contain_text("UTC")
            assert MARKER not in tab.content()
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
            row.screenshot(path=folder / f"resume-row-{language}-{width}.png")
            row.press("Enter")
            expect(tab.locator("#source")).to_have_value(FIRST)
            expect(tab.locator(".cm-content" if scripts else "#source")).to_be_in_viewport()
            assert tab.evaluate("window.leak === undefined")


def check_login(page, other, origin, account, folder, judge):
    sent = check_guest(page, origin, SOLUTION)
    with page.context.expect_page() as opened:
        page.locator("#guest-auth a").first.press("Enter")
    with opened.value as signin:
        signin.locator("#id_username").fill(account["username"])
        assert signin.evaluate("window.opener === null")
        signin.locator("#id_password").fill("wrong-password")
        signin.locator(".auth-card button").click()
        expect(signin.locator(".errorlist").first).to_be_visible()
        signin.locator("#id_password").fill(account["password"])
        signin.locator(".auth-card button").click()
        expect(signin.locator("h1")).to_have_text("You're signed in")
    confirm(page, account["username"], SOLUTION, sent)
    page.locator("#guest-save").press("Enter")
    stored = page.locator("#guest-conflict code")
    expect(stored).to_have_text(FIRST)
    assert page.evaluate("window.leak === undefined")
    page.screenshot(path=folder / "guest-conflict-en-320.png")
    page.keyboard.press("Escape")
    expect(page.locator("#guest-draft")).to_be_hidden()
    assert not stored.text_content()
    editor = page.locator(".cm-content")
    editor.press("Control+End")
    page.keyboard.insert_text("x")
    editor.press("Control+z")
    expect(page.locator("#source")).to_have_value(SOLUTION)
    editor.press("ControlOrMeta+Enter")
    page.locator("#guest-save").click()
    expect(stored).to_have_text(FIRST)

    fill(other, "# another edit")
    other.locator('[data-action="draft"]').click()
    expect(other.locator("#editor-status")).to_have_text("草稿已私密保存")
    page.locator("#guest-replace").click()
    expect(stored).to_have_text("# another edit")
    expect(page.locator("#source")).to_have_value(SOLUTION)
    page.locator("#guest-replace").click()
    expect(page.locator(".user-link")).to_have_text(account["username"])
    expect(page.locator("#source")).to_have_value(SOLUTION)
    expect(page.locator("#guest-draft")).to_have_count(0)
    if judge:
        page.locator('button[name="mode"][value="submit"]').click()
        expect(page.get_by_role("heading", name="Accepted", exact=True)).to_be_visible(
            timeout=120000
        )
    data = export_account(other, origin)
    assert [d["source"] for d in data["drafts"]] == [SOLUTION]
    assert [s["source"] for s in data["submissions"]] == ([SOLUTION] if judge else [])


def main():
    origin = os.environ["BROWSER_URL"].rstrip("/")
    folder = Path(os.environ.get("BROWSER_ARTIFACTS", "test-results"))
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    judge = os.environ.get("BROWSER_JUDGE") == "1"
    recheck = os.environ.get("BROWSER_GUEST_READINESS") == "1"
    account = {
        "username": "guest-" + uuid.uuid4().hex[:12],
        "password": secrets.token_urlsafe(32),
        "created": False,
    }
    with sync_playwright() as pw:
        browser = launch_chromium(
            pw, args=launch_arguments(origin, os.getenv("BROWSER_TEST_SPKI", ""))
        )
        mobile = browser.new_context(
            locale="zh-CN", viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True
        )
        editor = mobile.new_page()
        account["page"] = editor
        try:
            if recheck:
                check_unavailable_guest(browser, origin)
            check_registration(editor, origin, account, folder)
            if os.getenv("BROWSER_CONTINUE_DRAFT") == "1":
                resume_saved_draft(browser, mobile, origin, folder)
            guest = browser.new_page(locale="en-US", viewport={"width": 320, "height": 740})
            check_login(guest, editor, origin, account, folder, judge)
            with browser.new_page(java_script_enabled=False, locale="zh-CN") as plain:
                plain.goto(origin + PATH)
                plain.locator("#source").fill(FIRST)
                with plain.context.expect_page() as login:
                    plain.locator(".editor-actions a").click()
                expect(login.value.locator("#id_username")).to_be_visible()
                expect(plain.locator("#source")).to_have_value(FIRST)
        finally:
            try:
                if account["created"]:
                    delete_account(account, origin)
            finally:
                browser.close()
    (folder / "guest-editor.json").write_text(
        json.dumps(
            {
                "registration": True,
                "login": True,
                "deleted": True,
                "graded": judge,
                "guest_recheck": recheck,
            }
        )
    )
    print(
        "Guest sign-in, private drafts, retry, conflict and no-script input passed. Judge:", judge
    )


if __name__ == "__main__":
    main()
