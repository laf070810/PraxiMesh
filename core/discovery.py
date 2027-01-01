"""Public discovery metadata derived from reviewed evaluation contracts."""

from django.conf import settings
from django.utils.translation import gettext_lazy as _

from core import queue
from core.resources import reservation_units
from judge.gpu_contract import EVALUATOR as CUDA_EVALUATOR
from judge.numpy_wasi import EVALUATOR as NUMPY_EVALUATOR

PRACTICE_PAGE_SIZE = 12

KNOWLEDGE_KINDS = {
    "domain": _("领域"),
    "topic": _("主题"),
    "concept": _("知识点"),
    "tutorial": _("教程"),
    "path": _("学习路径"),
}

EVALUATORS = {
    "python-function-v1": _("Python 函数"),
    "python-numpy-function-v1": _("NumPy 矩阵函数"),
    "python-object-api-v1": _("Python 库/API"),
    "javascript-function-v1": _("JavaScript 函数"),
    "python-stdio-v1": _("Python 完整程序"),
    "python-ml-linear-v1": _("ML 训练"),
    "python-weighted-fit-v1": _("科学计算与拟合"),
    "python-agent-tools-v1": _("受控工具 Agent"),
    "cuda-kernel-v1": _("CUDA 设备内核"),
}
RUNTIMES = {
    "python-wasi": "Python 3.14.9 / WASI",
    "numpy-wasi": "NumPy 2.5.4 / WASI",
    "javascript-wasi": "JavaScript / QuickJS / WASI",
    "python-gvisor": "Python 3.11.15 / gVisor",
    "cuda-gvisor": "CUDA / NVRTC / gVisor",
}
LIBRARIES = {
    "python-stdlib": _("Python 基础标准库"),
    "numpy": "NumPy",
    "javascript-builtins": _("JavaScript 内置对象"),
    "cuda-device": _("CUDA 设备内置函数"),
}


def evaluation_status(versions):
    """Sample each service once for this catalogue request, before pagination."""
    evaluators = {version.data["evaluator"] for version in versions}
    return {
        "cpu_ready": bool(evaluators - {CUDA_EVALUATOR}) and queue.available(),
        "numpy_supported": NUMPY_EVALUATOR in evaluators
        and queue.worker_available(numpy_required=True),
        "gpu_supported": CUDA_EVALUATOR in evaluators and queue.gpu_available(),
    }


def metadata(version, *, cpu_ready, gpu_supported, numpy_supported):
    evaluator = version.data["evaluator"]
    compatible = queue.supports(version)
    if evaluator == CUDA_EVALUATOR:
        return {
            "evaluator_label": EVALUATORS[evaluator],
            "runtime": "cuda-gvisor",
            "runtime_label": RUNTIMES["cuda-gvisor"],
            "library": "cuda-device",
            "library_label": LIBRARIES["cuda-device"],
            "supported": gpu_supported,
            "ready": compatible and gpu_supported,
            "resource_kind": "gpu",
            "formal_units": reservation_units(version, "submit"),
        }
    python = version.data["language"] == "python"
    runtime = "python-wasi" if python else "javascript-wasi"
    if compatible and settings.JUDGE_BACKEND == "gvisor":
        runtime = "python-gvisor"
    library = "python-stdlib" if python else "javascript-builtins"
    if evaluator == NUMPY_EVALUATOR:
        runtime, library = "numpy-wasi", "numpy"
    supported = compatible and (evaluator != NUMPY_EVALUATOR or numpy_supported)
    return {
        "evaluator_label": EVALUATORS.get(evaluator, evaluator),
        "runtime": runtime,
        "runtime_label": RUNTIMES[runtime],
        "library": library,
        "library_label": LIBRARIES[library],
        "supported": supported,
        "ready": supported and cpu_ready,
        "resource_kind": "cpu",
        "formal_units": reservation_units(version, "submit"),
    }


def choices(cards, field, labels):
    return [(value, labels.get(value, value)) for value in sorted({p[field] for p in cards})]


def filter_resources(cards, parameters):
    for field in ("runtime", "library"):
        value = parameters.get(field, "")
        if value:
            cards = [card for card in cards if card[field] == value]
    for field in ("supported", "ready"):
        value = parameters.get(field, "")
        if value:
            if value not in {"1", "0"}:
                return []
            cards = [card for card in cards if card[field] == (value == "1")]
    for parameter, kind in (("max_units", "cpu"), ("max_gpu_seconds", "gpu")):
        maximum = parameters.get(parameter, "")
        if maximum:
            if not maximum.isascii() or not maximum.isdecimal() or len(maximum) > 6:
                return []
            cards = [
                card
                for card in cards
                if card["resource_kind"] == kind and card["formal_units"] <= int(maximum)
            ]
    return cards
