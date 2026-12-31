import { zipSync } from "fflate";
import {
  SOURCE_CHARACTER_LIMIT,
  exceedsCharacterLimit,
} from "./source-length.js";

const extensions = new Map([
  ["python", ".py"],
  ["javascript", ".js"],
  ["cuda", ".cu"],
]);
const utf8 = new TextEncoder();
const metadataLimit = 512000;

export function sourceError(text, language, cudaLimit) {
  if (!text.trim() || text.includes("\0") || /[\uD800-\uDFFF]/u.test(text))
    return "invalid";
  if (exceedsCharacterLimit(text)) return "length";
  if (language === "cuda" && utf8.encode(text).length > cudaLimit)
    return "bytes";
  return null;
}

export function readSource(bytes) {
  // TextDecoder strips one leading UTF-8 BOM. Match the textarea's line endings.
  return new TextDecoder("utf-8", { fatal: true })
    .decode(bytes)
    .replace(/\r\n?/g, "\n");
}

export function exerciseZip({
  raw,
  origin,
  text,
  language,
  version,
  problem,
  digest,
  revision,
  cudaLimit,
}) {
  const doc = JSON.parse(raw);
  const ext = extensions.get(language);
  if (
    !ext ||
    !/^[a-z0-9][a-z0-9-]{0,79}$/.test(problem) ||
    !/^[1-9][0-9]*$/.test(revision) ||
    !/^[0-9a-f]{64}$/.test(digest) ||
    doc?.format !== 1 ||
    doc.formal_result !== false ||
    !Number.isSafeInteger(doc.version_id) ||
    String(doc.version_id) !== version ||
    doc.source_digest !== digest ||
    doc.problem?.id !== problem ||
    doc.problem.language !== language ||
    String(doc.problem.revision) !== revision ||
    !Array.isArray(doc.public_tests) ||
    !doc.public_tests.length ||
    "reference" in doc.problem ||
    "tests" in doc.problem ||
    sourceError(text, language, cudaLimit)
  )
    throw new Error("Exercise mismatch");

  // Preserve JSON number literals from the public package, including integers above 2^53.
  const meta = utf8.encode(
    '{"server":' + JSON.stringify(origin) + ',"package":' + raw + "}\n",
  );
  if (meta.length > metadataLimit) throw new Error("Exercise too large");
  const directory = problem + "-v" + revision;
  return zipSync(
    {
      [directory + "/exercise.json"]: meta,
      [directory + "/solution" + ext]: utf8.encode(text),
    },
    { level: 0, os: 3, attrs: 0o100600 << 16 },
  );
}

async function publicPackage(path, signal) {
  const response = await fetch(path, {
    signal,
    method: "GET",
    mode: "same-origin",
    credentials: "omit",
    redirect: "error",
    cache: "no-store",
    referrerPolicy: "no-referrer",
    headers: { Accept: "application/json" },
  });
  if (
    !response.ok ||
    response.headers.get("Content-Type")?.split(";")[0] !== "application/json"
  )
    throw new Error("Missing public exercise");
  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let size = 0;
  let raw = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) return raw + decoder.decode();
      size += value.length;
      if (size > metadataLimit) throw new Error("Exercise too large");
      raw += decoder.decode(value, { stream: true });
    }
  } finally {
    reader.releaseLock();
  }
}

function saveFile(dialog, name, data, type) {
  const link = document.createElement("a");
  const url = URL.createObjectURL(new Blob([data], { type }));
  link.download = name;
  link.href = url;
  dialog.append(link);
  try {
    link.click();
  } finally {
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }
}

export function setupFiles({ language, snapshot, replace }) {
  const dialog = document.querySelector("#editor-files");
  const trigger = document.querySelector('[data-command="files"]');
  const ext = extensions.get(language);
  if (!dialog?.showModal || !trigger || !ext) return;
  const archive = dialog.querySelector("[data-archive]");
  const output = dialog.querySelector("[data-download-status]");
  const status = dialog.querySelector("[data-import-status]");
  const fileInput = dialog.querySelector("#solution-file");
  const preview = dialog.querySelector("[data-preview]");
  const code = preview.querySelector("pre");
  const cudaLimit = Number(dialog.dataset.cudaLimit);
  const filename = dialog.dataset.problem + "-v" + dialog.dataset.revision;
  const errors = {
    invalid: gettext("请选择非空的 UTF-8 源码，文件中不能有空字符。"),
    length: gettext("代码超过 20,000 个字符，请缩短后再试。"),
    bytes: gettext("CUDA 源码超过 20,000 个 UTF-8 字节，请缩短后再试。"),
    changed: gettext("编辑区的代码已改变。请重新选择文件。"),
    package: gettext("无法取得匹配的公开题目。可以先下载代码，稍后再试。"),
  };
  let reading = 0;
  let selected = null;
  let transfer = null;

  function clearPreview(message = "") {
    reading++;
    selected = null;
    preview.hidden = true;
    code.textContent = "";
    status.textContent = message;
    fileInput.value = "";
  }
  function reset() {
    clearPreview();
    transfer?.abort();
    transfer = null;
    archive.disabled = false;
    output.textContent = "";
  }
  fileInput.accept = ext;
  dialog.querySelector("[data-extension]").textContent = ext;
  dialog
    .querySelector("[data-choose]")
    .addEventListener("click", () => fileInput.click());
  trigger.hidden = false;
  trigger.addEventListener("click", () => {
    reset();
    dialog.showModal();
    dialog.scrollTop = 0;
  });
  dialog
    .querySelector("[data-close]")
    .addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    if (!dialog.open) reset();
  });
  window.addEventListener("pagehide", () => {
    dialog.close();
    reset();
  });

  dialog.querySelector("[data-code]").addEventListener("click", () => {
    const { text } = snapshot();
    saveFile(dialog, filename + ext, text, "text/plain;charset=utf-8");
    output.textContent = gettext("已请求下载当前代码。");
  });

  archive.addEventListener("click", async () => {
    if (transfer) return;
    const { text } = snapshot();
    const error = sourceError(text, language, cudaLimit);
    if (error) {
      output.textContent = errors[error];
      return;
    }
    const request = new AbortController();
    transfer = request;
    archive.disabled = true;
    output.textContent = gettext("正在读取同一版本的公开题目…");
    const timer = setTimeout(() => request.abort(), 15000);
    try {
      const raw = await publicPackage(dialog.dataset.package, request.signal);
      if (!dialog.open || transfer !== request) return;
      if (request.signal.aborted) throw new Error("Timeout");
      const data = exerciseZip({
        ...dialog.dataset,
        raw,
        text,
        language,
        cudaLimit,
        origin: location.origin,
      });
      saveFile(dialog, filename + ".zip", data, "application/zip");
      output.textContent = gettext("已请求下载练习包，包含点击下载时的代码。");
    } catch {
      if (dialog.open && transfer === request)
        output.textContent = errors.package;
    } finally {
      clearTimeout(timer);
      request.abort();
      if (transfer === request) {
        transfer = null;
        archive.disabled = false;
      }
    }
  });

  fileInput.addEventListener("change", async () => {
    const file = fileInput.files[0];
    clearPreview();
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(ext)) {
      status.textContent = interpolate(gettext("请为这道题选择 %s 文件。"), [
        ext,
      ]);
      return;
    }
    if (file.size > 4 * SOURCE_CHARACTER_LIMIT + 3) {
      status.textContent = gettext("文件太大。请只选择一份解法源码。");
      return;
    }
    const active = reading;
    const before = snapshot();
    status.textContent = gettext("正在本机读取文件…");
    try {
      const text = readSource(await file.arrayBuffer());
      if (!dialog.open || active !== reading) return;
      const error = sourceError(text, language, cudaLimit);
      if (error) {
        status.textContent = errors[error];
      } else if (snapshot().revision !== before.revision) {
        status.textContent = errors.changed;
      } else if (before.text === text) {
        status.textContent = gettext("这份文件和编辑区里的代码相同。");
      } else {
        selected = { text, revision: before.revision };
        status.textContent = interpolate(
          gettext("%(file)s · %(count)s 个字符"),
          {
            file: file.name,
            count: Array.from(text).length,
          },
          true,
        );
        code.textContent = text;
        preview.hidden = false;
        code.scrollTop = code.scrollLeft = 0;
        preview.scrollIntoView({ block: "nearest" });
      }
    } catch {
      if (dialog.open && active === reading)
        status.textContent = errors.invalid;
    }
  });

  dialog.querySelector("[data-replace]").addEventListener("click", () => {
    if (!selected || snapshot().revision !== selected.revision) {
      clearPreview(errors.changed);
      return;
    }
    const { text } = selected;
    dialog.close();
    replace(text);
  });
}
