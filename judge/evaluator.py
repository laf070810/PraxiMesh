import math

from judge.agent import python_agent_tools_v1
from judge.ml import python_ml_linear_v1
from judge.numpy_arrays import public_diagnostic
from judge.numpy_wasi import EVALUATOR as NUMPY_EVALUATOR
from judge.object_api import python_object_api_v1
from judge.results import LABELS, matches
from judge.scientific import python_weighted_fit_v1

VALUE_TYPES = {
    type(None): "null",
    bool: "boolean",
    int: "integer",
    float: "float",
    str: "string",
    list: "array",
    dict: "object",
}
MAX_NUMBER_CHARS = 64
MAX_FIELD_CHARS = 128


def public_difference(actual, expected, comparison):
    """Explain one failed comparison without copying arbitrary guest text or keys."""
    path = []
    while len(path) <= 32:
        left, right = type(actual), type(expected)
        if left not in VALUE_TYPES or right not in VALUE_TYPES:
            break
        if left != right and not (
            comparison["kind"] == "numeric" and left in (int, float) and right in (int, float)
        ):
            return {"kind": "type", "path": path, "actual": VALUE_TYPES[left]}
        if left in (int, float):
            if left is float and not math.isfinite(actual):
                break
            if left is int and abs(actual) >= 10**MAX_NUMBER_CHARS:
                break
            # Keep 1 and 1.0 distinct across a database JSON round trip.
            literal = repr(actual)
            if len(literal) > MAX_NUMBER_CHARS:
                break
            return {"kind": "number", "path": path, "actual": literal}
        if left is bool:
            return {"kind": "boolean", "path": path, "actual": actual}
        if left is type(None):
            break
        if left is dict:
            missing = min(expected.keys() - actual.keys(), default=None)
            if missing is not None:
                if len(missing) > MAX_FIELD_CHARS or len(path) == 32:
                    break
                return {"kind": "missing", "path": [*path, missing]}
        if len(actual) != len(expected):
            return {"kind": "length", "path": path, "actual": len(actual)}
        if left is str:
            for index, (a, b) in enumerate(zip(actual, expected, strict=True)):
                if a != b:
                    return {"kind": "character", "path": path, "index": index}
            break
        # Only descend through known public keys. Sorting survives JSONB key reordering.
        keys = range(len(expected)) if left is list else sorted(expected)
        for key in keys:
            if left is dict and len(key) > MAX_FIELD_CHARS:
                return None
            if not matches(actual[key], expected[key], comparison, len(path) + 1):
                path.append(key)
                actual, expected = actual[key], expected[key]
                break
        else:
            break
    return None


def python_function_v1(version, source, mode, sandbox, on_case):
    return function_v1(version, source, mode, sandbox.execute, on_case)


def numpy_function_v1(version, source, mode, sandbox, on_case):
    return function_v1(
        version, source, mode, sandbox.execute_numpy, on_case, diagnostic=public_diagnostic
    )


def javascript_function_v1(version, source, mode, sandbox, on_case):
    return function_v1(version, source, mode, sandbox.execute_javascript, on_case)


def python_stdio_v1(version, source, mode, sandbox, on_case):
    if version.get("output_format") != "json":
        raise ValueError("Unsupported program output format")
    return function_v1(version, source, mode, sandbox.execute_program, on_case, program=True)


def function_v1(version, source, mode, execute, on_case, program=False, *, diagnostic=None):
    cases = [case for case in version["tests"] if mode == "submit" or case["public"]]
    passed = 0
    elapsed = 0
    feedback = []
    verdict = "accepted"
    for case in cases:
        on_case()
        result = (
            execute(source, case["stdin"])
            if program
            else execute(source, version["function"], case["args"])
        )
        elapsed += result.elapsed_ms
        outcome = result.verdict
        if outcome == "ok":
            outcome = (
                "accepted"
                if matches(result.value, case["expected"], version["comparison"])
                else "wrong_answer"
            )
        if case["public"]:
            row = {"name": case["name"], "verdict": outcome, "label": LABELS[outcome]}
            if diagnostic is not None and result.verdict == "ok":
                row["numerical"] = diagnostic(result.value, case["expected"])
            elif outcome == "wrong_answer" and result.verdict == "ok":
                difference = public_difference(
                    result.value, case["expected"], version["comparison"]
                )
                if difference is not None:
                    row["difference"] = difference
            feedback.append(row)
        if outcome != "accepted":
            verdict = outcome
            break
        passed += 1
    # Never return hidden labels, inputs, outputs, stderr, or exception text.
    return {
        "verdict": verdict,
        "label": LABELS[verdict],
        "passed": passed,
        "total": len(cases),
        "elapsed_ms": elapsed,
        "public_cases": feedback,
    }


# Reviewed server implementations only; content never chooses an import path.
EVALUATORS = {
    NUMPY_EVALUATOR: numpy_function_v1,
    "python-agent-tools-v1": python_agent_tools_v1,
    "python-function-v1": python_function_v1,
    "python-object-api-v1": python_object_api_v1,
    "javascript-function-v1": javascript_function_v1,
    "python-stdio-v1": python_stdio_v1,
    "python-ml-linear-v1": python_ml_linear_v1,
    "python-weighted-fit-v1": python_weighted_fit_v1,
}


def evaluate(version, source, mode, sandbox, on_case=lambda: None):
    evaluator = EVALUATORS.get(version["evaluator"])
    if evaluator is None:
        raise ValueError("Unsupported evaluator")
    if mode not in {"run", "submit"}:
        raise ValueError("Unsupported evaluation mode")
    return evaluator(version, source, mode, sandbox, on_case)
