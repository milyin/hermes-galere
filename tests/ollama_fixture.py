"""Isolated supervisor for scheduler interruptions after Ollama shell calls."""

import os
import ssl
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import psutil

from galere import github, ollama, runs, runtime, workspace
from galere.store import Store, encode

from .fake import ISSUE, PR, Forge
from .local_github import local_github
from .process_fixture import Local


def supervise(root, run_id, phase):
    apps = Local()
    apps.client = None
    fast_reply = phase in {"reply", "commit", "contention", "workspace"}
    start = time.monotonic()

    def monotonic():
        if fast_reply:
            # Keep both barriers inside one supervisor heartbeat even on a busy host.
            return start
        # Advance only the supervisor's turn deadline, never the command clock.
        return time.monotonic() + (86400 if (root / "expire").exists() else 0)

    def sleep(seconds):
        # The supervisor has checked for interruption and entered the verification wait.
        if phase == "recovery":
            forge.pull = read_pull
            return
        (root / "ready").touch()
        time.sleep(seconds)

    def request(store, check, timeout, *, backend="http", payload=None):
        if payload is None:
            return dict(models=[dict(name=ollama.PREFERRED)])
        last = payload["messages"][-1]
        if last["role"] == "tool":
            assert last["content"] == "Exit code 0\n"
            if fast_reply:
                if phase == "reply":
                    script = 'touch "$1/ready"; while [ ! -f "$1/resume" ]; do sleep 0.01; done'
                    code, _, _ = ollama._call(["sh", "-c", script, "model", str(root)], b"", check, timeout)
                    assert code == 0
                with store.transaction(read=True) as tx:
                    raw = encode(dict(request=tx.run(run_id)["request"], status="ready"))
                return dict(model=ollama.PREFERRED, done=True, message=dict(role="assistant", content=raw))
            if phase in {"verification", "recovery", "read"}:
                with store.transaction(read=True) as tx:
                    run = tx.run(run_id)
                forge.publish(run)
                raw = encode(
                    dict(request=run["request"], status="ready", links=dict(task=ISSUE, delivery=PR))
                )
                return dict(model=ollama.PREFERRED, done=True, message=dict(role="assistant", content=raw))
            if phase == "model":
                # Exercise the actual client wait and shutdown with a local stand-in.
                args = ["sh", "-c", 'touch "$1"; exec sleep 15', "model", str(root / "ready")]
                ollama._call(args, b"", check, timeout)
                raise AssertionError("Expected the model request to be interrupted")
            command = "echo $$ > second; touch ready; sleep 1.8; echo late > second-marker"
        elif phase == "workspace":
            # Keep the barrier outside the directory that can be removed or renamed.
            command = """
                echo $$ > "$CONTROL/parent"
                sh -c '
                    write_late() {
                        while [ ! -f "$CONTROL/release" ]; do sleep 0.05; done
                        mkdir -p "$DEST" && echo late >> "$DEST/marker"
                    }
                    echo $$ > "$CONTROL/pid"
                    while [ ! -f "$CONTROL/release" ]; do
                        if [ -f "$CONTROL/handoff" ]; then
                            write_late &
                            echo $! > "$CONTROL/child"
                            exit 0
                        fi
                        sleep 0.05
                    done
                    write_late
                ' >/dev/null 2>&1 &
                while [ ! -s "$CONTROL/pid" ]; do sleep 0.01; done
            """
        else:
            delay = "sleep 1.8"
            if phase == "read" or fast_reply:
                delay = "while [ ! -f release ]; do sleep 0.05; done"
            command = f"""
                cat
                echo $$ > parent
                sh -c 'echo $$ > pid; {delay}; echo late >> marker' >/dev/null 2>&1 &
                while [ ! -s pid ]; do sleep 0.01; done
                exit 0
            """
        call = dict(function=dict(name="shell", arguments=dict(command=command)))
        return dict(model=ollama.PREFERRED, done=True, message=dict(role="assistant", tool_calls=[call]))

    defer = runs.defer_check

    def defer_check(*args, **kwargs):
        # The slot is available to other work as soon as the saved reply commits.
        (root / "before-defer").write_text(str(live_commands(root)))
        return defer(*args, **kwargs)

    complete = runtime.complete

    def save(store, *args, **kwargs):
        if phase in {"commit", "contention", "workspace"}:
            (root / "ready").touch()
            while not (root / "resume").exists():
                time.sleep(0.01)
        if phase == "contention":
            connect = store.connect

            def trace(statement):
                if statement == "BEGIN IMMEDIATE":
                    saving = root / "saving"
                    (root / "retrying" if saving.exists() else saving).touch()

            def traced_connect():
                conn = connect()
                conn.set_trace_callback(trace)
                return conn

            with patch.object(store, "connect", traced_connect):
                return complete(store, *args, **kwargs)
        saved = complete(store, *args, **kwargs)
        if saved:
            (root / "at-save").write_text(str(live_commands(root)))
        return saved

    def prepare(store, run, auth):
        if phase == "workspace":
            folder = workspace.directory(store, run)
            return folder, dict(PATH=os.defpath, CONTROL=str(root), DEST=str(folder)), []
        return root, dict(PATH=os.defpath), []

    with (
        patch.object(ollama, "_request", request),
        patch.object(runtime, "time", SimpleNamespace(monotonic=monotonic, sleep=sleep)),
        ExitStack() as stack,
        patch.object(runs, "defer_check", defer_check),
    ):
        if fast_reply:
            stack.enter_context(patch.object(runtime, "complete", save))
        if phase == "read":
            api = stack.enter_context(local_github(root))
            forge = api.forge
            stack.enter_context(patch.object(github, "API", api.base))
            tls = ssl.create_default_context(cafile=api.env["SSL_CERT_FILE"])
            apps.client = stack.enter_context(httpx.Client(verify=tls, trust_env=False))
            respond = api.request

            def slow_read(method, path, *args):
                if method == "GET" and path.endswith("/pulls/2"):
                    # Outlast the scheduler's four-second grace while remaining
                    # within the production GitHub client's request timeout.
                    (root / "reading").touch()
                    time.sleep(8)
                return respond(method, path, *args)

            api.request = slow_read
        else:
            forge = Forge(lambda *args, **kwargs: None)
            forge.open()
            read_pull = forge.pull

            def unavailable(_url, *, verify_counts=False):
                raise github.Unavailable("Waiting for the PR read.")

            if phase in {"verification", "recovery"}:
                forge.pull = unavailable
            stack.enter_context(patch.object(runtime, "GitHub", return_value=forge))
        runtime.supervise(Store(root / "store"), run_id, apps=apps, prepare=prepare)

    # Snapshot before scheduler reconciliation or process exit can hide a survivor.
    (root / "survivors").write_text(str(live_commands(root)))


def live_commands(root):
    groups = {int(path.read_text()) for path in (root / "parent", root / "second") if path.exists()}
    live = []
    for proc in psutil.process_iter():
        try:
            if os.getpgid(proc.pid) in groups and proc.status() != psutil.STATUS_ZOMBIE:
                live.append(proc.pid)
        except (ProcessLookupError, psutil.NoSuchProcess):
            pass
    return live


if __name__ == "__main__":
    supervise(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
