"""Synthetic GPU result rendering on browser_acceptance's disposable local DB."""

import hashlib
import json
import os
import secrets
import stat
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    database = Path(os.environ.get("SQLITE_PATH", "")).resolve(strict=True)
    address = os.environ.get("BROWSER_URL", "")
    target = urlparse(address)
    if (
        os.environ.get("BROWSER_GPU_RESULTS") != "1"
        or os.environ.get("JUDGE_ENABLED") != "0"
        or os.environ.get("DATABASE_URL")
        or target.scheme != "http"
        or target.hostname != "127.0.0.1"
        or not database.parent.name.startswith("praximesh-browser-")
        or database.parent.stat().st_uid != os.getuid()
        or stat.S_IMODE(database.parent.stat().st_mode) != 0o700
    ):
        raise ValueError("Use scripts/browser_acceptance.py --gpu-results with its disposable DB")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "praximesh.settings")
    import django

    django.setup()
    from browser_cuda_editor import check_cuda_editor
    from browser_gpu_showcase import check_gpu_showcase, prepare_gpu_showcase
    from browser_practice_history import (
        check_batch_times,
        check_history,
        check_pending_status,
        check_recorded_batches,
        check_submission_editor,
    )
    from browser_runtime import launch_chromium
    from django.conf import settings
    from django.contrib.auth import get_user_model
    from django.urls import reverse
    from playwright.sync_api import expect, sync_playwright

    from core.models import GPUDevice, Problem, Submission
    from tests.gpu_evidence_fixtures import job_fixture, version_fixture

    assert Path(settings.DATABASES["default"]["NAME"]).resolve() == database
    assert not GPUDevice.objects.exists()
    token = secrets.token_hex(6)
    artifacts = Path(os.environ.get("BROWSER_ARTIFACTS", ROOT / "test-results"))
    out = artifacts / ("px-gpu-results-" + token)
    out.mkdir(mode=0o700)
    password = secrets.token_urlsafe(32)
    user = get_user_model().objects.create_user(username="gpu-view-" + token, password=password)
    other = get_user_model().objects.create_user(username="gpu-other-" + token, password=password)
    version = version_fixture()
    jobs = {
        "accepted": job_fixture(user, version),
        "batch-failed": job_fixture(user, version, verdict="wrong_answer", batch_failed=True),
        "run": job_fixture(user, version, mode="run"),
        "corrupt": job_fixture(user, version),
    }
    jobs["corrupt"].result["total"] = "PROTECTED_COUNT_SENTINEL"
    jobs["corrupt"].save(update_fields=["result"])
    showcase_fixtures = prepare_gpu_showcase(user, other, version)
    for pair in showcase_fixtures.values():
        own = pair["own"]
        own.result["performance"]["samples_ms"] = [2.3455, 61.8215, 1.9, 3.2, 2.1]
        own.save(update_fields=["result"])
    status_version = Problem.objects.get(pk="sum-positive").current
    status_source = "# Pending status fixture"
    pending_jobs = {
        language: Submission.objects.create(
            user=other,
            version=status_version,
            mode=Submission.Mode.SUBMIT,
            source=status_source,
            source_digest=hashlib.sha256(status_source.encode()).hexdigest(),
        )
        for language in ("zh-hans", "en")
    }
    status_jobs = Submission.objects.filter(user=other, version=status_version)
    original_status_ids = set(status_jobs.values_list("pk", flat=True))
    record = {
        "scope": "Synthetic GPU results and pending submissions on a judge-disabled local site",
        "database": str(database),
        "gpu_executed": False,
        "passed": False,
        "checks": [],
        "closed_practice_checks": [],
        "cuda_editor_checks": [],
        "discovery_checks": [],
        "history_checks": [],
        "pending_status": [],
        "sources": {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in (
                "static/app.js",
                "core/gpu_evidence.py",
                "core/gpu_admission.py",
                "core/queue.py",
                "core/models.py",
                "core/result_evidence.py",
                "core/content.py",
                "core/views.py",
                "core/source_diff.py",
                "templates/source_diff.html",
                "templates/diff_entry.html",
                "judge/backends.py",
                "judge/gpu_execution_contract.py",
                "judge/gpu_policy.py",
                "templates/submission.html",
                "templates/problem.html",
                "templates/unsaved_code.html",
                "static/app.css",
                "templates/gpu_feedback.html",
                "templates/gpu_batches.html",
                "templates/resource_reservation.html",
                "locale/en/LC_MESSAGES/django.mo",
                "localization/presentation.py",
                "tests/gpu_evidence_fixtures.py",
                "tests/browser_gpu_results.py",
                "tests/browser_practice_history.py",
                "core/submission_history.py",
                "templates/submission_history.html",
                "templates/submission_compare.html",
                "tests/browser_cuda_editor.py",
                "frontend/editor.js",
                "frontend/editor-worker.js",
                "frontend/cuda-language.js",
                "static/editor/manifest.json",
                "locale/en/LC_MESSAGES/djangojs.mo",
                "core/discovery.py",
                "templates/practice.html",
                "scripts/browser_acceptance.py",
                "showcase/models.py",
                "showcase/services.py",
                "showcase/forms.py",
                "showcase/views.py",
                "showcase/migrations/0002_shared_metric_scope.py",
                "templates/showcase/share.html",
                "templates/showcase/entry.html",
                "templates/showcase/profile.html",
                "templates/showcase/mine.html",
                "templates/showcase/board.html",
                "templates/showcase/boards.html",
                "templates/showcase/metrics.html",
                "templates/showcase/rules.html",
                "templates/showcase/nav.html",
                "tests/browser_gpu_showcase.py",
            )
        },
    }

    def save():
        (out / "result.json").write_text(json.dumps(record, indent=2) + "\n")

    def login(page, username):
        page.goto(address + reverse("login"))
        page.locator("input[name=username]").fill(username)
        page.locator("input[name=password]").fill(password)
        page.locator('form:has(input[name="password"]) button').click()
        page.wait_for_url(lambda url: reverse("login") not in url)

    save()
    try:
        with sync_playwright() as playwright:
            browser = launch_chromium(playwright)
            try:
                for language in ("zh-hans", "en"):
                    context = browser.new_context(locale=language)
                    context.add_cookies(
                        [{"name": "django_language", "value": language, "url": address}]
                    )
                    page = context.new_page()
                    errors = []
                    page.on("pageerror", lambda error, captured=errors: captured.append(str(error)))
                    page.on(
                        "console",
                        lambda message, captured=errors: (
                            captured.append(message.text)
                            if "Content Security Policy" in message.text
                            else None
                        ),
                    )
                    login(page, user.username)
                    attention = reverse("problem", args=["numpy-scaled-dot-product-attention"])
                    tutorial = reverse("node", args=["tutorial-attention-shapes"])
                    page.goto(address + attention)
                    page.locator(f'a[href="{tutorial}"]').press("Enter")
                    page.locator(f'a[href="{attention}"]').press("Enter")
                    assert page.url == address + attention
                    pair = showcase_fixtures[language]
                    for width in (320, 1440):
                        comparison = check_history(
                            page,
                            address,
                            version.problem_id,
                            pair["own"].pk,
                            pair["private"].pk,
                            ["2.346", "0.100"],
                            width,
                        )
                        times = ["2.346", "61.822", "1.900", "3.200", "2.100"]
                        paired = [reading for value in times for reading in (value, "0.100")]
                        check_recorded_batches(
                            page,
                            pair["own"].result["performance"],
                            pair["private"].result["performance"],
                        )
                        page.locator(".batch-times").screenshot(
                            path=str(out / f"{language}-{width}-pair.png")
                        )
                        page.locator('a[href*="/diff/"]').press("Enter")
                        expect(page.locator(".diff-pair a time")).to_have_count(2)
                        expect(page.locator(".batch-times")).to_have_count(0)
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                        page.screenshot(
                            path=out / f"{language}-{width}-code-diff.png", full_page=True
                        )
                        page.goto(address + comparison)
                        if width == 320:
                            plain = browser.new_page(
                                storage_state=context.storage_state(),
                                java_script_enabled=False,
                                viewport={"width": width, "height": 800},
                            )
                            try:
                                plain.goto(address + comparison)
                                check_batch_times(plain, paired, 61.822, opened=True)
                                plain.locator(".timing-pair a").first.press("Enter")
                                check_batch_times(plain, times, 61.822, opened=False)
                            finally:
                                plain.close()
                        check_submission_editor(
                            page, address, version.problem_id, pair["own"].pk, pair["own"].source
                        )
                        record["history_checks"].append(
                            {
                                "language": language,
                                "width": width,
                                "reopened_submission": True,
                                "compared_batches": len(times),
                                "without_scripts": width == 320,
                            }
                        )
                    for width in (320, 390, 768, 1440):
                        page.set_viewport_size({"width": width, "height": 900})
                        for kind, job in jobs.items():
                            response = page.goto(address + reverse("submission", args=[job.pk]))
                            assert response.status == 200
                            text = page.locator("body").inner_text()
                            assert "PRIVATE_LEARNER_SOURCE_SENTINEL" in text
                            for forbidden in (
                                "PRIVATE_REFERENCE_SENTINEL",
                                "PROTECTED_CASE_SENTINEL",
                                "PROTECTED_COUNT_SENTINEL",
                            ):
                                assert forbidden not in text
                            label = (
                                "控制器批次往返时间中位数"
                                if language == "zh-hans"
                                else "Median controller batch round-trip time"
                            )
                            units = (
                                "秒 GPU 整卡时段"
                                if language == "zh-hans"
                                else "GPU device-slot seconds"
                            )
                            assert units in text
                            unit = "秒" if language == "zh-hans" else "s"
                            expect(page.locator(".submission-timing dd")).to_have_text(
                                [f"0.500 {unit}", f"0.500 {unit}", f"1.000 {unit}"]
                            )
                            if width == 320 and kind == "accepted":
                                timing = page.locator(".submission-timing")
                                assert timing.evaluate("""el => {
                                    const right = [...el.querySelectorAll('dd')].map(
                                        dd => dd.getBoundingClientRect().right);
                                    return Math.max(...right) - Math.min(...right) < 1;
                                }""")
                                timing.screenshot(path=str(out / f"{language}-320-timing.png"))
                            assert (label in text) == (kind == "accepted")
                            expect(page.locator(".batch-times")).to_have_count(
                                int(kind == "accepted")
                            )
                            schedule = page.locator(".batch-schedule")
                            expect(schedule).to_have_count(int(kind == "accepted"))
                            if kind == "accepted":
                                expect(schedule).to_contain_text(
                                    "100 毫秒" if language == "zh-hans" else "100 ms pause"
                                )
                                assert "12.500" in text and "3.000" in text
                                expect(page.locator(".gpu-summary dd")).to_have_text(
                                    ["12.500 ms", "3.000 ms"]
                                )
                                assert page.locator(".gpu-summary dd").evaluate_all(
                                    """cells => cells.every(cell => cell.scrollWidth <= cell.clientWidth
                                    && cell.offsetHeight <= parseFloat(getComputedStyle(cell).lineHeight) + 1)"""
                                )
                                check_batch_times(
                                    page, [f"{n}.000" for n in range(1, 6)], 5, opened=False
                                )
                            if kind == "batch-failed":
                                assert (
                                    "重复批次仍可能失败"
                                    if language == "zh-hans"
                                    else "Repeated batches can fail"
                                ) in text
                            assert page.locator(
                                'a[href="' + reverse("showcase:share", args=[job.pk]) + '"]'
                            ).count() == int(kind == "accepted")
                            assert page.evaluate(
                                "document.documentElement.scrollWidth <= innerWidth + 1"
                            )
                            box = page.locator(".result-panel").bounding_box()
                            assert box and box["x"] >= 0 and box["x"] + box["width"] <= width + 1
                            if width == 390 and kind == "accepted":
                                page.screenshot(
                                    path=str(out / (language + "-390.png")), full_page=True
                                )
                            record["checks"].append(
                                {"language": language, "width": width, "case": kind, "passed": True}
                            )
                        page.goto(address + reverse("problem", args=[version.problem_id]))
                        body = page.locator("body").inner_text()
                        assert (
                            "GPU 整卡时段" if language == "zh-hans" else "GPU device-slot budget"
                        ) in body
                        assert "CPU 练习额度" not in body and "CPU practice budget" not in body
                        assert page.locator('button[name="mode"][value="run"]').is_disabled()
                        assert page.locator('button[name="mode"][value="submit"]').is_disabled()
                        recheck = page.locator("[data-readiness-url]")
                        with page.expect_response(
                            address + recheck.get_attribute("data-readiness-url")
                        ):
                            recheck.press("Enter")
                        expect(page.locator("#judge-message")).to_have_text(
                            "此站点未启用 CUDA 评测。"
                            if language == "zh-hans"
                            else "CUDA evaluation is not enabled on this site."
                        )
                        assert page.evaluate(
                            "document.documentElement.scrollWidth <= innerWidth + 1"
                        )
                        assert "PRIVATE_REFERENCE_SENTINEL" not in body
                        assert "PROTECTED_CASE_SENTINEL" not in body
                        assert (
                            "数值结果按绝对容差" if language == "zh-hans" else "absolute tolerance"
                        ) in body
                        if language == "en":
                            assert "submit kernel source. Write results" in body
                        if width == 390:
                            page.screenshot(
                                path=str(out / (language + "-390-practice.png")), full_page=True
                            )
                        record["closed_practice_checks"].append(
                            {"language": language, "width": width, "passed": True}
                        )
                        page.goto(address + "/practice/?language=cuda&max_gpu_seconds=180")
                        rows = page.locator(".problem-row")
                        assert set(rows.evaluate_all("rows => rows.map(row => row.pathname)")) == {
                            reverse("problem", args=[slug])
                            for slug in (
                                version.problem_id,
                                "cuda-vector-add",
                                "cuda-matrix-product",
                            )
                        }
                        assert all(
                            "CUDA / NVRTC / gVisor" in text for text in rows.all_inner_texts()
                        )
                        assert page.evaluate(
                            "document.documentElement.scrollWidth <= innerWidth + 1"
                        )
                        fields = page.locator(".filters label").evaluate_all("""elements => elements.map(e => ({
                            top: Math.round(e.getBoundingClientRect().top),
                            bottom: e.querySelector('input,select').getBoundingClientRect().bottom
                        }))""")
                        for top in {field["top"] for field in fields}:
                            bottoms = [field["bottom"] for field in fields if field["top"] == top]
                            assert max(bottoms) - min(bottoms) <= 2
                        if width == 390:
                            page.screenshot(
                                path=str(out / (language + "-390-discovery.png")), full_page=True
                            )
                        record["discovery_checks"].append(
                            {"language": language, "width": width, "passed": True}
                        )
                    try:
                        record["cuda_editor_checks"].append(
                            check_cuda_editor(page, address, version.problem_id, out, language)
                        )
                    except Exception:
                        page.screenshot(
                            path=str(out / (language + "-cuda-failure.png")), full_page=True
                        )
                        raise
                    assert not errors, errors
                    context.close()
                check_gpu_showcase(
                    browser, address, user, other, password, version, showcase_fixtures, out, record
                )
                context = browser.new_context()
                page = context.new_page()
                login(page, other.username)
                response = page.goto(address + reverse("submission", args=[jobs["accepted"].pk]))
                assert (
                    response.status == 404
                    and "PRIVATE_LEARNER_SOURCE_SENTINEL" not in page.locator("body").inner_text()
                )
                record["other_account_denied"] = True
                for language, job in pending_jobs.items():
                    record["pending_status"].append(
                        check_pending_status(
                            browser, address, context.storage_state(), job, language
                        )
                    )
                context.close()
            finally:
                browser.close()
        assert not GPUDevice.objects.exists()
        assert set(status_jobs.values_list("pk", flat=True)) == original_status_ids
        assert (
            status_jobs.filter(
                pk__in=[j.pk for j in pending_jobs.values()], status="running"
            ).count()
            == 2
        )
        record["manual_refresh_preserved_submission_ids"] = True
        record["passed"] = True
    finally:
        save()
    print(json.dumps({"passed": True, "report": str(out / "result.json")}), flush=True)


if __name__ == "__main__":
    from scripts.ci_diagnostics import run_browser_check

    run_browser_check(main)
