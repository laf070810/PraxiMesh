"""Time anonymous reads of the standard bilingual catalog on an existing site."""

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.practice import MAX_RESPONSE, NoRedirect, PracticeError  # noqa: E402
from scripts.production_acceptance import percentiles  # noqa: E402

LANGUAGES = ("zh-hans", "en")
PAGES = {
    "/": (b'href="/practice/"', None),
    "/practice/": (b"/problems/argmax-first/", 12),
    "/learn/python-to-numerical/": (b"/problems/sum-positive/", None),
    "/practice/?project=sensor-analysis&evaluator=python-stdio-v1": (
        b"/problems/sensor-analysis-report/",
        1,
    ),
    "/practice/?page=2": (b"/problems/matrix-product/", 12),
    "/practice/?language=cuda": (b"/problems/cuda-vector-add/", 2),
    "/problems/cuda-matrix-product/": (b'id="cuda-source-size"', None),
    "/problems/sum-positive/": (b'id="workspace-split"', None),
    "/practice/?q=cuda": (b"/problems/cuda-vector-add/", 2),
}


def site_origin(value):
    parts = urlsplit(value)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username is not None
        or parts.netloc.endswith(":")
        or parts.path not in {"", "/"}
        or parts.port == 0
        or any(c in value for c in "?#\\")
        or any(ord(c) <= 32 for c in value)
    ):
        raise ValueError("Supply just the HTTP or HTTPS origin of your PraxiMesh site.")
    return value.removesuffix("/")


def fetch(server, path, language=None):
    headers = {"Cookie": f"django_language={language}"} if language else {}
    request = Request(server + path, headers=headers)
    content = "text/html" if language else "application/json"
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=6) as response:
            if response.status != 200 or response.headers.get_content_type() != content:
                raise ValueError(f"Unexpected response on {path}")
            body = response.read(MAX_RESPONSE + 1)
    except HTTPError as error:
        error.close()
        raise ValueError(f"HTTP {error.code} on {path}") from None
    except (HTTPException, OSError, PracticeError) as exc:
        raise ValueError(f"Request failed on {path} ({type(exc).__name__})") from None
    if len(body) > MAX_RESPONSE:
        raise ValueError(f"Response too large on {path}")
    return body


def read_page(server, path, language):
    start = time.monotonic()
    body = fetch(server, path, language)
    marker, rows = PAGES[path]
    if (
        marker not in body
        or b'<main id="main"' not in body
        or f'<html lang="{language}"'.encode() not in body
        or (rows is not None and body.count(b'class="problem-row"') != rows)
        or (path.startswith("/problems/") and b'id="editor-expand"' not in body)
    ):
        raise ValueError(f"Expected the standard {language} catalog page at {path}")
    return time.monotonic() - start


def measure(server, rounds, *, local_bursts=False):
    server = site_origin(server)
    if not 1 <= rounds <= 50:
        raise ValueError("Choose between 1 and 50 rounds.")
    if local_bursts:
        parts = urlsplit(server)
        if not parts.port or parts.netloc != f"127.0.0.1:{parts.port}":
            raise ValueError("Local bursts require a test site on 127.0.0.1 with an explicit port.")
    health = Counter()

    def check_health():
        data = json.loads(fetch(server, "/health/"))
        if not isinstance(data, dict) or data.get("status") != "ok":
            raise ValueError("Site health check failed.")
        for field in ("evaluation", "gpu_evaluation"):
            if data.get(field) not in ("available", "unavailable"):
                raise ValueError(f"Missing or unknown {field} status.")
            health[f"{field}_{data[field]}"] += 1

    check_health()
    # Warm both languages and reject a mismatched catalog before measuring.
    for path in PAGES:
        for language in LANGUAGES:
            read_page(server, path, language)

    samples = []
    by_page = defaultdict(list)
    by_language = defaultdict(list)
    # Both schedules visit every page equally over the same 18-second round.
    pairs, interval = (4, 1) if local_bursts else (1, 2)
    clients = pairs * len(LANGUAGES)
    pages = tuple(PAGES) * (8 if local_bursts else 1)
    burst_times = []
    with ThreadPoolExecutor(max_workers=clients) as pool:
        start = time.monotonic()
        for _ in range(rounds):
            for offset in range(0, len(pages), pairs):
                if burst_times and len(burst_times) % (30 // interval) == 0:
                    check_health()
                before = time.monotonic()
                batch = [
                    (path, lang, pool.submit(read_page, server, path, lang))
                    for path in pages[offset : offset + pairs]
                    for lang in LANGUAGES
                ]
                for path, language, result in batch:
                    duration = result.result()
                    samples.append(duration)
                    by_page[path].append(duration)
                    by_language[language].append(duration)
                duration = time.monotonic() - before
                burst_times.append(duration)
                time.sleep(max(0, interval - duration))
        elapsed = time.monotonic() - start
    check_health()
    report = {
        "rounds": rounds,
        "requests": len(samples),
        "seconds": round(elapsed, 3),
        "health": dict(health),
        "latency_seconds": percentiles(samples),
        "pages_seconds": {path: percentiles(values) for path, values in by_page.items()},
        "languages_seconds": {lang: percentiles(values) for lang, values in by_language.items()},
    }
    if local_bursts:
        report["bursts"] = {
            "clients": clients,
            "count": len(burst_times),
            "over_one_second": sum(seconds > 1 for seconds in burst_times),
            "duration_seconds": percentiles(burst_times),
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", required=True, help="Origin of your own PraxiMesh installation")
    parser.add_argument("--rounds", type=int, default=1, help="1–50 rounds, about 18 seconds each")
    parser.add_argument(
        "--local-bursts",
        action="store_true",
        help="Read four page pairs per second on a 127.0.0.1 test site (144 reads per round)",
    )
    args = parser.parse_args()
    try:
        print(
            json.dumps(measure(args.server, args.rounds, local_bursts=args.local_bursts), indent=2)
        )
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
