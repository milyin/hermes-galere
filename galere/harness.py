"""Shared Worker session lifecycle. Each harness owns its native protocol and history."""

from __future__ import annotations

import subprocess

import psutil

from .store import Error

NAMES = {"codex": "Codex", "copilot": "Copilot", "ollama": "Ollama"}
INTERACTIVE = {"codex", "copilot"}


class Interrupted(Error):
    pass


def selection(config, access):
    label = NAMES[config["harness"]]
    model = config["model"] or access["model"]
    if model not in access["models"]:
        # A custom Codex provider can supply a default outside model/list.
        if config["harness"] == "codex" and not config["model"]:
            return model, config["effort"]
        raise Error(
            f"{label} model {model} is unavailable. Check this Worker’s model in Workflow → Team "
            "or clear the field for the gateway default."
        )
    efforts = access["models"][model]
    if efforts and config["effort"] not in efforts:
        raise Error(
            f"{label} model {model} supports these reasoning levels – {', '.join(efforts)}. "
            "Choose a supported level in Workflow → Team."
        )
    # Distinguish an explicit "none" level from a model with no effort control.
    return model, config["effort"] if efforts else None


def saved_thread(store, run):
    with store.transaction(read=True) as tx:
        record = tx.one("SELECT thread, harness FROM sessions WHERE id=?", run["session"])
    if not record or record["harness"] != run["config"]["harness"]:
        raise Interrupted("This Worker session is no longer active")
    return record["thread"]


def prompt(store, run, directories, log, *, git_history=None):
    from . import prompts
    from .projects import History

    memory = History(store, run["project"]).memory(run["worker"])
    text = prompts.worker(run, memory, directories, git_history=git_history)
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
