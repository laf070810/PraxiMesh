"use strict";

(() => {
  const lab = document.querySelector(".xor-lab");
  if (!lab) return;
  const switches = lab.querySelectorAll(".xor-pair button");
  const sign = lab.querySelector("input");
  const presets = lab.querySelectorAll(".xor-grid button");
  const outputs = lab.querySelectorAll("[data-y]");
  const z = lab.querySelectorAll("[data-z]");
  const h = lab.querySelectorAll("[data-h]");
  const wires = lab.querySelectorAll("path");
  const inputs = [
    [0, 0],
    [0, 1],
    [1, 0],
    [1, 1],
  ];
  let current = 2;

  function forward([a, b]) {
    const raw = [a - b, b - a];
    const active = raw.map((value) => Math.max(0, value));
    const y = active[0] + (sign.checked ? -1 : 1) * active[1];
    return { raw, active, y };
  }

  function render() {
    const input = inputs[current];
    const { raw, active, y } = forward(input);
    switches.forEach((button, i) => {
      button.setAttribute("aria-pressed", String(Boolean(input[i])));
      button.querySelector("b").textContent = input[i];
      wires[i].classList.toggle("live", Boolean(input[i]));
      wires[i + 2].classList.toggle("live", Boolean(active[i]));
      z[i].textContent = raw[i];
      h[i].textContent = active[i];
      h[i]
        .closest(".xor-pair > div")
        .classList.toggle("live", Boolean(active[i]));
    });
    const operator = sign.checked ? "−" : "+";
    lab.querySelector("[data-expression]").textContent =
      `${active[0]} ${operator} ${active[1]} = ${y}`;
    lab.querySelector("[data-lit]").hidden = y !== 1;
    lab.querySelector("[data-dark]").hidden = y === 1;
    lab.querySelector("[data-negative]").hidden = !sign.checked;
    presets.forEach((button, i) => {
      button.setAttribute("aria-pressed", String(i === current));
      const output = forward(inputs[i]).y;
      outputs[i].textContent = output;
      outputs[i].classList.toggle(
        "differs",
        output !== (inputs[i][0] ^ inputs[i][1]),
      );
    });
  }

  switches.forEach((button, i) => {
    button.addEventListener("click", () => {
      current ^= i === 0 ? 2 : 1;
      render();
    });
  });
  presets.forEach((button, i) => {
    button.addEventListener("click", () => {
      current = i;
      render();
    });
  });
  sign.addEventListener("change", render);
  render();
  lab.hidden = false;
})();
