"""Validate bounded matrix exercises and explain numerical errors on public cases."""

import math

from judge.answer_numbers import checked_number
from judge.results import LABELS


def shape(value):
    if not isinstance(value, list):
        return ()
    if not value:
        return (0,)
    first = shape(value[0])
    if first is None or any(shape(item) != first for item in value[1:]):
        return None
    return (len(value), *first)


def number(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def matrix(value):
    return (
        isinstance(value, list)
        and 1 <= len(value) <= 128
        and isinstance(value[0], list)
        and 1 <= len(value[0]) <= 128
        and all(
            isinstance(row, list) and len(row) == len(value[0]) and all(number(x) for x in row)
            for row in value
        )
    )


def validate_cases(problem):
    if problem.get("comparison", {}).get("kind") != "numeric":
        raise ValueError("NumPy exercises require a declared numerical tolerance.")
    for case in problem["tests"]:
        args = case["args"]
        if (
            not isinstance(args, list)
            or not 1 <= len(args) <= 8
            or not all(matrix(a) for a in args)
            or not matrix(case["expected"])
        ):
            raise ValueError("NumPy function cases require finite rectangular matrices.")


def public_diagnostic(actual, expected):
    expected_shape = [len(expected), len(expected[0])]
    dimensions = shape(actual)
    observed = list(dimensions) if dimensions is not None else None
    report = {"expected_shape": expected_shape, "returned_shape": observed, "max_abs_error": None}
    if observed == expected_shape and matrix(actual):
        error = max(
            abs(x - y)
            for xs, ys in zip(actual, expected, strict=True)
            for x, y in zip(xs, ys, strict=True)
        )
        if number(error):
            report["max_abs_error"] = float(error)
    return report


def _cell_difference(detail, expected, comparison, maximum):
    if type(detail) is not dict or detail.get("kind") != "number":
        return None
    path = detail.get("path")
    if type(path) is not list or len(path) != 2 or any(type(i) is not int for i in path):
        return None
    r, c = path
    if not (0 <= r < len(expected) and 0 <= c < len(expected[r])):
        return None
    target = expected[r][c]
    literal = detail.get("actual")
    value = checked_number(literal, target, comparison)
    if value is None:
        return None
    error = float(abs(value - target))
    if error > maximum or (len(expected) == len(expected[r]) == 1 and error != maximum):
        return None
    return {"kind": "number", "path": [r, c], "actual": literal}


def feedback(version, result, mode):
    """Project diagnostics only for confirmed public rows of this exact version."""
    if mode not in {"run", "submit"} or type(result) is not dict:
        raise ValueError("Invalid numerical result.")
    cases = [c for c in version.data["tests"] if mode == "submit" or c["public"]]
    passed, total, verdict = result["passed"], result["total"], result["verdict"]
    if (
        type(passed) is not int
        or type(total) is not int
        or not 0 <= passed <= total == len(cases)
        or verdict not in LABELS
        or verdict == "internal_error"
        or (verdict == "accepted") != (passed == total)
        or type(result.get("elapsed_ms")) is not int
        or result["elapsed_ms"] < 0
    ):
        raise ValueError("Invalid numerical verdict.")
    rows = result["public_cases"]
    shown = [(i, c) for i, c in enumerate(cases[: passed + 1]) if c["public"]]
    if not isinstance(rows, list) or len(rows) != len(shown):
        raise ValueError("Public numerical cases differ from this version.")
    visible = []
    for row, (i, case) in zip(rows, shown, strict=True):
        outcome = "accepted" if i < passed else verdict
        if (
            not isinstance(row, dict)
            or row.get("name") != case["name"]
            or row.get("verdict") != outcome
        ):
            raise ValueError("Invalid public numerical case.")
        item = {"name": case["name"], "verdict": outcome, "label": LABELS[outcome]}
        if outcome in {"accepted", "wrong_answer"}:
            diag = row["numerical"]
            if not isinstance(diag, dict):
                raise ValueError("Invalid numerical diagnostic.")
            expected = [len(case["expected"]), len(case["expected"][0])]
            returned = diag["returned_shape"]
            error = diag["max_abs_error"]
            if (
                diag["expected_shape"] != expected
                or returned is not None
                and (
                    type(returned) is not list
                    or len(returned) > 32
                    or any(type(x) is not int or not 0 <= x <= 32768 for x in returned)
                )
                or error is not None
                and (not number(error) or error < 0 or returned != expected)
                or outcome == "accepted"
                and (returned != expected or error is None)
            ):
                raise ValueError("Invalid public numerical error or shape.")
            item["numerical"] = {
                "expected_shape": expected,
                "returned_shape": returned,
                "max_abs_error": error,
            }
            if outcome == "wrong_answer" and error is not None and "difference" in row:
                difference = _cell_difference(
                    row["difference"], case["expected"], version.data["comparison"], error
                )
                if difference is not None:
                    item["difference"] = difference
        visible.append(item)
    return {
        "verdict": verdict,
        "label": LABELS[verdict],
        "passed": passed,
        "total": total,
        "elapsed_ms": result["elapsed_ms"],
        "public_cases": visible,
    }
