"""Compare verified release bytes to a local commit, independent of the checkout."""

import hashlib
import io
import os
import re
import subprocess


def verify_commit(repository, commit, files):
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", commit):
        raise ValueError("Use the complete lowercase Git commit ID.")

    def git(*args, data=None):
        try:
            return subprocess.run(
                ["git", "--no-replace-objects", "-C", str(repository), *args],
                input=data,
                capture_output=True,
                check=True,
                env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL=""),
                timeout=90,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            raise ValueError("Cannot read the complete commit from the local repository.") from None

    resolved = git("rev-parse", "--verify", commit + "^{commit}").strip()
    if resolved != commit.encode():
        raise ValueError("The supplied object must be a commit, not a tag or abbreviation.")

    # Inspect the complete tree first. The verifier already bounded the file
    # count and total size of the release. Bound the Git side before reading blobs.
    from scripts.release import MAX_SOURCE_BYTES

    tree = git("ls-tree", "--full-tree", "-rlz", commit)
    entries = {}
    total = 0
    for entry in tree.split(b"\0"):
        if not entry:
            continue
        raw, _, name = entry.partition(b"\t")
        mode, kind, oid, size = raw.split()
        if kind != b"blob" or mode not in (b"100644", b"100755") or not size.isdigit():
            raise ValueError("The commit must contain only regular files.")
        path = name.decode("utf-8")
        if path in entries or path not in files:
            raise ValueError("Git and the verified release have different file lists.")
        total += int(size)
        if total > MAX_SOURCE_BYTES:
            raise ValueError("Git source exceeds the release size limit.")
        entries[path] = (oid, int(size))
    if entries.keys() != files.keys():
        raise ValueError("Git and the verified release have different file lists.")

    # Raw blobs bypass filters, export-ignore and export-subst. No path or
    # source text is passed to a shell, checked out or included in diagnostics.
    data = b"".join(oid + b"\n" for oid, _ in entries.values())
    contents = io.BytesIO(git("cat-file", "--batch", data=data))
    for path, (oid, size) in entries.items():
        if contents.readline() != oid + b" blob " + str(size).encode() + b"\n":
            raise ValueError("Unexpected Git object metadata.")
        digest = hashlib.sha256(contents.read(size)).hexdigest()
        if contents.read(1) != b"\n" or digest != files[path]:
            raise ValueError(f"Git and the verified release differ in {path!r}.")
    if contents.read(1):
        raise ValueError("Unexpected trailing Git object data.")
