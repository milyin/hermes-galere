"""Per-turn Manager RPC on a private Unix socket.

A Hermes chat client can be served by a multiplexed gateway. Client environment
variables do not constitute a profile credential channel. Keep the App key in the owner process.
Use this channel for actions that reconcile or change Galère state.
"""

from __future__ import annotations

import json
import socket
import socketserver
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from .prompt_templates import FollowUp, failure, refusal
from .store import Error, encode

ALLOWED = frozenset({"intake", "dependencies", "confirm", "close", "feedback"})
LIMIT = 16 * 1024 * 1024


def perform(manager, action, data):
    if action not in ALLOWED:
        raise Error("Unknown GitHub Manager action")
    return getattr(manager, action)(data)


@contextmanager
def serve(store, run, manager):
    project = run["project"]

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
                    raise FollowUp("github_narrow", "Too much GitHub history.")
            except Error as exc:
                response = encode({"ok": False, **failure(exc)}).encode()
            except Exception:
                response = encode(
                    {"ok": False, **failure(FollowUp("github_source", "Manager action failed."))}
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
                yield
            finally:
                with store.transaction("supervisor") as tx:
                    tx.set_option("manager-" + project, None)
                server.shutdown()
                thread.join(timeout=2)


def call(store, project, action, data):
    with store.transaction(read=True) as tx:
        connection = tx.option("manager-" + project)
        if not connection or tx.run(connection["run"])["handled"]:
            raise FollowUp("github_schedule")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(90)
            client.connect(connection["path"])
            client.sendall(encode(dict(action=action, data=data)).encode() + b"\n")
            with client.makefile("rb") as stream:
                result = json.loads(stream.readline(LIMIT + 1))
    except (OSError, ValueError):
        raise FollowUp("github_interrupted", "Manager connection interrupted.") from None
    if not result["ok"]:
        raise refusal(result)
    return result["value"]
