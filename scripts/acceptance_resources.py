"""Guard temporary resources owned by a single acceptance run."""

import signal
from contextlib import ExitStack, contextmanager


@contextmanager
def acceptance_resources():
    """Defer termination across creation and cleanup, not across long browser checks."""
    stopping = False
    testing = False

    def checkpoint(*, ready=False):
        nonlocal testing
        testing = ready
        if stopping:
            raise SystemExit(128 + signal.SIGTERM)

    def terminate(signum, frame):
        nonlocal stopping
        if stopping:
            return
        stopping = True
        if testing:
            raise SystemExit(128 + signum)

    previous = signal.signal(signal.SIGTERM, terminate)
    try:
        with ExitStack() as resources:
            try:
                yield resources, checkpoint
            finally:
                # Let all registered callbacks run, including when a second
                # SIGTERM arrives while the logs or database are being closed.
                testing = False
        checkpoint()
    finally:
        signal.signal(signal.SIGTERM, previous)
