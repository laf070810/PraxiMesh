"""A single learner-provided example for a versioned CPU exercise.

Only the exercise supplies the evaluator, interface, limits and comparison.
The public-only evaluator protocol selects cases, not who can view them.
"""

import json
import math

from judge import agent, javascript, ml, numpy_arrays, numpy_wasi, object_api, scientific, stdio
from judge.evaluator import evaluate
from judge.wasi_policy import INPUT

MAX_BYTES = 16384
FIELDS = {
    "python-function-v1": ("args", "expected"),
    "javascript-function-v1": ("args", "expected"),
    numpy_wasi.EVALUATOR: ("args", "expected"),
    "python-stdio-v1": ("stdin", "expected"),
    object_api.CONTRACT: ("operations", "expected"),
    ml.EVALUATOR: ("train", "holdout"),
    scientific.EVALUATOR: ("observations",),
    agent.EVALUATOR: ("environment",),
}
SPECIALISTS = {ml.EVALUATOR: ml, scientific.EVALUATOR: scientific, agent.EVALUATOR: agent}


class InvalidCase(ValueError):
    """No untrusted input in the exception message."""


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise InvalidCase("duplicate")
    return obj


def _check(value, depth=0):
    if depth > 33:
        raise InvalidCase("depth")
    if isinstance(value, str):
        if "\0" in value:
            raise InvalidCase("text")
        value.encode("utf-8")
    elif type(value) in (int, float):
        if not math.isfinite(value):
            raise InvalidCase("number")
    elif type(value) is dict:
        for key, child in value.items():
            _check(key, depth)
            _check(child, depth + 1)
    elif type(value) is list:
        for child in value:
            _check(child, depth + 1)


def public_example(data, number):
    examples = [case for case in data["tests"] if case["public"] is True]
    if type(number) is not int or not 1 <= number <= len(examples):
        raise InvalidCase("limits")
    return examples[number - 1]


def example_text(data, number=1):
    """Only editable fields, copied from one reviewed public example."""
    example = public_example(data, number)
    values = {key: example[key] for key in FIELDS[data["evaluator"]]}
    if data["evaluator"] == ml.EVALUATOR:
        values = {"limits_from": number, **values}
    text = json.dumps(values, ensure_ascii=False, indent=2)
    if len(text.encode()) > MAX_BYTES:
        text = json.dumps(values, ensure_ascii=False, separators=(",", ":"))
    return text if len(text.encode()) <= MAX_BYTES else ""


def prepare(data, text, *, source=""):
    """Revalidate at admission, execution and read time against the original version."""
    try:
        if type(text) is not str or not text.strip():
            raise InvalidCase("empty")
        if len(text.encode()) > MAX_BYTES:
            raise InvalidCase("size")
        row = json.loads(text, object_pairs_hook=_unique)
        _check(row)
        evaluator = data["evaluator"]
        if evaluator not in FIELDS or type(row) is not dict:
            raise InvalidCase("fields")
        if evaluator == ml.EVALUATOR:
            limits = public_example(data, row.pop("limits_from", None))["thresholds"]
        if set(row) != set(FIELDS[evaluator]):
            raise InvalidCase("fields")
        if evaluator == ml.EVALUATOR:
            row["thresholds"] = limits
        problem = _payload(data, evaluator, {**row, "name": "custom", "public": True})
        # The JS bridge uses ASCII escapes even for supplementary characters.
        if evaluator == "javascript-function-v1":
            request = {"source": source, "function": data["function"], "args": row["args"]}
            if len(json.dumps(request, ensure_ascii=True).encode()) > INPUT:
                raise InvalidCase("wire")
        return problem
    except InvalidCase:
        raise
    except json.JSONDecodeError as error:
        raise InvalidCase("json", error.lineno, error.colno) from None
    except (
        TypeError,
        ValueError,
        OverflowError,
        KeyError,
        IndexError,
        StopIteration,
        RecursionError,
    ):
        raise InvalidCase("contract") from None


def _payload(data, evaluator, case):
    if evaluator in SPECIALISTS:
        module = SPECIALISTS[evaluator]
        fields = agent.PUBLIC_KEYS if module is agent else module.PUBLIC_FIELDS
        if module in (scientific, ml):
            case["dataset"] = {"id": "custom", "revision": 1, "seed": 0}
            case["dataset"]["digest"] = module.dataset_digest(case)
        problem = {key: data[key] for key in fields - {"tests"}}
        problem["tests"] = [case]
        module.validate_public_problem(problem)
        return problem

    problem = {key: data[key] for key in ("language", "evaluator", "comparison")}
    problem["tests"] = [case]
    if evaluator == object_api.CONTRACT:
        problem["interface"] = data["interface"]
        object_api.validate_problem(problem, public_only=True)
    elif evaluator == "python-stdio-v1":
        problem["output_format"] = data["output_format"]
        stdio.validate_request("", case["stdin"])
    else:
        problem["function"] = data["function"]
        args = case["args"]
        if type(args) is not list:
            raise InvalidCase("args")
        if evaluator == "javascript-function-v1":
            javascript.validate_request("", data["function"], args)
            javascript.validate_json(case["expected"])
        elif evaluator == numpy_wasi.EVALUATOR:
            numpy_arrays.validate_cases(problem)
    return problem


def run(problem, source, sandbox, heartbeat):
    evaluator = problem["evaluator"]
    if evaluator in SPECIALISTS:
        return SPECIALISTS[evaluator].evaluate_public(problem, source, sandbox, heartbeat)
    if evaluator == object_api.CONTRACT:
        return object_api.evaluate_public(problem, source, sandbox, heartbeat)
    if evaluator not in FIELDS:
        raise InvalidCase("unsupported")
    return evaluate(problem, source, "run", sandbox, heartbeat)
