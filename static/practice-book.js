(() => {
  const filters = document.getElementById("filters"),
    search = document.getElementById("q"),
    language = document.getElementById("language"),
    difficulty = document.getElementById("level"),
    total = document.getElementById("total"),
    empty = document.getElementById("empty");
  const cards = Array.from(document.querySelectorAll("details[data-exercise]"));
  const words = cards.map((card) => {
    // A path title or filter notice should not add unrelated search matches.
    const content = card.cloneNode(true);
    content.querySelector(".path-links")?.remove();
    content.querySelector(".exercise-material").remove();
    content.querySelector(".exercise-label a").remove();
    content.querySelector(".cleared-filter").remove();
    return content.textContent.toLowerCase();
  });
  function filter() {
    const terms = search.value.toLowerCase().trim().split(/\s+/);
    let n = 0;
    cards.forEach((card, i) => {
      card.querySelector(".cleared-filter").hidden = true;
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
  function clearFilters() {
    search.value = "";
    language.value = "";
    difficulty.value = "";
    filter();
  }

  function reveal() {
    // Native fragment navigation also moves focus on a new document. Link to
    // the summary itself so the browser and this script choose the same target.
    const title = document.getElementById(location.hash.slice(1));
    if (!title?.matches("summary")) return;
    const target = title.parentElement;
    if (target.matches(".book-path")) target.closest(".book-paths").open = true;
    if (target.hidden) {
      clearFilters();
      target.querySelector(".cleared-filter").hidden = false;
    }
    target.open = true;
    title.focus({ preventScroll: true });
    title.scrollIntoView({ block: "start" });
  }

  filters.addEventListener("input", filter);
  filters.addEventListener("change", filter);
  document.getElementById("clear").addEventListener("click", () => {
    clearFilters();
    search.focus();
  });
  window.addEventListener("hashchange", reveal);
  document.addEventListener("click", (event) => {
    // Following the same link again after collapsing it does not change the hash.
    if (event.target.closest('a[href^="#"]')?.hash === location.hash) reveal();
  });
  filters.hidden = false;
  filter();
  reveal();
})();
