"""Exercise the private coverage table with native links and real submissions."""

import re
from urllib.parse import parse_qs, urlsplit

from browser_community import expect_login_redirect
from playwright.sync_api import expect


def coverage_tab(page, base, language, width):
    tab = page.context.browser.new_page(
        storage_state=page.context.storage_state(),
        locale=language,
        java_script_enabled=False,
        viewport={"width": width, "height": 910},
    )
    tab.context.add_cookies([{"name": "django_language", "value": language, "url": base}])
    tab.goto(base + "/me/")
    tab.locator('main a[href="/learning/progress/"]').press("Enter")
    expect(tab.locator("h1")).to_have_text("Practice coverage" if language == "en" else "练习分布")
    return tab


def fits(tab):
    # Fragment navigation can finish before the new stylesheet has been applied.
    expect(tab.locator(".coverage-cell").first).to_have_css("display", "grid")
    expect(tab.locator(".progress-filters")).to_have_css("display", re.compile(r"^(grid|flex)$"))
    problems = tab.evaluate("""() => {
        const controls = [...document.querySelectorAll('#coverage table a, #records .progress-filters a')];
        const issues = [];
        if (!controls.length || document.documentElement.scrollWidth > innerWidth)
            issues.push('viewport');
        for (const el of controls) {
            const rect = el.getBoundingClientRect();
            if (rect.width < 40 || rect.height < 44 || el.scrollWidth > el.clientWidth + 1 ||
                rect.left < 0 || rect.right > innerWidth + 1)
                issues.push([el.textContent.trim(), rect.width, rect.height]);
        }
        return issues;
    }""")
    assert not problems, (tab.viewport_size, problems)


def check_layout(page, base, artifacts):
    for language, width in (("en", 320), ("zh-hans", 1366)):
        with coverage_tab(page, base, language, width) as tab:
            for size in (320, 375, 700, 701, 768, 960, 1024, 1366):
                tab.set_viewport_size({"width": size, "height": 910})
                fits(tab)
            tab.set_viewport_size({"width": width, "height": 910})
            py = tab.locator('[data-type="python-function-v1"]')
            expect(py.locator("td a")).to_have_count(3)
            py.locator('[data-level="基础"] a').press("Enter")
            expect(tab.locator("#records")).to_be_in_viewport()
            expect(tab.locator("#records-heading")).to_contain_text(
                "Foundational" if language == "en" else "基础"
            )
            tab.locator('.progress-filters [data-state="new"]').press("Enter")
            expect(tab.locator(".practice-record")).to_have_count(10)
            first = set(
                tab.locator(".practice-record").evaluate_all(
                    "rows=>rows.map(r=>r.dataset.exercise)"
                )
            )
            tab.locator("#records .pagination a").last.press("Enter")
            assert parse_qs(urlsplit(tab.url).query) == {
                "page": ["2"],
                "state": ["new"],
                "evaluator": ["python-function-v1"],
                "difficulty": ["基础"],
            }
            assert first.isdisjoint(
                tab.locator(".practice-record").evaluate_all(
                    "rows=>rows.map(r=>r.dataset.exercise)"
                )
            )
            fits(tab)
            tab.locator('a[href="#coverage"]').press("Enter")
            expect(tab.locator("#coverage")).to_be_in_viewport()
            tab.locator("#coverage").screenshot(path=artifacts / f"coverage-level-{language}.png")
            py.locator("th a").press("Enter")
            assert parse_qs(urlsplit(tab.url).query) == {"evaluator": ["python-function-v1"]}
            tab.locator('thead [data-level="入门"] a').press("Enter")
            assert parse_qs(urlsplit(tab.url).query) == {"difficulty": ["入门"]}


def check_outcomes(page, base, artifacts, *, old, new, retry=False):
    slug, kind, level, state = (
        ("sum-positive", "python-function-v1", "入门", "retry")
        if retry
        else ("numpy-scaled-dot-product-attention", "python-numpy-function-v1", "进阶", "corrected")
    )
    compare = old + "diff/" + new.rstrip("/").split("/")[-1] + "/"
    for language, width in (("zh-hans", 1366), ("en", 320)):
        with coverage_tab(page, base, language, width) as tab:
            cell = tab.locator(f'tr[data-type="{kind}"] td[data-level="{level}"] a')
            expect(cell.locator("progress")).to_have_attribute("value", "1")
            if not retry:
                expect(cell.locator(".coverage-count")).to_have_text("1 / 1")
            fits(tab)
            tab.screenshot(path=artifacts / f"coverage-{state}-{language}.png", full_page=True)
            cell.press("Enter")
            expect(tab.locator("#records")).to_be_in_viewport()
            filters = tab.locator(".progress-filters")
            for key in ("completed", state):
                expect(filters.locator(f'[data-state="{key}"] span')).to_have_text("1")
            filters.locator(f'[data-state="{state}"]').press("Enter")
            expect(tab.locator(".practice-record")).to_have_count(1)
            card = tab.locator(f'[data-exercise="{slug}"]')
            expect(card.locator(".coverage-compare")).to_have_attribute("href", compare)
            expect(card.locator(".record-links a:has(time)").first).to_have_attribute("href", new)
            expect(card.locator(".record-links a:has(time)").last).to_have_attribute("href", old)
            fits(tab)
            tab.locator("#records").screenshot(path=artifacts / f"group-{state}-{language}.png")
            card.locator(".coverage-compare").press("Enter")
            expect(tab).to_have_url(base + compare)
            expect(tab.locator(".diff-remove code").first).to_be_visible()
            expect(tab.locator(".diff-add code").first).to_be_visible()


def check_pending(page, base, *, wrong):
    with coverage_tab(page, base, "en", 320) as tab:
        cell = tab.locator('tr[data-type="python-numpy-function-v1"] td[data-level="进阶"] a')
        expect(cell.locator("progress")).to_have_attribute("value", "0")
        expect(cell.locator("small")).to_have_count(int(wrong))
        if wrong:
            expect(cell).to_contain_text("1 in progress")
        fits(tab)
        cell.press("Enter")
        for key, number in (("new", not wrong), ("attempted", wrong), ("completed", False)):
            expect(tab.locator(f'.progress-filters [data-state="{key}"] span')).to_have_text(
                str(int(number))
            )


def check_private_runs(page, base, artifacts, formal):
    """Six custom cases, one Run and one failed Submit should give one attempted exercise."""
    with coverage_tab(page, base, "en", 320) as tab:
        filters = tab.locator(".progress-filters")
        expect(filters.locator('[data-state="completed"] span')).to_have_text("0")
        attempted = filters.locator('[data-state="attempted"]')
        expect(attempted.locator("span")).to_have_text("1")
        attempted.press("Enter")
        expect(tab.locator(".practice-record")).to_have_count(1)
        card = tab.locator('[data-exercise="sum-positive"]')
        expect(card.locator(".record-links a:has(time)")).to_have_attribute(
            "href", f"/submissions/{formal}/"
        )
        expect(card.locator(".coverage-compare")).to_have_count(0)
        fits(tab)
        tab.locator("#records").screenshot(path=artifacts / "group-after-self-tests-en.png")


def check_correction(page, visitor, base, failed, artifacts):
    expect_login_redirect(visitor, base, base + "/learning/progress/")
    check_outcomes(page, base, artifacts, old=urlsplit(failed).path, new=urlsplit(page.url).path)
