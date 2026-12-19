"""Replayed project planning, including a reviewed investigation with unresolved gaps."""

import json

import pytest

from galere import cards, prompts, roadmap
from galere.config import Project
from galere.store import Error

from .fake import HEAD, ISSUE, Lab, item, project

CHILD = ISSUE + "1"
SECOND = ISSUE + "2"
PLAN = ISSUE + "#issuecomment-1"
QA = ISSUE + "#issuecomment-2"
DECISION = ISSUE + "#issuecomment-3"
PLAN_JOB = {"plan": {"agent": "Architect", "cron": "0 8 * * *"}}


def objective(lab, url=ISSUE):
    lab.forge.open(url)
    lab.forge.label(url, "Umbrella")
    return lab.tool("intake", issue=url)


def assessment(lab, run, source=ISSUE, *, children=(CHILD,), priority=900, verify=False, extra=""):
    note = item(
        "example[bot]",
        source + "#issuecomment-1",
        "\n".join(
            [
                "Galère plan / build",
                f"Priority: {priority}",
                "Status: verify" if verify else "Status: tracking",
                "Retain the user-visible contract. Verify once integrated.",
                *(f"- [{'x' if verify else ' '}] {url} Test the contract" for url in children),
                f"Target: demo/project@{HEAD}",
                extra,
                prompts.signature(run),
            ]
        ),
        updated_at="2026-01-01T04:00:00Z",
    )
    notes = lab.forge.issues[source]["comments_log"]
    notes[:] = [n for n in notes if n["html_url"] != note["html_url"]] + [note]
    return note


def publish(lab, **kw):
    lab.engine.tick()
    run = lab.active("Architect")
    note = assessment(lab, run, **kw)
    lab.act("Architect", reason="Plan updated")
    lab.tool("scan")
    return note


def candidate(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    parent = objective(lab)
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["state"] = "closed"
    note = publish(lab, verify=True)
    lab.engine.tick()
    qa = lab.active("QA")
    assert qa["card"] == parent and qa["context"]["links"] == dict(task=ISSUE, plan=PLAN)
    assert qa["context"]["verification"]["targets"] == lab.forge.targets
    assert "Independently verify the whole objective" in lab.trace[-1]["prompt"]
    report = item(
        "example[bot]",
        QA,
        f"Verified {PLAN} at {HEAD}\n" + prompts.signature(qa),
        updated_at="2026-01-01T04:10:00Z",
    )
    lab.forge.issues[ISSUE]["comments_log"].append(report)
    return lab, parent, note, report


def approve(lab, parent):
    lab.act("QA", links=dict(task=ISSUE, plan=PLAN, report=QA))
    assert lab.board()[parent]["phase"] == "approval"
    decision = item("operator", DECISION, "Close this objective", updated_at="2026-01-01T05:00:00Z")
    lab.forge.issues[ISSUE]["comments_log"].append(decision)
    return decision


def test_new_project_daily_plan_and_reserving_separate_label():
    config = project()
    del config["schedules"]
    parsed = Project.parse(config)
    assert parsed["schedules"]["plan"]["cron"] == "0 8 * * *"
    assert parsed["schedules"]["plan"]["enabled"]
    assert parsed["pipelines"]["planning"]["steps"] == ["Architect", "QA"]
    for fields in (
        {"label": "Umbrella"},
        {"routes": {"UMBRELLA": "standard"}},
        {"peers": {"umbrella": "dev"}},
    ):
        with pytest.raises(Error, match="Reserve umbrella"):
            Project.parse(config | fields)
    # Loading a legacy project preserves any user-defined pipeline and schedule.
    old = project(pipelines={"standard": {}, "planning": {}, "planning2": {}})
    restored = Project.parse(old)
    assert not restored["schedules"] and restored["pipelines"]["planning3"]["tracking"]
    assert Project.parse(restored) == restored


def test_batch_ordering_survives_restart_and_targets_are_never_blocking_edges(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB, routes={"urgent": "standard"})
    first = objective(lab)
    other = objective(lab, ISSUE + "5")
    lab.forge.label(ISSUE, "urgent")
    lab.engine.tick()
    run = lab.active("Architect")
    assert run["config"]["trigger"] == "idle"
    assert set(p["links"]["task"] for p in run["context"]["planning"]["objectives"]) == {ISSUE, ISSUE + "5"}
    assert "Galère plan / build" in lab.trace[-1]["prompt"]
    sample = json.loads(lab.trace[-1]["prompt"].split("Format\n")[-1])
    assert "links" not in sample and cards.decode(json.dumps(sample), run)["status"] == "ready"
    assert cards.decode(json.dumps(dict(sample, links={})), run) == sample
    assessment(lab, run, children=[SECOND, CHILD])
    assessment(lab, run, source=ISSUE + "5", children=[ISSUE + "6"], priority=700)
    lab.act("Architect", links={}, memory="Plan uses the public contract.")
    lab.boot()
    lab.tool("scan")
    assert lab.board()[first]["phase"] == lab.board()[other]["phase"] == "tracking"
    children = {}
    for link in (ISSUE + "6", CHILD, SECOND):
        lab.forge.open(link, author="example[bot]")
        children[link] = lab.tool("intake", issue=link)
    board = lab.board()
    assert board[first]["effective"] == board[children[SECOND]]["effective"] == 900
    assert board[other]["effective"] == board[children[ISSUE + "6"]]["effective"] == 700
    assert board[children[CHILD]]["parents"] == [first]
    assert not any(c["dependencies"] for c in board.values())
    assert board[children[SECOND]]["position"] == 1
    lab.engine.tick()
    assert lab.active("Developer")["card"] == children[SECOND]
    lab.t += 60
    # Change priorities in the external source without interrupting an active turn.
    assessment(lab, run, source=ISSUE + "5", children=[ISSUE + "6"], priority=950)
    lab.tool("scan")
    lab.act("Developer", "blocked")
    assert lab.active("Developer")["card"] == children[ISSUE + "6"]


def test_authenticated_source_only_and_priority_recovery(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    parent = objective(lab)
    note = publish(lab)
    assert lab.board()[parent]["effective"] == 900
    notes = lab.forge.issues[ISSUE]["comments_log"]
    for bad in [
        dict(user={"login": "outsider"}),
        dict(body=note["body"].replace("Architect ", "Developer ")),
        dict(body=note["body"].replace("plan / build", "plan / other")),
    ]:
        fake = dict(note, updated_at="2026-01-02T00:00:00Z", html_url=PLAN + "23") | bad
        fake["body"] = fake["body"].replace("900", "9999")
        notes.append(fake)
    lab.tool("scan")
    assert lab.board()[parent]["effective"] == 900
    with pytest.raises(Error):
        roadmap.parse(
            Project.parse(project()),
            ISSUE,
            lab.forge.issues[ISSUE],
            dict(note, body=note["body"].replace("demo/project", "elsewhere/repo")),
        )
    lab.operator("card.park", card=parent)
    note["body"] = note["body"].replace("900", "800")
    lab.tool("scan")
    assert lab.board()[parent]["effective"] == 900
    lab.operator("card.unpark", card=parent)
    lab.tool("scan")
    assert lab.board()[parent]["effective"] == 800


def test_manager_sees_planned_work_in_dispatch_order_before_intake(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    parent = objective(lab)
    other = objective(lab, ISSUE + "5")
    lab.engine.tick()
    run = lab.active("Architect")
    assessment(lab, run, children=[SECOND, CHILD])
    shared = ISSUE + "6"
    assessment(lab, run, source=ISSUE + "5", children=[CHILD, shared], priority=700)
    lab.act("Architect")
    # GitHub's list order can be the opposite of the desired intake order.
    for url in (shared, CHILD, SECOND):
        lab.forge.open(url, author="example[bot]")
    scan = lab.tool("scan")
    assert [i["url"] for i in scan["issues"][:3]] == [SECOND, CHILD, shared]
    assert set(lab.board()) == {parent, other}
    for entry in scan["issues"][:3]:
        key = lab.tool("intake", issue=entry["url"])
        row = lab.board()[key]
        assert (entry["plan_priority"], entry["position"]) == (row["effective"], row["position"])
        if entry["url"] == CHILD:
            assert row["parents"] == [parent, other]
    assert set(row["parents"]) == {other}
    lab.forge.issues[SECOND]["html_url"] = SECOND.replace("demo/project", "Demo/Project")
    assert lab.tool("scan")["issues"][0]["position"] == 1


def test_convert_old_approved_breakdown_without_losing_history(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    lab.forge.open()
    parent = lab.tool("intake", issue=ISSUE)
    lab.engine.tick()
    lab.act("Developer", links={"task": ISSUE, "delivery": ISSUE.replace("issues/1", "pull/3")})
    lab.act("Reviewer", "approved")
    # Simulate the legacy card saved before report routing existed.
    lab.operator("card.edit", card=parent, links={"task": ISSUE, "report": PLAN})
    with pytest.raises(Error, match="umbrella"):
        lab.operator("card.track", card=parent)
    lab.forge.label(ISSUE, "umbrella")
    assert lab.tool("intake", issue=ISSUE) == parent
    with pytest.raises(Error, match="umbrella"):
        lab.tool("confirm", card=parent)
    assert lab.operator("card.track", card=parent) == parent
    row = lab.board()[parent]
    assert row["phase"] == "tracking" and row["generation"] == 2 and row["links"] == {"task": ISSUE}
    assert not lab.service.read("overview", {})["notices"]
    assert len(lab.service.read("detail", {"card": parent})["runs"]) == 2
    assert not lab.engine.reserve_next(lab.project)
    lab.engine.tick()
    assert lab.active("Architect")


def test_reviewed_delivery_wakes_planner_empty_board_does_not_repeat(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    parent = objective(lab)
    publish(lab)
    for i in range(1, 6):
        lab.t = 60 * i
        lab.tool("scan")
        lab.engine.tick()
        assert not lab.pending
    lab.forge.open(CHILD)
    child = lab.tool("intake", issue=CHILD)
    lab.engine.tick()
    lab.act("Developer", links={"task": CHILD, "delivery": CHILD.replace("issues", "pull")})
    lab.act("Reviewer", "approved")
    assert lab.board()[child]["phase"] == "approval"
    lab.engine.tick()
    review = lab.active("Architect")
    assert review["config"]["trigger"] == "idle"
    assessment(lab, review, children=[SECOND, CHILD])
    lab.act("Architect")
    lab.tool("scan")
    assert lab.board()[parent]["phase"] == "tracking"
    assert lab.board()[parent]["plan"]["children"] == [SECOND, CHILD]
    lab.t += 3600
    lab.boot()
    lab.engine.tick()
    assert not lab.pending
    lab.forge.targets["demo/project"] = "3" * 40
    lab.tool("scan")
    lab.engine.tick()
    assert lab.active("Architect")
    lab.act("Architect")
    lab.t += 360
    lab.forge.issues[ISSUE]["comments_log"].append(item("operator", DECISION, "Focus on compatibility"))
    lab.tool("scan")
    lab.engine.tick()
    assert lab.active("Architect")


def test_tracking_waits_for_closed_tasks_and_real_integration(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    parent = objective(lab)
    lab.forge.open(CHILD)
    publish(lab, verify=True)
    assert lab.board()[parent]["phase"] == "tracking"
    assert "still open" in lab.board()[parent]["reason"]
    lab.forge.issues[CHILD]["state"] = "closed"
    lab.tool("scan")
    assert lab.board()[parent]["phase"] == "tracking"
    lab.t += 320
    publish(lab, verify=True, extra="Retested after closure.")
    assert lab.board()[parent]["phase"] == "work"


def test_qa_rejection_returns_to_planning_without_spinning(tmp_path):
    lab, parent, note, _ = candidate(tmp_path)
    lab.act(
        "QA",
        "changes_requested",
        links=dict(task=ISSUE, plan=PLAN, report=QA),
        reason="Integration regressed",
    )
    lab.tool("scan")
    assert lab.board()[parent]["phase"] == "tracking" and not lab.pending
    lab.t += 360
    lab.engine.tick()
    objective = lab.active("Architect")["context"]["planning"]["objectives"][0]
    assert objective["links"]["report"] == QA and "regressed" in objective["reason"]
    lab.act("Architect")
    lab.tool("scan")
    assert lab.board()[parent]["phase"] == "tracking"
    note["body"] += "\nFresh checks."
    lab.tool("scan")
    lab.engine.tick()
    assert lab.active("QA")


def test_final_agreement_must_follow_verified_qa_report(tmp_path):
    lab, parent, _, report = candidate(tmp_path)
    decision = approve(lab, parent)
    with pytest.raises(Error, match="operator"):
        lab.tool("confirm", card=parent)
    decision["updated_at"] = "2026-01-01T03:00:00Z"
    with pytest.raises(Error, match="agreement"):
        lab.tool("confirm", card=parent, comment=DECISION)
    decision["updated_at"] = "2026-01-01T05:00:00Z"
    body = report["body"]
    report["body"] = body.replace(HEAD, "outdated")
    with pytest.raises(Error, match="verified revisions"):
        lab.tool("confirm", card=parent, comment=DECISION)
    report["body"] = body
    lab.tool("confirm", card=parent, comment=DECISION)
    lab.tool("scan")
    assert lab.board()[parent]["phase"] == "verify" and not lab.pending
    lab.tool("close", card=parent)
    assert lab.forge.issues[ISSUE]["state"] == "closed" and lab.board()[parent]["closed"]


@pytest.mark.parametrize("change", ["plan", "target", "child", "scope"])
def test_stale_evidence_invalidates_approval(tmp_path, change):
    lab, parent, note, _ = candidate(tmp_path)
    approve(lab, parent)
    lab.tool("confirm", card=parent, comment=DECISION)
    if change == "target":
        lab.forge.targets["demo/project"] = "2" * 40
    if change == "plan":
        note["body"] = note["body"].replace("verify", "tracking")
    if change == "child":
        lab.forge.issues[CHILD]["state"] = "open"
    if change == "scope":
        lab.forge.issues[ISSUE]["body"] = "Additional requirement"
    with pytest.raises(Error):
        lab.tool("close", card=parent)
    lab.tool("scan")
    assert lab.board()[parent]["phase"] in {"tracking", "work"}
    assert lab.board()[parent]["acceptance"] is None
    assert lab.forge.issues[ISSUE]["state"] == "open"


def test_verification_rechecks_real_publication_before_exposing_approval(tmp_path):
    from galere.manager import Manager
    from galere.scheduler import complete

    lab, parent, _, report = candidate(tmp_path)
    manager = Manager(lab.store, lab.project, lab.forge)
    qa = lab.active("QA")
    response = json.dumps(
        dict(request=qa["request"], status="ready", links=dict(task=ISSUE, plan=PLAN, report=QA))
    )
    roadmap.verify_reply(manager, qa, response)
    report["user"]["login"] = "outsider"
    with pytest.raises(Error, match="current signed QA report"):
        roadmap.verify_reply(manager, qa, response)
    report["user"]["login"] = "example[bot]"
    lab.forge.targets["demo/project"] = "2" * 40
    with pytest.raises(roadmap.Reassess) as changed:
        roadmap.verify_reply(manager, qa, response)
    lab.pending.clear()
    complete(lab.store, qa["request"], error=str(changed.value), metrics={"reassess": True})
    lab.engine.tick()
    assert lab.board()[parent]["phase"] == "tracking"
    assert not lab.service.read("overview", {})["notices"]


def test_false_verification_cannot_start_qa_or_self_trigger(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    parent = objective(lab)
    lab.forge.open(CHILD)
    note = publish(lab)
    note["body"] = note["body"].replace("tracking", "verify")
    lab.tool("scan")
    assert "checklist" in lab.board()[parent]["reason"]
    lab.t += 301
    lab.engine.tick()
    lab.act("Architect")
    lab.t += 301
    lab.tool("scan")
    lab.engine.tick()
    assert not lab.pending and lab.board()[parent]["phase"] == "tracking"


def test_reactive_planning_honors_pause_pressure_overlap_and_job_toggle(tmp_path):
    lab = Lab(tmp_path, schedules={"plan": {**PLAN_JOB["plan"], "enabled": False}}, slots=2)
    objective(lab)
    lab.engine.tick()
    assert not lab.pending
    data = lab.tool("configuration")
    data["config"]["schedules"]["plan"]["enabled"] = True
    lab.operator("configure", **data)
    lab.operator("pause")
    lab.engine.tick()
    assert not lab.pending
    lab.service.projects.pause(lab.project, False)
    lab.metrics["available_mib"] = 0
    lab.engine.tick()
    assert not lab.pending
    lab.metrics["available_mib"] = 8192
    lab.engine.tick()
    plan = lab.active("Architect")
    lab.t += 300
    objective(lab, SECOND)
    lab.engine.tick()
    assert lab.active("Architect") == plan
    lab.t += 3
    assert lab.operator("run", job="plan") is None
    lab.act("Architect")
    lab.t += 60
    lab.engine.tick()
    assert lab.active("Architect")["id"] != plan["id"]
    lab.act("Architect")
    lab.t += 3600
    lab.engine.tick()
    assert not lab.pending


def test_project_with_no_more_open_tasks_reconsiders_the_last_delivery_once(tmp_path):
    from .test_manager import deliver, land

    lab = Lab(tmp_path, schedules=PLAN_JOB)
    key = deliver(lab)
    land(lab, key)
    lab.tool("close", card=key)
    lab.engine.tick()
    planner = lab.active("Architect")
    assert planner["context"]["planning"]["trigger"] == "idle"
    assert planner["context"]["planning"]["recent_results"][0]["task"] == ISSUE
    lab.act("Architect")
    lab.t += 601
    lab.engine.tick()
    assert not lab.pending


def test_priority_order_propagates_through_real_prerequisites(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    objective(lab)
    publish(lab, children=[SECOND, CHILD])
    keys = []
    for url in (CHILD, SECOND, ISSUE + "4"):
        lab.forge.open(url)
        keys.append(lab.tool("intake", issue=url))
    lab.tool("dependencies", card=keys[1], dependencies=[keys[2]])
    lab.engine.tick()
    assert lab.active("Developer")["card"] == keys[2]
    assert lab.board()[keys[2]]["effective"] == 900


def test_tied_priorities_are_returned_once_to_the_architect(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    other = ISSUE + "5"
    objective(lab)
    objective(lab, other)
    lab.engine.tick()
    run = lab.active("Architect")
    assessment(lab, run)
    note = assessment(lab, run, source=other)
    lab.act("Architect")
    lab.tool("scan")
    lab.t += 320
    lab.engine.tick()
    assert lab.active("Architect")["context"]["planning"]["priority_ties"] == [[ISSUE, other]]
    lab.act("Architect")
    lab.t += 320
    lab.tool("scan")
    lab.engine.tick()
    assert not lab.pending
    note["body"] = note["body"].replace("Priority: 900", "Priority: 700")
    lab.tool("scan")
    lab.engine.tick()
    assert not lab.pending
    assert {r["effective"] for r in lab.board().values()} == {700, 900}


def test_missing_publication_after_success_has_one_recovery_pass(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    key = objective(lab)
    lab.tool("scan")
    assert not lab.board()[key]["reason"]
    lab.engine.tick()
    lab.act("Architect")
    lab.tool("scan")
    assert "No signed plan" in lab.board()[key]["reason"]
    lab.t += 301
    lab.engine.tick()
    lab.act("Architect")
    lab.t += 301
    lab.tool("scan")
    lab.engine.tick()
    assert not lab.pending
    lab.operator("card.route", card=key)
    publish(lab)
    assert not lab.board()[key]["reason"] and lab.board()[key]["effective"] == 900


def test_uncompleted_closed_and_unchecked_items_cannot_pass_verification(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    key = objective(lab)
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD].update(state="closed", state_reason="not_planned")
    note = publish(lab, verify=True)
    assert "without completion" in lab.board()[key]["reason"]
    lab.forge.issues[CHILD].update(state_reason="completed")
    note["body"] += f"\n* [ ] {SECOND} Further work"
    lab.tool("scan")
    assert lab.board()[key]["phase"] == "tracking" and "checklist" in lab.board()[key]["reason"]
