"""Supply short-lived App access to each GitHub CLI invocation in a held terminal."""

from __future__ import annotations

import os
import shlex
import shutil
import socket
import socketserver
import sys
import tempfile
from contextlib import contextmanager
from contextvars import copy_context
from pathlib import Path
from threading import Thread


def _launch(address, binary, *args):
    """Run in isolated Python, outside Hermes. Only the real gh gets the grant."""
    try:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(60)
            client.connect(address)
            selector = os.environ.get("GH_TOKEN") or "GH_TOKEN"
            client.sendall((selector + "\n").encode())
            with client.makefile("rb") as stream:
                token = stream.readline()
        if token.endswith(b"\n"):
            os.environ["GH_TOKEN"] = token[:-1].decode()
            # gh can itself start Git. Its helper already has this command's grant.
            os.environ["GIT_CONFIG_VALUE_1"] = "!" + shlex.quote(binary) + " auth git-credential"
            os.execv(binary, [binary, *args])
    except (OSError, ValueError):
        pass
    raise SystemExit("GitHub App access unavailable. Check the project and reconnect the Worker terminal.")


@contextmanager
def credentials(store, run, apps, directories, env):
    """Serve only this session's original installation groups, serializing cache refreshes."""
    from . import github, host
    from .store import Error

    binary = shutil.which("gh")
    if not binary:
        raise Error("Install GitHub CLI on the Hermes host before connecting.")
    binary = os.path.abspath(binary)
    worker = run["worker"]
    groups = github.grant_groups(run["context"]["project"], worker)
    names = {repo["name"]: repo["token_variable"] for repo in directories}
    choices = {names[repos[0]]: (app, repos) for app, repos in groups}
    if len(choices) != len(groups):
        raise Error("Cannot distinguish the Worker's GitHub App installations.")

    class Grant(socketserver.StreamRequestHandler):
        timeout = 5

        def handle(self):
            try:
                line = self.rfile.readline(64)
                if not line.endswith(b"\n"):
                    return
                app, repos = choices[line[:-1].decode()]
                if host.paused(store):
                    return
                with store.transaction(read=True) as tx:
                    current = tx.project(run["project"])["config"]
                if github.grant_groups(current, worker) != groups:
                    return
                token = apps.token(app, repos)
                self.wfile.write(token.encode() + b"\n")
            except Exception:
                # Close without a reply. Never expose provider diagnostics to the terminal.
                return

    # A Unix socket needs a short path. Keep executables off /tmp, which may be noexec.
    with (
        tempfile.TemporaryDirectory(prefix="galere-gh-", dir="/tmp") as home,
        tempfile.TemporaryDirectory(prefix="gh-", dir=store.root.absolute()) as folder,
    ):
        address = str(Path(home) / "grant")
        launcher = Path(folder) / "gh"
        command = shlex.join([sys.executable, "-I", __file__, address, binary])
        launcher.write_text("#!/bin/sh\nexec " + command + ' "$@"\n')
        launcher.chmod(0o700)
        if os.pathsep in folder or not os.access(launcher, os.X_OK):
            raise Error("Cannot run the GitHub CLI launcher in the Galère data directory.")
        # Keep the documented GH_TOKEN="$GH_TOKEN_2" prefix without pinning a token.
        auth = {key: value for key, value in env.items() if key not in choices}
        auth.update({name: name for name in choices if name != "GH_TOKEN"})
        auth.update(
            PATH=folder + os.pathsep + env.get("PATH", os.defpath),
            GH_CONFIG_DIR=home,
            GIT_CONFIG_VALUE_1="!" + shlex.quote(str(launcher)) + " auth git-credential",
        )
        with socketserver.UnixStreamServer(address, Grant) as server:
            thread = Thread(target=copy_context().run, args=(server.serve_forever, 0.1), daemon=True)
            thread.start()
            try:
                yield auth
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    _launch(*sys.argv[1:])
