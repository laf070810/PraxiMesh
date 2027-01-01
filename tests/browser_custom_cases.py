"""Own temporary site only. Test private inputs independently of public and formal grades."""

import argparse
import json
import os
import secrets
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from browser_community import delete_account, export_account, register
from browser_editor import fill
from browser_runtime import launch_chromium
from playwright.sync_api import expect, sync_playwright

SOURCE = "def solve(values): return sum(values)"
CASE = '{"args": [[-3, 2]], "expected": 2}'
CHANGED = '{"args": [[-3, 2]], "expected": -1}'


def result(page, action, verdict, *, status=202):
    with page.expect_response(page.url.split("#")[0] + "submit/") as response:
        action.press("Enter")
    assert response.value.status == status
    record = response.value.json()
    expect(page.locator("#run-link")).to_have_attribute("href", record["url"])
    expect(page.locator("#run-feedback")).to_have_attribute("data-outcome", verdict, timeout=90000)
    return record


def check_plain(browser, page, base, artifacts):
    with browser.new_context(
        storage_state=page.context.storage_state(),
        locale="en-US",
        java_script_enabled=False,
        viewport={"width": 320, "height": 780},
    ) as plain:
        plain.add_cookies([{"name": "django_language", "value": "en", "url": base}])
        tab = plain.new_page()
        tab.goto(base + "/problems/sum-positive/")
        tab.locator("#self-test summary").press("Enter")
        case = tab.locator("#custom-case")
        case.fill('{"args": [[]], "expected": }')
        tab.locator("#custom-run").press("Enter")
        expect(tab.locator("#custom-message")).to_contain_text("Check your test JSON")
        expect(tab.locator("#source")).to_have_value(SOURCE)
        case.fill('{"args": [[]], "expected": 0}')
        assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")
        tab.locator("#self-test").screenshot(path=artifacts / "custom-en-320.png")
        tab.locator("#custom-run").press("Enter")
        tab.wait_for_url("**/submissions/*/")
        # With JS off the status page is refreshed explicitly.
        for _ in range(60):
            if tab.locator(".result-panel:not([data-poll-url])").count():
                break
            tab.wait_for_timeout(500)
            tab.reload()
        expect(tab.locator(".result-panel:not([data-poll-url])")).to_contain_text(
            "Only your custom case ran"
        )
        expect(tab.locator(".result-panel h2")).to_have_text("Accepted")
        tab.locator(".self-test-record summary").press("Enter")
        expect(tab.locator(".self-test-record")).to_contain_text('"expected": 0')
        assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth")


def check_phone(browser, page, base, artifacts):
    with browser.new_context(
        storage_state=page.context.storage_state(),
        locale="en-US",
        viewport={"width": 320, "height": 760},
        has_touch=True,
    ) as phone:
        phone.add_cookies([{"name": "django_language", "value": "en", "url": base}])
        tab = phone.new_page()
        tab.goto(base + "/problems/sum-positive/")
        tab.locator("#self-test-link").tap()
        panel = tab.locator("#self-test")
        picker = panel.locator("#custom-example")
        picker.select_option("2")
        reset = panel.locator("#custom-reset")
        expect(reset).to_have_text("Load example")
        reset.press("Enter")
        expect(panel.get_by_label("Argument 1")).to_have_value("[]")
        expect(panel.get_by_label("Expected return value")).to_have_value("0")
        assert panel.evaluate("""p => {
            const bounds = p.getBoundingClientRect();
            const picker = p.querySelector("select").getBoundingClientRect();
            const button = p.querySelector("#custom-reset").getBoundingClientRect();
            const controls = p.querySelectorAll("textarea:not(#custom-case), select, button");
            return p.scrollWidth <= p.clientWidth + 1
                && Math.abs(picker.top - button.top) <= 1 && Math.abs(picker.bottom - button.bottom) <= 1
                && Array.from(controls).every(c => {
                    const r = c.getBoundingClientRect();
                    return !r.width || r.left >= bounds.left && r.right <= bounds.right;
                });
        }""")
        panel.screenshot(path=artifacts / "custom-fields-en-320.png")
        reset.press("Enter")


def journey(browser, page, base, artifacts, *, numpy=True):
    address = base + "/problems/sum-positive/"
    page.goto(address)
    fill(page, SOURCE)
    page.locator("#self-test-link").press("Enter")
    case = page.locator("#custom-case")
    values = page.locator("#custom-fields textarea")
    expect(values).to_have_count(2)
    expect(values.first).to_be_focused()
    original = case.input_value()
    picker = page.locator("#custom-example")
    picker.select_option("2")
    page.locator("#custom-reset").press("Enter")
    expect(values.first).to_have_value("[]")
    expect(values.last).to_have_value("0")
    page.locator("#custom-reset").press("Enter")
    expect(case).to_have_value(original)
    picker.select_option("1")
    # Switching views must leave large integers, 1.0 and delimiters in strings alone.
    toggle = page.locator("#custom-view")
    toggle.press("Enter")
    case.fill('{"expected":1.0,"args":[[9007199254740993, {"a":",]"}]]}')
    toggle.press("Enter")
    expect(values.first).to_have_value('[9007199254740993, {"a":",]"}]')
    expect(values.last).to_have_value("1.0")
    values.first.fill("1, 2")
    page.locator("#custom-run").press("Enter")
    expect(page.locator("#custom-message")).to_contain_text("一个 JSON 值")
    values.first.fill("[-3, 2]")
    values.last.fill("2")
    expect(case).to_have_value(CASE)
    reset = page.locator("#custom-reset")
    reset.press("Enter")
    expect(case).to_have_value(original)
    reset.press("Enter")
    expect(case).to_have_value(CASE)
    run = page.locator("#custom-run")
    received = []

    def lose_reply(route):
        response = route.fetch()
        assert response.status == 202
        received.append(response.json()["id"])
        route.abort()

    page.route(address + "submit/", lose_reply, times=1)
    run.press("Enter")
    expect(page.locator("#custom-message")).to_contain_text("相同的代码和自测数据")
    record = result(page, run, "failed", status=200)
    assert received == [record["id"]]
    expect(page.locator("#run-kind")).to_have_text("自测")
    expect(page.locator("#run-details .answer-values dd")).to_have_text(["2", "-1"])
    page.screenshot(path=artifacts / "custom-editor-zh.png")
    values.last.fill("-1")
    expect(case).to_have_value(CHANGED)
    expect(page.locator("#run-modified")).to_be_visible()
    passed = result(page, run, "passed")
    expect(page.locator("#run-modified")).to_be_hidden()
    # Identical solution, normal public examples and a formal submission both fail.
    public = result(page, page.locator('button[name="mode"][value="run"]'), "failed")
    expect(page.locator("#run-kind")).to_have_text("样例")
    expect(page.locator("#run-details .answer-values dd")).to_have_text(["7", "4"])
    page.locator('button[name="mode"][value="submit"]').press("Enter")
    page.wait_for_url("**/submissions/*/")
    expect(page.locator(".result-panel:not([data-poll-url]) h2")).to_have_text(
        "答案有误", timeout=90000
    )
    expect(page.locator(".self-test-record")).to_have_count(0)
    page.goto(base + record["url"] + "edit/")
    expect(page.locator("#custom-case")).to_have_value(CASE)
    expect(page.locator("#source")).to_have_value(SOURCE)
    check_plain(browser, page, base, artifacts)
    check_phone(browser, page, base, artifacts)
    if numpy:
        page.goto(base + "/problems/numpy-scaled-dot-product-attention/")
        fill(page, "def solve(q, k, v): return [v.mean(axis=0).tolist() for _ in q]")
        page.locator("#self-test-link").press("Enter")
        expect(values).to_have_count(4)
        toggle.press("Enter")
        case.fill('{"args": [[[0], [1]], [[0], [1]], [[2], [6]]], "expected": [[4.0], [5.0]]}')
        toggle.press("Enter")
        expect(values.last).to_have_value("[[4.0], [5.0]]")
        numerical = result(page, run, "failed")
        expect(page.locator("#run-details .answer-values dd")).to_have_text(["5.0", "4.0"])
        page.locator("#run-details .matrix-window summary").press("Enter")
        expect(page.locator("#run-details mark")).to_have_text("5.0")
    # The two published regression examples have different error limits.
    page.goto(base + "/problems/train-linear-model/")
    package = json.loads(
        (Path(__file__).resolve().parents[1] / "content/starter.json").read_bytes()
    )
    regression = next(p for p in package["problems"] if p["id"] == "train-linear-model")
    fill(page, regression["reference"])
    page.locator("#self-test-link").press("Enter")
    picker.select_option("2")
    reset.press("Enter")
    noisy = json.loads(case.input_value())
    assert noisy["limits_from"] == 2 and "thresholds" not in noisy
    relaxed = result(page, run, "passed")
    case.fill(json.dumps({**noisy, "limits_from": 1}, ensure_ascii=False))
    strict = result(page, run, "failed")
    expect(page.locator("#run-details .metric-list")).to_contain_text("MSE")
    history = {r["id"]: r for r in export_account(page, base)["submissions"]}
    counts = {
        mode: sum(row["mode"] == mode for row in history.values())
        for mode in ("custom", "run", "submit")
    }
    assert counts == {"custom": 6 if numpy else 5, "run": 1, "submit": 1}
    assert len(history) == sum(counts.values())
    a, b = (history[item["id"]]["result"]["custom_cases"][0] for item in [relaxed, strict])
    assert a["metrics"] == b["metrics"]
    assert b["thresholds"]["mse"] < a["metrics"]["mse"] <= a["thresholds"]["mse"]
    assert history[record["id"]]["custom_case"] == CASE
    for row in history.values():
        if row["mode"] == "custom":
            assert "custom_cases" in row["result"] and "public_cases" not in row["result"]
            assert row["resource_reservation"]["units"] == 1
            assert row["resource_reservation"]["state"] == "consumed"
    assert history[passed["id"]]["custom_case"] == CHANGED
    assert history[passed["id"]]["verdict"] == "accepted"
    assert history[public["id"]]["mode"] == "run"
    assert "custom_case" not in history[public["id"]]
    if numpy:
        assert history[numerical["id"]]["result"]["custom_cases"][0]["difference"]["path"] == [1, 0]
    assert all(r["verdict"] != "accepted" for r in history.values() if r["mode"] == "submit")
    with browser.new_context() as visitor:
        guest = visitor.new_page()
        guest.goto(address)
        expect(guest.locator("#custom-case")).to_have_count(0)
        assert visitor.request.get(base + record["run_feedback_url"]).status == 401
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--without-numpy", action="store_true", help="For a verified functions-only WASI worker"
    )
    options = parser.parse_args()
    base = os.environ["BROWSER_URL"].rstrip("/")
    if os.environ.get("BROWSER_JUDGE") != "1" or urlsplit(base).hostname != "127.0.0.1":
        raise RuntimeError("Requires the temporary loopback site and a verified worker")
    artifacts = Path(os.environ["BROWSER_ARTIFACTS"])
    with sync_playwright() as pw:
        browser = launch_chromium(pw)
        page = browser.new_context(
            locale="zh-CN", viewport={"width": 1366, "height": 768}
        ).new_page()
        account = {
            "username": "self-test-" + uuid.uuid4().hex[:10],
            "password": secrets.token_urlsafe(32),
            "page": page,
            "created": False,
            "deleted": False,
        }
        errors = []
        page.on("pageerror", lambda e: errors.append(type(e).__name__))
        try:
            register(account, base)
            counts = journey(browser, page, base, artifacts, numpy=not options.without_numpy)
            assert not errors
        finally:
            if account["created"]:
                delete_account(account, base)
            browser.close()
        assert account["deleted"]
        print(
            json.dumps(
                {
                    "jobs": counts,
                    "account_deleted": account["deleted"],
                    "numpy": not options.without_numpy,
                }
            )
        )


if __name__ == "__main__":
    main()
