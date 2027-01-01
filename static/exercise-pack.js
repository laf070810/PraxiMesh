(() => {
  "use strict";
  const form = document.querySelector(".exercise-pack");
  if (!form) return;
  const items = Array.from(form.querySelectorAll('input[name="exercise"]'));
  const all = form.querySelector("[data-pack-select]");
  const clear = form.querySelector("[data-pack-clear]");
  const count = form.querySelector("[data-pack-count]");
  const submit = form.querySelector('[type="submit"]');

  function update() {
    const chosen = items.filter((item) => item.checked).length;
    count.textContent = chosen;
    submit.disabled = chosen === 0;
  }

  function choose(checked) {
    for (const item of items) item.checked = checked;
    update();
  }

  all.addEventListener("click", () => choose(true));
  clear.addEventListener("click", () => choose(false));
  form.addEventListener("change", update);
  window.addEventListener("pageshow", update);
  update();
  form.querySelector("[data-pack-bulk]").hidden = false;
})();
