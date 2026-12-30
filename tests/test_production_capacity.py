"""Exercise the HTTPS measurement logic without creating any jobs or services."""

import json
import uuid
from collections import Counter
from contextlib import nullcontext
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts import production_acceptance as check


@pytest.mark.parametrize("ready", [False, True])
@pytest.mark.parametrize("defect", [None, "editor", "stale", "ignored", "cached", "wrong"])
def test_practice_filter_requires_exactly_the_matching_list(ready, defect):
    def read(path):
        if path == "/problems/sum-positive/readiness/":
            return 200, {}, json.dumps({"available": not ready if defect == "editor" else ready})
        assert path.startswith("/practice/?q=sum-positive&supported=1&ready=")
        selected = path.endswith("1")
        headers = {} if defect == "cached" else {"Cache-Control": "no-store"}
        body = b'<select name="ready"></select>'
        if selected == (not ready if defect == "stale" else ready) or defect == "ignored":
            body += b'<a class="problem-row" href="/problems/sum-positive/">'
        if defect == "wrong":
            body = body.replace(b"sum-positive", b"another")
        return 200, headers, body

    with pytest.raises(AssertionError) if defect else nullcontext():
        check.check_practice_readiness(SimpleNamespace(request=read), ready=ready)


@pytest.mark.parametrize(
    "cohort,readers,requests,accounts,first,timeout",
    [(check.STANDARD, 8, 160, 6, 0, 60), (check.CAPACITY, 16, 320, 12, 6, 120)],
)
def test_each_load_uses_the_same_page_mix(
    monkeypatch, cohort, readers, requests, accounts, first, timeout
):
    visits = []

    def read(self, path):
        visits.append(path)
        body = b'<main id="main">'
        if "project=" in path:
            body += b'<a class="problem-row" href="/problems/sensor-analysis-report/">'
        return 200, {}, body

    monkeypatch.setattr(check.Client, "request", read)
    report = check.browse("https://127.0.0.1", None, cohort)
    assert report["clients"] == readers
    assert report["requests"] == len(visits) == requests
    assert len(set(visits)) == 4
    assert set(Counter(visits).values()) == {requests // 4}
    assert report["project_filter"]["requests"] == requests // 4
    assert (cohort.accounts, cohort.first_account, cohort.timeout_seconds) == (
        accounts,
        first,
        timeout,
    )


def test_standard_latency_target_still_fails_at_one_second(monkeypatch):
    page = b'<main id="main"><a class="problem-row" href="/problems/sensor-analysis-report/">'
    monkeypatch.setattr(check.Client, "request", lambda self, path: (200, {}, page))
    monkeypatch.setattr(check, "percentiles", lambda values: {"p95": 1.0})
    with pytest.raises(AssertionError):
        check.browse("https://127.0.0.1", None)
    assert check.browse("https://127.0.0.1", None, check.CAPACITY)["latency_seconds"]["p95"] == 1


@pytest.mark.parametrize("before,after", [(12, 11), (1, 0), (0, 0)])
def test_busy_browse_checks_only_this_batch(monkeypatch, before, after):
    ids = [uuid.uuid4() for _ in range(12)]
    connection = Mock()
    connection.execute.return_value.fetchone.side_effect = [(before,), (after,)]
    monkeypatch.setattr(check.psycopg, "connect", lambda *a, **kw: nullcontext(connection))
    browse = Mock(return_value={})
    monkeypatch.setattr(check, "browse", browse)

    def run():
        return check.browse_during_jobs(None, None, check.CAPACITY, "fixture", list(map(str, ids)))

    if not before:
        with pytest.raises(AssertionError, match="emptied"):
            run()
        browse.assert_not_called()
    else:
        assert run() == {"unfinished_before": before, "unfinished_after": after}
        assert connection.execute.call_count == 2
        for call in connection.execute.call_args_list:
            assert call.args[1] == (ids,)


def response(status, verdict=""):
    return 200, {}, json.dumps({"status": status, "verdict": verdict}).encode()


def test_results_are_timed_until_the_last_client_receives_a_pass(monkeypatch):
    now = 10.0

    def advance(seconds):
        nonlocal now
        now += seconds

    monkeypatch.setattr(check, "time", SimpleNamespace(monotonic=lambda: now, sleep=advance))
    first, second = Mock(), Mock()
    first.request.return_value = response("finished", "accepted")
    second.request.side_effect = [
        response("queued"),
        response("running"),
        response("finished", "accepted"),
    ]
    assert check.wait_for_results([first, second], ["one", "two"], 9.0, 60) == 2.0
    first.request.assert_called_once_with("/api/submissions/one/")
    assert second.request.call_count == 3


@pytest.mark.parametrize("delay,verdict", [(60.01, "accepted"), (2, "wrong_answer")])
def test_a_late_pass_or_an_incorrect_result_cannot_count_as_success(monkeypatch, delay, verdict):
    clock = SimpleNamespace(monotonic=lambda: 0)
    monkeypatch.setattr(check, "time", clock)

    def slow_result(path):
        clock.monotonic = lambda: delay
        return response("finished", verdict)

    client = SimpleNamespace(request=slow_result)
    with pytest.raises(AssertionError):
        check.wait_for_results([client], ["one"], 0, 60)


def test_load_form_uses_page_keys_only_when_selected():
    client = check.Client("https://127.0.0.1", None)
    client.version = "1"
    client.draft_revision = "abc"
    client.submission_key = str(uuid.uuid4())
    client.request = Mock(return_value=(202, {}, b'{"id":"job"}'))
    client.submit_form("example")
    assert client.request.call_args.args[1]["draft_revision"] == "abc"
    assert client.request.call_args.args[1]["submission_key"] == client.submission_key
    # The same client is used to check older frozen releases.
    client.submit("example")
    assert "draft_revision" not in client.request.call_args.args[1]
    assert "submission_key" not in client.request.call_args.args[1]


@pytest.mark.parametrize("fault", [None, "extra", "draft", "budget", "missing_key", "new_job"])
def test_retry_check_requires_the_same_job_quota_and_draft(monkeypatch, fault):
    job, key = uuid.uuid4(), uuid.uuid4()
    client = Mock(submission_key=str(key))
    client.submit_form.return_value = (
        200,
        {"id": str(uuid.uuid4() if fault == "new_job" else job)},
    )
    row = (job, None if fault == "missing_key" else key, "cpu", "day", "consumed", 6, 1, True)
    after = {
        "extra": [row, row],
        "draft": [(*row[:6], 2, True)],
        "budget": [(*row[:5], 12, 1, True)],
    }.get(fault, [row])
    db = Mock()
    db.execute.return_value.fetchall.side_effect = [[row], after]
    monkeypatch.setattr(check.psycopg, "connect", lambda url: nullcontext(db))
    if fault:
        with pytest.raises(AssertionError):
            check.check_retries([client], [str(job)], "example", "owned")
    else:
        assert check.check_retries([client], [str(job)], "example", "owned") == 1
        client.submit_form.assert_called_once_with("example")


def test_private_results_match_the_database_by_job_id_and_to_the_millisecond():
    def client(queue, processing, total):
        fields = "".join(f"<dd>{value} s</dd>" for value in (queue, processing, total))
        body = f'<dl class="submission-timing">{fields}</dl>'.encode()
        return SimpleNamespace(
            request=Mock(return_value=(200, {"Cache-Control": "no-store"}, body))
        )

    times = {
        "last": (Decimal("9.9996"), Decimal("0.0007"), Decimal("10.0003")),
        "first": (Decimal("0.1250"), Decimal("3.0002"), Decimal("3.1252")),
    }
    first = client("0.125", "3.000", "3.125")
    last = client("10.000", "0.000", "10.000")
    check.check_wait_times([first, last], ["first", "last"], times)
    assert first.request.call_args.args[0] == "/submissions/first/"
    assert last.request.call_args.args[0] == "/submissions/last/"
    for mismatch in (
        first,
        client("10.000", "0.001", "10.000"),
        client("9.999", "0.001", "10.000"),
    ):
        with pytest.raises(AssertionError):
            check.check_wait_times([mismatch], ["last"], times)
