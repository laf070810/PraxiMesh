"""Check Docker rotation with numbered records in an isolated, disposable container."""

import json
import re
import uuid

LINE_BYTES = 4096
WRITER = """\
import sys
for i in range(int(sys.argv[1])):
    print(f"{i:08d}".ljust(int(sys.argv[2]) - 1, "."))
"""


def settings(role):
    if role in {"web", "worker", "bootstrap"}:
        return {"max-size": "10m", "max-file": "2"}
    if role in {"postgres", "tutor"}:
        return {"max-size": "10m", "max-file": "3"}
    if role in {"gpu-check", "gpu-worker"}:
        return {"max-size": "1m", "max-file": "1", "compress": "false"}
    raise ValueError("Unknown Compose service")


def check_limits(role, info):
    actual = info["HostConfig"]["LogConfig"]
    expected = settings(role)
    if actual["Type"] != "local" or not expected.items() <= actual["Config"].items():
        raise ValueError(f"Unexpected log settings for {role}")
    return expected


def check_records(output, written, lines_per_file, files):
    # A full window plus half a file was written. Docker includes record
    # metadata in its rotation threshold, so allow some overhead per line.
    records = output.splitlines()
    count = len(records)
    if not (files - 1) * lines_per_file < count <= files * lines_per_file:
        raise ValueError("The retained records do not match the rotation window")
    first = written - count
    for i, line in enumerate(records, first):
        if line != f"{i:08d}".ljust(LINE_BYTES - 1, "."):
            raise ValueError("Retained logs are not a complete suffix of the test records")
    return {"written": written, "retained": count, "first": first, "last": written - 1}


def probe_rotation(run, web_image, role, *, exact_options=False):
    """Run only a fixed writer, with no project volumes, site credentials or GPU."""
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", web_image):
        raise ValueError("Expected the immutable Web image ID")
    options = settings(role)
    lines = int(options["max-size"][:-1]) * 1024 * 1024 // LINE_BYTES
    files = int(options["max-file"])
    total = lines * files + lines // 2
    token = uuid.uuid4().hex
    label = "org.praximesh.log-probe"
    cid = run(
        "create",
        "--pull=never",
        "--network=none",
        "--no-healthcheck",
        "--read-only",
        "--user=65532:65532",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        "--pids-limit=16",
        "--memory=64m",
        f"--label={label}={token}",
        "--log-driver=local",
        *(f"--log-opt={key}={value}" for key, value in options.items()),
        "--entrypoint=python",
        web_image,
        "-IB",
        "-c",
        WRITER,
        str(total),
        str(LINE_BYTES),
        private=True,
    )
    if not re.fullmatch(r"[0-9a-f]{64}", cid):
        raise ValueError("Unconfirmed log probe container")

    def original():
        (info,) = json.loads(run("inspect", "--type=container", cid, private=True))
        if (
            info["Id"] != cid
            or info["Image"] != web_image
            or info["Config"]["Labels"].get(label) != token
        ):
            raise ValueError("Log probe container identity changed")
        return info

    info = original()
    try:
        check_limits(role, info)
        host = info["HostConfig"]
        if exact_options and host["LogConfig"]["Config"] != options:
            raise ValueError("Unexpected log options on the temporary container")
        if (
            info["Mounts"]
            or host["NetworkMode"] != "none"
            or host.get("Devices")
            or host.get("DeviceRequests")
        ):
            raise ValueError("Log probe needs an empty, disconnected container")
        run("start", cid, private=True)
        if run("wait", cid, private=True, timeout=90) != "0":
            raise ValueError("Log writer did not exit successfully")
        return check_records(run("logs", cid, private=True, timeout=90), total, lines, files)
    finally:
        original()
        run("rm", "--force", cid, private=True)
