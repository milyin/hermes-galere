"""GitHub App authentication and the project-specific repository boundary."""

from __future__ import annotations

import base64
import json
import re
import time
from urllib.parse import quote

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

from . import host
from .config import App, InvalidFields, Repository, selected_app
from .keys import signing_key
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
    key = signing_key(app_id, secret)
    header = _b64(b'{"alg":"RS256","typ":"JWT"}')
    claims = _b64(encode({"iss": str(app_id), "iat": int(now) - 60, "exp": int(now) + 540}).encode())
    body = header + b"." + claims
    sig = key.sign(body, padding.PKCS1v15(), hashes.SHA256())
    return (body + b"." + _b64(sig)).decode()


class GitHubResponseError(Error):
    def __init__(self, status, method, path):
        self.status = status
        hint = "Check installation access, permissions and rate limits."
        if status == 401 and path == "/app":
            hint = "Match the App ID to its private key. Check the gateway clock and import the key again if needed."
        elif status == 403:
            hint = "Check App permissions, pending organization approval and GitHub rate limits."
        elif status == 429:
            hint = "Wait for the GitHub rate limit to reset before retrying."
        elif status in {404, 422} and path.endswith("/access_tokens"):
            hint = "Check the installation ID and grant this App access to the selected repositories."
        super().__init__(f"GitHub returned {status} for {method} {path.split('?')[0]}. {hint}")


def request(client, method, path, token, body=None, *, deadline=None):
    if not path.startswith("/") or ".." in path.split("/"):
        raise Error("Invalid GitHub endpoint")
    timeout = 15 if deadline is None else min(15, deadline - time.monotonic())
    if timeout <= 0:
        raise Error("The GitHub check timed out. Check again.")
    try:
        response = client.request(
            method,
            API + path,
            json=body,
            headers={**HEADERS, "Authorization": "Bearer " + token},
            timeout=timeout,
            follow_redirects=False,
        )
        if response.status_code not in (200, 201, 202, 204):
            raise GitHubResponseError(response.status_code, method, path)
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

    def credentials(self):
        try:
            return (self.secret() or "").strip()
        except Exception:
            # A secret provider can include private data in its error.
            raise Error("Could not read the default profile’s secret settings.") from None

    def _identity(self, app_id, *, secret=None, deadline=None):
        if secret is None:
            secret = self.credentials()
        if not secret:
            raise Error(
                "Import your GitHub App's .pem file in Galère or run hermes galere-import-key "
                "in the default Hermes profile."
            )
        assertion = jwt(app_id, secret, self.clock())
        info = request(self.client, "GET", "/app", assertion, deadline=deadline)
        if (
            not isinstance(info, dict)
            or info.get("id") != app_id
            or not isinstance(info.get("slug"), str)
            or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}", info["slug"])
        ):
            raise Error("Check the App ID and key against the same GitHub App registration.")
        return assertion, info["slug"]

    def check_app(self, app_id, secret, deadline):
        """Check the standard project or backup permissions without minting repository tokens."""
        assertion, slug = self._identity(app_id, secret=secret, deadline=deadline)
        backup = False
        missing = None
        page = 1
        while time.monotonic() < deadline:
            results = request(
                self.client,
                "GET",
                f"/app/installations?per_page=100&page={page}",
                assertion,
                deadline=deadline,
            )
            if not isinstance(results, list):
                raise Error("GitHub did not return the App installations. Check again.")
            for item in results:
                if (
                    not isinstance(item, dict)
                    or item.get("app_id") != app_id
                    or not item.get("id")
                    or item.get("suspended_at")
                ):
                    continue
                grants = item.get("permissions")
                if not isinstance(grants, dict):
                    raise Error("GitHub did not report the installation permissions. Check again.")
                gaps = permission_gaps({"GitHubManager", "Developer"}, grants)
                if not gaps:
                    return {"slug": slug, "backup": True}
                if missing is None or len(gaps) < len(missing):
                    missing = gaps
                backup |= grants.get("contents") in {"write", "admin"}
            if len(results) < 100:
                if missing:
                    result = {
                        "slug": slug,
                        "backup": backup,
                        "error": f"To connect a project, grant {slug} " + ", ".join(missing) + " on GitHub.",
                    }
                    if not backup:
                        result["backup_error"] = (
                            f"To restore a backup, grant {slug} Contents read and write access on GitHub."
                        )
                    return result
                return {
                    "slug": slug,
                    "backup": False,
                    "error": f"{slug} authenticated. Install the App on GitHub or resume its suspended installation.",
                }
            page += 1
        raise Error("The installation check timed out. Check again.")

    def discover(self, app_id, repository):
        """Only return the public identifiers needed by the form. Never list other installations."""
        if type(app_id) is not int or app_id <= 0:
            raise InvalidFields({"apps.default.id": "Enter the numeric App ID from the registration."})
        name = Repository.parse({"name": repository})["name"]
        assertion, slug = self._identity(app_id)
        try:
            installation = request(self.client, "GET", f"/repos/{name}/installation", assertion)
        except GitHubResponseError as exc:
            if exc.status == 404:
                raise Error(
                    f"{slug} authenticated, but GitHub could not find its installation on {name}. "
                    "Check the repository name or use Install App and select this repository."
                ) from None
            raise
        if installation.get("app_id") != app_id or not installation.get("id"):
            raise Error("The installation does not match this App. Check the repository and App ID.")
        if installation.get("suspended_at"):
            raise Error("The App is suspended. Ask its owner to resume the installation on GitHub.")
        return App.parse({"id": app_id, "slug": slug, "installation": installation["id"]})

    def _grant(self, app, repos, *, fresh=False):
        owners = {r.split("/")[0].lower() for r in repos}
        if len(owners) != 1:
            raise Error("An installation must belong to one repository owner")
        key = (app["id"], app["installation"], app["slug"], tuple(sorted(repos)))
        expires, token, permissions = self.cache.get(key, (0, "", {}))
        now = self.clock()
        if fresh or now >= expires:
            assertion, slug = self._identity(app["id"])
            if slug != app["slug"]:
                raise Error(f"GitHub reports the App slug {slug}. Use that slug or check the App ID.")
            result = request(
                self.client,
                "POST",
                f"/app/installations/{app['installation']}/access_tokens",
                assertion,
                {"repositories": [r.split("/")[1] for r in repos]},
            )
            names = {r["full_name"].lower() for r in result.get("repositories", [])}
            if names != {r.lower() for r in repos} or not result.get("token"):
                raise Error(
                    "GitHub did not grant the requested repository scope. Check which repositories the installation can access."
                )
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

    def _connection_grant(self, app, repo):
        """Check the current key and permissions even after successful form validation."""
        try:
            return self._grant(app, [repo], fresh=True)
        except Error as exc:
            raise InvalidFields({"prerequisites": str(exc)}) from exc

    def backup(self, cfg, backup):
        token, permissions = self._connection_grant(cfg["apps"][backup["app"]], backup["name"])
        if permissions.get("contents") not in {"write", "admin"}:
            raise InvalidFields(
                {"prerequisites": "Grant the App Contents read and write access on the backup repository."}
            )
        return "https://github.com/" + backup["name"] + ".git", git_auth(token)

    def verify(self, cfg, *, check_label=False, connecting=False):
        checked = []
        for index, repo in enumerate(cfg["repositories"]):
            groups = {}
            for name in ("GitHubManager", "ProjectManager", *cfg["workers"]):
                app = selected_app(cfg, repo, name)
                key = app["id"], app["installation"], app["slug"]
                role = cfg["workers"].get(name, {}).get("role", name)
                groups.setdefault(key, (app, set()))[1].add(role)
            for app, roles in groups.values():
                item = {"repository": repo["name"], "identity": app["slug"] + "[bot]"}
                if connecting:
                    token, permissions = self._connection_grant(app, repo["name"])
                else:
                    token, permissions = self._grant(app, [repo["name"]])
                missing = permission_gaps(roles, permissions)
                if missing and connecting:
                    message = (
                        f"Grant {app['slug']} "
                        + ", ".join(missing)
                        + f" on {repo['name']} and verify access again."
                    )
                    raise InvalidFields({"prerequisites": message})
                path = "/repos/" + repo["name"]
                try:
                    request(self.client, "GET", path + "/branches/" + quote(repo["branch"], safe=""), token)
                except GitHubResponseError as exc:
                    if exc.status == 404:
                        raise InvalidFields(
                            {
                                f"repositories.{index}.branch": f"Cannot see branch {repo['branch']} in {repo['name']}. Check the branch name and the App’s Contents access."
                            }
                        ) from None
                    raise
                try:
                    person = request(self.client, "GET", "/users/" + cfg["operator"], token)
                except GitHubResponseError as exc:
                    if exc.status == 404:
                        raise InvalidFields(
                            {
                                "operator": "GitHub could not find that login. Enter your personal account name."
                            }
                        ) from None
                    raise
                if person.get("type") != "User" or person["login"].lower() != cfg["operator"].lower():
                    raise InvalidFields(
                        {"operator": "Choose a human operator account distinct from automation"}
                    )
                if check_label and "GitHubManager" in roles:
                    try:
                        request(self.client, "GET", path + "/labels/" + quote(cfg["label"], safe=""), token)
                        item["label_status"] = "present"
                    except GitHubResponseError as exc:
                        item["label_status"] = "missing" if exc.status == 404 else "unknown"
                    except Error:
                        item["label_status"] = "unknown"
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
