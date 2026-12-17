"""GitHub App authentication and the project-specific repository boundary."""

from __future__ import annotations

import base64
import json
import re
import time
from urllib.parse import quote

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from . import host
from .config import selected_app
from .store import Error, encode

API = "https://api.github.com"
HEADERS = {
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "hermes-galere",
}
LINK = re.compile(r"https://github\.com/([a-zA-Z0-9-]+/[\w.-]+)/(issues|pull)/([1-9]\d*)/?(?:#[\w-]+)?$")


def reference(cfg, link, kind=None):
    match = LINK.fullmatch(link) if isinstance(link, str) else None
    if not match or (kind and kind != match[2]):
        raise Error("Expected a GitHub link to a configured repository")
    repo = next((r for r in cfg["repositories"] if r["name"].lower() == match[1].lower()), None)
    if not repo:
        raise Error("Repository is outside this project")
    return repo, match[2], int(match[3])


def canonical(cfg, link, kind):
    repo, _, number = reference(cfg, link, kind)
    return f"https://github.com/{repo['name']}/{kind}/{number}"


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=")


def jwt(app_id, secret, now):
    """Sign the short App assertion locally. Only an installation token reaches a Worker."""
    try:
        text = secret.strip()
        if text.startswith("{"):
            text = json.loads(text)[str(app_id)]
        key = serialization.load_pem_private_key(base64.b64decode(text, validate=True), password=None)
        header = _b64(b'{"alg":"RS256","typ":"JWT"}')
        claims = _b64(encode({"iss": str(app_id), "iat": int(now) - 60, "exp": int(now) + 540}).encode())
        body = header + b"." + claims
        sig = key.sign(body, padding.PKCS1v15(), hashes.SHA256())
        return (body + b"." + _b64(sig)).decode()
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Error(
            f"Set the base64 RSA private key for GitHub App {app_id} in Galère plugin settings"
        ) from None


def request(client, method, path, token, body=None):
    if not path.startswith("/") or ".." in path.split("/"):
        raise Error("Invalid GitHub endpoint")
    try:
        response = client.request(
            method,
            API + path,
            json=body,
            headers={**HEADERS, "Authorization": "Bearer " + token},
            timeout=15,
            follow_redirects=False,
        )
        if response.status_code not in (200, 201, 202, 204):
            raise Error(
                f"GitHub returned {response.status_code} for {method} {path.split('?')[0]}. "
                "Check installation access, permissions and rate limits."
            )
        return response.json() if response.content else {}
    except (httpx.HTTPError, json.JSONDecodeError):
        raise Error(
            "GitHub request failed. Check connectivity and reconcile before retrying a write."
        ) from None


class Apps:
    def __init__(self, secret=host.secret, client=httpx, clock=time.time):
        self.secret, self.client, self.clock = secret, client, clock
        self.cache = {}

    def token(self, app, repos):
        return self._grant(app, repos)[0]

    def _grant(self, app, repos):
        owners = {r.split("/")[0].lower() for r in repos}
        if len(owners) != 1:
            raise Error("An installation must belong to one repository owner")
        key = (app["id"], app["installation"], app["slug"], tuple(sorted(repos)))
        expires, token, permissions = self.cache.get(key, (0, "", {}))
        now = self.clock()
        if now >= expires:
            secret = self.secret()
            if not secret:
                raise Error(
                    "No GitHub App key in this profile. Set it in the default Hermes "
                    "profile under Plugins → Galère → Settings."
                )
            assertion = jwt(app["id"], secret, now)
            info = request(self.client, "GET", "/app", assertion)
            if info.get("id") != app["id"] or info.get("slug") != app["slug"]:
                raise Error("GitHub App ID and slug do not match")
            result = request(
                self.client,
                "POST",
                f"/app/installations/{app['installation']}/access_tokens",
                assertion,
                {"repositories": [r.split("/")[1] for r in repos]},
            )
            names = {r["full_name"].lower() for r in result.get("repositories", [])}
            if names != {r.lower() for r in repos} or not result.get("token"):
                raise Error("GitHub did not grant the requested repository scope")
            token = result["token"]
            permissions = result.get("permissions") or {}
            self.cache[key] = (now + 3300, token, permissions)
        return token, permissions

    def grants(self, cfg, worker):
        groups = {}
        for repo in cfg["repositories"]:
            app = selected_app(cfg, repo, worker)
            key = app["id"], app["installation"], app["slug"]
            groups.setdefault(key, []).append(repo["name"])
        grants = {}
        for (app_id, install, slug), repos in groups.items():
            token = self.token(dict(id=app_id, installation=install, slug=slug), repos)
            for name in repos:
                grants[name] = token
        return grants

    def backup(self, cfg, backup):
        token = self.token(cfg["apps"][backup["app"]], [backup["name"]])
        return "https://github.com/" + backup["name"] + ".git", git_auth(token)

    def verify(self, cfg):
        checked = []
        for repo in cfg["repositories"]:
            groups = {}
            for name in ("GitHubManager", "ProjectManager", *cfg["workers"]):
                app = selected_app(cfg, repo, name)
                key = app["id"], app["installation"], app["slug"]
                role = cfg["workers"].get(name, {}).get("role", name)
                groups.setdefault(key, (app, set()))[1].add(role)
            for app, roles in groups.values():
                item = {"repository": repo["name"], "identity": app["slug"] + "[bot]"}
                token, permissions = self._grant(app, [repo["name"]])
                path = "/repos/" + repo["name"]
                request(self.client, "GET", path + "/branches/" + quote(repo["branch"], safe=""), token)
                person = request(self.client, "GET", "/users/" + cfg["operator"], token)
                if person.get("type") != "User" or person["login"].lower() != cfg["operator"].lower():
                    raise Error("Choose a human operator account distinct from automation")
                missing = permission_gaps(roles, permissions)
                if missing:
                    item["warning"] = "Check permissions for " + ", ".join(missing)
                checked.append(item)
        return checked


def permission_gaps(roles, grants):
    """Report likely limits without requiring broad access for a specialized App."""
    expected = {}
    if roles & {"GitHubManager", "ProjectManager", "Architect", "QA"}:
        expected["issues"] = "write"
    if roles & {"Developer", "Merger"}:
        expected["contents"] = "write"
    if roles & {"GitHubManager", "Developer", "Merger", "Reviewer"}:
        expected["pull_requests"] = "write" if "Developer" in roles else "read"
    if "Reviewer" in roles and grants.get("issues") != "write":
        expected["pull_requests"] = "write"
    return [
        f"{key.replace('_', ' ')} ({level})"
        for key, level in expected.items()
        if grants.get(key) not in {level, "write", "admin"}
    ]


def git_auth(token):
    return {
        "GH_TOKEN": token,
        "GH_PROMPT_DISABLED": "1",
        "GH_NO_UPDATE_NOTIFIER": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_COUNT": "2",
        "GIT_CONFIG_KEY_0": "credential.helper",
        "GIT_CONFIG_VALUE_0": "",
        "GIT_CONFIG_KEY_1": "credential.https://github.com.helper",
        "GIT_CONFIG_VALUE_1": "!gh auth git-credential",
    }


def worker_environment(grants):
    tokens = list(dict.fromkeys(grants.values()))
    env = git_auth(tokens[0])
    mapping = {}
    for repo, token in grants.items():
        name = "GH_TOKEN" if token == tokens[0] else "GH_TOKEN_" + str(tokens.index(token) + 1)
        env[name] = token
        mapping[repo] = name
    return env, mapping


class GitHub:
    """Only configured repositories can receive an installation token."""

    def __init__(self, cfg, grants, client=httpx):
        self.cfg = cfg
        self.grants = grants
        self.client = client

    def api(self, repo, path, method="GET", body=None):
        token = self.grants.get(repo)
        if not token:
            raise Error("No GitHub Manager grant for " + repo)
        return request(self.client, method, f"/repos/{repo}/{path}", token, body)

    def pages(self, repo, path):
        sep = "&" if "?" in path else "?"
        result = []
        for n in range(1, 101):
            page = self.api(repo, f"{path}{sep}per_page=100&page={n}")
            result.extend(page)
            if len(page) < 100:
                return result
        raise Error("GitHub result exceeds 10,000 entries. Narrow the intake label.")

    def scan(self):
        for r in self.cfg["repositories"]:
            for i in self.pages(r["name"], "issues?state=open&labels=" + quote(self.cfg["label"], safe="")):
                if not i.get("pull_request"):
                    yield i

    def issue(self, url):
        repo, _, number = reference(self.cfg, url, "issues")
        path = f"issues/{number}"
        record = self.api(repo["name"], path)
        if record.get("pull_request"):
            raise Error("A pull request cannot be the intake source")
        record["comments_log"] = self.pages(repo["name"], path + "/comments")
        return record

    def pull(self, url):
        repo, _, number = reference(self.cfg, url, "pull")
        record = self.api(repo["name"], f"pulls/{number}")
        record["reviews"] = self.pages(repo["name"], f"pulls/{number}/reviews")
        record["comments_log"] = self.pages(repo["name"], f"issues/{number}/comments")
        record["comments_log"].extend(self.pages(repo["name"], f"pulls/{number}/comments"))
        return record

    def references(self, url):
        """Find PRs in project repositories referencing this issue, including other installations."""
        repo, _, number = reference(self.cfg, url, "issues")
        result = []
        for event in self.pages(repo["name"], f"issues/{number}/timeline"):
            if event.get("event") != "cross-referenced":
                continue
            source = (event.get("source") or {}).get("issue") or {}
            candidate = (source.get("pull_request") or {}).get("html_url") or source.get("html_url")
            try:
                ref = canonical(self.cfg, candidate, "pull")
            except Error:
                continue
            if ref not in result:
                result.append(ref)
        return result

    def close(self, url):
        repo, _, number = reference(self.cfg, url, "issues")
        if self.issue(url)["state"] == "closed":
            return
        try:
            self.api(repo["name"], f"issues/{number}", "PATCH", {"state": "closed"})
        except Error:
            # GitHub might have performed the write despite a lost response.
            if self.issue(url)["state"] != "closed":
                raise
            return
        if self.issue(url)["state"] != "closed":
            raise Error("GitHub did not confirm closure")

    def label(self, url, label):
        repo, _, number = reference(self.cfg, url, "issues")

        def present():
            return any(i["name"].casefold() == label.casefold() for i in self.issue(url)["labels"])

        if present():
            return
        try:
            self.api(repo["name"], f"issues/{number}/labels", "POST", {"labels": [label]})
        except Error:
            if not present():
                raise
            return
        if not present():
            raise Error("GitHub did not confirm the requested label")
