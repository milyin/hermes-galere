from __future__ import annotations

import os
import sqlite3
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from galere import activation, api, host, logs, owner, repairs, runs, runtime, scheduler, workspace
from galere.config import InvalidFields, Settings
from galere.projects import History
from galere.scheduler import complete, slots
from galere.store import Error, Store, Tx

from .fake import ISSUE, PR, Lab, project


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

    assert not notices()
    tech = profile(lab, "Technician")
    with pytest.raises(Error, match="operator question"):
        lab.service.staff(tech, "dependencies", dict(project=lab.project, card=key, dependencies=[key]))
    (topic,) = lab.tool("forum.list", card=key)["rows"]
    thread = lab.tool("forum.read", topic=topic["id"])
    assert thread["url"] == question and thread["posts"][0]["body"] == "Choose a version"
    lab.tool("forum.reply", topic=topic["id"], body="@Operator Which version?")
    assert len(lab.tool("forum.list", card=key)["rows"]) == 1
    lab.tool("retry", card=key)
    assert not notices() and not lab.tool("forum.list", card=key)["rows"]
    assert lab.tool("forum.read", topic=topic["id"])["closed"] is not None
    lab.engine.tick()
    pull = "https://github.com/demo/project/pull/42"
    lab.forge.publish(lab.active("Developer"), url=pull)
    lab.act("Developer", links={"task": ISSUE, "delivery": pull})
    lab.forge.report(lab.active("Reviewer"), url=pull)
    lab.act("Reviewer", "accept")
    assert (
        notices()[0]["url"] == "https://github.com/demo/project/pull/42"
        and notices()[0]["kind"] == "approval"
    )
    with pytest.raises(Error):
        lab.operator("resolve", id=notices()[0]["id"])
    with pytest.raises(Error):
        lab.operator("card.accept", card=key)
    lab.operator("card.restart", card=key)
    assert not notices()


@pytest.mark.parametrize("merge", [False, True])
def test_technician_turns_worker_reason_into_one_wait_and_resumes_same_session(tmp_path, merge):
    lab = Lab(tmp_path)
    tech = profile(lab, "Technician")
    assert "dependencies" in lab.service.staff(tech, "help", {})["actions"]
    card = lab.create(priority=10)
    lab.engine.tick()
    parent = lab.create(links={"task": ISSUE})
    reason = f"Blocked by {ISSUE}" + (". Wait for merge for the integrated version." if merge else "")
    trial = lab.act("Developer", "blocked", reason=reason)
    (problem,) = lab.service.staff(tech, "health", {})["problems"]
    assert problem["id"] == card and problem["reason"] == reason
    assert "prompt_templates" not in problem["snapshot"] and "base_prompts" not in problem["snapshot"]
    assert (problem["active_pipeline"], problem["node"]) == ("develop", "develop")
    data = dict(project=problem["project"], card=card, dependencies=[ISSUE])
    if merge:
        data["require_closed"] = [ISSUE]
    assert lab.service.staff(tech, "dependencies", data) == card
    with pytest.raises(Error, match="blocked Worker"):
        lab.service.staff(tech, "dependencies", data)
    assert lab.active("Developer")["card"] == parent
    lab.forge.open()
    lab.forge.publish(lab.active("Developer"))
    lab.act("Developer", links={"task": ISSUE, "delivery": PR})
    assert lab.board()[card]["waiting"] == [parent]
    lab.forge.report(lab.active("Reviewer"))
    lab.act("Reviewer", "accept")
    if merge:
        lab.boot()
        for _ in range(3):
            lab.engine.tick()
            assert not lab.pending
            assert lab.board()[card]["waiting"] == [parent]
        lab.forge.approve()
        lab.tool("confirm", card=parent)
        lab.engine.tick()
        lab.forge.merge(lab.active("Merge queue"))
        lab.act("Merge queue")
        assert not lab.pending
        lab.tool("close", card=parent)
        lab.engine.tick()
    resumed = lab.active("Developer")
    assert resumed["card"] == card and resumed["session"] == trial["session"]
    assert len([r for r in lab.trace if r.get("session") == trial["session"]]) == 2


def test_technician_preserves_requirements_and_rolls_back_unsafe_handoffs(tmp_path):
    lab = Lab(tmp_path)
    tech = profile(lab, "Technician")
    card = lab.create()
    lab.engine.tick()
    lab.act("Developer", "blocked", reason="Need the baseline")
    reviewed = lab.create()
    lab.engine.tick()
    lab.act("Developer")
    lab.act("Reviewer", "accept")
    first, second = lab.create(), lab.create()
    lab.tool("dependencies", card=card, dependencies=[first], require_closed=[first])

    def wait(targets, **extra):
        data = dict(project=lab.project, card=card, dependencies=targets, **extra)
        return lab.service.staff(tech, "dependencies", data)

    other = lab.service.projects.create(project(name="Other"), paused=False)
    foreign = lab.service.operator("card.create", dict(project=other, title="Other", links={"task": ISSUE}))
    with pytest.raises(Error, match="do not enforce a wait"):
        wait([reviewed])
    for invalid in ([], [card], [ISSUE], [foreign], "missing", [None]):
        with pytest.raises(Error):
            wait(invalid)
    with pytest.raises(Error, match="require_closed"):
        wait([second], require_closed=[first])
    lab.operator("card.park", card=card)
    with pytest.raises(Error, match="operator"):
        wait([second])
    lab.operator("card.unpark", card=card)
    assert lab.board()[card]["dependencies"] == [first]
    assert lab.board()[card]["reason"] == "Need the baseline"
    wait([second], require_closed=[])
    row = lab.board()[card]
    assert row["require_closed"] == [first] and set(row["waiting"]) == {first, second}


def test_card_progress_stays_current_outside_the_timeline_window(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()

    def check(outcome, source, destination, run_state=None):
        overview = lab.service.read("overview", {})["cards"][0]
        data = lab.service.read("detail", {"card": card})
        assert all("phase" not in event["details"] for event in data["events"])
        detail = data["card"]
        stats = lab.service.read("stats", dict(start=lab.epoch, end=lab.epoch + 1))
        assert not stats["timeline"]
        assert stats["lanes"][0]["running_worker"] is (run_state == "running")
        for row in (overview, detail, stats["lanes"][0], lab.tool("cards")[0]):
            assert row["id"] == card
            assert row["last_outcome"] == outcome
            assert row["last_outcome_step"] == source
            assert row["last_outcome_pipeline"] == ("develop" if source else None)
            assert row["destination"] == destination
            assert not {"state", "phase", "blocked", "checking"}.intersection(row)
            assert row["closed"] == (outcome == "closed")
            assert row["run_state"] == run_state
            assert row["run_worker"] == ("Reviewer" if run_state else None)

    lab.t = 10
    check(None, None, {"worker": "Developer"})
    lab.engine.tick()
    lab.act("Developer")
    check("ready", "develop", {"worker": "Reviewer"}, "running")
    lab.act("Reviewer", raw="bad")
    check("failed", "review", {"worker": "Reviewer"}, "running")
    lab.act("Reviewer", "accept")
    check("accept", "review", {"wait": "delivery"})
    lab.operator("card.accept", card=card)
    check("approve_local", "decision", {"operation": "close"})
    lab.operator("card.close", card=card)
    check("closed", "close", None)
    lab.operator("card.restart", card=card)
    check(None, None, {"worker": "Developer"})


def status_marks(stats):
    return [r for r in stats["timeline"] if r["kind"] == "status"]


def test_timeline_status_changes_follow_journal_evidence(tmp_path):
    lab = Lab(tmp_path)
    lab.t = 1000
    card = lab.create()
    lab.engine.tick()
    lab.t = 1045
    developer = lab.act("Developer")
    lab.t = 1055
    reviewer = lab.act("Reviewer", "accept")
    for at, action in [(1060, "accept"), (1070, "close"), (1080, "restart")]:
        lab.t = at
        lab.operator("card." + action, card=card)
    lab.t = 1085

    for scope in ({}, {"project": lab.project}):
        stats = lab.service.read("stats", dict(span=900, **scope))
        changes = status_marks(stats)
        assert [(r["at"] - lab.epoch, r["initiator"]) for r in changes] == [
            (1045, "Developer"),
            (1055, "Reviewer"),
            (1060, "operator"),
            (1070, "operator"),
            (1080, "operator"),
        ]
        assert [r["details"].get("result") for r in changes] == [
            "ready",
            "accept",
            "approve_local",
            "closed",
            None,
        ]
        assert [r["run"] for r in changes[:2]] == [developer["id"], reviewer["id"]]
        assert changes[0]["actor"] == "scheduler"
        assert changes[0]["details"]["state"] == "review"
        assert changes[3]["details"]["target"] == "Complete"
        assert changes[4]["event"] == "card.restart"
        assert changes[4]["details"] == {"step": "develop", "generation": 2}
        assert len(stats["timeline"]) == 7
        assert sum(r["runs"] for r in stats["usage"]) == 2
        assert stats["lanes"][0]["working"] == 55

    # Both boundaries count. The current summary still describes generation two.
    past = lab.service.read("stats", dict(start=lab.epoch + 1055, end=lab.epoch + 1060))
    assert status_marks(past) == changes[1:3]
    assert past["lanes"][0]["node"] == "develop" and past["lanes"][0]["last_outcome"] is None

    with lab.store.transaction() as tx:
        tx.execute("UPDATE events SET run='missing' WHERE seq=?", changes[0]["seq"])
    assert status_marks(lab.service.read("stats", {}))[0]["initiator"] is None


def test_timeline_keeps_simultaneous_changes_and_ignores_duplicate_actions(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    lab.act("Developer")
    lab.act("Reviewer", "accept")
    lab.operator("card.route", card=card)

    # All three transitions share a timestamp. The route receipt repeats the last one.
    changes = status_marks(lab.service.read("stats", {}))
    assert [r["details"]["result"] for r in changes] == ["ready", "accept", "revise"]

    other = lab.service.projects.create(project(name="Other"), paused=False)
    another = lab.service.operator("card.create", dict(project=other, title="Task", links={"task": "work:X"}))
    lab.service.operator("card.park", dict(project=other, card=another))
    lab.t += 2
    lab.service.operator("card.park", dict(project=other, card=another))
    lab.service.operator("card.unpark", dict(project=other, card=another))
    (released,) = status_marks(lab.service.read("stats", dict(span=1)))
    assert released["event"] == "card.unpark"
    lab.service.operator("card.edit", dict(project=other, card=another, title="New title"))
    assert status_marks(lab.service.read("stats", dict(project=lab.project))) == changes
    assert [r["event"] for r in status_marks(lab.service.read("stats", dict(project=other)))] == [
        "card.park",
        "card.unpark",
    ]
    assert len(status_marks(lab.service.read("stats", {}))) == 5


@pytest.mark.parametrize("initiator", ["operator", "Technician", "RepairService", None])
def test_timeline_stall_uses_actual_stop_time_and_request_actor(tmp_path, initiator):
    lab = Lab(tmp_path)
    lab.t = 1000
    card = lab.create()
    lab.engine.tick()
    run = lab.active("Developer")["id"]
    lab.t = 1010
    if initiator == "operator":
        lab.operator("card.terminate", card=card)
    elif initiator in {"RepairService", "Technician"}:
        tool = state_tool(lab)
        target = dict(kind="runs", key={"id": run})
        topic = tool(
            "state.propose",
            **target,
            revision=tool("state.inspect", **target)["revision"],
            changes={"cancel": "terminate"},
            reason="Stop this run and retry after checking the host.",
        )
        if initiator == "RepairService":
            lab.operator("forum.reply", topic=topic, body="@RepairService apply")
            tool("state.apply", topic=topic)
        else:
            lab.service.staff(profile(lab, "Technician"), "terminate", {"run": run})
        lab.boot()
    else:
        with lab.store.transaction() as tx:
            tx.execute("UPDATE runs SET cancel='terminate' WHERE id=?", run)
    lab.t = 1020
    lab.engine.reconcile()
    assert lab.board()[card]["phase"] == "stalled"
    lab.t = 1040
    lab.operator("card.retry", card=card)
    for project_id in ("", lab.project):
        stats = lab.service.read("stats", dict(project=project_id))
        stall, retry = status_marks(stats)
        assert stall["event"] == "pipeline.stalled" and stall["at"] == lab.epoch + 1020
        assert stall["initiator"] == initiator and stall["actor"] == "scheduler"
        assert stall["run"] == run and stall["details"]["cause"] == "Run terminated"
        if initiator in {"RepairService", "Technician"}:
            assert topic not in str(stall) and "checking the host" not in str(stall)
        assert retry["event"] == "card.retry"
        past = lab.service.read(
            "stats", dict(project=project_id, start=lab.epoch + 1019, end=lab.epoch + 1021)
        )
        assert status_marks(past) == [stall] and past["lanes"][0]["stop"] is None


def test_timeline_marks_retry_exhaustion_but_not_resends_or_restart_cancellation(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    for _ in range(3):
        lab.t += 10
        failed = lab.act("Developer", raw="bad")
    assert lab.board()[card]["phase"] == "stalled"
    lab.operator("card.retry", card=card)
    lab.engine.tick()
    lab.operator("card.restart", card=card)
    lab.engine.reconcile()
    for project_id in ("", lab.project):
        stall, retry, restart = status_marks(lab.service.read("stats", dict(project=project_id)))
        assert [stall["event"], retry["event"], restart["event"]] == [
            "pipeline.stalled",
            "card.retry",
            "card.restart",
        ]
        assert stall["at"] == lab.epoch + 30 and stall["run"] == failed["id"]
        assert stall["initiator"] == "scheduler"
        assert stall["details"] == dict(
            pipeline="develop", step="develop", generation=1, target="Stalled", cause="Retry limit reached"
        )


def test_chat_hold_and_new_prerequisite_preserve_the_pipeline_position(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    developer = lab.active("Developer")
    lab.reply(developer["request"])
    lab.engine.reconcile()
    lab.operator("card.take", card=card)
    lab.operator("say", card=card, session=developer["session"], text="Explain this change")
    lab.engine.dispatch()
    prerequisite = lab.create(title="Publish the library")
    lab.operator("card.dependencies", card=card, dependencies=[prerequisite])
    lab.t += 1
    for rows in (
        lab.service.read("overview", {"compact": True})["cards"],
        lab.tool("cards"),
        lab.service.read("stats", {})["lanes"],
    ):
        row = next(r for r in rows if r["id"] == card)
        assert row["node"] == "review" and row["destination"] == {"worker": "Reviewer"}
        assert row["last_outcome"] == "ready" and row["hold"] == "controlled"
        assert (row["run_state"], row["run_worker"], row["run_purpose"]) == (
            "running",
            "Developer",
            "dialogue",
        )
        assert row["unmet"] == [{"id": prerequisite, "name": "TEST-local-2", "title": "Publish the library"}]
        assert row["stop"] is None


def test_cpu_sensor_channels_and_unavailable_probe(tmp_path, monkeypatch):
    def sensor(label, current):
        return SimpleNamespace(label=label, current=current)

    groups = {
        "coretemp": [sensor("Package id 0", 70), sensor("Core 0", 62.5), sensor("Core 0", 72)],
        "k10temp": [sensor("Tctl", 63), sensor("Tdie", None), sensor("Tccd1", float("nan"))],
        "cpu-thermal": [sensor("", 45)],
        "board": [sensor("CPU Temp", 58), sensor("System", 101)],
        "nvme": [sensor("Composite", 99)],
        "amdgpu": [sensor("edge", 98)],
        "acpitz": [sensor("", 97)],
    }
    monkeypatch.setattr(scheduler.psutil, "sensors_temperatures", lambda: groups, raising=False)
    assert scheduler.measure(tmp_path)["cpu_temperatures_c"] == {
        "coretemp · Package id 0": 70,
        "coretemp · Core 0": 62.5,
        "coretemp · Core 0 #2": 72,
        "k10temp · Tctl": 63,
        "cpu-thermal · Sensor 1": 45,
        "board · CPU Temp": 58,
    }
    groups["coretemp"][1].current = float("inf")
    assert scheduler.cpu_temperatures()["coretemp · Core 0 #2"] == 72

    def denied():
        raise PermissionError

    monkeypatch.setattr(scheduler.psutil, "sensors_temperatures", denied)
    assert "cpu_temperatures_c" not in scheduler.measure(tmp_path)
    monkeypatch.delattr(scheduler.psutil, "sensors_temperatures")
    assert "cpu_temperatures_c" not in scheduler.measure(tmp_path)


def test_hottest_cpu_sensor_gates_starts_and_recovers(tmp_path):
    lab = Lab(tmp_path, schedules={"intake": {"agent": "GitHubManager", "cron": "* * * * *"}})
    old = Settings(cpu_percent=88).model_dump(exclude={"cpu_temperature_c"})
    with lab.store.transaction() as tx:
        tx.set_option("settings", old)
    settings = lab.service.read("overview", {})["settings"]
    assert settings == dict(old, cpu_temperature_c=0)
    lab.metrics["cpu_temperatures_c"] = {"Core 0": 50, "Core 1": 85, "Core 2": 60}
    assert not scheduler.refusal(lab.metrics, settings)
    lab.operator("settings", settings=dict(settings, cpu_temperature_c=85), expected=settings)
    card = lab.create()
    lab.engine.sample()
    lab.engine.tick()
    assert not lab.pending and lab.board()[card]["eligible"]
    assert not lab.engine.now(lab.project, "intake")
    stats = lab.service.read("stats", dict(project=lab.project))
    assert stats["samples"][-1]["cpu_temperatures_c"] == lab.metrics["cpu_temperatures_c"]
    assert stats["occurrences"][-1]["reason"] == "cpu_temperature"
    refused = [r for r in stats["timeline"] if r["kind"] == "refusal"]
    assert len(refused) == 2
    for event in refused:
        assert event["reason"] == "cpu_temperature"
        assert event["hottest_cpu_c"] == event["temperature_limit_c"] == 85
    lab.metrics["cpu_temperatures_c"]["Core 1"] = 84.9
    lab.engine.tick()
    assert lab.active("Developer")
    del lab.metrics["cpu_temperatures_c"]
    lab.t += 1
    assert lab.engine.now(lab.project, "intake")


@pytest.mark.parametrize("outcome", ["lost", "launch", "claimed", "verification"])
def test_stats_reservation_and_worker_time(tmp_path, monkeypatch, outcome):
    lab = Lab(tmp_path)
    lab.t = 1000
    lab.create()
    run = lab.engine.reserve_next(lab.project)
    wait = 30 if outcome in {"launch", "verification"} else 121
    lab.t += wait

    def check(work, waiting, status=None):
        for project_id in ("", lab.project):
            stats = lab.service.read("stats", dict(project=project_id))
            (lane,) = stats["lanes"]
            assert (lane["working"], lane["waiting"]) == (work, waiting)
            entries = [r for r in stats["timeline"] if r["kind"] == "run"]
            if status is None:
                assert not entries and not stats["usage"]
                continue
            (entry,) = entries
            (total,) = stats["usage"]
            assert entry["run"] == run["id"] and entry["start"] == lab.epoch + 1000 + wait
            assert total["seconds"] == work and total["runs"] == 1
            assert total["token_status"] == status
            assert total["tokens"] == (20 if status == "complete" else None)
            if status == "complete":
                assert entry["finish"] == entry["start"] + 7
                assert lane["run_state"] == "verifying"
                with lab.store.transaction(read=True) as tx:
                    assert slots(tx) == slots(tx, lab.project) == 0

    check(0, wait)
    if outcome in {"lost", "launch"}:
        if outcome == "lost":
            assert runtime.Processes(lab.store).observe(run) == "lost"
            lab.engine.reconcile()
        else:

            def failed_launch(_run):
                raise OSError("launch unavailable")

            monkeypatch.setattr(lab, "start", failed_launch)
            lab.engine.launch(run)
        (history,) = lab.service.read("runs", dict(project=lab.project))["rows"]
        assert history["id"] == run["id"] and history["state"] == "failed"
        check(0, wait)
        return

    claimed = runs.claim(lab.store, run["id"], 42, lab.now())
    check(0, wait, "pending")
    lab.t += 7
    if outcome == "claimed":
        complete(lab.store, run["request"], error="turn failed", metrics=dict(token_status="missing"))
        lab.engine.reconcile()
        check(7, wait, "missing")
        return

    assert runs.defer_check(lab.store, claimed, "reply", dict(tokens=20, token_status="complete"))
    lab.t += 3600
    check(7, wait + 3600, "complete")
    monkeypatch.setattr(lab, "start", lambda _run: None)
    lab.engine.reconcile()
    check(7, wait + 3600, "complete")
    assert runs.claim(lab.store, run["id"], 42, lab.now())
    check(7, wait + 3600, "complete")


@pytest.mark.parametrize("duration", [0, 45])
@pytest.mark.parametrize(
    "metrics", [dict(tokens=1200, token_status="complete"), dict(token_status="missing")]
)
def test_stats_overlapping_runs_and_instant_reports(tmp_path, duration, metrics):
    lab = Lab(tmp_path)
    lab.create()
    lab.t = 999
    run = lab.engine.reserve_next(lab.project)
    lab.t += 1
    reserved = lab.service.read("stats", {})
    assert not reserved["usage"] and reserved["lanes"][0]["working"] == 0
    lab.start(run)
    current = lab.service.read("stats", {})
    assert current["timeline"][0]["run"] == run["id"]
    assert current["usage"][0]["token_status"] == "pending"
    lab.t += duration
    lab.pending.clear()
    complete(lab.store, run["request"], error="failed turn", metrics=metrics)
    lab.engine.reconcile()
    for project_id in ("", lab.project):
        for start, included in [(100, False), (1000, True), (1030, bool(duration)), (1045, False)]:
            lab.t = start + 1800
            stats = lab.service.read("stats", dict(project=project_id, span=900, step=1))
            rows = [r for r in stats["timeline"] if r["kind"] == "run"]
            assert len(stats["usage"]) == len(rows) == int(included)
            elapsed = max(0, duration - max(0, start - 1000)) if included else 0
            assert stats["lanes"][0]["working"] == elapsed
            if included:
                (group,) = stats["usage"]
                assert group["seconds"] == elapsed and group["runs"] == 1
                assert group["tokens"] == metrics.get("tokens")
                assert group["token_status"] == metrics["token_status"]


def test_stats_keeps_known_counts_and_uncertain_history(tmp_path):
    lab = Lab(tmp_path)
    for metrics, count, status in [
        ({}, None, "unknown"),
        (dict(tokens=0), 0, "unknown"),
        (dict(tokens=6), 6, "unknown"),
        (dict(tokens=0, token_status="complete"), 6, "partial"),
        (dict(token_status="missing"), 6, "partial"),
        (dict(input=10, token_status="partial"), 6, "partial"),
        (dict(tokens=12, token_status="partial"), 18, "partial"),
        (dict(tokens=30, token_status="complete"), 48, "partial"),
    ]:
        lab.create()
        lab.engine.dispatch()
        run = lab.active("Developer")
        lab.t += 10
        lab.pending.clear()
        complete(lab.store, run["request"], error="failed turn", metrics=metrics)
        lab.engine.reconcile()
        for project_id in ("", lab.project):
            stats = lab.service.read("stats", dict(project=project_id))
            (group,) = stats["usage"]
            assert group["tokens"] == count and group["token_status"] == status
            (entry,) = [row for row in stats["timeline"] if row["kind"] == "run" and row["run"] == run["id"]]
            assert entry["metrics"] == metrics


def test_combined_stats_with_skips_pressure_and_no_charge_for_waiting(tmp_path):
    lab = Lab(tmp_path, schedules={"plan": {"agent": "Architect", "assignment": "plan", "cron": "* * * * *"}})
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
    assert [r["kind"] for r in same["timeline"]] == ["refusal", "run", "skip", "status", "run"]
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
    lab.act("Reviewer", "accept")
    old, recent = log.path, active.path
    for i, path in enumerate((old, recent)):
        path.write_bytes(b" " * 700000)
        os.utime(path, (lab.now() + i, lab.now() + i))
    logs.prune(lab.store)
    assert not old.exists() and recent.exists()
    assert len(lab.service.read("stats", {"span": 4 * 86400})["usage"]) == 2


def test_repair_service_can_edit_both_documents_and_ordinary_settings(tmp_path):
    lab = Lab(tmp_path)
    service = profile(lab, "RepairService")

    def call(action, **data):
        return lab.service.staff(service, action, dict(project=lab.project, **data))

    assert {"configuration", "documents", "configure"} <= call("help")["actions"].keys()
    history = History(lab.store, lab.project)
    opened = call("documents", op="open")
    files = opened["files"]
    files["project"] = files["project"].replace("slots: 1", "slots: 3")
    files["workflow"] = files["workflow"].replace("loop_limit: 3", "loop_limit: 5")
    expected = call("documents", op="validate", files=files)["config"]
    assert (expected["slots"], expected["loop_limit"]) == (3, 5)
    revision = call("configure", revision=opened["revision"], files=files)
    assert history.files() == files and history.document() == expected
    assert history.revision() == revision != opened["revision"]
    assert call("configuration") == {"config": expected, "revision": revision}

    with pytest.raises(Error, match="Settings changed"):
        call("configure", revision=opened["revision"], changes={"slots": 2})
    with pytest.raises(InvalidFields):
        call("configure", revision=revision, changes={"slots": -1})
    with pytest.raises(Error, match="changes"):
        call("configure", revision=revision, changes={"slots": 2}, config=expected)
    assert history.revision() == revision and history.document() == expected
    updated = call("configure", revision=revision, config=dict(expected, slots=4))
    assert history.revision() == updated != revision
    with lab.store.transaction(read=True) as tx:
        assert (
            tx.one("SELECT count(*) n FROM events WHERE kind='config.updated' AND actor='RepairService'")["n"]
            == 2
        )

    for action in ("confirm", "close", "scheduler", "assign_app", "repair_publish", "card.accept"):
        with pytest.raises(Error, match="outside RepairService"):
            call(action)


def test_repair_service_obeys_project_access_checks(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    service = profile(lab, "RepairService")
    history = History(lab.store, lab.project)
    rev = history.revision()

    def denied(store, action, data):
        assert store is lab.store and action == "verify"
        assert data["project"] == lab.project and data["config"]["label"] == "new-label"
        raise Error("Missing GitHub access")

    monkeypatch.setattr(owner, "request", denied)
    data = dict(project=lab.project, revision=rev, changes={"label": "new-label"})
    with pytest.raises(Error, match="Missing GitHub access"):
        lab.service.staff(service, "configure", data)
    assert history.revision() == rev and history.document()["label"] == "build"
    tech = profile(lab, "Technician")
    for role in (tech, lab.profile):
        with pytest.raises(Error, match="outside"):
            lab.service.staff(role, "configure", data)


def test_repair_candidate_isolated_tested_and_retained(tmp_path):
    lab = Lab(tmp_path)
    staff = profile(lab, "RepairService")

    def tool(action, **data):
        return lab.service.staff(staff, action, data)

    record = tool("prepare", project=lab.project, title="Synthetic prompt regression")
    assert record["build"] == activation.LOADED_BUILD
    path = Path(record["path"])
    assert (path / "ruff.toml").is_file() and (path / "scripts/catalog_entry.py").is_file()
    assert (path / "AGENTS.md").read_bytes() == (host.PACKAGE / "AGENTS.md").read_bytes()
    for resource in (
        "prompts/staff-v1.yaml",
        "prompts/0.9/managers.yaml",
        "prompts/recovery-example-v1.md",
        "templates/workflow.yaml",
    ):
        assert (path / "galere" / resource).read_bytes() == (host.PACKAGE / "galere" / resource).read_bytes()
    original = host.PACKAGE / "galere/prompts/Technician.md"
    content = original.read_text()
    prompt_path = path / "galere/prompts/Technician.md"
    assert prompt_path.read_text() == content

    def check():
        return "pass" if "Test synthetic fixture 12345." in prompt_path.read_text() else "fail"

    assert check() == "fail"
    data = dict(
        id=record["id"],
        diagnosis="Missing test step",
        test="Check the Technician prompt",
        before=check(),
        after="pass",
        rollback="Reinstall the previous plugin revision",
    )
    with pytest.raises(Error, match="patch"):
        tool("propose", **data)
    subprocess.run(
        ["sh", "-c", "echo 'Test synthetic fixture 12345.' >> galere/prompts/Technician.md"],
        cwd=path,
        check=True,
    )
    (path / "zz-example.md").write_text("Explicit Markdown line break  \n")
    assert check() == "pass"
    proposal = tool("propose", **data)
    assert original.read_text() == content and Path(proposal["patch"]).is_file()
    assert "Test synthetic fixture 12345." in Path(proposal["patch"]).read_text()
    assert Path(proposal["patch"]).read_text().endswith("Explicit Markdown line break  \n")
    subprocess.run(["git", "apply", "--check", "--reverse", proposal["patch"]], cwd=path, check=True)
    (topic,) = lab.service.read("overview", {})["forum"]["rows"]
    assert topic["repair"] == record["id"] and topic["author"] == "RepairService"
    tool("retain", id=record["id"], assessment="Recheck if the problem comes back")
    latest = tool("repairs")[0]
    assert latest["status"] == "retained" and len(latest["history"]) == 2
    assert latest["history"][-1]["build"] == activation.LOADED_BUILD
    done = lab.service.read("overview", {})["forum"]
    assert not done["open"] and done["rows"][0]["closed"]
    assert done["rows"][0]["repair"] == record["id"] and done["unread"] == 1
    assert not lab.service.read("overview", {})["notices"]


def test_stale_repair_profile_cannot_stamp_new_source_with_old_build(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    record = repairs.prepare(lab.store, {"title": "Investigate"})
    monkeypatch.setattr(activation, "LOADED_BUILD", "0" * 16)
    with pytest.raises(Error, match="refresh-staff"):
        repairs.prepare(lab.store, {"title": "Wrong build"})
    for action in ("propose", "retain"):
        with pytest.raises(Error, match="refresh-staff"):
            repairs.repair(lab.store, action, {"id": record["id"], "assessment": "Wrong build"})
    with lab.store.transaction(read=True) as tx:
        assert tx.all("SELECT status,history FROM repairs") == [{"status": "investigating", "history": []}]


def test_repair_detects_a_mixed_copy_during_update(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    copy = repairs.shutil.copy2

    def replace_one(source, target, **kwargs):
        result = copy(source, target, **kwargs)
        if source.name == "plugin.yaml":
            target.write_bytes(target.read_bytes() + b"# update during copy\n")
        return result

    monkeypatch.setattr(repairs.shutil, "copy2", replace_one)
    with pytest.raises(Error, match="refresh-staff"):
        repairs.prepare(lab.store, {"title": "Incomplete candidate"})
    assert not list((lab.store.root / "repairs").iterdir())
    with lab.store.transaction(read=True) as tx:
        assert not tx.all("SELECT * FROM repairs")


@pytest.mark.parametrize("action", ["prepare", "propose", "retain"])
def test_replacement_during_repair_rolls_back_the_whole_record(tmp_path, monkeypatch, action):
    lab = Lab(tmp_path)
    root = lab.store.root / "repairs"
    data = {"title": "Synthetic update during a repair"}
    if action != "prepare":
        record = repairs.prepare(lab.store, data)
        path = Path(record["path"])
        (path / "example.md").write_text("Preserve the candidate.\n")
        data.update(
            id=record["id"],
            diagnosis="Fixture",
            test="Read the file",
            before="missing",
            after="present",
            rollback="Restore baseline",
            assessment="Covered by the update",
        )
    if action == "retain":
        saved = Path(repairs.repair(lab.store, "propose", data)["patch"]).read_bytes()

    def notebook():
        with lab.store.transaction(read=True) as tx:
            return (
                tx.all("SELECT * FROM repairs"),
                tx.all("SELECT * FROM events WHERE kind LIKE 'repair.%'"),
                tx.all("SELECT * FROM forum_topics"),
                tx.all("SELECT * FROM forum_posts"),
            )

    before = notebook()
    event = Tx.event

    def replace_before_commit(tx, kind, *args, **kwargs):
        event(tx, kind, *args, **kwargs)
        if kind.startswith("repair."):
            # The installer removes the old package after copying, testing and
            # staging, while the Staff tool is recording its result.
            change.setattr(host, "PACKAGE", tmp_path / "replacement")

    with monkeypatch.context() as change:
        change.setattr(Tx, "event", replace_before_commit)
        with pytest.raises(Error, match="refresh-staff"):
            repairs.repair(lab.store, action, data)
    assert notebook() == before
    if action == "prepare":
        assert not list(root.iterdir())
    else:
        assert (path / "example.md").is_file()
        patch = path.parent / "repair.patch"
        if action == "retain":
            assert patch.read_bytes() == saved
        else:
            assert not patch.exists()
    result = repairs.repair(lab.store, action, data)
    if action == "propose":
        assert "Preserve the candidate." in Path(result["patch"]).read_text()


def test_old_candidate_can_be_assessed_but_cannot_be_proposed_for_a_new_build(tmp_path):
    lab = Lab(tmp_path)
    record = repairs.prepare(lab.store, {"title": "Candidate from a previous build"})
    (Path(record["path"]) / "extra.md").write_text("Old change\n")
    with lab.store.transaction() as tx:
        tx.execute("UPDATE repairs SET details=json_set(details,'$.build','older') WHERE id=?", record["id"])
    with pytest.raises(Error, match="new candidate"):
        repairs.repair(
            lab.store,
            "propose",
            dict(
                id=record["id"],
                diagnosis="Example",
                test="Read file",
                before="missing",
                after="present",
                rollback="Restore baseline",
            ),
        )
    repairs.repair(lab.store, "retain", dict(id=record["id"], assessment="Fixed upstream"))
    assert not (Path(record["path"]).parent / "repair.patch").exists()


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
    key = lab.active("Technician")["context"]["forum"]["topic"]
    assert lab.service.staff(tech, "forum.read", {"topic": key})["card"] == card
    lab.service.staff(tech, "forum.reply", {"topic": key, "body": "@RepairService Repeated malformed output"})
    lab.act("Technician")
    lab.engine.tick()
    assert lab.active("RepairService")
    assert len(lab.service.staff(repair, "forum.read", {"topic": key})["posts"]) == 2
    lab.service.staff(repair, "forum.reply", {"topic": key, "body": "@Operator Choose a model"})
    lab.act("RepairService")
    overview = lab.service.read("overview", {})
    assert overview["forum"]["unread"] == 1 and not overview["notices"]
    topic = lab.service.read("forum.read", {"topic": key})
    assert topic["participants"] == ["Operator", "RepairService", "Technician"]
    assert topic["posts"][-1]["body"] == "@Operator Choose a model"
    lab.operator("forum.close", topic=key)
    assert not lab.service.read("overview", {})["forum"]["rows"]


def test_profile_switch_uses_owner_store_for_webapp(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    pm = profile(lab, "ProjectManager", lab.project)
    current = [pm]
    monkeypatch.setattr(host, "installation", lambda: (lab.store, current[0]))

    def call(handler, action, **kw):
        return handler(dict(action=action, build=api.LOADED_BUILD, data=dict(project=lab.project, **kw)))

    assert api.status()["staff"]["role"] == "ProjectManager"
    added = call(api.action, "card.create", title="Test", links={"task": "work:test"})["value"]
    current[0] = lab.profile
    assert call(api.view, "overview")["value"]["cards"][0]["id"] == added
    assert call(api.action, "card.park", card=added)["ok"]
    current[0] = None
    assert call(api.view, "detail", card=added)["value"]["card"]["hold"] == "parked"
    assert not call(api.action, "card.unpark", card="missing")["ok"]
    assert not call(api.action, "card.unsupported", card=added)["ok"]


@pytest.mark.parametrize(
    ("minutes", "late", "starts"), [(1, 63.6, True), (1, 76, False), (5, 291, True), (5, 316, False)]
)
def test_scheduled_intake_allows_clock_and_launcher_delay(tmp_path, minutes, late, starts):
    lab = Lab(tmp_path, schedules=dict(intake=dict(agent="GitHubManager", cron="*/10 * * * *")))
    with lab.store.transaction() as tx:
        tx.set_option("cron", {"enabled": True, "minutes": minutes})
        due = tx.one("SELECT due FROM schedules WHERE job='intake'")["due"]
    # A real tick landed just before the minute. The next wake-up was on
    # time but the native command did not enter Galère until 63.6s past due.
    lab.t = due - lab.epoch - 1
    lab.engine.tick()
    lab.t += 1 + late
    lab.engine.tick()
    lab.engine.tick()
    with lab.store.transaction(read=True) as tx:
        (occurrence,) = tx.all("SELECT * FROM occurrences WHERE job='intake'")
        assert occurrence["at"] == due
        assert occurrence["outcome"] == ("running" if starts else "skipped")
        assert occurrence["reason"] == ("" if starts else "missed")
        assert len(tx.all("SELECT * FROM runs")) == int(starts)


def test_late_pulse_only_allows_the_latest_occurrence(tmp_path):
    lab = Lab(tmp_path, schedules=dict(check=dict(agent="Reviewer", cron="* * * * *")))
    lab.t = 123.6
    lab.engine.tick()
    with lab.store.transaction(read=True) as tx:
        first, last = tx.all("SELECT * FROM occurrences ORDER BY at")
        assert first["reason"] == "missed" and not first["run"]
        assert last["outcome"] == "running" and last["at"] == lab.epoch + 120
        assert tx.one("SELECT id FROM runs")["id"] == last["run"]
    lab.t = 181
    lab.engine.tick()
    with lab.store.transaction(read=True) as tx:
        assert tx.one("SELECT reason FROM occurrences ORDER BY at DESC LIMIT 1")["reason"] == "running"
        assert len(tx.all("SELECT * FROM runs")) == 1


def test_manual_run_at_same_tick_and_clean_fresh_schedule(tmp_path):
    lab = Lab(tmp_path, schedules=dict(job=dict(agent="Reviewer", cron="* * * * *")))
    lab.t = 60
    assert lab.operator("run", job="job")
    lab.engine.tick()
    first = lab.active("Reviewer")
    folder = workspace.directory(lab.store, first)
    folder.mkdir(parents=True)
    lab.act("Reviewer", memory="Use the local acceptance suite.")
    workspace.clean(lab.store)
    lab.t = 120
    lab.engine.tick()
    next_run = lab.active("Reviewer")
    assert not folder.exists() and first["session"] != next_run["session"]
    assert "local acceptance suite" in lab.trace[-1]["prompt"]
    lab.t = 600
    lab.engine.tick()
    with lab.store.transaction(read=True) as tx:
        assert slots(tx, lab.project) == 1
        assert len(tx.all("SELECT * FROM occurrences WHERE reason='missed'")) == 7
        assert tx.one("SELECT reason FROM occurrences ORDER BY at DESC LIMIT 1")["reason"] == "running"


@pytest.mark.parametrize("version", [0, 5, 6, 999])
def test_reject_unsupported_schema_without_modifying_it(tmp_path, version):
    store = Store(tmp_path)
    with sqlite3.connect(store.path) as db:
        db.execute(f"PRAGMA user_version={version}")
    original = store.path.read_bytes()
    with pytest.raises(Error, match="Unsupported Galère database format"):
        Store(tmp_path)
    assert store.path.read_bytes() == original


def state_tool(lab):
    repair = profile(lab, "RepairService")

    def call(action, **data):
        return lab.service.staff(repair, action, data)

    return call


def test_timeline_repair_clears_quiet_host_wait_once(tmp_path):
    lab = Lab(tmp_path)
    lab.t = 1000
    card = lab.create()
    lab.engine.dispatch()
    lab.t = 1010
    lab.act("Developer", "blocked", quiet_host={"max_busy_cpus": 1})
    waiting = lab.board()[card]
    assert waiting["stop"] == "quiet_host" and not waiting["eligible"]

    tool = state_tool(lab)
    target = dict(kind="cards", key={"id": card})
    lab.t = 1015
    topic = tool(
        "state.propose",
        **target,
        revision=tool("state.inspect", **target)["revision"],
        changes={"phase": "work"},
        reason="Release the benchmark from the quiet host wait",
    )
    lab.t = 1020
    lab.operator("forum.reply", topic=topic, body="@RepairService apply")
    assert tool("state.apply", topic=topic) == {"changed": True}
    resumed = lab.board()[card]
    assert resumed["stop"] is None and resumed["eligible"]
    lab.t = 1025
    assert tool("state.apply", topic=topic) == {"changed": False}
    lab.boot()
    lab.t = 1030
    lab.engine.dispatch()
    lab.t = 1040
    lab.act("Developer")

    for project_id in ("", lab.project):
        window = dict(project=project_id, start=lab.epoch + 1019, end=lab.epoch + 1021)
        (repair,) = status_marks(lab.service.read("stats", window))
        assert repair["card"] == card and repair["at"] == lab.epoch + 1020
        assert repair["event"] == "repair.applied" and repair["initiator"] == "RepairService"
        assert repair["details"] == {"target": "Open"}
        wait, applied, handoff = status_marks(lab.service.read("stats", dict(project=project_id)))
        assert wait["details"]["target"] == "Wait for quiet host"
        assert applied == repair and handoff["details"]["result"] == "ready"


def test_repair_closes_existing_card_once_with_local_authorization(tmp_path):
    lab = Lab(tmp_path)
    tool = state_tool(lab)
    lab.forge.open()
    key = lab.tool("intake", issue=ISSUE)
    lab.engine.tick()
    lab.forge.publish(lab.active("Developer"), url=PR)
    lab.act("Developer", links={"task": ISSUE, "delivery": PR})
    lab.forge.report(lab.active("Reviewer"), url=PR)
    lab.act("Reviewer", "accept")
    lab.forge.pulls[PR]["merged"] = True
    lab.forge.issues[ISSUE]["state"] = "closed"
    original = lab.board()[key]
    assert original["phase"] == "approval" and original["acceptance"] is None
    trace = list(lab.trace)
    target = dict(kind="cards", key={"id": key})
    info = tool("state.inspect", **target)
    request = dict(
        **target,
        revision=info["revision"],
        changes={"phase": "closed"},
        reason="Checked landed PR and closed issue. Restore approval phase to undo.",
    )
    topic = tool("state.propose", **request)
    assert tool("state.propose", **request) == topic
    thread = lab.service.read("forum.read", {"topic": topic})
    assert thread["card"] == key and '"phase":"closed"' in thread["posts"][0]["body"]
    with pytest.raises(Error, match="authorization"):
        tool("state.apply", topic=topic)
    lab.operator("forum.reply", topic=topic, body="@RepairService apply")
    with pytest.raises(Error, match="only"):
        tool("state.apply", topic=topic, changes={"priority": 150})
    assert tool("state.apply", topic=topic) == {"changed": True}
    lab.boot()
    assert tool("state.apply", topic=topic) == {"changed": False}
    assert lab.trace == trace
    for project_id in ("", lab.project):
        marks = status_marks(lab.service.read("stats", dict(project=project_id)))
        (closure,) = [mark for mark in marks if mark["event"] == "repair.applied"]
        assert closure["card"] == key and closure["initiator"] == "RepairService"
        assert closure["details"] == {"target": "Complete"}
    with lab.store.transaction(read=True) as tx:
        row = tx.card(key)
        assert row["phase"] == "closed"
        for field in ("generation", "snapshot", "links", "acceptance"):
            assert row[field] == original[field]
        assert tx.one("SELECT 1 FROM cleanup WHERE card=?", key)
        assert not tx.one("SELECT 1 FROM notices WHERE card=? AND resolved IS NULL", key)
        (applied,) = tx.all("SELECT * FROM events WHERE kind='repair.applied'")
        change = applied["details"]["change"]
        assert applied["actor"] == "RepairService" and applied["card"] == key
        assert change["before"] == {"phase": "approval"} and change["after"] == request["changes"]
        assert change["reason"] == request["reason"]
        assert tx.one("SELECT author FROM forum_posts WHERE seq=?", applied["details"]["authorization"]) == {
            "author": "Operator"
        }


@pytest.mark.parametrize(
    "obstacle", ["withdrawn", "spoof", "held", "active", "generation", "workflow", "audit"]
)
def test_state_repair_rechecks_at_commit(tmp_path, obstacle, monkeypatch):
    lab = Lab(tmp_path)
    tool = state_tool(lab)
    key = lab.create()
    lab.engine.tick()
    lab.act("Developer", "blocked", reason="Waiting")
    target = dict(kind="cards", key={"id": key})
    rev = tool("state.inspect", **target)["revision"]
    topic = tool("state.propose", **target, revision=rev, changes={"phase": "closed"}, reason="Duplicate")
    if obstacle == "spoof":
        tool("forum.reply", topic=topic, body="@RepairService apply", author="Operator")
    else:
        lab.operator("forum.reply", topic=topic, body="@RepairService apply")
    if obstacle == "withdrawn":
        lab.operator("forum.reply", topic=topic, body="Stop")
    if obstacle == "active":
        with lab.store.transaction() as tx:
            tx.execute("UPDATE runs SET handled=0 WHERE card=?", key)
    if obstacle == "generation":
        with lab.store.transaction() as tx:
            tx.execute("UPDATE cards SET generation=generation+1 WHERE id=?", key)
    if obstacle == "held":
        lab.operator("card.take", card=key)
    if obstacle == "workflow":
        with lab.store.transaction() as tx:
            tx.execute("UPDATE workflows SET payload=json_set(payload,'$.loop_limit',17)")
    if obstacle == "audit":
        original = Tx.event

        def fail(tx, kind, *args, **kwargs):
            if kind == "repair.applied":
                raise Error("Audit unavailable")
            return original(tx, kind, *args, **kwargs)

        monkeypatch.setattr(Tx, "event", fail)
    before = lab.board()[key]
    with pytest.raises(Error, match="authorization|changed|active|Audit"):
        tool("state.apply", topic=topic)
    assert lab.board()[key] == before
    with lab.store.transaction(read=True) as tx:
        assert not tx.one("SELECT 1 FROM events WHERE kind='repair.applied'")
        assert not tx.one("SELECT 1 FROM cleanup WHERE card=?", key)


def test_state_repair_other_objects_and_role_boundary(tmp_path):
    lab = Lab(tmp_path)
    tool = state_tool(lab)
    assert {"runs", "projects", "sessions", "schedules"} <= tool("state.inspect").keys()
    with pytest.raises(Error, match="outside"):
        lab.tool("state.inspect")
    for kind in ("events", "profiles", "options", "projects WHERE 1=1 --"):
        with pytest.raises(Error):
            tool("state.inspect", kind=kind, key={"id": lab.project})
    target = dict(kind="projects", key={"id": lab.project})
    rev = tool("state.inspect", **target)["revision"]
    request = dict(**target, revision=rev, reason="Pause for inspection")
    for changes in (
        {"paused": "0"},
        {"id": "test"},
        {"paused=1 --": 0},
        {"paused": 0},
        {"sync_message": "ghp_" + "x" * 24},
    ):
        with pytest.raises(Error):
            tool("state.propose", **request, changes=changes)
    topic = tool("state.propose", **request, changes={"paused": 1})
    lab.operator("forum.reply", topic=topic, body="@RepairService apply")
    tool("state.apply", topic=topic)
    assert tool("state.inspect", **target)["state"]["paused"] == 1
    with pytest.raises(Error, match="changed"):
        tool("state.propose", **request, changes={"paused": 0})


def test_staff_can_use_the_terminal_without_enabling_personal_connectors(tmp_path, monkeypatch):
    from galere import github, staff

    lab = Lab(tmp_path)
    repair = profile(lab, "RepairService")
    for member in (
        lab.profile,
        repair,
        profile(lab, "Technician"),
        profile(lab, "ProjectManager", lab.project),
    ):
        monkeypatch.setattr(host, "installation", lambda: (lab.store, member))
        for tool in ("write_file", "execute_code", "github_create_issue", "delegate_task"):
            assert staff.restrict_tools(tool_name=tool)["action"] == "block"
        for tool in ("terminal", "process_manage", "galere_staff"):
            assert staff.restrict_tools(tool_name=tool) is None
    monkeypatch.setattr(host, "installation", lambda: (lab.store, None))
    assert staff.restrict_tools(tool_name="write_file") is None
    assert "candidate" not in lab.service.staff(repair, "help", {})["actions"]
    assert "inspect" not in lab.tool("help")["actions"]
    for grants in ({}, {"a/b": ""}, {"a/b": "fixture", "c/d": None}):
        with pytest.raises(Error, match="App"):
            with github.cli_environment(grants, dict.fromkeys(grants, "test[bot]")):
                pytest.fail("missing grant")


def test_repair_updates_dependencies_and_checks_outstanding_prerequisites(tmp_path):
    lab = Lab(tmp_path)
    tool = state_tool(lab)
    parent = lab.create(name="parent")
    child = lab.create(name="child")
    target = dict(kind="cards", key={"id": "TEST-child"})
    rev = tool("state.inspect", **target)["revision"]
    topic = tool(
        "state.propose",
        **target,
        revision=rev,
        changes={"dependencies": ["TEST-parent"], "require_closed": [parent]},
        reason="Restore the missing prerequisite",
    )
    body = lab.service.read("forum.read", {"topic": topic})["posts"][0]["body"]
    assert "TEST-parent" in body and "TEST-child" in body and child not in body and parent not in body
    lab.operator("card.edit", card=parent, name="renamed")
    lab.create(name="parent")
    lab.operator("forum.reply", topic=topic, body="@RepairService apply")
    tool("state.apply", topic=topic)
    assert not status_marks(lab.service.read("stats", {}))
    view = tool("state.inspect", **target)
    assert view["state"]["dependencies"] == view["state"]["require_closed"] == [parent]
    with pytest.raises(Error, match="prerequisites"):
        tool(
            "state.propose",
            **target,
            revision=view["revision"],
            changes={"phase": "closed"},
            reason="Close early",
        )


@pytest.fixture
def hermes_repair(tmp_path, monkeypatch):
    from galere import github, upstream

    from .fake import item

    repo = upstream.REPOSITORY
    lab = Lab(tmp_path / "lab", resources=[dict(type="github_repository", name=repo, branch="release")])
    tool = state_tool(lab)
    source = tmp_path / "hermes"
    source.mkdir()
    repairs._git(source, "init", "-q", "-b", "release")
    (source / "check.py").write_text("assert False\n")
    (source / "remove").write_text("old\n")
    baseline = repairs._commit(source, "Synthetic Hermes")
    monkeypatch.setattr(upstream, "REMOTE", source.as_uri())
    candidate = tool("prepare", project=lab.project, title="Private incident", source="hermes-agent")
    path = Path(candidate["path"])
    assert candidate["baseline"] == baseline and (path / "check.py").read_text() == "assert False\n"
    (path / "check.py").write_text("assert True\n")
    (path / "remove").unlink()
    (path / "test.txt").write_text("synthetic\n")
    local = tool(
        "propose",
        id=candidate["id"],
        diagnosis="Private diagnosis",
        test="Local command",
        before="failed",
        after="passed",
        rollback="Private instructions",
    )
    (path / "check.py").write_text("Unreviewed edit\n")
    tree = repairs._git(path, "rev-parse", local["revision"] + "^{tree}")
    head = "galere-repair-" + local["revision"]
    title = "Correct synthetic check"
    draft = dict(
        id=candidate["id"],
        title=title,
        problem="The check always fails",
        fix="Use the expected result",
        tests="Synthetic check now passes",
    )
    sha = "a" * 40
    state = dict(
        writes=[],
        grants=[],
        pulls=[],
        base=baseline,
        permissions=dict(contents="write", pull_requests="write"),
    )

    def grant(self, app, repos, *, fresh):
        assert fresh and repos == [repo] and app["slug"] == "example"
        state["grants"].append(app)
        return "fixture", state["permissions"]

    def request(client, method, route, token, body):
        assert token == "fixture" and route.startswith("/repos/" + repo + "/")
        suffix = route.removeprefix("/repos/" + repo)
        if method == "POST":
            state["writes"].append(suffix)
            assert all(x not in str(body) for x in ("Private", "Unreviewed", "Local command", str(path)))
            if suffix == "/git/trees":
                assert body["base_tree"] == repairs._git(source, "rev-parse", "HEAD^{tree}")
                assert body["tree"] == [
                    dict(path="check.py", type="blob", mode="100644", content="assert True\n"),
                    dict(path="remove", type="blob", mode="100644", sha=None),
                    dict(path="test.txt", type="blob", mode="100644", content="synthetic\n"),
                ]
                return dict(sha=tree)
            if suffix == "/git/commits":
                assert body == dict(message=title, tree=tree, parents=[baseline])
                return dict(sha=sha)
            if suffix == "/git/refs":
                assert body == dict(ref="refs/heads/" + head, sha=sha) and "branch" not in state
                state["branch"] = sha
                if state.pop("interrupt_branch", False):
                    raise Error("Lost response")
                return body
            assert suffix == "/pulls" and body["head"] == head and body["base"] == "release"
            assert all(draft[k] in body["body"] for k in ("problem", "fix", "tests"))
            state["pulls"].append(
                item(
                    "example[bot]",
                    f"https://github.com/{repo}/pull/7",
                    number=7,
                    title=body["title"],
                    body=body["body"],
                    head=dict(ref=head, sha=sha, repo=dict(full_name=repo)),
                    base=dict(ref="release"),
                )
            )
            if state.pop("interrupt_pull", False):
                raise Error("Lost response")
            return dict(number=7)
        assert method == "GET"
        if suffix == "/pulls?state=all&head=NousResearch%3A" + head:
            return state["pulls"]
        if suffix == "/git/ref/heads/release":
            return dict(object=dict(sha=state["base"]))
        if suffix == "/git/ref/heads/" + head:
            if "branch" not in state:
                raise github.GitHubResponseError(404, method, route)
            return dict(object=dict(sha=state["branch"]))
        if suffix == "/git/commits/" + sha:
            return dict(tree=dict(sha=state.get("tree", tree)), message=title, parents=[dict(sha=baseline)])
        assert suffix == "/pulls/7"
        return state["pulls"][0]

    monkeypatch.setattr(host, "hermes", lambda store, pulse, option, key, timeout: owner.apply(store, key))
    monkeypatch.setattr(github.Apps, "_grant", grant)
    monkeypatch.setattr(github, "request", request)
    return lab, tool, draft, state, local


def test_upstream_reconciles_interrupted_branch_and_pull(hermes_repair):
    lab, tool, draft, remote, local = hermes_repair
    topic = tool("upstream.review", **draft)
    assert tool("upstream.review", **draft) == topic
    text = tool("forum.read", topic=topic)["posts"][0]["body"]
    assert all(value in text for value in (draft["problem"], local["revision"], "example[bot]", "release"))
    assert "Private" not in text
    with pytest.raises(Error, match="previous upstream review"):
        tool("upstream.review", **dict(draft, problem="New explanation"))
    with pytest.raises(Error, match="only"):
        tool("upstream.publish", topic=topic, title="Other title")
    lab.operator("forum.reply", topic=topic, body="@RepairService publish")
    remote.update(interrupt_branch=True, interrupt_pull=True)
    for _ in range(2):
        with pytest.raises(Error, match="Lost response"):
            tool("upstream.publish", topic=topic)
    remote["pulls"][0]["title"] = "Edited"
    with pytest.raises(Error, match="differs"):
        tool("upstream.publish", topic=topic)
    remote["pulls"][0]["title"] = draft["title"]
    result = tool("upstream.publish", topic=topic)
    assert result == dict(url=remote["pulls"][0]["html_url"], head="a" * 40)
    assert tool("upstream.publish", topic=topic) == result
    assert remote["writes"] == ["/git/trees", "/git/commits", "/git/refs", "/pulls"]
    assert tool("repairs")[0]["details"]["pull_request"] == result["url"]
    thread = tool("forum.read", topic=topic)
    assert thread["closed"] and result["url"] in thread["posts"][-1]["body"]
    with lab.store.transaction(read=True) as tx:
        (event,) = tx.all("SELECT details FROM events WHERE kind='repair.published'")
        assert event["details"]["authorization"] == thread["posts"][1]["seq"]


@pytest.mark.parametrize(
    "reason",
    ["missing", "staff", "withdrawn", "closed", "retained", "patch", "app", "grant", "base", "collision"],
)
def test_upstream_refuses_unapproved_or_stale_writes(hermes_repair, reason):
    lab, tool, draft, remote, local = hermes_repair
    topic = tool("upstream.review", **draft)
    if reason == "staff":
        tool("forum.reply", topic=topic, body="@RepairService publish", author="Operator")
    elif reason != "missing":
        lab.operator("forum.reply", topic=topic, body="@RepairService publish")
    if reason == "withdrawn":
        lab.operator("forum.reply", topic=topic, body="Stop")
    elif reason == "closed":
        lab.operator("forum.close", topic=topic)
    elif reason == "retained":
        tool("retain", id=draft["id"], assessment="No longer needed")
    elif reason == "patch":
        Path(local["patch"]).write_text("Changed")
    elif reason == "app":
        with lab.store.transaction() as tx:
            tx.execute("UPDATE projects SET config=json_set(config,'$.apps.default.installation',2)")
    elif reason == "grant":
        remote["permissions"]["pull_requests"] = "read"
    elif reason == "base":
        remote["base"] = "b" * 40
    elif reason == "collision":
        remote.update(branch="a" * 40, tree="b" * 40)
    with pytest.raises(Error):
        tool("upstream.publish", topic=topic)
    assert not remote["writes"]
    if reason not in ("grant", "base", "collision"):
        assert not remote["grants"]


def test_upstream_requires_a_hermes_project_and_public_text(tmp_path, hermes_repair):
    lab, tool, draft, remote, local = hermes_repair
    with pytest.raises(Error, match="private data"):
        tool("upstream.review", **dict(draft, fix="password=private"))
    with pytest.raises(Error, match="outside"):
        lab.tool("upstream.publish", topic="ignored")
    other = Lab(tmp_path / "other")
    repair = state_tool(other)
    with pytest.raises(Error, match="configured for"):
        repair("prepare", project=other.project, title="Wrong source", source="hermes-agent")
    candidate = repair("prepare", project=other.project, title="Galère only")
    (Path(candidate["path"]) / "extra").write_text("Local fix")
    repair(
        "propose",
        id=candidate["id"],
        diagnosis="Local",
        test="test",
        before="bad",
        after="ok",
        rollback="undo",
    )
    with pytest.raises(Error, match="hermes-agent"):
        repair("upstream.review", **dict(draft, id=candidate["id"]))
    assert not remote["grants"]


def test_upstream_rechecks_authorization_between_writes(hermes_repair, monkeypatch):
    from galere import github

    lab, tool, draft, remote, _ = hermes_repair
    topic = tool("upstream.review", **draft)
    lab.operator("forum.reply", topic=topic, body="@RepairService publish")
    send = github.request

    def withdraw(*args):
        reply = send(*args)
        if args[2].endswith("/git/refs"):
            lab.operator("forum.reply", topic=topic, body="Stop before opening the PR")
        return reply

    monkeypatch.setattr(github, "request", withdraw)
    with pytest.raises(Error, match="authorization"):
        tool("upstream.publish", topic=topic)
    assert remote["writes"] == ["/git/trees", "/git/commits", "/git/refs"]
    assert "pull_request" not in tool("repairs")[0]["details"]
    lab.operator("forum.reply", topic=topic, body="@RepairService publish")
    assert tool("upstream.publish", topic=topic)["head"] == "a" * 40
    assert remote["writes"] == ["/git/trees", "/git/commits", "/git/refs", "/pulls"]


def test_workspace_devices_and_card_admission(tmp_path, monkeypatch):
    volume = tmp_path / "volume"
    volume.mkdir()
    lab = Lab(
        tmp_path / "data",
        project_scratch_directory=str(volume),
        schedules={"job": {"agent": "Reviewer", "cron": "* * * * *"}},
    )
    other = lab.service.projects.create(project(name="Other", project_scratch_directory=str(volume)))
    assert "workspace_disks" not in lab.engine.sample()
    device = lab.store.root.stat().st_dev + 1
    monkeypatch.setattr(scheduler, "workspace_device", lambda root: (volume, device))
    monkeypatch.setattr(scheduler, "disk_free", lambda path: 100)
    lab.t += 1
    value = lab.engine.sample()
    assert value["disk_mib"] == lab.metrics["disk_mib"]
    assert value["workspace_disks"] == {str(device): dict(free_mib=100, projects=[lab.project, other])}
    assert str(volume) not in str(value)
    lab.create()
    lab.engine.tick()
    assert not lab.pending
    assert lab.operator("run", job="job")
    job = lab.active("Reviewer")
    assert workspace.directory(lab.store, job) == lab.store.root / "work/jobs" / job["id"]
    stats = lab.service.read("stats", dict(project=lab.project))
    assert stats["samples"][-1]["workspace_disks"] == value["workspace_disks"]
    refused = next(r for r in stats["timeline"] if r["kind"] == "refusal")
    assert refused["reason"] == "workspace_disk"
    assert refused["workspace_mib"] == 100
    monkeypatch.setattr(scheduler, "disk_free", lambda path: 8192)
    lab.act("Reviewer")
    assert lab.active("Developer")


@pytest.mark.parametrize("custom", [True, False])
def test_park_action_releases_measured_card_folder(tmp_path, monkeypatch, custom):
    from .test_cards import change

    volume = tmp_path / "volume"
    volume.mkdir()
    lab = Lab(tmp_path / "data", project_scratch_directory=str(volume) if custom else "")
    monkeypatch.setattr(host, "installation", lambda: (lab.store, None))
    monkeypatch.setattr("galere.service.Service", lambda store: lab.service)
    card = lab.create()
    lab.engine.tick()
    folder = workspace.directory(lab.store, lab.active("Developer"))
    folder.mkdir(parents=True)
    artifact = folder / ".artifact"
    artifact.write_bytes(os.urandom(1024 * 1024))
    lab.act("Developer")
    reviewer = workspace.directory(lab.store, lab.active("Reviewer"))
    reviewer.mkdir()
    (reviewer / "copy").hardlink_to(artifact)
    other = reviewer / "scratch"
    other.write_bytes(os.urandom(512 * 1024))
    outside = tmp_path / "keep"
    outside.mkdir()
    (outside / "data").write_bytes(os.urandom(2 * 1024 * 1024))
    link = reviewer / "link"
    link.symlink_to(outside, target_is_directory=True)
    change(lab, lambda cfg: cfg.update(project_scratch_directory=str(outside)))
    queued = lab.create()

    def usage(**data):
        return api.view(dict(action="workspace_usage", data=data))["value"]

    size = sum(p.lstat().st_blocks * 512 for p in (folder.parent, folder, artifact, reviewer, other, link))
    assert usage(project=lab.project) == {card: size, queued: 0}
    assert usage(card=card) == {card: size}
    assert usage(project="other") == {}
    assert api.action(
        dict(action="card.park", build=api.LOADED_BUILD, data=dict(project=lab.project, card=card))
    )["ok"]
    assert not lab.pending and not folder.parent.exists()
    assert (outside / "data").stat().st_size == 2 * 1024 * 1024
    assert usage(card=card) == {card: 0}
    detail = lab.service.read("detail", dict(card=card))
    assert detail["card"]["hold"] == "parked" and not detail["cleanup_pending"]


def test_park_retries_when_cleanup_leaves_files(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    card = lab.create()
    folder = lab.store.root / "work/cards" / card
    folder.mkdir(parents=True)
    (folder / "test").write_text("still here")
    lab.operator("card.park", card=card)
    with monkeypatch.context() as m:
        m.setattr(workspace, "_remove", lambda path: None)
        workspace.clean(lab.store)
    assert lab.service.read("detail", dict(card=card))["cleanup_pending"]
    assert workspace.usage(lab.store)[card] > 0
    with lab.store.transaction(read=True) as tx:
        assert not tx.one("SELECT 1 FROM events WHERE kind='workspace.cleaned' AND card=?", card)
    workspace.clean(lab.store)
    assert not folder.exists()
    assert not lab.service.read("detail", dict(card=card))["cleanup_pending"]
    assert workspace.usage(lab.store)[card] == 0


@pytest.fixture
def second_volume(tmp_path):
    import tempfile

    volume = Path("/dev/shm")
    if not os.access(volume, os.W_OK | os.X_OK) or volume.stat().st_dev == tmp_path.stat().st_dev:
        pytest.skip("Needs a second writable filesystem")
    with tempfile.TemporaryDirectory(dir=volume) as root:
        yield root


def test_disk_pressure_only_parks_cards_on_the_affected_volume(tmp_path, second_volume, monkeypatch):
    from .test_cards import change, waiting_workspace

    lab = Lab(tmp_path)
    older, healthy = waiting_workspace(lab)
    lab.t += 60
    change(lab, lambda cfg: cfg.update(project_scratch_directory=second_volume))
    monkeypatch.setattr(scheduler, "disk_free", lambda path: 8192)
    newer, affected = waiting_workspace(lab)
    change(lab, lambda cfg: cfg.update(project_scratch_directory=""))
    lab.boot()
    lab.t += 7 * 86400
    monkeypatch.setattr(scheduler, "disk_free", lambda path: 100)
    lab.engine.tick()
    assert lab.board()[newer]["hold"] == "parked" and not affected.parent.exists()
    assert healthy.exists() and not lab.board()[older]["hold"]
    lab.engine.tick()
    assert healthy.exists() and not lab.board()[older]["hold"]


def test_workspace_on_another_filesystem(tmp_path, second_volume):
    import shutil

    from .test_cards import change

    lab = Lab(tmp_path, project_scratch_directory=second_volume)
    with lab.store.transaction() as tx:
        tx.set_option("settings", Settings(disk_mib=0).model_dump())
    card = lab.create()
    lab.engine.tick()
    folder = workspace.directory(lab.store, lab.active("Developer"))
    folder.mkdir(parents=True)
    device = str(folder.stat().st_dev)
    change(lab, lambda cfg: cfg.update(project_scratch_directory=""))
    sample = lab.engine.sample()
    assert sample["disk_mib"] == lab.metrics["disk_mib"]
    disk = sample["workspace_disks"][device]
    assert disk["projects"] == [lab.project]
    # On an empty volume the free space can round up to the nearest 0.01 MiB.
    total_mib = round(shutil.disk_usage(second_volume).total / 1048576, 2)
    assert 0 <= disk["free_mib"] <= total_mib
    lab.operator("card.delete", card=card)
    lab.engine.reconcile()
    workspace.clean(lab.store)
    assert not folder.parent.exists()
    assert "workspace_disks" not in lab.engine.sample()
