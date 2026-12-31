"use strict";

(() => {
  const lab = document.querySelector(".causal-lab");
  if (!lab) return;
  const get = (selector) => lab.querySelector(selector);
  const slider = get('input[type="range"]');
  const mask = get('input[type="checkbox"]');
  const rows = lab.querySelectorAll("tbody tr");
  const number = (n) => String(n).replace("-", "−");

  function render() {
    const values = [2, 6, Number(slider.value)];
    get("[data-current]").textContent = number(values[2]);
    get("[data-last]").textContent = number(values[2]);
    rows.forEach((row, index) => {
      const count = mask.checked ? index + 1 : values.length;
      const visible = values.slice(0, count);
      const output = visible.reduce((a, b) => a + b, 0) / count;
      row.querySelectorAll("[data-weight]").forEach((cell, column) => {
        cell.classList.toggle("blocked", column >= count);
        cell.textContent =
          column >= count ? "—" : count === 1 ? "1" : `1/${count}`;
      });
      row.querySelector("[data-result]").textContent = number(output);
      if (index === 1) {
        const terms = visible.map((v) =>
          v < 0 ? `(${number(v)})` : number(v),
        );
        get("[data-sum]").textContent =
          `(${terms.join(" + ")}) / ${count} = ${number(output)}`;
      }
    });
    get("[data-shielded]").hidden = !mask.checked;
    get("[data-exposed]").hidden = mask.checked;
  }

  lab.querySelectorAll("[data-set]").forEach((button) => {
    button.addEventListener("click", () => {
      slider.value = button.dataset.set;
      render();
    });
  });
  slider.addEventListener("input", render);
  mask.addEventListener("change", render);
  render();
  lab.hidden = false;
})();
