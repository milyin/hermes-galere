"""Setup checks run on demand in the gateway account, never in the overview polling loop."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import time

from . import codex, copilot, diagnostics, documents, harness, host, keys, ollama
from .config import InvalidFields
from .github import git_auth
from .store import Error

_REQUIRED = {"git": "Git", "gh": "GitHub CLI"}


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


def _harness_version(store, name, backend=None):
    args = ["--no-auto-update"] if name == "copilot" else []
    env = host.environment(host.home(store), worker=True)
    try:
        if name == "ollama":
            if backend != "cpu":
                return ollama.service_version(store)
            if not ollama.cpu_available(store):
                return None
            # Only the optional offline runner uses the installed client version.
            with tempfile.TemporaryDirectory(dir=store.root) as folder:
                local = dict(
                    PATH=env.get("PATH", os.defpath), HOME=folder, LC_ALL="C", OLLAMA_HOST=ollama.URL
                )
                output = _command(folder, local, name, "--version")
            # A running service replaces the offline runner for the next discovery.
            if b"ollama version is" in output:
                return None
            match = re.search(rb"client version is (\d+\.\d+\.\d+(?:[-+][\w.+-]+)?)", output)
            return "cpu:" + match[1].decode("ascii") if match else None
        output = _command(store.root, env, name, *args, "--version")
    except (Error, OSError):
        return None
    # Keep only the version, never CLI diagnostics or update messages.
    match = re.search(rb"\b\d+\.\d+\.\d+(?:[-+][\w.+-]+)?", output.partition(b"\n")[0])
    return match[0].decode("ascii") if match else None


def _check_harness(name):
    if not isinstance(name, str) or name not in harness.NAMES:
        raise InvalidFields({"harness": "Choose codex, copilot or ollama."})


def cached_models(store, name):
    """Picker hints only. Setup, project validation and runs still check live access."""
    _check_harness(name)
    key = "worker-models-" + name
    with store.transaction(read=True) as tx:
        saved = tx.option(key)
    if not saved:
        return None
    if saved["version"] == _harness_version(store, name, saved.get("backend")):
        return saved["catalog"]
    # A concurrent refresh may have replaced the entry during the version probe.
    with store.transaction("operator") as tx:
        if tx.option(key) == saved:
            tx.execute("DELETE FROM options WHERE name=?", key)
    return None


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
    with (
        tempfile.TemporaryDirectory(dir=store.root) as folder,
        git_auth("galere-local-check", "check[bot]") as auth,
    ):
        # Some gh versions also create state under ~/.local, outside GH_CONFIG_DIR.
        env.update(auth, HOME=folder)
        response = _command(
            folder, env, "gh", "auth", "git-credential", "get", data=b"protocol=https\nhost=github.com\n\n"
        )
        if b"password=galere-local-check" not in response.splitlines():
            raise Error("GitHub CLI could not use an App token. Update gh and check again.")


def _harness_label(name):
    return harness.NAMES[name] + ("" if name == "ollama" else " CLI")


def tools(store, required=None):
    """Probe only the selected harnesses on a project start. Setup offers all alternatives."""
    present = host.prerequisites()
    checks, access = {}, {}
    probes = {
        "git": _git,
        "gh": _gh,
        "codex": codex.check_access,
        "copilot": copilot.check_access,
        "ollama": ollama.check_access,
    }
    for name, probe in probes.items():
        coding = name in harness.NAMES
        if coding and required is not None and name not in required:
            continue
        label = _harness_label(name) if coding else _REQUIRED[name]
        diagnostics.step("Check " + label)
        row = checks[name] = dict(
            requirement="at_least_one" if coding and required is None else "required",
            available=present.get(name, False),
            configured=False,
        )
        if coding:
            row["group"] = "coding"
        if not row["available"]:
            client = "curl" if name == "ollama" else label
            row["error"] = f"Install {client} on the gateway and check its PATH."
            continue
        try:
            result = probe(store)
            if coding:
                access[name] = result
                row["model"] = result["model"]
            row["configured"] = True
        except Error as exc:
            row["error"] = str(exc)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
            row["error"] = f"Could not check {label}. Check its settings and local storage."
    return checks, access


def require_tools(store, cfg=None, *, captured=(), selected=None):
    """An installation needs one harness. A project needs each harness its Workers will use."""
    workers = []
    if selected is not None:
        _check_harness(selected)
        required = {selected}
    elif cfg:
        workers = [
            (name, worker, bool(index))
            for index, source in enumerate((cfg, *captured))
            for name, worker in source.get("workers", {}).items()
            if worker.get("role") != "Merger"
        ]
        required = {worker["harness"] for _, worker, _ in workers}
    else:
        required = None
    checks, access = tools(store, required)
    for name, label in _REQUIRED.items():
        if not checks[name]["configured"]:
            raise InvalidFields({"prerequisites": f"{label} needs attention. " + checks[name]["error"]})
    if required is None and not access:
        errors = " ".join(checks[name]["error"] for name in harness.NAMES)
        raise InvalidFields({"prerequisites": "Set up Codex, Copilot or Ollama. " + errors})
    for name in harness.NAMES:
        if required and name in required and name not in access:
            users = sorted({who for who, worker, _ in workers if worker["harness"] == name})
            reason = " for " + ", ".join(users) if users else ""
            if any(saved and worker["harness"] == name for _, worker, saved in workers):
                reason += " (including started cards)"
            raise InvalidFields(
                {"prerequisites": f"{_harness_label(name)} needs attention{reason}. " + checks[name]["error"]}
            )
    for name, worker, saved in workers:
        try:
            harness.selection(worker, access[worker["harness"]])
        except Error as exc:
            note = " Started cards keep their settings until restarted." if saved else ""
            raise InvalidFields({"prerequisites": f"{name} · {exc}{note}"}) from None
    if selected is not None:
        key = "worker-models-" + selected
        backend = access[selected].get("backend")
        version = _harness_version(store, selected, backend)
        with store.transaction("operator") as tx:
            if version:
                catalog = {k: access[selected][k] for k in ("model", "models")}
                tx.set_option(key, dict(version=version, backend=backend, catalog=catalog))
            else:
                tx.execute("DELETE FROM options WHERE name=?", key)
    return access


def inspect(store, apps, preferred=None):
    """Stop at the first usable identity. Other keys need not all work to start a new project."""
    if preferred is not None and (type(preferred) is not int or not 1 <= preferred <= 2**53 - 1):
        raise InvalidFields({"app_id": "Enter the numeric GitHub App ID."})
    # Leave room for Hermes startup and cleanup inside the owner request (110 s).
    deadline = time.monotonic() + 75
    checks, access = tools(store)
    diagnostics.step("Check saved GitHub Apps and installation grants")
    row = checks["github"] = dict(requirement="at_least_one", available=False, configured=False)
    identities = []
    try:
        secret = apps.credentials()
        ids = keys.app_ids(secret)
        row["available"] = bool(ids)
        if preferred in ids:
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
            if item.get("error"):
                continue
            row["configured"] = True
            break
        if not row["configured"] and not row.get("error"):
            if identities:
                row["error"] = next(
                    (i["error"] for i in identities if i.get("backup")), identities[0]["error"]
                )
    except Error as exc:
        row["error"] = str(exc)
    tools_ready = bool(access) and all(checks[name]["configured"] for name in _REQUIRED)
    return {
        "ready": tools_ready and row["configured"],
        "can_restore": tools_ready and any(item.get("backup") for item in identities),
        "checks": checks,
        "starter_workers": list(documents.defaults("workflow")["workers"]),
        "apps": identities,
    }
