"""Direct Practice, numerical feedback, real grading, private drafts, and local public tests."""

import argparse
import json
import os
import secrets
import stat
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from browser_community import delete_account, expect_login_redirect, launch_arguments, register
from browser_concept_map import check_passes
from browser_editor import fill
from browser_plan_progress import exercise_plan, plan_result
from browser_run_feedback import open_run_record
from browser_runtime import launch_chromium
from browser_specialists import wait_finished
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.practice import Client, download, local_test  # noqa: E402


def check_guest_readiness(visitor, url, source, available):
    with visitor.expect_response(url + "readiness/") as result:
        visitor.get_by_role("button", name="Recheck status").press("Enter")
    response = result.value
    assert response.request.method == "GET" and response.request.post_data is None
    assert response.status == 200 and response.json()["available"] is available
    expected = (
        "Evaluation is ready." if available else "NumPy evaluation is temporarily unavailable."
    )
    expect(visitor.locator("#judge-message")).to_have_text(expected)
    expect(visitor).to_have_url(url)
    expect(visitor.locator("#source")).to_have_value(source)
    expect(visitor.locator("#editor-status")).to_have_text("Unsaved changes")
    expect(visitor.locator('button[name="mode"]')).to_have_count(0)
    expect(visitor.locator(".editor-actions [data-editor-auth]")).to_be_visible()


def check_readiness(page, visitor, base, path, directory, source):
    directory = directory.resolve(strict=True)
    assert directory.parent == Path(tempfile.gettempdir()).resolve()
    assert (
        directory.name.startswith("praximesh-browser-") and directory.stat().st_uid == os.getuid()
    )
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    assert os.environ.get("DATABASE_URL") == "" and os.environ["PRAXIMESH_MODE"] == "local"
    assert Path(os.environ["SQLITE_PATH"]).resolve(strict=True) == directory / "app.sqlite3"
    assert urlsplit(base).hostname == "127.0.0.1" and urlsplit(base).scheme == "http"
    token = str(uuid.uuid4())

    def admission(action):
        result = subprocess.check_output(
            [sys.executable, str(ROOT / "manage.py"), "judge_admission", action, "--token", token],
            cwd=ROOT,
        )
        return json.loads(result)["admission"]

    button = page.get_by_role("button", name="重新检查评测状态")
    submit = page.locator('button[name="mode"][value="submit"]')
    expect(submit).to_be_enabled()
    fill(page, source)
    native = page.context.browser.new_page(
        locale="en-US",
        java_script_enabled=False,
        storage_state=page.context.storage_state(),
        viewport={"width": 320, "height": 800},
    )
    native.goto(base + path)
    native_source = "\n# 未保存 🧮  \n" + source + "\n"
    native.locator("#source").fill(native_source)
    native_submit = native.locator('button[name="mode"][value="submit"]')
    expect(native_submit).to_be_enabled()
    assert admission("pause") == "paused"
    try:
        visitor.goto(base + path)
        guest_source = "# Unsaved guest work 🧮"
        fill(visitor, guest_source)
        check_guest_readiness(visitor, base + path, guest_source, False)
        visitor.locator(".cm-content").press("Control+End")
        visitor.keyboard.insert_text(" more")
        with native.expect_response(base + path + "submit/") as declined:
            native_submit.press("Enter")
        assert declined.value.status == 503
        expect(native.locator("#editor-status")).to_contain_text("temporarily unavailable")
        expect(native_submit).to_be_disabled()
        expect(native.locator("#source")).to_have_value(native_source)
        # The native 503 replaces the whole document. The textarea and disabled
        # button can be present while the browser is still loading the stylesheet.
        native.wait_for_load_state("load")
        layout = native.evaluate("""() => ({
            page: document.documentElement.scrollWidth, viewport: innerWidth,
            editor: document.querySelector('#editor-panel').clientWidth,
        })""")
        assert layout["page"] <= layout["viewport"] + 1, layout
        native.locator('button[data-action="draft"]').press("Enter")
        expect(native).to_have_url(base + path)
        expect(native.locator("#source")).to_have_value(native_source)
        native.goto(base + "/practice/?library=numpy&supported=1&ready=0")
        expect(native.locator("a.problem-row")).to_have_attribute("href", path)
        expect(native.locator(".evaluation-status")).to_have_text(
            "NumPy evaluation is temporarily unavailable."
        )
        native.goto(base + "/practice/?library=numpy&ready=1")
        expect(native.locator("a.problem-row")).to_have_count(0)
        with page.expect_response(base + path + "submit/") as rejected:
            page.locator('button[name="mode"][value="run"]').click()
        assert rejected.value.status == 503
        expect(submit).to_be_disabled()
        expect(page.locator("#source")).to_have_value(source)
        with page.expect_response(base + path + "readiness/") as pending:
            button.press("Enter")
        assert pending.value.request.method == "GET" and pending.value.request.post_data is None
        assert pending.value.json()["available"] is False
        expect(page.locator("#judge-message")).to_have_text("NumPy 评测暂不可用。")
        readiness_url = base + path + "readiness/"
        page.route(readiness_url, lambda route: route.abort())
        try:
            button.press("Enter")
            expect(page.locator("#judge-message")).to_have_text(
                "暂时无法核对评测状态，请稍后重试。"
            )
            expect(submit).to_be_disabled()
        finally:
            page.unroute(readiness_url)
    finally:
        assert admission("resume") == "open"
        native.close()
    check_guest_readiness(visitor, base + path, guest_source + " more", True)
    visitor.locator(".cm-content").press("ControlOrMeta+z")
    expect(visitor.locator("#source")).to_have_value(guest_source)
    button.press("Enter")
    expect(submit).to_be_enabled()
    expect(page.locator("#judge-message")).to_have_text("评测已就绪。")
    listing = page.context.new_page()
    try:
        listing.goto(base + "/practice/?library=numpy&ready=1")
        expect(listing.locator("a.problem-row")).to_have_attribute("href", path)
        expect(listing.locator(".evaluation-status")).to_have_text("评测已就绪。")
    finally:
        listing.close()
    expect(page.locator("#source")).to_have_value(source)
    expect(page.locator("#editor-status")).to_have_text("尚未保存")
    save = page.get_by_role("button", name="保存草稿", exact=True)
    if os.environ.get("BROWSER_DRAFT_CONFLICTS") == "1":
        # The native page saved while the original tab was waiting for the worker.
        with page.expect_response(base + path + "draft/") as changed:
            save.click()
        assert changed.value.status == 409
        conflict = page.locator("#draft-conflict")
        conflict.locator("summary").press("Enter")
        assert conflict.locator("code").text_content() == native_source
        expect(page.locator("#source")).to_have_value(source)
        conflict.locator('[name="replace_draft"]').click()
        expect(conflict).to_be_hidden()
    else:
        save.click()
    expect(page.locator("#editor-status")).to_have_text("草稿已私密保存")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--temporary-site", type=Path)
    options = parser.parse_args()
    if os.environ.get("BROWSER_JUDGE") != "1":
        raise RuntimeError("An actual NumPy-capable worker is required.")
    base = os.environ["BROWSER_URL"].rstrip("/")
    api = Client(
        base, ca_file=os.environ.get("BROWSER_CA_FILE"), allow_local_http=base.startswith("http://")
    )
    artifact = Path(os.environ["BROWSER_ARTIFACTS"]) / "numpy-browser.json"
    exercise = json.loads((ROOT / "content/candidates/numpy-attention.json").read_text())[
        "problems"
    ][0]
    slug = exercise["id"]
    marker = "private-numpy-" + uuid.uuid4().hex
    answer = exercise["reference"] + "\n# " + marker
    report = {"passed": False, "jobs": []}
    with tempfile.TemporaryDirectory(prefix="px-numpy-browser-") as tmp, sync_playwright() as pw:
        browser = launch_chromium(
            pw, args=launch_arguments(base, os.environ.get("BROWSER_TEST_SPKI", ""))
        )
        context = browser.new_context(locale="zh-CN", viewport={"width": 1280, "height": 900})
        page = context.new_page()
        visitor = browser.new_context(
            locale="en-US", viewport={"width": 320, "height": 800}
        ).new_page()
        account = {
            "username": "attention-" + uuid.uuid4().hex[:12],
            "password": secrets.token_urlsafe(36),
            "page": page,
            "created": False,
            "deleted": False,
        }
        errors = []
        page.on("pageerror", lambda err: errors.append(type(err).__name__))
        try:
            register(account, base)
            page.goto(base + "/accounts/tokens/")
            page.locator("#id_label").fill("Numerical practice acceptance")
            page.locator("#id_days").fill("1")
            page.locator("#id_can_read_results").check()
            page.locator("#id_password").fill(account["password"])
            page.get_by_role("button", name="创建令牌", exact=True).click()
            token = page.locator(".api-token").inner_text()
            assert token.startswith("pm_")
            page.goto(base + "/practice/")
            filters = page.locator('form:has(select[name="domain"])')
            for name, value in {
                "domain": "deep-learning",
                "topic": "attention-mechanisms",
                "language": "python",
                "library": "numpy",
                "supported": "1",
            }.items():
                filters.locator(f'select[name="{name}"]').select_option(value)
            filters.locator("button").first.click()
            expect(page.locator(".problem-row")).to_have_count(1)
            page.locator(".problem-row").click()
            expect(page.get_by_role("heading", level=1)).to_have_text(exercise["title"])
            path = "/problems/" + slug + "/"
            assert page.url.endswith(path)
            # The actor reaches the editor before visiting Learn.
            visitor.goto(base + path)
            expect(visitor.locator("h1")).to_have_text("Scaled dot-product attention with NumPy")
            assert marker not in visitor.locator("main").inner_text()
            assert visitor.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            report["direct_filter"] = True
            report["english_mobile"] = True
            if options.temporary_site:
                check_readiness(page, visitor, base, path, options.temporary_site, answer)
                report["guest_readiness_pause_resume"] = True
                report["readiness_preserved_unsaved_source"] = True
                report["practice_readiness_pause_resume"] = True
                report["native_rejection_and_draft"] = True

            def submit(source, mode, *, editor_url=None, check_inline=False):
                page.goto(editor_url or base + path)
                fill(page, source)
                page.locator(f'button[name="mode"][value="{mode}"]').click()
                if mode == "run":
                    if check_inline:
                        from browser_matrix_feedback import inspect_cell

                        inspect_cell(page.locator("#run-details"))
                    open_run_record(page)
                page.wait_for_url("**/submissions/*/")
                identity = page.url.rstrip("/").rsplit("/", 1)[1]
                result = wait_finished(api, identity, token)
                assert not any(
                    case["name"] in str(result) for case in exercise["tests"] if not case["public"]
                )
                assert marker not in str(result)
                report["jobs"].append(
                    {
                        "id": identity,
                        "mode": mode,
                        "verdict": result["verdict"],
                        "formal": result["formal_result"],
                    }
                )
                expect(page.locator(".result-panel:not([data-poll-url])")).to_be_visible(
                    timeout=30000
                )
                return result

            plan = None
            if os.environ.get("BROWSER_PLAN_PROGRESS") == "1":
                plan = exercise_plan(page, base, path, artifact.parent)
            public = submit(answer, "run")
            if os.environ.get("BROWSER_CONCEPT_MAP") == "1":
                check_passes(page, base, passed=False)
            if plan:
                expect(page.locator("[data-plan-progress]")).to_have_count(0)
            assert (
                public["verdict"] == "accepted"
                and public["result"]["total"] == 2
                and not public["formal_result"]
            )
            page.goto(base + path)
            expect(page.locator("#source")).to_have_value(answer)
            visitor.reload()
            assert marker not in visitor.locator("#source").input_value()
            if os.environ.get("BROWSER_PRACTICE_COVERAGE") == "1":
                from browser_coverage import check_pending

                check_pending(page, base, wrong=False)
            wrong_source = "import numpy as np\n\ndef solve(q, k, v):\n    return q @ k.T"
            wrong = submit(wrong_source, "submit")
            assert wrong["verdict"] == "wrong_answer" and wrong["formal_result"]
            diag = wrong["result"]["public_cases"][0]["numerical"]
            assert diag == {
                "expected_shape": [2, 1],
                "returned_shape": [2, 2],
                "max_abs_error": None,
            }
            expect(page.locator(".metric-list").first).to_contain_text("2 × 1")
            expect(page.locator(".metric-list").first).to_contain_text("2 × 2")
            private_url = page.url
            if os.environ.get("BROWSER_PRACTICE_COVERAGE") == "1":
                check_pending(page, base, wrong=True)
            if plan:
                plan_result(page, base, plan, passed=False, artifacts=artifact.parent)
            if os.environ.get("BROWSER_CONCEPT_MAP") == "1":
                check_passes(page, base, passed=False)
            expect_login_redirect(visitor, base, private_url)
            if os.environ.get("BROWSER_REVIEW_STEPS") == "1":
                from browser_review_steps import check_warmup

                check_warmup(page, base, private_url, artifact.parent)
                report["review_warmup"] = True
            page.locator(f'main a[href="{path}"]').click()
            page.locator('main a[href="/learn/scaled-dot-product-attention/"]').click()
            page.locator('main a.card[href="/learn/tutorial-attention-shapes/"]').click()
            expect(page.locator("main")).to_contain_text("1001")
            page.locator(f'.exercise-links a[href="{path}"]').click()
            expect(page.locator("h1")).to_have_text(exercise["title"])
            report["tutorial_round_trip"] = True
            accepted = submit(answer, "submit")
            if os.environ.get("BROWSER_PRACTICE_COVERAGE") == "1":
                from browser_coverage import check_correction

                check_correction(page, visitor, base, private_url, artifact.parent)
                report["practice_coverage"] = True
            if os.environ.get("BROWSER_PRACTICE_CALENDAR") == "1":
                from browser_practice_calendar import check_calendar

                check_calendar(page, visitor, base, private_url, artifact.parent)
                report["practice_calendar"] = True
            assert accepted["verdict"] == "accepted" and accepted["formal_result"]
            assert accepted["result"]["passed"] == accepted["result"]["total"] == 7
            if plan:
                plan_result(page, base, plan, passed=True, artifacts=artifact.parent)
                report["learning_plan_progress"] = True
            if os.environ.get("BROWSER_CONCEPT_MAP") == "1":
                check_passes(page, base, passed=True, artifacts=artifact.parent)
                report["concept_map"] = True
            if os.environ.get("BROWSER_REVIEW_STEPS") == "1":
                from browser_review_steps import check_comparison

                check_comparison(
                    page, base, private_url, path, wrong_source, answer, artifact.parent
                )
                report["review_return"] = True
            if options.temporary_site:
                page.goto(private_url)
                page.get_by_role("link", name="编辑这次提交的代码").press("Enter")
                expect(page.locator("#source")).to_have_value(wrong_source)
                edit_url = page.url
                assert edit_url == private_url + "edit/"
                expect_login_redirect(visitor, base, edit_url)
                page.get_by_role("link", name="返回题目", exact=True).press("Enter")
                expect(page.locator("#source")).to_have_value(answer)
                retried = submit(answer + "\n# second attempt", "run", editor_url=edit_url)
                assert retried["verdict"] == "accepted" and not retried["formal_result"]
                page.goto(edit_url)
                expect(page.locator("#source")).to_have_value(wrong_source)
                report["reopened_submission_retained_source_and_draft"] = True
            page.goto(base + "/practice/?state=completed&domain=deep-learning")
            expect(page.locator(".problem-row")).to_have_count(1)
            expect(page.locator(".problem-row")).to_contain_text(exercise["title"])
            directory = Path(tmp) / "practice"
            download(api, slug, directory)
            (directory / "solution.py").write_text(answer)
            local = local_test(
                directory, os.environ["JUDGE_WASI_BUNDLE"], os.environ["JUDGE_WASI_SHA256"]
            )
            assert (
                local["result"]["verdict"] == "accepted"
                and local["result"]["total"] == 2
                and local["formal_result"] is False
            )
            report.update(local_public_tests=2, private_draft=True, completed_filter=True)
            if os.environ.get("BROWSER_MATRIX_FEEDBACK") == "1":
                from browser_matrix_feedback import check_matrix_feedback

                check_matrix_feedback(page, visitor, base, submit, artifact.parent, directory)
                report["matrix_feedback"] = True
            assert not errors
        finally:
            if account["created"]:
                delete_account(account, base)
            browser.close()
        report["account_deleted"] = account["deleted"]
        report["passed"] = True
        artifact.write_text(json.dumps(report, indent=2) + "\n")
        print(
            "NumPy filtering, private editor, numerical feedback, real Run/Submit and local public tests passed."
        )


if __name__ == "__main__":
    from scripts.ci_diagnostics import run_browser_check

    run_browser_check(main)
