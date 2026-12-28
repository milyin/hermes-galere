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

from . import harness, host, runs, usage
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


def environment(env):
    # The native terminal asks about the workspace unless this process trusts it.
    # Node can write its compile cache to the card's .tmp after the Reviewer has finished cleanup.
    return {
        **env,
        "COPILOT_ALLOW_ALL": "true",
        "COPILOT_DISABLE_LOGIN_SHELL_ENV": "1",
        "NODE_DISABLE_COMPILE_CACHE": "1",
    }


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


def _counts(record):
    return usage.report(
        total=record.get("totalTokens"),
        input=record.get("inputTokens"),
        output=record.get("outputTokens"),
        cached=record.get("cacheReadTokens"),
    )


def _answer(events, store, run, log, thread, prior, metrics):
    started = False
    completed = False
    text = ""
    seen = set()
    records = {}
    record_count = 0
    turns = set()
    unmeasured = set()
    turn_id = None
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
            turn_id = str(data.get("turnId", turn))
            if turn_id not in turns:
                turns.add(turn_id)
                unmeasured.add(turn_id)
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
            # Message counts are a fallback when no per-call reports arrive.
            if started and usage.valid(data.get("outputTokens")):
                unmeasured.discard(str(data.get("turnId", turn_id)))
                if "output" not in records:
                    metrics["output"] = metrics.get("output", 0) + data["outputTokens"]
                    if "tokens" not in metrics:
                        metrics["token_status"] = "partial"
            text = data.get("content") or ""
            if not started or not isinstance(text, str):
                raise Error("Copilot returned an unreadable message. Check the Worker log.")
            if text:
                log.write("assistant", text)
            if data.get("toolRequests"):
                text = ""
        elif kind == "session.usage_record" and started:
            # result.usage spans the session. These records cover individual calls.
            event_id = event.get("id")
            if isinstance(event_id, str):
                if event_id in seen:
                    continue
                seen.add(event_id)
            record_count += 1
            record = data.get("usage")
            if isinstance(record, dict) and usage.valid(record.get("totalTokens")):
                metrics["_explicit_total"] = True
            usage.merge(records, _counts(record) if isinstance(record, dict) else usage.report())
            metrics.update(records)
            if "output" in metrics and metrics["token_status"] == "missing":
                metrics["token_status"] = "partial"
        elif kind == "session.error":
            failed = True
            log.write("error", str(data.get("message") or "Copilot error")[:1000])
        elif kind == "result":
            completed = started and event.get("sessionId") == thread and event.get("exitCode") == 0
            if not completed:
                failed = True
        # Some CLI versions only expose outputTokens on assistant messages.
        # A session sum cannot establish that every tool round was measured.
        if len(turns) > 1 or record_count > 1:
            metrics["_gap"] = (record_count > 1 and records.get("token_status") != "complete") or (
                len(turns) > record_count and bool(unmeasured)
            )
    if not completed or failed:
        raise Error("Copilot did not complete this turn. Check the Worker log, sign-in and model access.")
    return text


_COUNTERS = ("input", "output", "cached", "tokens")


def _difference(current, previous):
    """Only subtract fields present in both cumulative snapshots."""
    delta = {key: current[key] - previous[key] for key in _COUNTERS if key in current and key in previous}
    if any(value < 0 for value in delta.values()):
        return None
    return usage.report(
        input=delta.get("input"),
        output=delta.get("output"),
        cached=delta.get("cached"),
        total=delta.get("tokens"),
    )


def _reconcile_usage(stream, main, explicit):
    """Match the stream against the primary model alone. None means a stale snapshot."""
    if (
        explicit
        and stream["token_status"] == "complete"
        and "input" in main
        and "output" in main
        and main.get("tokens") == main["input"] + main["output"]
        and all(key not in stream or main[key] == stream[key] for key in ("input", "output"))
        and (main["tokens"] or not stream["tokens"])
    ):
        main = dict(main, tokens=stream["tokens"])

    if any(main[key] < stream.get(key, 0) for key in _COUNTERS if key in main) or (
        main.get("tokens") == 0 and not explicit and any(stream.get(key) for key in ("input", "output"))
    ):
        return None

    # Take a complete call in preference to an incomplete snapshot. Never
    # pair two partial components to synthesize a total.
    if "tokens" not in main:
        result = {**main, **stream}
        if "tokens" not in result and any(key in result for key in _COUNTERS):
            result["token_status"] = "partial"
        return result
    result = {**stream, **main}
    if main["tokens"] == 0 and stream.get("token_status") != "complete":
        result["token_status"] = "partial" if stream.get("token_status") == "partial" else "unknown"
    return result


def _usage(store, run, path, metrics):
    """Report one invocation, even after a resume. Never charge earlier or direct terminal turns."""
    explicit = metrics.pop("_explicit_total", False)
    gap = metrics.pop("_gap", False)
    if gap and "tokens" in metrics:
        metrics["token_status"] = "partial"
    # The CLI's --usage-output-file contains the whole session, including
    # subagents. The same numbers appear under agentMetrics, so sum only once.
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
            return
        report = json.loads(path.read_bytes())
        current = {"start": report["sessionStartTime"], "requests": report["totalUserRequests"]}
        if (
            not isinstance(current["start"], str)
            or not 0 < len(current["start"]) <= 64
            or not usage.valid(current["requests"])
            or not current["requests"]
        ):
            return
        models = {}
        for name, entry in report["modelMetrics"].items():
            counts = entry.get("usage") if isinstance(entry, dict) else None
            models[name] = _counts(counts) if isinstance(counts, dict) else usage.report()
        if not models:
            return
        current["models"] = models
    except (OSError, KeyError, ValueError, TypeError, AttributeError, RecursionError):
        return  # Accounting trouble must not cause another publication.
    previous = run["metrics"].get("copilot_usage", {})
    if not previous:
        with store.transaction(read=True) as tx:
            last = tx.one(
                """SELECT metrics FROM runs WHERE session=? AND handled=1
                   AND json_type(metrics,'$.copilot_usage')='object' ORDER BY rowid DESC LIMIT 1""",
                run["session"],
            )
        previous = last["metrics"]["copilot_usage"] if last else {}
    stream = metrics.copy()
    metrics["copilot_usage"] = current
    if current["start"] != previous.get("start"):
        previous = {}
    if current["requests"] != previous.get("requests", 0) + 1:
        return

    # Compare each model against its own raw counters. An incomplete helper
    # must neither suppress the primary delta nor become a zero baseline.
    primary = run.get("config", {}).get("model")
    if len(models) == 1:
        primary = next(iter(models))
    combined = {}
    for name, counts in models.items():
        delta = counts
        if previous:
            baseline = previous.get("models", {}).get(name, {})
            if "models" not in previous and len(models) == 1:
                # Earlier versions saved only session-wide counters.
                baseline = previous
            delta = _difference(counts, baseline)
        if delta is not None and name == primary:
            delta = _reconcile_usage(stream, delta, explicit)
        if delta is None:
            # A stale file cannot seed the next correction. Other models
            # still have independently verifiable differences.
            models[name] = {}
            delta = stream if name == primary else usage.report()
        usage.merge(combined, delta)
    if gap and "tokens" in combined:
        combined["token_status"] = "partial"
    # An unchanged counter alongside an unusable baseline is no evidence
    # of a measured zero. Preserve a direct zero even on a partial turn.
    if combined.get("tokens") == 0 and combined["token_status"] == "partial" and "tokens" not in stream:
        combined.pop("tokens")
    metrics.update(combined)


def execute(store, run, workspace, log, check, timeout, metrics):
    cwd, env, directories = workspace
    prior = harness.saved_thread(store, run)
    try:
        thread = str(UUID(prior)) if prior else str(uuid4())
    except (ValueError, TypeError, AttributeError):
        raise Error("Invalid Copilot session ID. Check the saved Worker session before retrying.") from None
    config = run["config"]
    access = check_access(store, check)
    model, effort = harness.selection(config, access)
    config.update(effort=effort or "none", effort_control=effort is not None)
    runs.identify(store, run, model)
    text = harness.prompt(store, run, directories, log)
    check()
    # Send the prompt through stdin so neither process listings nor argv
    # limits expose or truncate project instructions and operator messages.
    with (
        tempfile.TemporaryFile() as prompt,
        tempfile.TemporaryFile() as errors,
    ):
        prompt.write(text.encode())
        prompt.seek(0)
        path = Path(env["GH_CONFIG_DIR"]) / f"usage-{uuid4()}.json"
        args = [*arguments(config, thread), "--usage-output-file", str(path)]
        try:
            with _process(args, cwd, environment(env), stdin=prompt, stderr=errors) as process:
                reply = _answer(
                    _events(process, check, time.monotonic() + timeout),
                    store,
                    run,
                    log,
                    thread,
                    prior,
                    metrics,
                )
                if process.wait(timeout=5):
                    raise Error("Copilot exited unexpectedly. Check the Worker log.")
                return reply
        except Error:
            errors.seek(0)
            if detail := errors.read(2000).decode(errors="replace").strip():
                log.write("error", detail)
            raise
        finally:
            _usage(store, run, path, metrics)
