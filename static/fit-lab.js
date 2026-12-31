(() => {
  "use strict";
  const lab = document.querySelector(".fit-lab");
  if (!lab) return;
  const slider = lab.querySelector('input[type="range"]');
  const scale = lab.querySelector('input[type="checkbox"]');
  const fit = lab.querySelector(".fit-current");
  const readings = [1, 2, 3, 4, 8];
  const yCoord = (y) => 201 - 14 * y;
  const points = lab.querySelector("[data-points]");
  const bars = readings.map((y, i) => {
    const group = document.createElementNS(points.namespaceURI, "g");
    group.setAttribute("transform", `translate(${36 + 69 * i} ${yCoord(y)})`);
    const bar = document.createElementNS(points.namespaceURI, "path");
    const dot = document.createElementNS(points.namespaceURI, "circle");
    dot.setAttribute("r", i === 4 ? 6 : 5);
    group.append(bar, dot);
    points.append(group);
    return bar;
  });
  const show = (key, value) => {
    lab.querySelector(`[data-${key}]`).textContent = value;
  };

  function render() {
    const ratio = slider.valueAsNumber;
    const unit = scale.checked ? 2 : 1;
    const sigma = readings.map((_, i) => (i === 4 ? ratio : 1) * unit);
    const weights = sigma.map((s) => 1 / (s * s));
    const sum = (term) => weights.reduce((n, w, i) => n + w * term(i, readings[i]), 0);
    const total = sum(() => 1);
    const meanX = sum((x) => x) / total;
    const meanY = sum((x, y) => y) / total;
    const xx = sum((x) => (x - meanX) ** 2);
    const xy = sum((x, y) => (x - meanX) * (y - meanY));
    const b = xy / xx;
    const a = meanY - b * meanX;
    const chi = sum((x, y) => (y - a - b * x) ** 2);
    const error = 1 / Math.sqrt(xx);

    fit.setAttribute("y1", yCoord(a));
    fit.setAttribute("y2", yCoord(a + 4 * b));
    bars.forEach((bar, i) => {
      const h = 14 * sigma[i];
      bar.setAttribute("d", `M-5 ${-h}h10M0 ${-h}V${h}M-5 ${h}h10`);
    });
    show("ratio", ratio.toFixed(2));
    show("weight", (weights[4] / weights[0]).toFixed(3));
    show("intercept", a.toFixed(3));
    show("slope", `${b.toFixed(3)} ± ${error.toFixed(3)}`);
    show("chi", chi.toFixed(3));
  }

  slider.addEventListener("input", render);
  scale.addEventListener("change", render);
  lab.querySelector("[data-reset]").addEventListener("click", () => {
    slider.value = "1";
    scale.checked = false;
    render();
  });
  render();
  lab.hidden = false;
})();
