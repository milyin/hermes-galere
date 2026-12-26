"""Direct operator access to a card's current Worker session on the Hermes host."""

from __future__ import annotations

import argparse
import fcntl
import os
import re
import shlex
import shutil
import subprocess
import sys
from contextlib import contextmanager
from time import sleep
from uuid import UUID

from . import harness, host, logs
from .steps import NAME
from .store import Error

BUSY = "A Worker terminal controls this card. Exit that terminal first."
IDENT = re.compile(r"[A-Za-z0-9]{1,64}")


def command_line(worker, card, action="--take"):
    return shlex.join(["hermes", "galere-session", worker, card, action])


def _file(root, kind, key):
    if not IDENT.fullmatch(key):
        raise Error("Invalid Galère identifier.")
    return root / "terminals" / (kind + "-" + key + ".lock")


@contextmanager
def _lock(path, message, *, shared=False):
    """The OS releases the lease when the last holder exits, including after a crash."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("a+") as stream:
        try:
            fcntl.flock(stream, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Error(message) from None
        yield stream


def project_lease(store, project, *, removing=False):
    return _lock(
        _file(store.root, "project", project),
        "Close the project's Worker terminals before removing it."
        if removing
        else "Project removal is in progress.",
        shared=not removing,
    )


def attached(tx, row):
    """A durable hold can outlive an interactive terminal. Only a locked file means connected."""
    if row["hold"] != "controlled":
        return None
    try:
        with _file(tx.root, "card", row["id"]).open() as stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return stream.read(48) or "Worker"
    except FileNotFoundError:
        pass
    return None


def current_session(card, session):
    """A Technician can repair a stalled card with a new CLI for the same Worker."""
    worker = (card["snapshot"] or {}).get("workers", {}).get(session["worker"])
    return not worker or worker["harness"] == session["harness"]


def _lookup(tx, worker, prefix):
    if not NAME.fullmatch(worker) or ("-" not in prefix and not IDENT.fullmatch(prefix)):
        raise Error("Use the Worker name and a card name or ID.")
    if "-" in prefix:
        return _session(tx, worker, tx.card(prefix))
    matches = tx.all("SELECT id FROM cards WHERE deleted IS NULL AND id GLOB ? LIMIT 2", prefix.lower() + "*")
    if not matches:
        raise Error("Card not found. Copy its name from Cards in the default Hermes installation.")
    if len(matches) > 1:
        raise Error(
            "Several cards match. Use a name, a longer ID or copy the command from Sessions and runs."
        )
    return _session(tx, worker, tx.card(matches[0]["id"]))


def _session(tx, worker, row):
    found = tx.all(
        """SELECT * FROM sessions WHERE card=? AND generation=? AND project=? AND worker=? COLLATE NOCASE""",
        row["id"],
        row["generation"],
        row["project"],
        worker,
    )
    found = [s for s in found if current_session(row, s)]
    matches = [s for s in found if s["worker"] == worker] or found
    if len(matches) != 1 or not NAME.fullmatch(matches[0]["worker"]):
        raise Error("Choose a Worker from this card’s current sessions in Cards → Sessions and runs.")
    return row, {**matches[0], "card_name": row["name"]}


def _view(store, session):
    """Follow the selected Worker's latest Galère run. Never start a harness from a log viewer."""
    with store.transaction(read=True) as tx:
        run = tx.one("SELECT * FROM runs WHERE session=? ORDER BY rowid DESC LIMIT 1", session["id"])
    if not run:
        raise Error("No run has been recorded for this Worker.")
    print(f"{session['worker']} · card {session['card_name']} · run {run['id']} · {run['state']}", flush=True)
    offset = 0
    while True:
        page = logs.transcript(store, run, offset)
        for item in page["items"]:
            # Model and tool output can contain terminal control sequences.
            line = f"[{item['kind']}] {item['text']}"
            print("".join(c for c in line if c.isprintable() or c in "\n\t"), flush=True)
        if page["offset"] != offset:
            offset = page["offset"]
            continue
        if page["done"]:
            if not offset:
                print("No retained log. Check card history in the WebApp.")
            return
        sleep(0.5)
        with store.transaction(read=True) as tx:
            run = tx.run(run["id"])


def _thread(session):
    try:
        return str(UUID(session["thread"] or ""))
    except (ValueError, AttributeError, TypeError):
        label = harness.NAMES.get(session["harness"], "Worker")
        raise Error(f"No saved {label} thread. Check the Worker log before connecting.") from None


def resume_command(session):
    """Offer a shell command only for an existing Worker session, never a new conversation."""
    if session["harness"] not in harness.INTERACTIVE or not NAME.fullmatch(session["worker"]):
        return None
    try:
        _thread(session)
    except Error:
        return None
    return command_line(session["worker"], session["card_name"])


def _claim(store, session):
    from . import cards

    with store.transaction("operator") as tx:
        row, current = _lookup(tx, session["worker"], session["card"])
        if current["id"] != session["id"]:
            raise Error("The card was restarted. Choose its new session.")
        if row["phase"] == "closed" or row["hold"] == "parked":
            raise Error("Closed and parked cards are read-only. Unpark a parked card before taking control.")
        if tx.one("SELECT 1 FROM cleanup WHERE card=?", row["id"]):
            raise Error("Scratch directory cleanup is pending. Wait for the next scheduler check.")
        if tx.one("SELECT 1 FROM messages WHERE card=?", row["id"]):
            raise Error("Wait for queued messages or discard them in the WebApp before taking control.")
        active = tx.one("SELECT session FROM runs WHERE card=? AND handled=0", row["id"])
        if not active or active["session"] != current["id"]:
            _thread(current)
        if not row["hold"]:
            cards.command(tx, row["project"], row["id"], "take")
        return bool(active)


def _launch_data(store, session):
    from .config import selected_app

    # A running turn owns its private CLI transport until the scheduler collects it.
    # Re-read the thread after collection in case the harness replaced an expired thread.
    while True:
        with store.transaction(read=True) as tx:
            row, current = _lookup(tx, session["worker"], session["card"])
            if row["hold"] != "controlled" or current["id"] != session["id"]:
                raise Error("The session changed. Check the card before reconnecting.")
            if not tx.one("SELECT 1 FROM runs WHERE card=? AND handled=0", row["id"]):
                cfg = tx.project(row["project"])["config"]
                run = tx.one("SELECT * FROM runs WHERE session=? ORDER BY rowid DESC LIMIT 1", current["id"])
                break
        sleep(0.5)
    if not run or run["worker"] != current["worker"] or run["card"] != row["id"]:
        raise Error("The Worker run is unavailable. Check the card history.")
    # Model and effort come from the Worker that ran. Access follows the current project grants.
    run["context"] = {"project": cfg}
    run["config"]["identity"] = {
        repo["name"]: selected_app(cfg, repo, current["worker"])["slug"] + "[bot]"
        for repo in cfg["repositories"]
    }
    return run, _thread(current)


def _interactive(store, run, thread, descriptors):
    from . import terminal_auth, workspace
    from .github import Apps

    if host.paused(store):
        raise Error("Hermes is paused. Resume it before starting a Worker.")
    directory = workspace.directory(store, run)
    if directory.resolve() != directory.absolute():
        raise Error("The Worker directory cannot be a symbolic link.")
    apps = Apps()
    apps.grants(run["context"]["project"], run["worker"])
    with terminal_auth.credentials(store, run, apps) as access:
        cwd, env, _ = workspace.prepare(store, run, access, refresh=False)
        return _resume(cwd, env, run["config"], thread, descriptors)


def _resume(cwd, env, config, thread, descriptors):
    from . import codex, copilot

    env.update(
        {k: os.environ[k] for k in ("TERM", "COLORTERM", "TERM_PROGRAM", "LANGUAGE") if k in os.environ}
    )
    name = config["harness"]
    if name not in harness.INTERACTIVE:
        raise Error("This Worker does not support direct terminal access.")
    if name == "copilot":
        args = copilot.arguments(config, thread, interactive=True)
        env = copilot.environment(env)
    else:
        args = codex.resume_arguments(cwd, config, thread)
    print(
        f"Opening the existing {harness.NAMES[name]} thread with Worker access. Commands can change files and GitHub.",
        flush=True,
    )
    with subprocess.Popen(args, cwd=cwd, env=env, pass_fds=descriptors) as client:
        while True:
            try:
                return client.wait()
            except KeyboardInterrupt:
                # The foreground terminal also sent Ctrl+C to the CLI. Let it handle the key.
                continue


def _take(store, session):
    project, key, worker = session["project"], session["card"], session["worker"]
    name = session["harness"]
    if name not in harness.INTERACTIVE:
        raise Error("This Worker does not support direct terminal access.")
    label = harness.NAMES[name]
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise Error("Run --take in an interactive terminal on the computer running Hermes.")
    if not shutil.which(name):
        raise Error(f"Install {label} CLI on the Hermes host and sign in with {name} login.")
    if host.paused(store):
        raise Error("Hermes is paused. Resume it before starting a Worker.")
    with project_lease(store, project) as guard, _lock(_file(store.root, "card", key), BUSY) as lease:
        lease.truncate(0)
        lease.write(worker)
        lease.flush()
        busy = _claim(store, session)
        result = None
        try:
            print(
                f"{worker} · {session['card_name']} · card held until you choose Return to workflow.",
                flush=True,
            )
            if busy:
                print(
                    "Waiting for the current turn to finish. Ctrl+C stops waiting and keeps the hold.",
                    flush=True,
                )
            run, thread = _launch_data(store, session)
            with store.transaction("operator") as tx:
                tx.event("session.terminal", project, card=key, worker=worker)
            result = _interactive(store, run, thread, (guard.fileno(), lease.fileno()))
        finally:
            with store.transaction("operator") as tx:
                tx.event("session.detached", project, card=key, worker=worker, exit_code=result)
                release = command_line(worker, tx.card(key)["name"], "--release")
            print(f"Card held. Return to workflow in Galère or run\n  {release}", flush=True)
        if result:
            print(
                f"{label} exited without a clean disconnect. Check your {label} sign-in and that {name.upper()}_HOME matches the gateway user.",
                file=sys.stderr,
            )
            raise SystemExit(result if result > 0 else 128 - result)


def session_parser(parser):
    parser.formatter_class = argparse.RawDescriptionHelpFormatter
    parser.description = (
        "Read the latest Galère run or open the Worker's own Codex or Copilot conversation.\n"
        "Use the default Hermes profile on the computer running Galère."
    )
    parser.add_argument("worker", metavar="WORKER", help="Worker name shown on the card, such as Developer")
    parser.add_argument("card", metavar="CARD", help="Card name, full ID or a unique ID prefix")
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--take", action="store_true", help="Hold the card and resume the Worker's CLI in this terminal"
    )
    group.add_argument(
        "--release", action="store_true", help="Return the held card to the workflow after exiting the CLI"
    )
    parser.epilog = (
        "Watch the latest run without pausing\n  hermes galere-session Developer DEMO-42\n\n"
        "Talk directly to the Worker\n  hermes galere-session Developer DEMO-42 --take\n"
        "The current turn can finish. You keep control after the CLI exits.\n"
        "The Worker has full access to the machine and its GitHub App permissions.\n\n"
        "Return the card to automation\n  hermes galere-session Developer DEMO-42 --release\n"
        "Or choose Return to workflow on the card in the WebApp."
    )
    parser.set_defaults(func=session_command)


def session_command(args):
    from . import cards

    try:
        store, staff = host.installation()
        if staff:
            raise Error("Use the default Hermes profile to connect to Worker sessions.")
        with store.transaction("operator", read=not args.release) as tx:
            row, session = _lookup(tx, args.worker, args.card)
            if args.release:
                cards.command(tx, row["project"], row["id"], "release")
        if args.release:
            print(f"Returned card {row['name']} to the workflow.")
        elif args.take:
            _take(store, session)
        else:
            _view(store, session)
    except Error as exc:
        raise SystemExit(str(exc)) from None
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except BrokenPipeError:
        raise SystemExit(0) from None
    except OSError:
        raise SystemExit(
            "Cannot open this Worker session. Check the Worker’s CLI and access to the local checkouts."
        ) from None
