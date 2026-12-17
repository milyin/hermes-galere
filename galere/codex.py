"""Codex app-server v2 over a private stdio connection owned by one supervisor."""

from __future__ import annotations

import json
import os
import selectors
import subprocess
import tempfile
import time
from collections import deque

import psutil

from . import host, prompts, runs
from .projects import History
from .store import Error, encode


class Interrupted(Error):
    pass


def shutdown(process):
    """Stop only this invocation's process tree, giving the app server time to exit."""
    try:
        children = psutil.Process(process.pid).children(recursive=True)
    except psutil.NoSuchProcess:
        children = []
    if process.stdin:
        process.stdin.close()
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


class Client:
    def __init__(self, process, check, log):
        self.process, self.check, self.log = process, check, log
        self.selector = selectors.DefaultSelector()
        self.selector.register(process.stdout, selectors.EVENT_READ)
        self.buffer = bytearray()
        self.pending = deque()
        self.seq = 0

    def send(self, value):
        self.process.stdin.write(encode(value).encode("utf-8") + b"\n")
        self.process.stdin.flush()

    def receive(self, deadline):
        while b"\n" not in self.buffer:
            self.check()
            if time.monotonic() > deadline:
                raise Error("Codex response timed out")
            if self.selector.select(timeout=1):
                raw = os.read(self.process.stdout.fileno(), 65536)
                if not raw:
                    raise Error("Codex exited without a result")
                self.buffer.extend(raw)
                if len(self.buffer) > 32000000:
                    raise Error("Oversized Codex response")
        line, _, self.buffer = self.buffer.partition(b"\n")
        msg = json.loads(line)
        if "id" in msg and "method" in msg:
            # There is no unattended approver. Interrupt and expose the request
            # to the operator without returning an approval decision.
            raise Interrupted("Codex needs interactive attention for " + msg["method"])
        return msg

    def rpc(self, method, params):
        self.seq += 1
        self.send(dict(id=self.seq, method=method, params=params))
        deadline = time.monotonic() + 60
        while True:
            msg = self.receive(deadline)
            if msg.get("id") != self.seq:
                self.pending.append(msg)
                continue
            if msg.get("error"):
                message = str(msg["error"].get("message", "unknown error"))
                if self.log:
                    self.log.write("error", message[:1000])
                if method == "thread/resume" and any(
                    s in message.lower() for s in ("no rollout found", "thread not found", "no saved rollout")
                ):
                    return None
                raise Error("Codex refused " + method + ". See the session log.")
            return msg["result"]

    def thread(self, cwd, model, prior, *, ephemeral=False):
        self.rpc(
            "initialize", {"clientInfo": {"name": "galere", "title": "Galère", "version": prompts.VERSION}}
        )
        self.send({"method": "initialized"})
        args = {"cwd": str(cwd)}
        if ephemeral:
            args["ephemeral"] = True
        if model:
            args["model"] = model
        if prior:
            reply = self.rpc("thread/resume", {**args, "threadId": prior, "excludeTurns": True})
            if reply:
                if reply["thread"].get("status", {}).get("type") == "active":
                    raise Interrupted("The previous Codex thread is still active")
                return reply
            self.log.write("system", "Harness history is unavailable. Starting a fresh thread.")
        return self.rpc("thread/start", args)

    def answer(self, thread, turn, deadline):
        text = ""
        metrics = {}
        previous_total = None
        while True:
            msg = self.pending.popleft() if self.pending else self.receive(deadline)
            event, params = msg.get("method"), msg.get("params", {})
            if params.get("threadId", thread) != thread or params.get("turnId", turn) != turn:
                continue
            item = params.get("item", {})
            if event == "item/started" and item.get("type") == "commandExecution":
                self.log.write("command", item.get("command", "")[:4000])
            elif event == "item/completed":
                if item.get("type") == "agentMessage":
                    text = item["text"]
                    self.log.write("assistant", text)
                elif item.get("type") == "commandExecution":
                    self.log.write("exit", str(item.get("exitCode", item.get("status", ""))))
                elif item.get("type") == "fileChange":
                    self.log.write("files", ", ".join(c["path"] for c in item.get("changes", [])))
            elif event == "thread/tokenUsage/updated":
                # A single turn can make many model calls. "total" counts the
                # whole thread, including earlier conversations and retries.
                usage = params["tokenUsage"]
                total = usage.get("total", {}).get("totalTokens")
                if total is not None and total == previous_total:
                    continue
                previous_total = total
                for name, field in (
                    ("tokens", "totalTokens"),
                    ("input", "inputTokens"),
                    ("output", "outputTokens"),
                    ("cached", "cachedInputTokens"),
                ):
                    metrics[name] = metrics.get(name, 0) + usage["last"].get(field, 0)
            elif event == "error":
                self.log.write("error", params.get("error", {}).get("message", "Codex error"))
            elif event == "turn/completed" and params["turn"]["id"] == turn:
                final = params["turn"]
                if final.get("status") != "completed":
                    self.log.write("error", final.get("error") or final.get("status"))
                    raise Error("Codex did not complete this turn. See the session log.")
                return text, metrics


def check_access(store):
    """Query the installed harness. No model turn, shell command or project checkout."""
    env = host.environment(host.home(store), worker=True)
    with tempfile.TemporaryDirectory(dir=store.root) as folder:
        try:
            proc = subprocess.Popen(
                ["codex", "app-server", "--listen", "stdio://"],
                cwd=folder,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            raise Error("The Hermes gateway cannot launch codex. Check its PATH.") from exc
        client = Client(proc, lambda: None, None)
        try:
            bound = client.thread(folder, "", None, ephemeral=True)
            account = client.rpc("account/read", {"refreshToken": False})
            if account.get("requiresOpenaiAuth") and not account.get("account"):
                raise Error("Sign in to Codex as the gateway user with codex login.")
            mode = bound.get("sandbox") or {}
            if mode.get("type") == "readOnly" or mode.get("networkAccess") is False:
                raise Error(
                    "Codex needs working directory writes and network access to run gh. "
                    "Check the Codex settings for the gateway user. See the setup guide."
                )
            return {
                "model": bound.get("model"),
                "access": mode.get("type"),
                "approval": bound.get("approvalPolicy"),
            }
        finally:
            client.selector.close()
            shutdown(proc)


def execute(store, run, workspace, log, check, timeout):
    cwd, env, directories = workspace
    with store.transaction(read=True) as tx:
        record = tx.one("SELECT thread FROM sessions WHERE id=?", run["session"])
    if not record:
        raise Interrupted("This session is no longer active")
    process = subprocess.Popen(
        ["codex", "app-server", "--listen", "stdio://"],
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    client = Client(process, check, log)
    try:
        bound = client.thread(cwd, run["config"]["model"], record["thread"])
        thread = bound["thread"]["id"]
        runs.identify(store, run, bound["model"], thread=thread)
        memory = History(store, run["project"]).memory(run["worker"])
        prompt = prompts.worker(run, memory, directories)
        if run["purpose"] == "dialogue":
            log.write("operator", run["context"]["input"])
        else:
            log.write("system", f"{run['purpose']} · {prompts.signature(run)}")
        check()
        result = client.rpc(
            "turn/start",
            {
                "threadId": thread,
                "model": bound["model"],
                "effort": run["config"]["effort"],
                "cwd": str(cwd),
                "input": [{"type": "text", "text": prompt}],
            },
        )
        turn = result["turn"]["id"]
        runs.identify(store, run, bound["model"], turn=turn)
        try:
            return client.answer(thread, turn, time.monotonic() + timeout)
        except (Error, KeyboardInterrupt):
            client.send(
                {"id": 9999, "method": "turn/interrupt", "params": {"threadId": thread, "turnId": turn}}
            )
            raise
    finally:
        client.selector.close()
        shutdown(process)
