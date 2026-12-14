"use strict";

(() => {
  const workspace = document.querySelector(".practice-workspace .workspace");
  if (!workspace) return;
  const divider = document.getElementById("workspace-split");
  const expand = document.getElementById("editor-expand");
  const tools = document.getElementById("editor-compact-tools");
  const panel = document.getElementById("editor-panel");
  const wide = window.matchMedia("(min-width: 900px)");
  const shortDesktop = window.matchMedia("(min-width: 900px) and (max-height: 660px)");
  const smallWindow = window.matchMedia("(max-width: 600px), (max-height: 520px)");
  const storageKey = "praximesh.statementWidthPercent";
  const defaultWidth = 40;
  let preferred = defaultWidth;
  let pointer = null;
  let savedY = 0;
  try {
    const stored = Number(localStorage.getItem(storageKey));
    if (stored >= 26 && stored <= 58) preferred = stored;
  } catch {
    // Adjusting the split also works with browser storage disabled.
  }

  function setWidth(value) {
    if (!wide.matches || divider.hidden) return;
    const width = workspace.clientWidth;
    const min = Math.max(26, Math.ceil((320 * 100) / width));
    const max = Math.min(58, Math.floor(((width - 460 - divider.offsetWidth) * 100) / width));
    const percent = Math.max(min, Math.min(max, Math.round(value)));
    workspace.style.setProperty("--statement-width", percent + "%");
    divider.setAttribute("aria-valuemin", min);
    divider.setAttribute("aria-valuemax", max);
    divider.setAttribute("aria-valuenow", percent);
  }

  function rememberWidth() {
    preferred = Number(divider.getAttribute("aria-valuenow"));
    try {
      localStorage.setItem(storageKey, String(preferred));
    } catch {
      // The preference then lasts only as long as this page.
    }
  }

  function refresh() {
    const expanded = document.body.classList.contains("editor-expanded");
    divider.hidden = !wide.matches || expanded;
    setWidth(preferred);
    const compact = shortDesktop.matches || (expanded && smallWindow.matches);
    // Keep the current keyboard target reachable when the toolbar changes shape.
    if (compact && document.activeElement?.closest("#editor-tools, #editor-keyboard-help")) {
      tools.setAttribute("aria-expanded", "true");
    }
    if (!compact && document.activeElement === tools) expand.focus({ preventScroll: true });
    panel.classList.toggle("compact-tools", compact);
    fitViewport();
  }

  function fitViewport() {
    // Some mobile keyboards shrink only the visual viewport. Pinch zoom
    // should magnify the existing layout without resizing the editor.
    const viewport = window.visualViewport;
    if (viewport?.scale === 1 && viewport.height < innerHeight) {
      panel.style.setProperty("--visible-height", viewport.height + "px");
    } else {
      panel.style.removeProperty("--visible-height");
    }
  }

  divider.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || !event.isPrimary) return;
    pointer = event.pointerId;
    divider.setPointerCapture(pointer);
    workspace.classList.add("resizing");
  });
  divider.addEventListener("pointermove", (event) => {
    if (event.pointerId !== pointer) return;
    const rect = workspace.getBoundingClientRect();
    setWidth(((event.clientX - rect.left - divider.offsetWidth / 2) * 100) / rect.width);
  });
  divider.addEventListener("lostpointercapture", (event) => {
    if (event.pointerId !== pointer) return;
    pointer = null;
    workspace.classList.remove("resizing");
    if (!divider.hidden) rememberWidth();
  });
  divider.addEventListener("dblclick", () => {
    setWidth(defaultWidth);
    rememberWidth();
  });
  divider.addEventListener("keydown", (event) => {
    const now = Number(divider.getAttribute("aria-valuenow"));
    const next = {
      ArrowLeft: now - 2,
      ArrowRight: now + 2,
      Home: 0,
      End: 100,
      Enter: defaultWidth,
    }[event.key];
    if (typeof next !== "number") return;
    event.preventDefault();
    setWidth(next);
    rememberWidth();
  });

  function toggleEditor() {
    const previousY = window.scrollY;
    const expanded = document.body.classList.toggle("editor-expanded");
    if (expanded) savedY = previousY;
    expand.firstElementChild.hidden = expanded;
    expand.lastElementChild.hidden = !expanded;
    tools.setAttribute("aria-expanded", "false");
    refresh();
    window.scrollTo(0, expanded ? 0 : savedY);
    expand.focus({ preventScroll: true });
    if (!expanded && !wide.matches && panel.getBoundingClientRect().top > innerHeight) {
      panel.scrollIntoView();
    }
  }
  expand.hidden = false;
  tools.addEventListener("click", () => {
    tools.setAttribute("aria-expanded", String(tools.getAttribute("aria-expanded") !== "true"));
  });
  expand.addEventListener("click", toggleEditor);
  expand.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && document.body.classList.contains("editor-expanded")) {
      toggleEditor();
    }
  });
  window.addEventListener("resize", refresh);
  window.visualViewport?.addEventListener("resize", fitViewport);
  refresh();
})();
