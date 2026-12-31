(() => {
  "use strict";
  const lab = document.querySelector(".spectrum-lab");
  if (!lab) return;
  const get = (selector) => lab.querySelector(selector);
  const edges = [80, 110, 120, 130, 140, 150, 180];
  const counts = [3, 1, 6, 8, 1, 3];
  const total = counts.reduce((a, b) => a + b, 0);
  const low = get("[data-low]");
  const high = get("[data-high]");
  const presets = lab.querySelectorAll("[data-window]");
  const key = lab.querySelectorAll(".spectrum-key span");
  const format = (n) => n.toFixed(2);
  const add = (group, tag, attrs, text) => {
    const el = document.createElementNS(group.namespaceURI, tag);
    for (const [name, value] of Object.entries(attrs))
      el.setAttribute(name, value);
    if (text !== undefined) el.textContent = text;
    group.append(el);
    return el;
  };

  // Bar area represents the bin count, including the two wider edge bins.
  const x = (edge) => 44 + 5 * (edge - edges[0]);
  const y = (density) => 226 - 225 * density;
  const grid = get("[data-grid]");
  for (const density of [0, 0.4, 0.8]) {
    add(grid, "line", { x1: 44, x2: 544, y1: y(density), y2: y(density) });
    add(grid, "text", { x: 18, y: y(density) + 6 }, density);
  }
  edges.forEach((edge, i) => {
    const tick = x(edge);
    const lower = i % 2 === 1;
    if (lower)
      add(grid, "line", {
        class: "long-tick",
        x1: tick,
        x2: tick,
        y1: 226,
        y2: 253,
      });
    add(
      grid,
      "text",
      { x: tick, y: 252, "data-edge": lower ? "lower" : "upper" },
      edge,
    );
    if (i > 0 && i < counts.length - 1) low.add(new Option(edge + " MeV", i));
    if (i > 1 && i < counts.length) high.add(new Option(edge + " MeV", i));
  });
  const bars = counts.map((n, i) => {
    const a = edges[i],
      b = edges[i + 1];
    const top = y(n / (b - a));
    const group = get("[data-histogram]");
    const bar = add(group, "rect", {
      x: x(a),
      y: top,
      width: x(b) - x(a),
      height: y(0) - top,
    });
    add(group, "text", { x: (x(a) + x(b)) / 2, y: top - 9 }, n);
    const row = get("[data-rows]").insertRow();
    row.insertCell().textContent = "[" + a + ", " + b + ")";
    row.insertCell().textContent = n;
    return { bar, region: row.insertCell() };
  });

  function render() {
    const lo = Number(low.value),
      hi = Number(high.value);
    for (const option of low.options)
      option.disabled = Number(option.value) >= hi;
    for (const option of high.options)
      option.disabled = Number(option.value) <= lo;
    for (const button of presets) {
      button.setAttribute(
        "aria-pressed",
        button.dataset.window === [lo, hi].join(","),
      );
    }
    bars.forEach(({ bar, region }, i) => {
      const inside = lo <= i && i < hi;
      bar.classList.toggle("inside", inside);
      region.textContent = key[inside ? 0 : 1].textContent;
    });
    const a = counts.slice(lo, hi).reduce((sum, n) => sum + n, 0);
    const b = total - a;
    const width = edges[hi] - edges[lo];
    const outside = edges[edges.length - 1] - edges[0] - width;
    const alpha = width / outside;
    const background = alpha * b;
    const signal = a - background;
    const sigma = Math.sqrt(a + alpha ** 2 * b);
    for (const line of lab.querySelectorAll(
      "[data-halo], [data-background-line]",
    )) {
      line.setAttribute("x1", x(edges[lo]));
      line.setAttribute("x2", x(edges[hi]));
      for (const name of ["y1", "y2"]) line.setAttribute(name, y(b / outside));
    }

    get("[data-count-a]").textContent = a;
    get("[data-count-b]").textContent = b;
    get("[data-background]").textContent = format(background);
    get("[data-result]").textContent = format(signal) + " ± " + format(sigma);
    get("[data-centre]").hidden = lo !== 2 || hi !== 4;
    get("[data-wider]").hidden = lo !== 1 || hi !== 5;
    get("[data-contamination]").hidden = lo <= 2 && hi >= 4;
    get("[data-negative]").hidden = signal >= 0;
    get("[data-ratio]").textContent =
      width + " / " + outside + " ≈ " + alpha.toFixed(3);
    get("[data-product]").textContent =
      "(" + width + " / " + outside + ") × " + b + " ≈ " + format(background);
    get("[data-net]").textContent =
      a + " − " + format(background) + " ≈ " + format(signal);
    get("[data-error]").textContent =
      "√(" +
      a +
      " + (" +
      width +
      " / " +
      outside +
      ")² × " +
      b +
      ") ≈ " +
      format(sigma);
  }

  function choose(windowEdges) {
    [low.value, high.value] = windowEdges.split(",");
    render();
  }
  for (const button of presets) {
    button.addEventListener("click", () => choose(button.dataset.window));
  }
  low.addEventListener("change", render);
  high.addEventListener("change", render);
  choose("2,4");
  lab.hidden = false;
})();
