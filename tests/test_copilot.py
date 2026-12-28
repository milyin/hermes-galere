"""Deterministic Copilot tests. Real CLIs talk only to a disposable local provider."""

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from galere import copilot, harness, logs, runtime, workspace
from galere.config import Project
from galere.store import Error

from .copilot_provider import install, share_package
from .fake import Lab, project
from .local_model import codex_home, endpoint
from .test_codex import repo

ACCESS = dict(
    model="gpt-5.4",
    models={"gpt-5.4": ["low", "medium", "high"], "no-effort": []},
    access="allow-all",
    approval="never",
)


def mixed():
    workers = Project.parse(project())["workers"]
    workers["Reviewer"].update(harness="copilot", model="gpt-5.4", effort="medium")
    return workers


def test_only_copilot_package_is_shared(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    for home in (first, second):
        share_package(home)
    cache = Path(".cache/copilot")
    (first / cache / "pkg" / "binary").touch()
    (first / cache / "state").touch()
    assert (second / cache / "pkg" / "binary").samefile(first / cache / "pkg" / "binary")
    assert not (second / cache / "state").exists()


@pytest.mark.skipif(
    not all(map(shutil.which, ("codex", "copilot", "gh"))), reason="requires both CLIs and gh"
)
@pytest.mark.parametrize(
    "tool,answer,expected",
    [
        ((1, 1), (1, 1), (4, 2, 2, "complete")),
        ((40, 8), (10, 3), (61, 50, 11, "complete")),
        ((40, 8), dict(input_tokens=10), (48, 50, 8, "partial")),
        (dict(input_tokens=10), (40, 8), (48, 50, 8, "partial")),
        # These histories have the same counters and message outputs, but
        # only one call reported input. The CLI does not identify which.
        ((40, 8), dict(output_tokens=3), (None, 40, 11, "partial")),
        (dict(output_tokens=8), (40, 3), (None, 40, 11, "partial")),
        (dict(output_tokens=3), (40, 8), (None, 40, 11, "partial")),
        ((3, 1), None, (None, 3, 1, "partial")),
        (None, (3, 1), (None, 3, 1, "partial")),
        (dict(input_tokens=3), dict(output_tokens=1), (None, 3, 1, "partial")),
        # The CLI also emits 4/0 when only input was supplied.
        ((4, 0), None, (None, 4, None, "partial")),
        (dict(input_tokens=4), None, (None, 4, None, "partial")),
    ],
)
def test_real_mixed_pipeline_and_held_conversation(tmp_path, monkeypatch, tool, answer, expected):
    """Use the production supervisor, real Git, gh and both native session stores."""
    lab = Lab(tmp_path / "store", workers=mixed())
    original = repo(tmp_path / "repo")
    monkeypatch.setattr(workspace, "repository", lambda _: original)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / ".codex"))
    share_package(tmp_path)
    monkeypatch.setenv("COPILOT_HOME", str(tmp_path / ".copilot"))
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    card = lab.create()
    marker = tmp_path / "outside-checkout"
    verify = tmp_path / "check.py"
    verify.write_text("""
import os, socket, subprocess, sys, tempfile
from pathlib import Path
assert Path(tempfile.gettempdir()) == Path.cwd() / '.tmp'
socket.create_connection(('127.0.0.1', int(sys.argv[1])), timeout=3).close()
assert all(k not in os.environ for k in ['GH_TOKEN', 'GITHUB_TOKEN', 'COPILOT_GITHUB_TOKEN'])
for cmd in (['gh','auth','git-credential','get'],['git','credential','fill']):
    r=subprocess.run(cmd,input=b'protocol=https\\nhost=github.com\\n\\n',capture_output=True,check=True)
    assert b'password=fixture-grant' in r.stdout.splitlines()
Path(sys.argv[2]).write_text(os.environ['GH_CONFIG_DIR'])
""")
    apps = SimpleNamespace(grants=lambda *_: {"demo/project": "fixture-grant"})
    lab.engine.apps = apps
    turns = []

    def respond(body):
        if len(calls) == 2:
            cmd = shlex.join([sys.executable, str(verify), str(port), str(marker)])
            return dict(
                type="function_call",
                id="fc_2",
                name="bash",
                status="completed",
                call_id="ct_2",
                arguments=json.dumps(dict(command=cmd, description="Check local test credentials")),
            )
        if turns[-1]["purpose"] == "dialogue":
            return "This was the review."
        status = "ready" if len(calls) == 1 else "accept"
        return json.dumps(dict(status=status, request=turns[-1]["request"]))

    def prepare(store, run, access):
        return workspace.prepare(store, run, access, remote=lambda _: original)

    def invoke():
        r = lab.engine.reserve_next(lab.project)
        turns.append(r)
        runtime.supervise(lab.store, r["id"], apps=apps, prepare=prepare)
        lab.engine.reconcile()
        with lab.store.transaction(read=True) as tx:
            run = tx.run(r["id"])
            session = tx.one("SELECT * FROM sessions WHERE id=?", run["session"])
        events = logs.transcript(lab.store, run)["items"]
        assert not [item for item in events if item["kind"] == "error"], events[-5:]
        assert "fixture-grant" not in repr(events) + repr(calls)
        assert UUID(session["thread"])
        return session, run

    with endpoint(respond, reports=[(1, 1), tool, answer, (1, 1)]) as (port, calls):
        install(tmp_path / "bin", port)
        monkeypatch.setenv("PATH", str(tmp_path / "bin") + os.pathsep + os.environ["PATH"])
        codex_home(tmp_path / ".codex", port)
        dev, first = invoke()
        assert dev["harness"] == "codex" and first["worker"] == "Developer"
        review, second = invoke()
        assert review["harness"] == "copilot" and second["worker"] == "Reviewer"
        assert dev["thread"] != review["thread"]
        assert ", copilot, gpt-5.4, medium" in second["config"]["signature"]
        assert calls[1]["reasoning"]["effort"] == "medium"
        assert (
            tuple(second["metrics"].get(k) for k in ("tokens", "input", "output", "token_status")) == expected
        )
        assert marker.exists() and not Path(marker.read_text()).exists()
        assert lab.board()[card]["phase"] == "approval"
        lab.operator("card.take", card=card)
        lab.operator("say", card=card, session=review["id"], text="Explain this review.")
        held, dialogue = invoke()
        assert dialogue["metrics"]["tokens"] == 2
        assert UUID(dialogue["turn"]) != UUID(second["turn"])
        assert held["thread"] == review["thread"]
        assert "Explain this review." in str(calls[-1]) and second["request"] in str(calls[-1])
        assert first["request"] not in str(calls[-1])
        assert lab.board()[card]["hold"] == "controlled" and lab.board()[card]["phase"] == "approval"
        lab.operator("card.release", card=card)
        assert len(calls) == 4


@pytest.mark.parametrize("signed_in", [False, True])
def test_local_status_never_submits_a_model_turn_or_exposes_credentials(tmp_path, monkeypatch, signed_in):
    lab = Lab(tmp_path / "store")
    install(tmp_path / "bin", 65530, login=signed_in)
    monkeypatch.setenv("PATH", str(tmp_path / "bin") + os.pathsep + os.environ["PATH"])
    for key in ("GH_TOKEN", "GITHUB_TOKEN", "COPILOT_GITHUB_TOKEN", "GALERE_GITHUB_KEYS"):
        monkeypatch.setenv(key, "private-fixture-key")
    if signed_in:
        result = copilot.check_access(lab.store)
        assert result["model"] == "gpt-5.4" and result["approval"] == "never"
        assert result["models"]["gpt-5.4"] == ["low", "medium", "high"]
        assert "private-fixture" not in repr(result)
    else:
        with pytest.raises(Error, match="copilot login") as err:
            copilot.check_access(lab.store)
        assert "private-fixture" not in str(err.value)


@pytest.mark.skipif(not shutil.which("copilot"), reason="requires Copilot CLI")
@pytest.mark.parametrize(
    "direct,second,expected",
    [
        ([], (1, 1), (4, 2, 2, "complete")),
        ([], None, (2, 1, 1, "partial")),
        ([], (0, 0), (2, 1, 1, "partial")),
        ([], dict(output_tokens=3), (2, 1, 4, "partial")),
        ([], (0, 3), (5, 1, 4, "complete")),
        ([], dict(input_tokens=8), (2, 9, 1, "partial")),
        ([], (8, 0), (2, 9, 1, "partial")),
        ([(100, 20)], (8, 3), (48, 40, 11, "partial")),
        ([(100, 20)], None, (48, 40, 8, "partial")),
        ([(100, 20)], dict(output_tokens=3), (48, 40, 11, "partial")),
        # Both histories yield the same CLI counters and message output.
        ([(100, 10), (8, 10)], dict(output_tokens=3), (48, 40, 11, "partial")),
        ([(92, 10), (8, 10)], (8, 3), (48, 40, 11, "partial")),
    ],
)
def test_scheduled_correction_resumes_then_next_job_starts_fresh(
    tmp_path, monkeypatch, direct, second, expected
):
    lab = Lab(
        tmp_path / "store",
        workers=mixed(),
        schedules={"quality": dict(agent="Reviewer", cron="0 12 * * *")},
    )
    original = repo(tmp_path / "repo")
    monkeypatch.setenv("HOME", str(tmp_path))
    share_package(tmp_path)
    monkeypatch.setenv("COPILOT_HOME", str(tmp_path / "copilot-home"))
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    launches = []
    apps = SimpleNamespace(grants=lambda *_: {"demo/project": "fixture-grant"})

    def prepare(store, run, access):
        return workspace.prepare(store, run, access, remote=lambda _: original)

    def launch(run):
        launches.append(run)
        runtime.supervise(lab.store, run["id"], apps=apps, prepare=prepare)

    def respond(body):
        if len(calls) == 1:
            return "invalid-scheduled-reply"
        return json.dumps(dict(status="ready", request=launches[-1]["request"], memory="Check ABI first."))

    process = copilot._process

    def with_direct_chat(args, cwd, env, **options):
        if len(calls) == 1 and "--usage-output-file" in args:
            # Requests outside Galère in the same native session.
            command = args[: args.index("--usage-output-file")]
            for _ in direct:
                subprocess.run(
                    command,
                    cwd=cwd,
                    env=env,
                    input=b"Direct chat",
                    capture_output=True,
                    check=True,
                    timeout=30,
                )
        return process(args, cwd, env, **options)

    monkeypatch.setattr(lab, "start", launch)
    reports = [(40, 8), *direct] if direct else [(1, 1)]
    if direct:
        monkeypatch.setattr(copilot, "_process", with_direct_chat)
    with endpoint(respond, reports=[*reports, second, (1, 1)]) as (port, calls):
        install(tmp_path / "bin", port)
        monkeypatch.setenv("PATH", str(tmp_path / "bin") + os.pathsep + os.environ["PATH"])
        for index in range(2):
            run_id = lab.engine.now(lab.project, "quality")
            lab.engine.reconcile()
            with lab.store.transaction(read=True) as tx:
                result = tx.run(run_id)
                assert result["state"] == "finished", logs.transcript(lab.store, result)["items"][-4:]
                reading = tuple(
                    result["metrics"].get(key) for key in ("tokens", "input", "output", "token_status")
                )
                assert reading == ((2, 1, 1, "complete") if index else expected)
                assert not tx.one("SELECT 1 FROM sessions WHERE id=?", result["session"])
            lab.t += 60
        assert len(calls) == len(reports) + 2 and len(launches) == 2
        assert "invalid-scheduled-reply" in str(calls[-2]["input"])
        assert "Invalid JSON" in str(calls[-2]["input"])
        assert "Check ABI first." in str(calls[-1]["input"])
        assert "invalid-scheduled-reply" not in str(calls[-1]["input"])
        assert launches[0]["request"] not in str(calls[-1]["input"])
        assert len(list((tmp_path / "copilot-home" / "session-state").glob("*/events.jsonl"))) == 2


@pytest.mark.parametrize("line", [b"raw", b"[]", b'{"type": "x", "data": null}', b"{}"])
def test_malformed_stream_does_not_expose_the_event(line):
    with pytest.raises(Error, match="unreadable event"):
        copilot._event(line)


def test_native_turn_requires_a_matching_result_and_ignores_nested_answers(tmp_path, monkeypatch):
    lab = Lab(tmp_path / "store")
    thread = str(uuid4())
    lab.create()
    run = lab.engine.reserve_next(lab.project)
    identities = []
    monkeypatch.setattr(copilot.runs, "identify", lambda *a, **k: identities.append(k))
    log = logs.Log(lab.store, run, ["fixture-secret"])
    events = [
        dict(type="session.resume", data={"selectedModel": "earlier-model"}),
        dict(type="assistant.turn_start", data={"turnId": "0", "interactionId": "actual"}),
        dict(type="assistant.reasoning_delta", data={"delta": "private-thinking"}),
        dict(
            type="tool.execution_start",
            data={"toolName": "bash", "arguments": {"command": "echo fixture-secret"}},
        ),
        dict(type="tool.execution_complete", data={"success": True, "result": "unlogged-tool-results"}),
        dict(type="assistant.message", data={"content": "final-reply", "outputTokens": 12}),
        dict(type="assistant.message", agentId="nested", data={"content": "other-reply"}),
        dict(type="assistant.message", data={"parentToolCallId": "nested", "content": "other-reply"}),
        dict(type="result", exitCode=0, sessionId=thread),
    ]

    def answer(items):
        calls = copilot._Calls()
        return copilot._answer(items, lab.store, run, log, thread, thread, calls), calls.summary()

    text, metrics = answer(events)
    assert text == "final-reply" and metrics == dict(output=12, token_status="partial")
    assert identities == [{"thread": thread}, {"turn": "actual"}]
    recorded = repr(logs.transcript(lab.store, run))
    assert "echo [redacted]" in recorded and "final-reply" in recorded
    assert all(
        term not in recorded
        for term in ("fixture-secret", "private-thinking", "other-reply", "unlogged-tool-results")
    )
    for bad in (
        events[:-1],
        [*events[:-1], dict(events[-1], exitCode=1)],
        [*events[:-1], dict(events[-1], sessionId=str(uuid4()))],
        [*events[:-1], dict(type="session.error", data={"message": "Error"}), events[-1]],
    ):
        with pytest.raises(Error, match="did not complete"):
            answer(bad)
    with pytest.raises(Error, match="different session"):
        answer([dict(type="session.start", data={"sessionId": str(uuid4())})])
    with pytest.raises(harness.Interrupted, match="still active"):
        answer([dict(type="session.resume", data={"alreadyInUse": True})])
    answer([dict(type="session.start", data={"sessionId": thread}), *events[1:]])
    assert "history is unavailable" in repr(logs.transcript(lab.store, run))


def test_reasoning_none_can_be_an_explicit_setting_or_no_control():
    for model, levels in [("none-allowed", ["none", "high"]), ("no-control", [])]:
        access = dict(model=model, models={model: levels})
        cfg = {"harness": "copilot", "model": "", "effort": "none"}
        cfg["model"], effort = harness.selection(cfg, access)
        cfg.update(effort=effort or "none", effort_control=effort is not None)
        assert cfg["model"] == model and cfg["effort"] == "none"
        for interactive in (False, True):
            args = copilot.arguments(cfg, str(uuid4()), interactive=interactive)
            assert ("--reasoning-effort" in args) is bool(levels)
            assert "--model" in args and model in args


def supervised_copilot(tmp_path, monkeypatch, events, models, **snapshot_fields):
    """Run one scripted CLI invocation through the production supervisor and collector."""
    from contextlib import nullcontext

    workers = mixed()
    workers["Developer"].update(harness="copilot", model="gpt-5.4")
    lab = Lab(tmp_path / "store", workers=workers)
    lab.create()
    run = lab.engine.reserve_next(lab.project)
    apps = SimpleNamespace(grants=lambda *_: {"demo/project": "fixture"})

    def process(args, *_args, **kwargs):
        thread = next(arg.split("=")[1] for arg in args if arg.startswith("--session-id="))
        if models is not None:
            path = Path(args[args.index("--usage-output-file") + 1])
            report = dict(
                sessionStartTime="start", totalUserRequests=1, modelMetrics=models, **snapshot_fields
            )
            path.write_text(json.dumps(report))
        return nullcontext(SimpleNamespace(thread=thread, wait=lambda **_: 0))

    monkeypatch.setattr(copilot, "check_access", lambda *_: ACCESS)
    monkeypatch.setattr(copilot, "_process", process)
    monkeypatch.setattr(copilot, "_events", lambda proc, *_: events(proc, run))
    runtime.supervise(
        lab.store, run["id"], apps=apps, prepare=lambda *_: (tmp_path, dict(GH_CONFIG_DIR=str(tmp_path)), [])
    )
    assert lab.engine.collect(run["request"])
    with lab.store.transaction(read=True) as tx:
        return tx.run(run["id"])


@pytest.mark.parametrize(
    "outcome,output_only",
    [
        (case, None)
        for case in (
            "failed",
            "invalid",
            "ready",
            "file",
            "explicit",
            "stale",
            "helper",
            "gap",
            "gap-no-file",
        )
    ]
    + [(case, order) for case in ("failed", "ready") for order in ("first", "last")],
)
def test_supervised_copilot_usage_survives_failure_and_validation(
    tmp_path, monkeypatch, outcome, output_only
):
    counts = dict(inputTokens=40, outputTokens=8)
    failed = outcome in ("failed", "file", "stale", "helper", "gap", "gap-no-file")
    models = None
    if outcome in ("file", "explicit", "stale", "helper", "gap"):
        snapshot = dict(inputTokens=0, outputTokens=0) if outcome == "stale" else counts
        models = {"gpt-5.4": dict(usage=snapshot)}
        if outcome == "helper":
            models["helper"] = dict(usage=dict(totalTokens=2))

    def events(proc, run):
        yield dict(type="session.start", data=dict(sessionId=proc.thread))
        yield dict(type="assistant.turn_start", data=dict(turnId="0"))
        if output_only == "first":
            yield dict(type="assistant.message", data=dict(content="", outputTokens=3))
            yield dict(type="assistant.turn_start", data=dict(turnId="1"))
        if outcome != "file":
            record = dict(counts, totalTokens=51) if outcome in ("explicit", "helper") else counts
            yield dict(type="session.usage_record", data=dict(usage=record), id="call")
            yield dict(type="session.usage_record", data=dict(usage=record), id="call")
        if outcome.startswith("gap"):
            yield dict(type="session.usage_record", data=dict(usage={}), id="other")
        reply = "bad" if outcome == "invalid" else json.dumps(dict(request=run["request"], status="ready"))
        if output_only == "last":
            yield dict(type="assistant.message", data=dict(content="", outputTokens=8))
            yield dict(type="assistant.turn_start", data=dict(turnId="1"))
        yield dict(
            type="assistant.message", data=dict(content=reply, outputTokens=3 if output_only == "last" else 8)
        )
        if failed:
            yield dict(type="session.error", data=dict(message="failed"))
        yield dict(type="result", exitCode=int(failed), sessionId=proc.thread, usage=dict(totalTokens=5000))

    saved = supervised_copilot(tmp_path, monkeypatch, events, models)
    assert saved["state"] == ("finished" if outcome in ("ready", "explicit") else "failed"), saved["message"]
    assert ("validation" in saved["metrics"]) == (outcome == "invalid")
    if failed:
        assert "Copilot did not complete" in saved["message"]
    assert saved["metrics"]["tokens"] == {"explicit": 51, "helper": 53}.get(outcome, 48)
    if output_only:
        assert saved["metrics"]["output"] == 11
    assert saved["metrics"]["token_status"] == (
        "partial" if output_only or outcome.startswith("gap") else "complete"
    )


@pytest.mark.parametrize("with_file", [False, True])
@pytest.mark.parametrize(
    "first,second,total,status",
    [
        (dict(inputTokens=40, outputTokens=8), dict(inputTokens=10), 48, "partial"),
        (dict(inputTokens=40, outputTokens=8), dict(outputTokens=3), 48, "partial"),
        (dict(inputTokens=10), dict(outputTokens=3), None, "partial"),
        (dict(inputTokens=40, outputTokens=8, totalTokens=51), dict(inputTokens=10), 51, "partial"),
        (dict(inputTokens=40, outputTokens=8), dict(inputTokens=10, outputTokens=3), 61, "complete"),
    ],
)
def test_failed_calls_preserve_individual_totals(
    tmp_path, monkeypatch, first, second, total, status, with_file
):
    components = {key: first.get(key, 0) + second.get(key, 0) for key in ("inputTokens", "outputTokens")}
    models = {"gpt-5.4": dict(usage=components)} if with_file else None

    def events(proc, run):
        yield dict(type="session.start", data=dict(sessionId=proc.thread))
        for turn, record in zip(("0", "1"), (first, second)):
            yield dict(type="assistant.turn_start", data=dict(turnId=turn))
            yield dict(type="session.usage_record", data=dict(usage=record), id=turn)
            yield dict(
                type="assistant.message", data=dict(content="reply", outputTokens=record.get("outputTokens"))
            )
        yield dict(type="result", exitCode=1, sessionId=proc.thread)

    saved = supervised_copilot(tmp_path, monkeypatch, events, models)
    assert saved["state"] == "failed" and "Copilot did not complete" in saved["message"]
    metrics = saved["metrics"]
    assert metrics.get("tokens") == total and metrics["token_status"] == status
    assert (metrics["input"], metrics["output"]) == (components["inputTokens"], components["outputTokens"])


@pytest.mark.parametrize(
    "first,second,total,status",
    [
        (None, None, 61, "complete"),
        (dict(inputTokens=40, outputTokens=8), None, 61, "complete"),
        (None, dict(inputTokens=10, outputTokens=3), 61, "complete"),
        (dict(inputTokens=40, outputTokens=8), dict(inputTokens=10, outputTokens=3), 61, "complete"),
        (dict(inputTokens=40, outputTokens=8, totalTokens=51), None, 64, "complete"),
        (
            dict(inputTokens=40, outputTokens=8, totalTokens=51),
            dict(inputTokens=10, outputTokens=3),
            64,
            "complete",
        ),
        (None, dict(totalTokens=0), 48, "complete"),
        (dict(inputTokens=40), dict(outputTokens=3), 61, "complete"),
        (dict(inputTokens=39, outputTokens=8), None, 47, "partial"),
    ],
)
def test_two_calls_with_last_call_evidence(tmp_path, monkeypatch, first, second, total, status):
    models = {"gpt-5.4": dict(requests=dict(count=2), usage=dict(inputTokens=50, outputTokens=11))}

    def events(proc, run):
        yield dict(type="session.start", data=dict(sessionId=proc.thread))
        for turn, record, output in (("0", first, 8), ("1", second, 3)):
            yield dict(type="assistant.turn_start", data=dict(turnId=turn))
            if record is not None:
                yield dict(type="session.usage_record", data=dict(usage=record), id=turn)
            yield dict(type="assistant.message", data=dict(content="reply", outputTokens=output))
        yield dict(type="result", exitCode=1, sessionId=proc.thread)

    saved = supervised_copilot(
        tmp_path, monkeypatch, events, models, lastCallInputTokens=10, lastCallOutputTokens=3
    )
    assert saved["state"] == "failed" and "Copilot did not complete" in saved["message"]
    metrics = saved["metrics"]
    assert (metrics.get("tokens"), metrics["token_status"]) == (total, status)
    assert (metrics["input"], metrics["output"]) == (50, 11)


@pytest.mark.parametrize(
    "main,helper,stream,total,status",
    [(dict(inputTokens=40, outputTokens=8, totalTokens=n), None, True, n, "complete") for n in (0, 45, 51)]
    + [
        (dict(totalTokens=0), None, False, 0, "complete"),
        (dict(inputTokens=0, outputTokens=0), None, False, 0, "unknown"),
        (
            dict(inputTokens=0, outputTokens=0, totalTokens=0),
            dict(inputTokens=40, outputTokens=8),
            False,
            48,
            "complete",
        ),
        (
            dict(inputTokens=40, outputTokens=8),
            dict(inputTokens=0, outputTokens=0, totalTokens=0),
            False,
            48,
            "complete",
        ),
        (dict(inputTokens=0, outputTokens=0), dict(inputTokens=40, outputTokens=8), False, 48, "partial"),
        (dict(inputTokens=39, outputTokens=8, totalTokens=45), None, True, 48, "complete"),
        (dict(inputTokens=41, outputTokens=8, totalTokens=51), None, True, 48, "complete"),
    ],
)
def test_supplied_model_totals(tmp_path, monkeypatch, main, helper, stream, total, status):
    models = {"gpt-5.4": dict(usage=main)}
    if helper is not None:
        models["helper"] = dict(usage=helper)

    def events(proc, run):
        yield dict(type="session.start", data=dict(sessionId=proc.thread))
        yield dict(type="assistant.turn_start", data=dict(turnId="0"))
        if stream:
            yield dict(type="session.usage_record", data=dict(usage=dict(inputTokens=40, outputTokens=8)))
        yield dict(type="assistant.message", data=dict(content="reply"))
        yield dict(type="result", exitCode=1, sessionId=proc.thread)

    saved = supervised_copilot(tmp_path, monkeypatch, events, models)
    assert saved["state"] == "failed" and "Copilot did not complete" in saved["message"]
    metrics = saved["metrics"]
    assert (metrics.get("tokens"), metrics["token_status"]) == (total, status)
    baseline = metrics["copilot_usage"]["models"]["gpt-5.4"]
    if stream and main["inputTokens"] != 40:
        assert baseline == {}
    elif "totalTokens" in main:
        assert baseline["total"] == main["totalTokens"]


def test_session_delta_excludes_direct_chats_and_incomplete_snapshots(tmp_path):
    path = tmp_path / "usage.json"
    lab = Lab(tmp_path / "store")
    run = dict(metrics={}, session="resumed")

    def report(requests, **counts):
        report = dict(
            sessionStartTime="start", totalUserRequests=requests, modelMetrics={"m": dict(usage=counts)}
        )
        path.write_text(json.dumps(report))
        metrics = {}
        copilot._usage(lab.store, run, path, metrics)
        run["metrics"] = metrics
        return metrics

    # An existing single-model session can still use the pre-upgrade baseline.
    run["metrics"] = dict(copilot_usage=dict(start="start", requests=1, input=40, output=8))
    assert report(2, inputTokens=80, outputTokens=16)["tokens"] == 48
    run["metrics"] = {}
    assert report(1, inputTokens=40, outputTokens=8)["tokens"] == 48
    assert "tokens" not in report(1, inputTokens=40, outputTokens=8)
    # Request 2 was a direct terminal turn. Resume from 3 without charging the gap.
    assert "tokens" not in report(3, inputTokens=500, outputTokens=200)
    assert report(4, inputTokens=540, outputTokens=208)["tokens"] == 48
    assert "tokens" not in report(5, outputTokens=216)
    assert "tokens" not in report(6, inputTokens=620, outputTokens=224)
    unchanged = report(7, inputTokens=620, outputTokens=224)
    assert unchanged["tokens"] == 0 and unchanged["token_status"] == "unknown"
    # A decreasing snapshot is stale. Never use it to bill a later correction.
    assert "tokens" not in report(8, inputTokens=0, outputTokens=0)
    assert "tokens" not in report(9, inputTokens=660, outputTokens=232)
    assert report(10, inputTokens=700, outputTokens=240)["tokens"] == 48


@pytest.mark.parametrize(
    "last_input,last_output,record,total",
    [
        (8, 3, None, None),
        (8, 4, None, None),
        (120, 3, None, None),
        (100, 0, None, None),
        (8, 3, dict(totalTokens=13), 13),
        (8, 3, dict(inputTokens=8, outputTokens=3), 11),
    ],
)
def test_direct_gap_uses_only_current_records_and_messages(tmp_path, last_input, last_output, record, total):
    previous = dict(start="start", requests=1, models={"m": dict(input=40, output=8)})
    run = dict(metrics=dict(copilot_usage=previous))
    calls = copilot._Calls()
    calls.start("0")
    calls.message(dict(outputTokens=3))
    if record is not None:
        calls.record(dict(data=dict(usage=record)))
    path = tmp_path / "usage.json"
    snapshot = dict(
        sessionStartTime="start",
        totalUserRequests=3,
        modelMetrics={"m": dict(usage=dict(inputTokens=148, outputTokens=31))},
        lastCallInputTokens=last_input,
        lastCallOutputTokens=last_output,
    )
    path.write_text(json.dumps(snapshot))
    metrics = {}
    copilot._usage(None, run, path, metrics, calls)
    assert metrics.get("tokens") == total
    assert metrics["output"] == 3 and metrics["copilot_usage"]["requests"] == 3
    assert metrics["token_status"] == ("partial" if total is None else "complete")


@pytest.mark.parametrize(
    "counts,record,expected",
    [
        (dict(inputTokens=8, outputTokens=0), None, dict(input=8, token_status="partial")),
        (dict(inputTokens=0, outputTokens=3), None, dict(output=3, token_status="partial")),
        (
            dict(inputTokens=8, outputTokens=0, totalTokens=9),
            None,
            dict(input=8, tokens=9, token_status="complete"),
        ),
        (
            dict(inputTokens=8, outputTokens=0),
            dict(inputTokens=8, outputTokens=0),
            dict(input=8, output=0, tokens=8, token_status="complete"),
        ),
        (
            dict(inputTokens=0, outputTokens=3),
            dict(inputTokens=0, outputTokens=3),
            dict(input=0, output=3, tokens=3, token_status="complete"),
        ),
    ],
)
def test_first_snapshot_zero_requires_independent_evidence(tmp_path, counts, record, expected):
    path = tmp_path / "usage.json"
    snapshot = dict(
        sessionStartTime="start",
        totalUserRequests=1,
        modelMetrics={"m": dict(usage=counts)},
        lastCallInputTokens=counts["inputTokens"],
        lastCallOutputTokens=counts["outputTokens"],
    )
    path.write_text(json.dumps(snapshot))
    calls = copilot._Calls()
    calls.start("0")
    if record:
        calls.record(dict(data=dict(usage=record)))
    if counts["outputTokens"]:
        calls.message(dict(outputTokens=counts["outputTokens"]))
    metrics = {}
    copilot._usage(Lab(tmp_path / "store").store, dict(metrics={}, session="first"), path, metrics, calls)
    assert metrics.pop("copilot_usage")["models"]["m"]["output"] == counts["outputTokens"]
    assert metrics == expected


def test_incomplete_model_report_preserves_other_calls_without_inflating_resume(tmp_path):
    lab = Lab(tmp_path / "store")
    run = dict(metrics={}, session="resumed")
    path = tmp_path / "usage.json"
    models = dict(main=dict(usage=dict(inputTokens=40, outputTokens=8)), helper={})
    report = dict(sessionStartTime="start", totalUserRequests=1, modelMetrics=models)
    path.write_text(json.dumps(report))
    first = {}
    copilot._usage(lab.store, run, path, first)
    assert first["tokens"] == 48 and first["token_status"] == "partial"
    assert first["copilot_usage"]["models"]["helper"] == {}
    run["metrics"] = first
    models["helper"] = dict(requests=dict(count=1), usage=dict(inputTokens=100, outputTokens=10))
    path.write_text(json.dumps(dict(report, totalUserRequests=2)))
    resumed = {}
    copilot._usage(lab.store, run, path, resumed)
    assert "tokens" not in resumed
    assert resumed["token_status"] == "partial"


@pytest.mark.parametrize(
    "scenario",
    [
        "regular",
        "stale",
        "helper",
        "small-helper",
        "file",
        "new-empty",
        "both-empty",
        "main-empty",
        "derived",
        "supplied",
        "new-helper",
        "new-zero",
        "measured-zero",
        "helper-idle",
        "helper-unmeasured",
    ],
)
def test_failed_copilot_correction_counts_each_attempt(tmp_path, monkeypatch, scenario):
    from contextlib import nullcontext

    lab = Lab(
        tmp_path / "store", workers=mixed(), schedules={"audit": dict(agent="Reviewer", cron="0 12 * * *")}
    )
    apps = SimpleNamespace(grants=lambda *_: {"demo/project": "fixture"})
    attempts = []

    def process(args, *_args, **kwargs):
        thread = next(arg.split("=")[1] for arg in args if arg.startswith("--session-id="))
        attempts.append(thread)
        n = len(attempts)
        factor = 0 if n == 1 and scenario == "stale" else n
        counts = dict(inputTokens=40 * factor, outputTokens=8 * factor)
        models = {"gpt-5.4": dict(usage=counts)}
        if scenario == "helper":
            models["helper"] = dict(usage=dict(inputTokens=10 * n, outputTokens=2 * n))
        elif scenario == "small-helper":
            models["helper"] = dict(usage=dict(inputTokens=n, outputTokens=n))
        elif scenario in ("derived", "supplied"):
            if n == 1 or scenario == "supplied":
                counts["totalTokens"] = 51 if n == 1 else 99
        elif scenario == "new-helper" and n == 2:
            models["helper"] = dict(requests=dict(count=1), usage=dict(inputTokens=10, outputTokens=2))
        elif scenario in ("new-zero", "measured-zero") and n == 2:
            helper = dict(inputTokens=0, outputTokens=0)
            if scenario == "measured-zero":
                helper["totalTokens"] = 0
            models["helper"] = dict(requests=dict(count=1), usage=helper)
        elif scenario in ("helper-idle", "helper-unmeasured"):
            requests = 1 if scenario == "helper-idle" else n
            models["helper"] = dict(requests=dict(count=requests), usage=dict(inputTokens=10, outputTokens=2))
        elif scenario == "both-empty" or (scenario == "new-empty" and n == 2):
            models["helper"] = {}
        elif scenario == "main-empty":
            models = {"gpt-5.4": {}, "helper": dict(usage=counts)}
        report = dict(sessionStartTime="start", totalUserRequests=n, modelMetrics=models)
        Path(args[args.index("--usage-output-file") + 1]).write_text(json.dumps(report))
        return nullcontext(SimpleNamespace(thread=thread, wait=lambda **_: 0))

    def events(proc, *_):
        first = len(attempts) == 1
        yield dict(type="session.start" if first else "session.resume", data=dict(sessionId=proc.thread))
        yield dict(type="assistant.turn_start", data=dict(turnId="0"))
        counts = dict(inputTokens=40, outputTokens=8)
        if scenario in ("helper", "small-helper", "helper-idle", "helper-unmeasured"):
            counts["totalTokens"] = 51
        if "totalTokens" in counts or scenario in (
            "regular",
            "stale",
            "new-helper",
            "new-zero",
            "measured-zero",
        ):
            yield dict(type="session.usage_record", data=dict(usage=counts))
        yield dict(type="assistant.message", data=dict(content="invalid"))
        yield dict(type="result", exitCode=0 if first else 1, sessionId=proc.thread)

    def launch(run):
        runtime.supervise(
            lab.store,
            run["id"],
            apps=apps,
            prepare=lambda *_: (tmp_path, dict(GH_CONFIG_DIR=str(tmp_path)), []),
        )

    monkeypatch.setattr(copilot, "check_access", lambda *_: ACCESS)
    monkeypatch.setattr(copilot, "_process", process)
    monkeypatch.setattr(copilot, "_events", events)
    monkeypatch.setattr(lab, "start", launch)
    run_id = lab.engine.now(lab.project, "audit")
    lab.engine.reconcile()
    with lab.store.transaction(read=True) as tx:
        saved = tx.run(run_id)
    assert len(attempts) == 2 and attempts[0] == attempts[1]
    assert saved["state"] == "failed" and "Copilot did not complete" in saved["message"]
    metrics = saved["metrics"]
    partial = scenario.endswith("empty") or scenario in ("new-zero", "helper-unmeasured")
    assert metrics["token_status"] == ("partial" if partial else "complete")
    expected = {
        "helper": (126, 100, 20),
        "small-helper": (106, 82, 18),
        "derived": (99, 80, 16),
        "supplied": (99, 80, 16),
        "new-helper": (108, 90, 18),
        "helper-idle": (114, 90, 18),
        "helper-unmeasured": (114, 90, 18),
    }
    assert (metrics["tokens"], metrics["input"], metrics["output"]) == expected.get(scenario, (96, 80, 16))


@pytest.mark.parametrize(
    "record,main,helper,total,status",
    [
        (dict(inputTokens=40), dict(inputTokens=0, outputTokens=0), None, None, "partial"),
        (dict(totalTokens=48), dict(inputTokens=0, outputTokens=0), None, 48, "complete"),
        (dict(totalTokens=0), dict(inputTokens=0, outputTokens=0), None, 0, "complete"),
        (None, dict(inputTokens=0, outputTokens=0), None, 0, "unknown"),
        (dict(totalTokens=51), dict(totalTokens=51), dict(totalTokens=12), 63, "complete"),
        (dict(totalTokens=51), dict(totalTokens=51), {}, 51, "partial"),
        (
            dict(inputTokens=40, outputTokens=8),
            dict(inputTokens=40),
            dict(inputTokens=10, outputTokens=2),
            60,
            "complete",
        ),
        (
            dict(totalTokens=51, inputTokens=40, outputTokens=8),
            dict(inputTokens=40, outputTokens=8),
            dict(totalTokens=12),
            63,
            "complete",
        ),
        (
            dict(totalTokens=0, inputTokens=40, outputTokens=8),
            dict(inputTokens=40, outputTokens=8),
            None,
            0,
            "complete",
        ),
    ],
)
def test_copilot_session_and_call_evidence(tmp_path, monkeypatch, record, main, helper, total, status):
    lab = Lab(tmp_path / "store")
    run = dict(metrics={}, session="session", config={"model": "main"})
    monkeypatch.setattr(copilot.runs, "identify", lambda *_a, **_kw: None)
    events = [dict(type="session.start")]
    if record is not None:
        events.append(dict(type="session.usage_record", data=dict(usage=record)))
    events.append(dict(type="result", sessionId="thread", exitCode=0))
    metrics = {}
    calls = copilot._Calls()
    copilot._answer(events, lab.store, run, None, "thread", None, calls)
    models = dict(main=dict(usage=main))
    if helper is not None:
        models["helper"] = dict(usage=helper)
    path = tmp_path / "usage.json"
    path.write_text(json.dumps(dict(sessionStartTime="start", totalUserRequests=1, modelMetrics=models)))
    copilot._usage(lab.store, run, path, metrics, calls)
    assert metrics.get("tokens") == total
    assert metrics["token_status"] == status
    if total is None:
        assert metrics["input"] == 40
    if total in (None, 48):
        assert metrics["copilot_usage"]["models"]["main"] == {}
