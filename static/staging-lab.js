"use strict";

(() => {
  const lab = document.querySelector(".staging-lab");
  if (!lab) return;
  const get = (selector) => lab.querySelector(selector);
  const labels = lab.dataset;
  const input = get("#staging-text");
  let history, index, work;

  // A missing file is distinct from a present file containing no text.
  function display(value) {
    return value === null ? labels.absent : JSON.stringify(value);
  }
  function difference(before, after, staged) {
    if (before === after) return labels.clean;
    if (after === null) return "D · " + labels.removed;
    if (before !== null) return "M · " + labels.modified;
    return staged ? "A · " + labels.added : "? · " + labels.new;
  }
  function render() {
    const head = history[history.length - 1];
    get("[data-head]").textContent = display(head);
    get("[data-index]").textContent = display(index);
    get("[data-work]").textContent = display(work);
    get("[data-staged]").textContent = difference(head, index, true);
    get("[data-unstaged]").textContent = difference(index, work, false);
    get("[data-skip]").hidden = true;
    input.placeholder = display(work);
  }
  function showHistory() {
    const list = get(".staging-history ol");
    list.replaceChildren();
    for (const snapshot of history) {
      const item = document.createElement("li");
      item.textContent = display(snapshot);
      list.append(item);
    }
  }
  function edit(value) {
    work = value;
    if (input.value !== (work ?? "")) input.value = work ?? "";
    render();
  }
  function reset() {
    history = ["A"];
    index = "B";
    edit("C");
    showHistory();
  }
  input.addEventListener("input", () => edit(input.value));
  get("[data-empty]").addEventListener("click", () => edit(""));
  get("[data-delete]").addEventListener("click", () => edit(null));
  get("[data-stage]").addEventListener("click", () => {
    index = work;
    render();
  });
  get("[data-commit]").addEventListener("click", () => {
    if (index === history[history.length - 1]) {
      get("[data-skip]").hidden = false;
      return;
    }
    history = [...history.slice(-5), index];
    render();
    showHistory();
  });
  get("[data-reset]").addEventListener("click", reset);
  reset();
  lab.hidden = false;
})();
