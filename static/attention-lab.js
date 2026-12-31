(() => {
  "use strict";
  const lab = document.querySelector(".attention-lab");
  if (!lab) return;

  const sliders = Array.from(lab.querySelectorAll('input[type="range"]'));
  const shift = lab.querySelector('input[type="checkbox"]');
  const format = (value) => value.toFixed(4);
  const pair = (values) => "[" + values.map(format).join(", ") + "]";
  function render() {
    const scores = sliders.map((slider) => {
      slider.nextElementSibling.textContent = slider.value;
      return slider.valueAsNumber / Math.SQRT2 + (shift.checked ? 1000 : 0);
    });
    const maximum = Math.max(...scores);
    const shifted = scores.map((score) => score - maximum);
    const exp = shifted.map(Math.exp);
    const weights = exp.map((value) => value / (exp[0] + exp[1]));
    const terms = [2 * weights[0], 6 * weights[1]];
    const result = terms[0] + terms[1];

    lab.querySelectorAll("[data-score]").forEach((cell, i) => {
      cell.textContent = scores[i].toFixed(2);
    });
    for (const selector of ["[data-weight]", "[data-factor]"]) {
      lab.querySelectorAll(selector).forEach((cell, i) => {
        cell.textContent = format(weights[i]);
      });
    }
    lab.querySelector("rect").setAttribute("width", 100 * weights[0]);
    lab.querySelector("[data-output]").textContent = format(result);
    lab.querySelector("[data-shifted]").textContent = pair(shifted);
    lab.querySelector("[data-exp]").textContent = pair(exp);
    lab.querySelector("[data-normalized]").textContent = pair(weights);
    lab.querySelector("[data-sum]").textContent =
      format(terms[0]) + " + " + format(terms[1]) + " ≈ " + format(result);
  }

  lab.addEventListener("input", render);
  lab.querySelector("[data-reset]").addEventListener("click", () => {
    for (const slider of sliders) slider.value = slider.defaultValue;
    shift.checked = false;
    render();
  });
  render();
  lab.hidden = false;
})();
