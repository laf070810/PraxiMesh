"""Real HTTP account/token, CLI/WASI, server judging and opt-in sharing journey.

Requires BROWSER_JUDGE=1 and a verified local bundle. The launcher supplies an
ephemeral CA for HTTPS; this script never creates results or users via the DB.
"""

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from browser_community import delete_account, export_account, launch_arguments, register
from browser_editor_files import export_directory
from browser_run_feedback import open_run_record
from browser_runtime import launch_chromium
from browser_smoke import editor
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.practice import Client, PracticeError  # noqa: E402


def custom_examples(slug):
    if slug == "sum-positive":
        return [
            {"name": "empty", "args": [[]], "expected": 0},
            {"name": "negative", "args": [[-7, -2]], "expected": 0},
        ]
    if slug == "js-run-length":
        return [{"name": "one run", "args": [[-4, -4, -4]], "expected": [[-4, 3]]}]
    assert slug == "sensor-analysis-report"
    return [
        {
            "name": "one reading",
            "stdin": '{"times":[1],"values":[-5],"queries":[]}\n',
            "expected": {"mean": -5, "variance": 0, "integral": 0, "range_sums": []},
        }
    ]


def edit_cli_submission(page, base, original_id, source):
    # The API saved this immutable source without replacing the browser draft.
    problem_url = page.url
    draft = page.locator("#source").input_value()
    assert draft != source
    page.goto(base + f"/submissions/{original_id}/")
    page.get_by_role("link", name="编辑这次提交的代码", exact=True).click()
    expect(page.locator("#source")).to_have_value(source)
    tab = page.context.new_page()
    try:
        tab.goto(problem_url)
        expect(tab.locator("#source")).to_have_value(draft)
    finally:
        tab.close()
    expect(page.locator("#editor-analysis")).to_contain_text("本地检查未发现问题", timeout=30000)
    editor = page.locator(".cm-content[contenteditable]")
    editor.press("Control+End")
    editor.press("Backspace")
    page.keyboard.insert_text("!")
    # Replace the final LF in the comment. The edited program is still 20,000 code points.
    edited = source.removesuffix("\n") + "!"
    expect(page.locator("#source")).to_have_value(edited)
    page.locator('button[name="mode"][value="submit"]').click()
    page.wait_for_url("**/submissions/*/")
    identity = str(uuid.UUID(page.url.rstrip("/").rsplit("/", 1)[-1]))
    expect(page.locator(".result-panel:not([data-poll-url]) h2")).to_have_text(
        "通过", timeout=180000
    )
    assert identity != original_id
    return identity, edited


def complete_sensor_project(page, guest, base, problems, final_job, *, project_filter=False):
    plan = next(
        project
        for project in json.loads((ROOT / "content/projects.json").read_text())["projects"]
        if project["id"] == "sensor-analysis" and project["revision"] == 1
    )
    stages = plan["stages"]
    assert (
        len(stages) == 4
        and stages[-1]["final"]
        and stages[-1]["problem"] == "sensor-analysis-report"
    )
    path = "/projects/sensor-analysis/revisions/1/"
    completed = {stages[-1]["id"]: final_job}
    filtered_counts = []
    resume = os.getenv("BROWSER_PROJECT_PROGRESS") == "1"
    selector = '[data-project-progress="sensor-analysis"]'

    def expect_count(actor, passed, *, english=False):
        count = f"{len(passed)} / 4"
        if resume:
            wording = f"{count} stages passed" if english else f"已通过 {count} 个阶段"
            progress = actor.locator(selector)
            expect(progress.locator("progress")).to_have_attribute("value", str(len(passed)))
            todo = next((s["id"] for s in stages if s["id"] not in passed), None)
            if todo:
                expect(progress.locator("[data-next-stage]")).to_have_attribute(
                    "href", f"{path}stages/{todo}/"
                )
            else:
                expect(progress.locator("[data-next-stage]")).to_have_count(0)
        else:
            wording = (
                f"accepted stages for pinned versions {count}"
                if english
                else f"固定版本阶段通过 {count}"
            )
        expect(actor.locator("main")).to_contain_text(wording)

    def open_plan(actor, passed_stages):
        if project_filter:
            actor.goto(base + "/practice/?project=sensor-analysis&state=completed")
            links = actor.locator("a.problem-row")
            expected = {f"/problems/{s['problem']}/" for s in stages if s["id"] in passed_stages}
            expect(links).to_have_count(len(expected))
            observed = links.evaluate_all("(rows) => rows.map(row => row.getAttribute('href'))")
            assert set(observed) == expected
            filtered_counts.append(len(observed))
            actor.locator(f'main a[href="{path}"]').click()
        else:
            actor.goto(base + path)

    def check_progress():
        open_plan(page, completed)
        expect_count(page, completed)
        cards = page.locator("main article.card")
        expect(cards).to_have_count(len(stages))
        for position, stage in enumerate(stages):
            card = cards.nth(position)
            expect(card.locator(":scope > a")).to_have_attribute(
                "href", f"{path}stages/{stage['id']}/"
            )
            evidence = card.locator('a[href^="/submissions/"]')
            if job := completed.get(stage["id"]):
                expect(evidence).to_have_attribute("href", f"/submissions/{job}/")
            else:
                expect(evidence).to_have_count(0)

    def check_english_progress(actor, expected):
        if os.getenv("BROWSER_ACTIVITY_EN") != "1":
            return
        form = actor.locator("form:has(#language-select)")
        form.locator("select").select_option("en")
        form.locator("button").click()
        expect(actor.locator("h1")).to_contain_text("Sensor data report")
        expect_count(actor, expected, english=True)
        cards = actor.locator("main article.card")
        expect(cards.last.locator("h2")).to_contain_text("Build the sensor analysis program")
        for position, stage in enumerate(stages):
            evidence = cards.nth(position).locator('a[href^="/submissions/"]')
            if job := expected.get(stage["id"]):
                expect(evidence).to_have_attribute("href", f"/submissions/{job}/")
            else:
                expect(evidence).to_have_count(0)
        form.locator("select").select_option("zh-hans")
        form.locator("button").click()
        expect_count(actor, expected)

    def grade(stage, source, mode, verdict):
        page.locator(f'article.card > a[href="{path}stages/{stage["id"]}/"]').click()
        exercise = page.locator(f'a.button[href="/problems/{stage["problem"]}/"]')
        expect(exercise).to_contain_text(f"v{stage['problem_revision']}")
        exercise.click()
        editor(page, source)
        page.locator(f'button[name="mode"][value="{mode}"]').click()
        if mode == "run":
            open_run_record(page)
        expect(page.get_by_role("heading", name=verdict, exact=True)).to_be_visible(timeout=120000)
        job = str(uuid.UUID(page.url.rstrip("/").rsplit("/", 1)[-1]))
        assert page.url == base + f"/submissions/{job}/"
        if resume:
            if mode == "submit" and verdict == "通过":
                expect_count(page, {**completed, stage["id"]: job})
            else:
                expect(page.locator(selector)).to_have_count(0)
        return job

    check_progress()
    # The final integration already passed through the CLI. Complete its recommended
    # components out of order and verify links to the exact private submissions.
    first = stages[-2]
    answer = problems[first["problem"]]["reference"]
    public_run = grade(first, answer, "run", "通过")
    check_progress()
    wrong = grade(first, "def solve(*args): return None", "submit", "答案有误")
    check_progress()
    for stage in reversed(stages[:-1]):
        completed[stage["id"]] = grade(
            stage, problems[stage["problem"]]["reference"], "submit", "通过"
        )
        check_progress()
    expect(page.locator("main")).to_contain_text(
        "项目已完成" if resume else "全部阶段已有正式通过记录"
    )
    check_english_progress(page, completed)
    repeat = grade(first, answer, "submit", "通过")
    check_progress()
    assert len({*completed.values(), public_run, wrong, repeat}) == 7
    if resume:
        page.goto(base + "/me/")
        expect_count(page, completed)
        page.locator(".learner-projects .section-heading a").click()
        expect_count(page, completed)
        page.locator(f"{selector} .project-result").click()
        expect(page).to_have_url(base + f"/submissions/{final_job}/")
        expect(page.locator(f"{selector} .project-result")).to_have_count(0)
    for stage in stages:
        job = completed[stage["id"]]
        page.goto(base + path)
        page.locator(f'main a[href="/submissions/{job}/"]').click()
        expect(page.get_by_role("heading", name="通过", exact=True)).to_be_visible()
        assert page.url == base + f"/submissions/{job}/"
        assert (
            page.locator("pre.source-view code")
            .inner_text()
            .startswith(problems[stage["problem"]]["reference"])
        )

    other = {
        "page": guest,
        "username": "project-" + uuid.uuid4().hex[:12],
        "password": secrets.token_urlsafe(32),
        "created": False,
        "deleted": False,
    }
    try:
        register(other, base)
        open_plan(guest, {})
        expect_count(guest, {})
        check_english_progress(guest, {})
        expect(guest.locator('main a[href^="/submissions/"]')).to_have_count(0)
        if resume:
            guest.goto(base + "/me/")
            expect(guest.locator(selector)).to_have_count(0)
        for job in completed.values():
            assert guest.goto(base + f"/submissions/{job}/").status == 404
    finally:
        if other["created"]:
            delete_account(other, base)
    return {
        "formal_stages": completed,
        "public_run": public_run,
        "wrong_submit": wrong,
        "repeat_submit": repeat,
        "other_account_deleted": other["deleted"],
        **({"filtered_completed_counts": filtered_counts} if project_filter else {}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--complete-project", action="store_true")
    parser.add_argument("--project-filter", action="store_true")
    options = parser.parse_args()
    if options.project_filter and not options.complete_project:
        parser.error("--project-filter requires --complete-project")
    base = os.environ["BROWSER_URL"].rstrip("/")
    if os.environ.get("BROWSER_JUDGE") != "1":
        raise RuntimeError("This acceptance journey requires actual server judging")
    arguments = launch_arguments(base, os.environ.get("BROWSER_TEST_SPKI", ""))
    ca = os.environ.get("BROWSER_CA_FILE")
    local_http = base.startswith("http://")
    api = Client(base, ca_file=ca, allow_local_http=local_http)
    connection = ["--server", base]
    if ca:
        connection += ["--ca-file", ca]
    if local_http:
        connection += ["--allow-local-http"]
    artifacts = Path(os.environ.get("BROWSER_ARTIFACTS", ROOT / "test-results"))
    artifacts.mkdir(exist_ok=True)
    receipt = {
        "passed": False,
        "https": not local_http,
        "phase": "startup",
        "account_deleted": False,
    }
    username = "practice-browser-" + uuid.uuid4().hex[:10]
    password = secrets.token_urlsafe(32)
    private_marker = "private-practice-" + uuid.uuid4().hex
    created = False
    errors = []
    problems = {
        item["id"]: item
        for item in json.loads((ROOT / "content/starter.json").read_text())["problems"]
    }
    with (
        tempfile.TemporaryDirectory(prefix="praximesh-practice-") as temporary,
        sync_playwright() as playwright,
    ):
        browser = launch_chromium(playwright, args=arguments)
        context = browser.new_context(locale="zh-CN", accept_downloads=True)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(type(error).__name__))
        guest = browser.new_context(locale="zh-CN").new_page()
        raw = None

        def cli(*arguments):
            environment = dict(os.environ, PRAXIMESH_API_TOKEN=raw or "")
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/practice.py"), *arguments],
                cwd=ROOT,
                env=environment,
                capture_output=True,
                timeout=120,
            )
            assert result.returncode == 0, "CLI command failed (private output withheld)"
            return json.loads(result.stdout)

        def finished(identity):
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                result = api.request(f"/api/v1/submissions/{identity}/", token=raw)
                if result["status"] == "finished":
                    return result
                time.sleep(1)
            raise AssertionError("Real submission did not finish")

        try:
            receipt["phase"] = "register_and_issue_token"
            page.goto(base + "/accounts/register/")
            page.locator("#id_username").fill(username)
            page.locator("#id_password1").fill(password)
            page.locator("#id_password2").fill(password)
            page.get_by_role("button", name="注册", exact=True).click()
            expect(page.get_by_role("heading", name="保存你的恢复码。", exact=True)).to_be_visible()
            created = True
            page.goto(base + "/accounts/tokens/")
            page.locator("#id_label").fill("Browser CLI acceptance")
            page.locator("#id_days").fill("1")
            page.locator("#id_can_submit").check()
            page.locator("#id_can_read_results").check()
            page.locator("#id_password").fill(password)
            page.get_by_role("button", name="创建令牌", exact=True).click()
            raw = page.locator(".api-token").inner_text()
            assert raw.startswith("pm_")
            page.goto(base + "/accounts/tokens/")
            assert page.locator(".api-token").count() == 0
            receipt["token_issued_once_via_authenticated_form"] = True
            receipt["phase"] = "local_and_server_judging"
            results = []
            expected_sources = {}
            for slug in ("sum-positive", "js-run-length", "sensor-analysis-report"):
                problem = problems[slug]
                directory = Path(temporary) / slug
                package = cli(*connection, "download", slug, str(directory))
                assert package["formal_result"] is False
                source_file = directory / package["solution"]
                javascript = problem["language"] == "javascript"
                comment = "\n// " if javascript else "\n# "
                source = (problem["reference"] + comment + private_marker).ljust(
                    19999, "🧮" if javascript else "学"
                ) + "\n"
                source_bytes = source.encode("utf-8")
                source_file.write_bytes(source_bytes)
                if os.environ.get("BROWSER_EDITOR_FILES") == "1":
                    directory = export_directory(page, base, slug, directory, package["solution"])
                    source_file = directory / package["solution"]
                    receipt.setdefault("editor_packs", []).append(slug)
                test = (
                    "test",
                    str(directory),
                    "--bundle",
                    os.environ["JUDGE_WASI_BUNDLE"],
                    "--bundle-sha256",
                    os.environ["JUDGE_WASI_SHA256"],
                )
                if os.environ.get("BROWSER_LOCAL_CASES") == "1":
                    original = (directory / "exercise.json").read_bytes()
                    cases = custom_examples(slug)
                    path = Path(temporary) / f"{slug}-cases.json"
                    path.write_text(json.dumps(cases))
                    custom = cli(*test, "--cases", str(path))
                    assert custom["formal_result"] is False
                    assert custom["result"]["verdict"] == "accepted"
                    assert [row["name"] for row in custom["result"]["custom_cases"]] == [
                        case["name"] for case in cases
                    ]
                    assert (directory / "exercise.json").read_bytes() == original
                    assert source_file.read_bytes() == source_bytes
                    receipt.setdefault("local_custom_cases", {})[slug] = len(cases)
                local = cli(*test)
                assert "public_cases" in local["result"] and "custom_cases" not in local["result"]
                assert local["formal_result"] is False and local["result"]["verdict"] == "accepted"
                key = str(uuid.uuid4())
                queued = cli(*connection, "submit", str(directory), "--request-key", key)
                replay = cli(*connection, "submit", str(directory), "--request-key", key)
                assert (
                    queued["created"] is True
                    and replay["created"] is False
                    and queued["id"] == replay["id"]
                )
                final = finished(queued["id"])
                assert final["formal_result"] is True and final["verdict"] == "accepted"
                assert "source" not in final and private_marker not in json.dumps(final)
                expected_sources[queued["id"]] = source
                queried = cli(*connection, "status", queued["id"])
                assert queried["verdict"] == "accepted"
                wrong = (
                    "function solve() { return null; }"
                    if problem["language"] == "javascript"
                    else "print('null')"
                    if problem["evaluator"] == "python-stdio-v1"
                    else "def solve(*args): return None"
                )
                source_file.write_text(wrong)
                wrong_job = cli(*connection, "submit", str(directory))
                assert finished(wrong_job["id"])["verdict"] == "wrong_answer"
                results.append(
                    {
                        "problem": slug,
                        "accepted": queued["id"],
                        "wrong_answer": wrong_job["id"],
                        "source_characters": len(source),
                        "source_bytes": len(source_bytes),
                    }
                )
            receipt["local_public_and_actual_server_results"] = results
            page.goto(base + "/problems/js-run-length/")
            if page.locator("#editor-form").get_attribute("enctype") == "multipart/form-data":
                receipt["phase"] = "edit_accepted_cli_submission"
                original = next(r["accepted"] for r in results if r["problem"] == "js-run-length")
                edited_id, edited = edit_cli_submission(
                    page, base, original, expected_sources[original]
                )
                expected_sources[edited_id] = edited
                receipt["edited_cli_submission"] = {"original": original, "edited": edited_id}
            receipt["phase"] = "project_progress_and_public_consent"
            page.goto(base + "/projects/sensor-analysis/")
            expect(page.locator("main")).to_contain_text("1 / 4")
            final_job = next(
                row["accepted"] for row in results if row["problem"] == "sensor-analysis-report"
            )
            if os.getenv("BROWSER_PROJECT_PROGRESS") == "1":
                page.goto(base + f"/submissions/{final_job}/")
                project = page.locator('[data-project-progress="sensor-analysis"]')
                expect(project.locator("progress")).to_have_attribute("value", "1")
                expect(project.locator(".project-result")).to_have_count(0)
                project.locator("[data-next-stage]").click()
                expect(page).to_have_url(
                    base + "/projects/sensor-analysis/revisions/1/stages/statistics/"
                )
                expect(page.locator('a.button[href="/problems/population-stats/"]')).to_be_visible()
            if options.complete_project:
                receipt["phase"] = "four_formal_project_stages"
                receipt["project_progress"] = complete_sensor_project(
                    page, guest, base, problems, final_job, project_filter=options.project_filter
                )
                receipt["phase"] = "project_progress_and_public_consent"
            assert guest.goto(base + f"/showcase/profiles/{username}/").status == 404
            page.goto(base + "/showcase/settings/")
            page.locator("#id_public_name").fill("Explicit public learner")
            page.locator("#id_bio").fill("Explicit public biography")
            page.locator("#id_is_public").check()
            page.locator("#id_confirm_public").check()
            page.get_by_role("button", name="保存公开设置", exact=True).click()
            for result in results:
                page.goto(base + f"/showcase/share/{result['accepted']}/")
                page.locator("#id_confirm_public").check()
                page.get_by_role("button", name="明确分享这次结果", exact=True).click()
                result["public_entry"] = page.url.removeprefix(base)
                assert guest.goto(page.url).status == 200
                text = guest.locator("main").inner_text()
                assert private_marker not in text and "Explicit public learner" in text
            page.goto(base + "/showcase/boards/")
            expect(page.locator("main")).to_contain_text("连续相同值的游程")
            expect(page.locator("main")).to_contain_text("生成传感器读数分析报告")
            receipt["each_runtime_can_share_real_versioned_result"] = True
            page.goto(base + "/showcase/settings/")
            page.get_by_role("button", name="关闭主页并撤回全部分享", exact=True).click()
            for result in results:
                assert guest.goto(base + result["public_entry"]).status == 404
            receipt["profile_close_withdraws_all_results"] = True
            receipt["phase"] = "export_and_revoke"
            exported = export_account(page, base)
            submissions = {row["id"]: row for row in exported["submissions"]}
            assert all(submissions[key]["source"] == text for key, text in expected_sources.items())
            receipt["private_export_preserved_all_three_sources"] = True
            if "edited_cli_submission" in receipt:
                receipt["edited_cli_submission"]["private_export_exact"] = True
            assert private_marker in json.dumps(exported) and raw not in json.dumps(exported)
            assert len(exported["practice_api"]["tokens"]) == 1
            assert len(exported["showcase"]["shared_results"]) == 3
            page.goto(base + "/accounts/tokens/")
            page.get_by_role("button", name="撤销令牌", exact=True).click()
            try:
                api.request(f"/api/v1/submissions/{results[0]['accepted']}/", token=raw)
            except PracticeError as error:
                assert "revoked" in str(error)
            else:
                raise AssertionError("Revoked bearer still authorized")
            assert not errors
            receipt["export_excludes_secret_and_revocation_is_effective"] = True
            receipt["passed"] = True
            receipt["phase"] = "complete"
        except Exception as error:
            receipt["error"] = type(error).__name__
            trace = error.__traceback__
            while trace:
                if trace.tb_frame.f_code.co_filename == __file__:
                    receipt["error_line"] = trace.tb_lineno
                trace = trace.tb_next
        finally:
            if created:
                try:
                    page.goto(base + "/accounts/profile/")
                    form = page.locator('form[action="/accounts/delete/"]')
                    form.locator('[name="password"]').fill(password)
                    form.locator('[name="confirm"]').fill("DELETE")
                    form.get_by_role("button").click()
                    expect(
                        page.get_by_role("heading", name="账号已删除", exact=True)
                    ).to_be_visible()
                    receipt["account_deleted"] = True
                except Exception:
                    receipt["cleanup_failed"] = True
                    receipt["passed"] = False
            browser.close()
    (artifacts / "practice-browser.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n"
    )
    print(
        json.dumps(
            {
                "passed": receipt["passed"],
                "phase": receipt["phase"],
                "account_deleted": receipt["account_deleted"],
            }
        )
    )
    return 0 if receipt["passed"] and receipt["account_deleted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
