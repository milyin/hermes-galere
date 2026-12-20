from __future__ import annotations

import os
import sqlite3
import subprocess
from pathlib import Path

import pytest

from galere import activation, api, host, logs, repairs, workspace
from galere.config import Settings
from galere.scheduler import complete, slots
from galere.store import Error, Store, Tx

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

    assert not notices()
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
    lab.act("Reviewer", "accept")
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
    assert record["build"] == activation.LOADED_BUILD
    path = Path(record["path"])
    assert (path / "ruff.toml").is_file() and (path / "scripts/catalog_entry.py").is_file()
    original = host.PACKAGE / "galere/prompts/Reviewer.md"
    content = original.read_text()
    prompt_path = path / "galere/prompts/Reviewer.md"
    assert prompt_path.read_text() == content

    def check():
        return "pass" if "Test synthetic fixture 12345." in prompt_path.read_text() else "fail"

    assert check() == "fail"
    data = dict(
        id=record["id"],
        diagnosis="Missing test step",
        test="Check the Reviewer prompt",
        before=check(),
        after="pass",
        rollback="Reinstall the previous plugin revision",
    )
    with pytest.raises(Error, match="patch"):
        tool("propose", **data)
    prompt_path.write_text(content + "\nTest synthetic fixture 12345.\n")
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


def test_reject_future_schema(tmp_path):
    store = Store(tmp_path)
    with sqlite3.connect(store.path) as db:
        db.execute("PRAGMA user_version=999")
    with pytest.raises(Error, match="newer"):
        Store(tmp_path)
