"""Real browser checks against a running, isolated local app.

Creates and deletes its own account. With BROWSER_JUDGE=1, additionally exercises
actual code submission; run only after real sandbox release gates have passed.
"""

import base64
import os
import sys
import uuid
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

from browser_run_feedback import open_run_record
from browser_runtime import launch_chromium
from playwright.sync_api import expect, sync_playwright


def editor(page, source=None):
    mode = os.environ.get("BROWSER_EDITOR", "codemirror")
    if mode not in {"codemirror", "textarea"}:
        raise ValueError("Unknown expected editor contract")
    if mode == "textarea":
        # Only an explicitly selected older release may omit the enhancement.
        expect(page.locator("#code-editor")).to_have_count(0)
        control = page.locator("#source")
    else:
        control = page.locator(".cm-content[contenteditable]")
    expect(control).to_be_visible()
    if source is not None:
        if mode == "textarea":
            control.fill(source)
        else:
            control.click()
            control.press("ControlOrMeta+a")
            control.press("Backspace")
            page.keyboard.insert_text(source)
        expect(page.locator("#source")).to_have_value(source)


def open_community_from_editor(page, title):
    link = page.get_by_role("link", name=title, exact=True)
    if os.environ.get("BROWSER_PUBLIC_DISCUSSIONS") != "1":
        link.click()
        return page
    expect(link).to_have_attribute("target", "_blank")
    expect(link).to_have_attribute("rel", "noopener")
    with page.context.expect_page() as opened:
        link.press("Enter")
    tab = opened.value
    tab.wait_for_load_state("domcontentloaded")
    assert tab.evaluate("window.opener === null")
    return tab


def learning_and_community(page, base, *, judge):
    page.goto(base + "/problems/sum-positive/")
    page.get_by_role("button", name="收藏题目", exact=True).click()
    if os.environ.get("BROWSER_INLINE_BOOKMARK") == "1":
        expect(page.locator(".bookmark-label")).to_have_text("取消收藏")
    page.goto(base + "/learning/bookmarks/")
    expect(page.get_by_role("link", name="只累加正数", exact=False)).to_be_visible()
    if os.environ.get("BROWSER_INLINE_BOOKMARK") == "1":
        page.locator('a[href="/practice/?bookmarked=1&state=incomplete#practice-results"]').press(
            "Enter"
        )
        expect(page.locator("select[name=state]")).to_have_value("incomplete")
        expect(page.locator(".problem-row")).to_have_count(0 if judge else 1)
        if judge:
            # The last attempt failed, but an earlier official pass still counts.
            page.locator("select[name=state]").select_option("completed")
            page.locator(".filters button").press("Enter")
            expect(page.locator(".problem-row")).to_have_count(1)
            expect(page.locator(".problem-row")).to_contain_text("只累加正数")
    page.goto(base + "/problems/sum-positive/")
    expect(page.get_by_role("button", name="取消收藏", exact=True)).to_be_visible()
    if os.environ.get("BROWSER_NOTEBOOK") == "1":
        with page.context.expect_page() as opened:
            page.get_by_role("link", name="写私人笔记").click()
        note = opened.value
    else:
        page.get_by_role("link", name="写私人笔记", exact=True).click()
        note = page
    note.locator("#id_title").fill("浏览器私有笔记")
    note.locator("#id_body").fill("<script>private browser note</script>")
    note.get_by_role("button", name="保存笔记", exact=True).click()
    expect(note.get_by_role("heading", name="浏览器私有笔记", exact=True)).to_be_visible()
    expect(note.get_by_text("<script>private browser note</script>", exact=True)).to_be_visible()
    if note is not page:
        note.close()
    page.goto(base + "/learn/tutorial-functions/")
    page.get_by_role("button", name="标记为已读", exact=True).click()
    page.goto(base + "/learn/tutorial-functions/")
    expect(page.get_by_role("button", name="撤销已读标记", exact=True)).to_be_visible()
    page.goto(base + "/learning/")
    expect(page.get_by_role("heading", name="实践证据与建议", exact=True)).to_be_visible()
    expect(page.get_by_text(f"当前版本通过 {1 if judge else 0} /", exact=False)).to_be_visible()
    page.goto(base + "/problems/sum-positive/")
    exercise = page
    page = open_community_from_editor(exercise, "写题解")
    expect(page.locator("#id_kind")).to_have_value("solution")
    assert page.locator("#id_version").input_value()
    page.locator("#id_title").fill("浏览器题解草稿")
    page.locator("#id_body").fill("独立写下的解题思路，未自动附带私有代码。")
    page.get_by_role("button", name="保存内容", exact=True).click()
    post_url = page.url
    expect(page.get_by_text("这份内容当前未公开。", exact=False)).to_be_visible()
    page.get_by_role("button", name="主动提交公开审核", exact=True).click()
    page.goto(post_url)
    expect(page.get_by_text("这份内容当前未公开。", exact=False)).to_be_visible()
    guest = page.context.browser.new_context(locale="zh-CN")
    try:
        visitor = guest.new_page()
        assert visitor.goto(post_url).status == 404
    finally:
        guest.close()
    page.get_by_role("button", name="撤回公开内容", exact=True).click()
    page.goto(post_url)
    expect(page.get_by_role("button", name="主动提交公开审核", exact=True)).to_be_visible()
    if page is not exercise:
        page.close()
    return post_url


def wrong_sample(page, base, artifacts):
    """Compare the first public example, then reopen the original wrong submission."""
    result = page.url
    for language, width, labels in (
        ("en", 320, ["Expected value", "Returned value"]),
        ("zh-hans", 1440, ["预期值", "实际值"]),
    ):
        page.context.add_cookies([{"name": "django_language", "value": language, "url": base}])
        page.set_viewport_size({"width": width, "height": 1050})
        page.goto(result)
        if os.environ.get("BROWSER_SUBMISSION_TIMING") == "1":
            timing = page.locator(".submission-timing")
            expect(timing.locator("dt")).to_have_text(
                ["In queue", "Processing", "Server total"]
                if language == "en"
                else ["排队", "评测处理", "入队到完成"]
            )
            values = timing.locator("dd").all_text_contents()
            queued, processing, total = [Decimal(item.split()[0]) for item in values]
            assert queued >= 0 and processing > 0 and queued + processing == total
            expect(page.locator(".result-panel")).to_contain_text(
                "across test cases" if language == "en" else "用例累计耗时"
            )
            assert timing.evaluate(
                "el => [...el.querySelectorAll('dt,dd')].every(n => n.scrollWidth <= n.clientWidth + 1)"
            )
            if width == 320:
                assert timing.evaluate("""el => {
                    const labels = [...el.querySelectorAll('dt')].map(n => n.getBoundingClientRect());
                    const values = [...el.querySelectorAll('dd')].map(n => n.getBoundingClientRect());
                    return labels.every((label, i) => Math.abs(label.left - labels[0].left) < 1 &&
                        Math.abs(values[i].right - values[0].right) < 1 &&
                        Math.abs(label.top - values[i].top) < 1 && label.right < values[i].left);
                }""")
            page.screenshot(path=str(artifacts / f"wait-{language}-{width}.png"))
        panel = page.locator(".sample-result")
        expect(panel).to_have_count(1)
        expect(panel.locator("dt")).to_have_text(labels)
        expect(panel.locator("dd")).to_have_text(["7", "-1"])
        expect(panel.locator(".example")).to_contain_text("solve([-3, 2, 0, 5])")
        expect(panel.locator(".example")).to_contain_text(
            "Expected result: 7" if language == "en" else "预期结果：7"
        )
        expect(panel.locator(".answer-difference")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        assert panel.evaluate(
            "e => [...e.querySelectorAll('dd,pre,summary')].every(x => x.scrollWidth <= x.clientWidth + 1)"
        )
        panel.screenshot(path=str(artifacts / f"failed-sample-{language}-{width}.png"))
        panel.locator("summary").press("Enter")
        expect(panel.locator(".example")).to_be_hidden()
        panel.locator("summary").press("Space")
        expect(panel.locator(".example")).to_be_visible()
    page.locator('a[href$="/edit/"].button').press("Enter")
    expect(page.locator("#source")).to_have_value("def solve(values): return -1")
    page.goto(result)
    print("Verified the real wrong answer and public sample in both languages", flush=True)


def practice_records(page, base, artifacts, results):
    for language, width in (("en", 320), ("zh-hans", 390), ("en", 1024), ("zh-hans", 1440)):
        page.context.add_cookies([{"name": "django_language", "value": language, "url": base}])
        page.set_viewport_size({"width": width, "height": 1040})
        page.goto(base + "/learning/")
        expect(page.locator(".evidence-table")).to_have_count(2)
        assert page.locator(".evidence-table").evaluate_all(
            "tables => tables.every(t => t.scrollWidth <= t.clientWidth + 1)"
        )
        page.locator('main a[href="#domains"]').click()
        page.locator('a[href="/learning/progress/programming/"]').focus()
        page.keyboard.press("Enter")
        expect(page).to_have_url(base + "/learning/progress/programming/")
        filters = page.locator(".progress-filters")
        expect(filters.locator('a[aria-current="page"]')).to_have_count(1)
        filters.locator('a[href="?state=new"]').click()
        # More courses can push an exercise beyond the first two pages.
        exercises = set()
        number = 1
        while True:
            expect(filters.locator('a[aria-current="page"]')).to_have_attribute(
                "href", "?state=new"
            )
            current = page.locator("[data-exercise]").evaluate_all(
                "rows => rows.map(r => r.dataset.exercise)"
            )
            assert current and len(set(current)) == len(current) and exercises.isdisjoint(current)
            exercises.update(current)
            next_link = page.locator(f'a[href="?state=new&page={number + 1}"]')
            if not next_link.count():
                break
            assert len(current) == 10
            expect(next_link).to_be_visible()
            next_link.click()
            number += 1
        assert number >= 2
        assert ("sum-positive" in exercises) == (not results)
        page.goto(base + "/learn/functions/")
        page.locator('a[href="/learning/progress/functions/"]').click()
        filters.locator('a[href="?state=completed"]').click()
        detail = page.url
        expect(page.locator(".practice-record")).to_have_count(1 if results else 0)
        if not results:
            filters.locator('a[href="?state=new"]').click()
        assert page.evaluate(
            """() => {
                const left = s => document.querySelector(s).getBoundingClientRect().left;
                const filters = [...document.querySelectorAll('.progress-filters a')];
                return document.documentElement.scrollWidth <= innerWidth
                    && Math.abs(left('h1') - left('.progress-filters')) < 2
                    && Math.abs(left('h1') - left('.practice-record')) < 2
                    && filters.every(el => el.scrollWidth <= el.clientWidth + 1);
            }"""
        )
        page.screenshot(path=str(artifacts / f"records-{language}-{width}.png"))
        if results:
            record = page.locator('[data-exercise="sum-positive"]')
            expect(record).to_contain_text(
                "You passed 1 / 2 official attempts."
                if language == "en"
                else "正式结果 2 次，通过 1 次。"
            )
            links = record.locator(".record-links a:has(time)")
            expect(links).to_have_count(2)
            for index, (url, label) in enumerate(results):
                link = links.nth(index)
                expect(link).to_have_attribute("href", urlsplit(url).path)
                if language == "zh-hans" and width == 1440:
                    link.focus()
                    page.keyboard.press("Enter")
                    expect(page).to_have_url(url)
                    expect(page.get_by_role("heading", name=label, exact=True)).to_be_visible()
                    page.goto(detail)
    print("Bilingual practice records passed at 320, 390, 1024 and 1440px", flush=True)


def review_code(page, base, artifacts, passed, latest, language, width):
    original = page.url
    link = page.locator('[data-review-version] a[href*="/diff/"]')
    link.press("Enter")
    expect(page.locator("h1")).to_have_text("Compare code" if language == "en" else "对比代码")
    expect(page.locator(".diff-remove code")).to_have_count(2)
    expect(page.locator(".diff-add code")).to_contain_text("return -1")
    expect(page.locator(".diff-pair time")).to_have_count(2)
    assert page.evaluate("""() => {
        const left = selector => document.querySelector(selector).getBoundingClientRect().left;
        return document.documentElement.scrollWidth <= innerWidth
            && Math.abs(left("h1") - left(".code-diff")) < 1
            && [...document.querySelectorAll(".diff-line code")].every(
                line => line.scrollWidth <= line.clientWidth + 1);
    }""")
    page.screenshot(path=artifacts / f"code-diff-{language}-{width}.png", full_page=True)
    page.locator('a[href="?whitespace=1#changes"]').press("Enter")
    expect(page.locator(".diff-remove code").last).to_contain_text("····return·sum")
    expect(page.locator(".diff-remove small")).to_have_text(["LF", "LF"])
    page.locator('nav a[href*="/diff/"][href$="?whitespace=1"]').click()
    expect(page.locator(".diff-add code")).to_have_count(2)
    page.locator(f'.diff-pair a[href="{latest}edit/"]').press("Enter")
    expect(page.locator("#source")).to_have_value("def solve(values): return -1")
    page.goto(base + passed)
    page.locator('a[href*="?code_from="]').press("Enter")
    target = page.locator(f'.attempt-list li:has(a[href="{latest}"]) .code-choice')
    target.press("Enter")
    expect(page.locator(".diff-add code")).to_contain_text("return -1")
    page.goto(original)


def practice_review(page, base, artifacts, results):
    review = "/coaching/analysis/"
    progress = "/learning/progress/functions/"
    if results:
        # Make the latest attempt fail after a verified pass on this very version.
        page.goto(base + "/problems/sum-positive/")
        editor(page, "def solve(values): return -1")
        page.get_by_role("button", name="提交评测", exact=False).click()
        expect(page.get_by_role("heading", name="答案有误", exact=True)).to_be_visible(
            timeout=180000
        )
        latest = urlsplit(page.url).path
        passed = urlsplit(results[0][0]).path
        assert latest != urlsplit(results[1][0]).path
        if os.environ.get("BROWSER_PRACTICE_COVERAGE") == "1":
            from browser_coverage import check_outcomes

            check_outcomes(page, base, artifacts, old=passed, new=latest, retry=True)

    for language, width in (("en", 320), ("zh-hans", 390), ("en", 1024), ("zh-hans", 1440)):
        page.context.add_cookies([{"name": "django_language", "value": language, "url": base}])
        page.set_viewport_size({"width": width, "height": 1024})
        page.goto(base + progress)
        page.locator(f'a[href="{review}?subject=functions"]').focus()
        page.keyboard.press("Enter")
        expect(page.locator("#review-subject")).to_have_value("functions")
        expect(page.locator(".review-subject")).to_be_visible()
        if results:
            page.locator('.review-filters a[href*="review=retry"]').click()
            expect(page.locator("#review-subject")).to_have_value("functions")
            totals = page.locator(".review-totals dd")
            expect(totals).to_have_text(["1", "1", "1", "1"])
            details = page.locator(".review-summary summary")
            details.focus()
            page.keyboard.press("Enter")
            expect(page.locator(".review-breakdown")).to_be_visible()
            expect(page.locator(".review-breakdown")).to_contain_text(
                "Python function" if language == "en" else "Python 函数"
            )
            page.keyboard.press("Enter")
            expect(page.locator(".review-breakdown")).to_be_hidden()
            record = page.locator("[data-review-version]")
            expect(record).to_have_count(1)
            expect(record.locator(f'a[href="{latest}"]')).to_be_visible()
            expect(record.locator(f'a[href="{passed}"]')).to_be_visible()
        else:
            expect(page.locator("[data-review-version]")).to_have_count(0)
        assert page.evaluate(
            """() => {
                const left = el => el.getBoundingClientRect().left;
                const title = document.querySelector("h1");
                const parts = document.querySelectorAll(
                    ".review-subject, .review-summary, .review-filters, [data-review-version]"
                );
                const field = document.querySelector("#review-subject").getBoundingClientRect();
                const button = document.querySelector(".review-subject button").getBoundingClientRect();
                return document.documentElement.scrollWidth <= innerWidth
                    && Math.abs(field.top - button.top) < 2
                    && Math.abs(field.bottom - button.bottom) < 2
                    && [...parts].every(el => Math.abs(left(el) - left(title)) < 2)
                    && [...document.querySelectorAll(".review-filters a")].every(
                        el => el.scrollWidth <= el.clientWidth + 1
                    );
            }"""
        )
        page.screenshot(path=str(artifacts / f"review-{language}-{width}.png"), full_page=True)
        if results and os.getenv("BROWSER_SOURCE_DIFF") == "1" and width in (320, 1440):
            review_code(page, base, artifacts, passed, latest, language, width)
        if results and language == "zh-hans" and width == 1440:
            record.locator('a[href*="/coaching/diagnosis/"]').click()
            expect(page.get_by_role("heading", name="复查建议", exact=True)).to_be_visible()
            page.locator('main a[href="/problems/sum-positive/"]').click()
            editor(page)

    with page.context.browser.new_context(
        java_script_enabled=False,
        storage_state=page.context.storage_state(),
        viewport={"width": 320, "height": 900},
    ) as plain:
        tab = plain.new_page()
        tab.goto(base + review)
        tab.locator("#review-subject").select_option("programming")
        tab.locator(".review-subject button").click()
        expect(tab.locator("#review-subject")).to_have_value("programming")
        if results:
            tab.locator('.review-filters a[href*="review=retry"]').click()
            tab.locator(f'a[href="{passed}"]').focus()
            tab.keyboard.press("Enter")
            expect(tab).to_have_url(base + passed)
            expect(tab.get_by_role("heading", name="通过", exact=True)).to_be_visible()
            if os.getenv("BROWSER_SOURCE_DIFF") == "1":
                tab.locator('a[href*="?code_from="]').press("Enter")
                tab.locator(f'.attempt-list li:has(a[href="{latest}"]) .code-choice').press("Enter")
                expect(tab.locator(".diff-add code")).to_contain_text("return -1")
                tab.locator('a[href="?whitespace=1#changes"]').press("Enter")
                expect(tab.locator(".diff-add code")).to_contain_text("return·-1")
    print("Practice review passed at four widths and without JavaScript", flush=True)


def main():
    base = os.environ.get("BROWSER_URL", "http://127.0.0.1:8765")
    results = []
    check_paths = os.environ.get("BROWSER_PATH_PROGRESS") == "1"
    check_resume = os.environ.get("BROWSER_CONTINUE_DRAFT") == "1"
    check_retry = os.environ.get("BROWSER_EDITOR_RETRY") == "1"
    check_timeout = os.environ.get("BROWSER_EDITOR_TIMEOUT") == "1"
    username = f"browser-{uuid.uuid4().hex[:12]}"
    password = "Browser-only-secret-9162"
    artifacts = Path(os.environ.get("BROWSER_ARTIFACTS", "test-results"))
    artifacts.mkdir(exist_ok=True)
    errors = []
    launch_args = []
    pin = os.environ.get("BROWSER_TEST_SPKI", "")
    if pin:
        address = urlsplit(base)
        if address.scheme != "https" or address.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("Test certificate pins are permitted only for loopback HTTPS.")
        if len(base64.b64decode(pin, validate=True)) != 32:
            raise ValueError("Expected a SHA-256 SPKI pin.")
        # Scope the test exception to this exact ephemeral key. Do not use
        # ignore_https_errors or install a CA in a system-wide trust store.
        launch_args.append("--ignore-certificate-errors-spki-list=" + pin)
    with sync_playwright() as playwright:
        browser = launch_chromium(playwright, args=launch_args)
        page = browser.new_page(locale="zh-CN", viewport={"width": 1440, "height": 1050})
        page.on("pageerror", lambda error: errors.append(str(error)))
        response = page.goto(base)
        if base.startswith("https://"):
            assert "max-age=" in response.headers["strict-transport-security"]
            assert page.evaluate("window.isSecureContext")
        expect(page.locator("h1")).to_contain_text("变成“我做到了”。")
        page.screenshot(path=str(artifacts / "home-desktop.png"), full_page=True)
        page.goto(base + "/learn/vectors/")
        expect(page.get_by_role("heading", name="向量与点积", exact=True)).to_be_visible()
        page.get_by_role("link", name="向量的点积", exact=False).click()
        editor(page)
        page.goto(base + "/accounts/register/")
        page.get_by_label("用户名", exact=False).fill(username)
        page.locator("#id_password1").fill(password)
        page.locator("#id_password2").fill(password)
        page.get_by_role("button", name="注册", exact=True).click()
        expect(page.get_by_role("heading", name="保存你的恢复码。")).to_be_visible()
        assert len(page.locator(".recovery-code").inner_text()) > 30
        if base.startswith("https://"):
            cookies = {item["name"]: item for item in page.context.cookies()}
            assert cookies["sessionid"]["secure"] and cookies["sessionid"]["httpOnly"]
            assert cookies["sessionid"]["sameSite"] == "Lax"
            assert cookies["csrftoken"]["secure"]
        if check_paths:
            page.goto(base + "/learn/python-to-numerical/")
            page.get_by_role("button", name="加入我的路径").click()
            expect(page.locator(".next-step a")).to_have_attribute(
                "href", "/problems/sum-positive/"
            )
        page.goto(base + "/problems/sum-positive/")
        source = "def solve(values):\n    return sum(x for x in values if x > 0)\n"
        editor(page, source)
        page.get_by_role("button", name="保存草稿").click()
        expect(page.locator("#editor-status")).to_have_text("草稿已私密保存")
        page.reload()
        expect(page.locator("#source")).to_have_value(source)
        page.goto(base + "/me/")
        resume = page.locator(".continue-draft")
        if check_resume:
            expect(resume).to_contain_text("未完成草稿（1）")
            expect(resume).to_contain_text("只累加正数")
            resume.locator(".button").press("Enter")
            editor(page)
            expect(page.locator("#source")).to_have_value(source)
            page.goto(base + "/me/")
        draft_link = page.locator('a[href^="/drafts/"]')
        expect(draft_link).to_have_count(1)
        draft_link.focus()
        page.keyboard.press("Enter")
        expect(page.locator(".source-view")).to_have_text(source.strip())
        page.get_by_role("link", name="继续编辑", exact=False).focus()
        page.keyboard.press("Enter")
        expect(page.locator("#source")).to_have_value(source)
        if os.environ.get("BROWSER_JUDGE") == "1":
            if check_retry:
                from browser_drafts import retry_run, submit_while_typing

                run_request = retry_run(page, base, artifacts, check_timeout=check_timeout)
            else:
                page.get_by_role("button", name="运行样例", exact=True).click()
                open_run_record(page)
            expect(page.get_by_role("heading", name="通过", exact=True)).to_be_visible(
                timeout=180000
            )
            expect(
                page.get_by_text("本次只运行公开样例，不计入正式完成状态。", exact=True)
            ).to_be_visible()
            if check_paths:
                expect(page.locator("[data-path-progress]")).to_have_count(0)
            run_url = page.url
            page.goto(base + "/me/")
            expect(page.get_by_text("已通过 0 道", exact=False)).to_be_visible()
            if check_resume:
                expect(resume.get_by_role("link", name="查看本版本最近一次运行")).to_have_attribute(
                    "href", urlsplit(run_url).path
                )
            page.goto(base + "/problems/sum-positive/")
            editor(page, "def solve(values): return -1")
            if check_retry:
                wrong_request = submit_while_typing(page, base, artifacts)
            else:
                page.get_by_role("button", name="提交评测", exact=False).click()
            expect(page.get_by_role("heading", name="答案有误", exact=True)).to_be_visible(
                timeout=180000
            )
            results.append((page.url, "答案有误"))
            if os.environ.get("BROWSER_ANSWER_FEEDBACK") == "1":
                wrong_sample(page, base, artifacts)
            if check_paths:
                expect(page.locator("[data-path-progress]")).to_have_count(0)
                page.goto(base + "/me/")
                expect(page.locator("[data-next-exercise]")).to_have_attribute(
                    "href", "/problems/sum-positive/"
                )
            if check_resume:
                if not check_paths:
                    page.goto(base + "/me/")
                expect(resume.get_by_role("link", name="查看本版本最近一次提交")).to_have_attribute(
                    "href", urlsplit(results[0][0]).path
                )
                page.screenshot(path=artifacts / "resume-after-submit.png")
                resume.locator(".button").press("Enter")
                expect(page.locator("#source")).to_have_value("def solve(values): return -1")
            page.goto(base + "/problems/sum-positive/")
            editor(page, source)
            page.get_by_role("button", name="提交评测", exact=False).click()
            expect(page.get_by_role("heading", name="通过", exact=True)).to_be_visible(
                timeout=180000
            )
            results.insert(0, (page.url, "通过"))
            if check_paths:
                result = page.url
                continuation = page.locator('[data-path-progress="python-to-numerical"]')
                expect(continuation.get_by_role("progressbar")).to_have_attribute("value", "1")
                expect(continuation.locator("[data-next-tutorial]")).to_have_attribute(
                    "href", "/learn/tutorial-data/"
                )
                for lang, width in (("en", 320), ("zh-hans", 1440)):
                    page.context.add_cookies(
                        [{"name": "django_language", "value": lang, "url": base}]
                    )
                    page.set_viewport_size({"width": width, "height": 1050})
                    page.goto(result)
                    expect(continuation).to_contain_text(
                        "1 / 8 passed" if lang == "en" else "已通过 1 / 8"
                    )
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    page.screenshot(
                        path=str(artifacts / f"continue-{lang}-{width}.png"), full_page=True
                    )
                    continuation.locator("[data-next-exercise]").focus()
                    page.keyboard.press("Enter")
                    expect(page).to_have_url(base + "/problems/unique-stable/")
                page.goto(result)
        else:
            expect(page.get_by_role("button", name="提交评测", exact=False)).to_be_disabled()
            expect(page.get_by_text("评测暂不可用。", exact=False)).to_be_visible()
        page.screenshot(path=str(artifacts / "practice-desktop.png"), full_page=True)
        page.goto(base + "/learn/python-to-numerical/")
        if not check_paths:
            page.get_by_role("button", name="加入我的路径").click()
        expect(page.get_by_role("button", name="退出路径追踪")).to_be_visible()
        if os.environ.get("BROWSER_JUDGE") == "1":
            expect(page.get_by_text("1 / 8 道当前版本练习已通过。", exact=False)).to_be_visible()
            if check_paths:
                expect(page.locator(".next-step a")).to_have_attribute(
                    "href", "/problems/unique-stable/"
                )
        page.goto(base + "/me/")
        expect(page.get_by_role("heading", name="提交历史")).to_be_visible()
        if os.environ.get("BROWSER_JUDGE") == "1":
            expect(page.get_by_text("已通过 1 道", exact=False)).to_be_visible()
            expect(page.locator("tbody tr")).to_have_count(3)
            if check_resume:
                expect(resume).to_have_count(0)
                expect(page.locator('a[href^="/drafts/"]')).to_have_count(1)
                page.goto(base + "/practice/?state=unfinished")
                expect(page.locator(".empty")).to_contain_text("没有符合条件的未完成草稿")
                page.goto(base + "/me/")
            if check_retry:
                from browser_community import export_account

                private = export_account(page, base)
                rows = private["practice_api"]["submission_requests"]
                assert len(private["submissions"]) == len(rows) == 3
                assert {run_request, wrong_request} <= {
                    (row["key"], row["submission"]) for row in rows
                }
                print("Recovered the original Run and kept edits during Submit", flush=True)
                page.goto(base + "/me/")
        if os.environ.get("BROWSER_SUBJECT_PROGRESS") == "1":
            practice_records(page, base, artifacts, results)
        if os.environ.get("BROWSER_PRACTICE_REVIEW") == "1":
            practice_review(page, base, artifacts, results)
        post_url = learning_and_community(page, base, judge=os.environ.get("BROWSER_JUDGE") == "1")
        if os.environ.get("BROWSER_DRAFT_CONFLICTS") == "1":
            from browser_drafts import check_conflicts

            with browser.new_context(
                storage_state=page.context.storage_state(), locale="zh-CN"
            ) as signed_in:
                check_conflicts(
                    signed_in,
                    base,
                    artifacts,
                    editor,
                    judging=os.environ.get("BROWSER_JUDGE") == "1",
                )
        if check_timeout:
            from browser_editor_timeout import stalled_save

            stalled_save(browser, page.context.storage_state(), base, editor, artifacts)
        page.goto(base + "/practice/")
        page.get_by_role("searchbox").fill("Softmax")
        page.get_by_role("button", name="筛选", exact=True).click()
        expect(page.locator('.problem-row[href="/problems/stable-softmax/"]')).to_be_visible()
        expect(page.locator('.problem-row[href="/problems/sum-positive/"]')).to_have_count(0)
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(base + "/")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.screenshot(path=str(artifacts / "home-mobile.png"), full_page=True)
        page.goto(base + "/problems/stable-softmax/")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.goto(base + "/accounts/profile/")
        deletion = page.locator("form.danger")
        deletion.get_by_label("当前密码").fill(password)
        deletion.get_by_label("输入 DELETE 确认").fill("DELETE")
        deletion.get_by_role("button", name="永久删除当前账号").click()
        expect(page.get_by_role("heading", name="账号已删除")).to_be_visible()
        assert page.goto(post_url).status == 404
        assert not errors, errors
        browser.close()
    print(
        "Browser flow passed: navigation, registration, private draft, path enrollment, bookmarks, private notes, reading evidence, community draft/review request/withdrawal, search, mobile layout, deletion. Judge mode="
        + os.environ.get("BROWSER_JUDGE", "0")
    )


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.ci_diagnostics import run_browser_check

    run_browser_check(main)
