"""Local source comparisons use raw Git objects, never the working directory."""

import hashlib
import subprocess
import sys

import pytest

from scripts import release
from scripts.release_commit import verify_commit


def git(root, *args):
    return (
        subprocess.check_output(
            [
                "git",
                "-C",
                str(root),
                "-c",
                "user.name=Release test",
                "-c",
                "user.email=release@example.invalid",
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "commit.gpgSign=false",
                *args,
            ],
            stderr=subprocess.PIPE,
        )
        .decode()
        .strip()
    )


def snapshot(root):
    git(root, "add", "--", "docs", "README.md", ".gitattributes")
    git(root, "commit", "-m", "test: synthetic source for local release verification")
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def repository(tmp_path):
    repo = tmp_path / "synthetic"
    repo.mkdir()
    git(repo, "init", "--quiet")
    (repo / "docs").mkdir()
    public = {
        "README.md": b"example\n",
        ".gitattributes": b"docs/hidden.md export-ignore\nREADME.md export-subst\n",
        "docs/hidden.md": b"retained\n",
        "docs/文件 with spaces.md": b"\x00binary\r\n",
        "docs/empty.md": b"",
        "docs/repeated.md": b"retained\n",
    }
    for name, contents in public.items():
        (repo / name).write_bytes(contents)
    commit = snapshot(repo)
    return repo, commit, {k: hashlib.sha256(v).hexdigest() for k, v in public.items()}


def test_match_raw_files_without_checkout_or_replacement(repository):
    repo, commit, files = repository
    (repo / "README.md").write_text("working copy differs")
    other = snapshot(repo)
    git(repo, "replace", commit, other)
    (repo / "docs/untracked.md").write_text("ignored outside the tree")
    verify_commit(repo, commit, files)
    with pytest.raises(ValueError, match="README.md"):
        verify_commit(repo, other, files)
    assert (repo / "README.md").read_text() == "working copy differs"


def test_exact_inventory_and_regular_files(repository):
    repo, commit, files = repository
    with pytest.raises(ValueError, match="different file lists"):
        verify_commit(repo, commit, {**files, "uncommitted": "a" * 64})
    del files["docs/hidden.md"]
    with pytest.raises(ValueError, match="different file lists"):
        verify_commit(repo, commit, files)
    (repo / "docs/alias").symlink_to("hidden.md")
    with pytest.raises(ValueError, match="regular files"):
        verify_commit(repo, snapshot(repo), files)


def test_require_the_commit_object(repository):
    repo, commit, files = repository
    for selector in ["--help", "HEAD", commit[:9], commit + "^", "0" * 40]:
        with pytest.raises(ValueError):
            verify_commit(repo, selector, files)
    git(repo, "tag", "-a", "-m", "fixture", "sample", commit)
    with pytest.raises(ValueError, match="must be a commit"):
        verify_commit(repo, git(repo, "rev-parse", "sample"), files)


def test_cli_checks_the_release_before_looking_up_a_commit(repository, monkeypatch, capsys):
    repo, commit, files = repository
    monkeypatch.setattr(release, "ROOT", repo)
    calls = []

    def checked(directory, sha):
        calls.append(sha)
        if sha != "a" * 64:
            raise release.ReleaseError("Untrusted manifest")
        return {"source_files": files, "source_id": release.identity(files), "images": {}}

    monkeypatch.setattr(release, "verify", checked)
    args = ["release.py", "verify", "--release", str(repo), "--sha256"]
    monkeypatch.setattr(sys, "argv", [*args, "b" * 64, "--commit", "HEAD"])
    with pytest.raises(SystemExit):
        release.main()
    assert "Untrusted manifest" in capsys.readouterr().err
    monkeypatch.setattr(sys, "argv", [*args, "a" * 64, "--commit", commit])
    release.main()
    assert f"Matched {len(files)} files to commit {commit}" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", [*args, "a" * 64])
    release.main()
    assert "Matched" not in capsys.readouterr().out
    assert len(calls) == 3
