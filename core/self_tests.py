"""Construct the editor's private test and display only the case that was run."""

from types import SimpleNamespace

from django.utils.translation import gettext

from core.content import add_examples
from core.resources import reservation_units
from judge.custom_cases import FIELDS, example_text, prepare
from localization.presentation import localized_public_cases


def submitted_case(fields):
    return fields.get("custom_case", "").replace("\r\n", "\n").replace("\r", "\n")


def editor_case(request, version, submission, examples):
    if not request.user.is_authenticated or version.data["evaluator"] not in FIELDS:
        return None
    posted = request.POST.get("mode") == "custom"
    previous = submission is not None and submission.mode == "custom"
    choices = [
        {"text": example_text(version.data, number), "name": example["name"]}
        for number, example in enumerate(examples, 1)
    ]
    initial = choices[0]["text"]
    text = (
        submitted_case(request.POST) if posted else submission.custom_case if previous else initial
    )
    return {
        "choices": choices,
        "arguments": "args" in FIELDS[version.data["evaluator"]],
        "text": text,
        "open": posted or previous,
        "units": reservation_units(version, "custom"),
        "rejected": posted,
    }


def result_cases(job, result, problem):
    if job.mode != "custom":
        return localized_public_cases(job.version, result, problem)
    if not result.get("custom_cases"):
        return []
    # The owner projection has already validated the exact task and payload.
    data = prepare(job.version.data, job.custom_case)
    sample = add_examples(dict(problem), data)
    sample["examples"] = [{**sample["examples"][0], "name": gettext("我的用例")}]
    version = SimpleNamespace(data=data)
    return localized_public_cases(version, {"public_cases": result["custom_cases"]}, sample)
