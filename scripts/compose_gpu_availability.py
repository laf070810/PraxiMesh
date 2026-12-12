"""Operator-selected physical GPU checks for standalone Compose, never a reservation."""

import os
import re
import subprocess
import time


class GPUAvailabilityError(ValueError):
    """Only fixed operator-facing messages, never device or scheduler output."""


def add_gpu_wait(parser):
    parser.add_argument(
        "--wait-gpu",
        type=int,
        default=0,
        metavar="SECONDS",
        help="Wait in the foreground for the selected GPU. Default: one observation.",
    )
    parser.add_argument(
        "--slurm-idle",
        action="store_true",
        help="Also require no Slurm jobs and zero GPU allocations on this entire node.",
    )


def validate_wait(options):
    wait = getattr(options, "wait_gpu", 0)
    if type(wait) is not int or not 0 <= wait <= 86400:
        raise GPUAvailabilityError("Choose --wait-gpu from 0 to 86400 seconds.")
    if (wait or getattr(options, "slurm_idle", False)) and not options.gpu:
        raise GPUAvailabilityError("GPU idle checks require an explicit --gpu selection.")


def slurm_idle():
    host = os.uname().nodename.split(".")[0]
    if not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]*", host):
        raise GPUAvailabilityError("Cannot identify the local Slurm node.")

    def query(*args):
        try:
            result = subprocess.run(
                args,
                capture_output=True,
                text=True,
                timeout=5,
                check=True,
                env={**os.environ, "LC_ALL": "C"},
            )
        except (OSError, subprocess.SubprocessError, UnicodeError):
            raise GPUAvailabilityError("Could not verify the local Slurm allocation.") from None
        if result.stderr.strip():
            raise GPUAvailabilityError("Slurm reported a diagnostic. Check the local node.")
        return result.stdout

    fields = query("scontrol", "show", "node", host, "-do").split()
    names = [f for f in fields if f.startswith("NodeName=")]
    usage = [f for f in fields if f.startswith("GresUsed=")]
    if (
        names != ["NodeName=" + host]
        or len(usage) != 1
        or not re.fullmatch(r"GresUsed=gpu:(?:0|[1-9][0-9]*(?:\(IDX:[0-9,-]+\))?)", usage[0])
    ):
        raise GPUAvailabilityError("Expected a single local Slurm node with GPU accounting.")
    return usage == ["GresUsed=gpu:0"] and not query("squeue", "-h", "-w", host, "-o", "%i").strip()


def wait_for_idle(device, release, *, seconds=0, slurm=False):
    from scripts.compose_gpu_selection import GPUOccupied, idle_observer

    end = time.monotonic() + seconds
    while True:
        if not slurm or slurm_idle():
            try:
                observed = idle_observer(device, release)
            except GPUOccupied:
                reason = "The selected GPU has external processes."
            else:
                if seconds and time.monotonic() >= end:
                    raise GPUAvailabilityError("The GPU idle observation exceeded the wait limit.")
                return observed
        else:
            reason = "Slurm has not confirmed an idle node."
        remaining = end - time.monotonic()
        if remaining <= 0:
            raise GPUAvailabilityError(reason + " Leave existing jobs running and retry when idle.")
        time.sleep(min(5, remaining))
        if time.monotonic() >= end:
            raise GPUAvailabilityError(reason + " GPU wait expired. No jobs were stopped.")
