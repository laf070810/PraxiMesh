"use strict";

(() => {
  const lab = document.querySelector(".route-lab");
  if (!lab) return;

  // Small worked examples only. Keep all tied routes so the reader can
  // inspect each one, even when they share an entrance to the last cell.
  const maps = {
    lesson: [
      [1, 2, 1],
      [2, 1, 1],
    ],
    ties: [
      [1, 1, 1],
      [1, 1, 1],
      [1, 1, 1],
    ],
    detour: [
      [1, 4, 1],
      [1, 1, 1],
      [1, 3, 1],
    ],
    free: [
      [0, 0],
      [0, 0],
    ],
  };
  const get = (selector) => lab.querySelector(selector);
  const grid = get(".route-grid");
  const labels = lab.dataset;
  const presets = lab.querySelectorAll("[data-map]");
  const toggle = get("input");
  const next = get("[data-next]");
  let current;
  let selected = 0;
  let routeCount = 0;
  const closed = new Set();

  function solve(costs, width) {
    const cells = [];
    costs.forEach((fee, i) => {
      if (closed.has(i)) {
        cells.push(null);
      } else if (i === 0) {
        cells.push({ cost: fee, routes: [[0]] });
      } else {
        const parents = [
          cells[i - width],
          i % width ? cells[i - 1] : null,
        ].filter(Boolean);
        if (!parents.length) {
          cells.push(null);
          return;
        }
        const minimum = Math.min(...parents.map((p) => p.cost));
        const routes = parents
          .filter((p) => p.cost === minimum)
          .flatMap((p) => p.routes.map((route) => [...route, i]));
        cells.push({ cost: minimum + fee, routes });
      }
    });
    return cells;
  }

  function display() {
    const costs = maps[current].flat();
    const width = maps[current][0].length;
    const cells = solve(costs, width);
    const end = cells.at(-1);
    routeCount = end?.routes.length ?? 0;
    const route = end?.routes[selected] ?? [];
    const moves = [];

    cells.forEach((cell, i) => {
      const button = grid.children[i];
      const blocked = closed.has(i);
      const at = route.indexOf(i);
      const caption =
        i === 0 ? labels.origin : i === cells.length - 1 ? labels.goal : "";
      const value = cell ? `[${cell.cost}, ${cell.routes.length}]` : "[-1, 0]";
      const position = `${labels.row} ${Math.floor(i / width) + 1}, ${labels.column} ${(i % width) + 1}`;
      const fee = blocked ? labels.closed : `${labels.fee} ${costs[i]}`;
      button.setAttribute("aria-pressed", String(blocked));
      button.setAttribute(
        "aria-label",
        [
          position,
          caption,
          fee,
          !blocked && !cell && labels.unreachable,
          toggle.checked && value,
        ]
          .filter(Boolean)
          .join(", "),
      );
      button.classList.toggle("on-route", at !== -1);
      button.classList.toggle("isolated", !cell && !blocked);
      button.querySelector("b").textContent = blocked ? "×" : costs[i];
      button.querySelector("small").textContent = caption;
      button.querySelector("span").textContent = toggle.checked ? value : "";
      delete button.dataset.move;
      if (at !== -1 && at < route.length - 1) {
        const right = route[at + 1] === i + 1;
        button.dataset.move = right ? "right" : "down";
        moves.push(right ? "→" : "↓");
      }
    });
    get("[data-cost]").textContent = end ? end.cost : "−1";
    get("[data-count]").textContent = routeCount;
    get("[data-index]").textContent = routeCount
      ? `${selected + 1} / ${routeCount}`
      : "";
    get("[data-none]").hidden = routeCount !== 0;
    const directions = get("[data-directions]");
    directions.hidden = routeCount === 0;
    directions.textContent = moves.join(" ");
    directions.setAttribute(
      "aria-label",
      moves.map((m) => (m === "→" ? labels.right : labels.down)).join(", "),
    );
    next.disabled = routeCount < 2;
  }

  function load(name) {
    current = name;
    selected = 0;
    closed.clear();
    for (const preset of presets) {
      preset.setAttribute("aria-pressed", String(preset.dataset.map === name));
    }
    grid.dataset.width = maps[name][0].length;
    grid.replaceChildren();
    maps[name].flat().forEach((_, i) => {
      const cell = document.createElement("button");
      cell.type = "button";
      for (const tag of ["small", "b", "span"])
        cell.append(document.createElement(tag));
      cell.addEventListener("click", () => {
        if (closed.has(i)) closed.delete(i);
        else closed.add(i);
        selected = 0;
        display();
      });
      grid.append(cell);
    });
    display();
  }

  for (const preset of presets)
    preset.addEventListener("click", () => load(preset.dataset.map));
  next.addEventListener("click", () => {
    selected = (selected + 1) % routeCount;
    display();
  });
  get("[data-reset]").addEventListener("click", () => load(current));
  toggle.addEventListener("change", display);
  load("lesson");
  lab.hidden = false;
})();
