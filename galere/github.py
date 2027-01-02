"""GitHub App authentication and the project-specific repository boundary."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import shlex
import tempfile
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from urllib.parse import quote

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

from . import diagnostics, host, steps
from .config import UMBRELLA, App, InvalidFields, Repository, selected_app
from .keys import signing_key
from .prompt_templates import FollowUp
from .store import Error, encode

API = "https://api.github.com"
HEADERS = {
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "hermes-galere",
}
LINK = re.compile(r"https://github\.com/([a-zA-Z0-9-]+/[\w.-]+)/(issues|pull)/([1-9]\d*)/?(?:#[\w-]+)?$")
URLS = re.compile(r"https://github\.com/[\w-]+/[\w.-]+/(?:issues|pull)/[1-9]\d*")


def linked(body, url):
    return url.casefold() in {s.casefold() for s in URLS.findall(body or "")}


def reference(cfg, link, kind=None):
    match = LINK.fullmatch(link) if isinstance(link, str) else None
    if not match or (kind and kind != match[2]):
        raise Error("Expected a GitHub link to a configured repository")
    repo = next((r for r in cfg["resources"] if r["name"].lower() == match[1].lower()), None)
    if not repo:
        raise FollowUp(
            "github_repository",
            f"{match[1]} is outside this project. Installation access is unverified.",
        )
    return repo, match[2], int(match[3])


def canonical(cfg, link, kind):
    repo, _, number = reference(cfg, link, kind)
    return f"https://github.com/{repo['name']}/{kind}/{number}"


class InvalidAgreement(Error):
    """A verified external fact no longer supports delivery."""


class AgreementFollowUp(FollowUp, InvalidAgreement):
    """An agreement refusal with a separate instruction for the Manager."""


def digest(item):
    return hashlib.sha256((item.get("body") or "").encode("utf-8")).hexdigest()


def actor(item):
    return (item.get("user") or {}).get("login", "").casefold()


def signed(item, identity, signature):
    """Match the GitHub App and the Worker's attribution line without interpreting the publication."""
    if not item or not identity or not signature or actor(item) != identity.casefold():
        return False
    return any(line.strip() == signature for line in (item.get("body") or "").splitlines())


def signed_by(item, cfg, repo):
    return signed(item, cfg["identity"].get(repo), cfg.get("signature"))


def labels(issue):
    return {i["name"].casefold() for i in issue["labels"]}


def edited(item):
    return item.get("updated_at") or item.get("submitted_at") or item.get("created_at") or ""


def pull_links(refs):
    for key, value in refs.items():
        if key in {"question", "feedback"}:
            continue
        match = LINK.fullmatch(value)
        if match and match[2] == "pull":
            yield value


def deliveries(cfg, refs):
    return list(dict.fromkeys(canonical(cfg, value, "pull") for value in pull_links(refs)))


def report_only(refs):
    return bool(refs.get("report")) and not any(pull_links(refs))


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


class Unavailable(Error):
    """Temporary failure while checking workspace evidence."""


class MissingGrant(FollowUp):
    def __init__(self, repo):
        super().__init__(
            "github_grant", f"This run has no scoped grant for {repo}. Installation access is unverified."
        )


class RetryLater(FollowUp, Unavailable):
    """Temporary verification failure with a separate next step."""


class GitHubResponseError(FollowUp):
    def __init__(self, status, method, path):
        self.status = status
        hint = "github_access"
        if status == 401 and path == "/app":
            hint = "github_key"
        elif status == 403:
            hint = "github_permissions"
        elif status == 429:
            hint = "github_rate_limit"
        elif status in {404, 422} and path.endswith("/access_tokens"):
            hint = "github_installation"
        fact = f"GitHub returned {status} for {method} {path.split('?')[0]}."
        if hint == "github_installation":
            fact += " Installation access is unverified."
        super().__init__(hint, fact)


def read_status(exc):
    """Classify a failed GitHub observation for intake and prerequisite refresh."""
    if isinstance(exc, GitHubResponseError):
        retry = exc.status in {408, 429} or exc.status >= 500
        return "retry" if retry else "unavailable"
    return "retry" if isinstance(exc, Unavailable) else "inconsistent"


def request(client, method, path, token, body=None, *, deadline=None):
    if not path.startswith("/") or ".." in path.split("/"):
        raise Error("Invalid GitHub endpoint")
    timeout = 15 if deadline is None else min(15, deadline - time.monotonic())
    if timeout <= 0:
        raise FollowUp("github_timeout", "The GitHub check timed out.")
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
            headers = getattr(response, "headers", {})
            if response.status_code == 403 and (
                headers.get("x-ratelimit-remaining") == "0" or headers.get("retry-after")
            ):
                raise RetryLater("github_throttled", "GitHub rate limit reached.")
            raise GitHubResponseError(response.status_code, method, path)
        return response.json() if response.content else {}
    except (httpx.HTTPError, json.JSONDecodeError):
        raise RetryLater("github_connection", "GitHub request failed.") from None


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
            raise FollowUp("github_import")
        assertion = jwt(app_id, secret, self.clock())
        info = request(self.client, "GET", "/app", assertion, deadline=deadline)
        if (
            not isinstance(info, dict)
            or info.get("id") != app_id
            or not isinstance(info.get("slug"), str)
            or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}", info["slug"])
        ):
            raise FollowUp("github_registration")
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

    def repository_permissions(self, app, repo, *, deadline):
        return self._grant(app, [repo], fresh=True, deadline=deadline, require_permissions=True)[1]

    def _grant(self, app, repos, *, fresh=False, deadline=None, require_permissions=False):
        owners = {r.split("/")[0].lower() for r in repos}
        if len(owners) != 1:
            raise Error("An installation must belong to one repository owner")
        key = (app["id"], app["installation"], app["slug"], tuple(sorted(repos)))
        expires, token, permissions = self.cache.get(key, (0, "", {}))
        now = self.clock()
        if fresh or now >= expires:
            assertion, slug = self._identity(app["id"], deadline=deadline)
            if slug != app["slug"]:
                raise FollowUp("github_slug", f"GitHub reports the App slug {slug}.")
            result = request(
                self.client,
                "POST",
                f"/app/installations/{app['installation']}/access_tokens",
                assertion,
                {"repositories": [r.split("/")[1] for r in repos]},
                deadline=deadline,
            )
            if not isinstance(result, dict) or not isinstance(result.get("repositories"), list):
                raise FollowUp("github_verify_access", "GitHub did not confirm repository access.")
            names = {
                str(r.get("full_name", "")).lower() for r in result["repositories"] if isinstance(r, dict)
            }
            if (
                names != {r.lower() for r in repos}
                or not isinstance(result.get("token"), str)
                or not result["token"]
            ):
                raise FollowUp("github_scope", "GitHub did not confirm the requested repository scope.")
            token = result["token"]
            permissions = result.get("permissions")
            if not isinstance(permissions, dict):
                if require_permissions:
                    raise Error("GitHub did not report the installation permissions. Check again.")
                permissions = {}
            self.cache[key] = (now + 3300, token, permissions)
        return token, permissions

    def grants(self, cfg, worker):
        grants = {}
        for app, repos in grant_groups(cfg, worker):
            token = self.token(app, repos)
            for name in repos:
                grants[name] = token
        return grants

    def _connection_grant(self, app, repo):
        """Check the current key and permissions even after successful form validation."""
        try:
            return self._grant(app, [repo], fresh=True)
        except Error as exc:
            raise InvalidFields({"prerequisites": str(exc)}) from exc

    @contextmanager
    def backup(self, cfg, backup):
        token, permissions = self._connection_grant(cfg["apps"][backup["app"]], backup["name"])
        if permissions.get("contents") not in {"write", "admin"}:
            raise InvalidFields(
                {"prerequisites": "Grant the App Contents read and write access on the backup repository."}
            )
        with git_auth(token, cfg["apps"][backup["app"]]["slug"] + "[bot]") as auth:
            yield "https://github.com/" + backup["name"] + ".git", auth

    def verify(self, cfg, *, captured=()):
        """One complete report. A bad installation must not hide an independent fault."""
        results = []
        deadline = time.monotonic() + 75
        for index, repo in enumerate(cfg["resources"], 1):
            diagnostics.step(f"Check access to repository {index} of {len(cfg['resources'])}")
            for app, roles in assignments(cfg, repo, captured=captured):
                name = repo["name"]
                checks = {}
                item = dict(repository=name, identity=app["slug"] + "[bot]", checks=checks)
                results.append(item)
                try:
                    token, permissions = self._grant(app, [name], fresh=True, deadline=deadline)
                except Error as exc:
                    checks["app"] = _unknown(exc)
                    token = None
                else:
                    checks["app"] = dict(status="ready")
                    missing = permission_gaps(roles, permissions)
                    if missing:
                        item["warning"] = "Check permissions for " + ", ".join(missing)
                        checks["permissions"] = dict(
                            status="missing",
                            message=f"Grant {app['slug']} " + ", ".join(missing) + f" on {name}.",
                            missing=missing,
                        )
                    else:
                        checks["permissions"] = dict(status="ready")
                if not token:
                    checks["permissions"] = dict(status="blocked")
                base = "/repos/" + name
                checks["branch"] = self._check(
                    token,
                    deadline,
                    base + "/branches/" + quote(repo["branch"], safe=""),
                    f"Cannot see branch {repo['branch']} in {name}. Check its name and the App’s Contents access.",
                    lambda value: value.get("name") == repo["branch"],
                )
                checks["operator"] = self._check(
                    token,
                    deadline,
                    "/users/" + cfg["operator"],
                    "GitHub could not find that login. Enter your personal account name.",
                    lambda value: (
                        value.get("type") == "User"
                        and str(value.get("login")).lower() == cfg["operator"].lower()
                    ),
                    "Choose a human operator account distinct from automation.",
                )
                if "GitHubManager" in roles:
                    label = cfg["label"]
                    checks["label"] = self._check(
                        token,
                        deadline,
                        base + "/labels/" + quote(label, safe=""),
                        f"Cannot find the intake label “{label}” in {name}. Create it or select an existing label.",
                        lambda value: str(value.get("name", "")).casefold() == label.casefold(),
                    )
                    item["label_status"] = {"ready": "present", "missing": "missing"}.get(
                        checks["label"]["status"], "unknown"
                    )
                    checks["umbrella"] = self._check(
                        token,
                        deadline,
                        base + "/labels/" + UMBRELLA,
                        f"Create the “{UMBRELLA}” label in {name} so the Architect can maintain project plans.",
                        lambda value: str(value.get("name", "")).casefold() == UMBRELLA,
                    )
                item["ready"] = all(row["status"] == "ready" for row in checks.values())
        return results

    def _check(self, token, deadline, path, missing, matches, mismatch=""):
        if not token:
            return dict(status="blocked")
        try:
            value = request(self.client, "GET", path, token, deadline=deadline)
        except Error as exc:
            if isinstance(exc, GitHubResponseError) and exc.status == 404:
                return dict(status="missing", message=missing)
            return _unknown(exc)
        if not isinstance(value, dict) or not matches(value):
            return dict(
                status="unknown",
                message=mismatch or "GitHub did not confirm the requested value. Check again.",
            )
        return dict(status="ready")


def _unknown(exc):
    # The operator sees the full message. Staff render the key after the owner RPC.
    result = dict(status="unknown", message=str(exc))
    if isinstance(exc, FollowUp):
        result.update(follow_up=exc.key, fact=exc.fact)
    return result


def _workflow_duties(cfg, duties):
    for pipeline in cfg.get("pipelines", {}).values():
        for state in pipeline.get("states", {}).values():
            if state.get("operation") == "merge":
                duties.setdefault("MergeQueue", set()).add("MergeQueue")
            if "step" in state:
                record = cfg["steps"][state["step"]]
                phases = steps.outputs(record)
                duties.setdefault(record["worker"], set()).update(
                    steps.role_for(op) for op in phases.values()
                )


def assignments(cfg, repo, *, captured=()):
    """Use current App identities for every open card’s captured assignments."""
    groups = {}
    duties = {}
    _workflow_duties(cfg, duties)
    for snapshot in captured:
        _workflow_duties(snapshot, duties)
        for name, worker in snapshot["workers"].items():
            duties.setdefault(name, set()).add(worker["role"])
    for job in cfg.get("schedules", {}).values():
        if job.get("assignment") == "plan":
            duties.setdefault(job["agent"], set()).add("Architect")
    for name in dict.fromkeys(("GitHubManager", "ProjectManager", *cfg["workers"], *duties)):
        app = selected_app(cfg, repo, name)
        key = app["id"], app["installation"], app["slug"]
        role = cfg["workers"].get(name, {}).get("role", name)
        groups.setdefault(key, (app, set()))[1].update({role, *duties.get(name, ())})
    return list(groups.values())


def access_scope(cfg):
    """Only these settings change the repository prerequisites."""
    return (
        cfg["operator"],
        cfg["label"],
        [
            (r["name"], r["branch"], app, "GitHubManager" in roles, permission_gaps(roles, {}))
            for r in cfg["resources"]
            for app, roles in assignments(cfg, r)
        ],
    )


def require_access(cfg, report, *, staff=False):
    """Refuse incomplete results as well as missing permissions, even on a direct API write."""
    expected = [
        (i, repo["name"], app["slug"] + "[bot]", "GitHubManager" in roles)
        for i, repo in enumerate(cfg["resources"])
        for app, roles in assignments(cfg, repo)
    ]
    incomplete = FollowUp("github_check_missing", "Some repository checks are missing.")
    if (
        not report
        or len(report) != len(expected)
        or any(
            item.get("repository") != repo or item.get("identity") != identity
            for (_, repo, identity, _), item in zip(expected, report)
        )
    ):
        if staff:
            raise incomplete
        raise InvalidFields({"prerequisites": str(incomplete)})
    for (index, repo, identity, manager), item in zip(expected, report):
        required = ["app", "permissions", "branch", "operator"] + (["label", "umbrella"] if manager else [])
        for key in required:
            row = item.get("checks", {}).get(key, {})
            if row.get("status") == "ready":
                continue
            if staff:
                raise _access_refusal(cfg, index, identity, key, row)
            field = {
                "operator": "operator",
                "branch": f"resources.{index}.branch",
                "label": "label",
                "umbrella": "umbrella",
            }.get(key, "prerequisites")
            raise InvalidFields({field: row.get("message") or str(incomplete)}, checks=report)


def _access_refusal(cfg, index, identity, key, row):
    """Use evidence from Verify access, never its instructions for the settings form."""
    resource = cfg["resources"][index]
    repo = resource["name"]
    if "follow_up" in row:
        return FollowUp(row["follow_up"], f"{repo} · {row['fact']}".rstrip(" ·"))
    if row.get("status") == "missing":
        if key == "permissions" and row.get("missing"):
            missing = ", ".join(row["missing"])
            return FollowUp("github_permission_gap", f"{identity} on {repo} lacks {missing}.")
        fields = {
            "branch": ("github_branch", resource["branch"]),
            "operator": ("github_login", cfg["operator"]),
            "label": ("github_label", cfg["label"]),
            "umbrella": ("github_umbrella_label", UMBRELLA),
        }
        if key in fields:
            guidance, value = fields[key]
            return FollowUp(guidance, f"{repo} · {key} {value} missing.")
    return FollowUp("github_check_missing", f"{repo} · {key} unverified.")


CI_PERMISSIONS = {"checks": "read", "statuses": "read"}


def _permission_gaps(expected, grants):
    return [
        f"{'commit statuses' if key == 'statuses' else key.replace('_', ' ')} ({level})"
        for key, level in expected.items()
        if grants.get(key) not in {level, "write", "admin"}
    ]


def ci_permission_gaps(grants):
    return _permission_gaps(CI_PERMISSIONS, grants)


def permission_gaps(roles, grants):
    """Report likely limits without requiring broad access for a specialized App."""
    expected = {}
    if roles & {"GitHubManager", "ProjectManager", "Architect", "Reviewer"}:
        expected["issues"] = "write"
    elif "MergeQueue" in roles:
        expected["issues"] = "read"
    if roles & {"Developer", "MergeQueue"}:
        expected["contents"] = "write"
    elif roles & {"Architect", "Reviewer", "GitHubManager"}:
        expected["contents"] = "read"
    if roles & {"GitHubManager", "Developer", "Reviewer", "Architect", "MergeQueue"}:
        expected["pull_requests"] = (
            "write" if roles & {"Developer", "MergeQueue", "GitHubManager"} else "read"
        )
    if roles & {"GitHubManager", "MergeQueue"}:
        expected.update(CI_PERMISSIONS)
    return _permission_gaps(expected, grants)


def grant_groups(cfg, worker):
    """Keep the repository scope of each Worker installation stable across renewals."""
    groups = {}
    for repo in cfg["resources"]:
        app = selected_app(cfg, repo, worker)
        key = app["id"], app["installation"], app["slug"]
        groups.setdefault(key, (app, []))[1].append(repo["name"])
    return list(groups.values())


def config_variable(index):
    return "GH_CONFIG_DIR" if index == 1 else f"GH_CONFIG_DIR_{index}"


def cli_settings(home):
    return {
        "GH_CONFIG_DIR": home,
        "GH_PROMPT_DISABLED": "1",
        "GH_NO_UPDATE_NOTIFIER": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_COUNT": "2",
        "GIT_CONFIG_KEY_0": "credential.helper",
        "GIT_CONFIG_VALUE_0": "",
        "GIT_CONFIG_KEY_1": "credential.https://github.com.helper",
        "GIT_CONFIG_VALUE_1": "!gh auth git-credential",
    }


@contextmanager
def git_auth(token, actor):
    """Give the native GitHub CLI a private App login for one invocation."""
    if not isinstance(token, str) or not token.strip():
        raise Error("A GitHub App installation grant is required")
    with tempfile.TemporaryDirectory(prefix="galere-gh-") as home:
        path = Path(home) / "hosts.yml"
        with path.open("x", encoding="utf-8") as file:
            path.chmod(0o600)
            file.write(
                f"github.com:\n    user: {json.dumps(actor)}\n    oauth_token: {json.dumps(token)}\n"
                "    git_protocol: https\n"
            )
        yield cli_settings(home)


@contextmanager
def cli_environment(grants, identities):
    """Use one private gh configuration per installation grant, shared by Git and gh."""
    if not grants or grants.keys() != identities.keys():
        raise Error("A GitHub App installation grant is required for every repository")
    with ExitStack() as stack:
        env, names, variables = {}, {}, {}
        for repo, token in grants.items():
            if token not in variables:
                auth = stack.enter_context(git_auth(token, identities[repo]))
                name = config_variable(len(variables) + 1)
                if not variables:
                    env.update(auth)
                else:
                    env[name] = auth["GH_CONFIG_DIR"]
                variables[token] = name
            names[repo] = variables[token]
        yield env, names


def manager_commands(env, names):
    # A multiplexed Hermes terminal may not inherit the chat client's environment.
    return {
        repo: shlex.join(
            [
                "env",
                "-u",
                "GH_TOKEN",
                "-u",
                "GITHUB_TOKEN",
                "GH_HOST=github.com",
                f"GH_CONFIG_DIR={env[name]}",
                f"GH_REPO={repo}",
                "gh",
            ]
        )
        for repo, name in names.items()
    }


def integrated(gh, repo, commit, heads):
    """Keep the exact destination used to prove each merge for the final branch check."""
    name = repo["name"]
    if name not in heads:
        heads[name] = gh.target(repo)
    head = heads[name]
    if not head:
        raise Unavailable("Waiting for the configured delivery target.")
    return commit == head or gh.advanced(name, commit, head, require_comparison=True)


class GitHub:
    """Only configured repositories can receive an installation token."""

    def __init__(self, cfg, grants, client=httpx):
        self.cfg = cfg
        self.grants = grants
        self.client = client

    def api(self, repo, path, method="GET", body=None):
        token = self.grants.get(repo)
        if not token:
            raise MissingGrant(repo)
        return request(self.client, method, f"/repos/{repo}/{path}", token, body)

    def pages(self, repo, path, *, key=None):
        sep = "&" if "?" in path else "?"
        result = []
        for n in range(1, 101):
            page = self.api(repo, f"{path}{sep}per_page=100&page={n}")
            if key:
                if not isinstance(page, dict) or type(page.get("total_count")) is not int:
                    raise Unavailable("GitHub did not report the result count.")
                count = page["total_count"]
                page = page.get(key)
            if not isinstance(page, list) or not all(isinstance(item, dict) for item in page):
                raise RetryLater("github_lookup", "GitHub returned an incomplete page.")
            result.extend(page)
            if len(page) < 100 or (key and len(result) == count):
                if key and len(result) != count:
                    raise Unavailable("GitHub returned an incomplete result.")
                return result
        raise FollowUp("github_page_limit", "GitHub result exceeds 10,000 entries.")

    def target(self, repo):
        return self.api(repo["name"], "branches/" + quote(repo["branch"], safe=""))["commit"]["sha"]

    def heads(self):
        """Read the exact integrated target in each repository."""
        return {r["name"]: self.target(r) for r in self.cfg["resources"]}

    def comparison(self, repo, base, head):
        """Read the first page, which includes the file changes for the whole comparison."""
        try:
            comparison = self.api(repo, f"compare/{base}...{head}?per_page=1")
        except GitHubResponseError as exc:
            if exc.status == 404:
                return {}
            raise
        if not isinstance(comparison, dict) or comparison.get("status") not in {
            "ahead",
            "behind",
            "diverged",
            "identical",
        }:
            raise RetryLater("github_history", "GitHub could not confirm the target history.")
        return comparison

    def advanced(self, repo, base, head, *, require_comparison=False):
        """Check that the reviewed commit is still integrated after the branch moved."""
        comparison = self.comparison(repo, base, head)
        if require_comparison and not comparison:
            raise RetryLater("github_history", "GitHub could not confirm the target history.")
        return comparison.get("status") == "ahead"

    def open_issues(self, repo):
        label = quote(self.cfg["label"], safe="")
        rows = self.pages(repo["name"], f"issues?state=open&labels={label}&sort=created&direction=asc")
        return [row for row in rows if "pull_request" not in row]

    def issue_record(self, url):
        repo, _, number = reference(self.cfg, url, "issues")
        record = self.api(repo["name"], f"issues/{number}")
        if not isinstance(record, dict):
            raise Unavailable("GitHub did not return an issue record.")
        if record.get("pull_request"):
            raise Error("A pull request cannot be the intake source")
        return record

    def issue(self, url, *, verify_counts=False):
        record = self.issue_record(url)
        repo, _, number = reference(self.cfg, url, "issues")
        record["comments_log"] = self.pages(repo["name"], f"issues/{number}/comments")
        if verify_counts and "comments" in record and len(record["comments_log"]) != record["comments"]:
            raise Unavailable("The discussion changed while reading comments.")
        return record

    def set_draft(self, url, pull, *, draft):
        repo, _, _ = reference(self.cfg, url, "pull")
        token = self.grants.get(repo["name"])
        if not token or not pull.get("node_id"):
            raise Error("Missing GitHub access or PR identity.")
        mutation = "convertPullRequestToDraft" if draft else "markPullRequestReadyForReview"
        query = (
            """mutation($id: ID!) {
            %s(input: {pullRequestId: $id}) {
                pullRequest { id isDraft }
            }
        }"""
            % mutation
        )
        request(self.client, "POST", "/graphql", token, dict(query=query, variables={"id": pull["node_id"]}))
        # Read back the live PR even if GitHub returned a GraphQL error.
        current = self.pull_record(url)
        if current.get("draft") is not draft or current["head"]["sha"] != pull["head"]["sha"]:
            raise Unavailable("Could not confirm PR readiness at the expected revision.")
        return current

    def pull_record(self, url):
        repo, _, number = reference(self.cfg, url, "pull")
        record = self.api(repo["name"], f"pulls/{number}")
        if not isinstance(record, dict):
            raise Unavailable("GitHub did not return a pull request record.")
        return record

    def pull(self, url, *, verify_counts=False):
        repo, _, number = reference(self.cfg, url, "pull")
        record = self.pull_record(url)
        record["reviews"] = self.pages(repo["name"], f"pulls/{number}/reviews")
        conversation = self.pages(repo["name"], f"issues/{number}/comments")
        inline = self.pages(repo["name"], f"pulls/{number}/comments")
        if verify_counts:
            for field, notes in (("comments", conversation), ("review_comments", inline)):
                if field in record and record[field] != len(notes):
                    raise Unavailable(f"The pull request {field} count changed during collection.")
        record["comments_log"] = conversation + inline
        return record

    def head_pushed_at(self, pull):
        """Use GitHub's branch activity, since a commit can be pushed long after it was written."""
        head = pull["head"]
        name = (head.get("repo") or {}).get("full_name", "")
        repo = next((r for r in self.grants if r.casefold() == name.casefold()), None)
        if not repo or not head.get("ref"):
            return None
        ref = "refs/heads/" + head["ref"]
        events = self.api(repo, f"activity?ref={quote(ref, safe='')}&direction=desc&per_page=1")
        if not isinstance(events, list) or (events and not isinstance(events[0], dict)):
            raise Unavailable("GitHub did not return branch activity.")
        if events and events[0].get("ref") == ref and events[0].get("after") == head["sha"]:
            return events[0].get("timestamp")
        return None

    def close(self, url, *, before_write=None):
        repo, _, number = reference(self.cfg, url, "issues")
        issue = self.issue(url, verify_counts=True)
        if issue["state"] == "closed":
            return issue
        if before_write:
            before_write(issue)
        try:
            self.api(repo["name"], f"issues/{number}", "PATCH", {"state": "closed"})
        except Error:
            # GitHub might have performed the write despite a lost response.
            issue = self.issue(url, verify_counts=True)
            if issue["state"] != "closed":
                raise
            return issue
        issue = self.issue(url, verify_counts=True)
        if issue["state"] != "closed":
            raise Unavailable("GitHub did not confirm closure")
        return issue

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
