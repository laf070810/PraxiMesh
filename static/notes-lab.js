(() => {
  "use strict";
  const lab = document.querySelector(".notes-lab");
  if (!lab) return;
  const clients = [...lab.querySelectorAll("[data-client]")];
  const readout = lab.querySelector(".notes-exchange");
  const message = (key) => lab.querySelector(`template[data-${key}]`).content.textContent;
  const label = (version) => `"${version}"`;
  let current;
  let text;

  function showServer() {
    lab.querySelector("[data-current]").textContent = label(current);
    lab.querySelector("[data-note]").textContent = text || message("empty");
  }

  function reply(request, response, hint) {
    readout.querySelector("[data-request]").textContent = request;
    readout.querySelector("[data-response]").textContent = response;
    readout.querySelector("[data-hint]").textContent = message(hint);
    readout.hidden = false;
  }

  function reset() {
    current = 1;
    text = "14:00";
    showServer();
    for (const client of clients) {
      const draft = client.querySelector("input");
      draft.value = draft.defaultValue;
      client.querySelector("[data-tag]").textContent = label(current);
      client.querySelector("[data-review]").hidden = true;
    }
    readout.hidden = true;
  }

  for (const client of clients) {
    const tag = client.querySelector("[data-tag]");
    const review = client.querySelector("[data-review]");
    const draft = client.querySelector("input");
    client.querySelector("[data-save]").addEventListener("click", () => {
      const request = `PUT /notes/shift\nIf-Match: ${tag.textContent}`;
      if (tag.textContent !== label(current)) {
        reply(request, "412 Precondition Failed", "conflict");
        return;
      }
      text = draft.value;
      current += 1;
      tag.textContent = label(current);
      review.hidden = true;
      showServer();
      reply(request, `204 No Content · ETag: ${label(current)}`, "saved");
    });
    client.querySelector("[data-fetch]").addEventListener("click", () => {
      tag.textContent = label(current);
      review.querySelector("span").textContent = text || message("empty");
      review.hidden = false;
      reply("GET /notes/shift", `200 OK · ETag: ${label(current)}`, "read");
    });
  }
  lab.querySelector("[data-reset]").addEventListener("click", reset);
  reset();
  lab.hidden = false;
})();
