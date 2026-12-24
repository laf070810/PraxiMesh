import hashlib
import json
import os
import tempfile
import time
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from judge.backends import configured_sandbox
from judge.sandbox import SandboxUnavailable

PROBES = [
    (
        "python-version",
        "import sys\ndef solve(): return list(sys.version_info[:3])",
        "ok",
        [3, 11, 15],
    ),
    ("correct", "def solve(): return 42", "ok", 42),
    ("syntax", "def solve(: pass", "syntax_error", None),
    ("exception", "def solve(): return 1/0", "runtime_error", None),
    ("timeout", "def solve():\n while True: pass", "time_limit", None),
    ("memory", "def solve():\n a = bytearray(512*1024*1024)\n return len(a)", "memory_limit", None),
    ("output", "def solve():\n print('x'*100000)\n return 1", "output_limit", None),
    ("nonroot", "import os\ndef solve(): return os.getuid() == 65534", "ok", True),
    (
        "no-secrets",
        "import os\ndef solve(): return not any(k in os.environ for k in ['APP_SECRET_KEY', 'DATABASE_URL', 'AWS_SECRET_ACCESS_KEY'])",
        "ok",
        True,
    ),
    (
        "read-only",
        "def solve():\n try:\n  open('/praximesh-write-test', 'w').write('x')\n  return False\n except OSError: return True",
        "ok",
        True,
    ),
    (
        "no-network",
        "import socket\ndef solve():\n s=socket.socket()\n s.settimeout(0.3)\n try:\n  s.connect(('1.1.1.1', 443))\n  return False\n except OSError: return True\n finally: s.close()",
        "ok",
        True,
    ),
    (
        "pid-limit",
        "import os, signal\ndef solve():\n children=[]\n try:\n  for i in range(40):\n   pid=os.fork()\n   if pid==0:\n    signal.pause()\n    os._exit(0)\n   children.append(pid)\n  return False\n except OSError: return len(children)<40\n finally:\n  for pid in children:\n   os.kill(pid, signal.SIGKILL)\n   os.waitpid(pid,0)",
        "ok",
        True,
    ),
    (
        "storage-limit",
        "def solve():\n try:\n  for i in range(16):\n   with open('/tmp/probe'+str(i), 'wb') as f: f.write(b'x'*1048576)\n  return False\n except OSError: return True",
        "ok",
        True,
    ),
    (
        "isolation-write",
        "def solve():\n open('/tmp/private-probe','w').write('not shared')\n return True",
        "ok",
        True,
    ),
    (
        "isolation-read",
        "import os\ndef solve(): return not os.path.exists('/tmp/private-probe') and not os.path.exists('/var/run/docker.sock')",
        "ok",
        True,
    ),
]


def probes_for(identity):
    from judge.wasi_policy import POLICY_VERSION

    if identity.get("policy") == POLICY_VERSION:
        from judge.agent_probes import PROBES as agent_probes
        from judge.agent_probes import PROBLEM as agent_problem
        from judge.javascript_probes import PROBES as javascript_probes
        from judge.numpy_probes import PROBES as numpy_probes
        from judge.numpy_wasi import PROFILE
        from judge.object_api_probes import PROBES as api_probes
        from judge.object_api_probes import PROBLEM as api_problem
        from judge.specialist_probes import probes as specialist_probes
        from judge.stdio_probes import PROBES as stdio_probes
        from judge.wasi_probes import PROBES as wasi_probes

        return (
            [
                (f"{language}/{name}", source, verdict, expected, language)
                for language, probes in (("python", wasi_probes), ("javascript", javascript_probes))
                for name, source, verdict, expected in probes
            ]
            + [
                (
                    f"python-stdio/{name}",
                    {"source": source, "stdin": stdin},
                    verdict,
                    expected,
                    "python-stdio",
                )
                for name, source, stdin, verdict, expected in stdio_probes
            ]
            + [
                (
                    f"agent/{name}",
                    {"problem": agent_problem, "source": source},
                    verdict,
                    None,
                    "specialist",
                )
                for name, source, verdict in agent_probes
            ]
            + (
                [
                    (f"numpy/{name}", source, verdict, expected, "python-numpy")
                    for name, source, verdict, expected in numpy_probes
                ]
                if identity.get("numpy") == PROFILE
                else []
            )
            + specialist_probes()
            + [
                (
                    f"api/{name}",
                    {"problem": api_problem, "source": source},
                    verdict,
                    None,
                    "specialist",
                )
                for name, source, verdict in api_probes
            ]
        )
    if identity.get("policy") != "gvisor-python-function-v1":
        raise SandboxUnavailable("Unknown isolation policy.")
    return [(*probe, "python") for probe in PROBES]


def suite_digest(identity):
    return hashlib.sha256(json.dumps(probes_for(identity)).encode()).hexdigest()


RECEIPT_SECONDS = 24 * 60 * 60


def check_receipt(identity):
    try:
        receipt = json.loads(Path(settings.JUDGE_RECEIPT).read_text())
    except (OSError, ValueError) as exc:
        raise SandboxUnavailable(
            "Run sandbox_check on this judge host before starting the worker."
        ) from exc
    if (
        not isinstance(receipt, dict)
        or type(receipt.get("created")) not in (float, int)
        or receipt.get("identity") != identity
        or receipt.get("suite") != suite_digest(identity)
        or not 0 <= time.time() - receipt["created"] < RECEIPT_SECONDS
        or receipt.get("passed") != [p[0] for p in probes_for(identity)]
    ):
        raise SandboxUnavailable(
            "Sandbox receipt expired or does not match current runtime/policy."
        )
    return receipt


def run_probe(sandbox, probe):
    name, source, verdict, expected, language = probe
    if language == "specialist":
        from judge.evaluator import evaluate
        from judge.sandbox import Execution

        graded = evaluate(source["problem"], source["source"], "submit", sandbox)
        result = Execution(graded["verdict"])
        if graded["verdict"] == "accepted" and graded.get("passed") != len(
            source["problem"]["tests"]
        ):
            raise SandboxUnavailable(f"Probe failed: {name}; incomplete host grading")
    elif language == "python-numpy":
        result = sandbox.execute_numpy(source, "solve", [])
    elif language == "python-stdio":
        result = sandbox.execute_program(source["source"], source["stdin"])
    else:
        execute = sandbox.execute if language == "python" else sandbox.execute_javascript
        result = execute(source, "solve", [])
    if result.verdict != verdict or (
        verdict == "ok" and (type(result.value) is not type(expected) or result.value != expected)
    ):
        raise SandboxUnavailable(f"Probe failed: {name}; result={result.verdict}")
    return name


def publish_receipt(identity, passed, created, *, before_replace=None):
    if passed != [probe[0] for probe in probes_for(identity)]:
        raise SandboxUnavailable("The isolation checks are incomplete.")
    receipt = {
        "created": created,
        "identity": identity,
        "suite": suite_digest(identity),
        "passed": passed,
    }
    path = Path(settings.JUDGE_RECEIPT)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".sandbox-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(receipt, stream, indent=2)
        if before_replace is not None:
            before_replace()
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return receipt


class Command(BaseCommand):
    help = "Run real configured-backend isolation probes; write a 24-hour receipt only on success."

    def handle(self, *args, **options):
        path = Path(settings.JUDGE_RECEIPT)
        path.unlink(missing_ok=True)
        try:
            sandbox = configured_sandbox()
            identity = sandbox.preflight()
            passed = []
            for probe in probes_for(identity):
                name = run_probe(sandbox, probe)
                passed.append(name)
                self.stdout.write(f"PASS {name}")
            # Every probe must clean up its container. Do not remove unrelated containers.
            remaining = b""
            if identity["policy"] == "gvisor-python-function-v1":
                remaining = sandbox.command(["ps", "-aq", "--filter", "label=praximesh.judge=true"])
            if remaining.strip():
                raise SandboxUnavailable(
                    "Judge containers remain; run checks with workers stopped and investigate cleanup."
                )
            publish_receipt(identity, passed, time.time())
        except (SandboxUnavailable, ValueError, KeyError, OSError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            "Real isolation probes passed. This is a technical gate, not public-release authorization."
        )
