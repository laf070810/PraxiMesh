"""Verify real worker startups and disposable submissions on a private release candidate."""

import json
import time
import uuid
from datetime import UTC, datetime

from scripts.compose_readiness import worker_evidence
from scripts.compose_upgrade_resources import UpgradeError, UpgradeResources, locked_directory
from scripts.deploy_gpu_check import expected_report
from scripts.deploy_gpu_readiness import STARTUP_SECONDS
from scripts.release import cpu_startup_seconds
from scripts.upgrade_compose import run_private_command

# Only these host-selected commands run inside the verified Web image, joined to
# the PostgreSQL loopback. Credentials travel on stdin and never enter Docker config.
MANAGE = """
import json, os, sys
from urllib.parse import quote
from django.core.management import execute_from_command_line
r=json.load(sys.stdin)
if r["args"][0] not in {"deployment_check","deployment_gpu_check"}: raise ValueError()
db=r["database"]
url="postgresql://"+quote(db["owner_user"],safe="")+":"+quote(db["owner_password"],safe="")+"@127.0.0.1:5432/"+r["name"]
os.environ.update(DJANGO_SETTINGS_MODULE="praximesh.settings",DATABASE_URL=url,DB_SSLMODE="disable",PRAXIMESH_MODE="local",
    APP_SECRET_KEY=r["secret"],JUDGE_ENABLED="1",JUDGE_BACKEND="wasi",JUDGE_WASI_SHA256=r["bundle"],JUDGE_GPU_DEVICES=r["device"],COACHING_ENABLED="0")
execute_from_command_line(["manage.py",*r["args"]])
"""


class CandidateChecks:
    def __init__(self, release):
        self.release = release
        self.op, self.source, self.target = release.op, release.source, release.target
        self.token = self.source.record["token"]
        self.roles = ["worker"] + (["gpu-worker"] if self.source.saved["gpu"] else [])

    def check_start(self, role):
        info = self.release.member(role)
        if (
            not info["State"]["Running"]
            or info["State"]["StartedAt"] != self.op["starts"][role]["started"]
        ):
            raise UpgradeError("A candidate worker exited or restarted during validation.")
        return info

    def fresh(self, role):
        info = self.check_start(role)
        start = datetime.fromisoformat(info["State"]["StartedAt"].replace("Z", "+00:00"))
        budget = (
            STARTUP_SECONDS if role == "gpu-worker" else cpu_startup_seconds(self.target.release)
        )
        while True:
            info = self.check_start(role)
            with self.release.database() as db:
                evidence = worker_evidence(
                    self.target, role, info, db, self.source.site.name, self.token
                )
            if evidence:
                return list(evidence)
            elapsed = (datetime.now(UTC) - start).total_seconds()
            if elapsed < 0 or elapsed >= budget:
                raise UpgradeError(
                    "The candidate worker did not publish its startup within the original deadline."
                )
            time.sleep(1)

    def confirm(self):
        for role in self.roles:
            if self.fresh(role) != self.op["evidence"].get(role):
                raise UpgradeError("Candidate readiness changed since its real queue verification.")

    def close_helpers(self):
        for name in self.op.get("helpers", []):
            path = self.source.output / name
            if (path / "resources.json").exists():
                with locked_directory(path) as locked:
                    UpgradeResources(path, locked).cleanup()

    def execute(self, args, timeout):
        self.close_helpers()
        path = self.source.output / ("check-" + uuid.uuid4().hex)
        self.op.setdefault("helpers", []).append(path.name)
        self.source.save()
        with locked_directory(path, create=True) as locked:
            pg = self.release.member("postgres")["Id"]
            resources = UpgradeResources(path, locked, self.release.engine.path, postgres_peer=pg)
            saved = self.source.saved
            request = {
                "args": args,
                "database": saved["bootstrap"]["database"],
                "name": self.source.site.name,
                "secret": saved["web_secret"],
                "bundle": self.target.release["judge"]["bundle_sha256"],
                "device": self.target.saved["gpu"] or "",
            }
            try:
                return run_private_command(
                    resources,
                    pg,
                    "target",
                    self.target.release["images"]["web"],
                    request,
                    timeout,
                    MANAGE,
                )
            finally:
                resources.cleanup()

    def verify(self):
        ev = self.op["evidence"]
        for role in self.roles:
            if role not in ev:
                ev[role] = self.fresh(role)
                self.source.save()
            else:
                self.check_start(role)
        cpu = self.release.member("worker")["Config"]["Hostname"]
        if not self.op.get("cpu_report"):
            result = self.execute(
                ["deployment_check", "--token", self.token, "--worker-id", cpu, "--timeout", "240"],
                270,
            )
            if result != {
                "passed": True,
                "worker_id": cpu,
                "fingerprint": ev["worker"][2],
                "verdicts": ["accepted", "wrong_answer"],
                "admission": "paused",
                "cleanup_passed": True,
            }:
                raise UpgradeError("The actual WASI candidate check did not pass for this startup.")
            self.op["cpu_report"] = result
            self.source.save()
        if "gpu-worker" in self.roles and not self.op.get("gpu_cleanup"):
            device = self.target.saved["gpu"]
            worker = json.loads(self.target.worker_config)["worker_id"]
            _, started, owner, fingerprint = ev["gpu-worker"]
            record = {
                "operation": self.token,
                "round_id": self.op["round"],
                "generation": {"gpu_worker": worker},
                "cpu_worker": cpu,
                "device": device,
                "observation": {
                    "started_at": started,
                    "owner_token": owner,
                    "fingerprint": fingerprint,
                },
            }
            record["cleanup_observation"] = record["observation"]
            for action, field in (("check", "gpu_report"), ("cleanup", "gpu_cleanup")):
                if self.op.get(field):
                    continue
                args = [
                    "deployment_gpu_check",
                    action,
                    "--token",
                    self.token,
                    "--round-id",
                    self.op["round"],
                    "--worker-id",
                    worker,
                    "--cpu-worker-id",
                    cpu,
                    "--device",
                    device,
                    "--owner-token",
                    owner,
                    "--fingerprint",
                    fingerprint,
                    "--started-at",
                    started,
                ]
                result = self.execute(args, 600)
                if result != expected_report(record, cleanup=action == "cleanup"):
                    raise UpgradeError(
                        "The actual GPU candidate check does not match the original round."
                    )
                self.op[field] = result
                self.source.save()
        self.confirm()
