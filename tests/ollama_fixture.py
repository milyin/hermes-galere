"""Isolated supervisor for scheduler interruptions between Ollama shell calls."""

import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import psutil

from galere import ollama, runtime
from galere.store import Store

from .process_fixture import Local


def supervise(root, run_id, phase):
    def monotonic():
        # Advance only the supervisor's turn deadline, never the command clock.
        return time.monotonic() + (86400 if (root / "expire").exists() else 0)

    def request(store, check, timeout, *, backend="http", payload=None):
        if payload is None:
            return dict(models=[dict(name=ollama.PREFERRED)])
        last = payload["messages"][-1]
        if last["role"] == "tool":
            assert last["content"] == "Exit code 0\n"
            if phase == "model":
                # Exercise the actual client wait and shutdown with a local stand-in.
                args = ["sh", "-c", 'touch "$1"; exec sleep 15', "model", str(root / "ready")]
                ollama._call(args, b"", check, timeout)
                raise AssertionError("Expected the model request to be interrupted")
            command = "echo $$ > second; touch ready; sleep 1.8; echo late > second-marker"
        else:
            command = """
                cat
                echo $$ > parent
                sh -c 'echo $$ > pid; sleep 1.8; echo late > marker' >/dev/null 2>&1 &
                while [ ! -s pid ]; do sleep 0.01; done
                exit 0
            """
        call = dict(function=dict(name="shell", arguments=dict(command=command)))
        return dict(model=ollama.PREFERRED, done=True, message=dict(role="assistant", tool_calls=[call]))

    checkout = (root, dict(PATH=os.defpath), [])
    with (
        patch.object(ollama, "_request", request),
        patch.object(runtime, "time", SimpleNamespace(monotonic=monotonic)),
    ):
        runtime.supervise(Store(root / "store"), run_id, apps=Local(), prepare=lambda *_: checkout)

    # Snapshot before scheduler reconciliation or process exit can hide a survivor.
    groups = {int(path.read_text()) for path in (root / "parent", root / "second") if path.exists()}
    live = []
    for proc in psutil.process_iter():
        try:
            if os.getpgid(proc.pid) in groups and proc.status() != psutil.STATUS_ZOMBIE:
                live.append(proc.pid)
        except (ProcessLookupError, psutil.NoSuchProcess):
            pass
    (root / "survivors").write_text(str(live))


if __name__ == "__main__":
    supervise(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
