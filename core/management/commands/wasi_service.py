"""Verify the WASI runtime at startup and recheck it between submissions."""

import time

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError

from core.management.commands import sandbox_check
from core.management.commands.judge_worker import Command as WorkerCommand
from core.management.commands.sandbox_check import RECEIPT_SECONDS
from judge.sandbox import SandboxUnavailable

RECHECK_AFTER = RECEIPT_SECONDS - 3600


class IdleRecheck:
    """One process, one receipt, at most one fixed probe per empty queue poll."""

    def __init__(self, sandbox, environment, receipt, write):
        self.sandbox = sandbox
        self.environment = environment
        self.receipt = receipt
        self.write = write
        self.last_time = time.time()
        self.deadline = time.monotonic() + RECEIPT_SECONDS - (self.last_time - receipt["created"])
        self.probes = None

    def check(self):
        current = sandbox_check.check_receipt(self.environment)
        now = time.time()
        if (
            current != self.receipt
            or now < self.last_time
            or now - current["created"] >= RECEIPT_SECONDS
            or time.monotonic() >= self.deadline
        ):
            raise SandboxUnavailable("The worker receipt or its validity window changed.")
        self.last_time = now

    def check_environment(self):
        if self.sandbox.preflight() != self.environment:
            raise SandboxUnavailable("The WASI environment changed during revalidation.")
        self.check()

    def run_if_due(self):
        if self.probes is None:
            if time.time() - self.receipt["created"] < RECHECK_AFTER:
                return
            self.check_environment()
            self.started = self.last_time
            self.next_deadline = time.monotonic() + RECEIPT_SECONDS
            self.probes = sandbox_check.probes_for(self.environment)
            self.passed = []
            self.write(f"wasi_recheck_started checks={len(self.probes)}")

        # A database wait or a slow probe can outlast the original receipt.
        self.check()
        self.passed.append(sandbox_check.run_probe(self.sandbox, self.probes[len(self.passed)]))
        if len(self.passed) != len(self.probes):
            self.check()
            return

        self.check_environment()
        self.receipt = sandbox_check.publish_receipt(
            self.environment, self.passed, self.started, before_replace=self.check
        )
        self.deadline = self.next_deadline
        self.probes = None
        self.write(f"wasi_recheck_passed checks={len(self.passed)}")


class Command(WorkerCommand):
    help = "Verify the packaged WASI runtime on this host, then start its worker."

    def idle_recheck(self, sandbox, environment, receipt):
        return IdleRecheck(sandbox, environment, receipt, self.stdout.write)

    def handle(self, *args, **options):
        if not settings.JUDGE_ENABLED or settings.JUDGE_BACKEND != "wasi":
            raise CommandError("The WASI service requires JUDGE_ENABLED=1 and JUDGE_BACKEND=wasi.")
        call_command("sandbox_check")
        super().handle(*args, **options)
