"""Opt-in native Ollama tool for trusted project Workers with full command access."""

from __future__ import annotations

import os
import selectors
import signal
import subprocess
import tempfile
import time

import psutil

from . import logs, protocol
from .store import Error

TOOL = {
    "type": "function",
    "function": {
        "name": "shell",
        "description": (
            "Run one POSIX shell script in the directory containing your local checkouts. Use git and gh for repository operations. "
            "Each call starts in the parent directory of the listed checkouts. Return one tool call at a time."
        ),
        "parameters": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
            "additionalProperties": False,
        },
    },
}


def routine_schema(final):
    """Constrain the planning turn to a single typed tool call or a refusal."""
    call = {
        "type": "object",
        "properties": {
            "name": {"type": "string", "enum": ["shell"]},
            "arguments": TOOL["function"]["parameters"],
        },
        "required": ["name", "arguments"],
        "additionalProperties": False,
    }
    refusal = {**final["properties"], "status": {"type": "string", "enum": ["blocked"]}}
    return {"oneOf": [call, {**final, "properties": refusal}]}


def routine_call(message):
    """Only parse an explicitly requested tool plan. Never extract commands from prose."""
    if message.get("tool_calls"):
        raise Error("Expected one structured command plan without additional tools.")
    value = protocol.parse_json(message.get("content"))
    if isinstance(value, dict) and set(value) == {"name", "arguments"}:
        return dict(role="assistant", content="", tool_calls=[dict(function=value)])
    return message


def _group_exists(pgid):
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        # A previous group number may now belong to another account.
        return True


def _group_running(pgid, *, after_kill=False):
    if not _group_exists(pgid):
        return False
    checked = set()
    zombies = set()
    for pid in psutil.pids():
        try:
            if os.getpgid(pid) == pgid:
                if psutil.Process(pid).status() != psutil.STATUS_ZOMBIE:
                    return True
                zombies.add(pid)
            checked.add(pid)
        except (ProcessLookupError, psutil.NoSuchProcess):
            continue

    # After SIGKILL we only wait for the remaining members to exit.
    if after_kill:
        return False

    # A writer can fork and exit between enumeration and getpgid. An empty
    # scan cannot clear a group the kernel still sees.
    if not _group_exists(pgid):
        return False
    if not zombies:
        return True

    # Unreaped zombies keep the group visible but cannot fork. Verify that
    # they still account for it, including any PIDs missed by the first scan.
    current = set(psutil.pids())
    if not zombies.intersection(current):
        return _group_exists(pgid)
    for pid in current - checked:
        try:
            if os.getpgid(pid) == pgid:
                return True
        except ProcessLookupError:
            # This process could itself have handed off to another child.
            return True
    return False


class BackgroundCommand(Error):
    """Scratch cleanup must wait for a successful turn's shell group."""


def _group_owners(tx, key):
    owners = tx.option(key, {})
    if isinstance(owners, list):
        # Older supervisors stored only project membership. Until those groups
        # exit we cannot exclude any card. New project jobs have a null owner.
        return dict.fromkeys(owners, "*")
    return {int(pgid): card for pgid, card in owners.items()}


def remember_groups(tx, project, card, groups):
    """Keep the groups released by successful turns across scheduler restarts."""
    key = "ollama-groups-" + project
    remaining = {
        pgid: owner
        for pgid, owner in _group_owners(tx, key).items()
        if not psutil.pid_exists(pgid) and _group_exists(pgid)
    }
    remaining.update(dict.fromkeys(groups, card))
    tx.set_option(key, remaining)


def check_cleanup(tx, project, card=None):
    """Forget finished groups only for the card or project being released."""
    key = "ollama-groups-" + project
    owners = _group_owners(tx, key)
    if not owners:
        return
    remaining = {}
    for pgid, owner in owners.items():
        if card is not None and owner not in (card, "*"):
            remaining[pgid] = owner
            continue
        # The leader was reaped before registration. Never signal a stored
        # group number, which may have been reused since the turn finished.
        try:
            if not psutil.pid_exists(pgid) and _group_running(pgid):
                raise BackgroundCommand(
                    "An Ollama background command is still running. Retry after it exits."
                )
        except (OSError, psutil.AccessDenied):
            raise BackgroundCommand(
                "Cannot verify that the Ollama background commands have exited. Retry later."
            ) from None
    if not remaining:
        tx.execute("DELETE FROM options WHERE name=?", key)
    elif remaining != owners:
        tx.set_option(key, remaining)


def _stop_group(child):
    # The shell may have exited while its descendants still hold the pipe.
    # Its original PID remains the group ID even after they are reparented.
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    child.wait()
    while _group_running(child.pid, after_kill=True):
        time.sleep(0.01)


def _stop_orphans(child):
    # We reaped this group leader before registering cleanup. A new process
    # with that PID belongs to a different invocation.
    if not psutil.pid_exists(child.pid):
        _stop_group(child)


def _command(command, workspace, check, on_abort=None, groups=None):
    cwd, env, _ = workspace
    # Keep scripts out of argv and drain output even after the context budget is full.
    output = bytearray()
    deadline = time.monotonic() + 120
    with tempfile.NamedTemporaryFile() as script, selectors.DefaultSelector() as selector:
        script.write(command.encode())
        script.flush()
        with subprocess.Popen(
            ["/bin/sh", script.name],
            cwd=cwd,
            env=env,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        ) as child:
            try:
                selector.register(child.stdout, selectors.EVENT_READ)
                while True:
                    # The final wait can deliver EOF and an interruption together.
                    check()
                    if time.monotonic() >= deadline:
                        raise Error("Ollama shell command timed out. Check the Worker log before retrying.")
                    if not selector.get_map() and child.poll() is not None:
                        if on_abort is not None and _group_exists(child.pid):
                            on_abort.callback(_stop_orphans, child)
                            if groups is not None:
                                groups.append(child.pid)
                        break
                    for key, _ in selector.select(0.25):
                        block = os.read(key.fd, 8192)
                        if not block:
                            selector.unregister(key.fileobj)
                        elif len(output) < 16000:
                            output.extend(block)
            except BaseException:
                _stop_group(child)
                raise
    return child.returncode, output.decode(errors="replace")


def apply(message, messages, workspace, log, check, on_abort=None, groups=None):
    calls = message["tool_calls"]
    if not isinstance(calls, list) or len(calls) != 1 or not isinstance(calls[0], dict):
        raise Error("Expected one Ollama shell tool call.")
    function = calls[0].get("function")
    if not isinstance(function, dict) or function.get("name") != "shell":
        raise Error("Unsupported Ollama tool.")
    args = function.get("arguments")
    if not isinstance(args, dict) or set(args) != {"command"}:
        raise Error("Invalid Ollama shell arguments.")
    command = args["command"]
    if not isinstance(command, str) or not command.strip() or len(command) > 8000 or "\0" in command:
        raise Error("Invalid Ollama shell command.")
    check()
    log.write("command", command)
    try:
        code, output = _command(command, workspace, check, on_abort, groups)
    except OSError:
        raise Error("Cannot run the Ollama shell tool. Check the Worker’s local directory.") from None
    content = logs.redact(f"Exit code {code}\n{output}", log.secrets)
    if len(content) > 4000:
        content = content[:4000] + "\n[truncated]"
    log.write("output", content)
    messages.append(dict(role="assistant", content="", tool_calls=calls))
    messages.append(dict(role="tool", tool_name="shell", content=content))
    return code
