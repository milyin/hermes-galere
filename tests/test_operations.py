from __future__ import annotations

import os
import sqlite3
import subprocess
from pathlib import Path

import pytest

from galere import api, host, logs, workspace
from galere.config import Settings
from galere.scheduler import Scheduler, complete, slots
from galere.store import Error,Store

from .fake import ISSUE, Lab, project


def profile(l,role,project=""):
    with l.store.transaction() as tx:
        tx.execute("INSERT INTO profiles VALUES(?,?,?,1)", role.lower(),role,project)
        return tx.one("SELECT * FROM profiles WHERE role=?",role)


def test_card_notice_lifecycle_and_deduplication(tmp_path):
    l=Lab(tmp_path)
    l.forge.open()
    key=l.create(links={"task":ISSUE})
    assert l.tool("intake",issue=ISSUE)==key
    l.engine.tick()
    question=ISSUE+"#issuecomment-1"
    l.act("Developer","blocked",links={"task":ISSUE,"question":question},reason="Choose a version")
    def notices():
        return l.service.read("overview",{})["notices"]
    assert notices()[0]["url"]==question
    l.tool("question",card=key,title="Which version?",url=question)
    assert len(notices())==1 and notices()[0]["title"]=="Which version?"
    l.tool("retry",card=key)
    assert not notices()
    l.engine.tick()
    l.act("Developer",links={"task":ISSUE,"delivery":"work:delivery"})
    l.act("Reviewer","approved")
    assert notices()[0]["url"]=="work:delivery" and notices()[0]["kind"]=="approval"
    with pytest.raises(Error):
        l.operator("resolve",id=notices()[0]["id"])
    with pytest.raises(Error):
        l.operator("card.accept",card=key)
    l.operator("card.restart",card=key)
    assert not notices()


def test_combined_stats_with_skips_pressure_and_no_charge_for_waiting(tmp_path):
    l=Lab(tmp_path,schedules={"plan":{"agent":"Architect","cron":"* * * * *"}})
    p=l.service.projects.create(project(name="Second"),paused=False)
    card=l.create()
    l.metrics["disk_mib"]=100
    l.engine.sample()
    l.engine.tick()
    l.t=10
    l.metrics["disk_mib"]=10000
    l.engine.tick()
    l.engine.sample()
    dev=l.active("Developer")
    l.t=60
    l.engine.tick()
    l.t=75
    l.pending.clear()
    complete(l.store,dev["request"],'{"request":"'+dev["request"]+'","status":"ready"}',
             metrics={"tokens":30,"cost":0.2})
    l.engine.reconcile()
    l.service.operator("card.create",dict(project=p,title="Other",links={"task":"urn:2"}))
    l.t=90
    l.engine.tick()
    l.t=110
    l.engine.sample()
    same=l.service.read("stats",dict(project=l.project,span=110))
    both=l.service.read("stats",dict(span=110))
    assert len(same["lanes"])==1 and len(both["lanes"])==2 and len(both["samples"])==3
    assert same["lanes"][0]["id"]==card
    assert same["lanes"][0]["working"]==85 and same["lanes"][0]["waiting"]==25
    assert [r["kind"] for r in same["timeline"]]==["refusal","run","skip","run"]
    assert same["timeline"][0]["disk_mib"]==100 and same["timeline"][2]["reason"]=="slots"
    assert same["usage"][0]["cost"]==0.2 and same["usage"][1]["cost"] is None
    assert same["usage"][0]["tokens"]==30
    assert set(r["project"] for r in both["usage"])=={p,l.project}
    assert sorted(both["samples"][-1]["slots"].values())==[1,1]


def test_transcripts_expire_by_age_and_size_keep_aggregates(tmp_path):
    l=Lab(tmp_path)
    with l.store.transaction() as tx:
        tx.set_option("settings",Settings(detail_days=2,detail_mib=1).model_dump())
    l.create()
    l.engine.tick()
    l.engine.sample()
    dev=l.active("Developer")
    log=logs.Log(l.store,dev,["test-secret"])
    log.write("assistant","The token=bogus and test-secret and ghp_"+"xyz"*20)
    read=l.service.read("session",dict(run=dev["id"]))
    assert all(value not in str(read) for value in ("test-secret","bogus","xyz"))
    log.write("command","git status")
    more=l.service.read("session",dict(run=dev["id"],offset=read["offset"]))
    assert len(more["items"])==1 and more["items"][0]["text"]=="git status"
    os.utime(log.path,(l.now(),l.now()))
    l.act("Developer")
    l.t=3*86400
    l.engine.sample()
    review=l.active("Reviewer")
    active=logs.Log(l.store,review)
    active.write("assistant","Still here")
    os.utime(active.path,(l.epoch,l.epoch))
    logs.prune(l.store)
    assert not log.path.exists() and active.path.exists()
    with l.store.transaction(read=True) as tx:
        assert len(tx.all("SELECT at FROM samples"))==1
        assert tx.run(dev["id"])["result"]=="ready"
    l.act("Reviewer","approved")
    old, recent=log.path, active.path
    for i,path in enumerate((old,recent)):
        path.write_bytes(b" "*700000)
        os.utime(path,(l.now()+i,l.now()+i))
    logs.prune(l.store)
    assert not old.exists() and recent.exists()
    assert len(l.service.read("stats",{"span":4*86400})["usage"])==2


def test_repair_candidate_isolated_tested_and_retained(tmp_path):
    l=Lab(tmp_path)
    staff=profile(l,"RepairService")
    def tool(action,**data):
        return l.service.staff(staff,action,data)
    record=tool("prepare",project=l.project,title="Synthetic prompt regression")
    path=Path(record["path"])
    original=host.PACKAGE/"galere/prompts/QA.md"
    content=original.read_text()
    qa=path/"galere/prompts/QA.md"
    assert qa.read_text()==content
    def check():
        return "pass" if "Test synthetic fixture 12345." in qa.read_text() else "fail"
    assert check()=="fail"
    data=dict(id=record["id"],diagnosis="Missing test step",test="Check the QA prompt",
              before=check(),after="pass",rollback="Reinstall the previous plugin revision")
    with pytest.raises(Error,match="patch"):
        tool("propose",**data)
    qa.write_text(content+"\nTest synthetic fixture 12345.\n")
    assert check()=="pass"
    proposal=tool("propose",**data)
    assert original.read_text()==content and Path(proposal["patch"]).is_file()
    assert "Test synthetic fixture 12345." in Path(proposal["patch"]).read_text()
    subprocess.run(["git","apply","--check","--reverse",proposal["patch"]],cwd=path,check=True)
    assert l.service.read("overview",{})["notices"][0]["kind"]=="repair"
    tool("retain",id=record["id"],assessment="Recheck if the problem comes back")
    latest=tool("repairs")[0]
    assert latest["status"]=="retained" and len(latest["history"])==2
    assert not l.service.read("overview",{})["notices"]


def test_diagnostics_and_escalation(tmp_path):
    l=Lab(tmp_path)
    tech=profile(l,"Technician")
    repair=profile(l,"RepairService")
    card=l.create()
    l.engine.tick()
    l.act("Developer",raw="no JSON")
    l.act("Developer",raw="no JSON")
    l.act("Developer",raw="no JSON")
    l.engine.tick()
    assert l.active("Technician") and l.board()[card]["phase"]=="stalled"
    info=l.service.staff(tech,"health",{})
    assert "Invalid JSON" in info["failures"][0]["message"]
    l.service.staff(tech,"escalate",{"reason":"Repeated malformed output"})
    l.act("Technician")
    l.engine.tick()
    assert l.active("RepairService")
    l.service.staff(repair,"intervention",{"title":"Choose a model"})
    l.act("RepairService")
    overview=l.service.read("overview",{})
    note=overview["notices"][0]
    assert note["kind"]=="repair"
    l.operator("resolve",id=note["id"])
    assert not l.service.read("overview",{})["notices"]


def test_profile_switch_uses_owner_store_for_webapp(tmp_path,monkeypatch):
    l=Lab(tmp_path)
    pm=profile(l,"ProjectManager",l.project)
    current=[pm]
    monkeypatch.setattr(host,"installation",lambda:(l.store,current[0]))
    def call(handler,action,**kw):
        return handler(dict(action=action,data=dict(project=l.project,**kw)))
    assert api.status()["staff"]["role"]=="ProjectManager"
    added=call(api.action,"card.create",title="Test",links={"task":"work:test"})["value"]
    current[0]=l.profile
    assert call(api.view,"overview")["value"]["cards"][0]["id"]==added
    assert call(api.action,"card.park",card=added)["ok"]
    current[0]=None
    assert call(api.view,"detail",card=added)["value"]["card"]["hold"]=="parked"
    assert not call(api.action,"card.unpark",card="missing")["ok"]
    assert not call(api.action,"card.unsupported",card=added)["ok"]


def test_manual_run_at_same_tick_and_clean_fresh_schedule(tmp_path):
    l=Lab(tmp_path,schedules=dict(job=dict(agent="QA",cron="* * * * *")))
    l.t=60
    assert l.operator("run",job="job")
    l.engine.tick()
    first=l.active("QA")
    folder=workspace.directory(l.store,first)
    folder.mkdir(parents=True)
    l.act("QA",memory="Use the local acceptance suite.")
    workspace.clean(l.store)
    l.t=120
    l.engine.tick()
    next_run=l.active("QA")
    assert not folder.exists() and first["session"]!=next_run["session"]
    assert "local acceptance suite" in l.trace[-1]["prompt"]
    l.t=600
    l.engine.tick()
    with l.store.transaction(read=True) as tx:
        assert slots(tx,l.project)==1
        assert len(tx.all("SELECT * FROM occurrences WHERE reason='missed'"))==7
        assert tx.one("SELECT reason FROM occurrences ORDER BY at DESC LIMIT 1")["reason"]=="running"


def test_reject_future_schema(tmp_path):
    store=Store(tmp_path)
    with sqlite3.connect(store.path) as db:
        db.execute("PRAGMA user_version=999")
    with pytest.raises(Error,match="newer"):
        Store(tmp_path)
