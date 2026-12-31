"""Read-only line comparison of two private submission snapshots."""

import re
from difflib import SequenceMatcher

CONTEXT = 3
# Trim the common ends before matching. A valid 20,000-character submission
# can still contain 20,000 identical lines, a poor input for SequenceMatcher.
MATCH_LINES = 400
LINES = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+\Z")
ENDINGS = {"\n": "LF", "\r": "CR", "\r\n": "CRLF"}


def _display(line, whitespace):
    code = line.rstrip("\r\n")
    ending = line[len(code) :]
    if whitespace:
        code = code.replace(" ", "·").replace("\t", "→   ")
    return {"code": code, "ending": ENDINGS.get(ending)}


def compare_sources(before, after, *, whitespace=False):
    if before == after:
        return {"same": True}

    left, right = LINES.findall(before), LINES.findall(after)
    start = 0
    while start < min(len(left), len(right)) and left[start] == right[start]:
        start += 1
    a, b = len(left), len(right)
    while min(a, b) > start and left[a - 1] == right[b - 1]:
        a -= 1
        b -= 1
    if max(a, b) - start > MATCH_LINES:
        # Show both intervals verbatim. Do not call the unchanged lines inside
        # them insertions or deletions, or create thousands of HTML elements.
        blocks = []
        for label, lines, end in (("A", left, a), ("B", right, b)):
            body = "".join(lines[start:end])
            if whitespace:
                body = body.replace(" ", "·").replace("\t", "→   ")
                body = re.sub(r"\r\n?|\n", lambda m: f"[{ENDINGS[m[0]]}]\n", body)
            blocks.append({"side": label, "start": start + 1, "end": end, "body": body})
        return {"blocks": blocks}

    rows = []

    def context(i, j, count, *, keep_first=True, keep_last=True):
        # An unchanged run between two edits has context on both sides.
        head = min(count, CONTEXT) if keep_first else 0
        tail = min(count - head, CONTEXT) if keep_last else 0

        def keep(offset):
            rows.append(
                {
                    "left": i + offset + 1,
                    "right": j + offset + 1,
                    **_display(left[i + offset], whitespace),
                }
            )

        for offset in range(head):
            keep(offset)
        if count > head + tail:
            rows.append({"gap": count - head - tail})
        for offset in range(count - tail, count):
            keep(offset)

    added = removed = 0
    context(0, 0, start, keep_first=False)
    matcher = SequenceMatcher(None, left[start:a], right[start:b], autojunk=False)
    for tag, i, j, k, m in matcher.get_opcodes():
        if tag == "equal":
            context(start + i, start + k, j - i)
            continue
        removed += j - i
        added += m - k
        for n in range(start + i, start + j):
            rows.append({"left": n + 1, "kind": "remove", **_display(left[n], whitespace)})
        for n in range(start + k, start + m):
            rows.append({"right": n + 1, "kind": "add", **_display(right[n], whitespace)})
    context(a, b, len(left) - a, keep_last=False)
    return {
        "rows": rows,
        "added": added,
        "removed": removed,
        "max_line": max(len(left), len(right)),
    }
