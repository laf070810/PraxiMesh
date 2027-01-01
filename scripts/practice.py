"""Download exercises, test in WASI/GPU isolation, compile CUDA, and submit.

Network commands use only the Python standard library. Local tests additionally
require this checkout's locked judge dependencies and a verified WASI bundle;
CUDA compilation uses an explicitly configured device-free runsc compiler image;
GPU examples require separately prepared original state and matching images.
No downloaded or submitted program is executed by the host interpreter.
"""

import argparse
import json
import math
import os
import re
import ssl
import stat
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

MAX_RESPONSE = 512000
# Bound the in-memory input to one Practice page, without importing Django.
MAX_EXERCISES = 12
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,79}")
TOKEN = re.compile(r"pm_[0-9a-f]{32}\.[A-Za-z0-9_-]{43}")
LANGUAGES = {
    "python": "solution.py",
    "javascript": "solution.js",
    "cuda": "solution.cu",
}
CONTRACTS = {
    "python-function-v1": "python",
    "python-numpy-function-v1": "python",
    "python-object-api-v1": "python",
    "javascript-function-v1": "javascript",
    "python-stdio-v1": "python",
    "python-ml-linear-v1": "python",
    "python-weighted-fit-v1": "python",
    "python-agent-tools-v1": "python",
    "cuda-kernel-v1": "cuda",
}
ROOT = Path(__file__).resolve().parent.parent
SPECIALISTS = {"python-agent-tools-v1", "python-ml-linear-v1", "python-weighted-fit-v1"}


def specialist_module(evaluator):
    sys.path.insert(0, str(ROOT))
    from judge import agent, ml, scientific

    return {
        "python-agent-tools-v1": agent,
        "python-ml-linear-v1": ml,
        "python-weighted-fit-v1": scientific,
    }[evaluator]


def specialist_payload(package):
    problem = package["problem"]
    module = specialist_module(problem["evaluator"])
    keys = (
        module.PUBLIC_KEYS
        if problem["evaluator"] == "python-agent-tools-v1"
        else module.PUBLIC_FIELDS
    )
    payload = {key: problem[key] for key in keys - {"tests"}}
    payload["tests"] = [{**case, "public": True} for case in package["public_tests"]]
    # Do not silently replace an untrusted visibility field with True.
    if any("public" in case for case in package["public_tests"]):
        raise ValueError("Public cases must not contain a visibility override")
    module.validate_public_problem(payload)
    return payload


class PracticeError(ValueError):
    """A safe error without credentials, source code or server response bodies."""


def api_payload(package):
    sys.path.insert(0, str(ROOT))
    from judge.object_api import validate_problem

    problem = package["problem"]
    if any(
        key in problem
        for key in ("function", "output_format", "assessment", "model_kind", "uncertainty_model")
    ):
        raise ValueError("Mixed object API contract")
    payload = {key: problem[key] for key in ("evaluator", "language", "interface", "comparison")}
    if any("public" in case for case in package["public_tests"]):
        raise ValueError("Public cases must not contain a visibility override")
    payload["tests"] = [{**case, "public": True} for case in package["public_tests"]]
    validate_problem(payload, public_only=True)
    return payload


def gpu_payload(package):
    """Validate public data only. This imports no GPU runtime or driver."""
    sys.path.insert(0, str(ROOT))
    from judge.gpu_contract import validate_problem

    problem = package["problem"]
    execution = {"evaluator", "language", "operation", "entrypoint", "comparison"}
    public_fields = {
        "id",
        "revision",
        "title",
        "summary",
        "statement",
        "constraints",
        "outcomes",
        "concepts",
        "difficulty",
        "starter",
        "hints",
        "changelog",
        "tags",
        "examples",
    }
    if set(problem) - (execution | public_fields):
        raise ValueError("Unexpected GPU package field")
    cases = package["public_tests"]
    if not isinstance(cases, list) or any(
        not isinstance(case, dict) or "public" in case for case in cases
    ):
        raise ValueError("Invalid GPU public cases")
    payload = {key: problem[key] for key in execution}
    payload["tests"] = [{**case, "public": True} for case in cases]
    validate_problem(payload, public_only=True)
    if "examples" in problem:
        validate_problem({**payload, "tests": problem["examples"]}, public_only=True)
        if problem["examples"] != payload["tests"]:
            raise ValueError("Inconsistent GPU examples")
    return payload


def validate_json_tree(value, *, max_depth=64, max_nodes=100000):
    """Bound untrusted documents before using them as a local exercise."""
    pending = [(value, 0)]
    nodes = 0
    while pending:
        item, depth = pending.pop()
        nodes += 1
        if depth > max_depth or nodes > max_nodes:
            raise ValueError("JSON structure limit")
        if isinstance(item, str):
            item.encode("utf-8")
        elif type(item) is float:
            if not math.isfinite(item):
                raise ValueError("Nonfinite number")
        elif isinstance(item, dict):
            for key, child in item.items():
                if not isinstance(key, str):
                    raise ValueError("Non-string key")
                pending.extend(((key, depth + 1), (child, depth + 1)))
        elif isinstance(item, list):
            pending.extend((child, depth + 1) for child in item)
        elif item is not None and type(item) not in (bool, int):
            raise ValueError("Unsupported JSON value")


def read_json(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate key")
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError("Nonfinite number")

    try:
        if len(raw.encode("utf-8") if isinstance(raw, str) else raw) > MAX_RESPONSE:
            raise ValueError("Too large")
        result = json.loads(raw, object_pairs_hook=unique, parse_constant=invalid_constant)
        validate_json_tree(result)
        return result
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise PracticeError("Invalid or oversized JSON document.") from None


def origin(server, allow_local_http=False):
    try:
        parts = urllib.parse.urlsplit(server)
        if (
            not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or parts.path not in ("", "/")
            or parts.query
            or parts.fragment
            or any(ord(character) <= 32 for character in server)
            or "\\" in server
        ):
            raise ValueError
        port = parts.port
        if port is not None and not 1 <= port <= 65535:
            raise ValueError
        local_http = (
            allow_local_http
            and parts.scheme == "http"
            and parts.hostname in ("127.0.0.1", "::1", "localhost")
        )
        if parts.scheme != "https" and not local_http:
            raise ValueError
        return urllib.parse.urlunsplit((parts.scheme, parts.netloc.lower(), "", "", ""))
    except ValueError:
        raise PracticeError(
            "Choose an HTTPS server origin without credentials or a path. "
            "--allow-local-http permits only an explicit loopback development server."
        ) from None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise PracticeError("Server redirect refused. Check the configured server origin.")


class Client:
    def __init__(self, server, *, allow_local_http=False, ca_file=None):
        self.origin = origin(server, allow_local_http)
        try:
            context = ssl.create_default_context(cafile=ca_file)
        except (OSError, ssl.SSLError):
            raise PracticeError("Cannot load the configured certificate authority.") from None
        # A workstation proxy must not silently become another credential recipient.
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            NoRedirect(),
            urllib.request.HTTPSHandler(context=context),
        )

    def request(self, path, *, payload=None, token=None, key=None):
        if not path.startswith("/api/v1/") or any(c in path for c in "?#\\\r\n"):
            raise PracticeError("Invalid API path.")
        headers = {"Accept": "application/json", "User-Agent": "PraxiMesh-Practice/1"}
        if token is not None:
            if not TOKEN.fullmatch(token):
                raise PracticeError("PRAXIMESH_API_TOKEN is missing or has an invalid format.")
            headers["Authorization"] = "Bearer " + token
        body = None
        if payload is not None:
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
            headers["Idempotency-Key"] = str(uuid.UUID(str(key)))
        request = urllib.request.Request(self.origin + path, data=body, headers=headers)
        try:
            with self.opener.open(request, timeout=30) as response:
                if response.status not in (200, 202):
                    raise PracticeError("Unexpected API response status.")
                if response.headers.get_content_type() != "application/json":
                    raise PracticeError("Server did not return JSON.")
                return read_json(response.read(MAX_RESPONSE + 1))
        except urllib.error.HTTPError as exc:
            status = exc.code
            exc.close()
            message = {
                401: "Token is invalid, expired or revoked.",
                403: "Token lacks the required permission.",
                404: "The requested problem or your submission is unavailable.",
                409: "Version or idempotency conflict. Check the downloaded version and request key.",
                429: "Rate or pending-submission limit reached. Retry later.",
                503: "Evaluation is currently unavailable. Your local files are preserved.",
            }.get(status, f"Server rejected the request (HTTP {status}).")
            raise PracticeError(message) from None
        except (urllib.error.URLError, OSError, TimeoutError):
            raise PracticeError(
                "Cannot reach the server securely. A submission may have arrived; "
                "retry with the same request key."
            ) from None


def validate_package(package):
    try:
        validate_json_tree(package)
        if not isinstance(package, dict) or set(package) != {
            "format",
            "version_id",
            "source_digest",
            "problem",
            "public_tests",
            "formal_result",
        }:
            raise ValueError
        problem = package["problem"]
        if (
            type(package["format"]) is not int
            or package["format"] != 1
            or type(package["version_id"]) is not int
            or package["version_id"] < 1
            or package["formal_result"] is not False
            or not re.fullmatch(r"[a-f0-9]{64}", package["source_digest"])
            or not isinstance(problem, dict)
            or not SLUG.fullmatch(problem["id"])
            or problem["language"] not in LANGUAGES
            or CONTRACTS.get(problem["evaluator"]) != problem["language"]
            or not isinstance(problem["starter"], str)
            or len(problem["starter"]) > 20000
            or "reference" in problem
            or "tests" in problem
        ):
            raise ValueError
        if problem["evaluator"] == "cuda-kernel-v1":
            gpu_payload(package)
            return package
        stdio = problem["evaluator"] == "python-stdio-v1"
        if problem["evaluator"] != "python-object-api-v1" and "interface" in problem:
            raise ValueError
        if stdio:
            if "function" in problem or problem.get("output_format") != "json":
                raise ValueError
        elif problem["evaluator"] == "python-object-api-v1":
            api_payload(package)
        elif "output_format" in problem or not re.fullmatch(
            r"[A-Za-z_][A-Za-z0-9_]{0,79}", problem["function"]
        ):
            raise ValueError
        comparison = problem["comparison"]
        if comparison["kind"] == "exact":
            if set(comparison) != {"kind", "relative", "absolute"} or any(
                type(comparison[key]) not in (int, float) or comparison[key] != 0
                for key in ("relative", "absolute")
            ):
                raise ValueError
        elif comparison["kind"] == "numeric":
            if set(comparison) != {"kind", "relative", "absolute"}:
                raise ValueError
            for key in ("relative", "absolute"):
                value = comparison[key]
                if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                    raise ValueError
        else:
            raise ValueError
        cases = package["public_tests"]
        if not isinstance(cases, list) or not 1 <= len(cases) <= 100:
            raise ValueError
        if problem["evaluator"] in SPECIALISTS:
            specialist_payload(package)
            return package
        if problem["evaluator"] == "python-object-api-v1":
            return package
        for case in cases:
            if (
                not isinstance(case, dict)
                or set(case) != {"name", "stdin" if stdio else "args", "expected"}
                or not isinstance(case["name"], str)
                or len(case["name"]) > 200
                or not isinstance(case["stdin"] if stdio else case["args"], str if stdio else list)
            ):
                raise ValueError
        if problem["evaluator"] == "python-numpy-function-v1":
            sys.path.insert(0, str(ROOT))
            from judge.numpy_arrays import validate_cases

            validate_cases({"comparison": comparison, "tests": cases})
        return package
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError, UnicodeError):
        raise PracticeError("Unsupported or invalid public exercise package.") from None


def download(client, slug, directory):
    if not SLUG.fullmatch(slug):
        raise PracticeError("Invalid problem ID.")
    package = validate_package(client.request(f"/api/v1/problems/{slug}/"))
    if package["problem"]["id"] != slug:
        raise PracticeError("Server returned a different problem.")
    directory = Path(directory)
    try:
        directory.mkdir(mode=0o700)
    except OSError:
        raise PracticeError(
            "Destination must be a new directory with an existing parent."
        ) from None
    filename = LANGUAGES[package["problem"]["language"]]
    files = {
        "exercise.json": json.dumps(
            {"server": client.origin, "package": package}, ensure_ascii=False, indent=2
        ),
        filename: package["problem"]["starter"],
    }
    try:
        descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for name, content in files.items():
                fd = os.open(
                    name,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                    0o600,
                    dir_fd=descriptor,
                )
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    stream.write(content)
        finally:
            os.close(descriptor)
    except OSError:
        raise PracticeError(
            "Could not write the new exercise directory; inspect it before retrying."
        ) from None
    return {
        "problem": slug,
        "version_id": package["version_id"],
        "solution": filename,
        "formal_result": False,
    }


def read_file(path, maximum):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError
            content = stream.read(maximum + 1)
            if len(content) > maximum:
                raise ValueError
            return content.decode("utf-8")
    except (OSError, ValueError, UnicodeError):
        raise PracticeError(
            "Exercise files must be bounded, regular UTF-8 files without symlinks."
        ) from None


def load_metadata(directory):
    document = read_json(read_file(Path(directory) / "exercise.json", MAX_RESPONSE))
    if not isinstance(document, dict) or set(document) != {"server", "package"}:
        raise PracticeError("Invalid exercise metadata.")
    return document["server"], validate_package(document["package"])


def load_exercise(directory):
    directory = Path(directory)
    server, package = load_metadata(directory)
    filename = LANGUAGES[package["problem"]["language"]]
    source = read_file(directory / filename, 80000)
    if package["problem"]["evaluator"] == "cuda-kernel-v1":
        from judge.gpu_contract import SOURCE_BYTES, valid_source

        if not valid_source(source):
            raise PracticeError(
                f"CUDA source must be UTF-8 text without NUL characters, at most {SOURCE_BYTES:,} bytes."
            )
    if not source.strip() or len(source) > 20000:
        raise PracticeError("Solution must contain between 1 and 20,000 characters.")
    return server, package, source


def custom_package(package, path):
    """Select a private case set for one local run, keeping the original contract."""
    try:
        rows = read_json(read_file(Path(path), MAX_RESPONSE))
    except PracticeError as exc:
        raise PracticeError(f"Cannot read --cases. {exc}") from None
    return select_cases(package, rows)


def select_cases(package, rows):
    if package["problem"]["evaluator"] == "cuda-kernel-v1":
        raise PracticeError("Custom cases require a CPU exercise supported by WASI.")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
        raise PracticeError("--cases requires a JSON array of 1 to 100 examples.")
    names = set()
    for index, row in enumerate(rows, 1):
        name = row.get("name") if isinstance(row, dict) else None
        if (
            not isinstance(name, str)
            or not name.strip()
            or not name.isprintable()
            or len(name) > 200
            or name in names
        ):
            raise PracticeError(
                f"Case {index} needs a unique, printable name of 1 to 200 characters."
            )
        names.add(name)
    try:
        selected = validate_package({**package, "public_tests": rows})
    except PracticeError:
        raise PracticeError(
            "Invalid --cases data. Follow package.public_tests in exercise.json "
            "without adding a public flag."
        ) from None

    problem = selected["problem"]
    evaluator = problem["evaluator"]
    if evaluator in SPECIALISTS or evaluator == "python-object-api-v1":
        # Their validators already check the full dataset or sequence of calls.
        return selected
    if evaluator == "javascript-function-v1":
        sys.path.insert(0, str(ROOT))
        from judge.javascript import validate_json, validate_request

    for index, row in enumerate(rows, 1):
        inputs = row["stdin" if evaluator == "python-stdio-v1" else "args"]
        expected = row["expected"]
        try:
            # Use the same input and answer budgets as the catalog importer.
            if (
                len(json.dumps(inputs, ensure_ascii=False).encode()) > 100000
                or len(json.dumps(expected).encode()) > 32000
            ):
                raise ValueError
            validate_json_tree(expected, max_depth=32, max_nodes=20000)
            if evaluator == "javascript-function-v1":
                validate_request("", problem["function"], inputs)
                validate_json(expected)
        except (ValueError, OverflowError, RecursionError):
            raise PracticeError(
                f"Case {index} exceeds the input, answer or number limits for this exercise."
            ) from None
    return selected


def copy_cases(directory, destination):
    """Make an editable template without reading the learner's source."""
    _, package = load_metadata(directory)
    rows = package["public_tests"]
    select_cases(package, rows)
    data = (json.dumps(rows, ensure_ascii=False, indent=2) + "\n").encode()
    if len(data) > MAX_RESPONSE:
        data = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()
    if len(data) > MAX_RESPONSE:
        raise PracticeError("Examples exceed the local case file size limit.")
    try:
        fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
    except FileExistsError:
        raise PracticeError("Case file already exists. Choose a new file.") from None
    except OSError:
        raise PracticeError("Cannot create the case file. Check the destination.") from None
    return {"version_id": package["version_id"], "examples": len(rows), "formal_result": False}


def prepare_examples(directory, cases):
    _, package, source = load_exercise(directory)
    if package["problem"]["evaluator"] == "cuda-kernel-v1":
        raise PracticeError(
            "CUDA public tests cannot run in WASI. Use test-gpu with an explicitly prepared "
            "local GPU, or submit --mode run against a server with verified GPU evaluation. "
            "The compile command checks CUDA compilation only, without a GPU."
        )
    if cases is not None:
        package = custom_package(package, cases)
    return package, source


def evaluate_examples(package, source, sandbox):
    from judge.evaluator import evaluate

    problem = package["problem"]
    evaluator = problem["evaluator"]
    if evaluator in SPECIALISTS:
        return specialist_module(evaluator).evaluate_public(
            specialist_payload(package), source, sandbox
        )
    if evaluator == "python-object-api-v1":
        from judge.object_api import evaluate_public

        return evaluate_public(api_payload(package), source, sandbox)
    return evaluate(
        {
            "evaluator": evaluator,
            **(
                {"output_format": problem["output_format"]}
                if evaluator == "python-stdio-v1"
                else {"function": problem["function"]}
            ),
            "comparison": problem["comparison"],
            "tests": [{**case, "public": True} for case in package["public_tests"]],
        },
        source,
        "run",
        sandbox,
    )


def local_test(directory, bundle, digest, *, cases=None):
    return local_tests([directory], bundle, digest, cases=cases)


def _run_examples(directories, bundle, digest, *, cases):
    """Read exactly the requested exercises before opening a verified WASI sandbox."""
    if not 1 <= len(directories) <= MAX_EXERCISES:
        raise PracticeError(f"Select between 1 and {MAX_EXERCISES} exercise directories.")
    multiple = len(directories) > 1
    if multiple and cases is not None:
        raise PracticeError("--cases applies to one exercise at a time.")

    prepared = []
    for index, directory in enumerate(directories, start=1):
        try:
            prepared.append(prepare_examples(directory, cases))
        except PracticeError as exc:
            if not multiple:
                raise
            raise PracticeError(f"Exercise {index}: {exc}") from None

    sys.path.insert(0, str(ROOT))
    from judge.evaluator import EVALUATORS
    from judge.sandbox import SandboxUnavailable
    from judge.wasi import WasiSandbox

    if any(package["problem"]["evaluator"] not in EVALUATORS for package, _ in prepared):
        raise PracticeError("This checkout does not support this exercise language.")
    try:
        sandbox = WasiSandbox(bundle, digest)
        environment = sandbox.preflight()
        results = [evaluate_examples(package, source, sandbox) for package, source in prepared]
    except SandboxUnavailable:
        raise PracticeError(
            "Verified local WASI execution is unavailable. Check bundle and dependencies."
        ) from None
    return environment, [
        (package, result) for (package, _), result in zip(prepared, results, strict=True)
    ]


def local_tests(directories, bundle, digest, *, cases=None):
    environment, attempts = _run_examples(directories, bundle, digest, cases=cases)
    report = {
        "scope": "Local public tests only; this does not change server progress or ranking.",
        "formal_result": False,
        "bundle": environment["bundle"],
        "policy_digest": environment["policy_digest"],
    }
    if len(attempts) == 1:
        package, result = attempts[0]
        if cases is not None:
            report["scope"] = "Local custom cases only. Server progress and ranking are unchanged."
            result["custom_cases"] = result.pop("public_cases")
        return {**report, "version_id": package["version_id"], "result": result}

    rows = []
    for package, result in attempts:
        row = {
            "id": package["problem"]["id"],
            "version_id": package["version_id"],
            "verdict": result["verdict"],
            "passed": result["passed"],
            "total": result["total"],
        }
        for case in result["public_cases"]:
            if case["verdict"] != "accepted":
                row["first_failure"] = case
                break
        rows.append(row)
    return {
        **report,
        "passed_exercises": sum(row["verdict"] == "accepted" for row in rows),
        "total_exercises": len(rows),
        "exercises": rows,
    }


def compute_architecture(value):
    if not re.fullmatch(r"[1-9][0-9]?\.[0-9]", value):
        raise argparse.ArgumentTypeError("Use an explicit compute architecture, for example 8.6.")
    return [int(part) for part in value.split(".")]


def local_compiler(args):
    # Validate the complete public package before constructing a Docker client or state.
    package = source = None
    if args.command == "compile":
        _, package, source = load_exercise(args.directory)
        if package["problem"]["evaluator"] != "cuda-kernel-v1":
            raise PracticeError("compile accepts CUDA exercises only; use test for WASI.")
    sys.path.insert(0, str(ROOT))
    from judge.container_compilation import CompilationCancelled
    from judge.gpu_device_lock import DeviceLockError
    from judge.sandbox import SandboxUnavailable
    from scripts.practice_cuda import LocalCompilerError, compile_source, recover_compiler

    try:
        options = {"state": args.state, "socket": args.docker_socket}
        if args.command == "recover-compiler":
            return recover_compiler(**options)
        result = compile_source(
            source,
            package["problem"]["operation"],
            args.architecture,
            image=args.compiler_image,
            **options,
        )
        return {**result, "version_id": package["version_id"]}
    except LocalCompilerError as exc:
        raise PracticeError(str(exc)) from None
    except CompilationCancelled:
        raise PracticeError(
            "Compilation cancelled. Retain the state for recover-compiler."
        ) from None
    except DeviceLockError:
        raise PracticeError(
            "Compiler state is busy or its original lock changed. Retain it."
        ) from None
    except (OSError, SandboxUnavailable, ValueError):
        raise PracticeError(
            "Isolated compilation is unavailable. Check the compiler image, rootless Docker "
            "and private state. Retain existing state; use recover-compiler for interrupted tasks."
        ) from None


def local_gpu(args):
    package = source = problem = None
    if args.command == "test-gpu":
        _, package, source = load_exercise(args.directory)
        if package["problem"]["evaluator"] != "cuda-kernel-v1":
            raise PracticeError("test-gpu accepts CUDA exercises only; use test for WASI.")
        problem = gpu_payload(package)
    sys.path.insert(0, str(ROOT))
    from judge.gpu_device_lock import DeviceLockError
    from judge.sandbox import SandboxUnavailable
    from scripts.practice_gpu import run_local

    try:
        result = run_local(args, problem=problem, source=source)
        return {**result, "version_id": package["version_id"]} if package else result
    except InterruptedError:
        raise PracticeError(
            "Local GPU operation cancelled. Retain the original state and use recover-gpu before another run."
        ) from None
    except DeviceLockError:
        raise PracticeError(
            "The original GPU lock is busy or changed. Retain its state; do not create another lock directory."
        ) from None
    except (OSError, ValueError, SandboxUnavailable):
        raise PracticeError(
            "Local GPU operation is unavailable. Check the current image bundle, rootless Docker and original private state; retain state and use recover-gpu after interruption."
        ) from None


def submit(client, directory, token, key, mode):
    server, package, source = load_exercise(directory)
    if server != client.origin:
        raise PracticeError(
            "Exercise origin differs from --server. Download from the intended server."
        )
    slug = package["problem"]["id"]
    return client.request(
        f"/api/v1/problems/{slug}/submissions/",
        payload={"version_id": package["version_id"], "source": source, "mode": mode},
        token=token,
        key=key,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", help="Explicit HTTPS origin for network commands")
    parser.add_argument("--ca-file", help="Additional trusted CA certificate file")
    parser.add_argument("--allow-local-http", action="store_true")
    commands = parser.add_subparsers(dest="command", required=True)
    get = commands.add_parser("download", help="Download public examples into a new directory")
    get.add_argument("problem")
    get.add_argument("directory", type=Path)
    copy = commands.add_parser("copy-cases", help="Copy local public examples to a new JSON file")
    copy.add_argument("directory", type=Path)
    copy.add_argument("destination", type=Path)
    run = commands.add_parser(
        "test", help="Run public or custom examples inside the verified local WASI sandbox"
    )
    run.add_argument(
        "directories",
        metavar="DIRECTORY",
        type=Path,
        nargs="+",
        help=f"One to {MAX_EXERCISES} CPU exercise directories, in the order to run",
    )
    run.add_argument(
        "--cases",
        type=Path,
        metavar="FILE",
        help="Run only this local JSON array in the format of package.public_tests",
    )
    run.add_argument(
        "--explain",
        choices=("zh-hans", "en"),
        help="Show a short report and the first failed case per exercise instead of JSON",
    )
    run.add_argument("--bundle", required=True)
    run.add_argument("--bundle-sha256", required=True)
    compile_command = commands.add_parser(
        "compile", help="Check CUDA compilation inside runsc without executing public examples"
    )
    compile_command.add_argument("directory", type=Path)
    compile_command.add_argument(
        "--compiler-image", required=True, help="Immutable sha256 image ID"
    )
    compile_command.add_argument("--architecture", required=True, type=compute_architecture)
    recover = commands.add_parser(
        "recover-compiler", help="Clean up only the original interrupted local compiler task"
    )
    for command in (compile_command, recover):
        command.add_argument(
            "--state", type=Path, required=True, help="Absolute private state path"
        )
        command.add_argument(
            "--docker-socket", required=True, help="Explicit rootless Docker socket"
        )
    prepare_gpu = commands.add_parser(
        "prepare-gpu",
        help="Operator only: read the authorized idle GPU and create new original physical state",
    )
    prepare_gpu.add_argument(
        "--gpu", required=True, help="Full authorized physical GPU UUID, never an index"
    )
    initialize_gpu = commands.add_parser(
        "initialize-gpu",
        help="Bind unused original GPU state to local practice and check the fixed controller",
    )
    test_gpu = commands.add_parser(
        "test-gpu",
        help="Run CUDA public examples after complete GPU startup checks; no formal score",
    )
    test_gpu.add_argument("directory", type=Path)
    recover_gpu = commands.add_parser(
        "recover-gpu",
        help="Recover only the original local GPU invocation without replaying source",
    )
    for command in (prepare_gpu, initialize_gpu, test_gpu, recover_gpu):
        command.add_argument(
            "--gpu-bundle",
            required=True,
            type=Path,
            help="Private local-gpu.json from scripts/build_local_gpu.py",
        )
        command.add_argument(
            "--state",
            required=True,
            type=Path,
            help="Absolute original physical GPU state; shared across all exercises",
        )
        command.add_argument(
            "--docker-socket", required=True, help="Explicit rootless Docker socket"
        )
    send = commands.add_parser(
        "submit", help="Submit source to the server's trusted evaluation queue"
    )
    send.add_argument("directory", type=Path)
    send.add_argument("--mode", choices=("run", "submit"), default="submit")
    send.add_argument(
        "--request-key", type=uuid.UUID, help="Reuse the printed UUID after a connection failure"
    )
    status = commands.add_parser("status", help="Read your own server submission")
    status.add_argument("submission", type=uuid.UUID)
    args = parser.parse_args(argv)
    try:
        if args.command == "copy-cases":
            result = copy_cases(args.directory, args.destination)
        elif args.command == "test" and args.explain:
            _, attempts = _run_examples(
                args.directories, args.bundle, args.bundle_sha256, cases=args.cases
            )
            from scripts.practice_report import explain

            print(explain(attempts, args.explain, custom=args.cases is not None))
            return int(any(row["verdict"] != "accepted" for _, row in attempts))
        elif args.command == "test":
            result = local_tests(
                args.directories, args.bundle, args.bundle_sha256, cases=args.cases
            )
        elif args.command in {"compile", "recover-compiler"}:
            result = local_compiler(args)
        elif args.command in {"prepare-gpu", "initialize-gpu", "test-gpu", "recover-gpu"}:
            result = local_gpu(args)
        else:
            if not args.server:
                raise PracticeError("Network commands require an explicit --server origin.")
            client = Client(
                args.server, allow_local_http=args.allow_local_http, ca_file=args.ca_file
            )
            if args.command == "download":
                result = download(client, args.problem, args.directory)
            else:
                token = os.environ.get("PRAXIMESH_API_TOKEN", "")
                if not TOKEN.fullmatch(token):
                    raise PracticeError(
                        "Set PRAXIMESH_API_TOKEN using your private shell environment."
                    )
                if args.command == "submit":
                    key = args.request_key or uuid.uuid4()
                    print(f"Request key: {key}", file=sys.stderr, flush=True)
                    result = submit(client, args.directory, token, key, args.mode)
                else:
                    result = client.request(f"/api/v1/submissions/{args.submission}/", token=token)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.command == "test" and "exercises" in result:
            return 0 if result["passed_exercises"] == result["total_exercises"] else 1
        if args.command == "compile":
            if result["status"] == "platform_error":
                return 2
            return 0 if result["status"] == "compiled" else 1
        if args.command == "test-gpu" and result["result"]["verdict"] == "platform_error":
            return 2
        return (
            0
            if args.command not in {"test", "test-gpu"} or result["result"]["verdict"] == "accepted"
            else 1
        )
    except (PracticeError, ImportError) as exc:
        message = (
            str(exc)
            if isinstance(exc, PracticeError)
            else "Install this checkout's locked judge dependencies."
        )
        print(f"Practice: {message}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
