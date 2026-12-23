"""Deterministic Copilot tests. Real CLIs talk only to a disposable local provider."""

import json
import os
import shlex
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from galere import copilot, github, harness, logs, runtime, workspace
from galere.config import Project
from galere.store import Error

from .copilot_provider import install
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


@pytest.mark.skipif(
    not all(map(shutil.which, ("codex", "copilot", "gh"))), reason="requires both CLIs and gh"
)
def test_real_mixed_pipeline_and_held_conversation(tmp_path, monkeypatch):
    """Use the production supervisor, real Git, gh and both native session stores."""
    lab = Lab(tmp_path / "store", workers=mixed())
    original = repo(tmp_path / "repo")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / ".codex"))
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

    def prepare(store, run, grants):
        return workspace.prepare(store, run, grants, remote=lambda _: original)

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

    with endpoint(respond) as (port, calls):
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
        assert second["metrics"]["tokens"] == 4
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
def test_scheduled_correction_resumes_then_next_job_starts_fresh(tmp_path, monkeypatch):
    lab = Lab(
        tmp_path / "store",
        workers=mixed(),
        schedules={"quality": dict(agent="Reviewer", cron="0 12 * * *")},
    )
    original = repo(tmp_path / "repo")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("COPILOT_HOME", str(tmp_path / "copilot-home"))
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    launches = []
    apps = SimpleNamespace(grants=lambda *_: {"demo/project": "fixture-grant"})

    def prepare(store, run, grants):
        return workspace.prepare(store, run, grants, remote=lambda _: original)

    def launch(run):
        launches.append(run)
        runtime.supervise(lab.store, run["id"], apps=apps, prepare=prepare)

    def respond(body):
        if len(calls) == 1:
            return "invalid-scheduled-reply"
        return json.dumps(dict(status="ready", request=launches[-1]["request"], memory="Check ABI first."))

    monkeypatch.setattr(lab, "start", launch)
    with endpoint(respond) as (port, calls):
        install(tmp_path / "bin", port)
        monkeypatch.setenv("PATH", str(tmp_path / "bin") + os.pathsep + os.environ["PATH"])
        for index in range(2):
            run_id = lab.engine.now(lab.project, "quality")
            lab.engine.reconcile()
            with lab.store.transaction(read=True) as tx:
                result = tx.run(run_id)
                assert result["state"] == "finished", logs.transcript(lab.store, result)["items"][-4:]
                assert result["metrics"]["tokens"] == (4 if not index else 2)
                assert not tx.one("SELECT 1 FROM sessions WHERE id=?", result["session"])
            lab.t += 60
        assert len(calls) == 3 and len(launches) == 2
        assert "invalid-scheduled-reply" in str(calls[1]["input"])
        assert "Invalid JSON" in str(calls[1]["input"])
        assert "Check ABI first." in str(calls[2]["input"])
        assert "invalid-scheduled-reply" not in str(calls[2]["input"])
        assert launches[0]["request"] not in str(calls[2]["input"])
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
        return copilot._answer(items, lab.store, run, log, thread, thread)

    text, metrics = answer(events)
    assert text == "final-reply" and metrics == dict(output=12)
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


@pytest.mark.skipif(not shutil.which("gh"), reason="requires gh")
def test_separate_repository_tokens_remain_available_and_private(tmp_path):
    import subprocess

    env, names = github.worker_environment({"demo/repo": "first-fixture", "demo/other": "second-fixture"})
    env.update(
        HOME=str(tmp_path), PATH=os.environ["PATH"], GITHUB_TOKEN="personal", COPILOT_GITHUB_TOKEN="personal"
    )
    with pytest.raises(RuntimeError, match="interrupt"):
        with copilot.credentials(env, [{"actor": "bot[bot]"}]) as auth:
            folder = Path(auth["GH_CONFIG_DIR"])
            assert folder.stat().st_mode & 0o777 == 0o700
            assert not {"GH_TOKEN", "GITHUB_TOKEN", "COPILOT_GITHUB_TOKEN"}.intersection(auth)
            for name, expected in [("demo/repo", "first-fixture"), ("demo/other", "second-fixture")]:
                command = dict(auth)
                if name == "demo/other":
                    command["GH_TOKEN"] = auth[names[name]]
                output = subprocess.run(
                    ["gh", "auth", "git-credential", "get"],
                    input="protocol=https\nhost=github.com\n\n",
                    capture_output=True,
                    text=True,
                    env=command,
                    check=True,
                    timeout=10,
                ).stdout
                assert "password=" + expected in output.splitlines()
            raise RuntimeError("interrupt")
    assert not folder.exists() and env["GH_TOKEN"] == "first-fixture"
