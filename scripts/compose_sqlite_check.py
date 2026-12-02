"""Check a cold SQLite snapshot inside the source Web image using only its standard library."""

import shutil
import sqlite3
import sys
import tarfile
import tempfile
from contextlib import closing
from pathlib import Path, PurePosixPath

DATABASE = "praximesh.sqlite3"
SQLITE_FILES = {DATABASE + suffix for suffix in ("", "-wal", "-journal")}


class QueueNotDrained(ValueError):
    pass


def check_database(path):
    with closing(sqlite3.connect(path)) as db:
        # The application uses SQLite's built-in JSON_VALID in CHECK constraints.
        # Some supported libraries accept that function in a schema only in trusted mode.
        # This connection has no application functions or enabled loadable extensions.
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=ON")
        if (
            db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
            or db.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError("SQLite integrity or foreign key check failed.")
        paused = db.execute("SELECT pause_token FROM core_queuelock WHERE id=1").fetchone()
        active = db.execute(
            "SELECT 1 FROM core_submission WHERE status IN ('queued','running') LIMIT 1"
        ).fetchone()
        if not paused or not paused[0] or active:
            raise QueueNotDrained("Drain evaluation before backing up the source project.")


def check_archive(stream):
    # Read only the fixed database names into new files. Other volume contents,
    # including credentials, are never extracted. SQLite can recover the copy.
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        with tarfile.open(fileobj=stream, mode="r|") as archive:
            for member in archive:
                name = str(PurePosixPath(member.name))
                if name in SQLITE_FILES:
                    if not member.isfile():
                        raise ValueError("Expected an ordinary SQLite file.")
                    with (root / name).open("xb") as output, archive.extractfile(member) as source:
                        shutil.copyfileobj(source, output)
        if not (root / DATABASE).is_file():
            raise ValueError("Missing SQLite database.")
        check_database(root / DATABASE)


if __name__ == "__main__":
    try:
        check_archive(sys.stdin.buffer)
    except QueueNotDrained:
        sys.exit(21)
    except (ValueError, sqlite3.Error, tarfile.TarError):
        sys.exit(22)
