(() => {
  const lab = document.querySelector(".pixels-lab");
  if (!lab) return;

  const select = (query) => lab.querySelector(query);
  const image = select("[data-image]");
  const output = select("[data-response]");
  const patch = select("[data-patch]");
  const pattern = select("[data-pattern]");
  const padding = select("[data-padding]");
  const stride = select("[data-stride]");
  const modes = [...lab.querySelectorAll("[data-view]")];
  const height = 5,
    width = 6;
  let values;
  let edit = null;
  let row = 2,
    column = 2,
    view = "gx";

  function loadPattern() {
    const bright = (r, c) => {
      if (pattern.value === "horizontal") return r >= 2;
      if (pattern.value === "dot") return r === 2 && c === 2;
      if (pattern.value === "stairs") return c > r;
      return c >= 3;
    };
    edit = null;
    values = Array.from({ length: height }, (_, r) =>
      Array.from({ length: width }, (_, c) => (bright(r, c) ? 8 : 2)),
    );
  }

  function outside(r, c) {
    return r < 0 || r >= height || c < 0 || c >= width;
  }

  function pixel(r, c, source = values) {
    if (outside(r, c) && padding.value === "zero") return 0;
    return source[Math.min(height - 1, Math.max(r, 0))][
      Math.min(width - 1, Math.max(c, 0))
    ];
  }

  function response(r, c, source = values) {
    const gx = pixel(r, c + 1, source) - pixel(r, c - 1, source);
    const gy = pixel(r + 1, c, source) - pixel(r - 1, c, source);
    return { gx, gy, strength: Math.abs(gx) + Math.abs(gy) };
  }

  function label(template, r, c, v) {
    return template.replace("{r}", r).replace("{c}", c).replace("{v}", v);
  }

  function signed(n) {
    return n === 0 ? "0" : (n > 0 ? "+" : "−") + Math.abs(n);
  }

  // Keep a single tab stop per grid. Arrow keys move focus, Space or Enter activates.
  function focusable(grid, active) {
    for (const cell of grid.children) cell.tabIndex = cell === active ? 0 : -1;
  }

  function makeGrid(grid, h, w, onClick) {
    grid.replaceChildren();
    grid.dataset.columns = w;
    for (let i = 0; i < h * w; i++) {
      const button = document.createElement("button");
      button.type = "button";
      button.tabIndex = i === 0 ? 0 : -1;
      button.addEventListener("click", () => onClick(Math.floor(i / w), i % w));
      grid.append(button);
    }
  }

  for (const grid of [image, output]) {
    grid.addEventListener("focusin", (ev) => focusable(grid, ev.target));
    grid.addEventListener("keydown", (ev) => {
      if (ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
      const w = Number(grid.dataset.columns);
      const pos = [...grid.children].indexOf(ev.target);
      const x = pos % w,
        start = pos - x;
      const next = {
        ArrowUp: pos - w,
        ArrowDown: pos + w,
        ArrowRight: pos + Number(x < w - 1),
        ArrowLeft: pos - Number(x > 0),
        Home: start,
        End: start + w - 1,
      }[ev.key];
      if (!Number.isInteger(next)) return;
      ev.preventDefault();
      grid.children[next]?.focus();
    });
  }

  function describe() {
    let overhang = false;
    patch.replaceChildren();
    for (let y = -1; y <= 1; y++) {
      for (let x = -1; x <= 1; x++) {
        const tile = document.createElement("span");
        tile.textContent = pixel(row + y, column + x);
        const extra = outside(row + y, column + x);
        overhang ||= extra;
        tile.classList.toggle("outside", extra);
        const horizontal = y === 0 && x !== 0 && view !== "gy";
        const vertical = x === 0 && y !== 0 && view !== "gx";
        if (horizontal || vertical)
          tile.dataset.term = x + y === 1 ? "add" : "subtract";
        patch.append(tile);
      }
    }
    select("[data-border-note]").hidden = !overhang;
    select("[data-center]").textContent = label(
      lab.dataset.location,
      row,
      column,
      0,
    );
    const { gx, gy, strength } = response(row, column);
    const parts = {
      gx: [pixel(row, column + 1), " − ", pixel(row, column - 1), gx],
      gy: [pixel(row + 1, column), " − ", pixel(row - 1, column), gy],
      strength: [Math.abs(gx), " + ", Math.abs(gy), strength],
    };
    for (const code of lab.querySelectorAll("[data-calc]")) {
      const key = code.dataset.calc;
      const [a, op, b, total] = parts[key];
      code.textContent =
        a + op + b + " = " + (key === "strength" ? total : signed(total));
      code.parentElement.classList.toggle("active", key === view);
    }
  }

  function render() {
    const step = Number(stride.value);
    const h = Math.ceil(height / step),
      w = Math.ceil(width / step);
    row -= row % step;
    column -= column % step;
    if (output.children.length !== h * w) {
      makeGrid(output, h, w, (r, c) => {
        row = r * step;
        column = c * step;
        render();
      });
    }
    select("[data-shape]").textContent = lab.dataset.mapSize
      .replace("{h}", h)
      .replace("{w}", w);
    for (const [i, cell] of [...image.children].entries()) {
      const r = Math.floor(i / width),
        c = i % width,
        value = values[r][c];
      cell.textContent = value;
      cell.setAttribute("aria-label", label(lab.dataset.input, r, c, value));
      cell.setAttribute("aria-pressed", String(value === 8));
      cell.classList.toggle("center", r === row && c === column);
      cell.classList.toggle(
        "near",
        Math.max(Math.abs(r - row), Math.abs(c - column)) === 1,
      );
    }
    let changed = 0;
    for (const [i, cell] of [...output.children].entries()) {
      const r = Math.floor(i / w) * step,
        c = (i % w) * step;
      const value = response(r, c)[view];
      cell.dataset.sign = Math.sign(value);
      cell.textContent = view === "strength" ? value : signed(value);
      let name = label(lab.dataset.output, r, c, value);
      const previous = edit ? response(r, c, edit.before)[view] : value;
      cell.classList.toggle("pixel-change", previous !== value);
      if (previous !== value) {
        changed++;
        name +=
          " " +
          lab.dataset.before.replace("{old}", previous).replace("{new}", value);
      }
      cell.setAttribute("aria-label", name);
      cell.setAttribute("aria-pressed", String(r === row && c === column));
    }
    select(".pixels-changes").hidden = !edit;
    const comparison = select("[data-difference]");
    comparison.hidden = !edit;
    if (edit) {
      const { r, c, before } = edit;
      select("[data-summary]").textContent = lab.dataset.change
        .replace("{r}", r)
        .replace("{c}", c)
        .replace("{old}", before[r][c])
        .replace("{new}", values[r][c])
        .replace("{count}", changed);
      comparison.textContent = lab.dataset.before
        .replace("{old}", response(row, column, before)[view])
        .replace("{new}", response(row, column)[view]);
    }
    const current = output.children[(row / step) * w + column / step];
    if (!output.contains(document.activeElement)) focusable(output, current);
    select("[data-legend]").hidden = view === "strength";
    select("[data-strength-key]").hidden = view !== "strength";
    for (const button of modes)
      button.setAttribute("aria-pressed", String(button.dataset.view === view));
    describe();
  }

  for (const button of modes) {
    button.addEventListener("click", () => {
      view = button.dataset.view;
      render();
    });
  }
  makeGrid(image, height, width, (r, c) => {
    edit = { r, c, before: values.map((line) => line.slice()) };
    values[r][c] = 10 - values[r][c];
    render();
  });
  select("[data-undo]").addEventListener("click", () => {
    if (!edit) return;
    const { r, c, before } = edit;
    values = before;
    edit = null;
    render();
    image.children[r * width + c].focus();
  });
  pattern.addEventListener("change", () => {
    loadPattern();
    render();
  });
  padding.addEventListener("change", render);
  stride.addEventListener("change", render);
  function reset() {
    pattern.value = "vertical";
    padding.value = "edge";
    stride.value = "1";
    row = column = 2;
    view = "gx";
    loadPattern();
    focusable(image, image.children[0]);
    render();
  }
  select("[data-reset]").addEventListener("click", reset);
  reset();
  lab.hidden = false;
})();
