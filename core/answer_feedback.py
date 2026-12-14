"""Project only the public comparisons reached by a sequential CPU evaluation."""

import json
import math

from judge.evaluator import MAX_FIELD_CHARS, MAX_NUMBER_CHARS, VALUE_TYPES
from judge.results import LABELS, matches
from judge.sandbox import OUTPUT


def expected_at(expected, path):
    """Resolve zero-based list positions and field names in the reviewed answer only."""
    if type(path) is not list or len(path) > 32:
        raise ValueError("Invalid answer path")
    for key in path:
        if type(expected) is list and type(key) is int and 0 <= key < len(expected):
            expected = expected[key]
        elif type(expected) is dict and type(key) is str and len(key) <= MAX_FIELD_CHARS:
            expected = expected[key]
        else:
            raise ValueError("Unknown answer field")
    return expected


def checked_difference(problem, case, detail):
    """Discard optional diagnostics that do not describe this public sample."""
    if type(detail) is not dict:
        return None
    kind = detail.get("kind")
    index = detail.get("index")
    if problem["evaluator"] == "python-object-api-v1":
        if kind == "operation" and type(index) is int and 0 <= index < len(case["operations"]):
            return {"kind": kind, "index": index}
        return None
    path = detail.get("path")
    try:
        expected = expected_at(case["expected"], path)
    except (KeyError, ValueError):
        return None
    result = {"kind": kind, "path": path.copy()}
    actual = detail.get("actual")
    if kind == "missing" and path and type(path[-1]) is str:
        return result
    if (
        kind == "character"
        and type(expected) is str
        and type(index) is int
        and 0 <= index < len(expected)
    ):
        return {**result, "index": index}
    if kind == "length" and type(expected) in (str, dict, list):
        if type(actual) is int and 0 <= actual <= OUTPUT and actual != len(expected):
            return {**result, "actual": actual}
    if kind == "type" and actual in VALUE_TYPES.values():
        wanted = VALUE_TYPES[type(expected)]
        if actual != wanted and not (
            problem["comparison"]["kind"] == "numeric"
            and actual in ("integer", "float")
            and wanted in ("integer", "float")
        ):
            return {**result, "actual": actual}
    if kind == "boolean" and type(actual) is type(expected) is bool and actual != expected:
        return {**result, "actual": actual}
    if (
        kind == "number"
        and type(expected) in (int, float)
        and type(actual) is str
        and len(actual) <= MAX_NUMBER_CHARS
    ):
        try:
            number = json.loads(actual)
        except ValueError:
            return None
        if (
            type(number) in (int, float)
            and math.isfinite(number)
            and repr(number) == actual
            and (type(number) is type(expected) or problem["comparison"]["kind"] == "numeric")
            and not matches(number, expected, problem["comparison"])
        ):
            return {**result, "actual": actual}
    return None


def sequential_feedback(job):
    result = job.result
    if job.status != "finished" or job.mode not in {"run", "submit"} or type(result) is not dict:
        return {}
    if job.verdict not in LABELS or result.get("verdict", job.verdict) != job.verdict:
        return {}
    summary = {}
    if "verdict" in result:
        summary["verdict"] = job.verdict
    if "label" in result:
        summary["label"] = LABELS[job.verdict]
        if job.verdict == "internal_error" and result["label"] == "等待评测超时，请稍后重新提交。":
            summary["label"] = result["label"]
    if job.verdict == "internal_error":
        return summary

    problem = job.version.data
    cases = [c for c in problem["tests"] if job.mode == "submit" or c["public"] is True]
    passed, total = result.get("passed"), result.get("total")
    if (
        type(passed) is not int
        or type(total) is not int
        or not 0 <= passed <= total == len(cases)
        or (passed == total) != (job.verdict == "accepted")
    ):
        return summary
    summary.update(passed=passed, total=total)
    elapsed = result.get("elapsed_ms")
    if type(elapsed) is int and elapsed >= 0:
        summary["elapsed_ms"] = elapsed

    # Run omits protected cases. Submit stops at the first failure, even if it is hidden.
    reached = [(i, c) for i, c in enumerate(cases[: passed + 1]) if c["public"] is True]
    rows = result.get("public_cases")
    if type(rows) is not list or len(rows) != len(reached):
        return summary
    visible = []
    for row, (i, case) in zip(rows, reached, strict=True):
        verdict = "accepted" if i < passed else job.verdict
        if (
            type(row) is not dict
            or row.get("name") != case["name"]
            or row.get("verdict") != verdict
        ):
            return summary
        item = {"name": case["name"], "verdict": verdict, "label": LABELS[verdict]}
        if verdict == "wrong_answer":
            detail = checked_difference(problem, case, row.get("difference"))
            if detail:
                item["difference"] = detail
        visible.append(item)
    return {**summary, "public_cases": visible}
