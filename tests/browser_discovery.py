"""Guest discovery without scripts, plus optional interactive lesson checks."""

import argparse
import json
import math
import os
import sys
from itertools import pairwise
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from browser_backward import backward_lesson
from browser_causal import exercise_causal_mask
from browser_community import launch_arguments
from browser_concept_map import check_discovery
from browser_fit import online_fit
from browser_pinned import check_pinned_statement
from browser_runtime import launch_chromium
from playwright.sync_api import expect, sync_playwright


def switch_language(page, language):
    switch = page.locator("form:has(#language-select)")
    switch.get_by_role("combobox").select_option(language)
    switch.get_by_role("button").click()
    expect(page.locator("html")).to_have_attribute("lang", language)


def prerequisites(page, base, language, width, artifacts):
    english = language == "en"
    page.goto(base + "/problems/train-linear-model/")
    block = page.locator(".prerequisite-list")
    expect(block).to_be_visible()
    vectors = block.locator('a[href="/learn/vectors/"]')
    expect(vectors).to_have_count(1)
    item = block.locator('div:has(a[href="/learn/vectors/"])')
    expect(item.locator('[data-relation="required"]')).to_have_text(
        "Required for Matrix multiplication and the contraction dimension"
        if english
        else "学习「矩阵乘法与收缩维度」的必要前置"
    )
    expect(item.locator('[data-relation="recommended"]')).to_have_text(
        "Recommended before One gradient step for squared loss"
        if english
        else "学习「平方损失的一步梯度下降」的建议前置"
    )
    assert page.locator("body").evaluate("e => e.scrollWidth <= innerWidth")
    assert (
        abs(block.bounding_box()["x"] - page.locator(".exercise-concepts").bounding_box()["x"]) <= 1
    )
    for row in block.locator("div").all():
        title = row.locator("dt").bounding_box()
        label = row.locator("dt a [lang]").bounding_box()
        arrow = row.locator("dt a [aria-hidden]").bounding_box()
        assert abs(arrow["y"] - label["y"]) <= 1
        assert arrow["x"] >= label["x"] + label["width"]
        assert abs(arrow["x"] + arrow["width"] - (title["x"] + title["width"])) <= 1
        for line in row.locator("dd").all():
            box = line.bounding_box()
            assert abs(box["x"] - title["x"]) <= 1 and box["y"] >= title["y"] + title["height"]
    block.screenshot(path=str(artifacts / f"prerequisites-{language}-{width}.png"))
    vectors.press("Enter")
    page.wait_for_url("**/learn/vectors/")
    expect(page.locator("h1")).to_have_text(
        "Vectors and the dot product" if english else "向量与点积"
    )
    page.goto(base + "/projects/sensor-analysis/revisions/1/stages/report/")
    if os.environ.get("BROWSER_PINNED_STATEMENT") == "1":
        check_pinned_statement(page, "python-stdio-v1", english=english)
    sequences = page.locator('.prerequisite-list div:has(a[href="/learn/sequences/"])')
    expect(sequences).to_have_count(1)
    expect(sequences.locator('[data-relation="required"]')).to_have_count(3)
    assert page.locator("body").evaluate("e => e.scrollWidth <= innerWidth")
    return {"shared_prerequisite": True, "keyboard": True, "project": True}


def project_stages(page, base, language, width, artifacts):
    page.goto(base + "/practice/")
    form = page.locator("form.filters")
    projects = form.locator('select[name="project"]')
    projects.select_option("*")
    form.get_by_role("searchbox").press("Enter")
    rows = page.locator("a.problem-row")
    sensor = [
        "/problems/population-stats/",
        "/problems/range-sums/",
        "/problems/sensor-analysis-report/",
        "/problems/trapezoid-samples/",
    ]
    decoder = (
        [
            "/problems/cached-decoder-step/",
            "/problems/causal-attention/",
            "/problems/decoder-block/",
            "/problems/token-layer-norm/",
        ]
        if os.environ.get("BROWSER_DECODER_PROJECT") == "1"
        else []
    )
    repository = (
        [
            f"/problems/{p}/"
            for p in ("file-status", "merge-snapshots", "replay-repository", "stage-files")
        ]
        if os.environ.get("BROWSER_MINI_GIT") == "1"
        else []
    )
    notes = (
        [
            f"/problems/{slug}/"
            for slug in ("conditional-save", "note-route", "note-service", "read-note")
        ]
        if os.environ.get("BROWSER_HTTP_NOTES") == "1"
        else []
    )
    expected = sorted(sensor + decoder + repository + notes)
    links = []
    for offset in range(0, len(expected), 12):
        if offset:
            page.locator(f'.pagination a[href$="page={1 + offset // 12}"]').press("Enter")
            expect(projects).to_have_value("*")
        expect(rows).to_have_count(min(12, len(expected) - offset))
        links.extend(rows.evaluate_all("(rows) => rows.map(row => row.getAttribute('href'))"))
    assert sorted(links) == expected
    if notes:
        projects.select_option("http-notes")
        form.get_by_role("button").click()
        expect(rows).to_have_count(4)
        assert sorted(item.get_attribute("href") for item in rows.all()) == notes
        expect(projects.locator("option:checked")).to_have_text(
            "Build an HTTP notes service in Python"
            if language == "en"
            else "用 Python 写一个 HTTP 便签服务"
        )
        expect(page.locator('main a[href="/projects/http-notes/revisions/1/"]')).to_be_visible()
    if repository:
        projects.select_option("mini-git")
        form.get_by_role("button").click()
        expect(rows).to_have_count(4)
        assert sorted(item.get_attribute("href") for item in rows.all()) == repository
        expect(projects.locator("option:checked")).to_have_text(
            "Build a Mini Git in Python" if language == "en" else "用 Python 写一个 Mini Git"
        )
        expect(page.locator('main a[href="/projects/mini-git/revisions/1/"]')).to_be_visible()
    if decoder:
        projects.select_option("mini-transformer")
        form.get_by_role("button").click()
        expect(rows).to_have_count(4)
        assert sorted(item.get_attribute("href") for item in rows.all()) == decoder
        expect(projects.locator("option:checked")).to_have_text(
            "A Mini Transformer in plain Python" if language == "en" else "手写 Mini Transformer"
        )
        expect(
            page.locator('main a[href="/projects/mini-transformer/revisions/1/"]')
        ).to_be_visible()
    projects.select_option("sensor-analysis")
    form.locator('select[name="evaluator"]').select_option("python-stdio-v1")
    form.get_by_role("button").click()
    expect(rows).to_have_count(1)
    expect(rows).to_have_attribute("href", "/problems/sensor-analysis-report/")
    other = "en" if language == "zh-hans" else "zh-hans"
    switch_language(page, other)
    expect(projects).to_have_value("sensor-analysis")
    expect(form.locator('select[name="evaluator"]')).to_have_value("python-stdio-v1")
    expect(rows).to_have_attribute("href", "/problems/sensor-analysis-report/")
    if other == "en":
        if os.environ.get("BROWSER_ACTIVITY_EN") == "1":
            expect(projects.locator("option:checked")).to_have_text("Sensor data report")
        else:
            expect(projects.locator("option:checked")).to_contain_text("Chinese original")
    else:
        expect(projects.locator("option:checked")).to_have_text("传感器读数分析报告")
    link = page.get_by_role(
        "link", name="View the full project" if other == "en" else "查看完整项目"
    )
    revision = "/projects/sensor-analysis/revisions/1/"
    expect(link).to_have_attribute("href", revision)
    assert page.locator("body").evaluate("(e) => e.scrollWidth <= innerWidth")
    if width == 320:
        assert (
            abs(projects.bounding_box()["x"] - form.get_by_role("searchbox").bounding_box()["x"])
            <= 1
        )
    page.screenshot(path=str(artifacts / f"project-filter-{other}-{width}.png"), full_page=True)
    link.click()
    if other == "en" and os.environ.get("BROWSER_ACTIVITY_EN") == "1":
        expect(page.locator("h1")).to_contain_text("Sensor data report")
        expect(page.locator(".project-source-language")).to_have_count(0)
    page.locator(f'main a[href="{revision}stages/report/"]').click()
    expect(page.locator('main a[href="/problems/sensor-analysis-report/"]')).to_be_visible()
    if other == "en" and os.environ.get("BROWSER_ACTIVITY_EN") == "1":
        expect(page.locator("h1")).to_have_text("Build the sensor analysis program")
        expect(page.locator(".stage-origin .badge")).to_have_text("Final integration task")
        expect(page.locator('a[href$="/stages/integration/"] span[lang]')).to_have_text(
            "Integrate unevenly spaced samples"
        )
        suggestions = page.locator(".stage-suggestions li a")
        expect(suggestions).to_have_count(3)
        if width == 320:
            boxes = [link.bounding_box() for link in suggestions.all()]
            assert all(
                abs(left["x"] - right["x"]) < 1 and left["y"] + left["height"] < right["y"]
                for left, right in pairwise(boxes)
            )
        else:
            assert suggestions.evaluate_all(
                "links => links.every(a => a.offsetTop === links[0].offsetTop)"
            )
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=artifacts / f"sensor-report-en-{width}.png")
        page.locator(".stage-suggestions").screenshot(
            path=artifacts / f"sensor-stages-en-{width}.png"
        )
    switch_language(page, language)
    return links


def practice_readiness(page, base, language, width, artifacts):
    english = language == "en"
    ready = os.environ["BROWSER_JUDGE"] == "1"
    value = "1" if ready else "0"
    message = "评测已就绪。" if ready else "评测暂不可用。"
    if english:
        message = "Evaluation is ready." if ready else "Evaluation is temporarily unavailable."
    page.goto(base + "/practice/")
    form = page.locator("form.filters")
    status = form.get_by_role("combobox", name="Evaluation status" if english else "评测状态")
    search = form.get_by_role("searchbox")
    tag = form.locator('[name="tag"]')
    tag.select_option("Shapes" if english else "形状")
    search.fill("交换")
    status.select_option(value)
    search.press("Enter")
    row = page.locator("a.problem-row")
    expect(row).to_have_count(1)
    expect(row).to_have_attribute("href", "/problems/transpose/")
    expect(row.locator(".evaluation-status")).to_have_text(message)
    expect(status).to_have_value(value)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if width == 320:
        assert abs(status.bounding_box()["x"] - search.bounding_box()["x"]) <= 1
    row.screenshot(path=str(artifacts / f"evaluation-{language}-{width}.png"))
    status.select_option("0" if ready else "1")
    search.press("Enter")
    expect(row).to_have_count(0)
    page.get_by_role(
        "link", name="Clear the evaluation status filter" if english else "取消评测状态筛选"
    ).press("Enter")
    expect(status).to_have_value("")
    expect(search).to_have_value("交换")
    expect(tag).to_have_value("Shapes" if english else "形状")
    expect(row.locator(".evaluation-status")).to_have_text(message)
    return {"ready": ready, "clear_filter": True}


def download_filtered_lesson(page, language, width, artifacts):
    link = page.locator("[data-download-lessons]")
    expect(link).to_be_visible()
    with page.expect_download() as event:
        link.press("Enter")
    download = event.value
    assert download.suggested_filename == f"praximesh-tutorial-attention-shapes-{language}.html"
    target = artifacts / f"attention-{language}-{width}.html"
    download.save_as(target)
    with page.context.browser.new_page(
        offline=True, viewport={"width": width, "height": 800}
    ) as copy:
        errors = []
        requests = []
        copy.on("pageerror", lambda error: errors.append(type(error).__name__))
        copy.on("request", lambda req: requests.append(req.url))
        url = target.resolve().as_uri()
        copy.goto(url)
        expect(copy.locator("html")).to_have_attribute("lang", language)
        expect(copy.locator("article")).to_have_count(1)
        expect(copy.locator("article")).to_have_attribute("id", "tutorial-attention-shapes")
        lab = copy.locator(".attention-lab")
        expect(lab).to_be_visible()
        before = lab.locator("[data-output]").inner_text()
        lab.get_by_role("slider").last.press("End")
        assert lab.locator("[data-output]").inner_text() != before
        lab.locator("summary").press("Enter")
        expect(lab.locator("[data-shifted]")).to_be_visible()
        lab.locator("summary").press("Enter")
        copy.locator("details.lesson-text > summary").press("Enter")
        expect(copy.locator("details.lesson-text")).to_contain_text("1001")
        assert copy.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert requests == [url] and not errors
        copy.screenshot(path=artifacts / f"downloaded-{language}-{width}.png", full_page=True)


def interactive_tutorials(page, base, language, width, artifacts):
    has_backward = os.environ.get("BROWSER_BACKWARD_LAB") == "1"
    has_mask = os.environ.get("BROWSER_CAUSAL_LAB") == "1"
    count = (
        4
        + int(has_backward)
        + int(os.environ.get("BROWSER_SPECTRUM_LAB") == "1")
        + int(has_mask)
        + int(os.environ.get("BROWSER_MINI_GIT") == "1")
        + int(os.environ.get("BROWSER_FIT_LAB") == "1")
        + int(os.environ.get("BROWSER_HTTP_NOTES") == "1")
        + int(os.environ.get("BROWSER_PAGING_LAB") == "1")
        + int(os.environ.get("BROWSER_ROVER_LAB") == "1")
        + int(os.environ.get("BROWSER_PIXELS_LAB") == "1")
    )
    page.goto(base + "/learn/")
    shortcut = page.locator(".interactive-shortcut a")
    expect(shortcut).to_contain_text(
        f"Explore interactive tutorials ({count})"
        if language == "en"
        else f"查看互动教程 ({count})"
    )
    shortcut.press("Enter")
    form = page.locator("form.filters")
    expect(form.locator('[name="kind"]')).to_have_value("interactive")
    cards = page.locator("main a.card")
    seen = set()
    total_pages = math.ceil(count / 12)
    for number in range(1, total_pages + 1):
        visible = min(count - len(seen), 12)
        expect(cards).to_have_count(visible)
        expect(cards.locator(".example-prompt")).to_have_count(visible)
        expect(cards.locator(".hands-on")).to_have_text(
            ["Hands-on" if language == "en" else "动手试试"] * visible
        )
        links = cards.evaluate_all("items => items.map(card => card.pathname)")
        assert len(set(links)) == visible and not seen.intersection(links)
        seen.update(links)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(page.locator("#tutorials")).to_be_in_viewport()
        if width == 1440:
            card_tops = cards.evaluate_all(
                "(items) => items.map(c => c.getBoundingClientRect().top)"
            )
            assert len(card_tops) == visible
            assert len(set(card_tops)) == math.ceil(visible / 4)
            for selector in ("h3", "p:first-of-type", ".example-prompt"):
                tops = cards.locator(selector).evaluate_all(
                    "(items) => items.map(c => c.getBoundingClientRect().top)"
                )
                assert len(tops) == visible
                for top in set(card_tops):
                    row = [y for card, y in zip(card_tops, tops, strict=True) if card == top]
                    assert len(row) >= min(2, visible) and max(row) - min(row) < 1
        if number == 1:
            page.screenshot(path=artifacts / f"interactive-{language}-{width}.png", full_page=True)
        if number < total_pages:
            page.locator(f'.pagination a[href*="page={number + 1}"]').press("Enter")
            expect(form.locator('[name="kind"]')).to_have_value("interactive")
    assert len(seen) == count
    if os.environ.get("BROWSER_PIXELS_LAB") == "1":
        assert "/learn/tutorial-edge-filter/" in seen
        expect(page.locator("[data-download-lessons]")).to_contain_text(str(count))
        page.locator('.pagination a[href*="page=1"]').press("Enter")
        expect(page.locator("#tutorials")).to_be_in_viewport()
        expect(cards).to_have_count(12)
    form.locator('[name="domain"]').select_option("deep-learning")
    field = form.get_by_role("searchbox")
    field.fill("Attention")
    field.press("Enter")
    if has_mask:
        expect(cards).to_have_count(2)
        expect(page.locator('main a.card[href*="/learn/tutorial-causal-mask/"]')).to_be_visible()
        field.fill("Trace the shapes")
        field.press("Enter")
    expect(cards).to_have_count(1)
    suffix = "?experiment=1" if has_backward else ""
    expect(cards).to_have_attribute("href", "/learn/tutorial-attention-shapes/" + suffix)
    if os.environ.get("BROWSER_DOWNLOAD_LESSONS") == "1":
        download_filtered_lesson(page, language, width, artifacts)
    switch_language(page, "en" if language == "zh-hans" else "zh-hans")
    expect(form.locator('[name="kind"]')).to_have_value("interactive")
    expect(form.locator('[name="domain"]')).to_have_value("deep-learning")
    expect(field).to_have_value("Trace the shapes" if has_mask else "Attention")
    expect(cards).to_have_count(1)
    cards.press("Enter")
    if os.environ.get("BROWSER_DOWNLOAD_LESSONS") == "1":
        with page.expect_download() as one:
            page.locator("[data-download-lesson]").press("Enter")
        other = "en" if language == "zh-hans" else "zh-hans"
        assert one.value.suggested_filename == f"praximesh-tutorial-attention-shapes-{other}.html"
    expect(page.locator(".article-body")).to_contain_text("1001")
    expect(page.locator('a[href="/problems/numpy-scaled-dot-product-attention/"]')).to_be_visible()
    switch_language(page, language)
    return True


def journey(page, base, language, width, artifacts):
    page.goto(base + "/learn/")
    form = page.locator("form.filters")
    form.locator('[name="domain"]').select_option("machine-learning")
    form.locator('[name="kind"]').select_option("concept")
    field = form.get_by_role("searchbox")
    field.fill("Inner product" if language == "zh-hans" else "内积")
    field.press("Enter")
    result = page.locator("main a.card")
    expect(result).to_have_count(1)
    expect(result).to_have_attribute("href", "/learn/vectors/")
    expect(result.get_by_role("heading")).to_have_text(
        "向量与点积" if language == "zh-hans" else "Vectors and the dot product"
    )
    assert page.locator("body").evaluate("(e) => e.scrollWidth <= innerWidth")
    if width == 320:
        search_box = field.bounding_box()
        domain_box = form.locator('[name="domain"]').bounding_box()
        assert abs(search_box["width"] - domain_box["width"]) <= 1
    page.screenshot(path=str(artifacts / f"discovery-{language}-{width}.png"), full_page=True)
    result.click()
    expect(page.locator('main a[href="/problems/dot-product/"]')).to_be_visible()

    page.goto(base + "/learn/?domain=programming")
    first = set(page.locator("main a.card").evaluate_all("(links) => links.map(a => a.href)"))
    page.locator("main nav.pagination a").last.click()
    assert parse_qs(urlsplit(page.url).query) == {"domain": ["programming"], "page": ["2"]}
    second = set(page.locator("main a.card").evaluate_all("(links) => links.map(a => a.href)"))
    assert len(first) == 12 and second and first.isdisjoint(second)
    page.goto(base + "/learn/?kind=tutorial&q=tutorial-attention-shapes")
    page.locator('main a[href="/learn/tutorial-attention-shapes/"]').click()
    expect(page.locator("article .article-body")).to_be_visible()
    page.goto(base + "/learn/?kind=tutorial&q=absent-discovery-entry")
    expect(page.locator("main .empty")).to_be_visible()
    page.locator("main .empty a").click()
    expect(page.locator('main a[href="/learn/python-to-numerical/"]')).to_be_visible()

    page.goto(base + "/practice/")
    form = page.locator("form.filters")
    tag = "形状" if language == "zh-hans" else "Shapes"
    form.locator('[name="tag"]').select_option(tag)
    form.get_by_role("searchbox").fill("交换")
    form.get_by_role("searchbox").press("Enter")
    expect(page.locator("a.problem-row")).to_have_count(1)
    expect(page.locator("a.problem-row")).to_have_attribute("href", "/problems/transpose/")
    other = "en" if language == "zh-hans" else "zh-hans"
    switch_language(page, other)
    expect(form.locator('[name="tag"]')).to_have_value(tag)
    expect(page.locator("a.problem-row")).to_have_attribute("href", "/problems/transpose/")


def attention_lesson(browser, base, language, width, artifacts, plain):
    url = base + "/learn/tutorial-attention-shapes/"
    exercise = 'a[href="/problems/numpy-scaled-dot-product-attention/"]'
    plain.goto(url)
    expect(plain.locator(".attention-lab")).to_be_hidden()
    expect(plain.locator(".article-body")).to_contain_text("1001")
    expect(plain.locator(exercise)).to_be_visible()
    with browser.new_page(locale=language, viewport={"width": width, "height": 900}) as page:
        page.goto(url)
        lab = page.locator(".attention-lab")
        expect(lab).to_be_visible()
        expect(lab.locator("h2")).to_have_text(
            "Closer to 2 or 6?" if language == "en" else "更偏向 2，还是 6？"
        )
        requests = []
        page.on("request", lambda request: requests.append(request.method))
        sliders = lab.get_by_role("slider")

        def check(x, y):
            # The two-key case also has a closed form in terms of the score gap.
            left = 1 / (1 + math.exp((y - x) / math.sqrt(2)))
            expect(lab.locator("[data-weight]")).to_have_text([f"{left:.4f}", f"{1 - left:.4f}"])
            expect(lab.locator("[data-output]")).to_have_text(f"{6 - 4 * left:.4f}")
            bar = float(lab.locator("rect").get_attribute("width"))
            assert math.isclose(bar, 100 * left)

        check(0, 0)
        sliders.last.press("ArrowRight")
        check(0, 0.5)
        sliders.last.press("End")
        sliders.first.press("Home")
        check(-4, 4)
        lab.get_by_role("checkbox").press("Space")
        check(-4, 4)
        expect(lab.locator("[data-score]")).to_have_text(["997.17", "1002.83"])
        lab.locator("summary").press("Enter")
        expect(lab.locator("[data-shifted]")).to_have_text("[-5.6569, 0.0000]")
        expect(lab.locator("[data-exp]")).to_have_text("[0.0035, 1.0000]")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        sliders.first.press("End")
        check(4, 4)
        sliders.last.press("Home")
        check(4, -4)
        lab.get_by_role("button").press("Enter")
        check(0, 0)
        expect(lab.get_by_role("checkbox")).not_to_be_checked()
        expect(lab.locator("[data-score]")).to_have_text(["0.00", "0.00"])
        for _ in range(4):
            sliders.last.press("ArrowRight")
        check(0, 2)
        lab.screenshot(path=artifacts / f"attention-{language}-{width}.png")
        assert "POST" not in requests
        page.locator(exercise).press("Enter")
        assert urlsplit(page.url).path == "/problems/numpy-scaled-dot-product-attention/"
        return True


def gradient_lesson(browser, base, language, width, artifacts):
    english = language == "en"
    with browser.new_page(locale=language, viewport={"width": width, "height": 900}) as page:
        page.goto(base + "/learn/tutorial-statistics-to-gradient/")
        lab = page.locator(".gradient-lab")
        expect(lab).to_be_visible()
        expect(lab.locator("h2")).to_have_text(
            "How far is too far?" if english else "步子迈大了，会怎样？"
        )
        expect(lab.locator("circle")).to_have_count(7)
        assert lab.locator("[data-value]").evaluate_all("""buttons => buttons.every(button => {
            const text = document.createRange();
            text.selectNodeContents(button);
            return text.getClientRects().length === 1 && button.scrollWidth <= button.clientWidth;
        })""")
        metrics = lab.locator("dd")
        expect(metrics).to_have_text(["1", "1.5", "2.5"])
        lab.get_by_role("slider").press("ArrowRight")
        expect(lab.locator("[data-rate]")).to_have_text("0.11")
        for rate, weight, mse in [("0", "0", "10"), ("0.2", "2", "0"), ("0.5", "5", "22.5")]:
            lab.locator(f'[data-value="{rate}"]').press("Enter")
            expect(lab.locator("[data-weight]")).to_have_text(weight)
            expect(lab.locator("[data-mse]")).to_have_text(mse)
        lab.locator('[data-value="0.4"]').press("Enter")
        for step in range(1, 7):
            if step > 1:
                lab.locator("[data-forward]").press("Enter")
            expect(metrics).to_have_text(["4" if step % 2 else "0", "3", "10"])
            expect(lab.locator("text.selected")).to_have_text(str(step))
        expect(lab.locator("[data-forward]")).to_be_disabled()
        lab.locator("[data-back]").click()
        expect(lab.locator("[data-step]")).to_have_text("5")
        lab.locator("summary").press("Enter")
        expect(lab.locator("details p").first).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        lab.screenshot(path=artifacts / f"gradient-{language}-{width}.png")
        lab.locator("[data-reset]").click()
        expect(metrics).to_have_text(["1", "1.5", "2.5"])
        page.goto(base + "/challenges/first-regression-2027/")
        if english:
            expect(page.locator("h1")).to_contain_text("Train your first regression model")
            expect(page.locator(".note-body")).to_contain_text("during 2027 (UTC)")
            expect(page.locator(".challenge-source-language")).to_have_count(0)
        page.locator(".gradient-warmup > summary").press("Enter")
        expect(metrics).to_have_text(["1", "1.5", "2.5"])
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-filter", action="store_true")
    parser.add_argument("--prerequisites", action="store_true")
    parser.add_argument("--gradient", action="store_true")
    options = parser.parse_args()
    base = os.environ.get("BROWSER_URL", "http://127.0.0.1:8765").rstrip("/")
    artifacts = Path(os.environ.get("BROWSER_ARTIFACTS", "test-results"))
    artifacts.mkdir(parents=True, exist_ok=True)
    report = artifacts / "discovery.json"
    result = {"passed": False, "https": base.startswith("https://"), "checks": []}
    report.write_text(json.dumps(result))
    with sync_playwright() as playwright:
        browser = launch_chromium(
            playwright, args=launch_arguments(base, os.environ.get("BROWSER_TEST_SPKI", ""))
        )
        try:
            for language in ("zh-hans", "en"):
                for width in (320, 1440):
                    with browser.new_context(
                        locale=language,
                        java_script_enabled=False,
                        viewport={"width": width, "height": 900},
                    ) as context:
                        page = context.new_page()
                        check = {"language": language, "width": width}
                        if os.environ.get("BROWSER_CAUSAL_LAB") == "1":
                            url = base + "/learn/tutorial-causal-mask/?experiment=1"
                            page.goto(url)
                            expect(page.locator(".causal-lab")).to_be_hidden()
                            expect(page.locator(".article-body")).to_contain_text("100")
                            with browser.new_page(
                                locale=language, viewport={"width": width, "height": 900}
                            ) as tab:
                                tab.goto(url)
                                exercise_causal_mask(tab, artifacts, f"{language}-{width}")
                                tab.locator('a[href="/problems/causal-attention/"]').first.click()
                                assert urlsplit(tab.url).path == "/problems/causal-attention/"
                            check["causal_mask"] = True
                        if os.environ.get("BROWSER_FIT_LAB") == "1":
                            check["weighted_fit"] = online_fit(
                                browser, page, base, language, width, artifacts
                            )
                        if os.environ.get("BROWSER_BACKWARD_LAB") == "1":
                            check["backward"] = backward_lesson(
                                browser, base, language, width, artifacts, page
                            )
                        if os.environ.get("BROWSER_INTERACTIVE_TUTORIALS") == "1":
                            check["interactive_tutorials"] = interactive_tutorials(
                                page, base, language, width, artifacts
                            )
                        if os.environ.get("BROWSER_ATTENTION_LAB") == "1":
                            check["attention"] = attention_lesson(
                                browser, base, language, width, artifacts, page
                            )
                        if options.gradient:
                            check["gradient"] = gradient_lesson(
                                browser, base, language, width, artifacts
                            )
                            page.goto(base + "/challenges/first-regression-2027/")
                            page.locator(".gradient-warmup > summary").press("Enter")
                            expect(page.locator(".gradient-warmup > p")).to_contain_text("0.40")
                            expect(page.locator(".gradient-lab")).to_be_hidden()
                            expect(page.locator('a[href*="/tasks/"]')).to_have_count(3)
                            if language == "en":
                                page.locator('a[href$="/tasks/adjust/"]').press("Enter")
                                expect(page.locator("h1")).to_have_text("Adjust the slope")
                                expect(page.locator(".page-heading")).to_contain_text(
                                    "Keep the line through the origin"
                                )
                                assert page.evaluate(
                                    "document.documentElement.scrollWidth <= innerWidth"
                                )
                                page.screenshot(path=artifacts / f"regression-en-{width}.png")
                                switch_language(page, "zh-hans")
                                expect(page.locator("h1")).to_have_text("给直线换一个斜率")
                                switch_language(page, language)
                                expect(page.locator("h1")).to_have_text("Adjust the slope")
                        if options.prerequisites:
                            check["prerequisites"] = prerequisites(
                                page, base, language, width, artifacts
                            )
                        if os.environ.get("BROWSER_CONCEPT_MAP") == "1":
                            check["concept_map"] = check_discovery(
                                browser, page, base, language, width, artifacts
                            )
                        if options.project_filter:
                            check["project_stages"] = project_stages(
                                page, base, language, width, artifacts
                            )
                        if os.environ.get("BROWSER_PRACTICE_READINESS") == "1":
                            check["evaluation"] = practice_readiness(
                                page, base, language, width, artifacts
                            )
                        journey(page, base, language, width, artifacts)
                        result["checks"].append(check)
            result["passed"] = True
        finally:
            browser.close()
            report.write_text(json.dumps(result))


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.ci_diagnostics import run_browser_check

    run_browser_check(main)
