"""Reconcile one previously archived create against its still-reserved database slot."""

import hashlib
import json
import os
import re
from contextlib import ExitStack

from judge.container_journal import RecoveryContainer, owner, validate_record
from judge.container_service import HEX_ID
from judge.sandbox import SandboxUnavailable


def legacy_unbound_archive(record):
    return (
        record is not None
        and record["version"] in {1, 2, 3}
        and record["phase"] == "removed"
        and record["container_id"] is None
        and record["started_at"] is None
    )


def find_archive(journal, slot, purposes, on_tick):
    device = journal.guard.device_uuid
    pattern = re.compile(re.escape(device) + r"\.[a-f0-9]{32}\.done\.json")
    match = None
    # A lost pre-ID archive has no job index. This scan runs only on startup
    # with an outstanding physical reservation and no active container record.
    with ExitStack() as stack:
        fd = os.open(".", os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC, dir_fd=journal.fd)
        stack.callback(os.close, fd)
        entries = stack.enter_context(os.scandir(fd))
        for index, entry in enumerate(entries):
            if index % 32 == 0:
                on_tick()
            if not pattern.fullmatch(entry.name):
                continue
            candidate = journal.read(entry.name)
            if (
                type(candidate) is not dict
                or not {"job", "reservation", "purpose"} <= candidate.keys()
            ):
                raise SandboxUnavailable("Archived container identity is unavailable")
            if (candidate["job"], candidate["reservation"]) != slot or candidate[
                "purpose"
            ] not in purposes:
                continue
            validate_record(candidate, journal.identity, device)
            if (
                candidate["phase"] != "removed"
                or entry.name != f"{device}.{candidate['arguments'][2]}.done.json"
            ):
                raise SandboxUnavailable("Archived task identity changed")
            if not legacy_unbound_archive(candidate):
                continue
            if match:
                raise SandboxUnavailable(
                    "Multiple unresolved create archives match the reservation"
                )
            match = (entry.name, candidate)
    return match


def recover_archived_create(
    journal, job_id, reservation_token, on_tick, authorize, *, active=None, purposes=("task",)
):
    if job_id is None or reservation_token is None:
        if active is not None:
            raise SandboxUnavailable("Original archived create has no recovery slot")
        return None
    device = journal.guard.device_uuid
    slot = (str(job_id), str(reservation_token))
    if active is None:
        match = find_archive(journal, slot, purposes, on_tick)
    else:
        if (
            not legacy_unbound_archive(active)
            or (active["job"], active["reservation"]) != slot
            or active["purpose"] not in purposes
        ):
            raise SandboxUnavailable("Interrupted archive does not match its recovery slot")
        match = f"{device}.{active['arguments'][2]}.done.json", active
    if journal.load() != active:
        raise SandboxUnavailable("Container recovery record changed during archive lookup")
    if match is None:
        for purpose in purposes:
            name = "praximesh-gpu-container-" + owner(journal.identity, device, *slot, purpose)[:40]
            if journal.engine.run(
                "container",
                "ls",
                "--all",
                "--no-trunc",
                "--filter",
                "name=^/" + name + "$",
                "--quiet",
            ).stdout.strip():
                raise SandboxUnavailable(
                    "Reserved container has no matching recoverable create archive"
                )
        return None
    history, original = match
    archived = journal.read(history)
    if archived != original and not (active is not None and archived is None):
        raise SandboxUnavailable("Original archived create changed")
    authorize(original)
    key = history.removesuffix(".done.json") + ".late-create.json"
    encoded = json.dumps(original, sort_keys=True, separators=(",", ":")).encode()
    binding = {
        "version": 1,
        "history": history,
        "archive_sha256": hashlib.sha256(encoded).hexdigest(),
    }
    evidence = journal.read(key)
    service = RecoveryContainer(journal, original, unstarted_only=True)
    if evidence is None:
        state = service.inspect()
        if state is None:
            raise SandboxUnavailable(
                "Legacy Docker container creation is unconfirmed; retain the reservation"
            )
        evidence = {**binding, "container": state["id"], "phase": "identified"}
        journal.write(key, evidence, create=True)
    if (
        type(evidence) is not dict
        or type(evidence.get("version")) is not int
        or set(evidence) != set(binding) | {"container", "phase"}
        or any(evidence.get(k) != v for k, v in binding.items())
        or type(evidence["container"]) is not str
        or not HEX_ID.fullmatch(evidence["container"])
        or evidence["phase"] not in {"identified", "removed"}
    ):
        raise SandboxUnavailable("Original late-create recovery evidence changed")
    service.container_id = evidence["container"]
    if (
        journal.load() != active
        or journal.read(history) != archived
        or journal.read(key) != evidence
    ):
        raise SandboxUnavailable("Archived create changed during recovery")
    if evidence["phase"] == "identified":
        # remove() rechecks the saved full ID, frozen contract and never-started state.
        authorize(original)
        service.remove()
        complete = {**evidence, "phase": "removed"}
        journal.write(key, complete, expected=evidence)
    else:
        complete = evidence
    if (
        service.inspect() is not None
        or journal.load() != active
        or journal.read(history) != archived
        or journal.read(key) != complete
    ):
        raise SandboxUnavailable("Original late-create removal cannot be confirmed")
    if active is not None:
        authorize(original)
        if archived is None:
            journal.write(history, original, create=True)
        with journal.publication():
            if (
                journal.read(journal.filename) != active
                or journal.read(history) != original
                or journal.read(key) != complete
            ):
                raise SandboxUnavailable("Interrupted archive changed before completion")
            os.unlink(journal.filename, dir_fd=journal.fd)
            os.fsync(journal.fd)
    return {"container": service.container_id, "removed": True, "ready": False, "history": history}
