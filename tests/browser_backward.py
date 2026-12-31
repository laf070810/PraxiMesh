"""Check a small backward pass against hand-computed batches."""

from urllib.parse import urlsplit

from playwright.sync_api import expect


def backward_lesson(browser, base, language, width, artifacts, plain):
    lesson = base + "/learn/tutorial-first-backward-pass/"
    exercise = 'a[href="/problems/minibatch-update/"]'
    plain.goto(lesson)
    expect(plain.locator(".backward-lab")).to_be_hidden()
    expect(plain.locator(".article-body")).to_contain_text("0.25")
    expect(plain.locator(exercise)).to_be_visible()
    with browser.new_page(locale=language, viewport={"width": width, "height": 900}) as page:
        page.goto(base + "/")
        page.locator('.hero a[href="/learn/?kind=interactive#tutorials"]').press("Enter")
        expect(page.locator('select[name="kind"]')).to_have_value("interactive")
        form = page.locator("form.filters")
        form.locator('[name="domain"]').select_option("deep-learning")
        field = form.get_by_role("searchbox")
        field.fill("反向传播" if language == "en" else "Backpropagation")
        field.press("Enter")
        cards = page.locator("main a.card")
        expect(cards).to_have_count(1)
        cards.press("Enter")
        assert page.url == lesson + "?experiment=1"
        lab = page.locator(".backward-lab")
        expect(lab).to_be_visible()
        assert lab.bounding_box()["y"] < page.locator(".article-body").bounding_box()["y"]
        expect(lab.locator("h2")).to_have_text(
            "Trace the error backward" if language == "en" else "把误差传回去"
        )
        requests = []
        page.on("request", lambda request: requests.append(request.method))
        slider = lab.get_by_role("slider")
        loss = lab.locator("[data-loss]")

        def parameter(key, contributions, total):
            button = lab.locator(f'[data-parameter="{key}"]')
            button.press("Space")
            expect(button).to_be_focused()
            expect(button).to_have_attribute("aria-pressed", "true")
            expect(lab.locator(f'[data-rule="{key}"]')).to_be_visible()
            expect(lab.locator("[data-contribution]:visible b")).to_have_text(contributions)
            expect(lab.locator("[data-total]")).to_have_text(f"∂L/∂{key} = {total}")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        def together():
            expect(lab.locator("[data-change]")).to_have_text(
                ["1 → 0.5", "0 → −0.25", "1 → 0.5", "0 → 0"]
            )
            expect(lab.locator("[data-predictions]")).to_have_text("ŷ′(−1) = 0 · ŷ′(2) = 0.375")
            expect(loss).to_have_text("1 → 0.6953125")

        together()
        parameter("c", ["g = −1", "g = 1"], "(−1) + 1 = 0")
        parameter("v", ["(−1) × 0 = 0", "1 × 2 = 2"], "0 + 2 = 2")
        parameter("b", ["(−1) × 1 × 0 = 0", "1 × 1 × 1 = 1"], "0 + 1 = 1")
        parameter("W", ["(−1) × 1 × 0 × (−1) = 0", "1 × 1 × 1 × 2 = 2"], "0 + 2 = 2")
        lab.screenshot(path=artifacts / f"backward-{language}-{width}.png")
        slider.press("Home")
        expect(lab.locator("[data-change]")).to_have_text(["1 → 1", "0 → 0", "1 → 1", "0 → 0"])
        expect(loss).to_have_text("1 → 1")
        lab.locator("[data-reset]").click()
        lab.locator('[data-batch="first"]').press("Enter")
        parameter("c", ["g = −2"], "−2")
        expect(lab.locator("[data-change]")).to_have_text(["1 → 1", "0 → 0", "1 → 1", "0 → 0.5"])
        expect(loss).to_have_text("1 → 0.25")
        lab.locator('[data-batch="second"]').press("Enter")
        parameter("W", ["2 × 1 × 1 × 2 = 4"], "4")
        expect(lab.locator("[data-change]")).to_have_text(
            ["1 → 0", "0 → −0.5", "1 → 0", "0 → −0.5"]
        )
        expect(loss).to_have_text("1 → 2.25")
        for _ in range(3):
            slider.press("ArrowLeft")
        expect(lab.locator("[data-rate]")).to_have_text("0.10")
        expect(loss).to_have_text("1 → 0.36")
        slider.press("End")
        expect(loss).to_have_text("1 → 4")
        lab.locator("[data-reset]").press("Enter")
        together()
        expect(lab.locator('[data-parameter="c"]')).to_have_attribute("aria-pressed", "true")
        assert not requests
        page.locator(exercise).press("Enter")
        assert urlsplit(page.url).path == "/problems/minibatch-update/"
        return True
