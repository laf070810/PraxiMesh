"""Latency statistics shared by public catalog timing and HTTPS acceptance."""

import math


def percentiles(values):
    """Report nearest-rank latencies in seconds, rounded to four decimal places."""
    ordered = sorted(values)
    return {f"p{p}": round(ordered[math.ceil(p * len(ordered) / 100) - 1], 4) for p in [50, 95, 99]}
