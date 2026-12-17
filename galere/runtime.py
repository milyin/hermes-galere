"""Short Hermes cron pulse and one restart-independent supervisor per invocation."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import psutil

from . import VERSION, channel, codex, host, logs, prompts, runs, workspace
from .config import settings
from .github import Apps, GitHub
from .manager import InvalidAgreement, Manager
from .projects import Projects
from .scheduler import Scheduler, complete, incident
from .store import Error


def owner_key(pid):
    """Linux adjusts the wall-clock boot time even during a live turn.

    Pair the kernel's immutable process start ticks with this boot's UUID.
    Names in /proc/PID/stat can contain spaces and closing parentheses.
    """
    if not sys.platform.startswith("linux"):
        return None
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    fields = Path(f"/proc/{pid}/stat").read_bytes().rsplit(b")", 1)[1].split()
    return f"{boot}/{int(fields[19])}"


class Processes:
    def __init__(self, store):
        self.store = store

    def start(self, run):
        env = host.environment(host.home(self.store))
        argv = ["hermes", "-p", "default", host.PULSE, "--run", run["id"]]
        if sys.platform.startswith("linux") and shutil.which("systemd-run"):
            # A user scope prevents systemd's mixed kill mode from taking an
            # active turn down with its gateway. Foreground and launchd use a
            # fresh session. Do not silently downgrade a systemd service.
            if env.get("XDG_RUNTIME_DIR") and (
                os.path.exists(env["XDG_RUNTIME_DIR"] + "/bus") or env.get("DBUS_SESSION_BUS_ADDRESS")
            ):
                argv = [
                    "systemd-run",
                    "--user",
                    "--quiet",
                    "--scope",
                    "--collect",
                    "--unit=galere-" + run["id"],
                    "--",
                    *argv,
                ]
        subprocess.Popen(
            argv,
            cwd=self.store.root,
            env=env,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def owner(self, run):
        if not run["owner"]:
            return None
        try:
            proc = psutil.Process(run["owner"])
            if run.get("owner_key"):
                if owner_key(proc.pid) != run["owner_key"]:
                    return None
            elif proc.create_time() != run["started_pid"]:
                # Pre-migration turns can still be running during an upgrade.
                if sys.platform.startswith("linux") and run["id"] in proc.cmdline():
                    raise psutil.AccessDenied(proc.pid)
                return None
            if proc.status() == psutil.STATUS_ZOMBIE:
                return None
            return proc
        except (psutil.NoSuchProcess, FileNotFoundError, ProcessLookupError):
            return None

    def observe(self, run):
        if run["state"] == "reserved":
            if run["cancel"] or self.store.now() - run["start"] > 120:
                return "lost"
            return "starting"
        try:
            if not self.owner(run):
                return "lost"
        except (psutil.AccessDenied, OSError):
            return "uncertain"
        if self.store.now() - run["heartbeat"] > 300:
            return "uncertain"
        return "active"

    def stop(self, run):
        try:
            owner = self.owner(run)
            if owner:
                children = owner.children(recursive=True)
                owner.terminate()
                for proc in reversed(children):
                    try:
                        proc.terminate()
                    except psutil.NoSuchProcess:
                        pass
                _, survivors = psutil.wait_procs([owner, *children], timeout=4)
                for proc in survivors:
                    try:
                        proc.kill()
                    except psutil.NoSuchProcess:
                        pass
                psutil.wait_procs(survivors, timeout=1)
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            return


def engine(store):
    return Scheduler(store, Processes(store), memory=Projects(store).remember)


def _staff(store, run, log, check):
    cfg = run["config"]
    with store.transaction(read=True) as tx:
        profile = tx.one(
            "SELECT name FROM profiles WHERE project=? AND role=? AND managed=1",
            run["project"],
            run["worker"],
        )
    if not profile:
        raise Error("Provision the managed Staff profiles in Settings")
    env = host.environment(host.home(store))
    toolsets = "galere,memory"
    if run["worker"] == "RepairService":
        toolsets += ",file,terminal"
    argv = [
        "hermes",
        "-p",
        profile["name"],
        "chat",
        "--query-file",
        "-",
        "--oneshot",
        "--format",
        "stream-json",
        "--toolsets",
        toolsets,
        "--reasoning",
        cfg["effort"],
    ]
    if cfg["model"]:
        argv += ["--model", cfg["model"]]
    if cfg["provider"]:
        argv += ["--provider", cfg["provider"]]
    work = store.root / "staff" / profile["name"]
    work.mkdir(parents=True, mode=0o700, exist_ok=True)
    child = subprocess.Popen(
        argv, env=env, cwd=work, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    payload = prompts.staff(run).encode()
    try:
        while True:
            try:
                output, err = child.communicate(input=payload, timeout=2)
                break
            except subprocess.TimeoutExpired:
                payload = None
                check()
    finally:
        if child.poll() is None:
            codex.shutdown(child)
    final = None
    for line in output.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if item.get("type") == "system":
            runs.identify(store, run, item.get("model") or cfg["model"] or "profile default")
        elif item.get("type") == "tool_use":
            log.write("tool", item["name"] + " " + str(item.get("input", {}).get("action", "")))
        elif item.get("type") == "result":
            final = item
    if child.returncode or not final or final["exit_code"]:
        log.write("error", (final or {}).get("error") or err.decode(errors="replace")[-2000:])
        raise Error("Hermes Staff turn failed. Check this profile's model and credentials.")
    log.write("assistant", final["text"])
    metrics = final.get("tokens", {})
    return final["text"], {
        "tokens": metrics.get("total", 0),
        "input": metrics.get("input", 0),
        "output": metrics.get("output", 0),
    }


def supervise(store, run_id, *, apps=None, prepare=workspace.prepare):
    """Claim once before any external write. A saved completion outlives this process."""
    run = runs.claim(
        store, run_id, os.getpid(), psutil.Process().create_time(), owner_key=owner_key(os.getpid())
    )
    if not run:
        return
    apps = apps or Apps()
    raw, metrics, error = None, {}, ""
    log = logs.Log(store, run)
    stopped = False

    def stop(*_):
        nonlocal stopped
        stopped = True

    previous = signal.signal(signal.SIGTERM, stop)
    try:
        with store.transaction(read=True) as tx:
            duration = settings(tx)["run_minutes"] * 60
        deadline = time.monotonic() + duration
        last_beat = 0

        def check():
            nonlocal last_beat
            stamp = time.monotonic()
            if stopped or stamp > deadline:
                raise codex.Interrupted("Turn interrupted or timed out")
            if stamp >= last_beat + 2:
                if not runs.heartbeat(store, run_id):
                    raise codex.Interrupted("Cancelled by operator or Technician")
                last_beat = stamp

        check()
        grants = {}
        if run["kind"] == "worker" or run["worker"] == "GitHubManager":
            grants = apps.grants(run["context"]["project"], run["worker"])
            log = logs.Log(store, run, grants.values())
        if run["worker"] == "GitHubManager":
            gh = GitHub(run["context"]["project"], grants, apps.client)
            manager = Manager(store, run["project"], gh, run["context"]["project"])
            with channel.serve(store, run, manager) as calls:
                raw, metrics = _staff(store, run, log, check)
            if not calls["reads"]:
                raise Error(
                    "GitHub Manager did not read any sources. "
                    + (calls["last_error"] or "Check the profile's model and tool support.")
                )
        elif run["kind"] == "staff":
            raw, metrics = _staff(store, run, log, check)
        else:
            checkout = prepare(store, run, grants)
            check()
            if run["config"]["role"] == "Merger" and run["purpose"] != "dialogue":
                with store.transaction(read=True) as tx:
                    row = tx.card(run["card"], run["project"])
                if row["source"]:
                    cfg = run["context"]["project"]
                    Manager(store, run["project"], GitHub(cfg, grants, apps.client), cfg).preflight(row)
                    check()
            raw, metrics = codex.execute(store, run, checkout, log, check, duration)
        raw = logs.redact(raw, grants.values())
    except InvalidAgreement as exc:
        metrics["approval_invalidated"] = True
        error = str(exc)
    except Error as exc:
        error = logs.redact(str(exc))
    except Exception as exc:
        error = f"Invocation failed ({type(exc).__name__}). Check the harness and workspace."
    finally:
        signal.signal(signal.SIGTERM, previous)
        if error:
            log.write("error", error)
        complete(store, run["request"], raw, error=error, metrics=metrics)


def pulse(store):
    if host.paused(store):
        return
    try:
        with host.lock(store.root / "pulse.lock", wait=False):
            with store.transaction() as tx:
                if not tx.option("cron", {}).get("enabled"):
                    return
                tx.set_option("pulse", tx.at)
                if tx.option("version", VERSION) != VERSION:
                    tx.event("plugin.changed", version=VERSION)
                    if tx.one("SELECT id FROM repairs LIMIT 1"):
                        incident(tx, None, "Reassess stored repairs for " + VERSION, repair=True)
                tx.set_option("version", VERSION)
            scheduler = engine(store)
            scheduler.reconcile()
            workspace.clean(store)
            scheduler.sample()
            scheduler.timers()
            scheduler.health()
            scheduler.triage()
            scheduler.dispatch()
            logs.prune(store)
            with store.transaction(read=True) as tx:
                candidates = tx.all(
                    """SELECT id,config FROM projects WHERE removed IS NULL
                    AND (last_sync IS NULL OR last_sync<?) ORDER BY last_sync""",
                    tx.at - 600,
                )
            for project in candidates:
                if project["config"].get("backup"):
                    from .service import Service

                    Service(store).sync(project["id"])
                    break
    except BlockingIOError:
        # Another pulse owns this minute. Do not queue a second one.
        return
