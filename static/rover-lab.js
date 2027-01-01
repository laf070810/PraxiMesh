(() => {
  "use strict";
  const lab = document.querySelector(".rover-lab");
  if (!lab) return;
  const find = (selector) => lab.querySelector(selector);
  const days = find("#rover-days");
  const chance = find("#rover-chance");
  const places = [...lab.querySelectorAll("[data-place]")];
  const moves = [...lab.querySelectorAll("[data-choice]")];
  const label = (place, index) => moves[index].children[place].textContent;
  const verdict = find(".rover-verdict");
  const report = find("[data-report]");
  let start = 0;
  let choice = null;

  // Rows count the days still available. Each update reads both *previous*
  // values. With at most six quarter-probability draws these are exact dyadics.
  function plan(horizon, wins) {
    const rows = [];
    let valley = 0;
    let ridge = 0;
    for (let left = 1; left <= horizon; left++) {
      const scores = [
        [2 + valley, -1 + (wins * ridge + (4 - wins) * valley) / 4],
        [8 + valley, 3 + ridge],
      ];
      const best = scores.map(([first, second]) => Number(second > first));
      rows.push({ valley, ridge, scores, best });
      valley = scores[0][best[0]];
      ridge = scores[1][best[1]];
    }
    return rows;
  }

  function showTable(rows) {
    const body = find("tbody");
    body.replaceChildren();
    rows.forEach(({ scores, best }, i) => {
      const row = body.insertRow();
      const day = document.createElement("th");
      day.scope = "row";
      day.textContent = String(i + 1);
      row.append(day);
      best.forEach((index, place) => {
        const cell = row.insertCell();
        const number = document.createElement("b");
        number.textContent = String(scores[place][index]);
        cell.append(label(place, index), number);
      });
    });
  }

  function update() {
    const wins = Number(chance.value) / 25;
    find('output[for="rover-days"]').value = days.value;
    find('output[for="rover-chance"]').value = chance.value + "%";
    chance.setAttribute("aria-valuetext", chance.value + "%");
    find("[data-vehicle]").setAttribute(
      "transform",
      start ? "translate(423 51)" : "translate(118 106)",
    );
    places.forEach((button, i) =>
      button.setAttribute("aria-pressed", String(i === start)),
    );
    moves.forEach((button, i) => {
      button.setAttribute("aria-pressed", String(i === choice));
      button.children[0].hidden = start !== 0;
      button.children[1].hidden = start !== 1;
    });

    report.hidden = choice === null;
    if (report.hidden) {
      verdict.textContent = "";
      return;
    }
    const rows = plan(Number(days.value), wins);
    const { valley, ridge, scores, best } = rows.at(-1);
    const values = scores[start];
    const difference = Math.abs(values[0] - values[1]);
    const expressions = start
      ? ["8 + " + valley, "3 + " + ridge]
      : [
          "2 + " + valley,
          "−1 + (" +
            wins +
            " × " +
            ridge +
            " + " +
            (4 - wins) +
            " × " +
            valley +
            ") / 4",
        ];
    for (const [i, line] of lab.querySelectorAll("[data-line]").entries()) {
      line.querySelector("strong").textContent = label(start, i);
      line.querySelector("code").textContent = expressions[i];
      line.querySelector("b").textContent = String(values[i]);
      line.classList.toggle("rover-best", values[i] === Math.max(...values));
    }
    const feedback =
      choice === best[start] ? lab.dataset.right : lab.dataset.wrong;
    verdict.textContent = difference
      ? feedback.replace("{gap}", String(difference))
      : lab.dataset.tie;
    showTable(rows);
  }

  places.forEach((button, i) =>
    button.addEventListener("click", () => {
      if (start === i) return;
      start = i;
      choice = null;
      update();
    }),
  );
  moves.forEach((button, i) =>
    button.addEventListener("click", () => {
      choice = i;
      update();
    }),
  );
  [days, chance].forEach((input) => input.addEventListener("input", update));
  find(".rover-reset").addEventListener("click", () => {
    choice = null;
    find("details").open = false;
    update();
    moves[0].focus();
  });
  update();
  lab.hidden = false;
})();
