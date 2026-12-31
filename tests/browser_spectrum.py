"""Compare the spectrum controls to independent, fixed interval calculations."""

import math
from pathlib import Path

from playwright.sync_api import expect


def exercise_spectrum(page, output, label):
    lab = page.locator(".spectrum-lab")
    with page.expect_download() as download:
        page.locator('a[download="diphoton-pairs-v1.csv"]').press("Enter")
    sample = download.value
    assert sample.suggested_filename == "diphoton-pairs-v1.csv"
    original = Path(__file__).resolve().parents[1] / "static/diphoton-pairs-v1.csv"
    assert sample.path().read_bytes() == original.read_bytes()
    expect(lab).to_be_visible()
    assert lab.locator("svg").evaluate("""svg => {
        const box = svg.getBoundingClientRect();
        return [...svg.querySelectorAll("text")].every(text => {
            const r = text.getBoundingClientRect();
            return r.left >= box.left && r.right <= box.right
                && r.top >= box.top && r.bottom <= box.bottom;
        });
    }""")
    assert lab.locator("[data-edge]").evaluate_all("""labels => {
        const ticks = labels.map(label => label.getBoundingClientRect());
        return ticks.length === 7 && ticks.every((tick, i) => i === 0
            || tick.left >= ticks[i - 1].right + 3
            || Math.abs(tick.y - ticks[i - 1].y) > 8);
    }""")
    low, high = lab.get_by_role("combobox").all()
    expect(lab.locator("[data-result]")).to_have_text("12.00 ± 3.81")
    lab.locator('[data-window="1,5"]').press("Enter")
    expect(lab.locator("[data-result]")).to_have_text("12.00 ± 4.32")
    expect(lab.locator("[data-wider]")).to_be_visible()
    lab.locator('[data-window="1,2"]').press("Space")
    expect(lab.locator("[data-negative]")).to_be_visible()
    expect(lab.locator("[data-contamination]")).to_be_visible()
    lab.locator("summary").press("Enter")
    expect(lab.locator("tbody tr")).to_have_count(6)
    # A generic nowrap rule used to make the first English heading run into Count.
    assert lab.locator("th, td").evaluate_all("""cells => cells.every(cell => {
        const box = cell.getBoundingClientRect();
        const range = document.createRange();
        range.selectNodeContents(cell);
        return [...range.getClientRects()].every(r => r.left >= box.left + 1 && r.right <= box.right - 1);
    })""")
    boundaries = [80, 110, 120, 130, 140, 150, 180]
    events = [3, 1, 6, 8, 1, 3]
    bars = lab.locator("[data-histogram] rect")
    # All bars share a single density scale. The wide first bin contains
    # three events and must be as tall as its narrow one-event neighbour.
    sizes = bars.evaluate_all(
        "(bars) => bars.map(r => [r.width.baseVal.value,r.height.baseVal.value])"
    )
    assert sizes[0][0] == 3 * sizes[1][0] and sizes[0][1] == sizes[1][1]
    for (w, h), n in zip(sizes, events, strict=True):
        assert math.isclose(w * h / n, sizes[1][0] * sizes[1][1])
    for start in range(1, 5):
        high.select_option("5")
        low.select_option(str(start))
        for end in range(start + 1, 6):
            high.select_option(str(end))
            assert low.locator("option:enabled").count() == end - 1
            assert high.locator("option:enabled").count() == 5 - start
            assert lab.locator("rect.inside").count() == end - start
            side = sum(events[:start]) + sum(events[end:])
            window = 22 - side
            outside = boundaries[start] - 80 + 180 - boundaries[end]
            k = 100 / outside - 1
            uncertainty = math.hypot(math.sqrt(window), k * math.sqrt(side))
            expect(lab.locator("[data-count-a]")).to_have_text(str(window))
            expect(lab.locator("[data-count-b]")).to_have_text(str(side))
            expect(lab.locator("[data-background]")).to_have_text(f"{k * side:.2f}")
            expect(lab.locator("[data-result]")).to_have_text(
                f"{window - k * side:.2f} ± {uncertainty:.2f}"
            )
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    lab.locator('[data-window="2,4"]').press("Enter")
    expect(lab.locator("[data-net]")).to_contain_text("12.00")
    expect(lab.locator("[data-ratio]")).to_contain_text("20 / 80")
    lab.screenshot(path=output / f"spectrum-{label}.png")
    lab.locator("summary").press("Enter")
