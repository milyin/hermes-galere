"""GitHub Copilot CLI. Probe the local SDK endpoint and run native JSONL sessions."""

from __future__ import annotations

import json
import os
import selectors
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID, uuid4

from . import harness, host, runs
from .store import Error, encode

# Copilot's bundled GitHub servers authenticate as the Copilot subscriber. The
# Worker uses ordinary gh and Git under its assigned App, just as in Codex.
BASE = ["copilot", "--allow-all", "--disable-builtin-mcps", "--sync-session=off", "--no-auto-update"]
PROBE_ERROR = "Copilot could not report its settings. Update GitHub Copilot CLI and check its configuration."
LOGIN = "Run copilot login as the system user that runs Hermes, then check again."
TIMEOUT = "Copilot took too long to respond. Check its configuration and try again."
MAX_MESSAGE = 32_000_000


@contextmanager
def _process(args, cwd, env, *, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL):
    try:
        process = subprocess.Popen(args, cwd=cwd, env=env, stdin=stdin, stdout=subprocess.PIPE, stderr=stderr)
    except OSError as exc:
        raise Error(
            "Hermes cannot start GitHub Copilot CLI. Check its installation and permissions."
        ) from exc
    try:
        yield process
    finally:
        harness.shutdown(process)
        process.stdout.close()


def _chunks(process, check, deadline):
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        while True:
            check()
            if time.monotonic() >= deadline:
                raise Error(TIMEOUT)
            if selector.select(timeout=0.5):
                data = os.read(process.stdout.fileno(), 65536)
                if not data:
                    return
                yield data


def _catalog(process, check):
    """The CLI's SDK speaks Content-Length framed JSON-RPC on private stdio."""
    chunks = _chunks(process, check, time.monotonic() + 15)
    pending = bytearray()

    def read_more():
        data = next(chunks, None)
        if not data or len(pending) > MAX_MESSAGE:
            raise Error(PROBE_ERROR)
        pending.extend(data)

    def rpc(seq, method):
        body = encode(dict(jsonrpc="2.0", id=seq, method=method, params={})).encode()
        process.stdin.write(f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
        process.stdin.flush()
        while True:
            while b"\r\n\r\n" not in pending:
                read_more()
            header, _, _ = pending.partition(b"\r\n\r\n")
            del pending[: len(header) + 4]
            length = next(
                (
                    int(line.split(b":", 1)[1])
                    for line in header.splitlines()
                    if line.lower().startswith(b"content-length:")
                ),
                0,
            )
            if not 0 < length <= MAX_MESSAGE:
                raise Error(PROBE_ERROR)
            while len(pending) < length:
                read_more()
            reply = json.loads(pending[:length])
            del pending[:length]
            if reply.get("id") != seq:
                continue
            result = reply.get("result")
            if not isinstance(result, dict):
                raise Error(PROBE_ERROR)
            return result

    try:
        if rpc(1, "auth.getStatus").get("isAuthenticated") is not True:
            raise Error(LOGIN)
        settings = rpc(2, "user.settings.get").get("settings", {})
        if settings.get("sandbox.enabled", {}).get("value") is True or (
            (settings.get("sandbox", {}).get("value") or {}).get("enabled") is True
        ):
            raise Error(
                "Copilot has command sandboxing enabled. Check the gateway account’s Copilot settings."
            )
        saved = settings.get("model", {}).get("value")
        models = {}
        for item in rpc(3, "models.list")["models"]:
            name = item["id"]
            levels = item.get("supportedReasoningEfforts") or []
            if not isinstance(levels, list) or not all(isinstance(level, str) for level in levels):
                raise Error(PROBE_ERROR)
            if isinstance(name, str) and name:
                models[name] = levels
        if not models:
            raise Error("No models are available. Check the gateway account’s Copilot subscription.")
        # Pass an explicit model so the attribution can be prepared before
        # publishing. Avoid a virtual router as the implicit fallback.
        first = next((name for name in models if name not in ("auto", "fusion")), next(iter(models)))
        model = saved if saved in models else first
        return dict(model=model, models=models, access="allow-all", approval="never")
    except Error:
        raise
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        raise Error(PROBE_ERROR) from None
    finally:
        chunks.close()


def check_access(store, check=lambda: None):
    """Check the account and model catalog without submitting a prompt or saving a session."""
    env = host.environment(host.home(store), worker=True)
    with tempfile.TemporaryDirectory(dir=store.root) as cwd:
        env.update(GH_CONFIG_DIR=cwd, COPILOT_DISABLE_LOGIN_SHELL_ENV="1")
        with _process([*BASE, "--headless", "--stdio"], cwd, env) as process:
            return _catalog(process, check)


def selection(config, access):
    model = config["model"] or access["model"]
    if model not in access["models"]:
        raise Error(
            f"Copilot model {model} is unavailable. Check this Worker’s model in Workflow → Team "
            "or clear the field for the gateway default."
        )
    efforts = access["models"][model]
    if efforts and config["effort"] not in efforts:
        raise Error(
            f"Copilot model {model} supports these reasoning levels – {', '.join(efforts)}. "
            "Choose a supported level in Workflow → Team."
        )
    # Models with no effort control cannot take --reasoning-effort. Report
    # that fact in the attribution rather than claiming the configured level.
    return model, config["effort"] if efforts else "none"


@contextmanager
def credentials(env, directories):
    """Keep App auth available to real Git and gh without overriding Copilot login."""
    # GH_TOKEN and GITHUB_TOKEN take precedence over a stored Copilot login.
    # A private per-process GH_CONFIG_DIR lets gh use its native default host
    # credentials instead. Never put it in a checkout, session or project Git.
    auth = dict(env)
    token = auth.pop("GH_TOKEN")
    auth.pop("GITHUB_TOKEN", None)
    auth.pop("COPILOT_GITHUB_TOKEN", None)
    # --allow-all covers tools, paths and URLs. The native terminal also
    # asks about the workspace itself unless this process trusts it.
    auth["COPILOT_ALLOW_ALL"] = "true"
    auth["COPILOT_DISABLE_LOGIN_SHELL_ENV"] = "1"
    with tempfile.TemporaryDirectory(prefix="galere-gh-") as home:
        auth["GH_CONFIG_DIR"] = home
        actor = directories[0]["actor"]
        path = Path(home) / "hosts.yml"
        with path.open("x", encoding="utf-8") as file:
            path.chmod(0o600)
            file.write(
                f"github.com:\n    user: {json.dumps(actor)}\n    oauth_token: {json.dumps(token)}\n"
                "    git_protocol: https\n"
            )
        # All other repository credentials retain their usual GH_TOKEN_N
        # names. No special command or wrapper is needed for the default App.
        yield auth


def arguments(config, thread, *, interactive=False):
    args = list(BASE)
    if config["model"]:
        args += ["--model", config["model"]]
    if config.get("effort_control", config["effort"] != "none"):
        args += ["--reasoning-effort", config["effort"]]
    if interactive:
        return [*args, "--resume=" + thread]
    # The explicit UUID reopens the exact local session and also handles
    # expiry of native history. Never use --continue or match by folder.
    return [
        *args,
        "--no-ask-user",
        "--output-format",
        "json",
        "--no-color",
        "--stream",
        "on",
        "--session-id=" + thread,
    ]


def _events(process, check, deadline):
    pending = bytearray()
    for chunk in _chunks(process, check, deadline):
        pending.extend(chunk)
        if len(pending) > MAX_MESSAGE:
            raise Error("Oversized Copilot response")
        while b"\n" in pending:
            line, _, pending = pending.partition(b"\n")
            if line.strip():
                yield _event(line)
    if pending.strip():
        yield _event(pending)


def _event(line):
    try:
        event = json.loads(line)
    except ValueError:
        event = None
    if (
        not isinstance(event, dict)
        or not isinstance(event.get("type"), str)
        or not isinstance(event.get("data", {}), dict)
    ):
        raise Error("Copilot returned an unreadable event. Check GitHub Copilot CLI and retry.")
    return event


def _answer(events, store, run, log, thread, prior):
    started = False
    completed = False
    text = ""
    output = 0
    metrics = {}
    failed = False
    model = run["config"]["model"]
    for event in events:
        kind = event.get("type")
        data = event.get("data", {})
        if event.get("agentId") or event.get("parentToolCallId") or data.get("parentToolCallId"):
            continue
        if kind in {"session.start", "session.resume"}:
            if started or data.get("sessionId", thread) != thread:
                raise Error("Copilot opened a different session. Check the Worker log.")
            if data.get("alreadyInUse"):
                raise harness.Interrupted("The previous Copilot session is still active")
            if prior and kind == "session.start":
                log.write("system", "Harness history is unavailable. Starting a fresh session.")
            started = True
            runs.identify(store, run, model, thread=thread)
        elif kind == "assistant.turn_start":
            text = ""
            # turnId restarts at "0" on each resume. interactionId identifies
            # this request across all tool calls, including a resumed session.
            turn = data.get("interactionId") or data.get("turnId")
            if not started or turn is None:
                raise Error("Copilot did not identify this turn. Check the Worker log.")
            runs.identify(store, run, model, turn=str(turn))
        elif kind == "tool.execution_start":
            name = data.get("toolName", "")
            args = data.get("arguments") or {}
            if name in {"bash", "shell", "powershell"} and isinstance(args, dict):
                log.write("command", str(args.get("command", name))[:4000])
            elif name in {"edit", "create", "write", "apply_patch"} and isinstance(args, dict):
                log.write("files", args.get("path", name))
            else:
                log.write("progress", f"Copilot tool · {name}")
        elif kind == "tool.execution_complete":
            log.write("exit", "completed" if data.get("success") else "failed")
        elif kind == "assistant.message":
            # Never log raw events, tool results, reasoning, or streamed deltas.
            if isinstance(data.get("outputTokens"), int):
                output += data["outputTokens"]
            text = data.get("content") or ""
            if not started or not isinstance(text, str):
                raise Error("Copilot returned an unreadable message. Check the Worker log.")
            if text:
                log.write("assistant", text)
            if data.get("toolRequests"):
                text = ""
        elif kind == "session.usage_record":
            usage = data.get("usage")
            if not isinstance(usage, dict):
                continue
            for key, field in (
                ("input", "inputTokens"),
                ("output", "outputTokens"),
                ("cached", "cacheReadTokens"),
            ):
                value = usage.get(field)
                metrics[key] = metrics.get(key, 0) + (value if type(value) is int else 0)
            metrics["tokens"] = metrics["input"] + metrics["output"]
        elif kind == "session.error":
            failed = True
            log.write("error", str(data.get("message") or "Copilot error")[:1000])
        elif kind == "result":
            completed = started and event.get("sessionId") == thread and event.get("exitCode") == 0
            if not completed:
                failed = True
    if not completed or failed:
        raise Error("Copilot did not complete this turn. Check the Worker log, sign-in and model access.")
    # 'result.usage' is cumulative across resumes. Count per-call observations only.
    if output:
        metrics.setdefault("output", output)
    return text, metrics


def _usage(store, run, path, metrics):
    """Report one invocation, even after a resume. Never charge earlier or direct terminal turns."""
    # The CLI's --usage-output-file contains the whole session, including
    # subagents. The same numbers appear under agentMetrics, so sum only once.
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
            return
        report = json.loads(path.read_bytes())
        current = {"start": report["sessionStartTime"], "requests": report["totalUserRequests"]}
        for name, key in (
            ("input", "inputTokens"),
            ("output", "outputTokens"),
            ("cached", "cacheReadTokens"),
        ):
            current[name] = sum(m["usage"].get(key, 0) for m in report["modelMetrics"].values())
        if (
            not isinstance(current["start"], str)
            or len(current["start"]) > 64
            or any(
                type(current[k]) is not int or current[k] < 0
                for k in ("requests", "input", "output", "cached")
            )
        ):
            return
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        return  # Accounting trouble must not cause another publication.
    previous = run.get("_copilot_usage", {})
    if not previous and current["requests"] > 1:
        with store.transaction(read=True) as tx:
            last = tx.one(
                """SELECT metrics FROM runs WHERE session=? AND handled=1
                   AND json_type(metrics,'$.copilot_usage')='object' ORDER BY rowid DESC LIMIT 1""",
                run["session"],
            )
        previous = last["metrics"]["copilot_usage"] if last else {}
    run["_copilot_usage"] = metrics["copilot_usage"] = current
    if current["start"] != previous.get("start"):
        previous = {}
    if current["requests"] != previous.get("requests", 0) + 1:
        return
    delta = {key: current[key] - previous.get(key, 0) for key in ("input", "output", "cached")}
    if min(delta.values()) >= 0:
        metrics.update(delta, tokens=delta["input"] + delta["output"])


def execute(store, run, workspace, log, check, timeout):
    cwd, env, directories = workspace
    prior = harness.saved_thread(store, run)
    try:
        thread = str(UUID(prior)) if prior else str(uuid4())
    except (ValueError, TypeError, AttributeError):
        raise Error("Invalid Copilot session ID. Check the saved Worker session before retrying.") from None
    config = run["config"]
    access = check_access(store, check)
    model, config["effort"] = selection(config, access)
    config["effort_control"] = bool(access["models"][model])
    runs.identify(store, run, model)
    repos = [
        {**repo, "token_variable": "default (use gh and git directly)"}
        if repo["token_variable"] == "GH_TOKEN"
        else repo
        for repo in directories
    ]
    text = harness.prompt(store, run, repos, log)
    check()
    # Send the prompt through stdin so neither process listings nor argv
    # limits expose or truncate project instructions and operator messages.
    with (
        credentials(env, directories) as auth,
        tempfile.TemporaryFile() as prompt,
        tempfile.TemporaryFile() as errors,
    ):
        prompt.write(text.encode())
        prompt.seek(0)
        usage = Path(auth["GH_CONFIG_DIR"]) / "usage.json"
        args = [*arguments(config, thread), "--usage-output-file", str(usage)]
        with _process(args, cwd, auth, stdin=prompt, stderr=errors) as process:
            try:
                reply = _answer(
                    _events(process, check, time.monotonic() + timeout), store, run, log, thread, prior
                )
                if process.wait(timeout=5):
                    raise Error("Copilot exited unexpectedly. Check the Worker log.")
                _usage(store, run, usage, reply[1])
                return reply
            except Error:
                errors.seek(0)
                if detail := errors.read(2000).decode(errors="replace").strip():
                    log.write("error", detail)
                raise
