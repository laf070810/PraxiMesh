"use strict";

(() => {
  const lab = document.querySelector(".backward-lab");
  if (!lab) return;
  const one = (selector) => lab.querySelector(selector);
  const all = (selector) => lab.querySelectorAll(selector);
  const slider = one("input");
  const start = { W: 1, b: 0, v: 1, c: 0 };
  const inputs = [-1, 2];
  let batch = "both";
  let parameter = "c";

  // The target is 1 for both examples. Round only the displayed values.
  const number = (value) => String(Number(value.toFixed(8))).replace("-", "−");
  const factor = (value) => (value < 0 ? `(${number(value)})` : number(value));
  function forward(x, { W, b, v, c }) {
    const h = Math.max(0, W * x + b);
    return { x, h, y: v * h + c };
  }

  function step(xs, rate) {
    const gradient = { W: 0, b: 0, v: 0, c: 0 };
    const rows = xs.map((x) => {
      const { h, y } = forward(x, start);
      const g = (2 * (y - 1)) / xs.length;
      const slope = h > 0 ? 1 : 0;
      const terms = {
        W: [g, start.v, slope, x],
        b: [g, start.v, slope],
        v: [g, h],
        c: [g],
      };
      const contributions = {};
      for (const [key, factors] of Object.entries(terms)) {
        contributions[key] = factors.reduce((a, b) => a * b);
        gradient[key] += contributions[key];
      }
      return { x, h, y, g, terms, contributions };
    });
    const next = {};
    for (const key of Object.keys(start)) {
      next[key] = start[key] - rate * gradient[key];
    }
    const updated = xs.map((x) => forward(x, next));
    const loss = (points) =>
      points.reduce((sum, { y }) => sum + (y - 1) ** 2, 0) / points.length;
    return {
      rows,
      gradient,
      next,
      updated,
      before: loss(rows),
      after: loss(updated),
    };
  }

  function render() {
    const rate = Number(slider.value);
    const xs = batch === "both" ? inputs : [inputs[batch === "first" ? 0 : 1]];
    const { rows, gradient, next, updated, before, after } = step(xs, rate);
    all("[data-batch]").forEach((button) => {
      button.setAttribute(
        "aria-pressed",
        String(button.dataset.batch === batch),
      );
    });
    all("[data-parameter]").forEach((button) => {
      button.setAttribute(
        "aria-pressed",
        String(button.dataset.parameter === parameter),
      );
    });
    all("[data-rule]").forEach((line) => {
      line.hidden = line.dataset.rule !== parameter;
    });
    const lines = all("[data-contribution]");
    all("[data-sample]").forEach((card, index) => {
      const row = rows[index];
      const line = lines[index];
      card.hidden = line.hidden = !row;
      if (!row) return;
      const { x, h, y, g, terms, contributions } = row;
      card.querySelector("[data-x]").textContent = `x = ${number(x)}`;
      card.querySelector("[data-h]").textContent = `h = ${number(h)}`;
      card.querySelector("[data-y]").textContent = `ŷ = ${number(y)}`;
      card.querySelector("[data-derivative]").textContent =
        `g = 2 × ${factor(y - 1)} / ${rows.length} = ${number(g)}`;
      line.querySelector("span").textContent = `x = ${number(x)}`;
      const product =
        parameter === "c" ? "g" : terms[parameter].map(factor).join(" × ");
      line.querySelector("b").textContent =
        `${product} = ${number(contributions[parameter])}`;
    });
    const grad = gradient[parameter];
    const sum = rows
      .map((row) => factor(row.contributions[parameter]))
      .join(" + ");
    one("[data-total]").textContent =
      `∂L/∂${parameter} = ${rows.length > 1 ? sum + " = " : ""}${number(grad)}`;
    one("[data-rate]").textContent = rate.toFixed(2);
    one("[data-update]").textContent =
      `${parameter}′ = ${start[parameter]} − ${rate.toFixed(2)} × ${factor(grad)} = ${number(next[parameter])}`;
    all("[data-change]").forEach((field) => {
      const key = field.dataset.change;
      field.textContent = `${start[key]} → ${number(next[key])}`;
      field.parentElement.classList.toggle("selected", key === parameter);
    });
    one("[data-loss]").textContent = `${number(before)} → ${number(after)}`;
    one("[data-predictions]").textContent = updated
      .map(({ x, y }) => `ŷ′(${number(x)}) = ${number(y)}`)
      .join(" · ");
  }

  all("[data-batch], [data-parameter]").forEach((button) => {
    button.addEventListener("click", () => {
      if (button.dataset.batch) batch = button.dataset.batch;
      if (button.dataset.parameter) parameter = button.dataset.parameter;
      render();
    });
  });
  slider.addEventListener("input", render);
  one("[data-reset]").addEventListener("click", () => {
    batch = "both";
    parameter = "c";
    slider.value = slider.defaultValue;
    render();
  });
  render();
  lab.hidden = false;
})();
