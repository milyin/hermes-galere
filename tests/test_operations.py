from __future__ import annotations

import os
import sqlite3
import subprocess
from pathlib import Path

import pytest

from galere import api, host, logs, workspace
from galere.config import Settings
from galere.scheduler import complete, slots
from galere.store import Error, Store

from .fake import ISSUE, Lab, project


def profile(lab, role, project=""):
    with lab.store.transaction() as tx:
        tx.execute("INSERT INTO profiles VALUES(?,?,?,1)", role.lower(), role, project)
        return tx.one("SELECT * FROM profiles WHERE role=?", role)


def test_card_notice_lifecycle_and_deduplication(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    key = lab.create(links={"task": ISSUE})
    assert lab.tool("intake", issue=ISSUE) == key
    lab.engine.tick()
    question = ISSUE + "#issuecomment-1"
    lab.act("Developer", "blocked", links={"task": ISSUE, "question": question}, reason="Choose a version")

    def notices():
        return lab.service.read("overview", {})["notices"]

    assert notices()[0]["url"] == question
    lab.tool("question", card=key, title="Which version?", url=question)
    assert len(notices()) == 1 and notices()[0]["title"] == "Which version?"
    lab.tool("retry", card=key)
    assert not notices()
    lab.engine.tick()
    lab.act("Developer", links={"task": ISSUE, "delivery": "work:delivery"})
    lab.act("Reviewer", "approved")
    assert notices()[0]["url"] == "work:delivery" and notices()[0]["kind"] == "approval"
    with pytest.raises(Error):
        lab.operator("resolve", id=notices()[0]["id"])
    with pytest.raises(Error):
        lab.operator("card.accept", card=key)
    lab.operator("card.restart", card=key)
    assert not notices()


def test_combined_stats_with_skips_pressure_and_no_charge_for_waiting(tmp_path):
    lab = Lab(tmp_path, schedules={"plan": {"agent": "Architect", "cron": "* * * * *"}})
    p = lab.service.projects.create(project(name="Second"), paused=False)
    card = lab.create()
    lab.metrics["disk_mib"] = 100
    lab.engine.sample()
    lab.engine.tick()
    lab.t = 10
    lab.metrics["disk_mib"] = 10000
    lab.engine.tick()
    lab.engine.sample()
    dev = lab.active("Developer")
    lab.t = 60
    lab.engine.tick()
    lab.t = 75
    lab.pending.clear()
    complete(
        lab.store,
        dev["request"],
        '{"request":"' + dev["request"] + '","status":"ready"}',
        metrics={"tokens": 30, "cost": 0.2},
    )
    lab.engine.reconcile()
    lab.service.operator("card.create", dict(project=p, title="Other", links={"task": "urn:2"}))
    lab.t = 90
    lab.engine.tick()
    lab.t = 110
    lab.engine.sample()
    same = lab.service.read("stats", dict(project=lab.project, span=110))
    both = lab.service.read("stats", dict(span=110))
    assert len(same["lanes"]) == 1 and len(both["lanes"]) == 2 and len(both["samples"]) == 3
    assert same["lanes"][0]["id"] == card
    assert same["lanes"][0]["working"] == 85 and same["lanes"][0]["waiting"] == 25
    assert [r["kind"] for r in same["timeline"]] == ["refusal", "run", "skip", "run"]
    assert same["timeline"][0]["disk_mib"] == 100 and same["timeline"][2]["reason"] == "slots"
    assert same["usage"][0]["cost"] == 0.2 and same["usage"][1]["cost"] is None
    assert same["usage"][0]["tokens"] == 30
    assert set(r["project"] for r in both["usage"]) == {p, lab.project}
    assert sorted(both["samples"][-1]["slots"].values()) == [1, 1]


def test_transcripts_expire_by_age_and_size_keep_aggregates(tmp_path):
    lab = Lab(tmp_path)
    with lab.store.transaction() as tx:
        tx.set_option("settings", Settings(detail_days=2, detail_mib=1).model_dump())
    lab.create()
    lab.engine.tick()
    lab.engine.sample()
    dev = lab.active("Developer")
    log = logs.Log(lab.store, dev, ["test-secret"])
    log.write("assistant", "The token=bogus and test-secret and ghp_" + "xyz" * 20)
    read = lab.service.read("session", dict(run=dev["id"]))
    assert all(value not in str(read) for value in ("test-secret", "bogus", "xyz"))
    log.write("command", "git status")
    more = lab.service.read("session", dict(run=dev["id"], offset=read["offset"]))
    assert len(more["items"]) == 1 and more["items"][0]["text"] == "git status"
    os.utime(log.path, (lab.now(), lab.now()))
    lab.act("Developer")
    lab.t = 3 * 86400
    lab.engine.sample()
    review = lab.active("Reviewer")
    active = logs.Log(lab.store, review)
    active.write("assistant", "Still here")
    os.utime(active.path, (lab.epoch, lab.epoch))
    logs.prune(lab.store)
    assert not log.path.exists() and active.path.exists()
    with lab.store.transaction(read=True) as tx:
        assert len(tx.all("SELECT at FROM samples")) == 1
        assert tx.run(dev["id"])["result"] == "ready"
    lab.act("Reviewer", "approved")
    old, recent = log.path, active.path
    for i, path in enumerate((old, recent)):
        path.write_bytes(b" " * 700000)
        os.utime(path, (lab.now() + i, lab.now() + i))
    logs.prune(lab.store)
    assert not old.exists() and recent.exists()
    assert len(lab.service.read("stats", {"span": 4 * 86400})["usage"]) == 2


def test_repair_candidate_isolated_tested_and_retained(tmp_path):
    lab = Lab(tmp_path)
    staff = profile(lab, "RepairService")

    def tool(action, **data):
        return lab.service.staff(staff, action, data)

    record = tool("prepare", project=lab.project, title="Synthetic prompt regression")
    path = Path(record["path"])
    assert (path / "ruff.toml").is_file() and (path / "scripts/catalog_entry.py").is_file()
    original = host.PACKAGE / "galere/prompts/QA.md"
    content = original.read_text()
    qa = path / "galere/prompts/QA.md"
    assert qa.read_text() == content

    def check():
        return "pass" if "Test synthetic fixture 12345." in qa.read_text() else "fail"

    assert check() == "fail"
    data = dict(
        id=record["id"],
        diagnosis="Missing test step",
        test="Check the QA prompt",
        before=check(),
        after="pass",
        rollback="Reinstall the previous plugin revision",
    )
    with pytest.raises(Error, match="patch"):
        tool("propose", **data)
    qa.write_text(content + "\nTest synthetic fixture 12345.\n")
    (path / "zz-example.md").write_text("Explicit Markdown line break  \n")
    assert check() == "pass"
    proposal = tool("propose", **data)
    assert original.read_text() == content and Path(proposal["patch"]).is_file()
    assert "Test synthetic fixture 12345." in Path(proposal["patch"]).read_text()
    assert Path(proposal["patch"]).read_text().endswith("Explicit Markdown line break  \n")
    subprocess.run(["git", "apply", "--check", "--reverse", proposal["patch"]], cwd=path, check=True)
    assert lab.service.read("overview", {})["notices"][0]["kind"] == "repair"
    tool("retain", id=record["id"], assessment="Recheck if the problem comes back")
    latest = tool("repairs")[0]
    assert latest["status"] == "retained" and len(latest["history"]) == 2
    assert not lab.service.read("overview", {})["notices"]


def test_diagnostics_and_escalation(tmp_path):
    lab = Lab(tmp_path)
    tech = profile(lab, "Technician")
    repair = profile(lab, "RepairService")
    card = lab.create()
    lab.engine.tick()
    lab.act("Developer", raw="no JSON")
    lab.act("Developer", raw="no JSON")
    lab.act("Developer", raw="no JSON")
    lab.engine.tick()
    assert lab.active("Technician") and lab.board()[card]["phase"] == "stalled"
    info = lab.service.staff(tech, "health", {})
    assert "Invalid JSON" in info["failures"][0]["message"]
    lab.service.staff(tech, "escalate", {"reason": "Repeated malformed output"})
    lab.act("Technician")
    lab.engine.tick()
    assert lab.active("RepairService")
    lab.service.staff(repair, "intervention", {"title": "Choose a model"})
    lab.act("RepairService")
    overview = lab.service.read("overview", {})
    note = overview["notices"][0]
    assert note["kind"] == "repair"
    lab.operator("resolve", id=note["id"])
    assert not lab.service.read("overview", {})["notices"]


def test_profile_switch_uses_owner_store_for_webapp(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    pm = profile(lab, "ProjectManager", lab.project)
    current = [pm]
    monkeypatch.setattr(host, "installation", lambda: (lab.store, current[0]))

    def call(handler, action, **kw):
        return handler(dict(action=action, data=dict(project=lab.project, **kw)))

    assert api.status()["staff"]["role"] == "ProjectManager"
    added = call(api.action, "card.create", title="Test", links={"task": "work:test"})["value"]
    current[0] = lab.profile
    assert call(api.view, "overview")["value"]["cards"][0]["id"] == added
    assert call(api.action, "card.park", card=added)["ok"]
    current[0] = None
    assert call(api.view, "detail", card=added)["value"]["card"]["hold"] == "parked"
    assert not call(api.action, "card.unpark", card="missing")["ok"]
    assert not call(api.action, "card.unsupported", card=added)["ok"]


def test_manual_run_at_same_tick_and_clean_fresh_schedule(tmp_path):
    lab = Lab(tmp_path, schedules=dict(job=dict(agent="QA", cron="* * * * *")))
    lab.t = 60
    assert lab.operator("run", job="job")
    lab.engine.tick()
    first = lab.active("QA")
    folder = workspace.directory(lab.store, first)
    folder.mkdir(parents=True)
    lab.act("QA", memory="Use the local acceptance suite.")
    workspace.clean(lab.store)
    lab.t = 120
    lab.engine.tick()
    next_run = lab.active("QA")
    assert not folder.exists() and first["session"] != next_run["session"]
    assert "local acceptance suite" in lab.trace[-1]["prompt"]
    lab.t = 600
    lab.engine.tick()
    with lab.store.transaction(read=True) as tx:
        assert slots(tx, lab.project) == 1
        assert len(tx.all("SELECT * FROM occurrences WHERE reason='missed'")) == 7
        assert tx.one("SELECT reason FROM occurrences ORDER BY at DESC LIMIT 1")["reason"] == "running"


def test_reject_future_schema(tmp_path):
    store = Store(tmp_path)
    with sqlite3.connect(store.path) as db:
        db.execute("PRAGMA user_version=999")
    with pytest.raises(Error, match="newer"):
        Store(tmp_path)
