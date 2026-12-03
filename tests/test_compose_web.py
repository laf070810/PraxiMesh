"""Standalone Compose serves HTTP and expires abandoned queue entries independently."""

from threading import Event
from unittest.mock import Mock

from django import db
from django.core.management.base import CommandError
from gunicorn.workers.gthread import ThreadWorker

from core import compose_web, queue
from core.management.commands import judge_admission


def test_queue_expiration_releases_connection_and_retries(monkeypatch):
    stopped = Event()
    connection = Mock()
    log = Mock()
    attempts = []

    def database_action(action, timeout):
        assert action is queue.expire_jobs and 0 < timeout < 60
        attempts.append(action)
        if len(attempts) == 1:
            raise CommandError("private database details")

    def next_minute(seconds):
        assert seconds == 60 and connection.close.call_count == len(attempts)
        if len(attempts) == 2:
            stopped.set()

    monkeypatch.setattr(db, "connection", connection)
    monkeypatch.setattr(judge_admission, "database_action", database_action)
    monkeypatch.setattr(stopped, "wait", next_minute)
    compose_web.expire_while_serving(stopped, log)
    assert len(attempts) == 2
    log.warning.assert_called_once()
    assert "private database details" not in str(log.warning.call_args)


def test_thread_follows_the_serving_worker_lifetime(monkeypatch):
    ready = Event()
    finished = Event()
    worker = object.__new__(compose_web.ComposeWebWorker)
    worker.log = Mock()

    def sweep(stopped, log):
        assert log is worker.log
        ready.set()
        if stopped.wait(5):
            finished.set()

    def serve(process):
        assert process is worker and ready.wait(5) and not finished.is_set()

    monkeypatch.setattr(compose_web, "expire_while_serving", sweep)
    monkeypatch.setattr(ThreadWorker, "run", serve)
    worker.run()
    assert finished.wait(5)
