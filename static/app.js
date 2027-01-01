"use strict";

const disclosure = document.querySelector(".nav-disclosure");
const moreLinks = document.getElementById("more-links");
if (disclosure && moreLinks && window.matchMedia) {
  const navToggle = disclosure.querySelector("summary");
  const compactNav = window.matchMedia(
    document.querySelector(".practice-workspace")
      ? "(max-width: 1199px), (max-height: 660px)"
      : "(max-width: 760px)",
  );
  navToggle.closest("nav").addEventListener("keydown", (event) => {
    if (event.key === "Escape" && compactNav.matches && disclosure.open) {
      disclosure.open = false;
      navToggle.focus();
    }
  });
  if (compactNav.addEventListener) {
    compactNav.addEventListener("change", () => {
      if (compactNav.matches) {
        // CSS can expose the summary before this event. Keep a menu just opened by the user.
        if (moreLinks.contains(document.activeElement)) disclosure.open = true;
      } else {
        disclosure.open = false;
        if (document.activeElement === navToggle) moreLinks.querySelector("a").focus();
      }
    });
  }
}

const goalSearch = document.getElementById("goal-search");
if (goalSearch) {
  const search = goalSearch.querySelector("input");
  const options = document.getElementById("goal-options");
  const limit = Number(options.dataset.limit);
  const choices = [...options.querySelectorAll(".choice-list > div")].map((row) => {
    const box = row.querySelector("input");
    const text = [row.textContent, box.value, box.value.replaceAll("-", " ")].join(" ");
    return { row, box, text: text.toLowerCase() };
  });
  function filterGoals() {
    const words = search.value.trim().toLowerCase().split(/\s+/);
    const selected = choices.filter(({ box }) => box.checked).length;
    let matches = 0;
    for (const { row, box, text } of choices) {
      const match = words.every((word) => text.includes(word));
      if (match) matches += 1;
      row.hidden = !match && !box.checked;
      box.disabled = !box.checked && selected >= limit;
    }
    goalSearch.querySelector("[data-selected]").textContent = selected;
    goalSearch.querySelector("[data-matches]").textContent = matches;
    goalSearch.querySelector("[data-limit-reached]").hidden = selected < limit;
  }
  search.addEventListener("input", filterGoals);
  options.addEventListener("change", filterGoals);
  window.addEventListener("pageshow", filterGoals);
  filterGoals();
  goalSearch.hidden = false;
}

async function readJsonReply(url, data, timeoutMessage) {
  const controller = globalThis.AbortController ? new AbortController() : null;
  let timer;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => {
      reject(new Error(timeoutMessage));
      controller?.abort();
    }, 15000);
  });
  // Include the response body in the timeout. Only the winning reply may change the page.
  async function readReply() {
    const response = await fetch(url, {
      method: data ? "POST" : "GET",
      body: data,
      cache: "no-store",
      mode: "same-origin",
      headers: { Accept: "application/json" },
      credentials: "same-origin",
      signal: controller?.signal,
    });
    const isJson = response.headers
      .get("content-type")
      ?.includes("application/json");
    const body = isJson ? await response.json().catch(() => null) : null;
    return { response, body };
  }
  try {
    return await Promise.race([readReply(), timeout]);
  } finally {
    clearTimeout(timer);
  }
}

if (window.fetch && window.FormData) {
  for (const form of document.querySelectorAll("form[data-inline-bookmark]")) {
    const button = form.querySelector("button");
    const action = form.elements.namedItem("action");
    const feedback = document.getElementById(
      button.getAttribute("aria-describedby"),
    );
    let pending = false;
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (pending) return;
      pending = true;
      button.setAttribute("aria-disabled", "true");
      feedback.textContent = "";
      try {
        const data = new FormData(form);
        data.set("inline", "1");
        const saving = action.value === "save";
        const { response, body } = await readJsonReply(
          form.getAttribute("action"),
          data,
          form.dataset.failure,
        );
        if (
          !response.ok ||
          response.redirected ||
          body?.problem !== form.dataset.inlineBookmark ||
          body.bookmarked !== saving
        ) {
          feedback.textContent = form.dataset.failure;
          return;
        }
        action.value = saving ? "remove" : "save";
        const label = saving ? form.dataset.remove : form.dataset.add;
        button.querySelector(".bookmark-label").textContent = label;
        button.title = label;
      } catch {
        feedback.textContent = form.dataset.failure;
      } finally {
        pending = false;
        button.removeAttribute("aria-disabled");
      }
    });
  }
}

const editor = document.querySelector("#editor-form");
if (editor) {
  const status = document.querySelector("#editor-status");
  const source = document.querySelector("#source");
  const notice = document.querySelector("#judge-notice");
  const judgeMessage = document.querySelector("#judge-message");
  const draftHint = document.querySelector("#judge-draft-hint");
  const recheck = notice?.querySelector("[data-readiness-url]");
  const customCase = document.getElementById("custom-case");
  const customMessage = document.getElementById("custom-message");
  let savedCase = customCase?.dataset.rejected === "1" ? null : customCase?.value;
  const caseChanged = () => customCase && customCase.value !== savedCase;
  if (customCase) {
    const picker = document.getElementById("custom-example");
    picker.parentElement.hidden = false;
    const reset = document.getElementById("custom-reset");
    let undo;
    function activeCaseField() {
      return document.querySelector("#custom-fields:not([hidden]) textarea") || customCase;
    }
    function updateReset() {
      const initial = picker.selectedOptions[0]?.dataset.text;
      reset.disabled = !initial || (undo == null && customCase.value === initial);
      reset.textContent = undo == null ? gettext("带入样例") : gettext("撤销带入");
    }
    picker.addEventListener("change", () => {
      undo = undefined;
      updateReset();
    });
    customCase.addEventListener("input", () => {
      undo = undefined;
      customMessage.textContent = "";
      updateReset();
    });
    reset.addEventListener("click", () => {
      const previous = customCase.value;
      const restoring = undo == null;
      customCase.value = restoring ? picker.selectedOptions[0].dataset.text : undo;
      customCase.dispatchEvent(new Event("input", { bubbles: true }));
      if (restoring) undo = previous;
      updateReset();
      activeCaseField().focus();
    });
    updateReset();
    document.getElementById("self-test-link").addEventListener("click", (event) => {
      event.preventDefault();
      document.getElementById("self-test").open = true;
      const field = activeCaseField();
      field.focus();
      field.scrollIntoView({ block: "center" });
    });
  }
  const grading = [...editor.elements].filter((button) => button.matches('button[name="mode"]'));
  let ready = grading.some((button) => !button.disabled);
  let checking = false;
  let sending = false;
  const conflict = document.getElementById("draft-conflict");
  const requestKey = editor.elements.namedItem("submission_key");
  const lastSubmission = document.getElementById("last-submission");
  const panel = document.getElementById("run-feedback");
  const runs = panel && setupRunFeedback(panel, source, readJsonReply, customCase);
  let dirty = Boolean(conflict && !conflict.hidden);

  const cudaSize = editor.querySelector("#cuda-source-size");
  if (cudaSize && typeof TextEncoder === "function") {
    const encoder = new TextEncoder();
    const updateSize = () => {
      cudaSize.textContent = interpolate(
        gettext("CUDA 运行与提交已用 %(used)s / %(limit)s 个 UTF-8 字节。"),
        { used: encoder.encode(source.value).byteLength, limit: cudaSize.dataset.limit },
        true,
      );
    };
    source.addEventListener("input", updateSize);
    updateSize();
  }

  function updateButtons() {
    grading.forEach((button) => {
      button.disabled = !ready || checking || sending;
    });
    if (recheck) recheck.disabled = checking || sending;
  }
  function showReadiness(message, available, showDraftHint = true) {
    ready = available;
    judgeMessage.textContent = message;
    draftHint.hidden = available || !showDraftHint;
    notice.classList.toggle("warning", !available);
    notice.hidden = false;
    updateButtons();
  }
  if (recheck) {
    recheck.parentElement.hidden = false;
    recheck.addEventListener("click", async () => {
      checking = true;
      updateButtons();
      judgeMessage.textContent = gettext("正在检查评测状态…");
      try {
        const response = await fetch(recheck.dataset.readinessUrl, {
          cache: "no-store",
          headers: { Accept: "application/json" },
          mode: "same-origin",
          redirect: "error",
          signal: globalThis.AbortSignal?.timeout?.(10000),
        });
        const outdated = gettext("这道题已更新或下线。请先复制当前代码，再打开题库。");
        if (response.status === 404) {
          showReadiness(outdated, false, false);
          return;
        }
        if (!response.ok || response.redirected) throw new Error();
        const data = await response.json();
        if (
          !Number.isSafeInteger(data.version_id) ||
          typeof data.available !== "boolean" ||
          typeof data.message !== "string"
        ) throw new Error();
        if (String(data.version_id) !== editor.elements.version.value) {
          showReadiness(outdated, false, false);
        } else {
          showReadiness(data.message, data.available);
        }
      } catch {
        showReadiness(gettext("暂时无法核对评测状态，请稍后重试。"), false);
      } finally {
        checking = false;
        updateButtons();
      }
    });
  }
  source.addEventListener("input", () => {
    dirty = true;
    status.textContent = gettext("尚未保存");
  });
  window.addEventListener("beforeunload", (event) => {
    if (dirty || caseChanged()) {
      event.preventDefault();
      event.returnValue = "";
    }
  });

  const guest = document.getElementById("guest-draft");
  if (guest?.showModal && typeof gettext === "function" && window.fetch) {
    setupGuestDraft(guest, editor, source, readJsonReply, (saved) => {
      dirty = source.value !== saved;
      if (dirty) {
        status.textContent = gettext("上一份草稿已保存；当前还有修改。");
      } else {
        // A fragment-only navigation would keep the guest form and its old CSRF token.
        window.location.reload();
      }
    });
  }

  editor.addEventListener("submit", async (event) => {
    if (event.defaultPrevented) return;
    event.preventDefault();
    const button = event.submitter;
    if (!button || sending) return;
    const replacing = button.name === "replace_draft";
    const draft = button.dataset.action === "draft" || replacing;
    const data = new FormData(editor);
    if (replacing) data.set(button.name, button.value);
    const sentSource = source.value;
    const custom = !draft && button.value === "custom";
    const sentCase = custom ? customCase.value : null;
    if (!custom) data.delete("custom_case");
    else customMessage.textContent = gettext("正在提交…");
    if (!draft) data.set("mode", button.value);
    const buttons = [...editor.elements].filter((item) => item.matches('button[type="submit"]'));
    const previous = buttons.map((b) => b.disabled);
    sending = true;
    updateButtons();
    buttons.forEach((b) => {
      b.disabled = true;
    });
    status.textContent = draft ? gettext("正在保存…") : gettext("正在提交…");
    let unconfirmed = !draft && requestKey !== null;
    try {
      const { response, body } = await readJsonReply(
        draft ? editor.dataset.draftUrl : editor.action, data,
        draft ? gettext("还没收到保存确认。请保留本页代码，稍后再保存一次。")
              : gettext("还没收到提交确认。请先查看「我的本题提交」。"),
      );
      if (response.redirected || response.status === 401 || response.status === 403) {
        unconfirmed = false;
        throw new Error(gettext("登录可能已过期。请先保留代码，再刷新并登录。"));
      }
      if (!body || (!draft && response.ok && !body.url)) {
        throw new Error(gettext("操作失败，请稍后重试。"));
      }
      if (response.status < 500 || (response.status === 503 && body.error)) unconfirmed = false;
      if (!draft && response.status === 503 && notice && typeof body.error === "string") {
        showReadiness(body.error, false, false);
        if (custom) customMessage.textContent = body.error;
        status.textContent = dirty ? gettext("尚未保存") : "";
        return;
      }
      if (!draft && requestKey && response.status === 409 && body.next_submission_key) {
        requestKey.value = body.next_submission_key;
      }
      if (response.status === 409 && body.draft_conflict && conflict) {
        dirty = true;
        status.textContent = "";
        conflict.querySelector("code").textContent = body.draft_conflict.source;
        editor.elements.replace_draft.value = body.draft_conflict.revision;
        conflict.querySelector("details").open = false;
        conflict.hidden = false;
        if (custom) customMessage.textContent = body.error;
        conflict.querySelector("summary").focus();
        return;
      }
      if (!response.ok) throw new Error(body.error || gettext("操作失败，请稍后重试。"));
      if (body.draft_revision && conflict) {
        // The response describes the text we sent, including when typing continued.
        editor.elements.draft_revision.value = body.draft_revision;
        conflict.hidden = true;
        conflict.querySelector("code").textContent = "";
        editor.elements.replace_draft.value = "";
      }
      dirty = source.value !== sentSource;
      if (custom) savedCase = sentCase;
      const inlineRun = runs && !draft && (custom || button.value === "run") && body.run_feedback_url;
      if (draft) {
        status.textContent = dirty
          ? gettext("上一份草稿已保存；当前还有修改。")
          : gettext("草稿已私密保存");
      } else if (dirty || inlineRun || caseChanged()) {
        if (requestKey && body.next_submission_key) requestKey.value = body.next_submission_key;
        status.textContent = dirty ? gettext("上次代码已提交。刚才的修改尚未保存。") : "";
        if (inlineRun) {
          lastSubmission.hidden = true;
          runs.show(body, sentSource, editor.elements.version.value, sentCase);
          if (custom) {
            customMessage.textContent = caseChanged()
              ? gettext("用例已修改，结果对应运行时的数据。")
              : gettext("自测已提交。结果显示在代码下方。");
            if (!dirty && !caseChanged() && !window.matchMedia("(min-width: 900px)").matches) {
              panel.scrollIntoView({ block: "center" });
            }
          }
        } else if (lastSubmission) {
          runs?.clear();
          if (!dirty && caseChanged()) status.textContent = gettext("自测数据尚未保存，可以在新标签页查看提交结果。");
          lastSubmission.href = body.url;
          lastSubmission.hidden = false;
        }
        const budget = editor.querySelector(".editor-budget");
        if (budget && body.editor_budget) {
          budget.querySelector("summary").textContent = body.editor_budget.summary;
          budget.querySelector("[data-budget-details]").textContent = body.editor_budget.details;
        }
      } else {
        runs?.clear();
        window.location.assign(body.url);
      }
    } catch (error) {
      if (unconfirmed) {
        status.textContent = source.value === sentSource
          ? gettext("还没收到确认。请保留原代码，再点同一按钮重试，不会重复扣额度。")
          : gettext("还没收到提交确认。代码已有修改，请先查看「我的本题提交」。");
      } else {
        status.textContent = error.message || gettext("连接中断，请稍后重试。");
      }
      if (custom) {
        customMessage.textContent = unconfirmed
          ? gettext("还没收到确认。请用相同的代码和自测数据重试，或查看提交历史。")
          : status.textContent;
      }
    } finally {
      buttons.forEach((b, i) => {
        b.disabled = previous[i];
      });
      sending = false;
      updateButtons();
    }
  });
}

function setupRunFeedback(panel, source, request, customCase) {
  const kind = panel.querySelector("#run-kind");
  const normalLabel = kind.textContent;
  const normalTitle = panel.getAttribute("aria-label");
  const state = panel.querySelector("#run-state");
  const modified = panel.querySelector("#run-modified");
  const link = panel.querySelector("#run-link");
  const toggle = panel.querySelector("#run-toggle");
  const details = panel.querySelector("#run-details");
  const refresh = panel.querySelector("#run-refresh");
  let current;
  let timer;

  function expand(open) {
    toggle.setAttribute("aria-expanded", String(open));
    details.hidden = !open;
  }
  function compareSource() {
    const changedCase = current?.sentCase != null && customCase.value !== current.sentCase;
    modified.hidden = !current || (source.value === current.source && !changedCase);
    modified.textContent = changedCase
      ? gettext("用例已修改，结果对应运行时的数据。")
      : gettext("代码已修改，结果对应运行时的代码。");
  }
  source.addEventListener("input", compareSource);
  customCase?.addEventListener("input", compareSource);
  toggle.addEventListener("click", () => expand(details.hidden));
  refresh.addEventListener("click", () => poll(current));

  async function poll(run) {
    const unavailable = gettext("暂时无法读取结果");
    refresh.hidden = true;
    try {
      const { response, body } = await request(run.url, null, unavailable);
      // An older GET can finish after a second Run, even for identical source.
      if (current !== run) return;
      if (response.redirected || [401, 403].includes(response.status)) {
        state.textContent = gettext("登录已过期，请重新登录后查看结果。");
        return;
      }
      if (
        !response.ok || body?.id !== run.id || String(body.version_id) !== run.version ||
        typeof body.label !== "string"
      ) throw new Error();
      if (body.status === "queued" || body.status === "running") {
        if (state.textContent !== body.label) state.textContent = body.label;
        timer = setTimeout(() => poll(run), 1500);
        return;
      }
      if (
        body.status !== "finished" || typeof body.details !== "string" ||
        typeof body.accepted !== "boolean"
      ) throw new Error();
      // Only the server-rendered, autoescaped owner feedback goes here.
      details.innerHTML = body.details;
      state.textContent = body.label;
      panel.dataset.outcome = body.accepted ? "passed" : "failed";
      toggle.disabled = false;
      expand(!body.accepted);
    } catch {
      if (current !== run) return;
      state.textContent = unavailable;
      refresh.hidden = false;
    }
  }
  function clear() {
    clearTimeout(timer);
    current = null;
    panel.hidden = true;
    delete panel.dataset.outcome;
    details.replaceChildren();
    expand(false);
  }
  function show(job, sentSource, version, sentCase) {
    clear();
    const custom = sentCase !== null;
    kind.textContent = custom ? gettext("自测") : normalLabel;
    panel.setAttribute("aria-label", custom ? gettext("自测") : normalTitle);
    current = { id: job.id, url: job.run_feedback_url, source: sentSource, version, sentCase };
    link.href = job.url;
    toggle.disabled = true;
    compareSource();
    panel.hidden = false;
    state.textContent = gettext("正在读取结果…");
    poll(current);
  }
  return { clear, show };
}

function setupGuestDraft(dialog, editor, source, request, saved) {
  const message = dialog.querySelector("#guest-message");
  const auth = dialog.querySelector("#guest-auth");
  const owner = dialog.querySelector("#guest-owner");
  const conflict = dialog.querySelector("#guest-conflict");
  const check = dialog.querySelector("#guest-check");
  const save = dialog.querySelector("#guest-save");
  const replace = dialog.querySelector("#guest-replace");
  const cancel = dialog.querySelector("#guest-cancel");
  let account, replacement;
  let sequence = 0;
  let saving = false;
  let returning = false;

  function reset() {
    account = replacement = null;
    owner.querySelector("bdi").textContent = "";
    conflict.querySelector("code").textContent = "";
    owner.hidden = conflict.hidden = save.hidden = replace.hidden = true;
    auth.hidden = check.hidden = false;
  }

  function dismiss() {
    sequence++;
    returning = false;
    reset();
    message.textContent = "";
    dialog.close();
  }

  async function checkLogin() {
    const attempt = ++sequence;
    returning = false;
    reset();
    check.disabled = true;
    const failed = gettext("暂时无法确认账号。代码仍在本页，请重试。");
    message.textContent = gettext("正在确认登录状态…");
    try {
      const { response, body } = await request(dialog.dataset.url, null, failed);
      if (attempt !== sequence || !dialog.open) return;
      if (response.status === 401) {
        message.textContent = gettext("请在新标签页登录或注册，再回到这里确认账号。登录不会自动保存代码。");
        return;
      }
      if (response.status === 404 || (response.ok && body &&
          String(body.version_id) !== editor.elements.version.value)) {
        message.textContent = gettext("这道题已更新或下线。请先复制当前代码，再打开题库。");
        auth.hidden = check.hidden = true;
        return;
      }
      if (!response.ok || response.redirected || !body?.username ||
          !body.csrf_token || !body.draft_revision) throw new Error();
      account = body;
      owner.querySelector("bdi").textContent = account.username;
      auth.hidden = check.hidden = true;
      owner.hidden = save.hidden = false;
      message.textContent = gettext("请确认账号。已有不同的草稿时，可以先对照再决定是否替换。");
      save.focus();
    } catch {
      if (attempt === sequence) message.textContent = failed;
    } finally {
      if (attempt === sequence) check.disabled = false;
    }
  }

  async function saveToAccount(event) {
    if (!account || saving) return;
    const data = new FormData(editor);
    const sent = source.value;
    data.set("csrfmiddlewaretoken", account.csrf_token);
    data.set("draft_revision", account.draft_revision);
    if (event.currentTarget === replace) data.set("replace_draft", replacement);
    saving = save.disabled = replace.disabled = cancel.disabled = true;
    const timeout = gettext("还没收到保存确认。请保留本页代码，稍后再保存一次。");
    message.textContent = gettext("正在保存…");
    try {
      const { response, body } = await request(dialog.dataset.url, data, timeout);
      if (response.status === 401 || response.status === 403 || response.redirected) {
        reset();
        message.textContent = gettext("登录状态已变。请重新确认账号后再保存。");
      } else if (response.status === 409 && body?.draft_conflict) {
        replacement = body.draft_conflict.revision;
        conflict.querySelector("code").textContent = body.draft_conflict.source;
        conflict.hidden = replace.hidden = false;
        save.hidden = true;
        message.textContent = gettext("这份草稿与你的代码不同。可以先复制需要的部分，或返回编辑。");
        conflict.querySelector("pre").focus();
      } else if (response.status === 404 || response.status === 409) {
        reset();
        auth.hidden = check.hidden = true;
        message.textContent = gettext("这道题已更新或下线。请先复制当前代码，再打开题库。");
      } else if (response.ok && body?.saved === true && body.draft_revision) {
        dismiss();
        saved(sent);
      } else {
        message.textContent = body?.error || timeout;
      }
    } catch {
      message.textContent = timeout;
    } finally {
      saving = save.disabled = replace.disabled = cancel.disabled = false;
    }
  }

  for (const link of document.querySelectorAll("[data-editor-auth]")) {
    link.removeAttribute("target");
    link.addEventListener("click", (event) => {
      if (source.value === source.defaultValue || event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      dialog.showModal();
      checkLogin();
      auth.querySelector(link.dataset.editorAuth === "register" ? "a:last-child" : "a").focus();
    });
  }
  auth.addEventListener("click", () => { returning = true; });
  function returnedToEditor() {
    if (dialog.open && returning && !saving && !document.hidden) checkLogin();
  }
  window.addEventListener("focus", returnedToEditor);
  document.addEventListener("visibilitychange", returnedToEditor);
  check.addEventListener("click", checkLogin);
  save.addEventListener("click", saveToAccount);
  replace.addEventListener("click", saveToAccount);
  cancel.addEventListener("click", dismiss);
  dialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    if (!saving) dismiss();
  });
  window.addEventListener("pagehide", dismiss);
}

const resultPanel = document.querySelector("[data-poll-url]");
if (resultPanel) {
  const state = resultPanel.querySelector("#submission-state");
  const feedback = resultPanel.querySelector("#poll-status");
  let failures = 0;
  const stopPolling = () => {
    feedback.textContent = gettext("暂时无法读取状态，请刷新页面或重新登录。");
  };
  const poll = async () => {
    try {
      const response = await fetch(resultPanel.dataset.pollUrl, {
        headers: { Accept: "application/json" },
        cache: "no-store",
      });
      if (response.redirected || [401, 403, 404].includes(response.status)) {
        stopPolling();
        return;
      }
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (data.status === "finished") {
        window.location.reload();
        return;
      }
      if (!data.status_label) throw new Error();
      if (state.textContent !== data.status_label)
        state.textContent = data.status_label;
      if (failures) feedback.textContent = "";
      failures = 0;
    } catch {
      failures += 1;
      if (failures >= 10) {
        stopPolling();
        return;
      }
      if (failures === 1)
        feedback.textContent = gettext(
          "连接暂时中断，正在重试。你也可以稍后在提交历史查看结果。",
        );
    }
    window.setTimeout(poll, Math.min(15000, 1500 * (failures + 1)));
  };
  window.setTimeout(poll, 1500);
}
