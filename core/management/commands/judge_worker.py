import logging
import socket
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core.management.commands.sandbox_check import check_receipt
from core.models import WorkerHealth
from core.queue import begin_execution, claim, configured_fingerprint, finish
from judge.backends import configured_sandbox
from judge.evaluator import evaluate
from judge.results import LABELS
from judge.sandbox import SandboxUnavailable

logger = logging.getLogger(__name__)


class LeaseLost(Exception):
    """Discard deleted/expired tasks without disabling other users' worker."""


def evaluate_job(job, sandbox, heartbeat):
    if job.mode != "custom" and getattr(job, "custom_case", None) is None:
        return evaluate(job.version.data, job.source, job.mode, sandbox, heartbeat)

    from core.resources import BUDGET_POLICY, reservation_units
    from judge.custom_cases import InvalidCase, prepare, run

    # Never hand corrupted custom input to a guest or fall back to catalog tests.
    try:
        if (
            job.mode != "custom"
            or job.budget_policy != BUDGET_POLICY
            or job.budget_state not in {"reserved", "consumed"}
            or job.budget_units != reservation_units(job.version, "custom")
        ):
            raise InvalidCase("reservation")
        payload = prepare(job.version.data, job.custom_case, source=job.source)
    except ValueError:
        return {"verdict": "internal_error", "label": LABELS["internal_error"]}
    return run(payload, job.source, sandbox, heartbeat)


class Command(BaseCommand):
    help = "Run the explicitly configured isolated backend with pinned artifacts and a fresh sandbox_check receipt."

    def idle_recheck(self, sandbox, environment, receipt):
        # Only a service that ran its own startup suite can renew that receipt.
        return None

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")
        parser.add_argument("--worker-id", default=socket.gethostname())

    def handle(self, *args, **options):
        worker_id = options["worker_id"]
        # Never advertise a newly edited on-disk policy as this process's code.
        # Deployment must restart workers with immutable, reviewed artifacts.
        startup_fingerprint = configured_fingerprint()

        numpy_ready = False

        def health(ready):
            WorkerHealth.objects.update_or_create(
                id=worker_id,
                defaults={
                    "ready": ready,
                    "numpy_ready": ready and numpy_ready,
                    "checked_at": timezone.now(),
                    "fingerprint": startup_fingerprint,
                },
            )

        health(False)
        if not settings.JUDGE_ENABLED:
            raise CommandError("JUDGE_ENABLED is off. No submissions will be executed.")
        try:
            sandbox = configured_sandbox()
            environment = sandbox.preflight()
            receipt = check_receipt(environment)
            recheck = None if options["once"] else self.idle_recheck(sandbox, environment, receipt)
            from judge.numpy_wasi import EVALUATOR, PROFILE

            numpy_ready = environment.get("numpy") == PROFILE and EVALUATOR in environment.get(
                "evaluators", []
            )
            while True:
                if recheck is None:
                    check_receipt(environment)
                else:
                    recheck.check()
                health(True)
                job = claim(startup_fingerprint, numpy_ready=numpy_ready)
                if job:

                    def heartbeat(current_job=job):
                        if not begin_execution(current_job):
                            raise LeaseLost
                        health(True)

                    try:
                        result = evaluate_job(job, sandbox, heartbeat)
                    except LeaseLost:
                        logger.info("judge_result_discarded job=%s reason=lease_lost", job.id)
                    except Exception:
                        # No source, input, raw stderr or environment secrets in logs.
                        logger.error("judge_internal_error job=%s", job.id)
                        finish(
                            job,
                            {"verdict": "internal_error", "label": LABELS["internal_error"]},
                            environment,
                        )
                        raise
                    else:
                        if finish(job, result, environment):
                            logger.info(
                                "judge_finished job=%s verdict=%s", job.id, result["verdict"]
                            )
                        else:
                            logger.info("judge_result_discarded job=%s reason=lease_lost", job.id)
                elif recheck is not None:
                    recheck.run_if_due()
                if options["once"]:
                    return
                time.sleep(1)
        except (SandboxUnavailable, ValueError, OSError) as exc:
            raise CommandError(str(exc)) from exc
        finally:
            health(False)
