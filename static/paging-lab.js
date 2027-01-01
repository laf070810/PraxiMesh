(() => {
  "use strict";
  const lab = document.querySelector(".paging-lab");
  if (!lab) return;
  const find = (selector) => lab.querySelector(selector);
  const labels = lab.dataset;
  const frames = find("[data-frames]");
  const trace = find(".paging-trace");
  const input = find("#paging-input");
  const error = find("#paging-error");
  const sample = [0, 1, 2, 0, 3, 0, 1, 4, 0, 1, 2, 3, 4];
  let pages = sample;
  let step = 5;

  // The left end is always the next victim. Only LRU refreshes on a hit.
  function replay(policy, capacity, end) {
    const resident = [];
    let faults = 0;
    let outcome = "–";
    for (const page of pages.slice(0, end)) {
      const index = resident.indexOf(page);
      if (index < 0) {
        faults++;
        const removal =
          resident.length < capacity
            ? labels.fillLabel
            : labels.outLabel + " " + resident.shift();
        resident.push(page);
        outcome = labels.faultLabel + " · " + removal;
      } else {
        outcome = labels.hitLabel;
        if (policy === "LRU") resident.push(...resident.splice(index, 1));
      }
    }
    return { resident, faults, outcome };
  }

  function render(next) {
    step = Math.max(0, Math.min(next, pages.length));
    const n = Number(frames.value);
    const current = pages[step - 1];
    for (const [i, button] of Array.from(trace.children).entries()) {
      button.classList.toggle("visited", i < step);
      if (i + 1 === step) button.setAttribute("aria-current", "step");
      else button.removeAttribute("aria-current");
    }
    for (const key of ["start", "prev", "next", "end"]) {
      const edge = key === "start" || key === "prev" ? 0 : pages.length;
      find("[data-" + key + "]").setAttribute(
        "aria-disabled",
        String(step === edge),
      );
    }
    find("[data-step]").textContent = step + " / " + pages.length;
    find("[data-page]").textContent = current ?? "–";
    for (const lane of lab.querySelectorAll("[data-policy]")) {
      const { resident, faults, outcome } = replay(
        lane.dataset.policy,
        n,
        step,
      );
      const slots = Array.from({ length: n }, (_, i) => {
        const slot = document.createElement("span");
        slot.textContent = resident[i] ?? "–";
        if (i < resident.length) {
          slot.className = resident[i] === current ? "accessed" : "resident";
        }
        return slot;
      });
      lane.querySelector(".paging-queue").replaceChildren(...slots);
      lane.querySelector("[data-event]").textContent = outcome;
      lane.querySelector("[data-faults]").textContent = faults;
    }
    for (const cell of lab.querySelectorAll("[data-capacity]")) {
      cell.classList.toggle("selected", Number(cell.dataset.capacity) === n);
    }
  }

  function load(values, position) {
    pages = values;
    input.value = pages.join(" ");
    input.removeAttribute("aria-invalid");
    error.hidden = true;
    trace.replaceChildren(
      ...pages.map((page, i) => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = page;
        button.setAttribute(
          "aria-label",
          labels.stepLabel +
            " " +
            (i + 1) +
            ", " +
            labels.pageLabel +
            " " +
            page,
        );
        button.addEventListener("click", () => render(i + 1));
        return button;
      }),
    );
    for (const cell of lab.querySelectorAll("[data-total]")) {
      cell.textContent = replay(
        cell.dataset.total,
        Number(cell.dataset.capacity),
        pages.length,
      ).faults;
    }
    render(position);
  }

  function apply() {
    const requested = input.value.trim().split(/\s*[,，]\s*|\s+/);
    if (
      requested.length > 24 ||
      !requested.every((token) => /^\d{1,2}$/.test(token))
    ) {
      error.hidden = false;
      input.setAttribute("aria-invalid", "true");
      input.focus();
      return;
    }
    load(requested.map(Number), 0);
    find("[data-next]").focus();
  }
  frames.addEventListener("change", () => render(step));
  find("[data-start]").addEventListener("click", () => render(0));
  find("[data-prev]").addEventListener("click", () => render(step - 1));
  find("[data-next]").addEventListener("click", () => render(step + 1));
  find("[data-end]").addEventListener("click", () => render(pages.length));
  find("[data-use]").addEventListener("click", apply);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.isComposing) {
      event.preventDefault();
      apply();
    }
  });
  find("[data-default]").addEventListener("click", () => {
    frames.value = "3";
    load(sample, 5);
    frames.focus();
  });
  load(sample, step);
  lab.hidden = false;
})();
