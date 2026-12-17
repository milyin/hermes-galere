"""Per-turn Manager RPC on a private Unix socket.

A Hermes chat client can be served by a multiplexed gateway. Client environment
variables do not constitute a profile credential channel. Keep the App key and
installation tokens in the owner process and expose only Manager operations.
"""

from __future__ import annotations

import json
import socket
import socketserver
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from .store import Error, encode

ALLOWED = frozenset({"scan", "inspect", "intake", "confirm", "close", "feedback"})
LIMIT = 16 * 1024 * 1024


def perform(manager, action, data):
    if action not in ALLOWED:
        raise Error("Unknown GitHub Manager action")
    return manager.scan() if action == "scan" else getattr(manager, action)(data)


@contextmanager
def serve(store, run, manager):
    project = run["project"]
    calls = {"reads": 0, "last_error": ""}

    class Request(socketserver.StreamRequestHandler):
        def handle(self):
            self.connection.settimeout(10)
            try:
                payload = json.loads(self.rfile.readline(128000))
                with store.transaction(read=True) as tx:
                    current = tx.run(run["id"])
                    if (
                        current["handled"]
                        or current["cancel"]
                        or current["worker"] != "GitHubManager"
                        or tx.project(project)["paused"]
                    ):
                        raise Error("This Manager invocation is no longer active")
                result = perform(manager, payload["action"], payload["data"])
                response = encode({"ok": True, "value": result}).encode()
                if len(response) > LIMIT:
                    raise Error("Too much GitHub history. Narrow the query.")
                if payload["action"] in {"scan", "inspect"}:
                    calls["reads"] += 1
            except Error as exc:
                calls["last_error"] = str(exc)[:350]
                response = encode({"ok": False, "error": str(exc)[:500]}).encode()
            except Exception:
                response = encode(
                    {"ok": False, "error": "Manager action failed. Check source data."}
                ).encode()
            try:
                self.wfile.write(response + b"\n")
            except OSError:
                # The caller can discover a committed change by re-reading.
                pass

    with tempfile.TemporaryDirectory(prefix="galere-", dir="/tmp") as directory:
        path = str(Path(directory) / "manager.sock")
        with socketserver.UnixStreamServer(path, Request) as server:
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
            thread.start()
            with store.transaction("supervisor") as tx:
                tx.set_option("manager-" + project, {"path": path, "run": run["id"]})
            try:
                yield calls
            finally:
                with store.transaction("supervisor") as tx:
                    tx.set_option("manager-" + project, None)
                server.shutdown()
                thread.join(timeout=2)


def call(store, project, action, data):
    with store.transaction(read=True) as tx:
        connection = tx.option("manager-" + project)
        if not connection or tx.run(connection["run"])["handled"]:
            raise Error("Run the GitHub Manager schedule to access the repository")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(90)
            client.connect(connection["path"])
            client.sendall(encode(dict(action=action, data=data)).encode() + b"\n")
            with client.makefile("rb") as stream:
                result = json.loads(stream.readline(LIMIT + 1))
    except (OSError, ValueError):
        raise Error("Manager connection interrupted. Check existing work before retrying.") from None
    if not result["ok"]:
        raise Error(result["error"])
    return result["value"]
