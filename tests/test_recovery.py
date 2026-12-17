import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from galere.projects import Projects
from galere.runtime import engine
from galere.scheduler import slots
from galere.service import Service
from galere.store import Store

from .fake import project
from .local_model import codex_home, endpoint
from .test_codex import repo


def until(probe, *, seconds=25):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if result := probe():
            return result
        time.sleep(0.1)
    raise AssertionError("Process readiness timeout")


@pytest.mark.skipif(not shutil.which("codex"), reason="requires Codex CLI")
def test_independent_invocation(tmp_path, monkeypatch):
    s = Store(tmp_path / "store")
    p = Projects(s).create(project(), paused=False)
    card = Service(s).operator("card.create", dict(title="Recover", project=p, links={"task": "work:X"}))
    repo(tmp_path / "repo")
    folder = tmp_path / "bin"
    folder.mkdir()
    launcher = folder / "hermes"
    script = Path(__file__).with_name("process_fixture.py").resolve()
    # Use the invoking interpreter's import roots, without inheriting account variables.
    root = script.parents[1]
    modules = os.pathsep.join([str(root)] + [x for x in sys.path if x and Path(x).is_absolute()])
    launcher.write_text(
        "#!/bin/sh\nexport PYTHONPATH="
        + shlex.quote(modules)
        + "\nexec "
        + shlex.join([sys.executable, "-B", str(script), str(s.root)])
        + ' "$@"\n'
    )
    launcher.chmod(0o700)
    env = dict(
        PATH=str(folder) + ":" + os.environ["PATH"], HOME=str(tmp_path), CODEX_HOME=str(tmp_path / "codex")
    )
    if os.environ.get("GALERE_TEST_SYSTEMD") == "1":
        env.update({k: os.environ[k] for k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")})
    first = threading.Event()
    release = threading.Event()

    def respond(body):
        first.set()
        assert release.wait(25)
        with s.transaction(read=True) as tx:
            r = tx.one("SELECT * FROM runs WHERE card=? AND handled=0", card)
        return json.dumps(dict(status="ready", request=r["request"]))

    def saved():
        with s.transaction(read=True) as tx:
            return tx.one("SELECT * FROM completions")

    with endpoint(respond) as (port, calls):
        codex_home(tmp_path / "codex", port)
        subprocess.run([str(launcher), "dispatch"], env=env, cwd=tmp_path, check=True, timeout=15)
        try:
            assert first.wait(25), saved()
            replacement = Store(s.root)
            scheduler = engine(replacement)
            scheduler.reconcile()
            with replacement.transaction(read=True) as tx:
                r = tx.one("SELECT * FROM runs WHERE card=?", card)
                assert r["state"] == "running" and slots(tx, p) == 1
                assert tx.one("SELECT thread FROM sessions WHERE id=?", r["session"])["thread"]
                assert tx.one("SELECT count(*) AS n FROM runs")["n"] == 1
            del scheduler, replacement
        finally:
            release.set()
        reply = until(saved)
        assert not reply["error"]
        replacement = Store(s.root)
        scheduler = engine(replacement)
        scheduler.reconcile()
        scheduler.reconcile()
        with replacement.transaction(read=True) as tx:
            assert slots(tx, p) == 0
            assert tx.card(card)["step"] == 1
            assert len(tx.all("SELECT * FROM events WHERE kind='result.applied'")) == 1
            assert tx.run(r["id"])["finish"] == reply["finish"]
            assert len(calls) == 1
