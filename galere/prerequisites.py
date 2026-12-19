"""Setup checks run on demand in the gateway account, never in the overview polling loop."""

from __future__ import annotations

import subprocess
import tempfile
import time

from . import codex, diagnostics, host, keys
from .config import InvalidFields
from .github import git_auth
from .store import Error

_REQUIRED = {"git": "Git", "gh": "GitHub CLI", "codex": "Codex CLI"}


def _command(folder, env, *args, data=b""):
    try:
        return subprocess.run(
            args, cwd=folder, env=env, input=data, capture_output=True, timeout=5, check=True
        ).stdout
    except (OSError, subprocess.SubprocessError):
        # Never echo an arbitrary program's output, the environment or credentials.
        raise Error(
            f"Could not run {args[0]} on the gateway. Check its installation and permissions."
        ) from None


def _git(store):
    # Exercise the branch and commit operations used by project configuration.
    env = host.environment(host.home(store), worker=True)
    env.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    with tempfile.TemporaryDirectory(dir=store.root) as folder:
        git = (
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "user.name=Galère",
            "-c",
            "user.email=galere@localhost",
        )
        _command(folder, env, *git, "init", "--quiet", "-b", "galere-active")
        _command(folder, env, *git, "commit", "--quiet", "--allow-empty", "-m", "Check local Git")
        if not _command(folder, env, *git, "rev-parse", "--verify", "HEAD").strip():
            raise Error("Git could not save a test commit. Check the Git installation and local storage.")


def _gh(store):
    # Same non-interactive credential helper as a checkout. No account, real token or network.
    env = host.environment(host.home(store), worker=True)
    with tempfile.TemporaryDirectory(dir=store.root) as folder:
        # Some gh versions also create state under ~/.local, outside GH_CONFIG_DIR.
        env.update(git_auth("galere-local-check"), HOME=folder, GH_CONFIG_DIR=folder)
        response = _command(
            folder, env, "gh", "auth", "git-credential", "get", data=b"protocol=https\nhost=github.com\n\n"
        )
        if b"password=galere-local-check" not in response.splitlines():
            raise Error("GitHub CLI could not use an App token. Update gh and check again.")


def tools(store):
    present = host.prerequisites()
    checks = {}
    access = {}
    for name, probe in (("git", _git), ("gh", _gh), ("codex", codex.check_access)):
        diagnostics.step("Check " + _REQUIRED[name])
        row = checks[name] = dict(requirement="required", available=present[name], configured=False)
        if not present[name]:
            row["error"] = f"Install {_REQUIRED[name]} on the gateway and check its PATH."
            continue
        try:
            result = probe(store)
            if name == "codex":
                access = result
            row["configured"] = True
        except Error as exc:
            row["error"] = str(exc)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
            row["error"] = f"Could not check {_REQUIRED[name]}. Check its settings and local storage."
    # Older API clients read this diagnostic. It describes the Galère session,
    # not a separate prerequisite or the operator's personal approval settings.
    approval = access.get("approval")
    checks["approval"] = dict(
        requirement="optional",
        available=approval is not None,
        configured=approval == "never",
    )
    return checks, access


def require_tools(store):
    checks, access = tools(store)
    for name, label in _REQUIRED.items():
        if not checks[name]["configured"]:
            raise InvalidFields({"prerequisites": f"{label} needs attention. " + checks[name]["error"]})
    return access


def inspect(store, apps, preferred=None):
    """Stop at the first usable identity. Other keys need not all work to start a new project."""
    if preferred is not None and (type(preferred) is not int or not 1 <= preferred <= 2**53 - 1):
        raise InvalidFields({"app_id": "Enter the numeric GitHub App ID."})
    # Leave room for Hermes startup and cleanup inside the owner request (110 s).
    deadline = time.monotonic() + 75
    checks, _ = tools(store)
    diagnostics.step("Check saved GitHub Apps and installation grants")
    row = checks["github"] = dict(requirement="at_least_one", available=False, configured=False)
    identities = []
    try:
        secret = apps.credentials()
        ids = keys.app_ids(store, secret)
        legacy = bool(secret and not secret.startswith("{"))
        row["available"] = bool(ids or legacy)
        if preferred is not None and (preferred in ids or legacy):
            ids = [preferred] + [i for i in ids if i != preferred]
        identities = [{"id": number} for number in ids]
        deadline = min(deadline, time.monotonic() + 40)
        for item in identities:
            if time.monotonic() >= deadline:
                row["error"] = "GitHub took too long. Choose an App and check it directly."
                break
            try:
                item.update(apps.check_app(item["id"], secret, deadline))
            except Error as exc:
                item["error"] = str(exc)
                continue
            if legacy and preferred == item["id"]:
                # Only a successfully authenticated ID belongs to this public key.
                option = keys.legacy_option(secret)
                with store.transaction("operator") as tx:
                    tx.set_option(option, preferred)
            if item.get("error"):
                continue
            row["configured"] = True
            break
        if not row["configured"] and not row.get("error"):
            if identities:
                row["error"] = next(
                    (i["error"] for i in identities if i.get("backup")), identities[0]["error"]
                )
            elif legacy:
                row["error"] = "A key is saved without an App ID. Choose Use existing App and enter its ID."
    except Error as exc:
        row["error"] = str(exc)
    tools_ready = all(item["configured"] for item in checks.values() if item["requirement"] == "required")
    return {
        "ready": tools_ready and row["configured"],
        "can_restore": tools_ready and any(item.get("backup") for item in identities),
        "checks": checks,
        "apps": identities,
    }
