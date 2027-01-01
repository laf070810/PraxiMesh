"""A short terminal view of freshly evaluated WASI examples, without a server or Django."""

import json

from judge.evaluator import VALUE_TYPES
from judge.results import LABELS

ENGLISH = {
    "accepted": "Accepted",
    "wrong_answer": "Wrong answer",
    "syntax_error": "Syntax error",
    "runtime_error": "Runtime error",
    "time_limit": "Time limit exceeded",
    "memory_limit": "Memory limit exceeded",
    "output_limit": "Output limit exceeded",
    "internal_error": "Judge unavailable",
}
TYPES = {
    "null": "空值",
    "boolean": "布尔值",
    "integer": "整数",
    "float": "浮点数",
    "string": "字符串",
    "array": "数组",
    "object": "对象",
}


def _quoted(text):
    # Exercise files can contain newlines, terminal escapes and bidi controls.
    return repr(text[:120]) + ("…" if len(text) > 120 else "")


def _difference(example, detail, zh):
    kind = detail["kind"]
    if kind == "operation":
        step = detail["index"] + 1
        return f"第 {step} 次操作的结果有误" if zh else f"Mismatch at operation {step}"
    path = detail["path"]
    where = "".join(f"[{_quoted(k) if isinstance(k, str) else k}]" for k in path)
    if kind == "missing":
        return f"缺少字段 {where}" if zh else f"Missing field {where}"
    if kind == "character":
        position = detail["index"] + 1
        text = (
            f"第 {position} 个字符不同"
            if zh
            else f"First different character at position {position}"
        )
        return f"{where}  {text}".strip()

    # These paths come from the controller, in the same invocation as the input.
    expected = example["expected"]
    for key in path:
        expected = expected[key]
    actual = detail["actual"]
    if kind == "type":
        expected = VALUE_TYPES[type(expected)]
        if zh:
            expected, actual = TYPES[expected], TYPES[actual]
        where += " 类型" if zh else " Type"
    elif kind == "length":
        expected = len(expected)
        where += " 长度" if zh else " Length"
    elif kind == "boolean":
        expected, actual = json.dumps(expected), json.dumps(actual)
    if zh:
        return f"{where}  预期 {expected}  实际 {actual}".strip()
    return f"{where}  Expected {expected}  Returned {actual}".strip()


def _shape(dims, zh):
    if dims is None:
        return "各行长度不一" if zh else "ragged array"
    if not dims:
        return "标量" if zh else "scalar"
    return " × ".join(map(str, dims))


def _numerical(info, zh):
    target = _shape(info["expected_shape"], zh)
    actual = _shape(info["returned_shape"], zh)
    if info["expected_shape"] != info["returned_shape"]:
        if zh:
            return f"形状  预期 {target}  实际 {actual}"
        return f"Shape  Expected {target}  Returned {actual}"
    error = info["max_abs_error"]
    if error is None:
        return "请检查是否每一项都是有限的数" if zh else "Check that every entry is a finite number"
    if zh:
        return f"形状 {target}  最大绝对误差 {error}"
    return f"Shape {target}  Maximum absolute error {error}"


AGENT_FEEDBACK = {
    "turn_budget": ("达到交互轮数上限", "Turn limit reached"),
    "invalid_action": (
        "检查动作中的 tool、args 和 state",
        "Check tool, args and state in the action",
    ),
    "invalid_state": ("检查 state 的格式和大小", "Check the format and size of state"),
    "unauthorized_tool": ("使用了本题未提供的工具", "This exercise does not offer that tool"),
    "tool_budget": ("工具调用成本超出额度", "Tool cost budget exceeded"),
    "invalid_arguments": ("工具参数不符合要求", "Invalid tool arguments"),
    "unauthorized_record": ("只能读取工具列出的记录", "Read only records returned by list_records"),
    "incomplete_observation": (
        "提交前先列出记录并逐条读取",
        "List and read all records before submitting",
    ),
    "incorrect_report": (
        "核对已批准记录的数量和金额之和",
        "Check the count and total for approved records",
    ),
}


def _specialist(row, zh):
    """Show the controller's checks without printing a model or a tool conversation."""
    if "thresholds" in row:
        limit = "上限" if zh else "limit"
        for metric in ("mse", "mae"):
            value, maximum = row["metrics"][metric], row["thresholds"][metric]
            if value > maximum:
                yield f"{metric.upper()} {value}  {limit} {maximum}"
    if "checks" in row:
        checks = {
            "parameters": "参数" if zh else "parameters",
            "covariance": "协方差" if zh else "covariance",
            "stationarity": "驻点" if zh else "stationarity",
        }
        failed = [label for name, label in checks.items() if not row["checks"][name]]
        if failed:
            yield (
                ("未通过的检查  " + "、".join(failed))
                if zh
                else "Failed checks  " + ", ".join(failed)
            )
    reason = row.get("reason")
    if reason in AGENT_FEEDBACK:
        yield AGENT_FEEDBACK[reason][0 if zh else 1]


def explain(attempts, language, *, custom):
    """Render the first failed case of each exercise before any batch aggregation."""
    zh = language == "zh-hans"
    labels = LABELS if zh else ENGLISH
    if zh:
        scope = "自定义用例" if custom else "公开样例"
        lines = [f"本地自测 · {scope} · 不计入正式成绩"]
    else:
        scope = "Custom cases" if custom else "Public examples"
        lines = [f"Local practice · {scope} · No change to server progress"]
    for package, result in attempts:
        slug = package["problem"]["id"]
        passed = f"{result['passed']}/{result['total']}"
        label = labels[result["verdict"]]
        if zh:
            counts = f"通过 {passed} 个用例"
            summary = counts if result["verdict"] == "accepted" else f"{label}  {counts}"
        else:
            summary = f"{label}  {passed} cases passed"
        lines.append(f"{slug}  {summary}")
        for index, row in enumerate(result["public_cases"]):
            if row["verdict"] == "accepted":
                continue
            name = _quoted(row["name"])
            case = f"第 {index + 1} 个用例" if zh else f"Case {index + 1}"
            lines.append(f"  {case}  {name}")
            if "difference" in row:
                example = package["public_tests"][index]
                lines.append("  " + _difference(example, row["difference"], zh))
            if "numerical" in row:
                lines.append("  " + _numerical(row["numerical"], zh))
            lines.extend("  " + line for line in _specialist(row, zh))
            break
    if len(attempts) > 1:
        complete = sum(r["verdict"] == "accepted" for _, r in attempts)
        count = f"{complete}/{len(attempts)}"
        lines.append(f"通过的练习 {count}" if zh else f"Exercises passed {count}")
    return "\n".join(lines)
