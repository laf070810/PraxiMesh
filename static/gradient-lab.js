(() => {
  const lab = document.querySelector(".gradient-lab");
  if (!lab) return;
  const get = (query) => lab.querySelector(query);
  const slider = get('input[type="range"]');
  const presets = lab.querySelectorAll("[data-value]");
  const back = get("[data-back]");
  const forward = get("[data-forward]");
  const steps = 6;
  let step = 1;

  function format(value) {
    if (value === 0) return "0";
    if (Math.abs(value) < 0.0001) return value.toExponential(1);
    if (value !== 2 && Math.abs(value - 2) < 0.0001)
      return String(Number(value.toFixed(8)));
    return String(Number(value.toFixed(4)));
  }

  function outcome(rate) {
    if (rate === 0) return "stop";
    if (rate < 0.2) return "approach";
    if (rate === 0.2) return "exact";
    if (rate < 0.4) return "cross";
    return rate === 0.4 ? "bounce" : "away";
  }

  const dots = [];
  const group = get(".gradient-dots");
  for (let i = 0; i <= steps; i++) {
    const x = 38 + (280 * i) / steps;
    const dot = document.createElementNS(group.namespaceURI, "circle");
    dot.setAttribute("cx", x);
    const label = document.createElementNS(group.namespaceURI, "text");
    label.setAttribute("x", x);
    label.setAttribute("y", 169);
    label.textContent = i;
    group.append(dot, label);
    dots.push({ x, dot, label });
  }

  function render() {
    const rate = Number(slider.value);
    const weights = [0];
    for (let i = 0; i < steps; i++) {
      const w = weights[i];
      weights.push(w - rate * 5 * (w - 2));
    }
    // Keep all seven points visible, including diverging trajectories.
    const span = Math.max(
      3,
      Math.ceil(Math.max(...weights.map((w) => Math.abs(w - 2)))),
    );
    get("[data-top]").textContent = 2 + span;
    get("[data-bottom]").textContent = 2 - span;
    const points = dots.map(({ x, dot, label }, i) => {
      const y = 81 - ((weights[i] - 2) * 64) / span;
      dot.setAttribute("cy", y);
      dot.setAttribute("r", i === step ? 6 : 3);
      dot.classList.toggle("selected", i === step);
      label.classList.toggle("selected", i === step);
      return x + "," + y;
    });
    get(".gradient-track").setAttribute("points", points.join(" "));
    get("[data-rate]").textContent = rate.toFixed(2);
    for (const option of presets) {
      option.setAttribute(
        "aria-pressed",
        Number(option.dataset.value) === rate,
      );
    }
    get("[data-step]").textContent = step;
    back.disabled = step === 0;
    forward.disabled = step === steps;
    const w = weights[step];
    const previous = weights[step - 1];
    get("[data-weight]").textContent = format(w);
    get("[data-mae]").textContent = format(1.5 * Math.abs(w - 2));
    get("[data-mse]").textContent = format(2.5 * (w - 2) ** 2);
    get("[data-update]").textContent = step
      ? `w${"₀₁₂₃₄₅₆"[step]} ≈ ${format(previous)} − ${rate.toFixed(2)} × (${format(5 * (previous - 2))})`
      : "w₀ = 0";
    for (const note of lab.querySelectorAll("[data-outcome]")) {
      note.hidden = note.dataset.outcome !== outcome(rate);
    }
  }

  slider.addEventListener("input", render);
  for (const option of presets) {
    option.addEventListener("click", () => {
      slider.value = option.dataset.value;
      render();
    });
  }
  back.addEventListener("click", () => {
    step--;
    render();
  });
  forward.addEventListener("click", () => {
    step++;
    render();
  });
  get("[data-reset]").addEventListener("click", () => {
    slider.value = slider.defaultValue;
    step = 1;
    render();
  });
  render();
  lab.hidden = false;
})();
