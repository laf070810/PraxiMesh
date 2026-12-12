"""Explicit, reviewed backend selection. Failure never selects another backend."""

import re

from django.conf import settings

from judge.sandbox import DockerSandbox, SandboxUnavailable


def configured_sandbox():
    if settings.JUDGE_BACKEND == "gvisor":
        return DockerSandbox(settings.JUDGE_IMAGE)
    if settings.JUDGE_BACKEND == "wasi":
        from judge.wasi import WasiSandbox

        return WasiSandbox(settings.JUDGE_WASI_BUNDLE, settings.JUDGE_WASI_SHA256)
    raise SandboxUnavailable("Unknown judge backend; no fallback is permitted.")


def configured_runtime_description():
    if settings.JUDGE_BACKEND == "wasi":
        return (
            "Python 3.14.9 基础标准库 / JavaScript QuickJS 2026-06-04 同步 JSON 函数；"
            "WASI 不支持网络、文件写入、进程、线程和第三方扩展。"
            "每用例 128 MiB 线性内存、15 秒总等待、32 KiB 输出；运算量超限也会终止。"
        )
    return "Python 3.11.15 标准库；每用例 128 MiB 内存、2 秒 CPU、8 秒总等待、32 KiB 输出。"


def result_environment_label(environment, fingerprint=None):
    if not isinstance(environment, dict):
        return ""
    if environment.get("backend") in ("gvisor-gpu", "gvisor-gpu-container"):
        from core.gpu_evidence import environment_profile

        try:
            profile = environment_profile(environment, fingerprint)
        except (ValueError, TypeError, KeyError, OverflowError):
            return ""
        target = environment["target"]
        return f"CUDA / {target['model']} / {target['driver']} / {profile['id']} / sha256:{fingerprint}"
    numpy = environment.get("evaluator") == "python-numpy-function-v1"
    policy = environment.get("policy")
    if not numpy and policy not in ("wasi-functions-v2", "wasi-python-function-v1"):
        image = environment.get("image")
        return image if isinstance(image, str) else ""

    bundle = environment.get("bundle")
    if not isinstance(bundle, str) or not re.fullmatch(r"[0-9a-f]{64}", bundle):
        return ""
    # An older record can identify its bundle without recording interpreter versions.
    # Never fill these in from the currently installed worker.
    if numpy:
        from judge.numpy_wasi import PROFILE

        if environment.get("numpy") != PROFILE:
            return ""
        runtimes = [("CPython", PROFILE["python"]), ("NumPy", PROFILE["numpy"])]
    else:
        runtimes = [("CPython", environment.get("python"))]
        if policy == "wasi-functions-v2":
            runtimes.append(("QuickJS", environment.get("quickjs")))
    parts = [f"{name} {v}" for name, v in runtimes if isinstance(v, str) and v.strip()]
    parts.append("WASI")
    runtime = environment.get("wasmtime")
    engine = f"Wasmtime {runtime} · " if isinstance(runtime, str) and runtime.strip() else ""
    return f"{' / '.join(parts)} · {engine}sha256:{bundle}"
