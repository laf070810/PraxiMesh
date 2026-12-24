"""Application process defaults. No IP, query string, referrer, cookies or code in access logs."""

import os

bind = "0.0.0.0:8000"
workers = 2
threads = 2
timeout = 30
worker_tmp_dir = "/tmp"
accesslog = "-"
access_log_format = "%(m)s %(U)s %(s)s %(L)s"
# Scheme trust is handled once, by Django's explicit peer/protocol policy.
# Do not also infer HTTPS from X-Forwarded-SSL or another Gunicorn header.
forwarded_allow_ips = ""

if os.environ.get("TRUST_TLS_PROXY") == "1":
    # Avoid a proxy reusing a socket while gthread expires it. The client
    # connection to the TLS proxy remains independent of this local hop.
    keepalive = 0
