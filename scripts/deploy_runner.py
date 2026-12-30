"""Validate a deployment dispatch before handing off to the installed controller."""

import os
import re
import sys
from pathlib import Path


def operation(root, env):
    # Actions comparisons ignore case. Recheck the exact ref and opt-in here.
    branch = env.get("DEPLOY_DEFAULT_BRANCH")
    if (
        env.get("DEPLOY_EVENT") != "workflow_dispatch"
        or not branch
        or env.get("DEPLOY_REF") != f"refs/heads/{branch}"
        or env.get("DEPLOY_ENABLED") != "true"
    ):
        raise SystemExit("Deployment requires manual dispatch on the enabled default branch.")
    action = env.get("DEPLOY_ACTION")
    if action not in {"status", "apply", "recover"}:
        raise SystemExit("Unsupported deployment action.")
    digest = env.get("RELEASE_SHA256", "")
    initial = env.get("INITIAL_CONTENT")
    if initial not in {"true", "false"}:
        raise SystemExit("Expected a Boolean initial_content input.")
    if action != "apply":
        if digest or initial == "true":
            raise SystemExit("Release and initial content inputs are only valid for apply.")
        return [action]
    if not re.fullmatch("[a-f0-9]{64}", digest):
        raise SystemExit("Provide the reviewed lowercase manifest SHA-256.")
    return [
        action,
        "--release",
        str(root / "releases" / digest),
        "--sha256",
        digest,
        *(["--initial-content"] if initial == "true" else []),
    ]


def main():
    if len(sys.argv) != 1:
        raise SystemExit("The installed deployment launcher takes no arguments.")
    # The workflow names this file by absolute path. Neither the runner's
    # checkout directory nor any workflow input selects a deployment root.
    script = Path(__file__)
    if not script.is_absolute() or script.parts[-3:] != (
        "controller",
        "scripts",
        "deploy_runner.py",
    ):
        raise SystemExit("Expected an installed controller/scripts/deploy_runner.py.")
    root = script.parents[2]
    arguments = operation(root, os.environ)
    os.chdir(script.parents[1])
    os.execv(
        sys.executable,
        [
            sys.executable,
            "-IB",
            str(script.with_name("deploy.py")),
            "--config",
            str(root / "config.json"),
            "--state",
            str(root / "state"),
            *arguments,
        ],
    )


if __name__ == "__main__":
    main()
