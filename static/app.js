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

const editor = document.querySelector("#editor-form");
if (editor) {
  const status = document.querySelector("#editor-status");
  const source = document.querySelector("#source");
  const notice = document.querySelector("#judge-notice");
  const judgeMessage = document.querySelector("#judge-message");
  const draftHint = document.querySelector("#judge-draft-hint");
  const recheck = notice?.querySelector("[data-readiness-url]");
  const grading = [...editor.querySelectorAll('button[name="mode"]')];
  let ready = grading.some((button) => !button.disabled);
  let checking = false;
  let sending = false;
  const conflict = document.getElementById("draft-conflict");
  const requestKey = editor.elements.namedItem("submission_key");
  const lastSubmission = document.getElementById("last-submission");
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
    if (dirty) {
      event.preventDefault();
      event.returnValue = "";
    }
  });

  async function postEditor(data, draft) {
    const controller = globalThis.AbortController ? new AbortController() : null;
    let timer;
    const timeout = new Promise((_, reject) => {
      timer = setTimeout(() => {
        reject(new Error(draft
          ? gettext("还没收到保存确认。请保留本页代码，稍后再保存一次。")
          : gettext("还没收到提交确认。请先查看「我的本题提交」。")));
        controller?.abort();
      }, 15000);
    });
    // A response can stall after its headers arrive. Only the winning
    // promise may update the draft version, rotate the key or navigate.
    async function readReply() {
      const response = await fetch(draft ? editor.dataset.draftUrl : editor.action, {
        method: "POST",
        body: data,
        headers: { Accept: "application/json" },
        credentials: "same-origin",
        signal: controller?.signal,
      });
      const isJson = response.headers.get("content-type")?.includes("application/json");
      const body = isJson ? await response.json().catch(() => null) : null;
      return { response, body };
    }
    try {
      return await Promise.race([readReply(), timeout]);
    } finally {
      clearTimeout(timer);
    }
  }

  editor.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = event.submitter;
    if (!button || sending) return;
    const replacing = button.name === "replace_draft";
    const draft = button.dataset.action === "draft" || replacing;
    const data = new FormData(editor);
    if (replacing) data.set(button.name, button.value);
    const sentSource = source.value;
    if (!draft) data.set("mode", button.value);
    const buttons = [...editor.querySelectorAll("button")];
    const previous = buttons.map((b) => b.disabled);
    sending = true;
    updateButtons();
    buttons.forEach((b) => {
      b.disabled = true;
    });
    status.textContent = draft ? gettext("正在保存…") : gettext("正在提交…");
    let unconfirmed = !draft && requestKey !== null;
    try {
      const { response, body } = await postEditor(data, draft);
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
      if (draft) {
        status.textContent = dirty
          ? gettext("上一份草稿已保存；当前还有修改。")
          : gettext("草稿已私密保存");
      } else if (dirty) {
        if (requestKey && body.next_submission_key) requestKey.value = body.next_submission_key;
        status.textContent = gettext("上次代码已提交。刚才的修改尚未保存。");
        if (lastSubmission) {
          lastSubmission.href = body.url;
          lastSubmission.hidden = false;
        }
        const budget = editor.querySelector(".editor-budget");
        if (budget && body.editor_budget) {
          budget.querySelector("summary").textContent = body.editor_budget.summary;
          budget.querySelector("[data-budget-details]").textContent = body.editor_budget.details;
        }
      } else {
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
    } finally {
      buttons.forEach((b, i) => {
        b.disabled = previous[i];
      });
      sending = false;
      updateButtons();
    }
  });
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
