"""Editor and layout checks. Only the judge suite submits examples for evaluation."""

import argparse
import json
import os
import re
import secrets
import sys
import uuid
from pathlib import Path

from browser_community import export_account, launch_arguments
from browser_run_feedback import open_run_record
from browser_runtime import launch_chromium
from playwright.sync_api import expect, sync_playwright


def fill(page, source):
    editor = page.locator(".cm-content[contenteditable]")
    editor.click()
    editor.press("ControlOrMeta+a")
    editor.press("Backspace")
    page.keyboard.insert_text(source)
    expect(page.locator("#source")).to_have_value(source)


def check_exported_draft(page, base, source):
    tab = page.context.new_page()
    try:
        drafts = export_account(tab, base)["drafts"]
        assert (
            next(row["source"] for row in drafts if row["version__problem_id"] == "sum-positive")
            == source
        )
    finally:
        tab.close()


def navigation_before_scripts(page, base):
    # Block the first deferred script so a fast response can't hide a layout shift.
    pending = []
    page.route("**/jsi18n/", lambda route: pending.append(route))
    try:
        page.goto(base + "/learning/progress/functions/?state=new", wait_until="commit")
        page.wait_for_function("document.readyState === 'interactive'")
        assert len(pending) == 1
        header = page.locator(".site-header")
        toggle = header.locator(".nav-toggle")
        extra = header.locator("#more-links")
        expect(toggle).to_be_visible()
        expect(extra).to_be_hidden()
        before = header.bounding_box()["height"]
        toggle.focus()
        page.keyboard.press("Enter")
        expect(extra).to_be_visible()
        page.keyboard.press("Space")
        expect(extra).to_be_hidden()
    finally:
        for route in pending:
            route.continue_()
        page.unroute("**/jsi18n/")
    page.wait_for_load_state()
    assert abs(header.bounding_box()["height"] - before) < 1


def mobile_navigation(page, base, artifacts, *, signed_in):
    status = "member" if signed_in else "guest"
    for language, width in [("en", 320), ("zh-hans", 390)]:
        page.context.add_cookies([{"name": "django_language", "value": language, "url": base}])
        page.set_viewport_size({"width": width, "height": 840})
        if signed_in and width == 320:
            navigation_before_scripts(page, base)
        page.goto(base + ("/learning/progress/functions/" if signed_in else "/"))
        header = page.locator(".site-header")
        toggle = header.locator(".nav-toggle")
        extra = header.locator("#more-links")
        first = extra.get_by_role("link").first
        expect(toggle).to_be_visible()
        expect(header.locator(".nav-disclosure")).to_have_js_property("open", False)
        expect(extra).to_be_hidden()
        for path in ("/learn/", "/practice/", "/me/" if signed_in else "/accounts/login/"):
            expect(header.locator(f'a[href="{path}"]')).to_be_visible()
        expect(page.locator("#language-select")).to_be_visible()
        metrics = header.evaluate(
            """header => {
                const controls = header.querySelectorAll('nav > a, .nav-toggle');
                return {height: header.offsetHeight, rows: [...controls].map(
                    e => Math.round(e.getBoundingClientRect().top + e.offsetHeight / 2)
                )};
            }"""
        )
        assert max(metrics["rows"]) - min(metrics["rows"]) <= 2, metrics
        assert metrics["height"] <= 200, metrics
        if signed_in:
            assert page.locator(".practice-record h2").first.bounding_box()["y"] < 720
        page.screenshot(path=str(artifacts / f"nav-{status}-{width}.png"))
        toggle.focus()
        page.keyboard.press("Enter")
        expect(header.locator(".nav-disclosure")).to_have_js_property("open", True)
        page.keyboard.press("Tab")
        expect(first).to_be_focused()
        expect(
            extra.locator(".user-link" if signed_in else 'a[href="/accounts/register/"]')
        ).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=str(artifacts / f"nav-{status}-open-{width}.png"))
        page.keyboard.press("Escape")
        expect(toggle).to_be_focused()
        expect(extra).to_be_hidden()
        page.set_viewport_size({"width": 761, "height": 840})
        expect(toggle).to_be_hidden()
        expect(first).to_be_focused()
        page.set_viewport_size({"width": 760, "height": 840})
        expect(toggle).to_be_visible()
        expect(first).to_be_focused()
        toggle.click()
        expect(extra).to_be_hidden()
    if signed_in:
        plain = page.context.browser.new_context(
            java_script_enabled=False,
            storage_state=page.context.storage_state(),
            viewport={"width": 320, "height": 840},
        )
        try:
            tab = plain.new_page()
            tab.goto(base + "/learning/progress/programming/")
            expect(tab.locator(".nav-toggle")).to_be_hidden()
            expect(tab.locator(".site-header .user-link")).to_be_visible()
            expect(
                tab.locator(".site-header form[action='/accounts/logout/'] button")
            ).to_be_visible()
            tab.locator('.progress-filters [href="?state=new"]').click()
            expect(tab.locator('a[href="?state=new&page=2"]')).to_be_visible()
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
        finally:
            plain.close()
    page.set_viewport_size({"width": 1440, "height": 1050})


def filter_dimensions(page):
    """Measure the text inside the field, including room for the native select arrow."""
    return page.locator(".filters label").evaluate_all("""async labels => {
        await document.fonts.ready;
        const context = document.createElement("canvas").getContext("2d");
        return labels.map(label => {
            const field = label.querySelector("input, select");
            const style = getComputedStyle(field);
            const select = field.matches("select");
            const text = select ? field.options[0].text : field.placeholder;
            context.font = style.fontWeight + " " + style.fontSize + " " + style.fontFamily;
            return {
                text: label.firstChild.textContent,
                name: field.name, hint: text, textWidth: context.measureText(text).width,
                available: field.clientWidth - parseFloat(style.paddingLeft)
                    - parseFloat(style.paddingRight) - (select ? 20 : 0),
                rect: label.getBoundingClientRect().toJSON(),
                control: field.getBoundingClientRect().toJSON()
            };
        });
    }""")


def check_filters(fields):
    rows = {}
    for field in fields:
        assert field["textWidth"] <= field["available"] + 1, field
        rows.setdefault(round(field["rect"]["y"]), []).append(field["control"])
    for controls in rows.values():
        for edge in ("top", "bottom"):
            positions = [control[edge] for control in controls]
            assert max(positions) - min(positions) <= 2, controls


def layouts(page, base, artifacts, *, baseline=False, reviewed_catalog=False):
    metrics = []
    check_paths = os.environ.get("BROWSER_PATH_PROGRESS") == "1" and not baseline
    calendar = os.environ.get("BROWSER_PRACTICE_CALENDAR") == "1" and not baseline
    catalog_routes = (
        (
            "learn/cuda-kernel-path",
            "learn/gpu-thread-indexing",
            "learn/javascript-values",
            "problems/cuda-vector-add",
        )
        if reviewed_catalog
        else ()
    )
    page.context.add_cookies([{"name": "django_language", "value": "zh-hans", "url": base}])
    if check_paths:
        page.goto(base + "/learn/python-to-numerical/")
        page.get_by_role("button", name="加入我的路径").click()
        expect(page.locator(".steps .next-step")).to_have_count(1)
    page.goto(base + "/community/new/")
    page.locator("#id_kind").select_option("discussion")
    page.locator("#id_title").fill(
        "布局检查：较长标题在列表和详情中换行后，仍与正文及操作选项保持一致的页面边距"
    )
    page.locator("#id_body").fill("只属于本次浏览器验收的私有草稿，用于检查正文、列表和操作选项。")
    page.get_by_role("button", name="保存内容", exact=True).click()
    expect(page.get_by_role("heading", level=1)).to_contain_text("布局检查")
    detail_route = page.url.removeprefix(base).strip("/")
    page.goto(base + "/learning/notes/new/")
    page.locator("#id_title").fill(
        "Layout review: a long private note title with several words that wraps on small screens"
    )
    page.locator("#id_body").fill("本次布局检查的私有笔记；随合成账号一起删除。")
    page.get_by_role("button", name="保存笔记", exact=True).click()
    expect(page.get_by_role("heading", level=1)).to_contain_text("Layout review")
    note_route = page.url.removeprefix(base).strip("/")
    page.goto(base + "/problems/sum-positive/")
    page.get_by_role("button", name="收藏题目", exact=True).click()
    if os.environ.get("BROWSER_INLINE_BOOKMARK") == "1":
        expect(page.locator(".bookmark-label")).to_have_text("取消收藏")
    for language in ("zh-hans", "en"):
        page.context.add_cookies([{"name": "django_language", "value": language, "url": base}])
        for width in (1440, 768, 390, 320):
            page.set_viewport_size({"width": width, "height": 1000})
            for route in (
                "practice",
                "learn",
                "learn/python-to-numerical",
                "learn/functions",
                *catalog_routes,
                "learning",
                "learning/achievements",
                *(("learning/activity",) if calendar else ()),
                "learning/bookmarks",
                "learning/notes",
                note_route,
                "learning/reading",
                "me",
                "accounts/profile",
                "accounts/tokens",
                "coaching/goals",
                "organizations",
                "problems/sum-positive",
                "community",
                "community/mine",
                "community/blogs",
                "community/new",
                detail_route,
                "projects",
                "showcase/settings",
                "showcase/mine",
                "showcase/boards",
            ):
                response = page.goto(f"{base}/{route}/")
                assert response.ok, route
                if route.startswith("problems/") and not baseline:
                    expect(page.locator(".cm-content")).to_be_visible()
                if route == "learning/activity":
                    if os.environ.get("BROWSER_JUDGE") != "1":
                        expect(page.locator(".month-totals dd").nth(1)).to_have_text("0")
                    if language == "en":
                        # Keep the final s of “Submissions” on the same line at 320px.
                        label = page.locator(".month-totals dt").nth(1)
                        assert label.evaluate(
                            """el => el.clientHeight <= parseFloat(getComputedStyle(el).lineHeight) + 1
                                && el.scrollWidth <= el.clientWidth"""
                        )
                if check_paths and route == "learn/python-to-numerical":
                    expect(page.locator(".steps .next-step")).to_contain_text(
                        "推荐下一题" if language == "zh-hans" else "Suggested next exercise"
                    )
                if check_paths and route == "me":
                    path = page.locator('[data-path-progress="python-to-numerical"]')
                    expect(path.get_by_role("progressbar")).to_have_attribute("max", "8")
                    expect(path.locator("[data-next-exercise]")).to_contain_text(
                        "继续练习" if language == "zh-hans" else "Continue practising"
                    )
                    expect(path.locator("[data-next-tutorial]")).to_contain_text(
                        "选读教程" if language == "zh-hans" else "Optional reading"
                    )
                    edges = path.locator("h3, progress, .path-action").evaluate_all(
                        "(items) => items.map(item => item.getBoundingClientRect().left)"
                    )
                    assert len(edges) == 4 and max(edges) - min(edges) <= 1, edges
                    history = page.locator(".submission-log, .empty-submissions")
                    expect(history).to_be_visible()
                    assert history.evaluate("el => el.scrollWidth <= el.clientWidth")
                if route == "learn/cuda-kernel-path":
                    for slug in ("cuda-vector-add", "cuda-matrix-product"):
                        expect(page.locator(f'.steps a[href="/problems/{slug}/"]')).to_be_visible()
                    starts = page.locator(".exercise-links > a > small").evaluate_all(
                        "(labels) => labels.map(label => label.getBoundingClientRect().x)"
                    )
                    assert len(starts) >= 2 and max(starts) - min(starts) <= 1, starts
                if route in ("learn/gpu-thread-indexing", "learn/javascript-values"):
                    slug, label = (
                        ("cuda-vector-add", "CUDA")
                        if route == "learn/gpu-thread-indexing"
                        else ("js-run-length", "JavaScript")
                    )
                    expect(
                        page.locator(f'.link-list a[href="/problems/{slug}/"] > small')
                    ).to_contain_text(f" / {label} →")
                if route == "problems/cuda-vector-add":
                    expect(page.locator(".editor-toolbar")).to_contain_text("CUDA")
                    expect(page.locator("#code-editor")).to_have_attribute("data-language", "cuda")
                item = page.evaluate("""() => ({
                    overflow: document.documentElement.scrollWidth > innerWidth,
                    heading: document.querySelector('h1').getBoundingClientRect().x,
                    body: [...document.querySelectorAll(
                        '#main > :is(nav, form, p, article, h2, ul, ol), ' +
                        '#main > .section.compact:not(.account-grid) > :is(nav, form, p, article, h2, ul, ol), ' +
                        '#main > :is(.page-heading, .problem-heading) > p.translation-fallback, ' +
                        '#main > .account-grid, #main > .activity-layout > #calendar, ' +
                        '#main > .reading-layout > article'
                    )].map(e => ({
                        tag: e.tagName,
                        rect: e.getBoundingClientRect().toJSON(),
                        startInset: e.matches('nav, .account-grid') ? parseFloat(getComputedStyle(e).paddingLeft) : 0,
                        endInset: e.matches('nav, .account-grid') ? parseFloat(getComputedStyle(e).paddingRight) : 0
                    })),
                    cardStacks: [...document.querySelectorAll('.section.compact > .card + .card')]
                        .filter(e => getComputedStyle(e.parentElement).display !== 'grid')
                        .map(e => ({
                            previous: e.previousElementSibling.getBoundingClientRect().toJSON(),
                            current: e.getBoundingClientRect().toJSON()
                        })),
                    formRows: [...document.querySelectorAll('form.card > p + p, .card form > p + p')]
                        .map(e => e.getBoundingClientRect().top -
                            e.previousElementSibling.getBoundingClientRect().bottom),
                    sectionHeadingGaps: [...document.querySelectorAll(
                        '.section.compact > :is(.card, .table-wrap) + h2'
                    )].map(e => ({
                        title: e.textContent,
                        gap: e.getBoundingClientRect().top -
                            e.previousElementSibling.getBoundingClientRect().bottom
                    })),
                    choices: [...document.querySelectorAll('input[type=checkbox]')].map(e => ({
                        rect: e.getBoundingClientRect().toJSON(),
                        label: e.labels[0]?.getBoundingClientRect().toJSON(),
                        row: (e.closest('label') || e.closest('p')).getBoundingClientRect().toJSON()
                    }))
                })""")
                item["filters"] = filter_dimensions(page) if route in ("practice", "learn") else []
                metrics.append({"language": language, "width": width, "route": route, **item})
                page.screenshot(
                    path=str(artifacts / f"{language}-{width}-{route.replace('/', '-')}.png"),
                    full_page=True,
                )
                if not baseline:
                    assert not item["overflow"], metrics[-1]
                    assert item["heading"] >= 16, metrics[-1]
                    for block in item["body"]:
                        # Navigation and grid containers inset their content with padding.
                        left = block["rect"]["left"] + block["startInset"]
                        right = block["rect"]["right"] - block["endInset"]
                        assert abs(left - item["heading"]) <= 2, metrics[-1]
                        assert right <= width - 16, metrics[-1]
                    for pair in item["cardStacks"]:
                        assert pair["current"]["top"] - pair["previous"]["bottom"] >= 8, metrics[-1]
                        assert abs(pair["current"]["left"] - pair["previous"]["left"]) <= 2
                    assert all(gap >= 8 for gap in item["formRows"]), metrics[-1]
                    assert all(row["gap"] >= 16 for row in item["sectionHeadingGaps"]), metrics[-1]
                    for choice in item["choices"]:
                        assert 12 <= choice["rect"]["width"] <= 24
                        assert choice["rect"]["height"] >= 12
                        assert choice["label"]["height"] >= 20
                        assert choice["row"]["height"] >= 28
                    if item["choices"]:
                        choice = page.locator('input[type="checkbox"]').first
                        choice.check()
                        expect(choice).to_be_checked()
                        choice.focus()
                        choice.press("Space")
                        expect(choice).not_to_be_checked()
                    if route in ("practice", "learn"):
                        assert item["filters"]
                        check_filters(item["filters"])
                        if width == 390:
                            # First two-column phone width, with the longest labels wrapping.
                            page.set_viewport_size({"width": 361, "height": 1000})
                            check_filters(filter_dimensions(page))
                            page.set_viewport_size({"width": width, "height": 1000})
    (artifacts / "layouts.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2))
    if check_paths:
        plain = page.context.browser.new_context(
            java_script_enabled=False,
            storage_state=page.context.storage_state(),
            viewport={"width": 320, "height": 800},
        )
        try:
            tab = plain.new_page()
            for kind, prefix in (("tutorial", "learn"), ("exercise", "problems")):
                tab.goto(base + "/me/")
                link = tab.locator(f"[data-next-{kind}]")
                href = link.get_attribute("href")
                assert href.startswith(f"/{prefix}/")
                link.focus()
                tab.keyboard.press("Enter")
                expect(tab).to_have_url(base + href)
        finally:
            plain.close()
    page.context.add_cookies([{"name": "django_language", "value": "zh-hans", "url": base}])


def main(*, reviewed_catalog=False):
    base = os.environ.get("BROWSER_URL", "http://127.0.0.1:8765").rstrip("/")
    baseline = os.environ.get("EDITOR_LAYOUT_BASELINE") == "1"
    judging = os.environ.get("BROWSER_JUDGE") == "1"
    artifacts = Path(os.environ.get("BROWSER_ARTIFACTS", "test-results")) / (
        "editor-before" if baseline else "editor"
    )
    artifacts.mkdir(parents=True, exist_ok=True)
    password = secrets.token_urlsafe(28)
    errors, violations = [], []
    created = False
    with sync_playwright() as pw:
        browser = launch_chromium(
            pw, args=launch_arguments(base, os.environ.get("BROWSER_TEST_SPKI", ""))
        )
        context = browser.new_context(locale="zh-CN", viewport={"width": 1440, "height": 1050})
        page = context.new_page()
        context.tracing.start(screenshots=True, snapshots=True)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "console",
            lambda message: (
                violations.append(message.text)
                if "Content Security Policy" in message.text
                else None
            ),
        )
        try:
            if reviewed_catalog and not baseline:
                mobile_navigation(page, base, artifacts, signed_in=False)
                if os.environ.get("BROWSER_EDITOR_FILES") == "1":
                    from browser_editor_files import check_files

                    check_files(browser, base, artifacts)
            page.goto(base + "/accounts/register/")
            page.locator("#id_username").fill("editor-" + uuid.uuid4().hex[:12])
            page.locator("#id_password1").fill(password)
            page.locator("#id_password2").fill(password)
            page.get_by_role("button", name="注册", exact=True).click()
            expect(page.locator(".recovery-code")).to_be_visible()
            created = True
            if baseline:
                layouts(page, base, artifacts, baseline=True)
                return
            if reviewed_catalog:
                mobile_navigation(page, base, artifacts, signed_in=True)
                from browser_workspace import check_workspace

                check_workspace(context, base, artifacts, fill)
            response = page.goto(base + "/problems/sum-positive/")
            policy = response.headers["content-security-policy"]
            assert "'wasm-unsafe-eval'" in policy and "'unsafe-eval'" not in policy
            assert "'unsafe-inline'" not in policy
            expect(page.locator("#source")).to_be_hidden()
            expect(page.locator(".cm-gutters")).to_be_visible()
            expect(page.locator("#editor-analysis")).to_contain_text("本地检查", timeout=30000)
            code = "def solve(values):\n    return sum(x for x in values if x > 0)\n"
            if os.environ.get("BROWSER_INLINE_BOOKMARK") == "1":
                from browser_bookmarks import check_bookmarks

                check_bookmarks(page, base, artifacts, fill, code)
            if os.environ.get("BROWSER_NOTEBOOK") == "1":
                from browser_notebook import check_notebook

                check_notebook(page, base, artifacts, fill, code)
            lf_form = page.locator('input[name="source_line_endings"][value="lf"]').count() == 1
            unicode_form = (
                page.locator("#editor-form").get_attribute("enctype") == "multipart/form-data"
            )
            draft = (code + "#").ljust(20000, "🧮" if unicode_form else "x") if lf_form else code
            fill(page, draft)
            expect(page.locator(".cm-line span").first).to_be_visible()
            page.keyboard.press("Control+s")
            expect(page.locator("#editor-status")).to_have_text("草稿已私密保存")
            page.reload()
            expect(page.locator("#source")).to_have_value(draft)
            if lf_form:
                check_exported_draft(page, base, draft)
            fill(page, "def solve(values):\n    return missing_name\n")
            expect(page.locator("#editor-analysis")).to_contain_text("检查提示", timeout=30000)
            page.get_by_role("button", name="检查代码", exact=True).click()
            expect(page.locator(".cm-diagnostic")).to_contain_text("F821")
            page.locator('.cm-panel-lint [name="close"]').click()
            comment = "# " + "🧮" * 10001 + "\n" if unicode_form else ""
            messy = comment + "def solve( values ):\n return sum( values )\n"
            fill(page, messy)
            page.keyboard.press("Alt+Shift+f")
            expect(page.locator("#source")).to_have_value(
                comment + "def solve(values):\n    return sum(values)\n"
            )
            page.keyboard.press("Control+z")
            expect(page.locator("#source")).to_have_value(messy)
            if unicode_form:
                compact = "value=1\n# ".ljust(19999, "🧮") + "\n"
                fill(page, compact)
                page.get_by_role("button", name="格式化", exact=True).click()
                expect(page.locator("#editor-analysis")).to_have_text("代码不能超过 20000 字符。")
                expect(page.locator("#source")).to_have_value(compact)
            fill(page, "def solve(values):\n    return su")
            page.keyboard.press("Control+End")
            page.keyboard.press("Control+Space")
            expect(page.locator(".cm-tooltip-autocomplete")).to_contain_text("sum")
            # CodeMirror protects the first 75 ms from accidental acceptance.
            page.wait_for_timeout(100)
            page.keyboard.press("Enter")
            expect(page.locator("#source")).to_have_value(re.compile(r"return sum"))
            page.keyboard.press("Escape")
            page.keyboard.press("Tab")
            assert not page.locator(".cm-content").evaluate(
                "e => e.contains(document.activeElement)"
            )
            fill(page, "value = 1")
            page.keyboard.press("Control+Home")
            page.keyboard.press("Tab")
            expect(page.locator("#source")).to_have_value("    value = 1")
            page.keyboard.press("Shift+Tab")
            expect(page.locator("#source")).to_have_value("value = 1")
            page.keyboard.press("Control+/")
            expect(page.locator("#source")).to_have_value("# value = 1")
            page.keyboard.press("Control+f")
            expect(page.locator(".cm-search")).to_be_visible()
            page.locator('.cm-search input[name="search"]').fill("value")
            page.locator('.cm-search input[name="search"]').press("Enter")
            expect(page.locator(".cm-searchMatch")).to_be_visible()
            page.keyboard.press("Escape")
            fill(page, "def solve(:\n")
            page.get_by_role("button", name="格式化", exact=True).click()
            expect(page.locator("#editor-analysis")).to_have_text("请先修复语法错误，再格式化。")
            expect(page.locator("#source")).to_have_value("def solve(:\n")
            fill(page, code)
            page.locator(".cm-content").press("Control+End")
            page.keyboard.insert_text("x" * 20001)
            expect(page.locator("#source")).to_have_value(code)
            expect(page.locator("#editor-analysis")).to_have_text("代码不能超过 20000 字符。")
            if judging:
                if lf_form:
                    fill(page, draft)
                page.keyboard.press("Control+Enter")
                open_run_record(page)
                expect(page.get_by_role("heading", name="通过", exact=True)).to_be_visible(
                    timeout=180000
                )
                run_id = page.url.rstrip("/").rsplit("/", 1)[1]
                page.goto(base + "/problems/sum-positive/")
            else:
                expect(page.locator('[name="mode"][value="run"]')).to_be_disabled()
                page.keyboard.press("Control+Enter")
                assert page.url.endswith("/problems/sum-positive/")
            page.get_by_role("button", name="保存草稿", exact=True).click()
            expect(page.locator("#editor-status")).to_have_text("草稿已私密保存")
            page.screenshot(path=str(artifacts / "python-editor.png"), full_page=True)

            page.goto(base + "/practice/?language=javascript")
            page.locator(".problem-row").first.click()
            fill(page, "function solve(values){return values.map(x=>x+1)}")
            page.get_by_role("button", name="格式化", exact=True).click()
            expect(page.locator("#source")).to_have_value(
                "function solve(values) {\n  return values.map((x) => x + 1);\n}\n"
            )
            fill(page, "function solve( {")
            page.get_by_role("button", name="检查代码", exact=True).click()
            expect(page.locator(".cm-diagnostic")).to_contain_text("Unexpected")
            page.get_by_role("button", name="保存草稿", exact=True).click()
            expect(page.locator("#editor-status")).to_have_text("草稿已私密保存")

            # Release the request to the real formatter only after the second
            # edit. A fixed delay can expire while the browser is busy.
            page.add_init_script("""(() => {
                const NativeWorker = window.Worker;
                window.Worker = class extends NativeWorker {
                    postMessage(message, ...args) {
                        if (message.operation === 'format') {
                            window.sendPendingFormat = () => super.postMessage(message, ...args);
                        } else super.postMessage(message, ...args);
                    }
                };
            })()""")
            page.goto(base + "/problems/sum-positive/")
            fill(page, messy)
            page.get_by_role("button", name="格式化", exact=True).click()
            changed = "def solve(values):\n    return 123  # newer edit\n"
            fill(page, changed)
            page.evaluate("window.sendPendingFormat()")
            expect(page.locator("#editor-analysis")).to_have_text(
                "格式化期间代码已修改，请重新格式化。"
            )
            expect(page.locator("#source")).to_have_value(changed)
            page.get_by_role("button", name="保存草稿", exact=True).click()
            expect(page.locator("#editor-status")).to_have_text("草稿已私密保存")

            # Exercise the translated editor controls, not only English page headings.
            context.add_cookies([{"name": "django_language", "value": "en", "url": base}])
            page.reload()
            fill(page, "def solve(values):\n    return unknown_name\n")
            page.get_by_role("button", name="Check code", exact=True).click()
            expect(page.locator("#editor-analysis")).to_contain_text("diagnostics")
            expect(page.get_by_text("Shortcuts and editor help", exact=True)).to_be_visible()
            page.get_by_role("button", name="Save draft", exact=True).click()
            expect(page.locator("#editor-status")).to_have_text("Draft saved privately")
            context.add_cookies([{"name": "django_language", "value": "zh-hans", "url": base}])

            # Optional resources fail without removing the original source form.
            fallback = browser.new_context(
                locale="zh-CN", java_script_enabled=False, storage_state=context.storage_state()
            )
            fallback_page = fallback.new_page()
            fallback_page.goto(base + "/problems/sum-positive/")
            expect(fallback_page.locator("#source")).to_be_visible()
            if unicode_form:
                control = fallback_page.locator("#source")
                control.fill(draft + "xy")
                with fallback_page.expect_response(
                    lambda r: r.request.method == "POST" and r.url.endswith("/draft/")
                ) as response:
                    fallback_page.locator('[data-action="draft"]').click()
                assert response.value.status == 400
                expect(control).to_have_value(draft + "xy")
                expect(fallback_page.locator("#editor-status")).to_contain_text("20000")
            fallback_page.locator("#source").fill(draft)
            fallback_page.get_by_role("button", name="保存草稿", exact=True).click()
            expect(fallback_page.locator("#source")).to_have_value(draft)
            if lf_form:
                check_exported_draft(fallback_page, base, draft)
                if judging:
                    fallback_page.locator('button[name="mode"][value="submit"]').click()
                    fallback_page.wait_for_url("**/submissions/*/")
                    submit_id = fallback_page.url.rstrip("/").rsplit("/", 1)[1]
                    # The same account's enhanced page observes completion; the native page refreshes.
                    page.goto(fallback_page.url)
                    expect(page.locator(".result-panel:not([data-poll-url]) h2")).to_have_text(
                        "通过", timeout=180000
                    )
                    fallback_page.reload()
                    expect(fallback_page.locator(".result-panel h2")).to_have_text("通过")
                    records = {
                        row["id"]: row for row in export_account(fallback_page, base)["submissions"]
                    }
                    for identity, mode in ((run_id, "run"), (submit_id, "submit")):
                        record = records[identity]
                        assert (record["mode"], record["verdict"], record["source"]) == (
                            mode,
                            "accepted",
                            draft,
                        )
            fallback.close()
            blocked = browser.new_context(locale="zh-CN", storage_state=context.storage_state())
            editor_script = "**/editor/editor*.js"
            blocked.route(editor_script, lambda route: route.abort())
            if unicode_form:
                blocked.route("**/app*.js", lambda route: route.abort())
            blocked_page = blocked.new_page()
            blocked_page.goto(base + "/problems/sum-positive/")
            expect(blocked_page.locator("#source")).to_be_visible()
            if unicode_form:
                # The editor loads again on the server's validation page. A
                # learner can then shorten the returned source one key at a time.
                blocked_page.locator("#source").fill(draft + "xy")
                blocked.unroute(editor_script)
                blocked.unroute("**/app*.js")
                with blocked_page.expect_response(
                    lambda r: r.request.method == "POST" and r.url.endswith("/draft/")
                ) as response:
                    blocked_page.locator('[data-action="draft"]').click()
                assert response.value.status == 400
                editor = blocked_page.locator(".cm-content[contenteditable]")
                expect(editor).to_be_visible()
                editor.press("Control+End")
                editor.press("Backspace")
                expect(blocked_page.locator("#source")).to_have_value(draft + "x")
                blocked_page.keyboard.insert_text("z")
                expect(blocked_page.locator("#source")).to_have_value(draft + "x")
                editor.press("Backspace")
                expect(blocked_page.locator("#source")).to_have_value(draft)
            blocked.close()
            failed_tools = browser.new_context(
                locale="zh-CN", storage_state=context.storage_state()
            )
            failed_tools.route("**/editor/*.wasm", lambda route: route.abort())
            failed_page = failed_tools.new_page()
            failed_page.goto(base + "/problems/sum-positive/")
            expect(failed_page.locator("#editor-analysis")).to_contain_text(
                "本地检查工具暂不可用", timeout=30000
            )
            fill(
                failed_page, code + "# preserved despite tool failure; " + "long line " * 30 + "\n"
            )
            failed_page.get_by_role("button", name="保存草稿", exact=True).click()
            expect(failed_page.locator("#editor-status")).to_have_text("草稿已私密保存")
            failed_tools.close()
            if os.environ.get("BROWSER_DRAFT_CONFLICTS") == "1":
                from browser_drafts import check_conflicts

                check_conflicts(context, base, artifacts, fill, judging=judging)
            if not judging and os.environ.get("BROWSER_EDITOR_TIMEOUT") == "1":
                from browser_editor_timeout import stalled_save

                stalled_save(browser, context.storage_state(), base, fill, artifacts)
            if judging and os.environ.get("BROWSER_INLINE_RUN") == "1":
                from browser_run_feedback import check_runs

                check_runs(browser, context.storage_state(), base, fill, artifacts)
            layouts(page, base, artifacts, reviewed_catalog=reviewed_catalog)
            if reviewed_catalog and os.environ.get("BROWSER_PRACTICE_COVERAGE") == "1":
                from browser_coverage import check_layout

                check_layout(page, base, artifacts)
            assert not errors, errors
            assert not violations, violations
            print("Editor and layout browser checks passed; artifacts: " + str(artifacts))
        except Exception:
            page.screenshot(path=str(artifacts / "failure.png"), timeout=10000)
            (artifacts / "errors.json").write_text(
                json.dumps({"errors": errors, "csp": violations})
            )
            raise
        finally:
            context.tracing.stop(path=str(artifacts / "trace.zip"))
            if created:
                context.add_cookies([{"name": "django_language", "value": "zh-hans", "url": base}])
                page.goto(base + "/accounts/profile/")
                deletion = page.locator("form.danger")
                deletion.get_by_label("当前密码").fill(password)
                deletion.get_by_label("输入 DELETE 确认").fill("DELETE")
                deletion.get_by_role("button", name="永久删除当前账号").click()
                expect(page.get_by_role("heading", name="账号已删除")).to_be_visible()
            browser.close()


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reviewed-catalog",
        action="store_true",
        help="Check the current default CUDA and JavaScript learning links",
    )
    main(reviewed_catalog=parser.parse_args().reviewed_catalog)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.ci_diagnostics import run_browser_check

    run_browser_check(cli)
