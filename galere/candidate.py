"""Offline repair commands, separate from the gateway's home and network."""

import shutil
import subprocess
import tempfile
from pathlib import Path

from . import logs
from .store import Error

UNAVAILABLE = "Offline repair needs bubblewrap with user namespaces. No host shell fallback is available."


def run(path, command):
    sandbox = shutil.which("bwrap")
    if not sandbox:
        raise Error(UNAVAILABLE)
    # No host home, runtime sockets, network, installed plugin or repository
    # metadata. Only this candidate survives the invocation.
    args = [sandbox, "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL"]
    for directory in ("/usr", "/bin", "/sbin", "/lib", "/lib64"):
        if Path(directory).exists():
            args.extend(["--ro-bind", directory, directory])
    args.extend(
        [
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",
            "--bind",
            str(path),
            "/candidate",
            "--tmpfs",
            "/candidate/.git",
            "--chdir",
            "/candidate",
            "--",
            "/bin/sh",
            "-c",
            command,
        ]
    )
    try:
        with tempfile.TemporaryFile() as output:
            result = subprocess.run(
                args,
                env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/tmp", "LANG": "C.UTF-8"},
                cwd="/",
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                timeout=90,
            )
            output.seek(0)
            text = output.read(32000).decode(errors="replace")
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Error(
            "Could not finish the offline repair command. Check bubblewrap and the time limit."
        ) from exc
    if result.returncode and text.startswith("bwrap:"):
        raise Error(UNAVAILABLE)
    return {"exit": result.returncode, "output": logs.redact(text)}
