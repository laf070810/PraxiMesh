(() => {
  const filters = document.getElementById("filters"),
    search = document.getElementById("q"),
    language = document.getElementById("language"),
    difficulty = document.getElementById("level"),
    total = document.getElementById("total"),
    empty = document.getElementById("empty");
  const cards = Array.from(document.querySelectorAll("details"));
  const words = cards.map((c) => c.textContent.toLowerCase());
  function filter() {
    const terms = search.value.toLowerCase().trim().split(/\s+/);
    let n = 0;
    cards.forEach((card, i) => {
      card.hidden = !(
        terms.every((t) => words[i].includes(t)) &&
        (!language.value || language.value === card.dataset.lang) &&
        (!difficulty.value || difficulty.value === card.dataset.level)
      );
      if (!card.hidden) n++;
    });
    total.textContent = n + " / " + cards.length;
    empty.hidden = n > 0;
  }
  filters.addEventListener("input", filter);
  filters.addEventListener("change", filter);
  document.getElementById("clear").addEventListener("click", () => {
    search.value = "";
    language.value = "";
    difficulty.value = "";
    filter();
    search.focus();
  });
  filters.hidden = false;
  filter();
})();
