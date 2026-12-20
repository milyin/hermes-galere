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


PROBE_ERROR = "Codex could not report its settings. Update Codex CLI and check its configuration."
# App-server spells the same permission differently on threads and turns.
THREAD_ACCESS = {"approvalPolicy": "never", "sandbox": "danger-full-access"}
TURN_ACCESS = {"approvalPolicy": "never", "sandboxPolicy": {"type": "dangerFullAccess"}}
ACCESS_ERROR = (
    "Codex did not grant full access without approval prompts. "
    "Check whether a managed policy limits this account."
)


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
                    raise Error(PROBE_ERROR if self.log is None else "Codex exited without a result")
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
                if self.log is None:
                    if method == "thread/start":
                        raise Error(
                            "Codex could not open a session. Check your Codex sign-in and whether "
                            "a managed policy allows full access without approval prompts."
                        )
                    raise Error(PROBE_ERROR)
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
        # Scope the access contract to this thread, including probes, resumes
        # and replacement threads. Leave the user's other Codex sessions alone.
        args = {"cwd": str(cwd), **THREAD_ACCESS}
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
                    failure = final.get("error") or {}
                    self.log.write("error", failure or final.get("status"))
                    if isinstance(failure, dict) and failure.get("codexErrorInfo") == "modelNotFound":
                        raise Error(
                            "Codex could not use this model. In Team, check the Worker’s model name and "
                            "account access or clear the field for the Codex default. Then retry this step."
                        )
                    raise Error("Codex did not complete this turn. See the session log.")
                return text, metrics


def _worker_access(bound):
    """Verify what Codex actually granted, including on an older saved thread."""
    sandbox = bound.get("sandbox")
    mode = sandbox.get("type") if isinstance(sandbox, dict) else None
    approval = bound.get("approvalPolicy")
    if mode != TURN_ACCESS["sandboxPolicy"]["type"] or approval != TURN_ACCESS["approvalPolicy"]:
        raise Error(ACCESS_ERROR)
    return {"access": mode, "approval": approval}


def _checked_access(bound, account):
    # Custom providers may explicitly opt out of OpenAI authentication.
    if account.get("requiresOpenaiAuth") is not False and not account.get("account"):
        raise Error("Run codex login as the system user that runs Hermes, then check again.")
    if not isinstance(bound.get("model"), str) or not bound["model"].strip():
        raise Error("Choose a default model in Codex for the account running Hermes.")
    return {"model": bound["model"], **_worker_access(bound)}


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
            raise Error("Hermes cannot start Codex. Check its installation and permissions.") from exc
        deadline = time.monotonic() + 15

        def check_deadline():
            if time.monotonic() > deadline:
                raise Error("Codex took too long to respond. Check its configuration and try again.")

        client = Client(proc, check_deadline, None)
        try:
            bound = client.thread(folder, "", None, ephemeral=True)
            account = client.rpc("account/read", {"refreshToken": False})
            return _checked_access(bound, account)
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
        _worker_access(bound)
        thread = bound["thread"]["id"]
        runs.identify(store, run, bound["model"], thread=thread)
        memory = History(store, run["project"]).memory(run["worker"])
        prompt = prompts.worker(run, memory, directories)
        if run["purpose"] == "dialogue":
            log.write("operator", run["context"]["input"])
        else:
            log.write("system", f"{run['purpose']} · {prompts.signature(run)}")
            log.prompt(prompt)
        check()
        result = client.rpc(
            "turn/start",
            {
                "threadId": thread,
                "model": bound["model"],
                "effort": run["config"]["effort"],
                "cwd": str(cwd),
                **TURN_ACCESS,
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
