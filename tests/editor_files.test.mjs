import assert from "node:assert/strict";
import test from "node:test";
import { unzipSync } from "fflate";
import {
  exerciseZip,
  readSource,
  sourceError,
} from "../frontend/editor-files.js";

const example = {
  format: 1,
  version_id: 81,
  formal_result: false,
  source_digest: "b".repeat(64),
  problem: { id: "count-items", language: "python", revision: 3 },
  public_tests: [{ name: "Exact number", args: [[1]], expected: 1 }],
};
const request = {
  origin: "https://example.test",
  raw: JSON.stringify(example),
  problem: "count-items",
  language: "python",
  digest: example.source_digest,
  version: "81",
  revision: "3",
  cudaLimit: 20000,
  text: "# 我的文件\n",
};

test("The pack preserves exact public JSON literals and the code from the editor", () => {
  const literal = "9007199254740993";
  const raw = request.raw.replace("[[1]]", "[[" + literal + "]]");
  const files = unzipSync(exerciseZip({ ...request, raw }));
  assert.deepEqual(Object.keys(files).sort(), [
    "count-items-v3/exercise.json",
    "count-items-v3/solution.py",
  ]);
  assert.equal(readSource(files["count-items-v3/solution.py"]), request.text);
  const metadata = readSource(files["count-items-v3/exercise.json"]);
  assert.ok(metadata.includes(literal));
  assert.equal(JSON.parse(metadata).server, request.origin);
  assert.ok(!metadata.includes(request.text.trim()));
});

test("Reject mismatched identities, private fields, unsafe names and oversized files", () => {
  for (const change of [
    { version: "82" },
    { revision: "5" },
    { language: "cuda" },
    { problem: "../a" },
    { digest: "c".repeat(64) },
    { text: " " },
    { text: "x".repeat(20001) },
    { raw: request.raw + " ".repeat(512000) },
  ]) {
    assert.throws(() => exerciseZip({ ...request, ...change }));
  }
  for (const change of [
    { formal_result: true },
    { public_tests: [] },
    { format: 2 },
    { problem: { ...example.problem, reference: "private" } },
    { problem: { ...example.problem, tests: [] } },
  ]) {
    const raw = JSON.stringify({ ...example, ...change });
    assert.throws(() => exerciseZip({ ...request, raw }));
  }
});

test("File import uses UTF-8, normalized newlines and language-specific limits", () => {
  const bytes = new TextEncoder().encode("\uFEFFone\r\ntwo\rthree🧮");
  assert.equal(readSource(bytes), "one\ntwo\nthree🧮");
  assert.throws(() => readSource(new Uint8Array([255])));
  for (const problem of [" ", "x\0", "\uD800"]) {
    assert.equal(sourceError(problem, "python", 20000), "invalid");
  }
  assert.equal(sourceError("🧮".repeat(20000), "javascript", 20000), null);
  assert.equal(sourceError("🧮".repeat(20001), "python", 20000), "length");
  assert.equal(sourceError("🧮".repeat(5000), "cuda", 20000), null);
  assert.equal(sourceError("🧮".repeat(5001), "cuda", 20000), "bytes");
});
