"""Keep an editor open across GPU recovery on a disposable, CPU-ready site."""

import argparse
import os
import secrets
import sys
import time
import uuid
from pathlib import Path

from browser_community import delete_account, export_account, launch_arguments, register
from browser_editor import fill
from browser_run_feedback import open_run_record
from browser_runtime import launch_chromium
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.deploy import atomic_json  # noqa: E402
from scripts.practice import origin  # noqa: E402

PROBLEMS = ("cuda-vector-add", "cuda-matrix-product")


def check_catalog(browser, base, output, *, ready):
    selected = "1" if ready else "0"
    for language, width, message in (
        (
            "en",
            320,
            "Evaluation is ready." if ready else "CUDA evaluation is temporarily unavailable.",
        ),
        ("zh-CN", 1366, "评测已就绪。" if ready else "CUDA 评测暂不可用。"),
    ):
        with browser.new_context(
            locale=language, java_script_enabled=False, viewport={"width": width, "height": 860}
        ) as context:
            page = context.new_page()
            page.goto(base + "/practice/?language=cuda&max_gpu_seconds=180")
            form = page.locator("form.filters")
            status = form.locator('select[name="ready"]')
            status.select_option(selected)
            form.get_by_role("searchbox").press("Enter")
            rows = page.locator("a.problem-row")
            expect(status).to_have_value(selected)
            expect(rows).to_have_count(2)
            for slug in PROBLEMS:
                path = f"/problems/{slug}/"
                expect(
                    page.locator(f'a.problem-row[href="{path}"] .evaluation-status')
                ).to_have_text(message)
                response = page.request.get(
                    base + path + "readiness/",
                    headers={"Accept-Language": language},
                    max_redirects=0,
                )
                assert response.status == 200 and "no-store" in response.headers["cache-control"]
                state = response.json()
                assert state["available"] is ready and state["message"] == message
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.locator(".problem-list").screenshot(path=output / f"cuda-{selected}-{width}.png")
            status.select_option("0" if ready else "1")
            form.get_by_role("searchbox").press("Enter")
            expect(rows).to_have_count(0)
            page.locator("main .empty a").press("Enter")
            expect(status).to_have_value("")
            expect(form.locator('[name="language"]')).to_have_value("cuda")
            expect(form.locator('[name="max_gpu_seconds"]')).to_have_value("180")
            expect(rows).to_have_count(2)
            page.goto(base + "/practice/?ready=1&q=sum-positive")
            expect(rows).to_have_attribute("href", "/problems/sum-positive/")


def gpu_online(page, base, *, timeout=5000):
    response = page.request.get(base + "/health/", timeout=timeout, max_redirects=0)
    assert response.status == 200
    health = response.json()
    assert health["status"] == "ok" and health["evaluation"] == "available"
    assert health["gpu_evaluation"] in ("available", "unavailable")
    return health["gpu_evaluation"] == "available"


def run_cpu_example(page, base):
    page.goto(base + "/practice/?ready=1&q=sum-positive")
    page.locator('a.problem-row[href="/problems/sum-positive/"]').press("Enter")
    source = "def solve(values):\n    return sum(x for x in values if x > 0)\n"
    fill(page, source)
    page.get_by_role("button", name="运行样例", exact=True).click()
    open_run_record(page)
    expect(page.get_by_role("heading", name="通过", exact=True)).to_be_visible(timeout=180000)
    expect(page.get_by_text("本次只运行公开样例，不计入正式完成状态。", exact=True)).to_be_visible()
    assert not gpu_online(page, base)
    return source


def recheck(page, address, *, ready):
    with page.expect_response(address + "readiness/") as reply:
        page.get_by_role("button", name="重新检查评测状态").press("Enter")
    response = reply.value
    assert response.request.method == "GET" and response.request.post_data is None
    assert response.status == 200 and response.json()["available"] is ready
    assert (
        str(response.json()["version_id"])
        == page.locator('#editor-form [name="version"]').input_value()
    )
    expect(page.locator("#judge-message")).to_have_text(
        "评测已就绪。" if ready else "CUDA 评测暂不可用。"
    )
    for mode in ("run", "submit"):
        button = page.locator(f'button[name="mode"][value="{mode}"]')
        if ready:
            expect(button).to_be_enabled()
        else:
            expect(button).to_be_disabled()


def run(browser, base, output, wait_ready):
    report = output / "result.json"
    atomic_json(report, {"passed": False, "phase": "preflight"})
    context = browser.new_context(locale="zh-CN", accept_downloads=True)
    page = context.new_page()
    assert not gpu_online(page, base), "Begin while only GPU evaluation is unavailable."
    address = base + f"/problems/{PROBLEMS[0]}/"
    initial = page.request.get(
        address + "readiness/", headers={"Accept-Language": "zh-hans"}, max_redirects=0
    )
    assert initial.status == 200
    if initial.json()["message"] != "CUDA 评测暂不可用。":
        raise RuntimeError("Use a CUDA site with its original GPU worker stopped.")
    check_catalog(browser, base, output, ready=False)
    account = {
        "username": "gpu-ready-" + uuid.uuid4().hex[:12],
        "password": secrets.token_urlsafe(32),
    }
    private = output / "account.private.json"
    atomic_json(private, account)
    account["page"] = page
    register(account, base)
    atomic_json(report, {"passed": False, "phase": "cpu-example"})
    cpu_source = run_cpu_example(page, base)
    page.goto(address)
    saved = "// CUDA 草稿\n"
    pending = saved + "// 等待评测恢复\n"
    fill(page, saved)
    with page.expect_response(address + "draft/") as draft:
        page.keyboard.press("Control+s")
    assert draft.value.status == 200
    expect(page.locator("#editor-status")).to_have_text("草稿已私密保存")
    fill(page, pending)
    key = page.locator('[name="submission_key"]').input_value()
    recheck(page, address, ready=False)
    expect(page.locator("#source")).to_have_value(pending)
    atomic_json(report, {"passed": False, "phase": "waiting-for-gpu"})
    print("Draft saved. Recover the original GPU worker on this test site.", flush=True)
    deadline = time.monotonic() + wait_ready
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("GPU evaluation did not return within the observation window")
        if gpu_online(page, base, timeout=min(5000, remaining * 1000)):
            break
        time.sleep(min(5, max(0, deadline - time.monotonic())))
    recheck(page, address, ready=True)
    expect(page.locator("#source")).to_have_value(pending)
    expect(page.locator("#editor-status")).to_have_text("尚未保存")
    expect(page.locator('[name="submission_key"]')).to_have_value(key)
    check_catalog(browser, base, output, ready=True)
    # Export and deletion must not navigate the tab holding the unsaved edit.
    account["page"] = context.new_page()
    data = export_account(account["page"], base)
    (job,) = data["submissions"]
    assert (job["problem"], job["mode"], job["verdict"]) == ("sum-positive", "run", "accepted")
    assert job["source"] == cpu_source
    assert data["gpu_budget"]["reserved"] == data["gpu_budget"]["consumed"] == 0
    assert len(data["drafts"]) == 2
    assert {draft["version__problem_id"]: draft["source"] for draft in data["drafts"]} == {
        "sum-positive": cpu_source,
        PROBLEMS[0]: saved,
    }
    delete_account(account, base)
    private.unlink()
    context.close()
    atomic_json(
        report,
        {
            "passed": True,
            "phase": "complete",
            "problems": list(PROBLEMS),
            "cpu_run_accepted": True,
            "saved_draft_preserved": True,
            "unsaved_edit_preserved": True,
            "gpu_submissions": 0,
            "gpu_seconds_used": 0,
            "account_deleted": True,
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--wait-ready", type=int, default=1800)
    parser.add_argument("--allow-local-http", action="store_true")
    parser.add_argument("--isolated-test-site", action="store_true", required=True)
    args = parser.parse_args()
    if not 1 <= args.wait_ready <= 86400:
        parser.error("--wait-ready must be between 1 and 86400 seconds")
    if not __debug__:
        parser.error("Browser checks require Python assertions.")
    base = origin(args.server, args.allow_local_http)
    args.output.mkdir(mode=0o700)
    with sync_playwright() as pw:
        browser = launch_chromium(
            pw, args=launch_arguments(base, os.getenv("BROWSER_TEST_SPKI", ""))
        )
        try:
            run(browser, base, args.output, args.wait_ready)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
