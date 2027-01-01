"""Bounded number literals for a single differing value in a public example."""

import json
import math

from judge.results import matches

MAX_NUMBER_CHARS = 64


def number_literal(value):
    """Preserve the distinction between 1 and 1.0 across JSONB round trips."""
    if type(value) is int:
        if abs(value) >= 10**MAX_NUMBER_CHARS:
            return None
    elif type(value) is not float or not math.isfinite(value):
        return None
    literal = repr(value)
    return literal if len(literal) <= MAX_NUMBER_CHARS else None


def checked_number(literal, expected, comparison):
    """Return the differing number only if the original comparison rejects it."""
    if (
        type(expected) not in (int, float)
        or type(literal) is not str
        or len(literal) > MAX_NUMBER_CHARS
    ):
        return None
    try:
        value = json.loads(literal)
    except ValueError:
        return None
    if number_literal(value) != literal:
        return None
    if type(value) is not type(expected) and comparison["kind"] != "numeric":
        return None
    return None if matches(value, expected, comparison) else value
