"""Independent paging checks. Only WASI runs exercise source."""

import json
import os
from collections import deque
from pathlib import Path

import pytest
from django.conf import settings

from core.content import compose_package, digest
from judge.backends import configured_sandbox
from judge.evaluator import evaluate
from localization.packages import translated_fields

SLUGS = ("translate-pages", "trace-page-faults", "writeback-pager")


@pytest.fixture(scope="module")
def problems():
    data = json.loads((settings.CONTENT_ROOT / "candidates/virtual-memory.json").read_bytes())
    entries = data["problems"]
    assert tuple(p["id"] for p in entries) == SLUGS
    assert [len(p["tests"]) for p in entries] == [10, 12, 12]
    assert all(sum(x["public"] for x in p["tests"]) == 3 for p in entries)
    return entries


def mistakes():
    return json.loads(
        Path(__file__).with_name("virtual_memory_incorrect_solutions.json").read_bytes()
    )


def test_candidate_and_english_public_examples(problems):
    root = settings.CONTENT_ROOT
    bundle = compose_package(root / "starter.json", [root / "candidates/virtual-memory.json"])
    translated = json.loads((root / "candidates/virtual-memory-en.json").read_bytes())
    for kind, count in [("nodes", 9), ("problems", 3)]:
        source = {p["id"]: p for p in bundle[kind]}
        assert len({p["id"] for p in translated[kind]}) == count
        for row in translated[kind]:
            item = source[row["id"]]
            assert row["source_digest"] == digest(item)
            translated_fields(row["fields"], item, problem=kind == "problems")
    variants = mistakes()
    assert tuple(variants) == SLUGS
    for p, count in zip(problems, (5, 6, 7), strict=True):
        sources = {v["source"] for v in variants[p["id"]]}
        assert len(sources) == count and p["reference"] not in sources


def test_address_bits(problems):
    for case in problems[0]["tests"]:
        size, frames, reads = case["args"]
        bits = size.bit_length() - 1
        assert 4 <= bits <= 16 and size == 1 << bits
        assert len(frames) <= 256 and len(reads) <= 128
        assert all(-1 <= f <= 65535 for f in frames)
        occupied = [f for f in frames if f >= 0]
        assert len(set(occupied)) == len(occupied)
        assert len(reads) == len(case["expected"])
        for address, expected in zip(reads, case["expected"], strict=True):
            assert 0 <= address < 2**36
            page = address >> bits
            if page >= len(frames) or frames[page] < 0:
                assert expected == -1
            else:
                assert expected >> bits == frames[page]
                assert expected & (size - 1) == address & (size - 1)


def recent(pages, capacity):
    """Read a prefix backwards, taking each page once."""
    return list(dict.fromkeys(reversed(pages)))[:capacity][::-1]


def test_load_queue_and_previous_distinct_accesses(problems):
    for case in problems[1]["tests"]:
        n, reads, policy = case["args"]
        assert 1 <= n <= 32 and len(reads) <= 128
        assert all(0 <= p <= 9999 for p in reads) and policy in ("fifo", "lru")
        expected = case["expected"]
        queue = deque(maxlen=n)
        faults = 0
        for i, (p, event) in enumerate(zip(reads, expected["events"], strict=True)):
            resident = recent(reads[:i], n) if policy == "lru" else queue
            if p in resident:
                assert event == ["hit", None]
            else:
                faults += 1
                assert event == ["fault", resident[0] if len(resident) == n else None]
                queue.append(p)
        assert faults == expected["faults"]


def test_pager_against_write_history(problems):
    for case in problems[2]["tests"]:
        states = {}
        assert len(case["operations"]) <= 64
        for op, answer in zip(case["operations"], case["expected"], strict=True):
            if "new" in op:
                (capacity,) = op["args"]
                assert 1 <= capacity <= 32 and op["new"] not in states
                states[op["new"]] = capacity, [], set()
                assert answer == {"value": None}
                continue
            capacity, visits, pending = states[op["call"]]
            order = recent(visits, capacity)
            if op["method"] == "order":
                wanted = order
            elif op["method"] == "flush":
                wanted = [p for p in order if p in pending]
                pending.clear()
            else:
                assert op["method"] == "access"
                page, write = op["args"]
                assert 0 <= page <= 9999 and type(write) is bool
                visits.append(page)
                lost = set(order) - set(recent(visits, capacity))
                assert len(lost) <= 1
                wanted = [
                    "hit" if page in order else "fault",
                    next(iter(lost), None),
                    bool(lost & pending),
                ]
                pending.difference_update(lost)
                if write:
                    pending.add(page)
                assert type(answer["value"][2]) is bool
            assert answer == {"value": wanted}


@pytest.mark.sandbox
@pytest.mark.skipif(os.environ.get("RUN_SANDBOX_TESTS") != "1", reason="Needs a real judge")
def test_real_paging_solutions(problems):
    sandbox = configured_sandbox()
    sandbox.preflight()
    variants = mistakes()
    for p in problems:
        for mode, total in [("run", 3), ("submit", len(p["tests"]))]:
            result = evaluate(p, p["reference"], mode, sandbox)
            assert result["verdict"] == "accepted", (p["id"], mode, result["verdict"])
            assert result["passed"] == result["total"] == total
        for variant in variants[p["id"]]:
            result = evaluate(p, variant["source"], "submit", sandbox)
            assert result["verdict"] == "wrong_answer", (
                p["id"],
                variant["mistake"],
                result["verdict"],
            )
