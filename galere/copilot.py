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


def _counters(record):
    # Store only raw counters. An explicit cumulative total and a sum derived
    # from components are not comparable across consecutive snapshots.
    if not isinstance(record, dict):
        return {}
    fields = {
        "total": "totalTokens",
        "input": "inputTokens",
        "output": "outputTokens",
        "cached": "cacheReadTokens",
    }
    return {key: record[field] for key, field in fields.items() if usage.valid(record.get(field))}


class _Calls:
    """Match records and assistant output within one native turn ID."""

    def __init__(self):
        self.turn = None
        self.records = {}
        self.outputs = {}
        self.seen = set()
        self.explicit = False

    def start(self, turn):
        self.turn = str(turn)
        self.records.setdefault(self.turn, [])

    def message(self, data):
        if usage.valid(data.get("outputTokens")):
            turn = str(data.get("turnId", self.turn))
            self.records.setdefault(turn, [])
            self.outputs[turn] = data["outputTokens"]

    def record(self, event):
        event_id = event.get("id")
        if isinstance(event_id, str):
            if event_id in self.seen:
                return
            self.seen.add(event_id)
        data = event.get("data", {})
        counts = _counters(data.get("usage"))
        self.explicit |= "total" in counts
        turn = str(data.get("turnId", self.turn))
        self.records.setdefault(turn, []).append(usage.report(**counts))

    def summary(self):
        result = {}
        for turn, records in self.records.items():
            call = {}
            for record in records:
                usage.merge(call, record)
            if turn in self.outputs:
                call.setdefault("output", self.outputs[turn])
                if "tokens" not in call:
                    call["token_status"] = "partial"
            usage.merge(result, call)
        return result

    @property
    def count(self):
        return sum(max(1, len(records)) for records in self.records.values())

    def multiple(self, stream, components, report, requests):
        """Keep individual totals when the file only repeats component sums."""
        result = {**stream, **components}
        if not any(key in result for key in _COUNTERS):
            return usage.report()
        if requests > self.count or not any(self.records.values()):
            result["token_status"] = "partial"

        # For exactly two calls, a positive last input strictly below the
        # sum proves that both reported input. Otherwise it may be stale.
        last = report.get("lastCallInputTokens")
        if not (
            requests == len(self.records) == 2
            and len(report["modelMetrics"]) == 1
            and self.turn == next(reversed(self.records))
            and usage.valid(last)
            and 0 < last < components.get("input", 0)
            and components.get("output") == stream.get("output")
        ):
            return result

        # A matching record can supply a total for either call. Fill only
        # the remaining gaps, without adding the stream a second time.
        measured = {}
        for (turn, records), value in zip(self.records.items(), (components["input"] - last, last)):
            record = records[0] if records else {}
            output = record.get("output", self.outputs.get(turn))
            if record.get("input", value) != value or self.outputs.get(turn, output) != output:
                return result
            if turn == self.turn and report.get("lastCallOutputTokens") != (output or 0):
                return result
            usage.merge(measured, usage.report(total=record.get("tokens"), input=value, output=output))
        return {**result, **measured}


def _answer(events, store, run, log, thread, prior, calls):
    started = False
    completed = False
    text = ""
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
            calls.start(data.get("turnId", turn))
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
            if started:
                calls.message(data)
            text = data.get("content") or ""
            if not started or not isinstance(text, str):
                raise Error("Copilot returned an unreadable message. Check the Worker log.")
            if text:
                log.write("assistant", text)
            if data.get("toolRequests"):
                text = ""
        elif kind == "session.usage_record" and started:
            # result.usage spans the session. These records cover individual calls.
            calls.record(event)
        elif kind == "session.error":
            failed = True
            log.write("error", str(data.get("message") or "Copilot error")[:1000])
        elif kind == "result":
            completed = started and event.get("sessionId") == thread and event.get("exitCode") == 0
            if not completed:
                failed = True
    if not completed or failed:
        raise Error("Copilot did not complete this turn. Check the Worker log, sign-in and model access.")
    return text


_COUNTERS = ("input", "output", "cached", "tokens")


def _model_delta(current, previous, stream, fresh_input_zero):
    """Subtract comparable raw counters and discard unsupported zero components."""
    if previous is None:
        delta = current.copy()
    else:
        delta = {key: value - previous[key] for key, value in current.items() if key in previous}
    if any(value < 0 for value in delta.values()):
        return None

    # The CLI initializes both counters to zero and leaves an omitted
    # component unchanged. Keep a wholly unchanged aggregate ambiguous,
    # but never turn one positive component into a whole-call total.
    for key, other in (("input", "output"), ("output", "input")):
        if delta.get(key) == 0 and delta.get(other):
            if stream.get(key):
                return None  # The snapshot contradicts a measured component.
            if stream.get(key) != 0 and not (key == "input" and fresh_input_zero):
                del delta[key]
    return delta


def _reconcile_usage(stream, counters, calls, report, requests):
    """Match the stream against the primary model alone. None means a stale snapshot."""
    # A single call must agree on shared components. Across multiple
    # calls, streamed records may cover only part of the file's counts.
    for key in ("input", "output", "cached"):
        if key in counters and key in stream:
            if counters[key] < stream[key] or (requests == 1 and counters[key] != stream[key]):
                return None

    # Only compare like counters. A supplied total can be smaller than
    # input + output, including zero, even when both components agree.
    if "total" in counters and not calls.explicit:
        return {**stream, **usage.report(**counters)}
    if requests > 1 and "total" not in counters:
        return calls.multiple(stream, counters, report, requests)

    main = usage.report(**counters)
    explicit = calls.explicit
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

    if ("tokens" in main and main["tokens"] < stream.get("tokens", 0)) or (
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


def _snapshot(path):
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
        model_requests = {}
        for name, entry in report["modelMetrics"].items():
            entry = entry if isinstance(entry, dict) else {}
            models[name] = _counters(entry.get("usage"))
            requests = entry.get("requests")
            if isinstance(requests, dict) and usage.valid(requests.get("count")):
                model_requests[name] = requests["count"]
        current["model_requests"] = model_requests
        if not models:
            return
        current["models"] = models
        if usage.valid(report.get("lastCallInputTokens")):
            current["last_input"] = report["lastCallInputTokens"]
    except (OSError, KeyError, ValueError, TypeError, AttributeError, RecursionError):
        return  # Accounting trouble must not cause another publication.
    return report, current


def _usage(store, run, path, metrics, calls=None):
    """Report one invocation, even after a resume. Never charge earlier or direct terminal turns."""
    calls = calls or _Calls()
    stream = calls.summary()
    metrics.update(stream)
    snapshot = _snapshot(path)
    if not snapshot:
        return
    report, current = snapshot
    models = current["models"]
    previous = run["metrics"].get("copilot_usage", {})
    if not previous:
        with store.transaction(read=True) as tx:
            last = tx.one(
                """SELECT metrics FROM runs WHERE session=? AND handled=1
                   AND json_type(metrics,'$.copilot_usage')='object' ORDER BY rowid DESC LIMIT 1""",
                run["session"],
            )
        previous = last["metrics"]["copilot_usage"] if last else {}
    metrics["copilot_usage"] = current
    if current["start"] != previous.get("start"):
        previous = {}
    primary = run.get("config", {}).get("model")
    if len(models) == 1:
        primary = next(iter(models))
    previous_models = previous.get("models", {})
    if current["requests"] != previous.get("requests", 0) + 1:
        # Even with matching output, lastCallInputTokens may belong to a
        # direct chat. Keep only the stream and seed the next comparison.
        return

    # Missing input preserves the last value. A change to zero on a
    # consecutive, single-call request distinguishes an explicit zero.
    # Last output, in contrast, resets to zero even when omitted.
    fresh_input_zero = (
        len(models) == 1
        and len(calls.records) == 1
        and previous.get("last_input", 0) > 0
        and current.get("last_input") == 0
        and stream.get("output", 0) > 0
        and report.get("lastCallOutputTokens") == stream["output"]
    )

    # Compare each model against its own raw counters. An incomplete helper
    # must neither suppress the primary delta nor become a zero baseline.
    complete_baseline = bool(previous_models) and all(
        "total" in m or ("input" in m and "output" in m) for m in previous_models.values()
    )
    combined = {}
    measured_zero = False
    for name, counts in models.items():
        # A first request for a new model is distinct from an older entry
        # with unusable counters. Never assume that entry started at zero.
        count = current["model_requests"].get(name)
        new_model = complete_baseline and count == 1 and name not in previous_models
        baseline = None
        if previous and not new_model:
            baseline = previous_models.get(name, {})
            if "models" not in previous and len(models) == 1:
                # Earlier versions saved only session-wide counters.
                baseline = previous
        prior_count = previous.get("model_requests", {}).get(name) if baseline is not None else 0
        requests = count - prior_count if count is not None and prior_count is not None else None
        primary_model = name == primary
        counters = _model_delta(counts, baseline, stream if primary_model else {}, fresh_input_zero)
        if counters is None or (requests is not None and requests < 0):
            delta = None
        elif primary_model:
            delta = _reconcile_usage(stream, counters, calls, report, max(calls.count, requests or 0))
        elif requests == 0:
            # An idle helper contributes neither tokens nor a missing call.
            if not any(counters.values()):
                continue
            delta = None  # Changed counters conflict with an idle model.
        else:
            delta = usage.report(**counters, ambiguous_zero="total" not in counters)
            if requests and requests > 1 and "total" not in counters and "tokens" in delta:
                # The helper file lacks per-call output evidence.
                delta.pop("tokens")
                delta["token_status"] = "partial"
        if delta is None:
            # A stale file cannot seed the next correction. Other models
            # still have independently verifiable differences.
            models[name] = {}
            delta = stream if name == primary else usage.report()
        if delta.get("tokens") == 0 and delta.get("token_status") == "complete":
            measured_zero = True
        usage.merge(combined, delta)
    # An unchanged counter alongside an unusable baseline is no evidence
    # of a measured zero. Preserve a direct zero even on a partial turn.
    if (
        combined.get("tokens") == 0
        and combined["token_status"] == "partial"
        and not measured_zero
        and "tokens" not in stream
    ):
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
        calls = _Calls()
        try:
            with _process(args, cwd, environment(env), stdin=prompt, stderr=errors) as process:
                reply = _answer(
                    _events(process, check, time.monotonic() + timeout),
                    store,
                    run,
                    log,
                    thread,
                    prior,
                    calls,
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
            _usage(store, run, path, metrics, calls)
