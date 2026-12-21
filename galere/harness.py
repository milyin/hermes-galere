"""Shared Worker session lifecycle. Each CLI owns its native protocol and history."""

from __future__ import annotations

import subprocess

import psutil

from .store import Error

NAMES = {"codex": "Codex", "copilot": "Copilot"}


class Interrupted(Error):
    pass


def saved_thread(store, run):
    with store.transaction(read=True) as tx:
        record = tx.one("SELECT thread, harness FROM sessions WHERE id=?", run["session"])
    if not record or record["harness"] != run["config"]["harness"]:
        raise Interrupted("This Worker session is no longer active")
    return record["thread"]


def prompt(store, run, directories, log):
    from . import prompts
    from .projects import History

    memory = History(store, run["project"]).memory(run["worker"])
    text = prompts.worker(run, memory, directories)
    if run["purpose"] == "dialogue":
        log.write("operator", run["context"]["input"])
    else:
        log.write("system", f"{run['purpose']} · {prompts.signature(run)}")
        log.prompt(text)
    return text


def shutdown(process):
    """Stop only this invocation's process tree, giving the CLI time to exit."""
    try:
        children = psutil.Process(process.pid).children(recursive=True)
    except psutil.NoSuchProcess:
        children = []
    if process.stdin:
        try:
            process.stdin.close()
        except BrokenPipeError:
            pass
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    for child in children:
        try:
            child.terminate()
        except psutil.NoSuchProcess:
            pass
    _, left = psutil.wait_procs(children, timeout=1)
    for child in left:
        try:
            child.kill()
        except psutil.NoSuchProcess:
            pass
