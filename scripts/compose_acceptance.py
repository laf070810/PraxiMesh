"""Replay full Compose judging, optional real AI, persistence and owned cleanup."""

import argparse
import hashlib
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.cookies import SimpleCookie
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from judge.gpu_policy import execution_digest  # noqa: E402
from scripts.compose_log_probe import check_limits, probe_rotation, settings  # noqa: E402

# Trusted synthetic fixtures, never learner code. The session key is kept only
# in controller memory; command output containing it is not saved to logs.
FIXTURE = r"""
import hashlib, json, os, secrets, stat, sys
from pathlib import Path
key = Path('/data/preview-secret.key')
os.environ['APP_SECRET_KEY'] = key.read_text()
os.environ['DJANGO_SETTINGS_MODULE'] = 'praximesh.settings'
import django
django.setup()
from django.conf import settings
assert not settings.DEBUG
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.sessions.backends.db import SessionStore
from core.models import AccountProfile, Draft, KnowledgeNode, Problem, Submission
from projects.models import Project, ProjectStage
from challenges.models import Challenge
from localization.models import KnowledgeTranslation, ProblemTranslation
counts = dict(nodes=KnowledgeNode.objects.filter(published=True).count(),
    problems=Problem.objects.filter(published=True).count(),
    paths=KnowledgeNode.objects.filter(kind='path', published=True).count(),
    projects=Project.objects.filter(published=True).count(), stages=ProjectStage.objects.count(),
    challenges=Challenge.objects.filter(published=True).count(),
    translated_nodes=KnowledgeTranslation.objects.filter(published=True).count(),
    translated_problems=ProblemTranslation.objects.filter(published=True).count())
def learner(username):
    user = get_user_model().objects.create_user(username, password=secrets.token_urlsafe(32))
    AccountProfile.objects.create(user=user, recovery_hash=make_password(secrets.token_urlsafe(32)))
    session = SessionStore()
    session['_auth_user_id'] = str(user.pk)
    session['_auth_user_backend'] = 'django.contrib.auth.backends.ModelBackend'
    session['_auth_user_hash'] = user.get_session_auth_hash()
    session.save()
    return user, session.session_key

restore_session = None
if sys.argv[1] == 'overdue':
    from datetime import timedelta
    from django.utils import timezone
    from core.resources import BUDGET_POLICY
    user, session_key = learner('compose-offline-learner')
    source = '# Synthetic overdue queue fixture'
    now = timezone.now()
    job = Submission.objects.create(user=user, version=Problem.objects.get(pk='sum-positive').current,
        source=source, source_digest=hashlib.sha256(source.encode()).hexdigest(), mode='run',
        budget_policy=BUDGET_POLICY, budget_day=now.date(), budget_units=1, budget_state='reserved')
    Submission.objects.filter(pk=job.pk).update(created_at=now - timedelta(minutes=11))
    print(json.dumps(dict(id=str(job.pk), session_key=session_key)))
    sys.exit(0)
if sys.argv[1] == 'prepare':
    assert counts == dict(nodes=151, problems=60, paths=18, projects=4, stages=16,
        challenges=2, translated_nodes=151, translated_problems=60), counts
    user, session_key = learner('compose-preview-learner')
    if 'restore' in sys.argv[2:]:
        _, restore_session = learner('compose-restore-learner')
    Draft.objects.create(user=user, version=Problem.objects.get(pk='sum-positive').current,
        source='# Synthetic private draft; never executed')
    original = KnowledgeNode.objects.filter(kind='concept').first()
    data = dict(original.data, id='compose-retained-node', title='Retained local concept')
    KnowledgeNode.objects.create(id=data['id'], kind=original.kind, title=data['title'], data=data)
    Problem.objects.filter(pk='dot-product').update(published=False)
else:
    user = get_user_model().objects.get(username='compose-preview-learner')
    assert Draft.objects.get(user=user, version__problem_id='sum-positive').source == '# Synthetic private draft saved over HTTP; never executed'
    assert KnowledgeNode.objects.get(pk='compose-retained-node').published
    assert not Problem.objects.get(pk='dot-product').published
    session_key = None
assert os.getuid() == 65532
assert stat.S_IMODE(key.stat().st_mode) == 0o600
reservations = list(Submission.objects.filter(user=user).order_by('pk').values_list(
    'pk', 'budget_day', 'budget_policy', 'budget_units', 'budget_state'))
print(json.dumps(dict(counts=counts, session_key=session_key, user_id=user.pk,
    restore_session=restore_session, reservations=reservations,
    versions=dict(Problem.objects.values_list('id', 'current_id')),
    version_id=Problem.objects.get(pk='sum-positive').current_id,
    key_sha256=hashlib.sha256(key.read_bytes()).hexdigest()), default=str))
"""


def compose_start_annotation(output):
    # BuildKit prints the Dockerfile location above a separator and source excerpt.
    tail = output[-65536:]
    locations = re.findall(
        r"^(Dockerfile|(?:deploy/)?tutor\.Dockerfile):([1-9][0-9]{0,3})[ \t]*\r?\n"
        r"(?:[ \t]*\r?\n)*-{8,}[ \t]*\r?$",
        tail,
        re.MULTILINE,
    )
    if locations:
        name, line = locations[-1]
        path = "Dockerfile" if name == "Dockerfile" else "deploy/tutor.Dockerfile"
        try:
            line_count = len((ROOT / path).read_bytes().splitlines())
        except OSError:
            line_count = 0
        if int(line) <= line_count:
            return f"::error file={path},line={line},title=Compose image build::BuildKit reported a failure at this instruction."
    lower = tail.casefold()
    for marker, description in (
        ("port is already allocated", "The published host port was already allocated."),
        ("address already in use", "A requested address was already in use."),
        ("is unhealthy", "A required Compose service reported unhealthy."),
        ("failed to solve", "BuildKit failed before the services became ready."),
    ):
        if marker in lower:
            return f"::error title=Compose startup::{description}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ai", action="store_true", help="Build and test the real CPU tutor")
    parser.add_argument("--browsers", action="store_true", help="Also run Playwright journeys")
    parser.add_argument(
        "--restore", action="store_true", help="Also restore a cold backup into new volumes"
    )
    options = parser.parse_args()
    expected_gpu_policy = execution_digest()
    options.browsers = options.browsers or options.ai
    if options.browsers:
        from tests.browser_runtime import preflight

        # Launch alone does not prove that a browser can render a screenshot.
        preflight()
        print("Chromium rendering preflight passed", flush=True)
    project = "px-compose-" + uuid.uuid4().hex[:12]
    artifacts = ROOT / "test-results" / project
    artifacts.mkdir(parents=True, mode=0o700)
    with socket.socket() as free_port:
        free_port.bind(("0.0.0.0", 0))
        host_port = free_port.getsockname()[1]
    environment = dict(os.environ, PRAXIMESH_PORT=str(host_port))
    for name in (
        "APP_SECRET_KEY",
        "APP_ALLOWED_HOSTS",
        "PRAXIMESH_BIND",
        "PYTHON_IMAGE",
        "COMPOSE_FILE",
        "COMPOSE_PROFILES",
    ):
        environment.pop(name, None)
    for name in list(environment):
        if name.startswith(("COACHING_", "JUDGE_", "PRAXIMESH_LOCAL_AI")):
            environment.pop(name)
    report = {"project": project, "passed": False}
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    number = 0
    # UDP connect only chooses the local source address; no datagram is sent.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as routing:
        routing.connect(("192.0.2.1", 9))
        host = routing.getsockname()[0]
    assert not ipaddress.ip_address(host).is_loopback and host != "0.0.0.0", host

    def run(*arguments, private=False, timeout=3600, env=None):
        nonlocal number
        number += 1
        result = subprocess.run(
            ["docker", *arguments],
            cwd=ROOT,
            env=environment if env is None else env,
            text=True,
            capture_output=True,
            timeout=timeout,
        )
        if not private:
            (artifacts / f"{number:02d}.log").write_text(result.stdout + result.stderr)
        if result.returncode:
            if (
                not private
                and "--build" in arguments
                and os.environ.get("GITHUB_ACTIONS") == "true"
            ):
                annotation = compose_start_annotation(result.stdout + result.stderr)
                if annotation:
                    print(annotation, flush=True)
            raise RuntimeError(f"Docker operation {number} failed; inspect {artifacts}")
        return result.stdout.strip()

    def compose(*arguments, project_name=project, override=None, **kwargs):
        return run(
            "compose",
            "--project-name",
            project_name,
            "--file",
            str(ROOT / "compose.yaml"),
            *(["--file", str(ROOT / "compose.ai.yaml")] if options.ai else []),
            *(["--file", str(override)] if override is not None else []),
            "--env-file",
            os.devnull,
            *arguments,
            **kwargs,
        )

    def check_policy_sources(phase):
        observed = {}
        for service in ("web", "worker"):
            observed[service] = compose(
                "exec",
                "-T",
                service,
                "python",
                "-B",
                "-c",
                "from judge.gpu_policy import execution_digest; print(execution_digest())",
            )
            assert observed[service] == expected_gpu_policy, (phase, service)
        report.setdefault("gpu_policy_source_checks", {})[phase] = observed

    def check_service_logs(phase, stack):
        observed = {}
        for role in config["services"]:
            identifier = stack("ps", "--quiet", role)
            info = json.loads(run("inspect", identifier, private=True))[0]
            observed[role] = check_limits(role, info)
        report.setdefault("service_log_limits", {})[phase] = observed

    def address():
        published = compose("port", "web", "8000")
        assert published.startswith("0.0.0.0:"), published
        return f"http://{host}:" + published.rsplit(":", 1)[1]

    def get(base, path, session=None):
        headers = {"Cookie": "sessionid=" + session} if session else {}
        with client.open(
            urllib.request.Request(base + path, headers=headers), timeout=10
        ) as response:
            assert response.status == 200 and response.url == base + path, path
            return response.read()

    def save_draft(base, fixture):
        page = base + "/problems/sum-positive/"
        session = "sessionid=" + fixture["session_key"]
        with client.open(
            urllib.request.Request(page, headers={"Cookie": session}), timeout=10
        ) as response:
            cookies = SimpleCookie()
            for value in response.headers.get_all("Set-Cookie", []):
                cookies.load(value)
            csrf = cookies["csrftoken"].value
        payload = urllib.parse.urlencode(
            {
                "source": "# Synthetic private draft saved over HTTP; never executed",
                "version": fixture["version_id"],
                "csrfmiddlewaretoken": csrf,
            }
        ).encode()
        headers = {
            "Cookie": session + "; csrftoken=" + csrf,
            "Accept": "application/json",
            "Referer": page,
            "Origin": "http://other-host.invalid",
        }
        request = urllib.request.Request(page + "draft/", data=payload, headers=headers)
        try:
            client.open(request, timeout=10).close()
        except urllib.error.HTTPError as error:
            assert error.code == 403
            error.close()
        else:
            raise AssertionError("Cross-origin POST was not rejected")
        headers["Origin"] = base
        request = urllib.request.Request(page + "draft/", data=payload, headers=headers)
        with client.open(request, timeout=10) as response:
            assert response.status == 200 and json.load(response) == {"saved": True}

    def submit(base, fixture, problem, source, mode="submit", expected_status=202):
        page = base + "/problems/" + problem + "/"
        session = "sessionid=" + fixture["session_key"]
        with client.open(
            urllib.request.Request(page, headers={"Cookie": session}), timeout=10
        ) as response:
            cookies = SimpleCookie()
            for value in response.headers.get_all("Set-Cookie", []):
                cookies.load(value)
            csrf = cookies["csrftoken"].value
        request = urllib.request.Request(
            page + "submit/",
            data=urllib.parse.urlencode(
                {
                    "source": source,
                    "mode": mode,
                    "version": fixture["versions"][problem],
                    "csrfmiddlewaretoken": csrf,
                }
            ).encode(),
            headers={
                "Cookie": session + "; csrftoken=" + csrf,
                "Origin": base,
                "Referer": page,
                "Accept": "application/json",
            },
        )
        try:
            response = client.open(request, timeout=30)
        except urllib.error.HTTPError as error:
            assert error.code == expected_status
            error.close()
            return None
        with response:
            assert response.status == expected_status
            job = json.load(response)
        deadline = time.monotonic() + 240
        while time.monotonic() < deadline:
            result = json.loads(
                get(base, "/api/submissions/" + job["id"] + "/", fixture["session_key"])
            )
            if result["status"] == "finished":
                return {
                    "id": job["id"],
                    "mode": mode,
                    "problem": problem,
                    "verdict": result["verdict"],
                }
            time.sleep(2)
        raise AssertionError("Real Compose submission did not finish")

    def real_judging(base, fixture):
        selected = {}
        for problem in json.loads((ROOT / "content/starter.json").read_text())["problems"]:
            selected.setdefault(problem["evaluator"], problem)
        numerical = json.loads((ROOT / "content/candidates/numpy-attention.json").read_text())[
            "problems"
        ][0]
        selected[numerical["evaluator"]] = numerical
        results = []
        for evaluator, problem in selected.items():
            result = submit(base, fixture, problem["id"], problem["reference"])
            assert result["verdict"] == "accepted", (evaluator, result)
            results.append(dict(result, evaluator=evaluator))
            print("Real Compose submission passed: " + evaluator, flush=True)
        wrong = submit(base, fixture, "sum-positive", "def solve(values): return -1")
        assert wrong["verdict"] == "wrong_answer", wrong
        public = submit(
            base, fixture, "sum-positive", selected["python-function-v1"]["reference"], "run"
        )
        assert public["verdict"] == "accepted", public
        report["real_submissions"] = [*results, wrong, public]

    def browser_journeys(base):
        # The local CLI exercises the exact trusted bundle built in this run,
        # copied out only for this disposable acceptance environment.
        bundle = artifacts / "wasi"
        compose("cp", "worker:/opt/praximesh/wasi", str(bundle))
        bundle_digest = hashlib.sha256((bundle / "manifest.json").read_bytes()).hexdigest()
        scripts = [
            "browser_editor",
            "browser_smoke",
            "browser_projects_i18n",
            "browser_object_api",
            "browser_numpy",
            "browser_coaching",
        ]
        for script in scripts:
            print("Browser journey: " + script, flush=True)
            with (artifacts / (script + ".log")).open("wb") as log:
                subprocess.run(
                    [sys.executable, str(ROOT / "tests" / (script + ".py"))],
                    cwd=ROOT,
                    env=dict(
                        environment,
                        BROWSER_URL=base,
                        BROWSER_JUDGE="1",
                        BROWSER_ACTIVITY_EN="1",
                        BROWSER_EDITOR="codemirror",
                        BROWSER_PATH_PROGRESS="1",
                        BROWSER_PROJECT_PROGRESS="1",
                        BROWSER_CONTINUE_DRAFT="1",
                        BROWSER_SOURCE_DIFF="1",
                        BROWSER_SUBJECT_PROGRESS="1",
                        BROWSER_PRACTICE_REVIEW="1",
                        BROWSER_REVIEW_STEPS="1",
                        BROWSER_PRACTICE_CALENDAR="1",
                        BROWSER_PRACTICE_COVERAGE="1",
                        BROWSER_NOTEBOOK="1",
                        BROWSER_INLINE_BOOKMARK="1",
                        BROWSER_PUBLIC_DISCUSSIONS="1",
                        BROWSER_PLAN_PROGRESS="1",
                        BROWSER_MATRIX_FEEDBACK="1",
                        BROWSER_CONCEPT_MAP="1",
                        BROWSER_ANSWER_FEEDBACK="1",
                        BROWSER_DRAFT_CONFLICTS="1",
                        BROWSER_EDITOR_RETRY="1",
                        BROWSER_EDITOR_TIMEOUT="1",
                        BROWSER_INLINE_RUN="1",
                        BROWSER_EDITOR_FILES="1",
                        BROWSER_LOCAL_CASES="1",
                        BROWSER_SUBMISSION_TIMING="1",
                        BROWSER_COACHING="1" if options.ai else "0",
                        BROWSER_ARTIFACTS=str(artifacts),
                        JUDGE_WASI_BUNDLE=str(bundle),
                        JUDGE_WASI_SHA256=bundle_digest,
                    ),
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    check=True,
                    timeout=600,
                )
            # Separate synthetic cohorts may use fresh rate windows; no counters
            # are reset within any journey or in the submission checks above.
            compose(
                "exec",
                "-T",
                "web",
                "python",
                "-m",
                "core.selfhost",
                "manage",
                "shell",
                "-c",
                "from core.models import RateBucket; RateBucket.objects.all().delete()",
                private=True,
            )
        report["browser_journeys"] = scripts

    def owned(resource, owner=project):
        return run(
            resource,
            "ls",
            "--quiet",
            *(["--all"] if resource == "container" else []),
            "--filter",
            "label=com.docker.compose.project=" + owner,
        )

    def cold_restore(fixture, reservations):
        target = "px-restore-" + uuid.uuid4().hex[:12]
        token = str(uuid.uuid4())
        manage = ("exec", "-T", "web", "python", "-m", "core.selfhost", "manage", "judge_admission")
        drained = json.loads(
            compose(*manage, "drain", "--token", token, "--timeout", "180", private=True)
        )
        assert drained["token"] == token and drained["queued"] == drained["running"] == 0
        compose("stop")
        utility = [sys.executable, str(ROOT / "scripts/compose_sqlite_backup.py")]
        with (
            tempfile.TemporaryDirectory(prefix="praximesh-compose-restore-") as private_dir,
            socket.socket() as free_port,
        ):
            free_port.bind(("127.0.0.1", 0))
            port = str(free_port.getsockname()[1])
            restore_env = dict(environment, PRAXIMESH_BIND="127.0.0.1", PRAXIMESH_PORT=port)
            snapshot = Path(private_dir) / "backup"
            line = subprocess.check_output(
                [*utility, "backup", project, str(snapshot)], cwd=ROOT, env=environment, text=True
            ).strip()
            digest = hashlib.sha256((snapshot / "backup.json").read_bytes()).hexdigest()
            assert line == "BACKUP_SHA256=" + digest
            override = snapshot / "backup.json"
            manifest = json.loads(override.read_bytes())["x-praximesh-sqlite-backup"]

            def copy(*args, **kwargs):
                return compose(
                    *args,
                    project_name=target,
                    override=override,
                    env=restore_env,
                    **kwargs,
                )

            resources = ("container", "network", "volume")
            assert all(not owned(kind, target) for kind in resources)
            try:
                copy("create", "--no-build", "--pull", "never")
                created = set(copy("ps", "--all", "--quiet").splitlines())
                subprocess.run(
                    [*utility, "restore", target, str(snapshot), "--sha256", digest],
                    cwd=ROOT,
                    env=environment,
                    check=True,
                )
                free_port.close()
                copy(
                    "up",
                    "--no-build",
                    "--no-recreate",
                    "--pull",
                    "never",
                    "-d",
                    "--wait",
                    "--wait-timeout",
                    "900",
                )
                published = copy("port", "web", "8000")
                assert created and set(copy("ps", "--all", "--quiet").splitlines()) == created
                assert published == "127.0.0.1:" + port
                check_service_logs("restored", copy)
                url = "http://" + published
                verification = json.loads(
                    copy("exec", "-T", "web", "python", "-c", FIXTURE, "verify", private=True)
                )
                assert all(
                    verification[k] == fixture[k] for k in ("key_sha256", "versions", "user_id")
                )
                assert verification["reservations"] == reservations
                assert {row[0] for row in reservations} == {
                    job["id"] for job in report["real_submissions"]
                }
                get(url, "/me/", fixture["session_key"])
                for job in report["real_submissions"]:
                    retained = json.loads(
                        get(url, "/api/submissions/" + job["id"] + "/", fixture["session_key"])
                    )
                    assert (
                        retained["status"] == "finished" and retained["verdict"] == job["verdict"]
                    )
                assert json.loads(get(url, "/health/"))["evaluation"] == "unavailable"
                assert json.loads(copy(*manage, "status", private=True))["token"] == token
                resumed = json.loads(copy(*manage, "resume", "--token", token, private=True))
                assert (
                    resumed["admission"] == "open"
                    and json.loads(get(url, "/health/"))["evaluation"] == "available"
                )
                # The evaluator matrix consumes 118 of the original learner's
                # 120 daily units. The second learner also retains their session.
                restore_learner = dict(fixture, session_key=fixture["restore_session"])
                get(url, "/me/", restore_learner["session_key"])
                new = submit(
                    url,
                    restore_learner,
                    "sum-positive",
                    "def solve(values):\n    return sum(n for n in values if n > 0)",
                )
                assert new["verdict"] == "accepted" and new["id"] not in {
                    j["id"] for j in report["real_submissions"]
                }
                report["cold_restore"] = {
                    "verified_archives": sorted(manifest["archives"]),
                    "retained_results": len(report["real_submissions"]),
                    "new_accepted": True,
                    "original_session_and_draft": True,
                    "original_reservations_preserved": True,
                    "consumed_cpu_units": sum(
                        row[3] for row in reservations if row[4] == "consumed"
                    ),
                    "paused_until_resumed": True,
                }
            finally:
                copy("down", "--volumes", private=True)
                assert all(not owned(kind, target) for kind in resources)

    for resource in ("container", "network", "volume"):
        assert not owned(resource)
    try:
        config = json.loads(compose("config", "--format", "json", private=True))
        assert config["services"]["web"]["environment"]["APP_SECRET_KEY"] == ""
        assert config["services"]["web"]["environment"]["APP_ALLOWED_HOSTS"] == "*"
        assert config["services"]["web"]["ports"][0]["host_ip"] == "0.0.0.0"
        for role, service in config["services"].items():
            assert service["logging"] == {"driver": "local", "options": settings(role)}
        print("Building and starting full Compose with real WASI checks", flush=True)
        compose("up", "--build", "--detach", "--wait", "--wait-timeout", "900")
        check_policy_sources("initial")
        check_service_logs("initial", compose)
        # A fresh site already contains both packs. Use the same read-only
        # preview command as an operator before the persistence fixtures edit it.
        plan = json.loads(
            compose(
                "run",
                "--rm",
                "--no-deps",
                "-T",
                "web",
                "python",
                "-m",
                "core.selfhost",
                "manage",
                "content_extend",
                "observatory",
                "tiny-network",
                "diphoton",
                "mini-transformer",
                "mini-git",
                "fit-weights",
                "http-notes",
                "virtual-memory",
                "rover",
                "image-edges",
                "first-regression-2027",
            )
        )
        assert plan["mode"] == "preview"
        assert not plan["observatory"]["nodes"]["add"]
        assert not plan["observatory"]["problems"]["add"]
        assert len(plan["observatory"]["problems"]["keep"]) == 3
        assert not plan["tiny-network"]["nodes"]["add"]
        assert not plan["tiny-network"]["problems"]["add"]
        assert len(plan["tiny-network"]["problems"]["keep"]) == 3
        assert not plan["diphoton"]["nodes"]["add"]
        assert not plan["diphoton"]["problems"]["add"]
        assert len(plan["diphoton"]["problems"]["keep"]) == 3
        assert len(plan["mini-transformer"]["problems"]["keep"]) == 4
        assert plan["mini-transformer"]["projects"] == {"add": [], "keep": ["mini-transformer"]}
        assert len(plan["mini-git"]["problems"]["keep"]) == 4
        assert len(plan["http-notes"]["problems"]["keep"]) == 4
        assert len(plan["virtual-memory"]["problems"]["keep"]) == 3
        assert len(plan["virtual-memory"]["nodes"]["keep"]) == 9
        assert len(plan["image-edges"]["nodes"]["keep"]) == 11
        assert len(plan["image-edges"]["problems"]["keep"]) == 4
        assert len(plan["rover"]["nodes"]["keep"]) == 9
        assert len(plan["rover"]["problems"]["keep"]) == 3
        assert plan["http-notes"]["projects"] == {"add": [], "keep": ["http-notes"]}
        assert plan["mini-git"]["projects"] == {"add": [], "keep": ["mini-git"]}
        assert plan["fit-weights"]["nodes"] == {"add": [], "keep": ["tutorial-fit-weights"]}
        assert plan["first-regression-2027"]["challenges"] == {
            "add": [],
            "keep": ["first-regression-2027"],
        }
        container = compose("ps", "--quiet", "web")
        info = json.loads(run("inspect", container, private=True))[0]
        assert info["Config"]["User"] == "65532:65532"
        assert info["HostConfig"]["ReadonlyRootfs"] and info["HostConfig"]["Init"]
        assert info["HostConfig"]["Memory"] == 512 * 1024 * 1024
        assert info["HostConfig"]["PidsLimit"] == 64
        assert "ALL" in info["HostConfig"]["CapDrop"]
        assert "/data" in {item["Destination"] for item in info["Mounts"]}
        assert all(
            item["Destination"] in {"/data", "/tmp", "/ai"} and item["Type"] != "bind"
            for item in info["Mounts"]
        )
        print("Checking local log rotation in isolated containers", flush=True)
        report["log_rotation"] = {
            role: probe_rotation(run, info["Image"], role)
            for role in ("web", "postgres", "gpu-worker")
        }
        base = address()
        assert json.loads(get(base, "/health/")) == {
            "status": "ok",
            "evaluation": "available",
            "gpu_evaluation": "unavailable",
        }
        compose(
            "exec",
            "-T",
            "web",
            "python",
            "-c",
            "import importlib.util; assert importlib.util.find_spec('wasmtime') is None",
        )
        worker_info = json.loads(run("inspect", compose("ps", "--quiet", "worker"), private=True))[
            0
        ]
        assert worker_info["Config"]["User"] == "65532:65532"
        assert worker_info["HostConfig"]["NetworkMode"] == "none"
        assert worker_info["HostConfig"]["ReadonlyRootfs"]
        assert worker_info["RestartCount"] == 0, "Worker must pass its first complete probe run"
        assert not any(value.startswith("COACHING_") for value in worker_info["Config"]["Env"])
        assert {item["Destination"] for item in worker_info["Mounts"]} <= {"/data", "/tmp"}
        receipt = json.loads(
            compose(
                "exec",
                "-T",
                "worker",
                "python",
                "-c",
                "import json; from pathlib import Path; r=json.loads(Path('/tmp/sandbox-receipt.json').read_text()); "
                "print(json.dumps(dict(identity=r['identity'],suite=r['suite'],probes=len(r['passed']))))",
            )
        )
        assert receipt["probes"] >= 140
        report["real_isolation"] = receipt
        if options.ai:
            tutor = json.loads(run("inspect", compose("ps", "--quiet", "tutor"), private=True))[0]
            assert tutor["Config"]["User"] == "65532:65532"
            assert tutor["RestartCount"] == 0
            assert tutor["HostConfig"]["ReadonlyRootfs"]
            assert tutor["HostConfig"]["NetworkMode"] == "container:" + container
            assert not tutor["HostConfig"]["PortBindings"]
            assert {item["Destination"] for item in tutor["Mounts"]} <= {"/ai", "/tmp"}
            assert not next(item for item in tutor["Mounts"] if item["Destination"] == "/ai")["RW"]
        paths = [
            "/",
            "/learn/",
            "/practice/",
            "/projects/",
            "/challenges/",
            "/community/",
            "/accounts/register/",
            "/static/app.css",
            "/static/app.js",
        ]
        for path in paths:
            assert get(base, path), path
        # Validate the actual image's local editor payload, including lazy CUDA
        # formatting assets, without publishing synthetic GPU content.
        editor = json.loads((ROOT / "static/editor/manifest.json").read_bytes())
        assert json.loads(get(base, "/static/editor/manifest.json")) == editor
        for name, expected in editor["outputs"].items():
            with client.open(base + "/static/editor/" + name, timeout=10) as response:
                payload = response.read()
                if name.endswith(".wasm"):
                    assert response.headers.get_content_type() == "application/wasm"
                assert len(payload) == expected["bytes"]
                assert hashlib.sha256(payload).hexdigest() == expected["sha256"]
        report["editor_assets"] = editor["outputs"]
        if options.browsers:
            browser_journeys("http://127.0.0.1:" + base.rsplit(":", 1)[1])
        first = json.loads(
            compose(
                "exec",
                "-T",
                "web",
                "python",
                "-c",
                FIXTURE,
                "prepare",
                *(["restore"] if options.restore else []),
                private=True,
            )
        )
        get(base, "/me/", first["session_key"])
        real_judging(base, first)
        save_draft(base, first)
        print("Stopping worker to verify admission closes while pages remain usable", flush=True)
        compose("stop", "worker")
        deadline = time.monotonic() + 45
        while json.loads(get(base, "/health/"))["evaluation"] != "unavailable":
            assert time.monotonic() < deadline
            time.sleep(1)
        submit(base, first, "sum-positive", "def solve(values): return -1", expected_status=503)
        get(base, "/practice/")
        report["worker_offline_closes_admission"] = True
        overdue = json.loads(
            compose("exec", "-T", "web", "python", "-c", FIXTURE, "overdue", private=True)
        )
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            status = json.loads(
                get(base, "/api/submissions/" + overdue["id"] + "/", overdue["session_key"])
            )
            if status["status"] == "finished":
                assert status["verdict"] == "internal_error"
                break
            time.sleep(1)
        else:
            raise AssertionError(
                "Compose Web did not expire the overdue fixture with the worker offline"
            )
        report["web_expired_overdue_fixture_without_worker"] = True
        compose("logs", "--no-color", "web")
        compose("down")
        print("Recreating the service with the preserved data volume", flush=True)
        compose("up", "--detach", "--no-build", "--wait", "--wait-timeout", "900")
        check_policy_sources("recreated")
        check_service_logs("recreated", compose)
        second = json.loads(
            compose("exec", "-T", "web", "python", "-c", FIXTURE, "verify", private=True)
        )
        assert first["key_sha256"] == second["key_sha256"]
        assert first["user_id"] == second["user_id"]
        get(address(), "/me/", first["session_key"])
        assert json.loads(get(address(), "/health/"))["evaluation"] == "available"
        for job in report["real_submissions"]:
            retained = json.loads(
                get(address(), "/api/submissions/" + job["id"] + "/", first["session_key"])
            )
            assert retained["status"] == "finished" and retained["verdict"] == job["verdict"]
        if options.restore:
            print("Restoring the stopped project into independent volumes", flush=True)
            cold_restore(first, second["reservations"])
        assert execution_digest() == expected_gpu_policy, "GPU policy sources changed during replay"
        report.update(
            passed=True,
            initial_catalog=first["counts"],
            http_paths=paths,
            nonroot_readonly_without_docker_socket=True,
            account_draft_session_custom_content_and_withdrawal_preserved=True,
            secret_preserved=True,
            evaluation_history_preserved=True,
            optional_cpu_tutor=options.ai,
            published_bind="0.0.0.0",
            verified_access_host=host,
            same_origin_draft_post_passed=True,
            cross_origin_post_rejected=True,
            source_sha256={
                name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                for name in (
                    "compose.yaml",
                    "compose.ai.yaml",
                    "core/preview.py",
                    "core/selfhost.py",
                    "Dockerfile",
                    "scripts/compose_acceptance.py",
                    "scripts/compose_log_probe.py",
                    "scripts/compose_sqlite_backup.py",
                    "scripts/compose_sqlite_check.py",
                    "judge/gpu_policy.py",
                    "deploy/tutor.Dockerfile",
                    "scripts/build_compose_wasi.py",
                    "scripts/build_compose_tutor.py",
                    "scripts/compose_tutor.py",
                    "requirements.lock",
                    "requirements-judge.lock",
                    "scripts/build_wasi.py",
                    "scripts/fetch_verified.py",
                    "praximesh/settings.py",
                )
            },
        )
    finally:
        try:
            compose("logs", "--no-color")
        finally:
            compose("down", "--volumes", "--rmi", "local")
            for resource in ("container", "network", "volume"):
                assert not owned(resource)
            report["owned_resources_removed"] = True
            (artifacts / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    print(
        "PASS: Compose real judging, persistent history/data/session/key, HTTP and cleanup",
        flush=True,
    )
    print("Evidence: " + str(artifacts / "result.json"), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            trace = error.__traceback__
            line = None
            while trace:
                frame = trace.tb_frame.f_code
                if frame.co_filename == __file__ and frame.co_name not in {
                    "<module>",
                    "run",
                    "compose",
                    "copy",
                }:
                    line = trace.tb_lineno
                trace = trace.tb_next
            if line:
                print(
                    f"::error file=scripts/compose_acceptance.py,line={line}::"
                    "Compose acceptance failed at this check.",
                    flush=True,
                )
        raise
