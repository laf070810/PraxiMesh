"""Exercise a disposable loopback TLS deployment with PostgreSQL and real WASI.

Requires Docker, OpenSSL, the pinned Caddy executable, browser/judge dependencies,
Chromium and an explicitly configured verified WASI bundle. No system trust or
shared service configuration is changed. Credentials and private keys are temporary.
"""

import argparse
import base64
import hashlib
import http.client
import http.cookiejar
import json
import os
import platform
import re
import secrets
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from threading import Barrier
from typing import NamedTuple

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.browser_acceptance import (  # noqa: E402
    begin_browser_cohort,
    bootstrap_moderator,
    cleanup_moderator,
)
from scripts.deploy_database import (  # noqa: E402
    web_read_tables,
    web_write_tables,
    worker_privileges,
)
from scripts.deploy_web import available_loopback_port as port  # noqa: E402
from scripts.latency import percentiles  # noqa: E402
from scripts.release import NUMERICAL_CPU_STARTUP_SECONDS  # noqa: E402

POSTGRES = (
    "postgres:17-alpine@sha256:e4cb93687b062cd25a0e8f672d85a7708235009d70d31f8a7698d9370092a9c4"
)


class Cohort(NamedTuple):
    readers: int
    accounts: int
    first_account: int
    timeout_seconds: int


STANDARD = Cohort(readers=8, accounts=6, first_account=0, timeout_seconds=60)
CAPACITY = Cohort(readers=16, accounts=12, first_account=STANDARD.accounts, timeout_seconds=120)


def run(*command, env=None, timeout=120, **kwargs):
    try:
        return subprocess.run(
            command, cwd=ROOT, env=env, check=True, capture_output=True, timeout=timeout, **kwargs
        ).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        # These commands never place credentials in argv or normal output.
        (ROOT / "test-results").mkdir(exist_ok=True)
        (ROOT / "test-results/production-command-failure.log").write_bytes(
            (error.stdout or b"") + (error.stderr or b"")
        )
        raise


def browser_journey(script, temporary, *, env, timeout=120):
    """Preserve a failed child's source location without copying its output into CI."""
    from scripts.ci_diagnostics import attach_browser_failure_line

    marker = temporary / (Path(script).stem + ".line")
    try:
        return run(
            sys.executable,
            script,
            env=dict(env, PRAXIMESH_BROWSER_FAILURE_LINE=str(marker)),
            timeout=timeout,
        )
    except subprocess.CalledProcessError as error:
        attach_browser_failure_line(error, marker)
        raise


def stop(process):
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=3)


def start(stack, command, env, log):
    stream = stack.enter_context(log.open("w"))
    process = subprocess.Popen(
        command,
        cwd=ROOT,
        env=env,
        stdout=stream,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    stack.callback(stop, process)
    return process


def _generate_test_key(path):
    run(
        "openssl",
        "genpkey",
        "-algorithm",
        "EC",
        "-pkeyopt",
        "ec_paramgen_curve:P-256",
        "-out",
        str(path),
    )
    path.chmod(0o600)


def issue_test_certificate(directory, authority):
    cert, key = directory / "server.pem", directory / "server.key"
    request = directory / "server.csr"
    extensions = directory / "server.ext"
    extensions.write_text(
        "subjectAltName=DNS:localhost,IP:127.0.0.1\nbasicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n"
    )
    _generate_test_key(key)
    run("openssl", "req", "-new", "-key", str(key), "-out", str(request), "-subj", "/CN=localhost")
    run(
        "openssl",
        "x509",
        "-req",
        "-in",
        str(request),
        "-CA",
        str(authority / "ca.pem"),
        "-CAkey",
        str(authority / "ca.key"),
        "-CAcreateserial",
        "-days",
        "1",
        "-extfile",
        str(extensions),
        "-out",
        str(cert),
    )
    public_key = run("openssl", "x509", "-in", str(cert), "-pubkey", "-noout")
    der = run("openssl", "pkey", "-pubin", "-outform", "DER", input=public_key)
    pin = base64.b64encode(hashlib.sha256(der).digest()).decode()
    return cert, key, pin


def pki(directory):
    ca, ca_key = directory / "ca.pem", directory / "ca.key"
    _generate_test_key(ca_key)
    run(
        "openssl",
        "req",
        "-new",
        "-x509",
        "-key",
        str(ca_key),
        "-out",
        str(ca),
        "-days",
        "1",
        "-subj",
        "/CN=PraxiMesh ephemeral acceptance CA",
        "-addext",
        "basicConstraints=critical,CA:TRUE",
        "-addext",
        "keyUsage=critical,keyCertSign",
    )
    cert, key, pin = issue_test_certificate(directory, directory)
    context = ssl.create_default_context(cafile=str(ca))
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return cert, key, pin, context


class SourceHTTPSHandler(urllib.request.HTTPSHandler):
    """Bind actual loopback clients without trusting a caller-supplied IP header."""

    def __init__(self, context, address):
        super().__init__(context=context)
        self.address = address

    def https_open(self, request):
        return self.do_open(
            partial(http.client.HTTPSConnection, source_address=(self.address, 0)),
            request,
            context=self._context,
            check_hostname=self._check_hostname,
        )


class SubmissionResponseError(ValueError):
    """Describe an unexpected response without including headers, payloads or URLs."""

    def __init__(self, status, content_type, has_body):
        media = content_type.partition(";")[0].strip().lower()
        kind = {"application/json": "JSON", "text/html": "HTML", "text/plain": "plain text"}.get(
            media, "other"
        )
        if not has_body:
            kind = "empty"
        self.public_description = (
            f"The submission endpoint returned HTTP {int(status)}. "
            f"The {kind} response could not be decoded as JSON."
        )
        super().__init__(self.public_description)


class Client:
    def __init__(self, base, context, *, source_address=None):
        self.base = base
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            SourceHTTPSHandler(context, source_address)
            if source_address
            else urllib.request.HTTPSHandler(context=context),
            urllib.request.HTTPCookieProcessor(self.cookies),
        )

    def request(self, path, data=None, headers=None):
        headers = dict(headers or {})
        if isinstance(data, dict):
            data = urllib.parse.urlencode(data).encode()
            headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
        if data is not None:
            headers.setdefault("Origin", self.base)
            headers.setdefault("Referer", self.base + path)
            token = next(
                (cookie.value for cookie in self.cookies if cookie.name == "csrftoken"), ""
            )
            headers.setdefault("X-CSRFToken", token)
        request = urllib.request.Request(self.base + path, data=data, headers=headers)
        try:
            response = self.opener.open(request, timeout=15)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, response.headers, response.read()

    def login(self, username, password):
        assert self.request("/accounts/login/")[0] == 200
        assert (
            self.request("/accounts/login/", {"username": username, "password": password})[0] == 200
        )
        assert any(cookie.name == "sessionid" for cookie in self.cookies)
        status, _, body = self.request("/problems/sum-positive/")
        assert status == 200
        self.version = re.search(rb'name="version" value="([0-9]+)"', body).group(1).decode()
        revision = re.search(rb'name="draft_revision" value="([0-9a-f]+)"', body)
        self.draft_revision = revision.group(1).decode() if revision else None
        key = re.search(rb'name="submission_key" value="([0-9a-f-]+)"', body)
        self.submission_key = key.group(1).decode() if key else None

    def submit(self, source, *, draft_revision=None, submission_key=None):
        fields = {"source": source, "version": self.version, "mode": "submit"}
        if draft_revision is not None:
            fields["draft_revision"] = draft_revision
        if submission_key is not None:
            fields["submission_key"] = submission_key
        status, headers, body = self.request(
            "/problems/sum-positive/submit/",
            fields,
            {"Accept": "application/json"},
        )
        try:
            payload = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise SubmissionResponseError(
                status, headers.get("Content-Type", ""), bool(body.strip())
            ) from None
        return status, payload

    def submit_form(self, source):
        assert self.draft_revision and self.submission_key
        return self.submit(
            source, draft_revision=self.draft_revision, submission_key=self.submission_key
        )


def check_practice_readiness(client, *, ready):
    """Compare both filtered lists with the editor on the same published exercise."""
    status, _, body = client.request("/problems/sum-positive/readiness/")
    assert status == 200 and json.loads(body)["available"] is ready
    for selected in (True, False):
        path = f"/practice/?q=sum-positive&supported=1&ready={int(selected)}"
        status, headers, body = client.request(path)
        assert status == 200 and "no-store" in headers.get("Cache-Control", "")
        assert b'<select name="ready">' in body
        expected = int(selected == ready)
        assert body.count(b'class="problem-row"') == expected
        assert body.count(b'href="/problems/sum-positive/"') == expected


def database_roles(owner_url, web_password, worker_password):
    with psycopg.connect(owner_url, autocommit=True) as connection:
        connection.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        for name, password in [
            ("acceptance_web", web_password),
            ("acceptance_judge", worker_password),
        ]:
            connection.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(name), sql.Literal(password)
                )
            )
            connection.execute(
                sql.SQL("GRANT CONNECT ON DATABASE praximesh_test TO {}").format(
                    sql.Identifier(name)
                )
            )
            connection.execute(
                sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(name))
            )
        connection.execute(
            sql.SQL("GRANT SELECT ON {} TO acceptance_web").format(
                sql.SQL(", ").join(map(sql.Identifier, web_read_tables(connection)))
            )
        )
        connection.execute(
            sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON {} TO acceptance_web").format(
                sql.SQL(", ").join(map(sql.Identifier, web_write_tables(connection)))
            )
        )
        connection.execute(
            "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO acceptance_web"
        )
        for table, privileges in worker_privileges(connection).items():
            connection.execute(
                sql.SQL("GRANT {} ON {} TO acceptance_judge").format(
                    sql.SQL(privileges), sql.Identifier(table)
                )
            )


def denied(url, statement):
    with psycopg.connect(url, autocommit=True) as connection:
        try:
            connection.execute(statement)
        except psycopg.errors.InsufficientPrivilege:
            return
    raise AssertionError("Database role exceeded its privileges")


def transport_checks(base, http_port, backend_port, context):
    client = Client(base, context)
    for path in ["/", "/practice/", "/static/app.css", "/static/app.js"]:
        status, headers, _ = client.request(path)
        assert status == 200
        assert "max-age=31536000" in headers["Strict-Transport-Security"]
        assert headers["X-Content-Type-Options"] == "nosniff"
    status, headers, _ = client.request(
        "/", headers={"X-Forwarded-Proto": "http,https", "X-Real-IP": "192.0.2.1"}
    )
    assert status == 200 and "max-age=" in headers["Strict-Transport-Security"]
    assert "script-src 'self'" in headers["Content-Security-Policy"]
    with closing(http.client.HTTPConnection("127.0.0.1", http_port, timeout=5)) as connection:
        connection.request("GET", "/practice/?q=test")
        response = connection.getresponse()
        assert (
            response.status in {301, 308}
            and response.getheader("Location") == base + "/practice/?q=test"
        )
        response.read()
    with closing(
        http.client.HTTPConnection(
            "127.0.0.1", backend_port, timeout=5, source_address=("127.0.0.2", 0)
        )
    ) as connection:
        connection.request(
            "GET",
            "/health/",
            headers={
                "Host": urllib.parse.urlsplit(base).netloc,
                "X-Forwarded-Proto": "https",
                "X-Forwarded-SSL": "on",
            },
        )
        response = connection.getresponse()
        assert response.status == 301
        response.read()
    tls_port = urllib.parse.urlsplit(base).port
    # A second POST on an upstream socket expiring in Gunicorn can get a 502.
    # Check the two connections independently, without retrying writes.
    with closing(http.client.HTTPConnection("127.0.0.1", backend_port, timeout=5)) as upstream:
        upstream.request(
            "GET",
            "/health/",
            headers={
                "Host": urllib.parse.urlsplit(base).netloc,
                "X-Forwarded-Proto": "https",
                "Connection": "keep-alive",
            },
        )
        response = upstream.getresponse()
        assert response.status == 200 and response.will_close
        assert response.getheader("Connection", "").lower() == "close"
        response.read()
    with closing(
        http.client.HTTPSConnection("127.0.0.1", tls_port, timeout=5, context=context)
    ) as downstream:
        downstream.connect()
        channel = downstream.sock
        for path in ("/health/", "/practice/"):
            downstream.request("GET", path)
            response = downstream.getresponse()
            assert response.status == 200
            response.read()
            assert downstream.sock is channel and channel is not None
    with socket.create_connection(("127.0.0.1", tls_port), timeout=5) as connection:
        with context.wrap_socket(connection, server_hostname="localhost") as secure:
            protocol = secure.version()
            assert protocol in {"TLSv1.2", "TLSv1.3"}
    rejections = {}
    for rejected_context, hostname, expected_error in [
        (ssl.create_default_context(), "localhost", ssl.SSLCertVerificationError),
        (context, "wrong.example.invalid", ssl.SSLError),
    ]:
        try:
            with socket.create_connection(("127.0.0.1", tls_port), timeout=5) as connection:
                with rejected_context.wrap_socket(connection, server_hostname=hostname):
                    pass
        except expected_error as error:
            rejections[hostname] = type(error).__name__
        else:
            raise AssertionError("Invalid TLS peer unexpectedly accepted")
    status, _, body = client.request("/", headers={"Host": "wrong.example.invalid"})
    # An unmatched Caddy site can return an empty 200 without contacting upstream.
    assert status in {400, 404, 421} or (status == 200 and not body)
    with closing(http.client.HTTPConnection("127.0.0.1", backend_port, timeout=5)) as connection:
        connection.request(
            "GET", "/", headers={"Host": "wrong.example.invalid", "X-Forwarded-Proto": "https"}
        )
        response = connection.getresponse()
        assert response.status == 400
        response.read()
    assert client.request("/accounts/login/", {"padding": "x" * 110000})[0] == 413
    status, _, body = client.request("/missing-acceptance-page/")
    assert status == 404 and b"Traceback" not in body and b"DEBUG" not in body
    return {
        "tls_protocol": protocol,
        "verified_private_ca": True,
        "hostname_check_enabled": context.check_hostname,
        "negative_tls_errors": rejections,
        "invalid_tls_rejected": True,
        "http_redirect": True,
        "upstream_connection_closed": True,
        "client_tls_connection_reused": True,
        "forwarded_headers": True,
        "request_body_limit": True,
        "production_404": True,
    }


def browse(base, context, cohort=STANDARD):
    project = "/practice/?project=sensor-analysis&evaluator=python-stdio-v1"
    paths = ["/", "/practice/", "/learn/python-to-numerical/", project]
    requests = cohort.readers * 20
    ready = Barrier(cohort.readers, timeout=15)

    def one(index):
        path = paths[index % len(paths)]
        if index < cohort.readers:
            ready.wait()
        begin = time.monotonic()
        status, _, body = Client(base, context).request(path)
        assert status == 200 and b'<main id="main"' in body
        if path == project:
            assert body.count(b'class="problem-row"') == 1
            assert b'href="/problems/sensor-analysis-report/"' in body
        return time.monotonic() - begin

    begin = time.monotonic()
    with ThreadPoolExecutor(max_workers=cohort.readers) as pool:
        timings = list(pool.map(one, range(requests)))
    duration = time.monotonic() - begin
    project_timings = timings[paths.index(project) :: len(paths)]
    summary = {
        "requests": requests,
        "clients": cohort.readers,
        "errors": 0,
        "seconds": round(duration, 3),
        "requests_per_second": round(requests / duration, 2),
        "latency_seconds": percentiles(timings),
        "project_filter": {
            "requests": len(project_timings),
            "latency_seconds": percentiles(project_timings),
        },
    }
    if cohort == STANDARD:
        assert summary["latency_seconds"]["p95"] < 1, summary
    return summary


def browse_practice_records(clients, jobs):
    """One signed-in client per account, each with a different real submission."""
    pages = {
        "overview": "/learning/",
        "domain": "/learning/progress/programming/?state=completed",
        "concept": "/learning/progress/functions/?state=completed",
    }
    assert len(clients) == len(jobs) == len(set(jobs))

    def check(account):
        client, own_id = account
        samples = {key: [] for key in pages}
        for language in ("zh-hans", "en"):
            for key, path in pages.items():
                begin = time.monotonic()
                status, headers, body = client.request(path, headers={"Accept-Language": language})
                samples[key].append(time.monotonic() - begin)
                assert status == 200 and headers.get("Cache-Control") == "no-store"
                assert f'<html lang="{language}">'.encode() in body
                if key == "overview":
                    assert b'href="/learning/progress/functions/"' in body
                else:
                    assert body.count(b'data-exercise="sum-positive"') == 1
                    assert f'href="/submissions/{own_id}/"'.encode() in body
                assert all(other.encode() not in body for other in jobs if other != own_id)
        return samples

    with ThreadPoolExecutor(max_workers=len(clients)) as pool:
        samples = list(pool.map(check, zip(clients, jobs, strict=True)))
    return {
        "clients": len(clients),
        "requests": sum(len(times) for sample in samples for times in sample.values()),
        "latency_seconds": {
            key: percentiles([elapsed for sample in samples for elapsed in sample[key]])
            for key in pages
        },
    }


def browse_during_jobs(base, context, cohort, owner_url, jobs):
    with psycopg.connect(owner_url, autocommit=True) as connection:

        def unfinished():
            return connection.execute(
                "SELECT count(*) FROM core_submission WHERE id = ANY(%s) "
                "AND status IN ('queued', 'running')",
                ([uuid.UUID(job) for job in jobs],),
            ).fetchone()[0]

        before = unfinished()
        assert before > 0, "The queue had emptied before the browsing measurement"
        summary = browse(base, context, cohort)
        summary["unfinished_before"] = before
        summary["unfinished_after"] = unfinished()
        return summary


def wait_for_results(clients, jobs, begin, timeout):
    pending = set(range(len(clients)))
    deadline = begin + timeout
    while pending:
        for index in tuple(pending):
            status, _, body = clients[index].request(f"/api/submissions/{jobs[index]}/")
            assert status == 200
            result = json.loads(body)
            if time.monotonic() > deadline:
                raise AssertionError(f"Submission results exceeded {timeout} seconds")
            if result["status"] == "finished":
                assert result["verdict"] == "accepted"
                pending.remove(index)
        if pending:
            time.sleep(0.5)
    return round(time.monotonic() - begin, 3)


def check_wait_times(clients, jobs, intervals):
    """Compare the private page with the database, including the last job in the queue."""
    for client, job in zip(clients, jobs, strict=True):
        status, headers, body = client.request(
            f"/submissions/{job}/", headers={"Accept-Language": "en"}
        )
        assert status == 200 and headers.get("Cache-Control") == "no-store"
        panel = re.search(rb'<dl class="submission-timing">(.+?)</dl>', body, re.DOTALL)
        assert panel
        values = re.findall(rb"<dd>([0-9]+\.[0-9]{3}) s</dd>", panel[1])
        queue, processing, total = (int(value.replace(b".", b"")) for value in values)
        queued, _, elapsed = intervals[job]
        assert queue == round(queued * 1000) and total == round(elapsed * 1000)
        assert queue + processing == total


def check_retries(clients, jobs, source, owner_url):
    """Retry after timing the burst and compare all jobs of the participating accounts."""
    ids = [uuid.UUID(job) for job in jobs]

    def records():
        with psycopg.connect(owner_url) as connection:
            return connection.execute(
                "SELECT s.id, r.key, s.budget_policy, s.budget_day, s.budget_state, "
                "s.budget_units, d.updated_at, d.source = s.source AND s.source = %s "
                "FROM core_submission s "
                "LEFT JOIN practice_api_submissionrequest r ON r.submission_id=s.id "
                "AND r.user_id=s.user_id "
                "LEFT JOIN core_draft d ON d.user_id=s.user_id AND d.version_id=s.version_id "
                "WHERE s.user_id IN (SELECT user_id FROM core_submission WHERE id=ANY(%s)) "
                "ORDER BY s.id",
                (source, ids),
            ).fetchall()

    before = records()
    assert len(before) == len(ids)
    assert all(
        matches and state == "consumed" and units > 0
        for _, _, _, _, state, units, _, matches in before
    )
    assert {(job_id, key) for job_id, key, *_ in before} == {
        (identifier, uuid.UUID(client.submission_key))
        for identifier, client in zip(ids, clients, strict=True)
    }
    for client, job in zip(clients, jobs, strict=True):
        status, body = client.submit_form(source)
        assert status == 200 and body["id"] == job
    assert records() == before
    return len(before)


def load_jobs(base, context, password, owner_url, cohort=STANDARD):
    # Browser journeys share 127.0.0.1. Use another real client address for the
    # load cohort so account setup does not exhaust that cohort's existing quota.
    clients = [Client(base, context, source_address="127.0.0.2") for _ in range(cohort.accounts)]
    for index, client in enumerate(clients, start=cohort.first_account):
        client.login(f"acceptance-load-{index}", password)
        assert client.draft_revision and client.submission_key
    source = "def solve(values):\n    return sum(x for x in values if x > 0)\n"
    ready = Barrier(cohort.accounts, timeout=15)

    def submit(client):
        ready.wait()
        return client.submit_form(source)

    begin = time.monotonic()
    with ThreadPoolExecutor(max_workers=cohort.accounts) as pool:
        submitted = list(pool.map(submit, clients))
        assert all(status == 202 for status, _ in submitted), [status for status, _ in submitted]
        jobs = [body["id"] for _, body in submitted]
        assert len(set(jobs)) == cohort.accounts
        assert all(
            body["draft_revision"] and body["draft_revision"] != client.draft_revision
            for client, (_, body) in zip(clients, submitted, strict=True)
        )
        assert clients[0].request(f"/api/submissions/{jobs[1]}/")[0] == 404
        # Keep observing results while independent readers exercise the catalog.
        reading = pool.submit(browse_during_jobs, base, context, cohort, owner_url, jobs)
        elapsed = wait_for_results(clients, jobs, begin, cohort.timeout_seconds)
        during_judge = reading.result()
    with psycopg.connect(owner_url) as connection:
        rows = connection.execute(
            "SELECT s.id, EXTRACT(EPOCH FROM s.started_at-s.created_at), "
            "EXTRACT(EPOCH FROM s.finished_at-s.started_at), "
            "EXTRACT(EPOCH FROM s.finished_at-s.created_at) FROM core_submission s "
            "JOIN core_draft d ON d.user_id=s.user_id AND d.version_id=s.version_id "
            "WHERE s.id = ANY(%s) AND s.mode='submit' AND s.status='finished' "
            "AND s.verdict='accepted' AND s.budget_state='consumed' "
            "AND d.source=s.source AND s.source=%s",
            ([uuid.UUID(job) for job in jobs], source),
        ).fetchall()
    intervals = {str(identifier): times for identifier, *times in rows}
    assert len(rows) == len(intervals) == cohort.accounts
    check_wait_times(clients, jobs, intervals)
    summary = {
        "submissions": len(jobs),
        "accounts": len(clients),
        "concurrent_burst": cohort.accounts,
        "accepted": len(rows),
        "last_result_seconds": elapsed,
        "timeout_seconds": cohort.timeout_seconds,
        "workers": 1,
        "case_count_each": next(
            len(problem["tests"])
            for problem in json.loads((ROOT / "content/starter.json").read_text())["problems"]
            if problem["id"] == "sum-positive"
        ),
        "private_timings_verified": len(intervals),
        "editor_retries_verified": check_retries(clients, jobs, source, owner_url),
        "queue_seconds": percentiles([float(row[0]) for row in intervals.values()]),
        "execution_seconds": percentiles([float(row[1]) for row in intervals.values()]),
        "total_seconds": percentiles([float(row[2]) for row in intervals.values()]),
        "cross_account_result_denied": True,
        "practice_records": browse_practice_records(clients, jobs),
    }
    return summary, during_judge, clients[0], source, jobs[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--caddy", type=Path, required=True)
    parser.add_argument(
        "--capacity",
        action="store_true",
        help="Also compare 16 readers and 12 simultaneous submissions on this temporary site",
    )
    options = parser.parse_args()
    account_count = STANDARD.accounts + (CAPACITY.accounts if options.capacity else 0)
    if os.environ.get("JUDGE_BACKEND") != "wasi" or not os.environ.get("JUDGE_WASI_SHA256"):
        parser.error(
            "Set JUDGE_BACKEND=wasi and explicit JUDGE_WASI_BUNDLE / JUDGE_WASI_SHA256 first"
        )
    caddy = options.caddy.resolve()
    caddy_version = run(str(caddy), "version").decode().strip()
    if not caddy_version.startswith("v2.11.7 "):
        parser.error("Use scripts/fetch_caddy.py to fetch the pinned acceptance version")
    artifacts = ROOT / "test-results"
    artifacts.mkdir(exist_ok=True)
    result_path = artifacts / "production-acceptance.json"
    result_path.unlink(missing_ok=True)
    container = "praximesh-production-" + uuid.uuid4().hex[:12]
    with ExitStack() as stack:
        temporary = Path(
            stack.enter_context(tempfile.TemporaryDirectory(prefix="praximesh-production-"))
        )
        cert, key, pin, context = pki(temporary)
        tls_port, http_port, backend_port = port(), port(), port()
        base = f"https://127.0.0.1:{tls_port}"
        owner_password, web_password, worker_password = [
            secrets.token_urlsafe(32) for _ in range(3)
        ]
        password = secrets.token_urlsafe(32)
        env = dict(os.environ, POSTGRES_PASSWORD=owner_password)
        for name in list(env):
            if name.startswith("COACHING_") or name.startswith("BROWSER_COACHING"):
                del env[name]
        print("Starting disposable PostgreSQL and preparing production settings", flush=True)
        stack.callback(lambda: run("docker", "rm", "-f", "--volumes", container))
        run(
            "docker",
            "run",
            "--pull=missing",
            "--rm",
            "--detach",
            "--name",
            container,
            "--memory=512m",
            "--pids-limit=128",
            "--publish",
            f"127.0.0.1:{port()}:5432",
            "--env",
            "POSTGRES_PASSWORD",
            "--env",
            "POSTGRES_DB=praximesh_test",
            POSTGRES,
            env=env,
        )
        db_port = int(
            run("docker", "port", container, "5432/tcp").decode().strip().rsplit(":", 1)[1]
        )
        del env["POSTGRES_PASSWORD"]

        def database_url(user, credential):
            return f"postgresql://{user}:{credential}@127.0.0.1:{db_port}/praximesh_test?sslmode=disable"

        owner_url = database_url("postgres", owner_password)
        web_url = database_url("acceptance_web", web_password)
        worker_url = database_url("acceptance_judge", worker_password)
        deadline = time.monotonic() + 30
        while True:
            try:
                with psycopg.connect(owner_url, connect_timeout=1):
                    break
            except psycopg.OperationalError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.2)
        env.update(
            {
                "PRAXIMESH_MODE": "production",
                "APP_SECRET_KEY": secrets.token_urlsafe(48),
                "APP_ALLOWED_HOSTS": "127.0.0.1,localhost",
                "DATABASE_URL": owner_url,
                "DB_SSLMODE": "disable",
                "TRUST_TLS_PROXY": "1",
                "TRUSTED_PROXY_IPS": "127.0.0.1",
                "CSRF_TRUSTED_ORIGINS": base,
                "APP_STATIC_ROOT": str(temporary / "static"),
                "REGISTRATION_OPEN": "1",
                "JUDGE_ENABLED": "1",
                "JUDGE_RECEIPT": str(temporary / "receipt.json"),
                "BROWSER_URL": base,
                "BROWSER_TEST_SPKI": pin,
                "BROWSER_JUDGE": "1",
                "BROWSER_ACTIVITY_EN": "1",
                "BROWSER_ATTENTION_LAB": "1",
                "BROWSER_INTERACTIVE_TUTORIALS": "1",
                "BROWSER_DOWNLOAD_LESSONS": "1",
                "BROWSER_BACKWARD_LAB": "1",
                "BROWSER_SPECTRUM_LAB": "1",
                "BROWSER_CAUSAL_LAB": "1",
                "BROWSER_DECODER_PROJECT": "1",
                "BROWSER_MINI_GIT": "1",
                "BROWSER_FIT_LAB": "1",
                "BROWSER_HTTP_NOTES": "1",
                "BROWSER_PAGING_LAB": "1",
                "BROWSER_ROVER_LAB": "1",
                "BROWSER_PIXELS_LAB": "1",
                "BROWSER_PINNED_STATEMENT": "1",
                "BROWSER_PATH_PROGRESS": "1",
                "BROWSER_PROJECT_PROGRESS": "1",
                "BROWSER_CONTINUE_DRAFT": "1",
                "BROWSER_SOURCE_DIFF": "1",
                "BROWSER_SUBJECT_PROGRESS": "1",
                "BROWSER_PRACTICE_REVIEW": "1",
                "BROWSER_REVIEW_STEPS": "1",
                "BROWSER_PRACTICE_CALENDAR": "1",
                "BROWSER_PRACTICE_COVERAGE": "1",
                "BROWSER_NOTEBOOK": "1",
                "BROWSER_INLINE_BOOKMARK": "1",
                "BROWSER_PUBLIC_DISCUSSIONS": "1",
                "BROWSER_PLAN_PROGRESS": "1",
                "BROWSER_MATRIX_FEEDBACK": "1",
                "BROWSER_CONCEPT_MAP": "1",
                "BROWSER_ANSWER_FEEDBACK": "1",
                "BROWSER_DRAFT_CONFLICTS": "1",
                "BROWSER_EDITOR_RETRY": "1",
                "BROWSER_EDITOR_TIMEOUT": "1",
                "BROWSER_INLINE_RUN": "1",
                "BROWSER_EDITOR_FILES": "1",
                "BROWSER_LOCAL_CASES": "1",
                "BROWSER_SUBMISSION_TIMING": "1",
                "BROWSER_PRACTICE_READINESS": "1",
                "COACHING_ENABLED": "0",
                "ACCEPTANCE_PASSWORD": password,
                "XDG_DATA_HOME": str(temporary / "data"),
                "XDG_CONFIG_HOME": str(temporary / "config"),
                "PYTHONUNBUFFERED": "1",
            }
        )
        for command in [
            ["migrate", "--noinput"],
            ["content_import", "--translations", str(ROOT / "content/en.json")],
            ["project_import", str(ROOT / "content/projects.json")],
            ["challenge_import", str(ROOT / "content/challenges.json")],
            ["collectstatic", "--noinput"],
            ["check", "--deploy", "--fail-level", "WARNING"],
        ]:
            run(sys.executable, "manage.py", *command, env=env)
        run(
            sys.executable,
            "manage.py",
            "shell",
            "-c",
            "import os; from django.contrib.auth import get_user_model; "
            "from django.contrib.auth.hashers import make_password; "
            "password = make_password(os.environ['ACCEPTANCE_PASSWORD']); "
            f"get_user_model().objects.bulk_create([get_user_model()(username=f'acceptance-load-{{i}}', password=password) for i in range({account_count})])",
            env=env,
        )
        del env["ACCEPTANCE_PASSWORD"]
        owner_environment = dict(env)

        def owner_run(*arguments, env=None):
            fixture_env = dict(owner_environment)
            fixture_env.update(
                {key: value for key, value in (env or {}).items() if key.startswith("BROWSER_")}
            )
            return run(sys.executable, *arguments, env=fixture_env)

        moderator_credentials = bootstrap_moderator(owner_run, env)
        stack.callback(cleanup_moderator, owner_run, env, moderator_credentials)
        database_roles(owner_url, web_password, worker_password)
        denied(web_url, "CREATE TABLE forbidden_acceptance_table (id integer)")
        denied(web_url, "UPDATE core_problemversion SET data=data WHERE false")
        denied(web_url, "UPDATE core_workerhealth SET ready=true WHERE false")
        denied(worker_url, "SELECT * FROM auth_user LIMIT 1")
        denied(worker_url, "SELECT * FROM learning_note LIMIT 1")
        denied(worker_url, "SELECT * FROM community_report LIMIT 1")
        denied(worker_url, "SELECT * FROM practice_api_accesstoken LIMIT 1")
        denied(worker_url, "SELECT * FROM showcase_sharedresult LIMIT 1")
        denied(worker_url, "SELECT * FROM localization_problemtranslation LIMIT 1")
        denied(worker_url, "SELECT * FROM projects_projectstage LIMIT 1")
        denied(
            web_url, "UPDATE localization_problemtranslation SET published=published WHERE false"
        )
        denied(web_url, "UPDATE projects_project SET published=published WHERE false")
        for table in ("organizations_managedobject", "organizations_publicationlock"):
            denied(web_url, f"DELETE FROM {table} WHERE false")
        for table in (
            "challenges_challenge",
            "challenges_challengerevision",
            "challenges_challengetask",
        ):
            denied(web_url, f"DELETE FROM {table} WHERE false")
            denied(web_url, f"UPDATE {table} SET id=id WHERE false")
            denied(worker_url, f"SELECT * FROM {table} LIMIT 0")
        denied(worker_url, "SELECT * FROM challenges_participation LIMIT 0")
        for table in (
            "organizations_organization",
            "organizations_membership",
            "organizations_invitation",
            "organizations_course",
            "organizations_courserevision",
            "organizations_courseunit",
            "organizations_courseenrollment",
            "organizations_package",
            "organizations_packagerevision",
            "organizations_organizationevent",
            "organizations_managedobject",
            "organizations_publicationlock",
            "coaching_learningplan",
            "coaching_hintrequest",
            "coaching_dailyusage",
            "coaching_slotlock",
            "coaching_executionlease",
        ):
            denied(worker_url, f"SELECT * FROM {table} LIMIT 0")
        web_env = dict(env, DATABASE_URL=web_url)
        worker_env = dict(env, DATABASE_URL=worker_url, APP_SECRET_KEY=secrets.token_urlsafe(48))
        proxy_env = dict(
            os.environ, XDG_DATA_HOME=env["XDG_DATA_HOME"], XDG_CONFIG_HOME=env["XDG_CONFIG_HOME"]
        )
        print("Running the real sandbox probes with the restricted worker role", flush=True)
        with (artifacts / "production-sandbox.log").open("wb") as log:
            log.write(
                run(
                    sys.executable,
                    "manage.py",
                    "sandbox_check",
                    env=worker_env,
                    timeout=NUMERICAL_CPU_STARTUP_SECONDS,
                )
            )
        config = temporary / "Caddyfile"
        config.write_text(
            "{\n admin off\n auto_https disable_redirects\n skip_install_trust\n}\n"
            f"{base} {{\n bind 127.0.0.1\n tls {cert} {key}\n"
            f" import {ROOT / 'deploy/proxy.caddy'} 127.0.0.1:{backend_port}\n}}\n"
            f"http://127.0.0.1:{http_port} {{\n bind 127.0.0.1\n redir {base}{{uri}} permanent\n}}\n"
        )
        run(
            str(caddy), "validate", "--config", str(config), "--adapter", "caddyfile", env=proxy_env
        )
        web = start(
            stack,
            [
                sys.executable,
                "-m",
                "gunicorn",
                "praximesh.wsgi:application",
                "--config",
                "gunicorn.conf.py",
                "--bind",
                f"127.0.0.1:{backend_port}",
            ],
            web_env,
            artifacts / "production-web.log",
        )
        worker = start(
            stack,
            [sys.executable, "manage.py", "judge_worker", "--worker-id=production-acceptance"],
            worker_env,
            artifacts / "production-worker.log",
        )
        proxy = start(
            stack,
            [str(caddy), "run", "--config", str(config), "--adapter", "caddyfile"],
            proxy_env,
            artifacts / "production-proxy.log",
        )
        client = Client(base, context)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if any(process.poll() is not None for process in [web, worker, proxy]):
                raise RuntimeError(
                    "Deployment process exited; inspect test-results/production-*.log"
                )
            try:
                status, _, body = client.request("/health/")
                if status == 200 and json.loads(body)["evaluation"] == "available":
                    break
            except (urllib.error.URLError, TimeoutError):
                pass
            time.sleep(0.2)
        else:
            raise RuntimeError("Production deployment did not become ready")
        print(
            "Checking verified TLS, forwarding, body limits, cookies and the real browser journey",
            flush=True,
        )
        transport = transport_checks(base, http_port, backend_port, context)
        startup = json.loads((temporary / "receipt.json").read_text())
        if startup["identity"].get("numpy"):
            output = browser_journey(
                "tests/browser_numpy.py",
                temporary,
                env=dict(
                    web_env,
                    BROWSER_ARTIFACTS=str(artifacts),
                    BROWSER_CA_FILE=str(temporary / "ca.pem"),
                ),
                timeout=300,
            )
            (artifacts / "production-numpy-browser.log").write_bytes(output)
        output = browser_journey("tests/browser_smoke.py", temporary, env=web_env)
        (artifacts / "production-browser.log").write_bytes(output)
        begin_browser_cohort(owner_run, web_env)
        output = run(
            sys.executable,
            "tests/browser_community.py",
            env=dict(web_env, **moderator_credentials),
        )
        (artifacts / "production-community-browser.log").write_bytes(output)
        output = run(sys.executable, "tests/browser_i18n.py", "--complete-catalog", env=web_env)
        (artifacts / "production-i18n-browser.log").write_bytes(output)
        output = run(
            sys.executable,
            "tests/browser_discovery.py",
            "--project-filter",
            "--prerequisites",
            env=dict(web_env, BROWSER_ARTIFACTS=str(artifacts)),
        )
        (artifacts / "production-discovery-browser.log").write_bytes(output)
        output = run(sys.executable, "tests/browser_projects_i18n.py", env=web_env)
        (artifacts / "production-projects-i18n-browser.log").write_bytes(output)
        output = run(
            sys.executable,
            "tests/browser_practice.py",
            env=dict(web_env, BROWSER_CA_FILE=str(temporary / "ca.pem")),
            timeout=300,
        )
        (artifacts / "production-practice-browser.log").write_bytes(output)
        from scripts.advanced_browsers import run_advanced_browsers

        advanced = run_advanced_browsers(
            dict(web_env, BROWSER_CA_FILE=str(temporary / "ca.pem")),
            owner_run,
            artifacts / "production-advanced",
            include_challenges=True,
            include_object_api=True,
            include_feedback=True,
        )
        print("Measuring eight-client browsing and a six-account real submission burst", flush=True)
        baseline = browse(base, context)
        jobs, during_judge, signed_in, source, original = load_jobs(
            base, context, password, owner_url
        )
        capacity = {}
        if options.capacity:
            print("Comparing 16 readers and 12 new accounts on the same deployment", flush=True)
            idle = browse(base, context, CAPACITY)
            extra, busy, _, _, _ = load_jobs(base, context, password, owner_url, CAPACITY)
            capacity = {"browse_idle": idle, "browse_during_judge": busy, "judge_burst": extra}
        print(
            "Stopping the owned worker and checking fail-closed admission after heartbeat expiry",
            flush=True,
        )
        check_practice_readiness(client, ready=True)
        stop(worker)
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            status, _, body = client.request("/health/")
            if status == 200 and json.loads(body)["evaluation"] == "unavailable":
                break
            time.sleep(0.5)
        else:
            raise AssertionError("Dead worker was still advertised as available")
        check_practice_readiness(client, ready=False)
        status, replay = signed_in.submit_form(source)
        assert status == 200 and replay["id"] == original
        assert (
            signed_in.submit(
                source,
                draft_revision=replay["draft_revision"],
                submission_key=replay["next_submission_key"],
            )[0]
            == 503
        )
        assert signed_in.submit(source)[0] == 503
        with psycopg.connect(owner_url) as connection:
            assert (
                connection.execute("SELECT count(*) FROM core_submission").fetchone()[0]
                == account_count
            )
        assert client.request("/practice/")[0] == 200
        status, headers, records = signed_in.request(
            "/learning/progress/functions/?state=completed"
        )
        assert status == 200 and headers.get("Cache-Control") == "no-store"
        assert records.count(b'data-exercise="sum-positive"') == 1
        assert (
            signed_in.request(
                "/problems/sum-positive/draft/",
                {"source": source, "version": signed_in.version},
                {"Accept": "application/json"},
            )[0]
            == 200
        )
        # All attempts share one real client address despite distinct forged headers.
        limited = [
            Client(base, context, source_address="127.0.0.3").request(
                "/accounts/login/", {"username": f"unknown-{i}"}, {"X-Real-IP": f"192.0.2.{i + 1}"}
            )[0]
            for i in range(65)
        ]
        # A fixed-window boundary can permit up to two windows of 30 requests.
        assert 429 in limited and 403 in limited and set(limited) <= {403, 429}, limited
        result = {
            "passed": True,
            "completed_at_utc": datetime.now(UTC).isoformat(),
            "scope": "loopback private CA; not a public deployment or hosted CI result",
            "caddy": caddy_version.split()[0],
            "caddy_binary_sha256": hashlib.sha256(caddy.read_bytes()).hexdigest(),
            "host": {
                "python": platform.python_version(),
                "machine": platform.machine(),
                "available_cpus": len(os.sched_getaffinity(0)),
                "web_cpu_quota": None,
                "postgres_memory_mib": 512,
            },
            "postgres_image": POSTGRES,
            "app_processes": 2,
            "threads_per_process": 2,
            "judge_workers": 1,
            "wasi_manifest_sha256": env["JUDGE_WASI_SHA256"],
            "tls": transport,
            "database_roles": {
                "worker_auth_read_denied": True,
                "worker_learning_and_community_read_denied": True,
                "worker_api_showcase_translations_projects_read_denied": True,
                "web_translations_projects_write_denied": True,
                "worker_organizations_and_coaching_read_denied": True,
                "web_package_ownership_and_publication_lock_write_denied": True,
                "web_challenge_definitions_read_only": True,
                "worker_challenge_definitions_and_participation_read_denied": True,
                "web_ddl_denied": True,
                "web_content_and_health_write_denied": True,
            },
            "browser": {
                "real_judge": True,
                "community_moderation_workflow": True,
                "english_workflow": True,
                "local_cli_api_projects_and_public_results": True,
                "hsts": True,
                "secure_cookies": True,
                "certificate_exception": "ephemeral leaf SPKI only",
                "advanced": advanced,
            },
            "browse_idle": baseline,
            "browse_during_judge": during_judge,
            "judge_burst": jobs,
            "worker_outage": {
                "submission_status": 503,
                "editor_replay_status": 200,
                "no_new_job": True,
                "reading_and_drafts_available": True,
                "practice_records_available": True,
                "practice_filter_followed_heartbeat_expiry": True,
            },
            "spoofed_client_ip_rate_limit": True,
            "percentile_method": "nearest rank",
            "local_regression_targets": {
                "browse_p95_seconds": 1,
                "six_submission_burst_seconds": STANDARD.timeout_seconds,
            },
        }
        if options.capacity:
            result["capacity"] = capacity
    result["cleanup_passed"] = True
    result_path.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2), flush=True)
    print("PASS: temporary database, services, private keys and credentials cleaned up", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            from scripts.ci_diagnostics import https_failure_locations

            try:
                if isinstance(error, SubmissionResponseError):
                    print(
                        "::error title=HTTPS submission response::" + error.public_description,
                        flush=True,
                    )
                for filename, line in https_failure_locations(
                    error, ROOT, os.environ.get("GITHUB_SHA", "")
                ):
                    print(
                        f"::error file={filename},line={line},title=HTTPS acceptance::"
                        "This committed check failed. See the retained acceptance report.",
                        flush=True,
                    )
            except (OSError, ValueError, RuntimeError):
                pass
        raise
