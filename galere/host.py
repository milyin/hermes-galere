"""Public Hermes integration points. Resolve the active profile on every request."""

from __future__ import annotations

import fcntl
import os
import re
import shutil
import subprocess
import unicodedata
from contextlib import contextmanager
from pathlib import Path

from .store import Error, Store

PACKAGE = Path(__file__).resolve().parents[1]
PULSE = "galere-pulse"
KEYS = "GALERE_GITHUB_KEYS"
CRON = """# Managed by the Galère Hermes plugin.
from pathlib import Path
import subprocess
import os

home = Path(__file__).resolve().parent.parent
env = {k: os.environ[k] for k in ("PATH","HOME","TMPDIR","LANG","LC_ALL","USER","LOGNAME",
       "XDG_RUNTIME_DIR","DBUS_SESSION_BUS_ADDRESS","CODEX_HOME","COPILOT_HOME","HERMES_DISABLE_LAZY_INSTALLS") if k in os.environ}
env["HERMES_HOME"] = str(home)
subprocess.run(["hermes", "-p", "default", "galere-pulse"], env=env,
               stdin=subprocess.DEVNULL, check=True, timeout=100)
"""


def installation():
    from plugins.plugin_storage import plugin_data_dir

    here = Path(plugin_data_dir("galere")).resolve()
    home = here.parent.parent
    if home.parent.name != "profiles":
        return Store(here), None
    root = home.parent.parent / "plugin-data" / "galere"
    if not (root / "galere.sqlite3").is_file():
        raise Error("Open Galère in the default Hermes profile first")
    store = Store(root)
    with store.transaction(read=True) as tx:
        staff = tx.one("SELECT * FROM profiles WHERE name=? AND managed=1", home.name)
    if not staff:
        raise Error("Only the owner and registered Galère profiles share this installation")
    return store, staff


def secret():
    from agent.secret_scope import get_secret

    return get_secret(KEYS) or ""


def credential_store():
    """The public Hermes secret port pins reads and writes to the active profile."""
    from hermes_secret_port import resolve_secret_store

    provider = resolve_secret_store("local")
    provider.assert_isolating()
    return provider.open()


def environment(home, *, worker=False):
    # A fresh environment avoids inheriting a different profile's credentials,
    # terminal approval settings or unrelated Git authentication.
    names = (
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "TMPDIR",
        "LANG",
        "LC_ALL",
        "XDG_RUNTIME_DIR",
        "DBUS_SESSION_BUS_ADDRESS",
        "CODEX_HOME",
        "COPILOT_HOME",
        "TZ",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "HTTPS_PROXY",
        "NO_PROXY",
    )
    env = {k: os.environ[k] for k in names if k in os.environ}
    if not worker:
        env["HERMES_HOME"] = str(home)
        if os.environ.get("HERMES_DISABLE_LAZY_INSTALLS", "").strip().lower() in {"1", "true", "yes"}:
            env["HERMES_DISABLE_LAZY_INSTALLS"] = "1"
    return env


def home(store):
    return store.root.parent.parent


def paused(store):
    """Honor Hermes' global stop on WebApp launches between native cron ticks."""
    try:
        (home(store) / "ESTOP").stat()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return True


def hermes(store, *args, profile="default", allow_failure=False, timeout=60):
    env = environment(home(store))
    try:
        proc = subprocess.run(
            ["hermes", "-p", profile, *args],
            env=env,
            cwd=store.root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
            text=True,
            errors="replace",
        )
    except subprocess.TimeoutExpired as exc:
        command = " ".join(args[:2]) if args[0] == "profile" else args[0]
        raise Error(
            f"Hermes {command} did not finish in {timeout} seconds. Check the Hermes logs for {profile} before retrying."
        ) from exc
    except OSError as exc:
        raise Error(f"Could not run Hermes {args[0]}. Check the gateway PATH and logs.") from exc
    if proc.returncode and not allow_failure:
        raise Error(f"Hermes {args[0]} {args[1]} failed for {profile}. Check the Hermes logs.")
    return proc


@contextmanager
def lock(path, *, wait=True):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def local_worker_lock(store, *, wait=True):
    """The foreground CLI and other terminals may see different process IDs."""
    return lock(store.root / "local-worker.lock", wait=wait)


def scheduler(store, enabled, minutes=1):
    if type(enabled) is not bool:
        raise Error("Choose whether the Hermes scheduler should be enabled")
    if type(minutes) is not int or minutes not in (1, 2, 5, 10, 15, 30):
        raise Error("Choose a supported polling interval")
    script = home(store) / "scripts" / (PULSE + ".py")
    with lock(store.root / "host.lock"):
        with store.transaction(read=True) as tx:
            state = tx.option("cron", {})
        if script.is_symlink() or (
            script.exists() and (not script.is_file() or script.read_bytes() != CRON.encode())
        ):
            raise Error(f"Move the unrelated or modified script {script} before continuing")
        if enabled:
            probe = hermes(store, PULSE, "--help", allow_failure=True)
            if probe.returncode or "--run" not in probe.stdout:
                raise Error(
                    "The Galère cron entry point is unavailable. Enable the plugin in the default "
                    "profile. Hermes host isolation currently omits plugin CLI commands."
                )
            script.parent.mkdir(mode=0o700, exist_ok=True)
            if not script.exists():
                with script.open("x") as out:
                    out.write(CRON)
            expr = f"*/{minutes} * * * *"
            if state.get("id"):
                edit = hermes(
                    store,
                    "cron",
                    "edit",
                    state["id"],
                    "--schedule",
                    expr,
                    "--catch-up",
                    "off",
                    allow_failure=True,
                )
                if "job not found:" in (edit.stdout + edit.stderr).lower():
                    state = {}
                elif edit.returncode:
                    raise Error("Could not update the existing Hermes schedule")
                else:
                    hermes(store, "cron", "resume", state["id"])
            if not state.get("id"):
                result = hermes(
                    store,
                    "cron",
                    "create",
                    expr,
                    "--name",
                    PULSE,
                    "--script",
                    script.name,
                    "--no-agent",
                    "--catch-up",
                    "off",
                    "--deliver",
                    "local",
                )
                match = re.search(r"Created job: ([a-zA-Z0-9_-]+)", result.stdout)
                if not match:
                    raise Error("Could not identify the created job. Inspect hermes cron list.")
                state["id"] = match.group(1)
            state.update(enabled=True, minutes=minutes)
        else:
            if state.get("id"):
                remove = hermes(store, "cron", "remove", state["id"], allow_failure=True)
                if remove.returncode and "not found" not in (remove.stdout + remove.stderr).lower():
                    raise Error("Could not remove the Hermes schedule. Check hermes cron list.")
            script.unlink(missing_ok=True)
            state = {"enabled": False}
        with store.transaction("operator") as tx:
            tx.set_option("cron", state)
            tx.event("scheduler.changed", **state)
        return state


def profile_name(role, suffix):
    short = {
        "GitHubManager": "gm",
        "ProjectManager": "pm",
        "Technician": "technician",
        "RepairService": "repair",
    }[role]
    return "galere-" + short + ("-" + suffix if suffix else "")


def _slug(label):
    label = unicodedata.normalize("NFKD", label.casefold())
    label = "".join(c for c in label if not unicodedata.combining(c))
    return re.sub("[^a-z0-9_-]+", "-", label).strip("-_")


def _saved_suffix(tx, project):
    suffix = tx.option("profile-suffix-" + project)
    if suffix is not None and not re.fullmatch("[a-z0-9][a-z0-9_-]{0,53}", suffix):
        raise Error("Invalid managed profile suffix")
    return suffix


def _project_suffix(tx, project):
    # Reserve the same suffix for both managers, even if created separately.
    saved = _saved_suffix(tx, project)
    if saved:
        return saved
    cfg = tx.project(project)["config"]
    slug = _slug(cfg["name"]) or _slug(cfg["repositories"][0]["name"].split("/")[-1]) or "project"
    # Hermes allows 64 characters including the galere-gm- or galere-pm- prefix.
    limit = 64 - len("galere-gm-")
    suffix = slug[:limit].rstrip("-_")
    number = 2
    while tx.one(
        "SELECT name FROM profiles WHERE name IN (?,?)",
        profile_name("GitHubManager", suffix),
        profile_name("ProjectManager", suffix),
    ):
        tail = f"-{number}"
        suffix = slug[: limit - len(tail)].rstrip("-_") + tail
        number += 1
    return suffix


def owns_profile_name(tx, row):
    role, project, name = row["role"], row["project"], row["name"]
    # Existing managed managers may predate the saved project slug. Do not
    # adopt an unregistered profile or rename an existing Hermes home.
    if (
        row["managed"] == 1
        and role in ("GitHubManager", "ProjectManager")
        and re.fullmatch(r"[a-f0-9]{20}", project)
        and name == profile_name(role, project[:12])
    ):
        return True
    suffix = _saved_suffix(tx, project) if project else ""
    return suffix is not None and name == profile_name(role, suffix)


def provision(store, role, project=""):
    """Register only newly created profiles. A name collision is never adopted."""
    from . import activation, diagnostics

    with lock(store.root / "host.lock"):
        with store.transaction(read=True) as tx:
            existing = tx.one("SELECT * FROM profiles WHERE role=? AND project=?", role, project)
            if existing and not owns_profile_name(tx, existing):
                raise Error("Profile ownership changed. Check " + existing["name"])
            if existing:
                name = existing["name"]
            else:
                suffix = _project_suffix(tx, project) if project else ""
                name = profile_name(role, suffix)
        directory = home(store) / "profiles" / name
        if not existing:
            if directory.exists() or directory.is_symlink():
                raise Error("A different profile already uses " + name)
            diagnostics.step("Create an isolated Hermes profile")
            hermes(
                store,
                "profile",
                "create",
                name,
                "--no-alias",
                "--no-skills",
                "--no-credentials",
                "--description",
                "Galère " + role,
                # Hermes may spend 120s preparing default plugins for a fresh profile.
                timeout=150,
            )
            with store.transaction("operator") as tx:
                tx.execute("INSERT INTO profiles VALUES(?,?,?,0)", name, role, project)
                if project:
                    tx.set_option("profile-suffix-" + project, suffix)
        if directory.is_symlink() or not directory.is_dir():
            raise Error("Cannot find managed profile " + name)
        installed = directory / "plugins" / "galere"
        if not installed.exists():
            installed.parent.mkdir(exist_ok=True)
            installed.symlink_to(PACKAGE, target_is_directory=True)
        if installed.resolve() != PACKAGE:
            raise Error("This profile already contains a different plugin installation")
        if not existing or not existing["managed"]:
            diagnostics.step("Enable Galère in the profile")
            hermes(store, "plugins", "enable", "galere", profile=name)
            with store.transaction("operator") as tx:
                tx.execute("UPDATE profiles SET managed=1 WHERE name=?", name)
                tx.set_option("profile-build-" + name, activation.LOADED_BUILD)
                tx.event("profile.created", project, role=role, name=name)
        diagnostics.step("Check the profile’s model and reasoning settings")
        configure_profile(store, name)
        return name


def configure_profile(store, name):
    """Keep chat model settings in sync without mirroring the owner's credentials."""
    from . import staff_models
    from .config import settings

    with store.transaction(read=True) as tx:
        profile = tx.one("SELECT * FROM profiles WHERE name=? AND managed=1", name)
        if not profile:
            return
        project = profile["project"]
        cfg = tx.project(project)["config"] if project else settings(tx)
        agent = cfg["staff"][profile["role"]]
        previous = tx.option("profile-" + name, {})
    # Seed new profiles once. A blank field on an existing profile leaves its
    # own selection alone, including changes made through hermes -p NAME model.
    defaults = {}
    if not previous and (not agent["provider"] or not agent["model"]):
        defaults = staff_models.read_selection(home(store))
        if defaults is None:
            raise Error("Cannot read the main Hermes model settings.")
    try:
        config = staff_models.profile_config(home(store) / "profiles" / name)
        current = staff_models.selection(config)
        target = agent["model"] or defaults.get("model") or current["model"]
        effort_key, current["effort"], effort_literal = staff_models.effort_setting(
            config, target, agent["effort"]
        )
    except Exception:
        raise Error("Cannot read Hermes model settings for " + name) from None
    keys = {"provider": "model.provider", "model": "model.default", "effort": effort_key}
    values = {}
    for field, key in keys.items():
        value = agent[field] or defaults.get(field)
        if not value:
            continue
        values[key] = value
        if value != current[field]:
            literal = effort_literal if field == "effort" else value
            hermes(store, "config", "set", key, literal, profile=name)
    if previous == values:
        return
    with store.transaction("operator") as tx:
        tx.set_option("profile-" + name, values)


def unregister(store, project):
    from . import diagnostics

    with lock(store.root / "host.lock"):
        with store.transaction(read=True) as tx:
            profiles = tx.all("SELECT * FROM profiles WHERE project=?", project)
            for profile in profiles:
                if not owns_profile_name(tx, profile):
                    raise Error("Profile ownership changed. Check " + profile["name"])
        for profile in profiles:
            name = profile["name"]
            path = home(store) / "profiles" / name
            if path.is_symlink() or (path.exists() and (path / "plugins" / "galere").resolve() != PACKAGE):
                raise Error("Profile ownership changed. Check " + name)
            if path.exists():
                diagnostics.step("Remove the project’s managed Hermes profile")
                hermes(store, "profile", "delete", name, "-y")
            with store.transaction("operator") as tx:
                tx.execute("DELETE FROM profiles WHERE name=?", name)
                tx.set_option("profile-" + name, {})
                tx.execute("DELETE FROM options WHERE name=?", "profile-build-" + name)
                tx.event("profile.removed", project, name=name)
        with store.transaction("operator") as tx:
            tx.execute("DELETE FROM options WHERE name=?", "profile-suffix-" + project)


def prerequisites():
    """Cheap presence hints for overview polling. Run configuration probes separately."""
    present = {name: bool(shutil.which(name)) for name in ("git", "gh", "codex", "copilot")}
    present["ollama"] = bool(shutil.which("curl"))
    return present
