import json
import os
import shutil
import subprocess

import pytest

from galere import codex, runs, workspace
from galere.logs import Log, transcript
from galere.scheduler import complete
from .fake import Lab
from .local_model import codex_home, endpoint


def repo(root):
    root.mkdir()
    for args in (["init", "-b", "main"], ["commit", "--allow-empty", "-m", "Start fixture"]):
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=t@example.org", *args],
                       cwd=root, capture_output=True, check=True,
                       env={"PATH": os.environ["PATH"], "HOME": str(root), "GIT_CONFIG_NOSYSTEM": "1"})
    return str(root)


@pytest.mark.skipif(not shutil.which("codex"), reason="requires Codex CLI")
def test_real_codex_thread(tmp_path, monkeypatch):
    l = Lab(tmp_path / "store")
    original = repo(tmp_path / "repo")
    monkeypatch.setenv("HOME", str(tmp_path))
    home = tmp_path / "test-codex"
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    card = l.create()
    threads = []
    replies = []

    def respond(request):
        return json.dumps(dict(status="ready", request=replies.pop(0)))

    with endpoint(respond) as (port, calls):
        codex_home(home, port)
        for i in range(2):
            r = l.engine.reserve_next(l.project)
            run = runs.claim(l.store, r["id"], os.getpid(), 0)
            replies.append(run["request"])
            grants = {"demo/project": "fixture-grant"}
            checkout = workspace.prepare(l.store, run, grants, remote=lambda name: original)
            log = Log(l.store, run, grants.values())
            try:
                raw, metrics = codex.execute(l.store, run, checkout, log, lambda: None, 25)
            except Exception:
                print(transcript(l.store, run))
                raise
            assert json.loads(raw)["request"] == run["request"]
            assert run["config"]["model"] == "local-transport-only"
            assert "fixture-grant" not in repr(calls)
            with l.store.transaction(read=True) as tx:
                threads.append(tx.one("SELECT thread FROM sessions WHERE id=?", run["session"])["thread"])
            complete(l.store, run["request"], raw, metrics=metrics)
            l.engine.reconcile()
            if i == 0:
                l.operator("card.route", card=card, worker="Developer")
        assert threads[0] and threads[0] == threads[1] and len(calls) == 2
