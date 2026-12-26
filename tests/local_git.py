"""A disposable smart Git HTTP origin, bound only to loopback."""

import os
import secrets
import subprocess
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


class Repository:
    def __init__(self, folder):
        self.home = folder / "git"
        self.home.mkdir(mode=0o700)
        self.env = {
            "HOME": str(self.home),
            "PATH": os.environ["PATH"],
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_TERMINAL_PROMPT": "0",
        }
        self.name = secrets.token_hex(12) + ".git"
        self.commands = []
        self.git("init", "-b", "main", "seed")
        self.git(
            "-C",
            "seed",
            "-c",
            "user.name=Tester",
            "-c",
            "user.email=test@example.org",
            "commit",
            "--allow-empty",
            "-m",
            "Initial fixture",
        )
        self.git("clone", "--bare", "seed", self.name)

    def git(self, *args):
        return subprocess.run(
            ["git", *args],
            cwd=self.home,
            env=self.env,
            check=True,
            timeout=10,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def head(self, branch):
        return self.git("-C", self.name, "rev-parse", "refs/heads/" + branch)

    def integrate(self, sha):
        before = self.head("main")
        self.git("-C", self.name, "merge-base", "--is-ancestor", before, sha)
        tree = self.git("-C", self.name, "rev-parse", sha + "^{tree}")
        merged = self.git(
            "-C",
            self.name,
            "-c",
            "user.name=Forge",
            "-c",
            "user.email=forge@example.org",
            "commit-tree",
            tree,
            "-p",
            before,
            "-p",
            sha,
            "-m",
            "Merge pull request #2",
        )
        self.git("-C", self.name, "update-ref", "refs/heads/main", merged, before)
        return merged


@contextmanager
def local_git(folder):
    repo = Repository(folder)

    class Origin(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def handle_rpc(self):
            path = urlsplit(self.path)
            length = int(self.headers.get("content-length", 0))
            if (self.command, path.path, path.query) not in {
                ("GET", "/" + repo.name + "/info/refs", "service=git-upload-pack"),
                ("POST", "/" + repo.name + "/git-upload-pack", ""),
                ("GET", "/" + repo.name + "/info/refs", "service=git-receive-pack"),
                ("POST", "/" + repo.name + "/git-receive-pack", ""),
            } or not 0 <= length <= 1000000:
                self.send_error(404)
                return
            repo.commands.append((self.command, path.path))
            env = {
                **repo.env,
                "GIT_PROJECT_ROOT": str(repo.home),
                "GIT_HTTP_EXPORT_ALL": "1",
                "REMOTE_USER": "fixture",
                "REMOTE_ADDR": "127.0.0.1",
                "PATH_INFO": path.path,
                "QUERY_STRING": path.query,
                "REQUEST_METHOD": self.command,
                "CONTENT_TYPE": self.headers.get("content-type", ""),
                "CONTENT_LENGTH": str(length),
                "HTTP_GIT_PROTOCOL": "version=2" if self.headers.get("git-protocol") == "version=2" else "",
            }
            raw = subprocess.run(
                ["git", "http-backend"],
                env=env,
                cwd=repo.home,
                input=self.rfile.read(length),
                capture_output=True,
                timeout=10,
                check=True,
            ).stdout
            headers, contents = raw.split(b"\r\n\r\n", 1)
            fields = dict(line.split(": ", 1) for line in headers.decode().split("\r\n"))
            self.send_response(int(fields.pop("Status", "200 OK").split()[0]))
            for name, value in fields.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(contents)))
            self.end_headers()
            self.wfile.write(contents)

        do_GET = do_POST = handle_rpc

    with ThreadingHTTPServer(("127.0.0.1", 0), Origin) as server:
        repo.url = f"http://127.0.0.1:{server.server_port}/{repo.name}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield repo
        finally:
            server.shutdown()
            thread.join(timeout=3)
