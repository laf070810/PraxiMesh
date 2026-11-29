"""Walk the private practice history through the same links a learner uses."""

from django.urls import reverse
from playwright.sync_api import expect


def check_history(page, base, problem, first, second, expected_scores, width, *, expected_source):
    page.set_viewport_size({"width": width, "height": 900})
    history = reverse("problem_history", args=[problem])
    problem_url = reverse("problem", args=[problem])
    page.goto(base + problem_url)
    draft = page.locator("#source").input_value()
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
    detail = reverse("submission", args=[first])
    page.locator(f'.timing-pair a[href="{detail}"]').press("Enter")
    submitted = page.locator(".source-view code").text_content()
    assert submitted == expected_source and draft != submitted
    page.locator(f'a[href="{reverse("edit_submission", args=[first])}"]').press("Enter")
    expect(page.locator(".cm-content")).to_be_visible()
    expect(page.locator("#source")).to_have_value(submitted)
    page.locator(f'.notice a[href="{problem_url}"]').press("Enter")
    expect(page.locator("#source")).to_have_value(draft)
    return comparison
