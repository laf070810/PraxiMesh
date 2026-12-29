"""Walk the private practice history through the same links a learner uses."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import connection
from django.urls import reverse
from playwright.sync_api import expect


def check_pending_status(browser, base, storage_state, job, language):
    """Exercise reads of one pending fixture in the runner's private, judge-disabled DB."""
    path = reverse("submission", args=[job.pk])
    api = base + reverse("submission_status", args=[job.pk])
    cookie = {"name": "django_language", "value": language, "url": base}
    english = language == "en"
    queued, running = ("Queued", "Judging") if english else ("排队中", "正在评测")
    refresh = "Refresh submission status" if english else "刷新提交状态"
    stopped = (
        "Cannot read the status right now. Refresh or log in again."
        if english
        else "暂时无法读取状态，请刷新页面或重新登录。"
    )
    context = browser.new_context(locale=language, storage_state=storage_state)
    try:
        context.add_cookies([cookie])
        page = context.new_page()
        page.clock.install()
        calls = []
        page.on(
            "request", lambda request: calls.append(request.method) if request.url == api else None
        )
        page.route(api, lambda route: route.fulfill(status=503, body=""))
        page.goto(base + path)
        heading = page.locator("#submission-state")
        notice = page.locator("#poll-status")
        expect(heading).to_have_text(queued)
        expect(page.get_by_role("link", name=refresh)).to_have_attribute("href", path)

        def poll():
            with page.expect_response(lambda response: response.url == api):
                page.clock.fast_forward(15_000)

        poll()
        expect(notice).to_contain_text("retrying" if english else "正在重试")
        page.unroute(api)

        def advance_fixture():
            # Playwright's event loop is active on this thread. The DB thread owns its connection.
            with closing(connection):
                return type(job).objects.filter(pk=job.pk, status="queued").update(status="running")

        with ThreadPoolExecutor(max_workers=1) as executor:
            assert executor.submit(advance_fixture).result() == 1
        poll()
        expect(heading).to_have_text(running)
        expect(notice).to_be_empty()

        page.route(api, lambda route: route.fulfill(status=503, body=""))
        for _ in range(10):
            poll()
        expect(notice).to_have_text(stopped)
        page.clock.fast_forward(60_000)
        assert calls == ["GET"] * 12

        page.unroute(api)
        page.get_by_role("link", name=refresh).press("Enter")
        expect(page).to_have_url(base + path)
        expect(notice).to_be_empty()
        context.clear_cookies(name=settings.SESSION_COOKIE_NAME)
        poll()
        expect(notice).to_have_text(stopped)
        page.clock.fast_forward(60_000)
        assert calls == ["GET"] * 13
    finally:
        context.close()

    native = browser.new_context(java_script_enabled=False, storage_state=storage_state)
    try:
        native.add_cookies([cookie])
        page = native.new_page()
        page.goto(base + path)
        page.get_by_role("link", name=refresh).press("Enter")
        expect(page).to_have_url(base + path)
        expect(page.locator("#submission-state")).to_have_text(running)
    finally:
        native.close()
    return {"language": language, "manual_refresh": True, "status_reads": len(calls)}


def check_batch_times(page, expected, maximum, *, opened):
    chart = page.locator(".batch-times")
    summary = chart.locator("summary")
    cells = chart.locator("td")
    if not opened:
        expect(cells.first).to_be_hidden()
        summary.press("Enter")
    expect(cells.first).to_be_visible()
    expect(cells).to_have_text(expected)
    readings = cells.locator("meter").evaluate_all(
        """meters => meters.map(m => {
          const bounds = m.getBoundingClientRect();
          const cell = m.closest("td").getBoundingClientRect();
          return [m.value, m.max, bounds.width, bounds.left >= cell.left &&
            bounds.right <= cell.right && cell.right <= innerWidth + 1];
        })"""
    )
    assert [value for value, *_ in readings] == [float(value) for value in expected]
    assert all(limit == maximum and width > 30 and fits for _, limit, width, fits in readings)
    assert len({round(width) for _, _, width, _ in readings}) == 1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    summary.press("Space")
    expect(cells.first).to_be_hidden()
    summary.press("Enter")
    expect(cells.first).to_be_visible()


def display_ms(value):
    return str(Decimal(str(value)).quantize(Decimal("0.001"), ROUND_HALF_UP))


def check_recorded_batches(page, *performances):
    """Match each displayed batch to the private API response, in request order."""
    profile = performances[0]["profile"]
    assert all(p["profile"] == profile for p in performances)
    if profile == "cuda-session-v2":
        english = page.locator("html").get_attribute("lang") == "en"
        schedule = page.locator(".batch-schedule")
        expect(schedule).to_be_visible()
        expect(schedule).to_contain_text(
            "Timing starts after a 100 ms pause" if english else "每批先等 100 毫秒再开始计时"
        )
    columns = [p["samples_ms"] for p in performances]
    readings = [display_ms(value) for row in zip(*columns, strict=True) for value in row]
    check_batch_times(page, readings, max(0.001, *map(float, readings)), opened=len(columns) == 2)


def check_history(page, base, problem, first, second, expected_scores, width):
    page.set_viewport_size({"width": width, "height": 900})
    history = reverse("problem_history", args=[problem])
    page.goto(base + reverse("problem", args=[problem]))
    page.locator(f'a[href="{history}"]').press("Enter")
    expect(page.locator(".attempt-list")).to_be_visible()
    assert (
        page.locator("h1").bounding_box()["x"] == page.locator(".attempt-list").bounding_box()["x"]
    )
    baseline = page.locator(f'a[href="{history}?baseline={first}"]')
    baseline.press("Enter")
    comparison = reverse("compare_submissions", args=[first, second])
    page.locator(f'a[href="{comparison}"]').press("Enter")
    expect(page.locator(".timing-pair strong")).to_have_text(
        [value + " ms" for value in expected_scores]
    )
    assert (
        page.locator("h1").bounding_box()["x"] == page.locator(".timing-pair").bounding_box()["x"]
    )
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    for pk in (first, second):
        expect(
            page.locator(f'.timing-pair a[href="{reverse("submission", args=[pk])}"]')
        ).to_be_visible()
    assert "PRIVATE_LEARNER_SOURCE_SENTINEL" not in page.locator("main").inner_text()
    return comparison


def check_submission_editor(page, base, problem, submission_id, expected_source):
    comparison = page.url
    problem_url = reverse("problem", args=[problem])
    page.goto(base + problem_url)
    draft = page.locator("#source").input_value()
    page.goto(comparison)
    detail = reverse("submission", args=[submission_id])
    page.locator(f'.timing-pair a[href="{detail}"]').press("Enter")
    submitted = page.locator(".source-view code").text_content()
    assert submitted == expected_source and draft != submitted
    edit_url = reverse("edit_submission", args=[submission_id])
    page.locator(f'a[href="{edit_url}"]').press("Enter")
    expect(page.locator(".cm-content")).to_be_visible()
    expect(page.locator("#source")).to_have_value(submitted)
    page.locator(f'.notice a[href="{problem_url}"]').press("Enter")
    expect(page.locator("#source")).to_have_value(draft)
