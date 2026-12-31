"""Check whether a PraxiMesh site accepts submissions for the requested workers or exercises."""

import argparse
import json
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.practice import SLUG  # noqa: E402
from scripts.public_site import fetch, site_origin  # noqa: E402


def unique_fields(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Ambiguous status fields")
    return data


def read_status(server, path):
    try:
        data = json.loads(fetch(server, path), object_pairs_hook=unique_fields)
    except (ValueError, RecursionError):
        # Do not send response bodies, redirects or exceptions to a monitoring log.
        return {}
    return data if isinstance(data, dict) else {}


def problem_status(server, slug):
    data = read_status(server, f"/problems/{slug}/readiness/")
    version = data.get("version_id")
    available = data.get("available")
    if type(version) is not int or version < 1 or type(available) is not bool:
        return None
    return {"version_id": version, "available": available}


def check(server, *, cpu=False, gpu=False, problems=()):
    server = site_origin(server)
    problems = tuple(dict.fromkeys(problems))
    if not (cpu or gpu or problems):
        raise ValueError("Choose at least one check.")
    if any(not SLUG.fullmatch(slug) for slug in problems):
        raise ValueError("Invalid exercise ID.")

    health = read_status(server, "/health/")
    required = {"evaluation": cpu, "gpu_evaluation": gpu}
    workers = {
        key: health.get(key) if health.get(key) in ("available", "unavailable") else None
        for key in required
    }
    # An unreadable health endpoint should cost only one request, even for a long list.
    if health.get("status") != "ok" or None in workers.values():
        return {"ok": False, "health": None, "problems": {}}
    results = {slug: problem_status(server, slug) for slug in problems}
    ok = all(workers[key] == "available" for key, requested in required.items() if requested)
    ok = ok and all(row is not None and row["available"] for row in results.values())
    return {"ok": ok, "health": workers, "problems": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--server", required=True, help="HTTP or HTTPS origin of your site")
    parser.add_argument("--require-cpu", action="store_true", help="Require ordinary CPU grading")
    parser.add_argument("--require-gpu", action="store_true", help="Require GPU grading")
    parser.add_argument(
        "--problem", action="append", default=[], help="Require this exercise ID (repeatable)"
    )
    args = parser.parse_args(argv)
    try:
        report = check(
            args.server, cpu=args.require_cpu, gpu=args.require_gpu, problems=args.problem
        )
    except ValueError:
        parser.error(
            "Supply a site origin and at least one of --require-cpu, --require-gpu or --problem ID."
        )
    print(json.dumps(report, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
