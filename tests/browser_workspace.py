"""Measure the usable practice area, including navigation with the keyboard alone."""

import json

from playwright.sync_api import expect


def measure(page):
    return page.evaluate(
        """async () => {
            // CodeMirror measures the wrapping, gutters and cursor on the next frame.
            for (let i = 0; i < 3; ++i) await new Promise(requestAnimationFrame);
            const rect = s => document.querySelector(s).getBoundingClientRect();
            const area = rect(".cm-scroller"), actions = rect(".editor-actions");
            const styles = getComputedStyle(document.querySelector(".cm-scroller"));
            const row = parseFloat(styles.lineHeight);
            const padding = getComputedStyle(document.querySelector(".cm-content"));
            const inset = parseFloat(padding.paddingTop) + parseFloat(padding.paddingBottom);
            const top = Math.max(0, area.top, rect(".workspace-jump").bottom);
            const bottom = Math.min(area.bottom, innerHeight, visualViewport.height);
            const visible = Math.max(0, Math.floor(bottom - top));
            return {
                viewport: [innerWidth, innerHeight],
                width: Math.floor(area.width), height: Math.floor(area.height),
                visible, lines: Math.floor((visible - inset) / row),
                gutter: Math.ceil(rect(".cm-gutters").width),
                font: parseFloat(styles.fontSize),
                start: area.top, actionsBottom: actions.bottom,
                jumpBottom: rect(".workspace-jump").bottom,
                overflow: document.documentElement.scrollWidth - innerWidth,
                left: rect("#statement-pane").width,
            };
        }"""
    )


def capture(page, artifacts, results, key):
    data = measure(page)
    results[key] = data
    (artifacts / "workspace.json").write_text(json.dumps(results, indent=2))
    assert data["overflow"] <= 1 and data["lines"] >= 8, data
    page.screenshot(path=str(artifacts / f"workspace-{key}.png"))
    return data


def shorter_viewport(tab, source, artifacts, results, *, key):
    """Keep the caret visible on resize, unless the reader deliberately scrolled away."""
    editor = tab.locator(".cm-content")
    scroller = tab.locator(".cm-scroller")
    extra = "".join(f"# Example {i}\n" for i in range(120))
    lines = source + extra
    editor.press("Control+End")
    tab.keyboard.insert_text(extra)
    expect(tab.locator("#source")).to_have_value(lines)
    at_end = """() => {
        const box = document.querySelector(".cm-scroller").getBoundingClientRect();
        const caret = document.querySelector(".cm-activeLine")?.getBoundingClientRect();
        return caret && caret.top >= box.top - 1 && caret.bottom <= box.bottom + 1;
    }"""
    tab.wait_for_function(at_end)
    # Headless Chromium has no soft keyboard. Model a shorter visual viewport
    # without changing the layout viewport, then restore the native properties.
    simulate = """scale => {
        const viewport = window.visualViewport;
        for (const [key, value] of Object.entries({height: 455, scale})) {
            if (scale) Object.defineProperty(viewport, key, {configurable: true, value});
            else delete viewport[key];
        }
        viewport.dispatchEvent(new Event("resize"));
    }"""
    try:
        tab.evaluate(simulate, 2)
        assert measure(tab)["actionsBottom"] > 800
        tab.evaluate(simulate, 1)
        tab.wait_for_function(at_end)
        visual = measure(tab)
        assert visual["actionsBottom"] <= 455 and visual["lines"] >= 9, visual
    finally:
        tab.evaluate(simulate, None)
    assert measure(tab)["actionsBottom"] > 800
    tab.set_viewport_size({"width": 390, "height": 455})
    tab.wait_for_function(at_end)
    expect(editor).to_be_focused()
    short = capture(tab, artifacts, results, key)
    assert short["actionsBottom"] <= 455 and short["lines"] >= 9, short
    tab.keyboard.insert_text("# end")
    expect(tab.locator("#source")).to_have_value(lines + "# end")
    tab.set_viewport_size({"width": 390, "height": 350})
    tab.wait_for_function(at_end)
    small = measure(tab)
    assert small["actionsBottom"] <= 350 and small["lines"] >= 4, small
    scroller.evaluate("el => el.scrollTop = 0")
    tab.set_viewport_size({"width": 390, "height": 844})
    measure(tab)
    tab.set_viewport_size({"width": 390, "height": 455})
    measure(tab)
    assert scroller.evaluate("el => el.scrollTop") == 0
    expect(editor).to_be_focused()
    tab.set_viewport_size({"width": 390, "height": 844})
    editor.press("Control+Home")
    return lines + "# end"


def touch_editor(context, problem, artifacts, results):
    with context.browser.new_context(
        storage_state=context.storage_state(),
        is_mobile=True,
        has_touch=True,
        viewport={"width": 390, "height": 844},
        locale="en-US",
    ) as phone:
        phone.add_cookies(
            [{"name": "django_language", "value": "en", "url": problem.split("/problems/")[0]}]
        )
        tab = phone.new_page()
        tab.goto(problem)
        # The jump must remain available even after reading a long statement.
        tab.locator(".problem-statement").evaluate("el => el.scrollIntoView()")
        expect(tab.locator(".workspace-jump")).to_be_in_viewport()
        tab.locator('.workspace-jump a[href="#editor-panel"]').tap()
        expect(tab.locator(".cm-content")).to_be_visible()
        expect(tab.locator("#editor-analysis")).not_to_be_empty(timeout=30000)
        inline = capture(tab, artifacts, results, "touch-inline-en")
        assert inline["actionsBottom"] <= 844 and inline["lines"] >= 25, inline
        assert inline["jumpBottom"] <= 1 and inline["gutter"] <= 48, inline
        expect(tab.locator(".editor-back")).to_be_in_viewport()
        editor = tab.locator(".cm-content")
        editor.tap()
        initial = tab.locator("#source").input_value()
        changed = shorter_viewport(tab, initial, artifacts, results, key="short-inline-en")
        tab.get_by_role("button", name="Expand editor", exact=True).tap()
        expect(tab.locator("#source")).to_have_value(changed)
        expect(tab.locator(".editor-back")).to_be_hidden()
        editor.tap()
        tab.keyboard.press("Control+a")
        source = "def solve(values):\n    return sum(v for v in values if v > 0)\n"
        tab.keyboard.insert_text(source)
        expect(tab.locator("#source")).to_have_value(source)
        phone_view = capture(tab, artifacts, results, "touch-en")
        assert phone_view["width"] >= 388
        source = shorter_viewport(tab, source, artifacts, results, key="short-en")
        tools = tab.get_by_role("button", name="Tools", exact=True)
        tools.tap()
        wrap = tab.get_by_role("button", name="Wrap lines", exact=True)
        expect(wrap).to_have_attribute("aria-pressed", "true")
        wrap.tap()
        expect(wrap).to_have_attribute("aria-pressed", "false")
        tools.tap()
        tab.set_viewport_size({"width": 844, "height": 390})
        capture(tab, artifacts, results, "landscape-en")
        tab.set_viewport_size({"width": 390, "height": 844})
        tab.get_by_role("button", name="Restore layout", exact=True).tap()
        expect(tab.locator("#source")).to_have_value(source)
        tab.locator(".editor-back").tap()
        expect(tab.locator("#problem-title")).to_be_in_viewport()
        tab.set_viewport_size({"width": 320, "height": 640})
        tab.goto(problem.replace("sum-positive", "js-run-length"))
        expect(tab.locator(".cm-content")).to_be_visible()
        tab.locator('.workspace-jump a[href="#editor-panel"]').tap()
        area = capture(tab, artifacts, results, "javascript-inline-en")
        assert area["actionsBottom"] <= 640 and area["jumpBottom"] <= 1, area
        assert tab.locator(".editor-toolbar").bounding_box()["height"] <= 48
        expect(tab.locator(".editor-toolbar")).to_contain_text("JavaScript")


def navigation_during_resize(page):
    """Activate the visible summary before the browser delivers the media query change."""
    toggle = page.locator(".nav-toggle")
    menu = page.locator(".nav-disclosure")
    first = page.locator("#more-links a").first
    page.locator("#editor-expand").focus()
    page.evaluate(
        """() => window.addEventListener("resize", () => {
            const toggle = document.querySelector(".nav-toggle");
            toggle.focus();
            toggle.click();
        }, {once: true})"""
    )
    page.set_viewport_size({"width": 1366, "height": 640})
    expect(toggle).to_be_focused()
    expect(menu).to_have_js_property("open", True)
    page.keyboard.press("Tab")
    expect(first).to_be_focused()
    page.set_viewport_size({"width": 1366, "height": 720})
    expect(menu).to_have_js_property("open", False)
    expect(first).to_be_focused()
    page.locator("#editor-expand").focus()
    page.set_viewport_size({"width": 1366, "height": 640})
    expect(toggle).to_be_visible()
    expect(page.locator("#more-links")).to_be_hidden()
    page.set_viewport_size({"width": 1366, "height": 720})


def laptop(page, artifacts, results, key):
    """Exercise the height left after browser chrome or desktop scaling."""
    source = page.locator("#source").input_value()
    tools = page.locator("#editor-compact-tools")
    wrap = page.locator('[data-command="wrap"]')
    expand = page.locator("#editor-expand")
    for width, height in ((1366, 640), (1093, 535), (900, 540)):
        page.set_viewport_size({"width": width, "height": height})
        area = capture(page, artifacts, results, f"laptop-{key}-{width}")
        assert area["actionsBottom"] <= height and area["lines"] >= 10, area
        assert page.locator("#editor-panel").evaluate(
            "el => el.scrollHeight <= el.clientHeight + 1"
        )
        expect(page.locator(".editor-budget summary")).to_be_in_viewport()
        if page.locator("#judge-notice").is_visible():
            expect(page.locator("[data-readiness-url]")).to_be_in_viewport()
        if key == "cuda-en":
            expect(page.locator("#cuda-source-size")).to_be_in_viewport()
    expect(tools).to_have_attribute("aria-expanded", "false")
    expect(wrap).to_be_hidden()
    tools.press("Enter")
    expect(wrap).to_be_visible()
    tools.press("Enter")
    expect(wrap).to_be_hidden()
    expand.press("Enter")
    focused = capture(page, artifacts, results, f"laptop-{key}-expanded")
    assert focused["height"] > area["height"] and focused["actionsBottom"] <= height
    expand.press("Enter")
    page.set_viewport_size({"width": 900, "height": 720})
    expect(tools).to_be_hidden()
    expect(wrap).to_be_visible()
    wrap.focus()
    page.set_viewport_size({"width": 1366, "height": 640})
    expect(tools).to_have_attribute("aria-expanded", "true")
    expect(wrap).to_be_focused()
    tools.press("Enter")
    expect(wrap).to_be_hidden()
    page.set_viewport_size({"width": 1366, "height": 720})
    expect(expand).to_be_focused()
    page.set_viewport_size({"width": 1366, "height": 640})
    navigation = page.locator(".nav-toggle")
    navigation.press("Enter")
    page.keyboard.press("Tab")
    expect(page.locator("#more-links a").first).to_be_focused()
    page.keyboard.press("Escape")
    expect(navigation).to_be_focused()
    page.set_viewport_size({"width": 1366, "height": 720})
    expect(page.locator("#more-links a").first).to_be_focused()
    navigation_during_resize(page)
    expect(page.locator("#source")).to_have_value(source)


def compact_cuda(context, base, artifacts, results):
    """Fit the longest English toolbar and CUDA notices without clipping the actions."""
    with context.browser.new_context(storage_state=context.storage_state()) as compact:
        compact.add_cookies([{"name": "django_language", "value": "en", "url": base}])
        page = compact.new_page()
        page.set_viewport_size({"width": 900, "height": 720})
        page.goto(base + "/problems/cuda-matrix-product/")
        expect(page.locator(".cm-content")).to_be_visible()
        expect(page.locator("#editor-analysis")).not_to_be_empty(timeout=30000)
        toggle = page.locator(".nav-toggle")
        links = page.locator("#more-links")
        first_link = links.get_by_role("link").first
        expect(links).to_be_hidden()
        original = page.locator("#source").input_value()
        desktop = capture(page, artifacts, results, "cuda-en-900")
        assert desktop["lines"] >= 12 and desktop["actionsBottom"] <= 720, desktop
        toggle.press("Enter")
        page.keyboard.press("Tab")
        expect(first_link).to_be_focused()
        page.keyboard.press("Escape")
        expect(links).to_be_hidden()
        expect(toggle).to_be_focused()
        page.set_viewport_size({"width": 1200, "height": 720})
        expect(first_link).to_be_focused()
        expect(toggle).to_be_hidden()
        page.set_viewport_size({"width": 1199, "height": 720})
        expect(first_link).to_be_focused()
        expect(page.locator(".nav-disclosure")).to_have_js_property("open", True)
        page.keyboard.press("Escape")
        expect(toggle).to_be_focused()
        laptop(page, artifacts, results, "cuda-en")
        for width, height in ((320, 640), (360, 740), (390, 844)):
            page.set_viewport_size({"width": width, "height": height})
            page.locator('.workspace-jump a[href="#editor-panel"]').click()
            inline = capture(page, artifacts, results, f"cuda-en-inline-{width}")
            assert inline["actionsBottom"] <= height and inline["width"] >= width - 2, inline
            assert inline["jumpBottom"] <= 1 and inline["lines"] >= 16, inline
            expect(page.locator("#cuda-source-size")).to_be_in_viewport()
            expect(page.locator(".editor-budget summary")).to_be_in_viewport()
            page.locator("#editor-expand").click()
            expect(page.locator("#cuda-source-size")).to_contain_text("UTF-8 bytes")
            expect(page.locator("#kernel-instructions")).to_be_hidden()
            expect(page.locator(".editor-budget summary")).to_be_in_viewport()
            if page.locator("#judge-notice").is_visible():
                expect(page.locator("[data-readiness-url]")).to_be_in_viewport()
            area = capture(page, artifacts, results, f"cuda-en-focus-{width}")
            assert area["visible"] >= inline["visible"] and area["lines"] >= 16, area
            assert area["actionsBottom"] <= height, area
            actions = page.locator(".editor-actions")
            expect(actions.get_by_role("button", name="Run examples")).to_have_text(
                "Run", use_inner_text=True
            )
            expect(actions.get_by_role("button", name="Submit for judging ↗")).to_have_text(
                "Submit", use_inner_text=True
            )
            assert actions.evaluate(
                """el => {
                    const buttons = [...el.querySelectorAll('button')];
                    return buttons.length === 3 && buttons.every(b =>
                        b.offsetTop === buttons[0].offsetTop && b.offsetHeight >= 42
                    );
                }"""
            )
            page.locator("#editor-compact-tools").press("Enter")
            expect(page.locator("#kernel-instructions")).to_be_visible()
            expect(page.locator("[data-command=format]")).to_be_visible()
            page.locator("#editor-expand").click()
            expect(page.locator("#source")).to_have_value(original)


def check_workspace(context, base, artifacts, fill):
    page = context.new_page()
    results = {}
    errors = []
    page.on("pageerror", lambda error: errors.append(error.name))
    page.on(
        "console",
        lambda msg: errors.append("CSP") if "Content Security Policy" in msg.text else None,
    )
    page.set_viewport_size({"width": 1440, "height": 1000})
    problem = base + "/problems/sum-positive/"
    try:
        page.goto(problem)
        cm = page.locator(".cm-content")
        panel = page.locator("#editor-panel")
        expand = page.locator("#editor-expand")
        divider = page.locator("#workspace-split")
        wrap = page.locator('[data-command="wrap"]')
        task = page.locator("#statement-pane")
        expect(cm).to_be_visible()
        expect(divider).to_have_attribute("aria-valuenow", "30")
        expect(wrap).to_have_attribute("aria-pressed", "false")
        simple = capture(page, artifacts, results, "desktop")
        assert simple["width"] >= 970 and simple["height"] >= 740, simple
        for width, height in ((1366, 768), (1024, 768), (1920, 1080)):
            page.set_viewport_size({"width": width, "height": height})
            measured = capture(page, artifacts, results, str(width))
            assert measured["actionsBottom"] <= height and measured["width"] >= 0.54 * width, (
                measured
            )
            assert measured["font"] >= 15 and measured["left"] >= 320
            if width >= 1366:
                assert measured["width"] >= 0.67 * width and measured["lines"] >= 24, measured
                assert page.locator("#editor-tools").evaluate(
                    """el => el.getBoundingClientRect().bottom <=
                        document.querySelector("#editor-expand").getBoundingClientRect().bottom + 3"""
                )
        # Leave room for three-digit line numbers and more than the formatter's 88 columns.
        page.set_viewport_size({"width": 1366, "height": 768})
        fill(page, ("# " + "x" * 86 + "\n" + "# " + "x" * 92 + "\n") * 60)
        cm.press("Control+Home")
        measure(page)
        assert page.locator(".cm-scroller").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        page.set_viewport_size({"width": 1440, "height": 1000})
        code = (
            "def solve(values):\n    total = 0\n    for value in values:\n"
            "        if value > 0:\n            total += value\n    return total\n"
        )
        long = code + "".join(f"# Example {i}\n" for i in range(120))
        fill(page, long)
        cm.press("Control+Home")
        page.keyboard.insert_text("# unsaved\n")
        original = "# unsaved\n" + long
        expect(page.locator("#source")).to_have_value(original)
        long_area = measure(page)
        assert abs(long_area["height"] - simple["height"]) < 3, long_area
        task.evaluate("el => el.scrollTop = el.scrollHeight")
        assert task.evaluate("el => el.scrollTop > 0")
        assert abs(measure(page)["start"] - simple["start"]) < 2
        divider.press("ArrowLeft")
        expect(divider).to_have_attribute("aria-valuenow", "28")
        divider.press("End")
        assert measure(page)["width"] < simple["width"]
        divider.press("Home")
        assert measure(page)["left"] >= 320
        divider.press("Enter")
        expect(divider).to_have_attribute("aria-valuenow", "30")
        handle = divider.bounding_box()
        x, y = handle["x"] + handle["width"] / 2, handle["y"] + handle["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x - 150, y, steps=6)
        page.mouse.up()
        wider = measure(page)
        # Drag all the way from the new 30% default to the 26% stop.
        expect(divider).to_have_attribute("aria-valuenow", "26")
        assert wider["width"] >= simple["width"] + 55, wider
        share = divider.get_attribute("aria-valuenow")
        expand.click()
        expect(task).to_be_hidden()
        expect(divider).to_be_hidden()
        maximized = capture(page, artifacts, results, "expanded")
        assert maximized["width"] >= 1430 and maximized["height"] > simple["height"] + 65
        expect(page.locator("#source")).to_have_value(original)
        cm.press("Control+End")
        page.wait_for_function("document.querySelector('.cm-scroller').scrollTop > 0")
        assert measure(page)["actionsBottom"] <= 1000
        cm.press("Control+f")
        expect(page.locator(".cm-search")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator(".cm-search")).to_be_hidden()
        expect(task).to_be_hidden()
        expand.press("Enter")
        expect(task).to_be_visible()
        assert abs(measure(page)["width"] - wider["width"]) < 2
        expect(page.locator("#source")).to_have_value(original)
        cm.press("Control+z")
        expect(page.locator("#source")).to_have_value(long)
        cm.press("Control+y")
        expect(page.locator("#source")).to_have_value(original)
        with context.new_page() as sibling:
            sibling.goto(problem)
            expect(sibling.locator("#workspace-split")).to_have_attribute("aria-valuenow", share)
            expect(sibling.locator("#source")).not_to_have_value(original)
        divider.dblclick()
        expect(divider).to_have_attribute("aria-valuenow", "30")
        laptop(page, artifacts, results, "python-zh")
        for width, height in ((390, 844), (320, 640), (768, 1024)):
            page.set_viewport_size({"width": width, "height": height})
            expect(divider).to_be_hidden()
            page.locator('.workspace-jump a[href="#editor-panel"]').press("Enter")
            expect(panel).to_be_focused()
            mobile = capture(page, artifacts, results, f"mobile-{width}")
            assert mobile["actionsBottom"] <= height and mobile["start"] < height * 0.35, mobile
            assert mobile["visible"] >= height * 0.67 and mobile["font"] >= 16, mobile
            assert mobile["jumpBottom"] <= 1, mobile
            assert mobile["width"] >= width - 28, mobile
            if width <= 600:
                assert mobile["width"] >= width - 2, mobile
                expect(page.locator("#editor-compact-tools")).to_be_visible()
                expect(wrap).to_be_hidden()
            expect(wrap).to_have_attribute("aria-pressed", "true" if width <= 700 else "false")
            expand.click()
            expanded = capture(page, artifacts, results, f"focus-{width}")
            assert expanded["width"] >= width - 2, expanded
            if width <= 600:
                assert expanded["height"] >= mobile["height"], expanded
                tools = page.locator("#editor-compact-tools")
                expect(tools).to_have_attribute("aria-expanded", "false")
                expect(wrap).to_be_hidden()
                tools.press("Enter")
                expect(wrap).to_be_visible()
                tools.press("Enter")
                expect(wrap).to_be_hidden()
            expect(page.locator("#source")).to_have_value(original)
            expand.click()
            expect(panel).to_be_in_viewport()
            expect(page.locator(".editor-back")).to_be_in_viewport()
            page.locator(".editor-back").click()
            expect(task).to_be_in_viewport()
        page.set_viewport_size({"width": 390, "height": 844})
        page.locator('.workspace-jump a[href="#editor-panel"]').click()
        sample = code + "# " + ("abcdefghij " * 20) + "\n"
        fill(page, sample)
        cm.press("Control+Home")
        expect(wrap).to_have_attribute("aria-pressed", "true")
        page.locator("#editor-compact-tools").click()
        expect(wrap).to_be_visible()
        page.wait_for_function(
            "document.querySelector('.cm-scroller').scrollWidth <= document.querySelector('.cm-scroller').clientWidth + 2"
        )
        wrap.click()
        expect(wrap).to_have_attribute("aria-pressed", "false")
        page.wait_for_function(
            "document.querySelector('.cm-scroller').scrollWidth > document.querySelector('.cm-scroller').clientWidth + 100"
        )
        wrap.click()
        expect(wrap).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#source")).to_have_value(sample)
        assert not errors, errors
    finally:
        page.close()
    touch_editor(context, problem, artifacts, results)
    compact_cuda(context, base, artifacts, results)
    with context.browser.new_context(
        storage_state=context.storage_state(),
        java_script_enabled=False,
        viewport={"width": 1440, "height": 1000},
    ) as plain:
        tab = plain.new_page()
        tab.goto(problem)
        textarea = tab.locator("textarea#source")
        expect(textarea).to_be_visible()
        expect(tab.locator("#editor-expand")).to_be_hidden()
        expect(tab.locator("#workspace-split")).to_be_hidden()
        rect = textarea.bounding_box()
        assert rect["height"] >= 740 and rect["width"] >= 970, rect
        tab.set_viewport_size({"width": 900, "height": 720})
        expect(tab.locator(".nav-toggle")).to_be_hidden()
        expect(tab.locator("#more-links .user-link")).to_be_visible()
        tab.set_viewport_size({"width": 320, "height": 640})
        tab.locator('.workspace-jump a[href="#editor-panel"]').click()
        expect(textarea).to_be_in_viewport()
        expect(tab.locator(".editor-back")).to_be_in_viewport()
        textarea.fill("def solve(values): return 0")
        expect(textarea).to_have_value("def solve(values): return 0")
        tab.locator(".editor-back").press("Enter")
        expect(tab.locator("#problem-title")).to_be_in_viewport()
    print("Practice workspace passed for desktop, mobile and native input", flush=True)
