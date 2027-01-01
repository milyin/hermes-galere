"""Codex app-server v2 over a private stdio connection owned by one supervisor."""

from __future__ import annotations

import json
import os
import selectors
import subprocess
import tempfile
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import get_args

from . import harness, host, prompts, runs, usage
from .config import Effort
from .harness import Interrupted, saved_thread, shutdown
from .harness import prompt as worker_prompt
from .store import Error, encode

PROBE_ERROR = "Codex could not report its settings. Update Codex CLI and check its configuration."
# App-server spells the same permission differently on threads and turns.
THREAD_ACCESS = {"approvalPolicy": "never", "sandbox": "danger-full-access"}
TURN_ACCESS = {"approvalPolicy": "never", "sandboxPolicy": {"type": "dangerFullAccess"}}
ACCESS_ERROR = (
    "Codex did not grant full access without approval prompts. "
    "Check whether a managed policy limits this account."
)


class _TurnUsage:
    """Track model responses separately from app-server usage notifications."""

    def __init__(self, metrics):
        self.metrics = metrics
        self.seen = set()
        self.reports = self.responses = 0
        self.batch = None

    def completed(self, kind):
        # Parallel tools can come from one response. An answer after a tool
        # requires another call even if the first produced no usage event.
        if kind in {
            "commandExecution",
            "mcpToolCall",
            "dynamicToolCall",
            "fileChange",
            "webSearch",
            "collabAgentToolCall",
        }:
            if self.batch is None:
                self.responses += 1
            self.batch = "tools"
        elif kind == "agentMessage":
            if self.batch != "message":
                self.responses += 1
            self.batch = "message"

    def update(self, report, current):
        report = report if isinstance(report, dict) else {}
        last = report.get("last")
        last = last if isinstance(last, dict) else {}
        observed = usage.report(
            total=last.get("totalTokens"),
            input=last.get("inputTokens"),
            output=last.get("outputTokens"),
            cached=last.get("cachedInputTokens"),
        )
        # Resume queues the thread's latest usage, including direct chats.
        # An unchanged total can still carry a new, explicit zero in last.
        cumulative = report.get("total")
        if isinstance(cumulative, dict) and usage.valid(total := cumulative.get("totalTokens")):
            key = (total, observed.get("tokens") == 0)
            if key in self.seen:
                return
            self.seen.add(key)
        if current:
            self.batch = None
            self.reports += 1
            usage.merge(self.metrics, observed)

    def finish(self):
        if self.responses > self.reports or not self.reports:
            usage.merge(self.metrics, usage.report())


class Rejected(Error):
    """A provider decision must survive collection without replaying the request."""

    def __init__(self, code):
        self.code = code
        super().__init__(f"Codex rejected this request ({code}). No automatic retry.")


def _check_rejection(failure):
    if not isinstance(failure, dict):
        return
    code = failure.get("codexErrorInfo")
    if code in (
        "cyberPolicy",
        "bioPolicy",
        "misalignmentPolicyViolation",
        "inferenceHookDenied",
        "tooManyDenials",
        "policyViolation",
        "contentPolicyViolation",
    ):
        raise Rejected(code)
    # Older providers can wrap an explicit safety rejection in a generic error.
    message = str(failure.get("message", "")).casefold()
    if failure.get("misalignment") or any(
        phrase in message
        for phrase in (
            "your request was rejected as a result of our safety system",
            "your request was blocked by our safety system",
            "your request was flagged for potential cybersecurity risk",
        )
    ):
        raise Rejected("policy")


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
                if method == "turn/start":
                    _check_rejection(msg["error"].get("data"))
                    _check_rejection(msg["error"])
                message = str(msg["error"].get("message", "unknown error"))
                if self.log:
                    self.log.write("error", message[:1000])
                if method == "thread/resume" and any(
                    s in message.lower() for s in ("no rollout found", "thread not found", "no saved rollout")
                ):
                    return None
                raise Error("Codex refused " + method + ". See the session log.")
            return msg["result"]

    def initialize(self):
        self.rpc(
            "initialize", {"clientInfo": {"name": "galere", "title": "Galère", "version": prompts.VERSION}}
        )
        self.send({"method": "initialized"})

    def thread(self, cwd, model, prior, *, ephemeral=False):
        self.initialize()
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

    def answer(self, thread, turn, deadline, metrics):
        counts = _TurnUsage(metrics)
        try:
            text = ""
            while True:
                msg = self.pending.popleft() if self.pending else self.receive(deadline)
                event, params = msg.get("method"), msg.get("params", {})
                if event == "thread/tokenUsage/updated":
                    if params.get("threadId") == thread:
                        counts.update(params.get("tokenUsage"), params.get("turnId") == turn)
                    continue
                if params.get("threadId", thread) != thread or params.get("turnId", turn) != turn:
                    continue
                # The CLI can finish a response with only a rate-limit
                # update. Separate subsequent tools without counting the
                # notification itself as a model call.
                if event == "account/rateLimits/updated" and counts.batch == "tools":
                    counts.batch = None
                item = params.get("item", {})
                if event == "item/started" and item.get("type") == "commandExecution":
                    self.log.write("command", item.get("command", "")[:4000])
                elif event == "item/completed":
                    counts.completed(item.get("type"))
                    if item.get("type") == "agentMessage":
                        display = (item.get("moderation") or {}).get("display") or {}
                        if display.get("mode") == "block":
                            raise Rejected("moderation")
                        text = item["text"]
                        self.log.write("assistant", text)
                    elif item.get("type") == "commandExecution":
                        self.log.write("exit", str(item.get("exitCode", item.get("status", ""))))
                    elif item.get("type") == "fileChange":
                        self.log.write("files", ", ".join(c["path"] for c in item.get("changes", [])))
                elif event == "error":
                    if params.get("willRetry") is False:
                        _check_rejection(params.get("error"))
                    self.log.write("error", params.get("error", {}).get("message", "Codex error"))
                elif event == "turn/completed" and params["turn"]["id"] == turn:
                    final = params["turn"]
                    if final.get("status") != "completed":
                        failure = final.get("error") or {}
                        _check_rejection(failure)
                        self.log.write("error", failure or final.get("status"))
                        if isinstance(failure, dict) and failure.get("codexErrorInfo") == "modelNotFound":
                            raise Error(
                                "Codex could not use this model. In Team, check the Worker’s model name and "
                                "account access or clear the field for the Codex default. Then retry this step."
                            )
                        raise Error("Codex did not complete this turn. See the session log.")
                    return text
        finally:
            counts.finish()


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


def _models(client, bound):
    """Read the visible model names accepted by thread/start, across all pages."""
    models = {}
    params = {}
    seen = set()
    try:
        while True:
            page = client.rpc("model/list", params)
            if not isinstance(page["data"], list):
                raise Error(PROBE_ERROR)
            for item in page["data"]:
                if item.get("hidden"):
                    continue
                name = item["model"]
                efforts = item["supportedReasoningEfforts"]
                if not isinstance(name, str) or not name.strip() or not isinstance(efforts, list):
                    raise Error(PROBE_ERROR)
                levels = [option["reasoningEffort"] for option in efforts]
                if not all(isinstance(level, str) for level in levels):
                    raise Error(PROBE_ERROR)
                supported = [level for level in levels if level in get_args(Effort)]
                if supported or not levels:
                    models[name] = supported
            cursor = page.get("nextCursor")
            if cursor is None:
                break
            if not isinstance(cursor, str) or not cursor or cursor in seen:
                raise Error(PROBE_ERROR)
            seen.add(cursor)
            params = {"cursor": cursor}
    except (KeyError, TypeError, ValueError, AttributeError):
        raise Error(PROBE_ERROR) from None
    if not models:
        raise Error("No models are available. Check the gateway account’s Codex configuration.")
    if bound["model"] not in models and bound.get("modelProvider", "openai") == "openai":
        raise Error("Codex selected an unavailable model. Check the Worker and Codex default model settings.")
    return models


@contextmanager
def _probe(store, timeout):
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
        deadline = time.monotonic() + timeout

        def check_deadline():
            if time.monotonic() > deadline:
                raise Error("Codex took too long to respond. Check its configuration and try again.")

        client = Client(proc, check_deadline, None)
        try:
            yield client, folder
        finally:
            client.selector.close()
            shutdown(proc)


def check_access(store):
    """Query the installed harness. No model turn, shell command or project checkout."""
    with _probe(store, 15) as (client, folder):
        bound = client.thread(folder, "", None, ephemeral=True)
        account = client.rpc("account/read", {"refreshToken": False})
        access = _checked_access(bound, account)
        return {**access, "models": _models(client, bound)}


@dataclass(frozen=True)
class Quota:
    """Compare accounts only in the current pulse. Persist only the numeric windows."""

    windows: dict
    account: str | None = field(default=None, repr=False)

    def same_account(self, other) -> bool | None:
        if not (self.account and other and other.account):
            return None
        return self.account == other.account


def quota(store):
    """Read the default Codex bucket without opening a thread."""
    try:
        with _probe(store, 5) as (client, _):
            client.initialize()
            reply = client.rpc("account/rateLimits/read", {"excludeResetCreditDetails": True})
        limits = (reply.get("rateLimitsByLimitId") or {}).get("codex") or reply["rateLimits"]
        return quota_report(limits, reply.get("accountId"))
    except Exception:
        # Optional telemetry can be unavailable, including for a Staff-only
        # installation with no Codex CLI. Keep independent Hermes readings.
        return Quota({})


def quota_report(limits, account, *, hermes=False):
    """Normalize numeric windows and the optional account used for this check."""
    readings = {}
    for key in ("primary", "secondary"):
        window = limits.get(key + "_window" if hermes else key)
        if not isinstance(window, dict):
            continue
        used = window.get("used_percent" if hermes else "usedPercent")
        if type(used) not in (int, float) or not 0 <= used <= 100:
            continue
        readings[key] = {"remaining": 100 - used}
        minutes = window.get("limit_window_seconds" if hermes else "windowDurationMins")
        if hermes:
            minutes = minutes // 60 if type(minutes) is int and minutes % 60 == 0 else None
        if type(minutes) is int and minutes > 0:
            readings[key]["minutes"] = minutes
        reset = window.get("reset_at" if hermes else "resetsAt")
        if type(reset) is int and reset > 0:
            readings[key]["resets_at"] = reset
    return Quota(readings, account.strip() if isinstance(account, str) else None)


def execute(store, run, workspace, log, check, timeout, metrics):
    cwd, env, directories = workspace
    prior = saved_thread(store, run)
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
        config = run["config"]
        bound = client.thread(cwd, config["model"], prior)
        _worker_access(bound)
        access = dict(model=bound["model"], models=_models(client, bound))
        model, effort = harness.selection(config, access)
        if model != bound["model"]:
            raise Error("Codex selected a different model. Check this Worker’s model in Workflow → Team.")
        config.update(effort=effort or "none", effort_control=effort is not None)
        thread = bound["thread"]["id"]
        runs.identify(store, run, bound["model"], thread=thread)
        prompt = worker_prompt(store, run, directories, log)
        check()
        result = client.rpc(
            "turn/start",
            {
                "threadId": thread,
                "model": bound["model"],
                **({"effort": effort} if effort is not None else {}),
                "cwd": str(cwd),
                **TURN_ACCESS,
                "input": [{"type": "text", "text": prompt}],
            },
        )
        turn = result["turn"]["id"]
        runs.identify(store, run, bound["model"], turn=turn)
        try:
            return client.answer(thread, turn, time.monotonic() + timeout, metrics)
        except Rejected:
            # A second write to an exiting server could mask its decision.
            raise
        except (Error, KeyboardInterrupt):
            client.send(
                {"id": 9999, "method": "turn/interrupt", "params": {"threadId": thread, "turnId": turn}}
            )
            raise
    finally:
        client.selector.close()
        shutdown(process)


def resume_arguments(cwd, config, thread):
    # Use the terminal's own process. A shared daemon may have unrelated credentials.
    args = [
        "codex",
        "resume",
        "--no-daemon",
        # Keep the terminal's gh launcher ahead of login profile PATH changes.
        "-c",
        "allow_login_shell=false",
        "-C",
        str(cwd),
        "--sandbox",
        THREAD_ACCESS["sandbox"],
        "--ask-for-approval",
        THREAD_ACCESS["approvalPolicy"],
    ]
    if model := config.get("model"):
        args += ["--model", model]
    if config.get("effort_control", True) and (effort := config.get("effort")):
        args += ["-c", "model_reasoning_effort=" + json.dumps(effort)]
    args.append(thread)
    return args
