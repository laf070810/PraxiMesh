"""Pinned portable artifacts and guest ABI for the NumPy WASI function evaluator."""

from judge.wasi_policy import engine_config

EVALUATOR = "python-numpy-function-v1"
PYTHON = "3.15.2"
NUMPY = "2.5.4"
UPSTREAM = "0.1.6"
WHEEL_URL = (
    "https://files.pythonhosted.org/packages/d4/b6/3580a90d1ffd7c1a7152b70ce161aa3b9d34ab5b51151d2a3084f759c371/"
    "wasi_python-0.1.6-py3-none-any.whl"
)
WHEEL_SHA256 = "4f96d2f9b79412daaac8637fdb88739c1399f649911855f20130de98a1253073"
PORTABLE = {
    "numpy/python.wasm": (
        "wasi_python/artifacts/python.wasm",
        109562123,
        "ca6a8eb07d9754b2a10b3a56093cfdde9f2c3e83463138a9faa94183eac762cf",
    ),
    "numpy/lib/python315.zip": (
        "wasi_python/artifacts/python-stdlib.zip",
        73389030,
        "118609fa6df71edea64f392766b53e46f2ffa2bda1e1452e057e6930a4db4276",
    ),
    "numpy/MANIFEST": (
        "wasi_python/artifacts/MANIFEST",
        59894,
        "f674fe7cee26889ed95c0bddc56358e00803e8a3f48b12399e6205256f9dc7c1",
    ),
    "numpy/LICENSES.txt": (
        "wasi_python-0.1.6.dist-info/licenses/LICENSE",
        2767307,
        "d4ec07b1fc5930112ebd176f4eb256ab29dac66ae03e7b8b2db912249927a28c",
    ),
}
CACHE = "numpy/python.cwasm"
CACHE_LIMIT = 480 * 1024**2
PROFILE = {"python": PYTHON, "numpy": NUMPY, "upstream": UPSTREAM, "wheel_sha256": WHEEL_SHA256}


def numpy_engine_config():
    config = engine_config()
    config.wasm_exceptions = True
    # Virtual address reservation for this reactor. The actual Store still caps
    # learner linear memory at the common 128 MiB.
    config.memory_reservation = 256 * 1024**2
    return config


# This text runs only inside the fixed WASI reactor. The host compares the
# returned value with its own expectations. Each case starts a fresh interpreter.
GUEST = """
import contextlib, json, sys
import numpy as np
r = json.load(sys.stdin)
try:
    code = compile(r["source"], "solution.py", "exec")
except SyntaxError:
    sys.exit(3)
try:
    namespace = {"__name__": "solution"}
    with contextlib.redirect_stdout(sys.stderr):
        exec(code, namespace)
        arrays = [np.asarray(a, dtype=np.float64) for a in r["args"]]
        v = namespace[r["function"]](*arrays)
        if isinstance(v, np.ndarray):
            v = v.tolist()
        elif isinstance(v, np.generic):
            v = v.item()
        result = json.dumps({"value":v}, allow_nan=False)
    sys.stdout.write(result)
except MemoryError:
    sys.exit(4)
except BaseException:
    sys.exit(2)
"""


def configure_reactor(wasmtime, wasi, linker, bundle):
    wasi.argv = ["/usr/local/bin/python.wasm", "-I", "-B", "-c", GUEST]
    wasi.preopen_dir(str(bundle / "numpy/lib"), "/usr/local/lib", fs_mutable=False)
    # The guest cannot call tools or transfer host data through this ABI.
    signature = wasmtime.FuncType([wasmtime.ValType.i32()] * 4, [wasmtime.ValType.i32()])
    linker.define_func("host", "call", signature, lambda *_: -1)
