import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from random import Random

import pytest

from galere import github, runtime, workspace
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
    lab = Lab(tmp_path, slots=2)
    a, b = lab.create(), lab.create(priority=9)
    lab.engine.tick()
    assert len(lab.pending) == 2
    lab.operator("card.dependencies", card=b, dependencies=[a])
    assert lab.board()[a]["effective"] == 9
    with pytest.raises(Error, match="cycle"):
        lab.operator("card.dependencies", card=a, dependencies=[b])
    assert not lab.board()[a]["dependencies"]
    live = {r["card"]: k for k, r in lab.pending.items()}
    lab.reply(live[b])
    lab.engine.tick()
    assert lab.board()[b]["waiting"] == [a] and lab.board()[b]["node"] == "review"
    assert len(lab.pending) == 1
    lab.act("Developer")
    lab.act("Reviewer", "accept")
    assert lab.board()[a]["phase"] == "approval"
    assert lab.active("Reviewer")["card"] == b
    lab.act("Reviewer", "accept")
    with pytest.raises(Error, match="verified pull request approvals"):
        lab.operator("card.accept", card=b, delivery=True)
    lab.operator("card.accept", card=b)
    lab.engine.tick()
    assert lab.board()[b]["waiting"] and not lab.pending
    lab.operator("card.accept", card=a)
    lab.operator("card.close", card=a)
    lab.engine.tick()
    assert not lab.board()[b]["waiting"] and lab.operator("card.close", card=b)


def test_one_closed_prerequisite_can_be_combined_with_a_stack(tmp_path):
    lab = Lab(tmp_path)
    a, b = lab.create(), lab.create()
    task = lab.create(dependencies=[a, b], require_closed=[b], priority=10)
    assert lab.board()[a]["effective"] == lab.board()[b]["effective"] == 10
    lab.engine.tick()
    for card in (a, b):
        assert lab.active("Developer")["card"] == card
        lab.act("Developer")
        lab.act("Reviewer", "accept")
    assert not lab.pending and lab.board()[task]["waiting"] == [b]
    lab.operator("card.edit", card=task, require_closed=[a])
    assert lab.board()[task]["waiting"] == [a]
    lab.operator("card.restart", card=task)
    workspace.clean(lab.store)
    lab.engine.tick()
    assert not lab.pending and lab.board()[task]["require_closed"] == [a]
    lab.operator("card.accept", card=a)
    lab.operator("card.close", card=a)
    lab.engine.tick()
    assert lab.board()[b]["phase"] == "approval"
    assert lab.active("Developer")["card"] == task
    lab.operator("card.dependencies", card=task, dependencies=[a, b], require_closed=[b])
    lab.act("Developer")
    assert not lab.pending and lab.board()[task]["node"] == "review"
    lab.tool("dependencies", card=task, dependencies=[a, b], require_closed=[])
    lab.engine.tick()
    assert lab.active("Reviewer")["card"] == task


def test_closure_rules_are_atomic_and_retired_with_their_edges(tmp_path):
    lab = Lab(tmp_path)
    a, b = lab.create(), lab.create()
    task = lab.create(dependencies=[a], require_closed=[a])
    for invalid in (None, True, a, [b], [{"id": a}]):
        with pytest.raises(Error, match="require_closed"):
            lab.operator("card.edit", card=task, require_closed=invalid, title="Discard this")
    with pytest.raises(Error, match="cycle"):
        lab.tool("dependencies", card=a, dependencies=[task], require_closed=[task])
    assert lab.board()[task]["title"] == "Task" and lab.board()[task]["require_closed"] == [a]
    assert not lab.board()[a]["dependencies"] and not lab.board()[a]["require_closed"]
    lab.operator("card.edit", card=task, dependencies=[b])
    lab.operator("card.edit", card=task, dependencies=[a, b])
    assert not lab.board()[task]["require_closed"]
    lab.operator("card.edit", card=task, require_closed=[a, b])
    lab.operator("card.delete", card=a)
    assert lab.board()[task]["dependencies"] == lab.board()[task]["require_closed"] == [b]
    lab.operator("card.delete", card=task)
    with lab.store.transaction(read=True) as tx:
        assert not tx.one("SELECT 1 FROM options WHERE name LIKE 'require-closed-%'")


def test_transitive_inheritance_and_replacing_edges(tmp_path):
    lab = Lab(tmp_path)
    other = lab.create(priority=50)
    first = lab.create()
    second = lab.create(dependencies=[first])
    third = lab.create(dependencies=[second], priority=100)
    assert lab.board()[first]["effective"] == 100
    with pytest.raises(Error, match="cycle"):
        lab.operator("card.dependencies", card=first, dependencies=[third])
    lab.engine.tick()
    assert lab.active("Developer")["card"] == first
    lab.operator("card.dependencies", card=third, dependencies=[other])
    assert lab.board()[first]["effective"] == 0
    assert lab.board()[other]["effective"] == 100
    lab.operator("card.park", card=third)
    assert lab.board()[other]["effective"] == 50


def test_project_priority_draws_again_for_each_card(tmp_path, monkeypatch):
    lab = Lab(tmp_path, slots=2, priority=9)
    other = lab.service.projects.create(project(name="B", slots=2), paused=False)
    low = lab.create()
    high = lab.create(priority=10)
    lab.create(priority=-1)
    first, second = (
        lab.service.operator("card.create", dict(project=other, title=str(i), links={"task": "work:t"}))
        for i in range(2)
    )

    # Exercise both sides of the 9:1 boundary with the real weighted sampler.
    # A third draw for the full project must still let B take its remaining slot.
    rng = Random()
    rng.random = iter([0.90, 0.899, 0.5, 0.1, 0.5, 0.5]).__next__
    monkeypatch.setattr("galere.scheduler.choices", rng.choices)
    lab.engine.dispatch()
    assert [r["card"] for r in lab.pending.values()] == [first, high, low, second]


@pytest.mark.parametrize("limit, total", [(0, 3), (2, 2)])
def test_project_slots_under_parallel_pulses(tmp_path, limit, total):
    lab = Lab(tmp_path)
    if limit:
        lab.operator("settings", settings={"global_slots": limit})
    other = lab.service.projects.create(project(name="B", slots=2), paused=False)
    for p in (lab.project, other):
        for i in range(5):
            lab.service.operator(
                "card.create", dict(project=p, title=str(i), links={"task": "work:t"}, priority=i)
            )
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: Scheduler(lab.store, lab, probe=lambda: lab.metrics).dispatch(), range(4)))
    with lab.store.transaction(read=True) as tx:
        assert slots(tx) == len(lab.pending) == total
        for project_id, capacity in ((lab.project, 1), (other, 2)):
            used = slots(tx, project_id)
            assert used <= capacity
            priorities = sorted(
                tx.card(r["card"])["priority"] for r in lab.pending.values() if r["project"] == project_id
            )
            assert priorities == list(range(5 - used, 5))


def test_global_slots_upgrade_and_live_changes(tmp_path):
    lab = Lab(tmp_path, slots=3)
    saved = Settings(cpu_percent=85).model_dump(exclude={"global_slots"})
    with lab.store.transaction() as tx:
        tx.set_option("settings", saved)
    current = lab.service.read("overview", {})["settings"]
    assert current == {**saved, "global_slots": 0}
    for invalid in (-1, 1.5, True):
        with pytest.raises(Error):
            lab.operator("settings", settings={**current, "global_slots": invalid})
    for _ in range(3):
        lab.create()
    lab.operator("settings", expected=current, settings={**current, "global_slots": 2})
    lab.engine.dispatch()
    first, second = lab.pending
    lab.operator("settings", settings={**current, "global_slots": 1})
    lab.boot()
    lab.engine.tick()
    assert set(lab.pending) == {first, second}
    lab.reply(first, "blocked")
    lab.engine.tick()
    assert list(lab.pending) == [second]
    lab.operator("settings", settings=current)
    lab.engine.dispatch()
    assert len(lab.pending) == 2 and second in lab.pending


@pytest.mark.parametrize("local_first", [False, True])
def test_global_slots_include_standalone_worker(tmp_path, local_first):
    lab = Lab(tmp_path)
    lab.operator("settings", settings={"global_slots": 1})
    lab.create()
    # The foreground CLI owns local reservations outside the Lab launch queue.
    cli = Scheduler(lab.store, runtime.Processes(lab.store), probe=lambda: lab.metrics)
    if local_first:
        cli.reserve_local("First")
        assert lab.engine.reserve_next(lab.project) is None
    else:
        assert lab.engine.reserve_next(lab.project)
        with pytest.raises(Error, match="global Worker slots"):
            cli.reserve_local("Second")
    view = lab.service.read("overview", {})
    assert view["global_used"] == 1
    assert view["project"]["used"] == (0 if local_first else 1)

    lab.operator("settings", settings={"global_slots": 0})
    if local_first:
        assert lab.engine.reserve_next(lab.project)
    else:
        cli.reserve_local("Second")
    with pytest.raises(Error, match="in progress"):
        cli.reserve_local("Third")
    view = lab.service.read("overview", {})
    assert view["global_used"] == 2 and view["project"]["used"] == 1


def test_global_slots_shared_by_jobs_and_cards_across_projects(tmp_path):
    jobs = {"check": dict(agent="Reviewer", cron="* * * * *")}
    lab = Lab(tmp_path)
    other = lab.service.projects.create(project(name="B", schedules=jobs), paused=False)
    lab.operator("settings", settings={"global_slots": 1})
    card = lab.create()
    reserved = lab.engine.reserve_next(lab.project)
    assert not lab.engine.now(other, "check")
    lab.engine.launch(reserved)
    lab.operator("pause")
    lab.t = 60
    lab.engine.tick()
    with lab.store.transaction(read=True) as tx:
        assert (
            tx.all("SELECT outcome,reason FROM occurrences WHERE project=?", other)
            == [{"outcome": "skipped", "reason": "global_slots"}] * 2
        )
    lab.reply(reserved["request"])
    lab.engine.reconcile()
    lab.t += 1
    assert lab.engine.now(other, "check")
    lab.service.projects.pause(lab.project, False)
    lab.engine.dispatch()
    assert len(lab.pending) == 1 and lab.active("Reviewer")["project"] == other
    lab.act("Reviewer")
    assert lab.active("Reviewer")["card"] == card


@pytest.mark.parametrize("action", ["take", "restart", "park", "delete"])
def test_late_result_does_not_advance(tmp_path, action):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    dev = lab.active("Developer")
    lab.operator("card." + action, card=card)
    lab.reply(dev["request"])
    lab.engine.reconcile()
    assert not complete(lab.store, dev["request"], lab.completed[dev["request"]])
    assert not lab.pending
    with lab.store.transaction(read=True) as tx:
        assert not tx.one("SELECT seq FROM events WHERE kind='result.applied'")
        assert slots(tx, lab.project) == 0
    if action == "delete":
        assert not lab.board()
    else:
        assert lab.board()[card]["node"] == "develop"


def test_take_and_dialogue_freeze_until_release(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    session = lab.active("Developer")["session"]
    lab.operator("card.take", card=card)
    lab.operator("say", card=card, session=session, text="Discuss")
    lab.act("Developer")
    chat = lab.active("Developer")
    assert chat["purpose"] == "dialogue" and chat["session"] == session
    with pytest.raises(Error):
        lab.operator("card.release", card=card)
    lab.act("Developer", raw="Let us discuss this.")
    assert not lab.pending and lab.board()[card]["hold"] == "controlled"
    lab.boot()
    lab.engine.tick()
    assert not lab.pending
    lab.operator("card.release", card=card)
    lab.engine.tick()
    assert lab.active("Developer")["session"] == session
    assert lab.active("Developer")["purpose"] == "resend"
    lab.act("Developer")
    assert lab.active("Reviewer")


def test_park_reuses_history_restart_clears_all_sessions(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    dev = lab.active("Developer")
    folder = workspace.directory(lab.store, dev)
    folder.mkdir(parents=True)
    (folder / "test").write_text("temporary")
    lab.act("Developer", memory="Prefer the fast unit suite.")
    review = lab.active("Reviewer")
    other = workspace.directory(lab.store, review)
    other.mkdir()
    assert other != folder
    lab.operator("card.park", card=card)
    workspace.clean(lab.store)
    assert folder.exists()
    lab.engine.reconcile()
    workspace.clean(lab.store)
    assert not folder.exists() and not other.exists()
    lab.operator("card.unpark", card=card)
    lab.engine.tick()
    assert lab.active("Reviewer")["session"] == review["session"]
    lab.operator("card.restart", card=card)
    lab.engine.reconcile()
    workspace.clean(lab.store)
    lab.engine.tick()
    assert lab.active("Developer")["session"] != dev["session"]
    assert "Prefer the fast unit suite" in lab.trace[-1]["prompt"]
    with lab.store.transaction(read=True) as tx:
        assert len(tx.all("SELECT * FROM sessions WHERE card=?", card)) == 1
        assert len(tx.all("SELECT * FROM runs WHERE card=?", card)) == 4


def test_pipeline_includes_worker_settings_and_restart_uses_latest(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()

    def customize(cfg):
        cfg["workers"]["Tester"] = {"role": "Custom"}
        cfg["steps"]["develop"]["worker"] = "Tester"
        cfg["workers"]["Reviewer"].update(prompt="Fresh instructions.", model="test-model", effort="low")

    change(lab, customize)
    lab.act("Developer")
    r = lab.active("Reviewer")
    assert r["config"]["model"] == "test"
    assert "Fresh instructions." not in lab.trace[-1]["prompt"]
    lab.operator("card.restart", card=card)
    lab.engine.reconcile()
    workspace.clean(lab.store)
    lab.engine.tick()
    assert lab.active("Tester")["card"] == card
    lab.act("Tester")
    assert lab.active("Reviewer")["config"]["model"] == "test-model"
    assert "Fresh instructions." in lab.trace[-1]["prompt"]


def test_deleted_worker_remains_available_until_explicit_technician_repair(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()

    def remove(cfg):
        cfg["workers"]["Tester"] = {"role": "Custom"}
        cfg["steps"]["review"]["worker"] = "Tester"
        cfg["steps"]["verify_goal"]["worker"] = "Tester"
        del cfg["workers"]["Reviewer"]

    change(lab, remove)
    lab.act("Developer")
    assert lab.active("Reviewer")["card"] == card
    lab.operator("card.terminate", card=card)
    lab.engine.reconcile()
    assert lab.board()[card]["phase"] == "stalled" and not lab.pending
    with lab.store.transaction() as tx:
        tx.execute("INSERT INTO profiles VALUES('tech','Technician','',1)")
        tech = tx.one("SELECT * FROM profiles WHERE role='Technician'")
    data = {"project": lab.project, "card": card, "pipeline": "develop", "worker": "Tester"}
    lab.service.staff(tech, "repair", data)
    lab.engine.dispatch()
    assert lab.active("Tester")
    with pytest.raises(Error):
        lab.service.staff(tech, "intervention", {"title": "Help"})
    lab.service.staff(tech, "terminate", {"run": lab.active("Tester")["id"]})
    lab.engine.reconcile()
    assert lab.board()[card]["phase"] == "stalled"
    topic = lab.service.staff(
        tech,
        "forum.create",
        {"title": "Recovery", "body": "Needs a local fix", "mentions": ["RepairService"]},
    )
    with lab.store.transaction(read=True) as tx:
        assert tx.one("SELECT body FROM forum_posts WHERE topic=?", topic)["body"] == "Needs a local fix"


def test_retries_stop_and_no_cross_invocation_reply(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    first = lab.active("Developer")
    lab.pending.clear()
    lab.engine.tick()
    for _ in range(2):
        r = lab.active("Developer")
        assert r["purpose"] == "resend" and r["session"] == first["session"]
        lab.act("Developer", raw='{"request":"stale","status":"ready"}')
    assert lab.board()[card]["phase"] == "stalled" and not lab.pending
    with lab.store.transaction(read=True) as tx:
        assert tx.one("SELECT 1 FROM forum_deliveries WHERE member='Technician' AND run IS NULL")
        assert len(tx.all("SELECT * FROM runs")) == 3


def test_retry_after_model_error_can_complete_a_review_that_never_started(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    lab.act("Developer", links={"task": "work:X", "delivery": "work:v1"})
    first = lab.active("Reviewer")
    for _ in range(3):
        run = lab.active("Reviewer")
        lab.pending.pop(run["request"])
        complete(lab.store, run["request"], error="Codex could not use this model.")
        lab.engine.tick(timers=False)
    assert lab.board()[card]["phase"] == "stalled"
    change(lab, lambda cfg: cfg["workers"]["Reviewer"].update(model="example-6.3-review"))
    lab.operator("card.retry", card=card)
    lab.engine.tick(timers=False)
    retry = lab.active("Reviewer")
    assert retry["session"] == first["session"] and retry["purpose"] == "resend"
    assert retry["config"]["model"] == first["config"]["model"] == "test"
    prompt = next(x["prompt"] for x in lab.trace if x.get("request") == retry["request"])
    assert "starting the assigned step if it never ran" in prompt
    assert "never duplicate comments, reviews" in prompt
    assert "work:v1" in prompt
    lab.act("Reviewer", "accept")
    assert lab.board()[card]["phase"] == "approval"


def test_reviewer_rework_preserves_then_replaces_links(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    links = {"task": "work:X", "delivery": "work:v1"}
    first = lab.act("Developer", links=links)
    lab.act("Reviewer", raw="bad")
    assert lab.active("Reviewer")["context"]["links"] == links
    lab.act("Reviewer", "decline")
    assert lab.active("Developer")["session"] == first["session"]
    assert lab.active("Developer")["context"]["links"] == links
    lab.act("Developer", links={**links, "delivery": "work:v2"})
    assert lab.board()[card]["links"]["delivery"] == "work:v2"


@pytest.mark.parametrize("key,reading", [("available_mib", 1), ("disk_mib", 1), ("cpu_percent", 99)])
def test_global_pressure_does_not_consume_slots(tmp_path, key, reading):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.metrics[key] = reading
    lab.engine.tick()
    assert not lab.pending and lab.board()[card]["eligible"]
    with lab.store.transaction(read=True) as tx:
        assert not slots(tx, lab.project)
        assert tx.one("SELECT * FROM events WHERE kind='admission.refused'")["details"][key] == reading


def waiting_workspace(lab):
    card = lab.create()
    lab.engine.tick()
    folder = workspace.directory(lab.store, lab.active("Developer"))
    folder.mkdir(parents=True)
    lab.act("Developer")
    lab.act("Reviewer", "accept")
    (folder / "artifact").write_text("temporary")
    return card, folder


def test_disk_pressure_parks_oldest_wait_one_at_a_time_and_preserves_approval(tmp_path):
    lab = Lab(tmp_path)
    first, first_dir = waiting_workspace(lab)
    lab.t += 60
    second, second_dir = waiting_workspace(lab)
    before = lab.board()[first]
    with lab.store.transaction() as tx:
        tx.set_option("settings", Settings(disk_mib=100).model_dump())
        sessions = tx.all("SELECT * FROM sessions WHERE card=? ORDER BY id", first)
    lab.metrics["disk_mib"] = 99
    lab.t = 7 * 86400 - 1
    lab.engine.tick()
    assert first_dir.exists()
    lab.t += 61
    lab.metrics.update(disk_mib=100, available_mib=1)
    lab.engine.tick()
    assert first_dir.exists() and second_dir.exists()
    lab.metrics["disk_mib"] = 99
    lab.engine.tick()
    assert not first_dir.parent.exists() and second_dir.exists()
    assert lab.board()[first]["hold"] == "parked" and not lab.board()[second]["hold"]
    lab.boot()
    lab.metrics["disk_mib"] = 100
    lab.engine.tick()
    assert second_dir.exists()
    with lab.store.transaction(read=True) as tx:
        assert tx.all("SELECT * FROM sessions WHERE card=? ORDER BY id", first) == sessions
        assert (
            tx.one("SELECT actor FROM events WHERE kind='card.park' AND card=?", first)["actor"]
            == "scheduler"
        )
        assert tx.one("SELECT 1 FROM events WHERE kind='workspace.cleaned' AND card=?", first)
    notices = lab.service.read("overview", {})["notices"]
    assert any(n["card"] == first and "Low disk space" in n["title"] for n in notices)
    lab.operator("card.unpark", card=first)
    after = lab.board()[first]
    for key in ("phase", "snapshot", "links", "generation", "hold"):
        assert after[key] == before[key]
    assert [n["kind"] for n in lab.service.read("overview", {})["notices"] if n["card"] == first] == [
        "approval"
    ]
    lab.metrics["disk_mib"] = 99
    lab.engine.tick()
    assert not second_dir.exists() and not lab.board()[first]["hold"]


def test_disk_pressure_skips_controlled_active_paused_recent_and_linked_workspaces(tmp_path):
    lab = Lab(tmp_path)
    held, held_dir = waiting_workspace(lab)
    lab.operator("card.take", card=held)
    linked, linked_dir = waiting_workspace(lab)
    linked_dir.parent.rename(tmp_path / "elsewhere")
    linked_dir.parent.symlink_to(tmp_path / "elsewhere")
    recent, recent_dir = waiting_workspace(lab)
    active = lab.create()
    lab.engine.tick()
    run = lab.active("Developer")
    active_dir = workspace.directory(lab.store, run)
    active_dir.mkdir(parents=True)
    lab.t += 8 * 86400
    lab.operator("card.edit", card=recent, title="Still reviewing")
    lab.metrics["disk_mib"] = 1
    lab.engine.tick()
    assert lab.active("Developer")["card"] == active
    assert lab.board()[held]["hold"] == "controlled"
    assert not lab.board()[linked]["hold"] and not lab.board()[recent]["hold"]
    assert all(path.exists() for path in (held_dir, linked_dir, recent_dir, active_dir))
    lab.act("Developer", "blocked")
    lab.t += 7 * 86400
    lab.operator("pause")
    lab.engine.tick()
    assert active_dir.exists() and recent_dir.exists()
    assert not lab.board()[active]["hold"] and not lab.board()[recent]["hold"]


def test_pulse_rechecks_free_space_after_cleanup_before_starting_work(tmp_path, monkeypatch):
    lab = Lab(tmp_path / "plugin-data/galere")
    first, folder = waiting_workspace(lab)
    lab.t += 7 * 86400
    queued = lab.create()
    with lab.store.transaction() as tx:
        tx.set_option("cron", {"enabled": True})
    monkeypatch.setattr(runtime, "engine", lambda store: lab.engine)
    monkeypatch.setattr(runtime, "_codex_quota", lambda store: None)
    monkeypatch.setattr(runtime.profiles, "refresh_idle", lambda store: None)
    lab.engine.probe = lambda: dict(lab.metrics, disk_mib=1 if folder.exists() else 3000)
    runtime.pulse(lab.store)
    assert lab.board()[first]["hold"] == "parked"
    assert lab.active("Developer")["card"] == queued


def test_disk_parking_retries_failed_cleanup_after_restart(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    card, folder = waiting_workspace(lab)
    lab.metrics["disk_mib"] = 0
    lab.t += 7 * 86400
    with lab.store.transaction() as tx:
        tx.set_option("settings", Settings(disk_mib=0).model_dump())
    lab.engine.tick()
    assert not lab.board()[card]["hold"]
    with lab.store.transaction() as tx:
        tx.set_option("settings", Settings().model_dump())

    def unavailable(path):
        raise OSError("Temporary failure")

    with monkeypatch.context() as m:
        m.setattr(workspace, "_remove", unavailable)
        lab.engine.tick()
    assert folder.exists() and lab.board()[card]["hold"] == "parked"
    lab.boot()
    workspace.clean(lab.store)
    lab.engine.tick()
    assert not folder.exists()
    with lab.store.transaction(read=True) as tx:
        assert not tx.one("SELECT 1 FROM cleanup")
        assert len(tx.all("SELECT 1 FROM events WHERE kind='card.park'")) == 1


def test_mixed_misses_and_pause(tmp_path):
    lab = Lab(tmp_path, schedules={k: dict(cron="* * * * *", agent=k) for k in ("Reviewer", "Architect")})
    with lab.store.transaction() as tx:
        tx.set_option("settings", Settings(miss_limit=2).model_dump())
    lab.metrics["available_mib"] = 1
    lab.t = 60
    lab.engine.tick()
    with lab.store.transaction(read=True) as tx:
        assert tx.one("SELECT 1 FROM forum_deliveries WHERE member='RepairService' AND run IS NULL")
        assert len(tx.all("SELECT * FROM occurrences WHERE outcome='skipped'")) == 2
    lab.operator("pause")
    lab.metrics["available_mib"] = 2048
    lab.t = 360
    lab.engine.tick()
    assert not lab.pending
    lab.service.projects.pause(lab.project, False)
    lab.engine.tick()
    assert not lab.pending
    lab.t = 420
    lab.engine.tick()
    assert len(lab.pending) == 1


def test_staff_obey_machine_limits_without_consuming_project_slots(tmp_path):
    lab = Lab(tmp_path, schedules=dict(intake=dict(cron="* * * * *", agent="GitHubManager")))
    lab.create()
    lab.engine.tick()
    assert lab.active("Developer")
    with lab.store.transaction() as tx:
        tx.execute("INSERT INTO profiles VALUES('repair','RepairService','',1)")
        tx.set_option("settings", Settings(miss_limit=2, global_slots=1).model_dump())
    lab.metrics["available_mib"] = 16
    for lab.t in (60, 120):
        lab.engine.tick()
    assert len(lab.pending) == 1
    with lab.store.transaction(read=True) as tx:
        assert tx.one("SELECT 1 FROM forum_deliveries WHERE member='RepairService' AND run IS NULL")
        assert len(tx.all("SELECT * FROM occurrences WHERE reason='memory'")) == 2
    lab.metrics["available_mib"] = 8192
    lab.t = 125
    lab.engine.tick()
    assert lab.active("RepairService") and len(lab.pending) == 2
    lab.t = 180
    lab.engine.tick()
    assert lab.active("GitHubManager") and len(lab.pending) == 3
    with lab.store.transaction(read=True) as tx:
        assert slots(tx) == slots(tx, lab.project) == 1 and slots(tx, "") == 0
        assert not tx.one("SELECT 1 FROM forum_deliveries WHERE member='RepairService' AND run IS NULL")


def test_only_project_or_worker_schedules():
    for role in ["ProjectManager", "Technician", "MergeQueue"]:
        with pytest.raises(Error):
            Project.parse(project(schedules=dict(job=dict(agent=role, cron="* * * * *"))))


def test_operator_can_withdraw_waiting_input_while_paused(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    session = lab.active("Developer")["session"]
    lab.operator("card.take", card=card)
    lab.operator("pause")
    lab.operator("say", card=card, session=session, text="Discuss")
    lab.act("Developer")
    detail = lab.service.read("detail", {"card": card})
    message = detail["queued"][0]["id"]
    with pytest.raises(Error, match="queued"):
        lab.operator("card.release", card=card)
    lab.operator("discard", card=card, message=message)
    with pytest.raises(Error, match="already"):
        lab.operator("discard", card=card, message=message)
    lab.operator("card.release", card=card)
    lab.service.projects.pause(lab.project, False)
    lab.engine.tick()
    assert lab.active("Developer")["purpose"] == "resend"


def test_pytest_reclaims_only_its_own_idle_scratch(tmp_path):
    checkout = tmp_path / "checkout"
    tests = checkout / "tests"
    tests.mkdir(parents=True)
    shutil.copy(Path(__file__).with_name("conftest.py"), tests)
    (tests / "test_example.py").write_text("""
import os, tempfile, time
from pathlib import Path

def test_example(tmp_path):
    work = Path(tempfile.gettempdir())
    assert tmp_path.is_relative_to(work)
    assert all(Path(os.environ[k]) == work for k in ("TMPDIR", "TMP", "TEMP"))
    data = tmp_path / "data"
    assert not data.exists()
    data.write_bytes(b"x" * 1048576)
    if os.environ["CASE"] == "wait":
        (tmp_path / "linked").hardlink_to(Path("saved/inputs"))
        (tmp_path / "link").symlink_to(Path("saved").resolve(), target_is_directory=True)
        tmp_path.chmod(0o555)
        (work.parent / "diagnostic.log").write_text("keep")
        Path("ready").write_text(str(data))
        time.sleep(60)
    assert os.environ["CASE"] != "fail", "preserve this diagnosis"
""")
    root = tmp_path / ".galere-tests"
    unrelated = root / "run-checkout"
    root.mkdir(mode=0o700)
    unrelated.mkdir()
    (unrelated / "notes").touch()
    outside = tmp_path / "outside"
    (outside / ".galere-pytest-work").mkdir(parents=True)
    (root / "run-link").symlink_to(outside)
    saved = checkout / "saved"
    saved.mkdir()
    original = saved / "inputs"
    original.write_text("shared data")
    original.chmod(0o444)
    saved.chmod(0o555)
    args = [sys.executable, "-m", "pytest", "-q"]

    def options(case):
        outer = tmp_path / case
        outer.mkdir()
        return dict(
            cwd=checkout,
            env=dict(
                os.environ,
                CASE=case,
                TMPDIR=str(outer),
                PYTHONPATH=str(Path(__file__).resolve().parents[1]),
                PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
            ),
        )

    with subprocess.Popen(args, **options("wait")) as active:
        try:
            ready = checkout / "ready"
            deadline = time.monotonic() + 15
            while not ready.exists() or not ready.stat().st_size:
                assert active.poll() is None and time.monotonic() < deadline
                time.sleep(0.05)
            data = Path(ready.read_text())
            assert data.is_relative_to(root)
            failed = subprocess.run(args + ["--junitxml=result.xml"], timeout=30, **options("fail"))
            assert failed.returncode == 1
            assert "preserve this diagnosis" in (checkout / "result.xml").read_text()
            assert list(root.rglob("data")) == [data]
            assert data.stat().st_size == 1048576
        finally:
            active.kill()

    assert data.exists()
    assert data.parent.stat().st_mode & 0o777 == 0o555
    (log,) = root.glob("run-*/diagnostic.log")
    subprocess.run(args + ["--collect-only"], check=True, timeout=30, **options("recover"))
    assert list(log.parent.iterdir()) == [log]
    assert log.read_text() == "keep"
    assert saved.stat().st_mode & 0o777 == 0o555
    assert original.stat().st_mode & 0o777 == 0o444
    assert original.read_text() == "shared data"
    saved.chmod(0o755)
    subprocess.run(args, check=True, timeout=30, **options("pass"))
    assert set(root.iterdir()) == {unrelated, root / "run-link", log.parent}
    assert (unrelated / "notes").exists()
    assert (outside / ".galere-pytest-work").is_dir()
    subprocess.run(args + ["--basetemp=../outside"], check=True, timeout=30, **options("explicit"))
    assert (outside / ".galere-pytest-work").is_dir()
    assert not list((outside / ".galere-tests").iterdir())
    for case in ("wait", "fail", "recover", "pass", "explicit"):
        assert not list((tmp_path / case).iterdir())


def test_worker_pytest_files_follow_the_card_through_park_and_close(tmp_path, monkeypatch):
    from .test_codex import repo

    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "unrelated").touch()
    for name in ("TMPDIR", "TMP", "TEMP"):
        monkeypatch.setenv(name, str(shared))
    lab = Lab(tmp_path / "store", slots=2)
    original = repo(tmp_path / "remote")

    def fixture(run):
        grants = {"demo/project": "fixture"}
        with github.cli_environment(grants, run["config"]["identity"]) as access:
            folder, env, repos = workspace.prepare(lab.store, run, access, remote=lambda _: original)
            checkout = folder / repos[0]["directory"]
            (checkout / "test_tmp.py").write_text(
                "from pathlib import Path\n"
                "def test_fixture(tmp_path):\n"
                "    Path('location').write_text(str(tmp_path))\n"
            )
            subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=checkout, env=env, check=True)
        path = Path((checkout / "location").read_text())
        assert path.is_dir() and path.is_relative_to(folder / ".tmp")
        assert all(env[name] == str(folder / ".tmp") for name in ("TMPDIR", "TMP", "TEMP"))
        return path

    first = lab.create()
    lab.engine.tick()
    developer = fixture(lab.active("Developer"))
    lab.act("Developer")
    reviewer = fixture(lab.active("Reviewer"))
    second = lab.create()
    lab.engine.tick()
    second_run = lab.active("Developer")
    active = fixture(second_run)

    lab.operator("card.park", card=first)
    lab.engine.reconcile()
    workspace.clean(lab.store)
    assert not developer.exists() and not reviewer.exists()
    assert active.is_dir()
    # Save the second card's fixtures during review, then restore them to test closure.
    saved = tmp_path / "saved"
    second_folder = workspace.directory(lab.store, second_run)
    second_folder.rename(saved)
    lab.act("Developer")
    lab.act("Reviewer", "accept")
    saved.rename(second_folder)
    assert active.is_dir()
    lab.operator("card.accept", card=second)
    lab.operator("card.close", card=second)
    workspace.clean(lab.store)
    assert not active.exists()
    assert os.environ["TMPDIR"] == str(shared)
    assert list(shared.iterdir()) == [shared / "unrelated"]


def test_worker_temp_cannot_redirect_to_another_folder(tmp_path):
    lab = Lab(tmp_path / "store")
    lab.create()
    lab.engine.tick()
    run = lab.active("Developer")
    folder = workspace.directory(lab.store, run)
    folder.mkdir(parents=True)
    (folder / ".tmp").symlink_to(tmp_path, target_is_directory=True)
    grants = {"demo/project": "fixture"}
    with github.cli_environment(grants, run["config"]["identity"]) as access:
        with pytest.raises(Error, match="symbolic link"):
            workspace.prepare(lab.store, run, access, remote=lambda _: "unused")


def test_closed_card_releases_read_only_fixtures_without_changing_active_work(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    closed = workspace.directory(lab.store, lab.active("Developer")).parent
    lab.act("Developer")
    lab.act("Reviewer", "accept")
    lab.operator("card.accept", card=card)
    lab.operator("card.close", card=card)
    active = lab.create()
    lab.engine.tick()
    assert lab.active("Developer")["card"] == active
    live = workspace.directory(lab.store, lab.active("Developer")) / "unchanged"
    live.mkdir(parents=True)
    original = live / "inputs"
    original.write_text("shared data")
    original.chmod(0o444)
    live.chmod(0o555)
    try:
        for worker in ("Developer", "Reviewer"):
            results = closed / worker / "benchmark" / "results"
            results.mkdir(parents=True)
            (results / "link").symlink_to(live, target_is_directory=True)
            (results / "inputs").hardlink_to(original)
            results.chmod(0o555)
            results.parent.chmod(0o555)
        workspace.clean(lab.store)
        assert not closed.exists()
        assert live.stat().st_mode & 0o777 == 0o555
        assert original.stat().st_mode & 0o777 == 0o444
        assert original.read_text() == "shared data"
        with lab.store.transaction(read=True) as tx:
            assert not tx.all("SELECT * FROM cleanup")
            assert not tx.one("SELECT 1 FROM forum_deliveries WHERE member='Technician' AND run IS NULL")
            assert tx.one("SELECT 1 FROM events WHERE kind='workspace.cleaned' AND card=?", card)
    finally:
        live.chmod(0o755)
        for results in closed.glob("*/benchmark/results"):
            results.parent.chmod(0o755)
            results.chmod(0o755)


def test_cleanup_failure_does_not_hold_other_cards(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    a = lab.create()
    b = lab.create()
    for c in (a, b):
        folder = lab.store.root / "work/cards" / c
        folder.mkdir(parents=True)
        lab.operator("card.restart", card=c)
    original = Path.rmdir

    def fail_one(path):
        if path.name == a:
            raise PermissionError("Test failure")
        original(path)

    with monkeypatch.context() as m:
        m.setattr(Path, "rmdir", fail_one)
        workspace.clean(lab.store)
        workspace.clean(lab.store)
    lab.engine.tick()
    assert lab.active("Developer")["card"] == b
    with lab.store.transaction(read=True) as tx:
        assert tx.one("SELECT 1 FROM forum_deliveries WHERE member='Technician' AND run IS NULL")
        assert len(tx.all("SELECT 1 FROM events WHERE kind='workspace.cleanup_failed'")) == 1
        topic = tx.one("SELECT title FROM forum_topics WHERE card=? AND project=?", a, lab.project)
        assert topic and a not in topic["title"]
    workspace.clean(lab.store)
    with lab.store.transaction(read=True) as tx:
        assert not tx.all("SELECT 1 FROM cleanup")
    assert not list((lab.store.root / "work/cards").iterdir())


def test_workspace_aliases_must_be_unique():
    with pytest.raises(Error, match="checkout directory"):
        Project.parse(
            project(
                resources=[
                    dict(type="github_repository", name="org/repo--a"),
                    dict(type="github_repository", name="org--repo/a"),
                ]
            )
        )


@pytest.mark.parametrize("value", ["relative", "~/work", "/", "/folder/../other", "/bad\x00name"])
def test_workspace_requires_absolute_folder(value):
    with pytest.raises(Error, match="absolute project scratch"):
        Project.parse(project(project_scratch_directory=value))


@pytest.mark.parametrize("custom", [True, False])
def test_workspace_follows_card_through_edits_reboot_and_park(tmp_path, custom):
    from galere import documents
    from galere.projects import History

    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    lab = Lab(tmp_path / "data", project_scratch_directory=str(first) if custom else "")
    files = History(lab.store, lab.project).files()
    assert documents.parse(files)["project_scratch_directory"] == (str(first) if custom else "")
    assert "project_scratch_directory" not in files["workflow"]
    card = lab.create()
    lab.engine.tick()
    dev = lab.active("Developer")
    folder = workspace.directory(lab.store, dev)
    root = first if custom else lab.store.root / "work"
    assert folder == root / "cards" / card / "Developer"
    folder.mkdir(parents=True)
    (folder / "test").write_text("temporary")
    change(lab, lambda cfg: cfg.update(project_scratch_directory=str(second)))
    lab.boot()
    lab.act("Developer")
    review = lab.active("Reviewer")
    assert workspace.directory(lab.store, review) == folder.parent / "Reviewer"
    assert str(first) not in lab.trace[-1]["prompt"]
    lab.operator("card.park", card=card)
    lab.engine.reconcile()
    workspace.clean(lab.store)
    assert not folder.parent.exists()
    lab.operator("card.unpark", card=card)
    lab.engine.tick()
    resumed = workspace.directory(lab.store, lab.active("Reviewer"))
    assert resumed == folder.parent / "Reviewer"
    resumed.mkdir(parents=True)
    lab.operator("card.restart", card=card)
    lab.engine.reconcile()
    workspace.clean(lab.store)
    assert not resumed.exists()
    lab.engine.tick()
    assert workspace.directory(lab.store, lab.active("Developer")) == second / "cards" / card / "Developer"


def test_workspace_unavailable_or_redirected(tmp_path):
    root = tmp_path / "volume"
    lab = Lab(tmp_path / "data", project_scratch_directory=str(root))
    card = lab.create()
    lab.engine.tick()
    assert not lab.pending and not root.exists()
    stats = lab.service.read("stats", dict(project=lab.project))
    assert not stats["timeline"]
    overview = lab.service.read("overview", {})
    assert overview["project"]["paused"] and "mounted" in overview["notices"][0]["title"]
    root.mkdir()
    lab.service.projects.pause(lab.project, False)
    lab.engine.tick()
    run = lab.active("Developer")
    folder = workspace.directory(lab.store, run)
    folder.mkdir(parents=True)
    moved = tmp_path / "other"
    root.rename(moved)
    assert workspace.usage(lab.store)[card] is None
    root.symlink_to(moved, target_is_directory=True)
    assert workspace.usage(lab.store)[card] is None
    with pytest.raises(Error, match="symbolic link"):
        workspace.directory(lab.store, run)
    lab.operator("card.delete", card=card)
    lab.engine.reconcile()
    workspace.clean(lab.store)
    assert folder.exists()
    root.unlink()
    moved.rename(root)
    workspace.clean(lab.store)
    assert not folder.parent.exists()
    with lab.store.transaction(read=True) as tx:
        assert not workspace.card_root(tx, card)
