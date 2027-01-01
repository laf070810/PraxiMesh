"""Inspect the same wrong attention value in the editor, owner report and review."""

import os

from browser_community import expect_login_redirect, export_account
from playwright.sync_api import expect

SOURCE = """def solve(q, k, v):
    # This mistakenly gives every key equal weight for every query.
    return [v.mean(axis=0).tolist() for _ in q]"""
CELL = {"kind": "number", "path": [1, 0], "actual": "4.0"}
EXPECTED = "4.924234314520019"


def inspect_cell(container, *, english=False):
    panel = container.locator(".answer-difference")
    expect(panel).to_have_count(1, timeout=60000)
    expect(panel.locator("p code").first).to_have_text("[1][0]")
    expect(panel.locator(".answer-values dd code")).to_have_text([EXPECTED, "4.0"])
    grid = panel.locator(".matrix-window")
    summary = grid.locator("summary")
    expect(summary).to_have_text(
        "Show nearby expected values" if english else "查看这个位置附近的预期值"
    )
    summary.press("Enter")
    expect(grid.locator("mark")).to_have_text(EXPECTED)
    expect(grid.locator("thead th")).to_have_text(["Row / col" if english else "行 / 列", "0"])
    expect(grid.locator("tbody :is(th, td)")).to_have_text(["0", "4.0", "1", EXPECTED])
    expect(grid.locator(".matrix-errors code")).to_have_text(
        [repr(float(EXPECTED) - 4), repr(float(EXPECTED) * 1e-9)]
    )
    assert panel.evaluate("p => p.scrollWidth <= p.clientWidth + 1")
    for selector in (".answer-values", ".matrix-errors"):
        labels = panel.locator(f"{selector} dt")
        assert labels.count() == 2
    assert panel.evaluate("""p => {
        const left = group => Array.from(p.querySelectorAll(group + ' dd'), cell =>
            cell.getBoundingClientRect().left);
        const values = left('.answer-values');
        return left('.matrix-errors').every((x, i) => Math.abs(x - values[i]) < 1);
    }""")
    return panel


def check_matrix_feedback(page, visitor, base, submit, artifacts, directory):
    from scripts.practice import local_test

    jobs = {}
    for mode in ("run", "submit"):
        result = submit(SOURCE, mode, check_inline=True)
        assert result["verdict"] == "wrong_answer" and result["formal_result"] == (mode == "submit")
        (row,) = result["result"]["public_cases"]
        assert (
            row["difference"] == CELL and row["numerical"]["max_abs_error"] == float(EXPECTED) - 4
        )
        jobs[page.url.rstrip("/").rsplit("/", 1)[1]] = result["result"]
        panel = inspect_cell(page.locator(".result-panel"))
    panel.screenshot(path=artifacts / "attention-matrix-zh.png")
    expect_login_redirect(visitor, base, page.url)
    page.locator('.workspace-links a[href^="/coaching/diagnosis/"]').press("Enter")
    inspect_cell(page.locator("[data-review-steps]"))
    with page.context.browser.new_context(
        java_script_enabled=False,
        storage_state=page.context.storage_state(),
        viewport={"width": 320, "height": 760},
    ) as plain:
        plain.add_cookies([{"name": "django_language", "value": "en", "url": base}])
        tab = plain.new_page()
        tab.goto(page.url)
        panel = inspect_cell(tab.locator("[data-review-steps]"), english=True)
        assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
        panel.screenshot(path=artifacts / "attention-matrix-mobile-en.png")
    exported = {row["id"]: row["result"] for row in export_account(page, base)["submissions"]}
    assert all(exported[key] == result for key, result in jobs.items())
    (directory / "solution.py").write_text(SOURCE)
    local = local_test(directory, os.environ["JUDGE_WASI_BUNDLE"], os.environ["JUDGE_WASI_SHA256"])
    assert local["formal_result"] is False
    assert local["result"]["public_cases"][0]["difference"] == CELL
