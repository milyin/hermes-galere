from concurrent.futures import ThreadPoolExecutor

import pytest

from galere import cards, workspace
from galere.config import Project, Settings
from galere.scheduler import Scheduler, complete, slots
from galere.store import Error
from .fake import Lab, project


def change(lab, edit):
    with lab.store.transaction(read=True) as tx:
        row = tx.project(lab.project)
    edit(row["config"])
    return lab.operator("configure", config=row["config"], revision=row["revision"])


def test_dependency_gate_is_mechanical(tmp_path):
    l = Lab(tmp_path, slots=2)
    a, b = l.create(), l.create(priority=9)
    l.engine.tick()
    assert len(l.pending) == 2
    l.operator("card.dependencies", card=b, dependencies=[a])
    assert l.board()[a]["effective"] == 9
    with pytest.raises(Error, match="cycle"):
        l.operator("card.dependencies", card=a, dependencies=[b])
    assert not l.board()[a]["dependencies"]
    live = {r["card"]: k for k, r in l.pending.items()}
    l.reply(live[b])
    l.engine.tick()
    assert l.board()[b]["state"] == "waiting" and l.board()[b]["step"] == 1
    assert len(l.pending) == 1
    l.act("Developer")
    l.act("Reviewer", "approved")
    assert l.board()[a]["phase"] == "approval"
    assert l.active("Reviewer")["card"] == b
    l.act("Reviewer", "approved")
    l.operator("card.accept", card=b, delivery=True)
    l.engine.tick()
    assert l.board()[b]["waiting"] and not l.pending
    l.operator("card.accept", card=a)
    l.operator("card.close", card=a)
    l.engine.tick()
    assert l.active("Merger")["card"] == b


def test_transitive_inheritance_and_replacing_edges(tmp_path):
    l = Lab(tmp_path)
    other = l.create(priority=50)
    first = l.create()
    second = l.create(dependencies=[first])
    third = l.create(dependencies=[second], priority=100)
    assert l.board()[first]["effective"] == 100
    with pytest.raises(Error, match="cycle"):
        l.operator("card.dependencies", card=first, dependencies=[third])
    l.engine.tick()
    assert l.active("Developer")["card"] == first
    l.operator("card.dependencies", card=third, dependencies=[other])
    assert l.board()[first]["effective"] == 0
    assert l.board()[other]["effective"] == 100
    l.operator("card.park", card=third)
    assert l.board()[other]["effective"] == 50


def test_project_slots_under_parallel_pulses(tmp_path):
    l = Lab(tmp_path)
    other = l.service.projects.create(project(name="B", slots=2), paused=False)
    for p in (l.project, other):
        for i in range(5):
            l.service.operator("card.create", dict(project=p, title=str(i), links={"task": "work:t"}, priority=i))
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: Scheduler(l.store, l, probe=lambda: l.metrics).dispatch(), range(4)))
    with l.store.transaction(read=True) as tx:
        assert slots(tx, l.project) == 1 and slots(tx, other) == 2
        assert {tx.card(r["card"])["priority"] for r in l.pending.values()} == {3, 4}
    assert len(l.pending) == 3


@pytest.mark.parametrize("action", ["take", "restart", "park", "delete"])
def test_late_result_does_not_advance(tmp_path, action):
    l = Lab(tmp_path)
    card = l.create()
    l.engine.tick()
    dev = l.active("Developer")
    l.operator("card." + action, card=card)
    l.reply(dev["request"])
    l.engine.reconcile()
    assert not complete(l.store, dev["request"], l.completed[dev["request"]])
    assert not l.pending
    with l.store.transaction(read=True) as tx:
        assert not tx.one("SELECT seq FROM events WHERE kind='result.applied'")
        assert slots(tx, l.project) == 0
    if action == "delete":
        assert not l.board()
    else:
        assert l.board()[card]["step"] == 0


def test_take_and_dialogue_freeze_until_release(tmp_path):
    l = Lab(tmp_path)
    card = l.create()
    l.engine.tick()
    session = l.active("Developer")["session"]
    l.operator("card.take", card=card)
    l.operator("say", card=card, session=session, text="Discuss")
    l.act("Developer")
    chat = l.active("Developer")
    assert chat["purpose"] == "dialogue" and chat["session"] == session
    with pytest.raises(Error):
        l.operator("card.release", card=card)
    l.act("Developer", raw="Let us discuss this.")
    assert not l.pending and l.board()[card]["hold"] == "controlled"
    l.boot()
    l.engine.tick()
    assert not l.pending
    l.operator("card.release", card=card)
    l.engine.tick()
    assert l.active("Developer")["session"] == session
    assert l.active("Developer")["purpose"] == "resend"
    l.act("Developer")
    assert l.active("Reviewer")


def test_park_reuses_history_restart_clears_all_sessions(tmp_path):
    l = Lab(tmp_path)
    card = l.create()
    l.engine.tick()
    dev = l.active("Developer")
    folder = workspace.directory(l.store, dev)
    folder.mkdir(parents=True)
    (folder / "test").write_text("temporary")
    l.act("Developer", memory="Prefer the fast unit suite.")
    review = l.active("Reviewer")
    other = workspace.directory(l.store, review)
    other.mkdir()
    assert other != folder
    l.operator("card.park", card=card)
    workspace.clean(l.store)
    assert folder.exists()
    l.engine.reconcile()
    workspace.clean(l.store)
    assert not folder.exists() and not other.exists()
    l.operator("card.unpark", card=card)
    l.engine.tick()
    assert l.active("Reviewer")["session"] == review["session"]
    l.operator("card.restart", card=card)
    l.engine.reconcile()
    workspace.clean(l.store)
    l.engine.tick()
    assert l.active("Developer")["session"] != dev["session"]
    assert "Prefer the fast unit suite" in l.trace[-1]["prompt"]
    with l.store.transaction(read=True) as tx:
        assert len(tx.all("SELECT * FROM sessions WHERE card=?", card)) == 1
        assert len(tx.all("SELECT * FROM runs WHERE card=?", card)) == 4


def test_pipeline_snapshot_current_worker_settings_and_restart(tmp_path):
    l = Lab(tmp_path)
    card = l.create()
    l.engine.tick()

    def customize(cfg):
        cfg["pipelines"]["standard"]["steps"] = ["QA"]
        cfg["workers"]["Reviewer"].update(prompt="Fresh instructions.", model="test-model", effort="low")

    change(l, customize)
    l.act("Developer")
    r = l.active("Reviewer")
    assert r["config"]["model"] == "test-model"
    assert "Fresh instructions." in l.trace[-1]["prompt"]
    l.operator("card.restart", card=card)
    l.engine.reconcile()
    workspace.clean(l.store)
    l.engine.tick()
    assert l.active("QA")["card"] == card


def test_deleted_worker_and_technician_repair(tmp_path):
    l = Lab(tmp_path)
    card = l.create()
    l.engine.tick()

    def remove(cfg):
        cfg["pipelines"]["standard"]["steps"] = ["Developer", "QA"]
        del cfg["workers"]["Reviewer"]

    change(l, remove)
    l.act("Developer")
    assert l.board()[card]["phase"] == "invalid" and not l.pending
    with l.store.transaction() as tx:
        tx.execute("INSERT INTO profiles VALUES('tech','Technician','',1)")
        tech = tx.one("SELECT * FROM profiles WHERE role='Technician'")
    data = {"project": l.project, "card": card, "pipeline": "standard", "worker": "QA"}
    l.service.staff(tech, "repair", data)
    l.engine.dispatch()
    assert l.active("QA")
    with pytest.raises(Error):
        l.service.staff(tech, "intervention", {"title": "Help"})
    l.service.staff(tech, "terminate", {"run": l.active("QA")["id"]})
    l.engine.reconcile()
    assert l.board()[card]["phase"] == "stalled"
    l.service.staff(tech, "escalate", {"reason": "Needs a local fix"})
    with l.store.transaction(read=True) as tx:
        assert tx.option("triage-repair")["reason"] == "Needs a local fix"


def test_retries_stop_and_no_cross_invocation_reply(tmp_path):
    l = Lab(tmp_path)
    card = l.create()
    l.engine.tick()
    first = l.active("Developer")
    l.pending.clear()
    l.engine.tick()
    for _ in range(2):
        r = l.active("Developer")
        assert r["purpose"] == "resend" and r["session"] == first["session"]
        l.act("Developer", raw='{"request":"stale","status":"ready"}')
    assert l.board()[card]["phase"] == "stalled" and not l.pending
    with l.store.transaction(read=True) as tx:
        assert tx.option("triage-technician")
        assert len(tx.all("SELECT * FROM runs")) == 3


def test_reviewer_rework_preserves_then_replaces_links(tmp_path):
    l = Lab(tmp_path)
    card = l.create()
    l.engine.tick()
    links = {"task": "work:X", "delivery": "work:v1"}
    first = l.act("Developer", links=links)
    l.act("Reviewer", raw="bad")
    assert l.active("Reviewer")["context"]["links"] == links
    l.act("Reviewer", "changes_requested")
    assert l.active("Developer")["session"] == first["session"]
    assert l.active("Developer")["context"]["links"] == links
    l.act("Developer", links={**links, "delivery": "work:v2"})
    assert l.board()[card]["links"]["delivery"] == "work:v2"


@pytest.mark.parametrize("key,reading", [("available_mib", 1), ("disk_mib", 1), ("cpu_percent", 99)])
def test_global_pressure_does_not_consume_slots(tmp_path, key, reading):
    l = Lab(tmp_path)
    card = l.create()
    l.metrics[key] = reading
    l.engine.tick()
    assert not l.pending and l.board()[card]["eligible"]
    with l.store.transaction(read=True) as tx:
        assert not slots(tx, l.project)
        assert tx.one("SELECT * FROM events WHERE kind='admission.refused'")["details"][key] == reading


def test_mixed_misses_and_pause(tmp_path):
    l = Lab(tmp_path, schedules={k: dict(cron="* * * * *", agent=k) for k in ("QA", "Architect")})
    with l.store.transaction() as tx:
        tx.set_option("settings", Settings(miss_limit=2).model_dump())
    l.metrics["available_mib"] = 1
    l.t = 60
    l.engine.tick()
    with l.store.transaction(read=True) as tx:
        assert tx.option("triage-repair")
        assert len(tx.all("SELECT * FROM occurrences WHERE outcome='skipped'")) == 2
    l.operator("pause")
    l.metrics["available_mib"] = 2048
    l.t = 360
    l.engine.tick()
    assert not l.pending
    l.operator("resume")
    l.engine.tick()
    assert not l.pending
    l.t = 420
    l.engine.tick()
    assert len(l.pending) == 1


def test_only_project_or_worker_schedules():
    for role in ["ProjectManager", "Technician", "Merger"]:
        with pytest.raises(Error):
            Project.parse(project(schedules=dict(job=dict(agent=role, cron="* * * * *"))))
