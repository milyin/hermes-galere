import pytest

from galere import logs
from galere.diagnostics import operation
from galere.store import Error

from .fake import Lab, project


def test_run_feed_matches_events_with_occurrences_and_scope(tmp_path):
    lab = Lab(tmp_path, schedules={"audit": {"agent": "Reviewer", "cron": "* * * * *"}})

    def feed(**filters):
        return lab.service.read("runs", {"project": lab.project, **filters})

    other = lab.service.projects.create(project(name="Another"), paused=False)
    lab.service.operator("card.create", dict(project=other, title="Other work", links={"task": "other"}))
    card = lab.create(title="Important task")
    lab.engine.tick()
    with operation(lab.store, "run", {"project": lab.project}) as action:
        assert not lab.operator("run", job="audit")
        action.outcome(None)
    rows = feed()["rows"]
    assert len(rows) == 2
    assert feed(state="active")["rows"][0]["card"] == card
    assert feed(query="important")["rows"][0]["operation"] == "develop"
    skip = feed(state="skipped", cause="manual")["rows"]
    assert len(skip) == 1 and skip[0]["reason"] == "slots" and skip[0]["worker"] == "Reviewer"
    assert skip[0]["log_action"] == "run" and skip[0]["log_id"]
    assert not feed(query="Other work")["rows"]
    combined = feed(project="", scope="project")["rows"]
    assert {r["project"] for r in combined} == {other, lab.project}
    assert [r for r in combined if r["project"] == lab.project] == rows
    assert feed(project="", query="Other work")["rows"][0]["project"] == other
    latest = feed(project="", limit=1)
    assert latest["rows"] + feed(project="", before=latest["before"])["rows"] == combined
    assert not feed(project="", scope="installation")["rows"]
    local = lab.service.read("overview", {"project": lab.project})
    assert "boards" not in local
    overview = lab.service.read("overview", {"project": lab.project, "compact": True, "installation": True})
    assert "cards" not in overview["boards"][lab.project]
    board = overview["boards"][other]
    assert board["resources"] == [{"name": "demo/project", "branch": "main"}]
    assert "snapshot" not in board["cards"][0]
    assert board["cards"][0]["step_links"] == {"current": {"worker": "Developer"}, "outcome": None}
    assert board["cards"][0]["destination"]["worker"] == "Developer"
    assert board["cards"][0]["run_state"] == "running"
    assert not feed(scope="installation")["rows"]
    first = feed(limit=1)
    assert first["rows"] + feed(before=first["before"])["rows"] == rows
    lab.t += 64
    lab.engine.tick()
    assert feed(cause="schedule")["rows"][0]["state"] == "skipped"
    assert len(feed(job="audit", since=lab.epoch + 30)["rows"]) == 1
    assert feed(cause="card")["rows"][0]["card"] == card


def test_result_and_run_events_survive_job_removal(tmp_path):
    lab = Lab(tmp_path, schedules={"daily": {"agent": "Reviewer", "cron": "0 12 * * *"}})
    run = lab.operator("run", job="daily")
    lab.act("Reviewer")
    p = lab.service.read("overview", {})["project"]
    lab.operator("configure", revision=p["revision"], config={**p["config"], "schedules": {}})
    rows = lab.service.read("runs", dict(project=lab.project, result="ready"))["rows"]
    assert len(rows) == 1 and rows[0]["id"] == run and rows[0]["cause"] == "manual"
    session = lab.service.read("session", dict(run=run))
    assert {"run.started", "run.finished"} <= {r["kind"] for r in session["events"]}
    assert "cron_prompt" not in session["run"]["config"]
    for bad in (dict(limit=0), dict(before=[]), dict(since=-1), dict(query={}), dict(scope="everyone")):
        with pytest.raises(Error):
            lab.service.read("runs", dict(project=lab.project, **bad))


def test_effective_prompt_is_redacted_across_chunks_and_prunable(tmp_path):
    lab = Lab(tmp_path)
    lab.create()
    lab.engine.tick()
    run = lab.active("Developer")
    log = logs.Log(lab.store, run, ["private-synthetic-value"])
    log.prompt("x" * 14998 + "private-synthetic-value" + "y" * 30000)
    saved = lab.service.read("session", dict(run=run["id"]))
    assert (
        "".join(r["text"] for r in saved["items"] if r["kind"] == "prompt")
        == "x" * 14998 + "[redacted]" + "y" * 30000
    )
