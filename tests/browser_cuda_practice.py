"""Verify CUDA grading and private learning records on a disposable site with the default catalog."""

import argparse
import hashlib
import json
import os
import re
import secrets
import sys
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request

import django
from browser_community import (
    delete_account,
    expect_login_redirect,
    export_account,
    launch_arguments,
    login,
    register,
)
from browser_editor import fill
from browser_practice_history import check_history, check_recorded_batches, display_ms
from browser_runtime import launch_chromium
from browser_specialists import wait_finished
from browser_workspace import measure
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from judge.gpu_contract import SOURCE_BYTES  # noqa: E402
from scripts.compose_upgrade_resources import locked_directory  # noqa: E402
from scripts.deploy import atomic_json  # noqa: E402
from scripts.gpu_content_acceptance import (  # noqa: E402
    replay,
    review_inputs,
    verify_result,
    verify_review_history,
)
from scripts.practice import TOKEN, Client, validate_package  # noqa: E402
from scripts.prepare_compose import read_private  # noqa: E402

PROBLEMS = ("cuda-vector-add", "cuda-matrix-product")


def token_for(account, origin):
    page = account["page"]
    page.goto(origin + "/accounts/tokens/")
    page.locator("#id_label").fill("CUDA practice check")
    page.locator("#id_days").fill("1")
    page.locator("#id_can_submit").check()
    page.locator("#id_can_read_results").check()
    page.locator("#id_password").fill(account["password"])
    page.get_by_role("button", name="创建令牌", exact=True).click()
    token = page.locator(".api-token").inner_text()
    assert TOKEN.fullmatch(token)
    return token


def denied(api, job_id, status, *, token=None):
    # Use the same redirect-free, proxy-free opener as the CLI, without browser cookies.
    path = f"/api/v1/submissions/{uuid.UUID(job_id)}/"
    headers = {"Authorization": "Bearer " + token} if token else {}
    try:
        with api.opener.open(Request(api.origin + path, headers=headers), timeout=15):
            raise AssertionError("Unexpected access to a private CUDA result")
    except HTTPError as error:
        with error:
            assert error.code == status


def verify_export(exported, jobs):
    submissions = exported["submissions"]
    own = {row["id"]: row for row in submissions}
    assert len(own) == len(submissions) == len(jobs) == 6
    assert set(own) == {item["submission_id"] for item in jobs}
    for job in jobs:
        row = own[job["submission_id"]]
        assert row["problem"] == job["problem"] and row["mode"] == job["mode"]
        assert row["status"] == "finished" and row["verdict"] == job["expected_verdict"]
        assert row["problem_digest"] == job["source_digest"]
        assert row["evaluation_fingerprint"] == job["evaluation_fingerprint"]
        assert hashlib.sha256(row["source"].encode()).hexdigest() == job["source_sha256"]


def verify_records(page, base, slug, jobs):
    # The public Run must not count toward either official total.
    assert [j["mode"] for j in jobs] == ["run"] + ["submit"] * 5
    assert [j["expected_verdict"] for j in jobs] == [
        "accepted",
        "accepted",
        "wrong_answer",
        "wrong_answer",
        "wrong_answer",
        "accepted",
    ]
    for lang, width, expected in (
        ("en", 360, "You passed 2 / 5 official attempts."),
        ("zh-hans", 1440, "正式结果 5 次，通过 2 次。"),
    ):
        page.context.add_cookies([{"name": "django_language", "value": lang, "url": base}])
        page.set_viewport_size({"width": width, "height": 880})
        for subject in ("gpu-computing", "gpu-thread-indexing"):
            page.goto(f"{base}/learning/progress/{subject}/?state=completed")
            expect(page.locator(".practice-record")).to_have_count(1)
            card = page.locator(f'[data-exercise="{slug}"]')
            expect(card).to_contain_text(expected)
            links = card.locator(".record-links a:has(time)")
            expect(links).to_have_count(2)
            for index, job in enumerate((jobs[-1], jobs[-2])):
                expect(links.nth(index)).to_have_attribute(
                    "href", f"/submissions/{job['submission_id']}/"
                )
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")


def check_source_limit(api, page, token, exercise, jobs, report, save):
    """Save a mobile draft, correct one excess byte in the native form and grade it."""
    address = api.origin + "/problems/" + exercise["id"] + "/"
    prefix = exercise["reference"] + "\n// 向量练习 🧮 "
    source = prefix + "x" * (SOURCE_BYTES - len(prefix.encode()))
    draft = source + "x"
    assert len(source.encode()) == SOURCE_BYTES and len(draft) < SOURCE_BYTES
    browser = page.context.browser
    report["phase"] = "mobile-draft"
    save()
    with browser.new_context(
        storage_state=page.context.storage_state(),
        viewport={"width": 390, "height": 844},
        locale="zh-CN",
        is_mobile=True,
        has_touch=True,
    ) as mobile:
        phone = mobile.new_page()
        phone.goto(address)
        phone.locator('.workspace-jump a[href="#editor-panel"]').tap()
        phone.locator("#editor-expand").tap()
        fill(phone, draft)
        expect(phone.locator("#cuda-source-size")).to_contain_text("20001 / 20000")
        area = measure(phone)
        assert area["width"] >= 388 and area["actionsBottom"] <= 844 and not area["overflow"]
        phone.keyboard.press("Control+s")
        expect(phone.locator("#editor-status")).to_have_text("草稿已私密保存")
        report["phone"] = area
    report["phase"] = "native-form"
    save()
    with browser.new_context(
        storage_state=page.context.storage_state(), locale="zh-CN", java_script_enabled=False
    ) as native:
        tab = native.new_page()
        tab.goto(address)
        field = tab.locator("#source")
        expect(field).to_have_value(draft)
        submit = tab.locator('button[name="mode"][value="submit"]')
        with tab.expect_response(address + "submit/") as response:
            submit.click()
        assert response.value.status == 400
        expect(tab.locator("#editor-status")).to_contain_text("最多 20000 字节")
        expect(field).to_have_value(draft)
        before = export_account(page, api.origin)
        verify_export(before, jobs)
        assert len(before["drafts"]) == 1 and before["drafts"][0]["source"] == draft
        field.fill(source)
        row = report["boundary"] = {
            "mode": "submit",
            "expected_verdict": "accepted",
            "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
            "rejected_bytes": len(draft.encode()),
            "submitted_bytes": len(source.encode()),
            "state": "posting",
        }
        save()
        submit.click()
        tab.wait_for_url("**/submissions/*/")
        row.update(
            submission_id=str(uuid.UUID(tab.url.rstrip("/").split("/")[-1])), state="waiting"
        )
        save()
    result = wait_finished(api, row["submission_id"], token)
    fingerprint = verify_result(
        result, exercise, jobs[0]["version_id"], row, jobs[0]["evaluation_fingerprint"]
    )
    after = export_account(page, api.origin)
    added = [s for s in after["submissions"] if s["id"] == row["submission_id"]]
    assert len(after["submissions"]) == 7 and len(added) == 1 and added[0]["source"] == source
    assert after["drafts"][0]["source"] == source
    row.update(state="verified", fingerprint=fingerprint, passed=result["result"]["passed"])
    save()


def check_repeat(page, other, base, slug, jobs):
    first, second = jobs[1], jobs[-1]
    assert first["source_sha256"] == second["source_sha256"]
    performances = [job["result"]["performance"] for job in (first, second)]
    comparison = check_history(
        page,
        base,
        slug,
        first["submission_id"],
        second["submission_id"],
        [display_ms(p["median_batch_ms"]) for p in performances],
        320,
    )
    expect(page.locator(".same-source")).to_contain_text("两次提交的代码完全相同")
    check_recorded_batches(page, *performances)
    assert other.goto(base + comparison).status == 404
    page.locator(".timing-pair a").first.press("Enter")
    check_recorded_batches(page, performances[0])


def run(api, browser, output, problems, mistakes, report, *, check_batches=False, resume=False):
    base = api.origin
    private = output / "accounts.private.json"
    if resume:
        accounts = json.loads(read_private(private))
        assert set(accounts) == set(PROBLEMS)
        for account in accounts.values():
            assert set(account) == {"username", "password"}
            assert re.fullmatch(r"cuda-check-[0-9a-f]{12}", account["username"])
            assert re.fullmatch(r"[A-Za-z0-9_-]{43}", account["password"])
        assert len({a["username"] for a in accounts.values()}) == 2
    else:
        accounts = {
            slug: {
                "username": "cuda-check-" + uuid.uuid4().hex[:12],
                "password": secrets.token_urlsafe(32),
            }
            for slug in PROBLEMS
        }
        atomic_json(private, accounts)

    def save():
        atomic_json(output / "result.json", report)

    exports = {}
    for slug, account in accounts.items():
        page = account["page"] = browser.new_page(locale="zh-CN", accept_downloads=True)
        if resume:
            login(page, base, account["username"], account["password"])
            exported = export_account(page, base)
            assert exported["username"] == account["username"]
            verify_review_history(report["reviews"][slug]["jobs"], exported)
            exports[slug] = exported
        else:
            register(account, base)
    tokens = {slug: token_for(account, base) for slug, account in accounts.items()}
    for slug, other in (PROBLEMS, PROBLEMS[::-1]):
        report["phase"] = slug
        save()
        review = report["reviews"][slug]
        replay(
            api,
            tokens[slug],
            [problems[slug]],
            mistakes,
            review,
            save,
            resume_export=exports.get(slug),
        )
        jobs = review["jobs"]
        job_id = jobs[-1]["submission_id"]
        denied(api, job_id, 401)
        denied(api, job_id, 404, token=tokens[other])
        path = base + f"/submissions/{job_id}/"
        with browser.new_context() as guest:
            expect_login_redirect(guest.new_page(), base, path)
        assert accounts[other]["page"].goto(path).status == 404
        page = accounts[slug]["page"]
        verify_export(export_account(page, base), jobs)
        verify_records(page, base, slug, jobs)
        if check_batches:
            check_repeat(page, accounts[other]["page"], base, slug, jobs)
            review["repeat_batches_verified"] = True
        review.update(private_results=True, export_verified=True, records_verified=True)
        save()
    jobs = [job for review in report["reviews"].values() for job in review["jobs"]]
    assert len({j["evaluation_fingerprint"] for j in jobs}) == 1
    assert len({j["submission_id"] for j in jobs}) == len({j["request_key"] for j in jobs}) == 12
    vector = "cuda-vector-add"
    check_source_limit(
        api,
        accounts[vector]["page"],
        tokens[vector],
        problems[vector],
        report["reviews"][vector]["jobs"],
        report,
        save,
    )
    report["phase"] = "deletion"
    save()
    for slug, account in accounts.items():
        delete_account(account, base)
        denied(api, report["reviews"][slug]["jobs"][-1]["submission_id"], 401, token=tokens[slug])
        report["reviews"][slug]["deleted"] = True
        save()
    private.unlink()
    report.update(phase="complete", passed=True)
    save()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--allow-local-http", action="store_true")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Continue the same site and private directory after known API jobs have finished.",
    )
    parser.add_argument("--ca-file")
    parser.add_argument(
        "--check-batch-times",
        action="store_true",
        help="Compare every measured batch on a site with private batch tables.",
    )
    parser.add_argument("--isolated-test-site", required=True, action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Browser checks require Python assertions.")
    api = Client(args.server, allow_local_http=args.allow_local_http, ca_file=args.ca_file)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "praximesh.settings")
    django.setup()
    from core.content import digest, load_catalog

    catalog = load_catalog()
    items, mistakes = review_inputs(catalog, ROOT / "tests/cuda_incorrect_solutions.json")
    problems = {item["id"]: item for item in items}
    assert set(problems) == set(PROBLEMS)
    with locked_directory(args.output.absolute(), create=not args.resume) as locked:
        review_site(args, api, problems, mistakes, digest(catalog), locked)


def review_site(args, api, problems, mistakes, catalog_digest, locked):
    from core.content import digest

    binding = {
        "server": api.origin,
        "directory": locked(),
        "catalog": catalog_digest,
        "incorrect": digest(mistakes),
        "check_batches": args.check_batch_times,
    }
    report = {
        **binding,
        "passed": False,
        "phase": "preflight",
        "reviews": {slug: {"jobs": []} for slug in PROBLEMS},
    }
    path = args.output / "result.json"
    if args.resume:
        report = json.loads(read_private(path))
        if (
            any(report.get(k) != v for k, v in binding.items())
            or report.get("passed") is not False
            or report.get("phase") not in PROBLEMS
            or set(report["reviews"]) != set(PROBLEMS)
        ):
            raise ValueError(
                "Resume requires the original site, options and interrupted API review."
            )
    else:
        atomic_json(path, report)
    # Reject either version mismatch before creating accounts or using the GPU.
    for slug in PROBLEMS:
        public = validate_package(api.request(f"/api/v1/problems/{slug}/"))
        assert public["source_digest"] == digest(problems[slug])
    with sync_playwright() as pw:
        browser = launch_chromium(
            pw, args=launch_arguments(api.origin, os.getenv("BROWSER_TEST_SPKI", ""))
        )
        try:
            run(
                api,
                browser,
                args.output,
                problems,
                mistakes,
                report,
                check_batches=args.check_batch_times,
                resume=args.resume,
            )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
