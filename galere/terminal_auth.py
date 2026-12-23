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
            selector = os.environ.get("GH_TOKEN") or os.environ.get("GH_CONFIG_DIR", "")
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
def credentials(store, run, apps):
    """Serve only this session's original installation groups, serializing cache refreshes."""
    from . import github, host
    from .store import Error

    binary = shutil.which("gh")
    if not binary:
        raise Error("Install GitHub CLI on the Hermes host before connecting.")
    binary = os.path.abspath(binary)
    worker = run["worker"]
    groups = github.grant_groups(run["context"]["project"], worker)
    choices = {}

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
        # Empty private directories select installations without pinning a token on disk.
        auth = github.cli_settings(home)
        names = {}
        for index, group in enumerate(groups, 1):
            name = github.config_variable(index)
            directory = Path(home) / name
            directory.mkdir(mode=0o700)
            auth[name] = str(directory)
            choices[str(directory)] = group
            names.update(dict.fromkeys(group[1], name))
            # Threads opened before the switch to GH_CONFIG_DIR can still use their old prefix.
            if index > 1:
                legacy = f"GH_TOKEN_{index}"
                auth[legacy] = legacy
                choices[legacy] = group
        auth.update(
            PATH=folder + os.pathsep + os.environ.get("PATH", os.defpath),
            GIT_CONFIG_VALUE_1="!" + shlex.quote(str(launcher)) + " auth git-credential",
        )
        with socketserver.UnixStreamServer(address, Grant) as server:
            thread = Thread(target=copy_context().run, args=(server.serve_forever, 0.1), daemon=True)
            thread.start()
            try:
                yield auth, names
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    _launch(*sys.argv[1:])
