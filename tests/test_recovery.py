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

from galere import workspace
from galere.config import Project
from galere.projects import Projects
from galere.runtime import engine
from galere.scheduler import slots
from galere.service import Service
from galere.store import Store

from .copilot_provider import install, share_package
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


@pytest.mark.parametrize("harness", ["codex", "copilot"])
@pytest.mark.parametrize("interrupt", [None, "park", "restart"])
def test_independent_invocation(tmp_path, monkeypatch, interrupt, harness):
    if not shutil.which(harness):
        pytest.skip(f"Requires {harness}")
    s = Store(tmp_path / "store")
    # These process tests need a real dispatch even on a busy CI runner.
    # The admission tests exercise CPU refusal with a deterministic probe.
    Service(s).operator("settings", {"settings": {"cpu_percent": 0}})
    cfg = Project.parse(project())
    cfg["workers"]["Developer"]["harness"] = harness
    p = Projects(s).create(cfg, paused=False)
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
        PATH=str(folder) + ":" + os.environ["PATH"],
        HOME=str(tmp_path),
        CODEX_HOME=str(tmp_path / "codex"),
        TMPDIR=str(tmp_path),
    )
    if os.environ.get("GALERE_TEST_SYSTEMD") == "1":
        env.update({k: os.environ[k] for k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")})
    first = threading.Event()
    release = threading.Event()

    def respond(body):
        with s.transaction(read=True) as tx:
            r = tx.one("SELECT * FROM runs WHERE card=? AND handled=0", card)
        first.set()
        assert release.wait(25)
        return json.dumps(dict(status="ready", request=r["request"]))

    def saved():
        with s.transaction(read=True) as tx:
            return tx.one("SELECT * FROM completions")

    with endpoint(respond) as (port, calls):
        codex_home(tmp_path / "codex", port)
        if harness == "copilot":
            share_package(tmp_path)
            install(folder, port)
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
            if interrupt:
                work = workspace.directory(s, r)
                assert work.is_dir()
                Service(replacement).operator("card." + interrupt, dict(project=p, card=card))
                scheduler.reconcile()
                workspace.clean(replacement)
                assert scheduler.transport.owner(r) is None
                assert not work.exists()
                with replacement.transaction(read=True) as tx:
                    assert slots(tx, p) == 0 and tx.run(r["id"])["state"] == "cancelled"
                    assert bool(tx.one("SELECT thread FROM sessions WHERE id=?", r["session"])) == (
                        interrupt == "park"
                    )
                    row = tx.card(card)
                    assert (row["snapshot"] or row["selection"])["state"] == "develop"
                    assert row["generation"] == (2 if interrupt == "restart" else 1)
                    assert not tx.one("SELECT 1 FROM events WHERE kind='result.applied'")
                return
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
            assert tx.card(card)["snapshot"]["state"] == "review"
            assert len(tx.all("SELECT * FROM events WHERE kind='result.applied'")) == 1
            assert tx.run(r["id"])["finish"] == reply["finish"]
            assert len(calls) == 1


def reserved(store):
    p = Projects(store).create(project(), paused=False)
    Service(store).operator("card.create", dict(title="Recover", project=p, links={"task": "work:X"}))
    scheduler = engine(store)
    scheduler.probe = lambda: dict(available_mib=8192, disk_mib=32768, cpu_percent=1)
    run = scheduler.reserve_next(p)
    assert run, "Recovery fixture requires a reserved run"
    return run


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux kernel process identity")
def test_owner_survives_clock_step_and_detects_reuse(tmp_path):
    from galere.runs import claim
    from galere.runtime import Processes, owner_key

    store = Store(tmp_path)
    r = reserved(store)
    pid = os.getpid()
    # Simulate the kernel's wall-clock boot time changing between two checks.
    proc = Processes(store)
    r = claim(store, r["id"], pid, time.time() - 20000, owner_key=owner_key(pid))
    assert proc.observe(r) == "active"
    assert proc.owner(r).pid == pid
    assert proc.observe(dict(r, owner_key="other-boot/1")) == "lost"


def test_recovery_racing_claim_or_heartbeat(tmp_path):
    from galere.runs import claim, heartbeat
    from galere.scheduler import complete

    store = Store(tmp_path)
    r = reserved(store)
    started = claim(store, r["id"], 42, 0)
    assert not complete(store, r["request"], error="lost", observed=r)
    store.now = lambda: started["heartbeat"] + 1
    assert heartbeat(store, r["id"])
    assert not complete(store, r["request"], error="lost", observed=started)
    with store.transaction(read=True) as tx:
        assert not tx.one("SELECT 1 FROM completions")
        assert tx.run(r["id"])["state"] == "running"


def test_late_claim_after_lost_reservation(tmp_path):
    from galere.runs import claim
    from galere.scheduler import complete

    store = Store(tmp_path)
    r = reserved(store)
    assert complete(store, r["request"], error="lost", observed=r)
    assert claim(store, r["id"], 42, 0) is None


@pytest.mark.parametrize("version", [1, 2, 3, 4])
def test_unsupported_store_is_left_intact(tmp_path, version):
    import sqlite3

    from galere.store import Error

    store = Store(tmp_path)
    run = reserved(store)
    with sqlite3.connect(store.path) as conn:
        conn.execute(f"PRAGMA user_version={version}")
    with pytest.raises(Error, match="Unsupported"):
        Store(tmp_path)
    with store.transaction(read=True) as tx:
        assert tx.one("PRAGMA user_version")["user_version"] == version
        assert tx.run(run["id"]) == run
