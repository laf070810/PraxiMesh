"""Exercise a learning path through an owned local site and its real worker."""

import argparse
import json
import os
import secrets
import stat
import sys
import tempfile
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from browser_community import delete_account, expect_login_redirect, register
from browser_editor import fill
from browser_notes import exercise_notes
from browser_paging import exercise_paging
from browser_pixels import exercise_pixels
from browser_rover import exercise_rover
from browser_run_feedback import open_run_record
from browser_runtime import launch_chromium
from browser_spectrum import exercise_spectrum
from browser_staging import exercise_staging
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def explore_switches(tab, output, language):
    lab = tab.locator(".xor-lab")
    expect(lab).to_be_visible()
    expect(lab.locator("h2")).to_have_text(
        "哪条路能点亮灯？" if language == "zh" else "Which path lights the lamp?"
    )
    switches = lab.locator(".xor-pair button")
    switches.first.press("Space")
    expect(switches.first).to_be_focused()
    expect(lab.locator("[data-expression]")).to_have_text("0 + 0 = 0")
    switches.last.press("Enter")
    expect(lab.locator("[data-z]")).to_have_text(["-1", "1"])
    expect(lab.locator("[data-h]")).to_have_text(["0", "1"])
    expect(lab.locator("[data-lit]")).to_be_visible()
    for negative, values in [(False, ["0", "1", "1", "0"]), (True, ["0", "-1", "1", "0"])]:
        if negative:
            lab.locator("input").press("Space")
        expect(lab.locator("[data-y]")).to_have_text(values)
        for i, value in enumerate(values):
            lab.locator(".xor-grid button").nth(i).click()
            expect(lab.locator("[data-expression]")).to_have_text(
                f"{int(i == 2)} {'−' if negative else '+'} {int(i == 1)} = {value}"
            )
            assert lab.locator("[data-lit]").is_visible() == (value == "1")
            assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            if i == 1 and negative:
                lab.screenshot(path=output / f"xor-{language}.png")
    lab.locator("input").uncheck()
    expect(lab.locator("[data-negative]")).to_be_hidden()


def explore_routes(tab, output, language):
    lab = tab.locator(".route-lab")
    expect(lab).to_be_visible()
    cells = lab.locator(".route-grid button")
    more = lab.locator("[data-next]")

    def result(cost, count):
        expect(lab.locator("[data-cost]")).to_have_text(str(cost) if count else "−1")
        expect(lab.locator("[data-count]")).to_have_text(str(count))
        assert more.is_enabled() == (count > 1)
        assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")

    result(5, 3)
    lab.screenshot(path=output / f"route-map-{language}.png")
    cells.nth(1).press("Space")
    expect(cells.nth(1)).to_be_focused()
    result(5, 1)
    lab.locator("input").check()
    expect(cells.nth(2).locator("span")).to_have_text("[-1, 0]")
    lab.locator('[data-map="ties"]').click()
    result(5, 6)
    directions = set()
    for _ in range(6):
        directions.add(lab.locator("[data-directions]").inner_text())
        more.press("Enter")
    assert len(directions) == 6
    cells.nth(4).click()
    result(5, 2)
    expect(cells.last.locator("span")).to_have_text("[5, 2]")
    lab.locator('[data-map="detour"]').click()
    result(5, 1)
    cells.nth(4).click()
    result(7, 1)
    lab.locator('[data-map="free"]').click()
    result(0, 2)
    cells.nth(1).click()
    cells.nth(2).click()
    result(-1, 0)
    expect(lab.locator("[data-none]")).to_be_visible()
    lab.locator("[data-reset]").click()
    result(0, 2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "pack",
        choices=[
            "observatory",
            "tiny-network",
            "diphoton",
            "mini-transformer",
            "mini-git",
            "http-notes",
            "virtual-memory",
            "rover",
            "image-edges",
        ],
    )
    parser.add_argument("--temporary-site", type=Path, required=True)
    parser.add_argument("--extended", action="store_true")
    options = parser.parse_args()
    directory = options.temporary_site.resolve(strict=True)
    base = os.environ["BROWSER_URL"]
    assert directory.parent == Path(tempfile.gettempdir()).resolve()
    assert (
        directory.name.startswith("praximesh-browser-") and directory.stat().st_uid == os.getuid()
    )
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    assert os.environ["PRAXIMESH_MODE"] == "local" and os.environ["DATABASE_URL"] == ""
    assert os.environ["BROWSER_JUDGE"] == "1"
    assert Path(os.environ["SQLITE_PATH"]).resolve(strict=True) == directory / "app.sqlite3"
    assert base == f"http://127.0.0.1:{urlsplit(base).port}"
    output = Path(os.environ["BROWSER_ARTIFACTS"])
    pack = options.pack
    warmup = {"tiny-network": "gradient-step", "diphoton": "dot-product"}.get(pack)
    stages = {
        "mini-transformer": ("attention", "normalization", "block", "increment"),
        "mini-git": ("stage", "status", "merge", "replay"),
        "http-notes": ("route", "read", "guard", "serve"),
    }.get(pack)
    if stages:
        project_path = f"/projects/{pack}/revisions/1/"
        project_title, first_stage, prefix = {
            "mini-transformer": (
                "A Mini Transformer in plain Python",
                "Attend to a prefix",
                "decoder",
            ),
            "mini-git": ("Build a Mini Git in Python", "Stage selected changes", "mini-git"),
            "http-notes": (
                "Build an HTTP notes service in Python",
                "Route a request",
                "http-notes",
            ),
        }[pack]
    accepted = {}
    result = output / f"{pack}-browser.json"
    result.unlink(missing_ok=True)
    content = json.loads((ROOT / f"content/candidates/{pack}.json").read_bytes())
    node = next(n for n in content["nodes"] if n["kind"] == "path")
    slug = node["id"]
    path = f"/learn/{slug}/"
    problems = content["problems"]
    if warmup:
        base_problems = json.loads((ROOT / "content/starter.json").read_bytes())["problems"]
        problems.insert(0, next(p for p in base_problems if p["id"] == warmup))
    variants = pack.replace("-", "_") + "_incorrect_solutions.json"
    solutions = json.loads((ROOT / "tests" / variants).read_bytes())
    paths = [f"/problems/{p['id']}/" for p in problems]
    jobs = []
    errors = []
    with sync_playwright() as pw:
        browser = launch_chromium(pw)
        page = browser.new_page(locale="zh-CN", viewport={"width": 1366, "height": 768})
        mobile = browser.new_page(locale="en-US", viewport={"width": 320, "height": 740})
        account = {
            "username": pack + "-" + uuid.uuid4().hex[:10],
            "password": secrets.token_urlsafe(32),
            "page": page,
            "created": False,
            "deleted": False,
        }

        def check_project(tab):
            project = tab.locator(f'[data-project-progress="{pack}"]')
            expect(project.locator("progress")).to_have_attribute("max", "4")
            expect(project.locator("progress")).to_have_attribute("value", str(len(accepted)))
            step = project.locator("[data-next-stage]")
            missing = [key for index, key in enumerate(stages) if index not in accepted]
            if missing:
                expect(step).to_have_attribute("href", f"{project_path}stages/{missing[0]}/")
            else:
                expect(step).to_have_count(0)
            return project

        def progress(count):
            page.goto(base + path)
            bar = page.locator(".path-progress progress")
            expect(bar).to_have_attribute("max", str(len(paths)))
            expect(bar).to_have_attribute("value", str(count))
            if stages:
                page.goto(base + f"/practice/?project={pack}&state=completed")
                expect(page.locator("a.problem-row")).to_have_count(count)
                page.locator(f'main a[href="{project_path}"]').click()
                check_project(page)
                expect(page.locator("main")).to_contain_text(f"已通过 {count} / 4 个阶段")
                cards = page.locator("main article.card")
                expect(cards).to_have_count(4)
                for i, card in enumerate(cards.all()):
                    evidence = card.locator('a[href^="/submissions/"]')
                    if i in accepted:
                        expect(evidence).to_have_attribute("href", f"/submissions/{accepted[i]}/")
                    else:
                        expect(evidence).to_have_count(0)

        def grade(index, source, mode, title):
            if stages:
                page.goto(base + project_path + "stages/" + stages[index] + "/")
                page.locator(f'a.button[href="{paths[index]}"]').click()
            else:
                page.goto(base + paths[index])
            fill(page, source)
            page.locator(f'button[name="mode"][value="{mode}"]').click()
            if mode == "run":
                open_run_record(page)
            expect(page.locator(".result-panel h2")).to_have_text(title, timeout=120000)
            identity = str(uuid.UUID(page.url.rstrip("/").rsplit("/", 1)[-1]))
            assert page.url == base + f"/submissions/{identity}/"
            jobs.append(identity)
            if mode == "submit" and title == "通过":
                accepted[index] = identity
                if stages:
                    project = check_project(page)
                    if len(accepted) == 1:
                        project.locator("h3 a").click()
                        assert page.url == base + project_path
            elif stages:
                expect(page.locator("[data-project-progress]")).to_have_count(0)

        try:
            for tab, title, language in (
                (page, node["title"], "zh"),
                (
                    mobile,
                    {
                        "tiny-network": "Train a small neural network from scratch",
                        "observatory": "Dynamic programming at the observatory",
                        "diphoton": "From two photons to a mass spectrum",
                        "mini-transformer": "Build a Mini Transformer from scratch",
                        "mini-git": "Build a Mini Git",
                        "http-notes": "Build an HTTP notes service in Python",
                        "virtual-memory": "Build a pager in Python",
                        "rover": "The last day of a rover mission",
                        "image-edges": "From pixels to edges",
                    }[pack],
                    "en",
                ),
            ):
                tab.on("pageerror", lambda error: errors.append(type(error).__name__))
                tab.goto(base + "/")
                tab.locator(f'a.path-banner[href="{path}"]').click()
                expect(tab.locator("h1")).to_contain_text(title)
                assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                tab.screenshot(path=output / f"{pack}-{language}.png", full_page=True)
                tab.goto(base + f"/practice/?path={slug}")
                rows = tab.locator("a.problem-row")
                expect(rows).to_have_count(len(paths))
                assert {r.get_attribute("href") for r in rows.all()} == set(paths)
                for i, step in enumerate(node["steps"][::2]):
                    lesson = f"/learn/{step['target']}/"
                    tab.goto(base + lesson)
                    if step["target"] == "tutorial-edge-filter":
                        exercise_pixels(tab, output, language)
                    if step["target"] == "tutorial-rover-horizon":
                        exercise_rover(tab, output, language)
                    if step["target"] == "tutorial-frame-race":
                        exercise_paging(tab, output, language)
                    if step["target"] == "tutorial-stale-edit":
                        exercise_notes(tab, output, language)
                    if step["target"] == "tutorial-staging":
                        exercise_staging(tab, output, language)
                    if step["target"] == "tutorial-route-ties":
                        explore_routes(tab, output, language)
                    if step["target"] == "tutorial-xor-lights":
                        explore_switches(tab, output, language)
                    if step["target"] == "tutorial-mass-window":
                        exercise_spectrum(tab, output, language)
                    tab.locator(f'a[href="{paths[i]}"]').first.click()
                    expect(tab.locator(f'a[href="{lesson}"]').first).to_be_visible()
                    assert tab.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")

            if stages:
                mobile.goto(base + project_path)
                expect(mobile.locator("h1")).to_contain_text(project_title)
                for key in stages:
                    mobile.goto(base + project_path + f"stages/{key}/")
                    assert mobile.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                mobile.screenshot(path=output / f"{prefix}-{stages[-1]}-en.png", full_page=True)
            register(account, base)
            if warmup:
                plain = browser.new_page(locale="en-US", java_script_enabled=False)
                slug_id, lab, text = {
                    "tiny-network": ("tutorial-xor-lights", ".xor-lab", "|A − B|"),
                    "diphoton": ("tutorial-mass-window", ".spectrum-lab", "3.81"),
                }[pack]
                plain.goto(base + f"/learn/{slug_id}/")
                expect(plain.locator(lab)).to_be_hidden()
                expect(plain.locator(".article-body")).to_contain_text(text)
                plain.close()
                # A pass earned before enrollment counts toward this path.
                grade(0, problems[0]["reference"], "submit", "通过")
            elif pack == "image-edges":
                with browser.new_page(locale="en-US", java_script_enabled=False) as plain:
                    plain.goto(base + "/learn/tutorial-edge-filter/")
                    expect(plain.locator(".pixels-lab")).to_be_hidden()
                    expect(plain.locator(".article-body")).to_contain_text("[0, 0, 6, 6, 0, 0]")
                    expect(plain.locator('a[href="/problems/kernel-scan/"]').first).to_be_visible()
            elif pack == "rover":
                with browser.new_page(locale="en-US", java_script_enabled=False) as plain:
                    plain.goto(base + "/learn/tutorial-rover-horizon/")
                    expect(plain.locator(".rover-lab")).to_be_hidden()
                    expect(plain.locator(".article-body")).to_contain_text("5.5")
                    expect(
                        plain.locator('a[href="/problems/rover-planner/"]').first
                    ).to_be_visible()
            elif pack == "virtual-memory":
                with browser.new_page(locale="en-US", java_script_enabled=False) as plain:
                    plain.goto(base + "/learn/tutorial-frame-race/")
                    expect(plain.locator(".paging-lab")).to_be_hidden()
                    expect(plain.locator(".article-body")).to_contain_text("nine faults")
            elif options.extended and options.pack == "observatory":
                page.goto(base + "/challenges/first-regression-2027/")
                expect(page.locator('a[href*="/tasks/"]')).to_have_count(3)
                page.locator(".gradient-warmup > summary").press("Enter")
                expect(page.locator(".gradient-lab")).to_be_visible()
                join = page.locator('button[name="action"][value="join"]')
                if join.count():
                    join.click()
                    expect(page.locator("#challenge-progress")).to_contain_text("0 / 3")
                else:
                    expect(page.locator(".page-heading")).to_contain_text("已结束")
                page.screenshot(path=output / "extended-regression.png", full_page=True)
            page.goto(base + path)
            page.get_by_role("button", name="加入我的路径").click()
            start = 1 if warmup else 0
            progress(start)
            first = problems[start]
            grade(start, first["reference"], "run", "通过")
            progress(start)
            grade(start, solutions[first["id"]][1]["source"], "submit", "答案有误")
            progress(start)
            # Learners can jump to the integration task before its components.
            order = [len(paths) - 1, *range(start, len(paths) - 1)]
            for count, index in enumerate(order, start=start + 1):
                grade(index, problems[index]["reference"], "submit", "通过")
                progress(count)
                page.goto(base + "/me/")
                if stages:
                    project = check_project(page)
                    if count == 1:
                        page.locator("main .learner-projects").screenshot(
                            path=output / f"{prefix}-resume-zh.png"
                        )
                        plain = browser.new_page(
                            locale="en-US",
                            java_script_enabled=False,
                            storage_state=page.context.storage_state(),
                            viewport={"width": 320, "height": 740},
                        )
                        plain.goto(base + "/me/")
                        step = check_project(plain).locator("[data-next-stage]")
                        expect(step).to_contain_text(first_stage)
                        assert plain.evaluate("document.documentElement.scrollWidth <= innerWidth")
                        plain.locator(".learner-projects").screenshot(
                            path=output / f"{prefix}-resume-en-mobile.png"
                        )
                        step.focus()
                        step.press("Enter")
                        expect(plain).to_have_url(base + project_path + f"stages/{stages[0]}/")
                        if pack == "mini-git":
                            plain.goto(base + "/learn/tutorial-staging/")
                            expect(plain.locator(".staging-lab")).to_be_hidden()
                            expect(plain.locator(".article-body")).to_contain_text("A, B, C")
                        if pack == "http-notes":
                            plain.goto(base + "/learn/tutorial-stale-edit/")
                            expect(plain.locator(".notes-lab")).to_be_hidden()
                            expect(plain.locator(".article-body")).to_contain_text("If-Match")
                        plain.close()
                    elif count == len(stages):
                        expect(project.locator(".project-result")).to_have_attribute(
                            "href", f"/submissions/{accepted[3]}/"
                        )
                summary = page.locator(f'[data-path-progress="{slug}"]')
                expect(summary.locator("progress")).to_have_attribute("value", str(count))
                if count < len(paths):
                    expect(summary.locator("[data-next-exercise]")).to_have_attribute(
                        "href", paths[count - 1]
                    )
                else:
                    expect(summary.locator("[data-next-exercise]")).to_have_count(0)
            if stages:
                page.goto(base + project_path)
                page.screenshot(path=output / f"{prefix}-complete-zh.png", full_page=True)
            page.goto(base + f"/practice/?path={slug}&state=completed")
            expect(page.locator("a.problem-row")).to_have_count(len(paths))
            expect_login_redirect(mobile, base, base + f"/submissions/{jobs[-1]}/")
            assert not errors and len(set(jobs)) == len(paths) + 2
        finally:
            if account["created"]:
                delete_account(account, base)
            browser.close()
        result.write_text(json.dumps({"jobs": jobs, "passed": True, "deleted": account["deleted"]}))
        print(f"{slug} completed with {len(paths)} formal passes and private progress.")


if __name__ == "__main__":
    from scripts.ci_diagnostics import run_browser_check

    run_browser_check(main)
