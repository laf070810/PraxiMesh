"""Compare the visible rover choices with exact scores, online and offline."""

from fractions import Fraction

from playwright.sync_api import expect


def expected(k):
    valley, ridge = Fraction(0), Fraction(0)
    rows = []
    for _ in range(6):
        climb = [ridge] * k + [valley] * (4 - k)
        first = [valley + 2, sum(climb) / 4 - 1]
        second = [valley + 8, ridge + 3]
        valley = max(first)
        ridge = max(second)
        rows.append((first, second))
    return rows


def exercise_rover(page, output, name):
    lab = page.locator(".rover-lab")
    expect(lab).to_be_visible()
    english = name.startswith("en")
    days = lab.locator("#rover-days")
    chance = lab.locator("#rover-chance")
    moves = lab.locator("[data-choice]")
    places = lab.locator("[data-place]")
    report = lab.locator("[data-report]")
    totals = lab.locator(".rover-calculation b")
    verdict = lab.locator(".rover-verdict")
    body = lab.locator("tbody")
    expect(report).to_be_hidden()
    expect(days).to_have_value("2")
    expect(chance).to_have_value("75")
    expect(lab.locator("h2")).to_have_text(
        "What should the rover do today?" if english else "探测车今天做什么？"
    )
    moves.last.press("Enter")
    expect(totals).to_have_text(["4", "5.5"])
    expect(verdict).to_contain_text("1.5")
    expect(lab.locator("[data-line='1'] code")).to_have_text("−1 + (3 × 8 + 1 × 2) / 4")
    lab.locator("summary").press("Enter")
    expect(body).to_be_visible()
    lab.screenshot(path=output / f"rover-{name}.png")
    chance.press("ArrowLeft")
    expect(totals).to_have_text(["4", "4"])
    expect(verdict).to_contain_text("tie" if english else "相同")
    expect(body.locator("tr").last.locator("td").first).to_contain_text(
        "Sample" if english else "采样"
    )
    days.press("End")
    chance.press("Home")
    for k in range(5):
        if k:
            chance.press("ArrowRight")
        values = expected(k)
        expect(chance).to_have_value(str(25 * k))
        displayed = body.locator("b").all_text_contents()
        assert [float(v) for v in displayed] == [max(pair) for row in values for pair in row]
        assert [float(v) for v in totals.all_text_contents()] == values[-1][0]
        assert lab.evaluate("""lab => [lab,...lab.querySelectorAll(
          'input, button, table, th, td, .rover-calculation'
        )].every(el => el.scrollWidth <= el.clientWidth + 1)""")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    places.last.press("Space")
    expect(report).to_be_hidden()
    expect(places.last).to_have_attribute("aria-pressed", "true")
    days.press("Home")
    moves.first.press("Enter")
    expect(totals).to_have_text(["8", "3"])
    expect(verdict).to_contain_text("5")
    days.press("ArrowRight")
    expect(totals).to_have_text(["10", "11"])
    expect(verdict).to_contain_text("Switching" if english else "换一个动作")
    moves.last.press("Space")
    expect(verdict).to_contain_text("Good choice" if english else "选对了")
    lab.locator(".rover-reset").press("Enter")
    expect(report).to_be_hidden()
    expect(moves.first).to_be_focused()
