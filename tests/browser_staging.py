"""Trace one file through the interactive lesson online and offline."""

from playwright.sync_api import expect


def exercise_staging(page, output, name):
    lab = page.locator(".staging-lab")
    expect(lab).to_be_visible()
    english = name.startswith("en")
    absent = "No file" if english else "文件不存在"
    expect(lab.locator("h2")).to_have_text(
        "Will you commit B or C?" if english else "这次提交会保存 B 还是 C？"
    )
    snapshots = lab.locator("dd")
    commits = lab.locator("ol li")
    status = lab.locator(".staging-state b")
    stage = lab.locator("[data-stage]")
    commit = lab.locator("[data-commit]")
    expect(snapshots).to_have_text(['"A"', '"B"', '"C"'])
    expect(status).to_have_text(["M · Modified" if english else "M · 已修改"] * 2)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    lab.screenshot(path=output / f"staging-{name}.png")
    commit.press("Enter")
    expect(snapshots).to_have_text(['"B"', '"B"', '"C"'])
    commit.press("Space")
    expect(lab.locator("[data-skip]")).to_be_visible()
    expect(commits).to_have_text(['"A"', '"B"'])
    stage.press("Enter")
    commit.press("Enter")
    lab.locator("[data-empty]").click()
    stage.click()
    expect(snapshots).to_have_text(['"C"', '""', '""'])
    lab.locator("[data-delete]").click()
    expect(snapshots).to_have_text(['"C"', '""', absent])
    stage.click()
    lab.locator("input").fill("<b>draft</b>")
    expect(status).to_have_text(
        ["D · Deleted", "? · Untracked"] if english else ["D · 已删除", "? · 未跟踪"]
    )
    expect(lab.locator("[data-work] b")).to_have_count(0)
    commit.click()
    expect(commits).to_have_text(['"A"', '"B"', '"C"', absent])
    for version in ("D", "E", "F"):
        lab.locator("input").fill(version)
        stage.click()
        commit.click()
    expect(commits).to_have_text(['"B"', '"C"', absent, '"D"', '"E"', '"F"'])
    lab.locator("input").fill("w" * 24)
    stage.click()
    assert lab.evaluate("el => el.scrollWidth <= el.clientWidth")
    lab.locator("[data-reset]").press("Enter")
    expect(snapshots).to_have_text(['"A"', '"B"', '"C"'])
    expect(commits).to_have_text(['"A"'])
