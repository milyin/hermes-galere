"""Small, stateful HTTPS origin for real gh and GitHub REST integration checks.

Only loopback is bound. Every request must use a synthetic actor, and an
unimplemented route is an error. This deliberately models the subset we use.
"""

import base64
import ipaddress
import json
import ssl
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID

from .fake import HEAD, ISSUE, PR, Forge, item
from .local_git import local_git


def localhost_tls(folder):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False
        )
        .sign(key, hashes.SHA256())
    )
    path, private = folder / "fixture.pem", folder / "fixture.key"
    path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(path, private)
    private.unlink()
    return ctx, path


class API:
    def __init__(self):
        self.forge = Forge(lambda *a, **kw: None)
        self.forge.open()
        self.head = HEAD
        self.requests = []
        self.unexpected = []
        self.merged = []
        self.tokens = {
            "fixture-grant": "example[bot]",
            "fixture-manager": "manager[bot]",
            "fixture-architect": "architect[bot]",
        }
        self.rotate_key()
        self.permissions = dict(
            issues="write", contents="write", pull_requests="write", checks="read", statuses="read"
        )
        self.issued = 0
        self.labels = {"build", "galere", "umbrella"}

    def rotate_key(self):
        self.app = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        return self.app_pem()

    def app_pem(self):
        return self.app.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )

    def app_secret(self):
        return base64.b64encode(self.app_pem()).decode()

    def installation(self, method, path, assertion, body):
        header, claims, signature = [
            base64.urlsafe_b64decode(i + "=" * (-len(i) % 4)) for i in assertion.split(".")
        ]
        self.app.public_key().verify(
            signature, assertion.rsplit(".", 1)[0].encode(), padding.PKCS1v15(), hashes.SHA256()
        )
        payload = json.loads(claims)
        assert json.loads(header)["alg"] == "RS256"
        assert payload["iss"] == "1" and payload["iat"] <= time.time() < payload["exp"]
        if path == "/api/v3/app":
            assert method == "GET"
            return dict(id=1, slug="example")
        if path.split("?")[0] == "/api/v3/app/installations":
            assert method == "GET"
            return [dict(id=1, app_id=1, suspended_at=None, permissions=self.permissions)]
        if path == "/api/v3/repos/demo/project/installation":
            assert method == "GET"
            return dict(id=1, app_id=1)
        assert method == "POST" and path == "/api/v3/app/installations/1/access_tokens"
        assert body == {"repositories": ["project"]}
        self.issued += 1
        return dict(
            token="fixture-grant", repositories=[dict(full_name="demo/project")], permissions=self.permissions
        )

    def request(self, method, path, token, body):
        if path.startswith("/api/v3/app") or path == "/api/v3/repos/demo/project/installation":
            return self.installation(method, path, token, body)
        actor = self.tokens[token]
        self.requests.append((method, path, actor))
        issue = self.forge.issues[ISSUE]
        pr = self.forge.pulls.get(PR, {})
        if path == "/api/v3/graphql" and method == "POST":
            assert actor == "manager[bot]"
            mutation = "markPullRequestReadyForReview" if pr["draft"] else "convertPullRequestToDraft"
            assert mutation in body["query"]
            assert body["variables"] == {"id": pr["node_id"]}
            pr["draft"] = not pr["draft"]
            return {"data": {mutation: {"pullRequest": {"id": "P_2", "isDraft": pr["draft"]}}}}
        if path == "/api/graphql" and method == "POST":
            issue_info = dict(id="I_1", number=1, title=issue["title"], state=issue["state"].upper())
            pr_info = dict(
                id="P_2",
                number=2,
                title=pr.get("title", "Example"),
                state=pr.get("state", "open").upper(),
                headRefOid=self.head,
            )
            return {
                "data": {
                    "repository": {
                        "id": "R_test",
                        "issue": issue_info,
                        "pullRequest": pr_info,
                        "issueOrPullRequest": dict(issue_info, __typename="Issue"),
                        "hasIssuesEnabled": True,
                    }
                }
            }
        route = path.removeprefix("/api/v3/repos/demo/project/")
        if method == "GET":
            if route.startswith("labels/"):
                label = unquote(route.split("/", 1)[1])
                return {"name": label} if label in self.labels else None
            if route == "branches/main":
                return {"name": "main", "commit": {"sha": self.merged[-1] if self.merged else self.head}}
            if route.startswith("compare/"):
                base, head = route.removeprefix("compare/").split("...")
                common = self.git.git("-C", self.git.name, "merge-base", base, head)
                return {"status": "ahead" if common == base and head != base else "diverged"}
            if path == "/api/v3/users/operator":
                return {"type": "User", "login": "operator"}
            if route == "issues":
                return [task for task in self.forge.issues.values() if task["state"] == "open"]
            if route.startswith("issues/"):
                _, number, *tail = route.split("/")
                task = self.forge.issues.get(ISSUE.rsplit("/", 1)[0] + "/" + number)
                if task and not tail:
                    return task
                if task and tail == ["comments"]:
                    return task["comments_log"]
            if route == "issues/1/timeline":
                return (
                    [{"event": "cross-referenced", "source": {"issue": {"pull_request": {"html_url": PR}}}}]
                    if pr
                    else []
                )
            if route == "activity":
                return [dict(ref="refs/heads/feature", after=self.head, timestamp="2026-03-01T09:00:00Z")]
            if route == f"commits/{self.head}/check-suites":
                return dict(total_count=0, check_suites=[])
            if route == f"commits/{self.head}/check-runs":
                return dict(total_count=0, check_runs=[])
            if route == f"commits/{self.head}/status":
                return dict(total_count=0, statuses=[])
            if route == "pulls/2":
                return pr
            if route == "pulls/2/reviews":
                return pr["reviews"]
            if route == "issues/2/comments":
                return pr["comments_log"]
            if route == "pulls/2/comments":
                return []
        if token == "fixture-architect" and method == "POST" and route == "issues":
            assert body["labels"] == ["build"] and body["title"]
            url = ISSUE.rsplit("/", 1)[0] + "/" + str(len(self.forge.issues) + 40)
            self.forge.open(url, author=actor)
            task = self.forge.issues[url]
            task.update(title=body["title"], body=body["body"])
            return task
        if token == "fixture-grant" and method == "POST" and route == "pulls":
            assert not pr and ISSUE in body["body"] and body["base"] == "main"
            self.head = self.git.head("feature")
            pr = item(
                actor,
                PR,
                body["body"],
                state="open",
                title=body["title"],
                node_id="P_2",
                draft=body["draft"],
                merged=False,
                mergeable=True,
                head=dict(sha=self.head, ref=body["head"], repo=dict(full_name="demo/project")),
                base=dict(ref="main"),
                reviews=[],
                comments_log=[],
            )
            self.forge.pulls[PR] = pr
            return pr
        if (
            token in {"fixture-grant", "fixture-architect"}
            and method == "POST"
            and route in {"issues/1/comments", "issues/11/comments"}
        ):
            target = ISSUE + "1" if route == "issues/11/comments" else ISSUE
            comments = self.forge.issues[target]["comments_log"]
            n = len(comments) + 1
            note = item(
                actor,
                f"{target}#issuecomment-{n}",
                body["body"],
                updated_at=f"2026-01-01T04:{n if target == ISSUE else n + 10:02d}:00Z",
            )
            comments.append(note)
            return note
        if token == "fixture-grant" and method == "POST" and route == "issues/2/comments":
            assert self.head in body["body"]
            note = item(actor, PR + "#issuecomment-1", body["body"])
            pr["comments_log"].append(note)
            return note
        if token == "fixture-grant" and method == "PUT" and route == "pulls/2/merge":
            assert not pr["merged"] and body["sha"] == self.head
            assert pr["reviews"][-1]["user"]["login"] == "operator"
            assert pr["reviews"][-1]["commit_id"] == self.head
            assert body["merge_method"] == "merge"
            merged = self.git.integrate(self.head)
            pr.update(merged=True, state="closed", merge_commit_sha=merged)
            self.merged.append(merged)
            return dict(sha=merged, merged=True)
        if (
            (token in {"fixture-manager", "fixture-architect"} or self.issued)
            and method == "PATCH"
            and route == "issues/1"
        ):
            assert (self.merged or issue["comments_log"][-1]["user"]["login"] == "operator") and body == {
                "state": "closed"
            }
            issue.update(state="closed")
            return issue
        raise AssertionError((method, path))


@contextmanager
def local_github(folder):
    api = API()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def handle_api(self):
            path = urlsplit(self.path).path
            token = self.headers.get("authorization", "").split(" ")[-1]
            try:
                payload = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
                result = api.request(self.command, path, token, payload)
            except Exception:
                api.unexpected.append((self.command, path))
                self.send_error(400)
                return
            query = parse_qs(urlsplit(self.path).query)
            more = None
            if self.command == "GET" and path.endswith("/issues") and "labels" in query:
                label = query["labels"][0]
                result = [
                    issue
                    for issue in result
                    if issue["state"] == query["state"][0] and {"name": label} in issue["labels"]
                ]
                size = int(query["per_page"][0])
                page = int(query.get("page", ["1"])[0])
                if len(result) > size * page:
                    query["page"] = [str(page + 1)]
                    more = f'<https://{api.host}{path}?{urlencode(query, doseq=True)}>; rel="next"'
                result = result[(page - 1) * size : page * size]
            raw = json.dumps(result).encode()
            self.send_response(404 if result is None else 200)
            if more:
                self.send_header("Link", more)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        do_GET = do_POST = do_PATCH = do_PUT = handle_api

    context, cert = localhost_tls(folder)
    with local_git(folder) as git, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        api.git = git
        server.socket = context.wrap_socket(server.socket, server_side=True)
        api.host = "127.0.0.1:" + str(server.server_port)
        api.env = {
            "GH_HOST": api.host,
            "SSL_CERT_FILE": str(cert),
            "GH_NO_EXTENSION_UPDATE_NOTIFIER": "1",
            "HTTPS_PROXY": "http://127.0.0.1:1",
            "HTTP_PROXY": "http://127.0.0.1:1",
            "NO_PROXY": "127.0.0.1,localhost",
        }
        api.base = "https://" + api.host + "/api/v3"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield api
        finally:
            server.shutdown()
            thread.join(timeout=3)
