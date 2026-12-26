"""Run the CUDA matrix optimization lesson with two real kernels on a disposable site."""

import argparse
import hashlib
import json
import os
import secrets
import sys
import uuid
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import django
from browser_community import (
    delete_account,
    expect_login_redirect,
    export_account,
    launch_arguments,
    register,
)
from browser_drafts import hold_response
from browser_editor import fill
from browser_practice_history import check_history, check_recorded_batches, check_submission_editor
from browser_runtime import launch_chromium
from browser_specialists import wait_finished
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.deploy import atomic_json  # noqa: E402
from scripts.gpu_content_acceptance import verify_editor_charges, verify_result  # noqa: E402
from scripts.practice import TOKEN, Client, validate_package  # noqa: E402

PROBLEM = "cuda-matrix-product"
LESSON = "/learn/tutorial-cuda-matrix-tiling/"
PATH = "/learn/cuda-matrix-optimization-path/"


def retry_after_timeout(page, endpoint, row, report, output):
    """Withhold the first accepted response. Retry only a confirmed delivery."""
    submit = page.locator('button[name="mode"][value="submit"]')
    key = page.locator('[name="submission_key"]')
    assert key.input_value() == row["request_key"]
    with hold_response(page, endpoint, body=True):
        with page.expect_response(endpoint) as sent:
            submit.click()
        assert sent.value.status == 202
        first = sent.value.json()
        row.update(submission_id=str(uuid.UUID(first["id"])), retry="waiting")
        atomic_json(output, report)
        expect(page.locator("#editor-status")).to_contain_text("还没收到确认", timeout=20000)
        expect(submit).to_be_enabled()
    confirm_replay(page, endpoint, row, report, output)


def confirm_replay(page, endpoint, row, report, output):
    """Read the replay before the result page replaces the editor's network context."""
    assert page.locator('[name="submission_key"]').input_value() == row["request_key"]
    row["retry"] = "replaying"
    atomic_json(output, report)
    with hold_response(page, endpoint):
        with page.expect_response(endpoint) as replay:
            page.locator('button[name="mode"][value="submit"]').click()
        assert replay.value.status == 200
        assert replay.value.json()["id"] == row["submission_id"]
    row["retry"] = "same-task"
    atomic_json(output, report)


def run_lab(
    api,
    out,
    browser,
    password,
    username,
    exercise,
    report,
    *,
    check_editor=False,
    check_batches=False,
    check_retry=False,
):
    from core.content import digest

    base = api.origin
    exercise_url = "/problems/" + PROBLEM + "/"
    public = validate_package(api.request("/api/v1/problems/" + PROBLEM + "/"))
    assert public["source_digest"] == digest(exercise)
    with browser.new_context(locale="zh-CN", viewport={"width": 1280, "height": 900}) as ctx:
        page = ctx.new_page()
        account = {"page": page, "username": username, "password": password}
        register(account, base)
        page.goto(base + "/accounts/tokens/")
        page.locator("#id_label").fill("CUDA matrix lab")
        page.locator("#id_days").fill("1")
        page.locator("#id_can_read_results").check()
        page.locator("#id_password").fill(password)
        page.get_by_role("button", name="创建令牌", exact=True).click()
        token = page.locator(".api-token").inner_text()
        assert TOKEN.fullmatch(token)

        page.goto(base + PATH)
        page.locator(f'a[href="{LESSON}"]').click()
        expect(page.locator("h1")).to_have_text("用共享内存分块计算矩阵乘法")
        page.locator(f'a[href="{exercise_url}"]').click()
        expect(page.locator("h1")).to_have_text(exercise["title"])
        sources = {
            "direct": exercise["reference"],
            "tiled": (ROOT / "tests/fixtures/cuda_matrix_tiled.cu").read_text(),
        }
        fingerprint = None
        scores = []
        performances = []
        requests = {}
        for method, source in sources.items():
            fill(page, source)
            row = {
                "method": method,
                "submitted_source_sha256": hashlib.sha256(source.encode()).hexdigest(),
                "mode": "submit",
                "expected_verdict": "accepted",
            }
            if check_retry:
                key = str(uuid.UUID(page.locator('[name="submission_key"]').input_value()))
                assert key not in requests
                row["request_key"] = key
            report["jobs"].append(row)
            atomic_json(out / "result.json", report)
            if check_retry and method == "direct":
                retry_after_timeout(
                    page, base + exercise_url + "submit/", row, report, out / "result.json"
                )
            else:
                page.locator('button[name="mode"][value="submit"]').click()
            page.wait_for_url("**/submissions/*/")
            uid = str(uuid.UUID(page.url.rstrip("/").split("/")[-1]))
            if "submission_id" in row:
                assert row["submission_id"] == uid
            row["submission_id"] = uid
            atomic_json(out / "result.json", report)
            result = wait_finished(api, row["submission_id"], token)
            fingerprint = verify_result(result, exercise, public["version_id"], row, fingerprint)
            if check_retry:
                requests[row["request_key"]] = result
            perf = result["result"]["performance"]
            value = Decimal(str(perf["median_batch_ms"])).quantize(Decimal("0.001"), ROUND_HALF_UP)
            row.update(
                formal=result["formal_result"],
                correct=result["result"]["passed"],
                total=result["result"]["total"],
                fingerprint=fingerprint,
                median_batch_ms=perf["median_batch_ms"],
                displayed_ms=str(value),
            )
            scores.append(value)
            atomic_json(out / "result.json", report)
            # The API and the browser observe the same job independently. Wait
            # for the result page's final reload before navigating away.
            expect(page.locator(".result-panel:not([data-poll-url])")).to_be_visible(timeout=30000)
            if check_batches:
                check_recorded_batches(page, perf)
                performances.append(perf)
                row["samples_ms"] = perf["samples_ms"]
                atomic_json(out / "result.json", report)
            page.goto(base + exercise_url)

        first, second = report["jobs"]
        assert first["submitted_source_sha256"] != second["submitted_source_sha256"]
        if check_retry:
            with ctx.new_page() as profile:
                exported = export_account(profile, base)
            verify_editor_charges(exported, requests)
            assert (
                len(exported["drafts"]) == 1 and exported["drafts"][0]["source"] == sources["tiled"]
            )
            report["editor_retry_verified"] = True
            atomic_json(out / "result.json", report)
        comparison = check_history(
            page,
            base,
            PROBLEM,
            first["submission_id"],
            second["submission_id"],
            [str(value) for value in scores],
            1280,
        )
        if check_batches:
            expect(page.locator(".same-source")).to_have_count(0)
            check_recorded_batches(page, *performances)
            report["compared_batches_verified"] = True
        difference = scores[1] - scores[0]
        if difference:
            expect(page.locator("main")).to_contain_text(f"{abs(difference)} ms")
        else:
            expect(page.locator("main")).to_contain_text("0.001 ms 的显示精度下相同")
        page.screenshot(path=out / "comparison.png", full_page=True)
        if check_editor:
            check_submission_editor(
                page, base, PROBLEM, first["submission_id"], sources[first["method"]]
            )
            expect(page.locator("#source")).to_have_value(sources[second["method"]])
            report["reopened_first_kernel_and_retained_second_draft"] = True
        for row in report["jobs"]:
            page.goto(base + comparison)
            page.locator(f'.timing-pair a[href="/submissions/{row["submission_id"]}/"]').click()
            assert page.locator("pre.source-view code").text_content() == sources[row["method"]]

        with browser.new_context(locale="en", viewport={"width": 320, "height": 800}) as guest:
            visitor = guest.new_page()
            visitor.goto(base + PATH)
            visitor.locator(f'a[href="{LESSON}"]').click()
            expect(visitor.locator("h1")).to_have_text("Tile a matrix product in shared memory")
            assert visitor.evaluate("document.documentElement.scrollWidth <= innerWidth")
            expect_login_redirect(visitor, base, base + comparison)
        report.update(private_comparison=True, displayed_difference_ms=str(difference))
        atomic_json(out / "result.json", report)
        delete_account(account, base)
        assert account["deleted"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--allow-local-http", action="store_true")
    parser.add_argument("--ca-file")
    parser.add_argument(
        "--check-editor-retry",
        action="store_true",
        help="Delay the first confirmation, retry it, and verify both GPU charges.",
    )
    parser.add_argument(
        "--check-batch-times",
        action="store_true",
        help="Compare every measured batch on a site with private batch tables.",
    )
    parser.add_argument("--isolated-test-site", required=True, action="store_true")
    parser.add_argument(
        "--check-submission-editor",
        action="store_true",
        help="Also reopen the first graded kernel.",
    )
    args = parser.parse_args()
    api = Client(args.server, allow_local_http=args.allow_local_http, ca_file=args.ca_file)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "praximesh.settings")
    django.setup()
    data = json.loads((ROOT / "content/candidates/cuda.json").read_bytes())
    exercise = next(problem for problem in data["problems"] if problem["id"] == PROBLEM)
    args.output.mkdir(mode=0o700)
    report = {"passed": False, "problem": PROBLEM, "jobs": []}
    atomic_json(args.output / "result.json", report)
    account = {
        "username": "cuda-lab-" + uuid.uuid4().hex[:12],
        "password": secrets.token_urlsafe(36),
    }
    # Retain access to this synthetic account when observation fails mid-submission.
    credentials = args.output / "account.private.json"
    atomic_json(credentials, account)
    with sync_playwright() as playwright:
        browser = launch_chromium(
            playwright, args=launch_arguments(api.origin, os.getenv("BROWSER_TEST_SPKI", ""))
        )
        try:
            run_lab(
                api,
                args.output,
                browser,
                **account,
                exercise=exercise,
                report=report,
                check_editor=args.check_submission_editor,
                check_batches=args.check_batch_times,
                check_retry=args.check_editor_retry,
            )
        finally:
            browser.close()
    report.update(passed=True, synthetic_account_deleted=True)
    atomic_json(args.output / "result.json", report)
    credentials.unlink()


if __name__ == "__main__":
    main()
