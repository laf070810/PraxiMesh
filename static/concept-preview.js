(() => {
  "use strict";
  const deck = document.querySelector("[data-initial]");
  const picker = document.querySelector(".map-picker");
  const select = picker.querySelector("select");
  const charts = new Map();
  const panels = new Map();
  for (const board of deck.querySelectorAll("[data-route]")) {
    charts.set(board.dataset.route, board);
    for (const link of board.querySelectorAll("[data-key]")) {
      link.hash = `route-${board.dataset.route}/${link.dataset.key}`;
    }
  }
  for (const detail of deck.querySelectorAll("[data-about]")) {
    panels.set(detail.dataset.about, detail);
  }

  function show() {
    const [route, key, target] = location.hash.slice(1).split("/");
    const id = route.startsWith("route-") ? route.slice(6) : "";
    const goal = charts.has(id) ? id : deck.dataset.initial;
    const board = charts.get(goal);
    const items = [...board.querySelectorAll("[data-key]")];
    const focus = items.some((item) => item.dataset.key === key) ? key : goal;
    for (const [name, chart] of charts) chart.hidden = goal !== name;
    for (const [name, panel] of panels) panel.hidden = focus !== name;
    for (const item of items) {
      if (item.dataset.key === focus) item.setAttribute("aria-current", "true");
      else item.removeAttribute("aria-current");
    }
    board.querySelector("[data-map]").dispatchEvent(new Event("mapchange"));
    select.value = goal;
    const detail = panels.get(focus);
    detail.querySelector("[data-back]").href = `#route-${goal}/${focus}/chart`;
    if (location.hash) {
      const section = key && target !== "chart" ? detail : board;
      section.focus({ preventScroll: true });
      section.scrollIntoView({ block: "start" });
    }
  }
  picker.querySelector("button").addEventListener("click", () => {
    location.hash = "route-" + select.value;
  });
  deck.dataset.enhanced = "";
  picker.hidden = false;
  window.addEventListener("hashchange", show);
  show();
})();
