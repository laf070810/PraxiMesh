"""Queue expiry for the Web process of a standalone Compose installation."""

from contextlib import closing
from threading import Event, Thread

from gunicorn.workers.gthread import ThreadWorker


def expire_while_serving(stopped, log):
    # Gunicorn also imports the worker class in its master, before Django starts.
    from django.core.management.base import CommandError
    from django.db import DatabaseError, connection

    from core.management.commands.judge_admission import database_action
    from core.queue import expire_jobs

    while not stopped.is_set():
        try:
            # This thread owns its connection, including after a timeout or DB restart.
            with closing(connection):
                database_action(expire_jobs, 5)
        except (CommandError, DatabaseError) as error:
            log.warning("Could not expire overdue Compose submissions (%s).", type(error).__name__)
        stopped.wait(60)


class ComposeWebWorker(ThreadWorker):
    def run(self):
        stopped = Event()
        Thread(
            target=expire_while_serving,
            args=(stopped, self.log),
            name="compose-queue-expiry",
            daemon=True,
        ).start()
        try:
            super().run()
        finally:
            stopped.set()
