// Change the view of one case without converting a Python integer or 1.0 to a JS number.
(() => {
  const raw = document.getElementById("custom-case");
  const toggle = document.getElementById("custom-view");
  if (!raw || !toggle || typeof gettext !== "function") return;
  const source = document.getElementById("custom-json");
  const fields = document.getElementById("custom-fields");
  const controls = fields.querySelector("[data-arguments]");
  const message = document.getElementById("custom-message");

  // JSON.parse checks syntax. Only split the outermost object or array so that
  // strings, escapes, nested arrays and the original number literals stay intact.
  function parts(text) {
    const result = [];
    let depth = 0;
    let quoted = false;
    let start = 1;
    for (let i = start; i < text.length - 1; i++) {
      const c = text[i];
      if (quoted && c === "\\") {
        i++;
      } else if (c === '"') {
        quoted = !quoted;
      } else if (!quoted) {
        if (c === "[" || c === "{") depth++;
        if (c === "]" || c === "}") depth--;
        if (c === "," && !depth) {
          result.push(text.slice(start, i).trim());
          start = i + 1;
        }
      }
    }
    result.push(text.slice(start, -1).trim());
    return result;
  }

  function split(text) {
    if (text.length > 16384) return null;
    let value;
    try {
      value = JSON.parse(text);
    } catch {
      return null;
    }
    if (!Array.isArray(value?.args) || !value.args.length || value.args.length > 8) return null;
    const entries = parts(text.trim());
    const args = entries.find((item) => /^"args"\s*:/.test(item));
    const expected = entries.find((item) => /^"expected"\s*:/.test(item));
    if (!args || !expected || entries.length !== 2) return null;
    const payload = (entry) => entry.slice(entry.indexOf(":") + 1).trim();
    return [...parts(payload(args)), payload(expected)];
  }

  function showFields(show) {
    const values = show && split(raw.value);
    if (values) {
      controls.replaceChildren();
      values.forEach((value, index) => {
        const label = document.createElement("label");
        label.textContent = index === values.length - 1
          ? gettext("预期返回值")
          : interpolate(gettext("参数 %(number)s"), { number: index + 1 }, true);
        const input = document.createElement("textarea");
        input.value = value;
        input.rows = Math.min(6, Math.max(2, value.split("\n").length));
        input.autocomplete = "off";
        input.spellcheck = false;
        input.autocapitalize = "off";
        label.append(input);
        controls.append(label);
      });
    }
    fields.hidden = !values;
    source.hidden = Boolean(values);
    toggle.textContent = values ? gettext("编辑完整 JSON") : gettext("分项填写");
    toggle.hidden = !values && !split(raw.value);
  }

  let writing = false;
  controls.addEventListener("input", (event) => {
    event.target.removeAttribute("aria-invalid");
    const values = [...controls.querySelectorAll("textarea")].map((input) => input.value);
    const expected = values.pop();
    raw.value = `{"args": [${values.join(", ")}], "expected": ${expected}}`;
    writing = true;
    raw.dispatchEvent(new Event("input", { bubbles: true }));
    writing = false;
  });
  raw.addEventListener("input", () => {
    if (!writing) showFields(!fields.hidden);
  });

  function validFields() {
    if (fields.hidden) return true;
    for (const input of controls.querySelectorAll("textarea")) {
      try {
        JSON.parse(input.value);
      } catch {
        input.setAttribute("aria-invalid", "true");
        input.focus();
        message.textContent = gettext("每个框里填一个 JSON 值。字符串要加双引号。");
        return false;
      }
    }
    return true;
  }
  toggle.addEventListener("click", () => {
    if (!validFields()) return;
    showFields(fields.hidden);
    (fields.hidden ? raw : controls.querySelector("textarea")).focus();
  });
  raw.form.addEventListener("submit", (event) => {
    if (event.submitter?.value === "custom" && !validFields()) event.preventDefault();
  }, true);
  showFields(raw.dataset.rejected !== "1");
})();
