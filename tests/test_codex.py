import json
import os
import shlex
import shutil
import subprocess
import sys
from collections import deque
from unittest.mock import Mock

import pytest

from galere import codex, runs, workspace
from galere.logs import Log, transcript
from galere.scheduler import complete

from .fake import Lab
from .local_model import codex_home, endpoint


@pytest.mark.parametrize("prior", [None, "saved", "expired"])
def test_thread_access_is_explicit_including_expired_resume(tmp_path, prior):
    client = Mock()
    bound = {"thread": {"id": "test", "status": {"type": "idle"}}}
    client.rpc.side_effect = [{}, None, bound] if prior == "expired" else [{}, bound]
    assert codex.Client.thread(client, tmp_path, "", prior) == bound
    methods = ["thread/resume" if prior else "thread/start"]
    if prior == "expired":
        methods.append("thread/start")
    threads = [call.args for call in client.rpc.call_args_list[1:]]
    assert [name for name, _ in threads] == methods
    for _, params in threads:
        assert params["sandbox"] == "danger-full-access" and params["approvalPolicy"] == "never"


def repo(root):
    root.mkdir()
    for args in (["init", "-b", "main"], ["commit", "--allow-empty", "-m", "Start fixture"]):
        subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=t@example.org", *args],
            cwd=root,
            capture_output=True,
            check=True,
            env={"PATH": os.environ["PATH"], "HOME": str(root), "GIT_CONFIG_NOSYSTEM": "1"},
        )
    return str(root)


@pytest.mark.skipif(not shutil.which("codex"), reason="requires Codex CLI")
def test_real_codex_thread(tmp_path, monkeypatch):
    """A read-only personal profile stays intact across a probe and two real turns."""
    lab = Lab(tmp_path / "store")
    original = repo(tmp_path / "repo")
    monkeypatch.setenv("HOME", str(tmp_path))
    home = tmp_path / "test-codex"
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    card = lab.create()
    threads = []
    replies = []
    marker = tmp_path / "outside-checkout"

    def respond(request):
        if len(calls) % 2:
            # Only touch our temporary home and loopback server. A worker
            # restricted to the checkout or denied networking cannot do both.
            code = (
                "import os,socket,pathlib; "
                f"socket.create_connection(('127.0.0.1',{port}),timeout=3).close(); "
                f"pathlib.Path({str(marker)!r}).write_text(str(os.getuid()))"
            )
            return dict(
                type="function_call",
                id=f"fc_{len(calls)}",
                name="exec_command",
                status="completed",
                call_id=f"ct_{len(calls)}",
                arguments=json.dumps(dict(cmd=shlex.join([sys.executable, "-c", code]), login=False)),
            )
        return json.dumps(dict(status="ready", request=replies.pop(0)))

    with endpoint(respond) as (port, calls):
        codex_home(home, port)
        config = home / "config.toml"
        personal = 'approval_policy = "on-request"\nsandbox_mode = "read-only"\n' + config.read_text()
        config.write_text(personal)
        assert codex.check_access(lab.store) == dict(
            model="local-transport-only", access="dangerFullAccess", approval="never"
        )
        assert not calls and config.read_text() == personal
        for i in range(2):
            r = lab.engine.reserve_next(lab.project)
            run = runs.claim(lab.store, r["id"], os.getpid(), 0)
            replies.append(run["request"])
            grants = {"demo/project": "fixture-grant"}
            checkout = workspace.prepare(lab.store, run, grants, remote=lambda name: original)
            log = Log(lab.store, run, grants.values())
            try:
                raw, metrics = codex.execute(lab.store, run, checkout, log, lambda: None, 25)
            except Exception:
                print(transcript(lab.store, run))
                raise
            assert json.loads(raw)["request"] == run["request"]
            assert marker.read_text() == str(os.getuid())
            marker.unlink()
            assert config.read_text() == personal
            assert run["config"]["model"] == "local-transport-only"
            assert metrics["tokens"] == 4  # Command and reply. Exclude the earlier turn on resume.
            assert "fixture-grant" not in repr(calls)
            with lab.store.transaction(read=True) as tx:
                threads.append(tx.one("SELECT thread FROM sessions WHERE id=?", run["session"])["thread"])
            complete(lab.store, run["request"], raw, metrics=metrics)
            lab.engine.reconcile()
            if i == 0:
                lab.operator("card.route", card=card, worker="Developer")
        assert threads[0] and threads[0] == threads[1] and len(calls) == 4


@pytest.mark.skipif(not shutil.which("codex"), reason="requires Codex CLI")
def test_operator_conversation_uses_same_thread_and_park_rebuilds(tmp_path, monkeypatch):
    lab = Lab(tmp_path / "store")
    original = repo(tmp_path / "repo")
    monkeypatch.setenv("HOME", str(tmp_path))
    home = tmp_path / "test-codex"
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    card = lab.create()
    turns = []

    def respond(body):
        if turns[-1]["purpose"] == "dialogue":
            return "The tests exercise the public API."
        return json.dumps(dict(status="ready", request=turns[-1]["request"]))

    def invoke():
        r = lab.engine.reserve_next(lab.project)
        run = runs.claim(lab.store, r["id"], os.getpid(), 0)
        turns.append(run)
        checkout = workspace.prepare(lab.store, run, {"demo/project": "fixture"}, remote=lambda _: original)
        log = Log(lab.store, run)
        raw, metrics = codex.execute(lab.store, run, checkout, log, lambda: None, 25)
        complete(lab.store, run["request"], raw, metrics=metrics)
        lab.engine.reconcile()
        with lab.store.transaction(read=True) as tx:
            return tx.one("SELECT * FROM sessions WHERE id=?", run["session"])

    with endpoint(respond) as (port, calls):
        codex_home(home, port)
        assert codex.check_access(lab.store)["model"] == "local-transport-only" and not calls
        first = invoke()
        folder = workspace.directory(lab.store, turns[0])
        (folder / "retained").touch()
        lab.operator("card.take", card=card)
        lab.operator("say", card=card, session=first["id"], text="What do the tests exercise?")
        second = invoke()
        assert second["thread"] == first["thread"] and (folder / "retained").is_file()
        assert "What do the tests exercise?" in str(calls[-1])
        assert lab.board()[card]["hold"] == "controlled" and lab.board()[card]["step"] == 1
        with lab.store.transaction(read=True) as tx:
            dialogue = tx.run(turns[-1]["id"])
            assert not dialogue["context"]
        assert transcript(lab.store, dialogue)["items"][-1]["text"] == "The tests exercise the public API."
        lab.operator("card.release", card=card)
        lab.operator("card.route", card=card, worker="Developer")
        lab.operator("card.park", card=card)
        workspace.clean(lab.store)
        assert not folder.exists()
        lab.operator("card.unpark", card=card)
        third = invoke()
        assert third["thread"] == first["thread"] and not (folder / "retained").exists()
        lab.operator("card.restart", card=card)
        workspace.clean(lab.store)
        last = invoke()
        assert last["thread"] != first["thread"] and last["id"] != first["id"]
        assert len(calls) == 4


def test_unavailable_model_has_a_safe_actionable_failure():
    failure = dict(message="Sensitive server output", codexErrorInfo="modelNotFound")
    turn = dict(id="turn", status="failed", error=failure)
    event = dict(method="turn/completed", params=dict(turn=turn))
    client = Mock(pending=deque([event]))
    with pytest.raises(codex.Error, match="In Team") as exc:
        codex.Client.answer(client, "thread", "turn", 0)
    assert "Sensitive" not in str(exc.value)
    client.log.write.assert_called_once_with("error", failure)
