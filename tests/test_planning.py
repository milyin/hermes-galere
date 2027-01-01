"""Replayed project planning, including a reviewed investigation with unresolved gaps."""

import json

import pytest

from galere import cards, documents, prompts, protocol, roadmap, runtime, workspace
from galere.config import Project
from galere.github import Unavailable
from galere.manager import Manager
from galere.store import Error

from .fake import HEAD, ISSUE, Lab, item, project

CHILD = ISSUE + "1"
SECOND = ISSUE + "2"
PLAN = ISSUE + "#issuecomment-1"
REVIEW = ISSUE + "#issuecomment-2"
DECISION = ISSUE + "#issuecomment-3"
PLAN_JOB = {"plan": {"agent": "Architect", "assignment": "plan", "cron": "0 8 * * *"}}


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
    # Reconcile the global publication before the next dispatch.
    assert run["job"] == "plan"
    lab.reply(run["request"], reason="Plan updated")
    lab.engine.reconcile()
    lab.reconcile_sources()
    return note


def candidate(tmp_path, *, extra="", **config):
    lab = Lab(tmp_path, schedules=PLAN_JOB, **config)
    parent = objective(lab)
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["state"] = "closed"
    lab.engine.tick(timers=False)
    architect = lab.active("Architect")
    assert architect["card"] == parent and "assessment" in architect["context"]
    note = assessment(lab, architect, verify=True, extra=extra)
    lab.act("Architect", links=dict(task=ISSUE, plan=PLAN))
    reviewer = lab.active("Reviewer")
    assert reviewer["card"] == parent and reviewer["context"]["links"] == dict(task=ISSUE, plan=PLAN)
    assert reviewer["context"]["verification"]["targets"] == lab.forge.targets
    assert "Independently verify the whole objective" in lab.trace[-1]["prompt"]
    report = item(
        "example[bot]",
        REVIEW,
        f"Verified {PLAN} at {HEAD}\n" + prompts.signature(reviewer),
        updated_at="2026-01-01T04:10:00Z",
    )
    lab.forge.issues[ISSUE]["comments_log"].append(report)
    return lab, parent, note, report


def approve(lab, parent):
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
    assert lab.board()[parent]["phase"] == "approval"
    decision = item("operator", DECISION, "Close this objective", updated_at="2026-01-01T05:00:00Z")
    lab.forge.issues[ISSUE]["comments_log"].append(decision)
    return decision


@pytest.mark.parametrize("change", ["reopen", "review"])
def test_timeline_records_one_move_when_reconsidering_an_umbrella(tmp_path, change):
    lab, parent, _, report = candidate(tmp_path)
    lab.t = 1010
    approve(lab, parent)
    lab.t = 1020
    if change == "reopen":
        lab.forge.issues[CHILD]["state"] = "open"
    else:
        report["body"] += "\nNew findings"
    lab.reconcile_sources()
    target = "tasks" if change == "reopen" else "assess"
    assert lab.board()[parent]["node"] == target
    if change == "reopen":
        lab.t = 1030
        lab.forge.issues[CHILD]["state"] = "closed"
        lab.reconcile_sources()
        lab.engine.tick(timers=False)
    for project_id in ("", lab.project):
        past = lab.service.read(
            "stats", dict(project=project_id, start=lab.epoch + 1019, end=lab.epoch + 1021)
        )
        assert past["lanes"][0]["node"] == "assess"
        (mark,) = past["timeline"]
        assert mark["kind"] == "status" and mark["card"] == parent
        assert mark["event"] == ("plan.reconsider" if change == "reopen" else "pipeline.transition")
        assert mark["at"] == lab.epoch + 1020 and mark["initiator"] == "GitHubManager"
        details = mark["details"]
        assert details["pipeline"] == details["destination"] == "umbrella"
        assert details["step"] == "decision" and details["state"] == target


def test_timeline_marks_a_circular_plan_only_when_it_blocks_the_card(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    lab.t = 1000
    objective(lab)
    card = objective(lab, CHILD)
    lab.engine.tick()
    run = lab.active("Architect")
    assessment(lab, run, ISSUE, children=[CHILD])
    assessment(lab, run, CHILD, children=[ISSUE])
    lab.reply(run["request"], reason="Plan updated")
    lab.engine.reconcile()
    for at in (1020, 1030):
        lab.t = at
        lab.reconcile_sources()
        assert lab.board()[card]["phase"] == "blocked"
    lab.t = 1040
    lab.operator("card.retry", card=card)
    for project_id in ("", lab.project):
        stats = lab.service.read("stats", dict(project=project_id))
        block, retry = [e for e in stats["timeline"] if e["kind"] == "status"]
        assert block["card"] == card and block["at"] == lab.epoch + 1020
        assert block["initiator"] == "GitHubManager" and block["event"] == "plan.cycle"
        assert block["details"] == dict(pipeline="umbrella", step="tasks", target="Blocked", generation=1)
        assert retry["event"] == "card.retry"
        repeated = lab.service.read(
            "stats", dict(project=project_id, start=lab.epoch + 1029, end=lab.epoch + 1031)
        )
        assert not repeated["timeline"]


def test_new_project_daily_plan_and_reserving_separate_label():
    config = project()
    del config["schedules"]
    parsed = Project.parse(config)
    assert parsed["schedules"]["plan"]["cron"] == "0 8 * * *"
    assert parsed["schedules"]["plan"]["enabled"]
    assert list(parsed["pipelines"]) == ["develop", "report", "umbrella"]
    assert parsed["steps"]["verify_goal"]["worker"] == "Reviewer"
    assert "QA" not in parsed["workers"] and "qa" not in parsed["schedules"]
    with pytest.raises(Error, match="Reserve umbrella"):
        Project.parse(config | {"label": "Umbrella"})
    for retired in ("routes", "peers"):
        assert retired not in parsed
        with pytest.raises(Error, match="unrecognized field"):
            Project.parse(config | {retired: {}})
    assert Project.parse(parsed) == parsed


def test_batch_ordering_survives_restart_and_targets_are_never_blocking_edges(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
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
    with pytest.raises(Error, match="unknown fields"):
        cards.decode(json.dumps(dict(sample, links={})), run)
    assessment(lab, run, children=[SECOND, CHILD])
    assessment(lab, run, source=ISSUE + "5", children=[ISSUE + "6"], priority=700)
    lab.reply(run["request"], memory="Plan uses the public contract.")
    lab.engine.reconcile()
    lab.boot()
    lab.reconcile_sources()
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
    lab.reconcile_sources()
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
    lab.reconcile_sources()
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
    lab.reconcile_sources()
    assert lab.board()[parent]["effective"] == 900
    lab.operator("card.unpark", card=parent)
    lab.reconcile_sources()
    assert lab.board()[parent]["effective"] == 800


def test_invalid_list_preserves_membership_until_an_explicit_correction(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    parent = objective(lab)
    lab.forge.open(CHILD)
    lab.forge.open(SECOND)
    note = publish(lab)
    prior = note["body"]
    assert lab.board()[parent]["unfinished"] == [CHILD]
    note["body"] = prior.replace("Priority: 900", "Priority: ???")
    lab.reconcile_sources()
    lab.engine.tick(timers=False)
    row = lab.board()[parent]
    assert not lab.pending and row["unfinished"] == [CHILD] and row["effective"] == 900
    note["body"] = prior.replace(CHILD, SECOND).replace("Priority: 900", "Priority: 123")
    lab.reconcile_sources()
    row = lab.board()[parent]
    assert row["unfinished"] == [SECOND] and row["effective"] == 123


def test_manager_sees_planned_work_in_dispatch_order_before_intake(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    parent = objective(lab)
    other = objective(lab, ISSUE + "5")
    lab.engine.tick()
    run = lab.active("Architect")
    assessment(lab, run, children=[SECOND, CHILD])
    shared = ISSUE + "6"
    assessment(lab, run, source=ISSUE + "5", children=[CHILD, shared], priority=700)
    lab.reply(run["request"])
    lab.engine.reconcile()
    # GitHub's list order can be the opposite of the desired intake order.
    for url in (shared, CHILD, SECOND):
        lab.forge.open(url, author="example[bot]")
    lab.reconcile_sources()
    rows = lab.tool("cards")
    assert {row["id"] for row in rows} == {parent, other}
    order = cards.planned_order(rows)
    assert sorted(order, key=order.get) == [SECOND, CHILD, shared]
    for url in sorted(order, key=order.get):
        key = lab.tool("intake", issue=url)
        row = lab.board()[key]
        rank, position, _ = order[url][0]
        assert (-rank, position) == (row["effective"], row["position"])
        if url == CHILD:
            assert row["parents"] == [parent, other]
    assert set(row["parents"]) == {other}


def test_convert_reviewed_card_to_umbrella_without_losing_history(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    lab.forge.open()
    parent = lab.tool("intake", issue=ISSUE)
    lab.engine.tick()
    delivery = ISSUE.replace("issues/1", "pull/3")
    lab.forge.publish(lab.active("Developer"), delivery, issue=ISSUE)
    lab.act("Developer", links={"task": ISSUE, "delivery": delivery})
    lab.forge.report(lab.active("Reviewer"), delivery)
    lab.act("Reviewer", "accept")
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
    workspace.clean(lab.store)
    lab.engine.tick(timers=False)
    assert lab.active("Architect")["card"] == parent


def test_reviewed_delivery_wakes_planner_empty_board_does_not_repeat(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    parent = objective(lab)
    publish(lab)
    for i in range(1, 6):
        lab.t = 60 * i
        lab.reconcile_sources()
        lab.engine.tick()
        assert not lab.pending
    lab.forge.open(CHILD)
    child = lab.tool("intake", issue=CHILD)
    lab.engine.tick()
    delivery = CHILD.replace("issues", "pull")
    lab.forge.publish(lab.active("Developer"), delivery, issue=CHILD)
    lab.act("Developer", links={"task": CHILD, "delivery": delivery})
    lab.forge.report(lab.active("Reviewer"), delivery)
    lab.act("Reviewer", "accept")
    assert lab.board()[child]["phase"] == "approval"
    lab.engine.tick()
    review = lab.active("Architect")
    assert review["config"]["trigger"] == "idle"
    assessment(lab, review, children=[SECOND, CHILD])
    lab.act("Architect")
    lab.reconcile_sources()
    assert lab.board()[parent]["phase"] == "tracking"
    assert lab.board()[parent]["plan"]["children"] == [SECOND, CHILD]
    lab.t += 3600
    lab.boot()
    lab.engine.tick()
    assert not lab.pending
    lab.forge.targets["demo/project"] = "3" * 40
    lab.reconcile_sources()
    lab.engine.tick()
    assert lab.active("Architect")
    lab.act("Architect")
    lab.t += 360
    lab.forge.issues[ISSUE]["comments_log"].append(item("operator", DECISION, "Focus on compatibility"))
    lab.reconcile_sources()
    lab.engine.tick()
    assert lab.active("Architect")


@pytest.mark.parametrize("change", ["", "objective", "revision"])
def test_plain_language_assessment_is_bound_to_the_actual_integrated_revisions(tmp_path, change):
    lab = Lab(tmp_path)
    parent = objective(lab)
    lab.engine.tick()
    run = lab.active("Architect")
    assert run["context"]["assessment"]["targets"] == {"demo/project": HEAD}
    notes = lab.forge.issues[ISSUE]["comments_log"]
    notes.append(
        item(
            "example[bot]",
            PLAN,
            "Les deux adaptateurs fonctionnent ensemble.\n" + prompts.signature(run),
            updated_at="2026-01-01T04:00:00Z",
        )
    )
    if change == "revision":
        lab.forge.targets["demo/project"] = "2" * 40
    elif change == "objective":
        lab.forge.issues[ISSUE]["body"] = "Support a third adapter."
    lab.act("Architect", links=dict(task=ISSUE, plan=PLAN))
    if change:
        assert lab.board()[parent]["node"] == "assess"
        assert lab.active("Architect")["context"]["assessment"]["targets"] == lab.forge.targets
        assert not lab.service.read("overview", {})["notices"]
        return
    reviewer = lab.active("Reviewer")
    assert reviewer["context"]["verification"]["targets"] == {"demo/project": HEAD}
    notes.append(
        item(
            "example[bot]",
            REVIEW,
            "I tested both adapters together and independently.\n" + prompts.signature(reviewer),
            updated_at="2026-01-01T04:10:00Z",
        )
    )
    approve(lab, parent)
    lab.reconcile_sources()
    lab.tool("confirm", card=parent, comment=DECISION)
    lab.tool("close", card=parent)
    assert lab.board()[parent]["closed"] and lab.forge.issues[ISSUE]["state"] == "closed"


@pytest.mark.parametrize("outcome", ["empty", "closed", "deleted"])
def test_more_work_requires_an_outstanding_task_even_after_renaming(tmp_path, outcome):
    cfg = Project.parse(project())
    choices = cfg["steps"]["assess"]["choices"]
    routes = cfg["pipelines"]["umbrella"]["states"]["assess"]["on"]
    choices["expand"] = choices.pop("more_work")
    routes["expand"] = routes.pop("more_work")
    lab = Lab(tmp_path, **cfg)
    parent = objective(lab)
    lab.forge.open(CHILD)
    if outcome == "closed":
        lab.forge.issues[CHILD]["state"] = "closed"
    if outcome == "deleted":
        child = lab.tool("intake", issue=CHILD)
        lab.operator("card.delete", card=child)
    lab.engine.tick()
    run = lab.active("Architect")
    assessment(lab, run, children=[] if outcome == "empty" else [CHILD])
    lab.act("Architect", "expand", links=dict(task=ISSUE, plan=PLAN))
    again = lab.active("Architect")
    assert again["session"] == run["session"] and again["purpose"] == "resend"
    assert "/links/plan" in again["context"]["previous_error"]
    assert "outstanding" in again["context"]["previous_error"]
    assert not lab.board()[parent]["plan"]
    lab.forge.open(SECOND)
    assessment(lab, again, children=[SECOND])
    lab.act("Architect", "expand", links=dict(task=ISSUE, plan=PLAN))
    assert lab.board()[parent]["unfinished"] == [SECOND] and not lab.pending


def test_outstanding_work_uses_the_same_reply_after_an_outage(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    objective(lab)
    lab.forge.open(CHILD)
    lab.engine.tick()
    run = lab.active("Architect")
    assessment(lab, run)
    raw = json.dumps(dict(request=run["request"], status="more_work", links=dict(task=ISSUE, plan=PLAN)))
    manager = Manager(lab.store, lab.project, lab.forge)

    def offline(url):
        raise Unavailable("Offline")

    with monkeypatch.context() as during:
        during.setattr(lab.forge, "issue_record", offline)
        with pytest.raises(Unavailable, match="Offline"):
            runtime.verify_worker(manager, run, raw, original=run["original"])
    del lab.forge.issues[CHILD]
    with pytest.raises(protocol.InvalidReply) as missing:
        runtime.verify_worker(manager, run, raw, original=run["original"])
    assert missing.value.path == "/links/plan"
    lab.forge.open(CHILD)
    receipt = runtime.verify_worker(manager, run, raw, original=run["original"])
    assert receipt["assessment"]["children"] == [CHILD]
    assert not receipt["assessment"]["candidate"]


def test_new_tasks_follow_the_configured_route_before_the_subtask_wait(tmp_path):
    cfg = Project.parse(project())
    cfg["steps"]["summarize"] = {
        "worker": "Architect",
        "prompt": "Explain the new work to the team. {{choices}}",
        "choices": {"sent": {"prompt": "The team has the summary."}},
    }
    states = cfg["pipelines"]["umbrella"]["states"]
    states["assess"]["on"]["more_work"] = {"to": "summarize"}
    states["summarize"] = {"step": "summarize", "on": {"sent": {"to": "tasks"}}}
    lab = Lab(tmp_path, **cfg)
    parent = objective(lab)
    lab.forge.open(CHILD)
    lab.engine.tick()
    run = lab.active("Architect")
    assert "operations" not in run["context"]
    assessment(lab, run)
    lab.act("Architect", "more_work", links=dict(task=ISSUE, plan=PLAN))
    assert lab.active("Architect")["config"]["definition"] == "summarize"
    lab.act("Architect", "sent")
    assert not lab.pending
    assert lab.board()[parent]["unfinished"] == [CHILD]
    assert lab.board()[parent]["node"] == "tasks"


def test_empty_list_assesses_once_and_more_work_waits_for_closure(tmp_path):
    lab = Lab(tmp_path, schedules={})
    parent = objective(lab)
    lab.forge.open(CHILD)
    lab.engine.tick()
    run = lab.active("Architect")
    assert run["card"] == parent
    assessment(lab, run)
    lab.act("Architect", "more_work", links=dict(task=ISSUE, plan=PLAN))
    assert lab.board()[parent]["unfinished"] == [CHILD] and not lab.pending
    task = lab.tool("intake", issue=CHILD)
    lab.operator("card.park", card=task)
    lab.engine.tick()
    assert lab.board()[parent]["phase"] == "tracking" and not lab.pending
    lab.operator("card.delete", card=task)
    lab.engine.tick()
    next_run = lab.active("Architect")
    assert next_run["session"] == run["session"]
    assert next_run["context"]["assessment"]["subtasks"] == {CHILD: "deleted"}
    assessment(lab, next_run, verify=True)
    lab.act("Architect", links=dict(task=ISSUE, plan=PLAN))
    assert lab.active("Reviewer")["card"] == parent


def test_reviewer_rejection_returns_to_same_card_for_assessment(tmp_path):
    lab, parent, note, _ = candidate(tmp_path)
    lab.act(
        "Reviewer",
        "decline",
        links=dict(task=ISSUE, plan=PLAN, report=REVIEW),
        reason="Integration regressed",
    )
    run = lab.active("Architect")
    assert run["card"] == parent and run["context"]["links"]["report"] == REVIEW
    assert "regressed" in run["context"]["reason"]
    assert "planning" not in run["context"]
    lab.forge.open(SECOND)
    assessment(lab, run, children=[SECOND])
    lab.act("Architect", "more_work", links=dict(task=ISSUE, plan=PLAN))
    lab.reconcile_sources()
    assert not lab.pending and lab.board()[parent]["phase"] == "tracking"


def test_final_agreement_must_follow_verified_review(tmp_path):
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
    with pytest.raises(Error, match="independent review changed"):
        lab.tool("confirm", card=parent, comment=DECISION)
    report["body"] = body
    lab.tool("confirm", card=parent, comment=DECISION)
    lab.reconcile_sources()
    assert lab.board()[parent]["phase"] == "verify" and not lab.pending
    lab.tool("close", card=parent)
    assert lab.forge.issues[ISSUE]["state"] == "closed" and lab.board()[parent]["closed"]


def completed_umbrella(lab, **changes):
    issue = lab.forge.issues[ISSUE]
    issue.update(
        state="closed",
        state_reason="completed",
        closed_by={"login": "Operator"},
        closed_at="2026-01-01T04:11:00Z",
    )
    issue.update(changes)
    return issue


@pytest.mark.parametrize("comment", [True, False])
def test_timeline_distinguishes_verified_consent_from_local_completion(tmp_path, comment):
    lab, parent, _, _ = candidate(tmp_path)
    lab.t = 1010
    if comment:
        approve(lab, parent)
    else:
        lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
        completed_umbrella(lab)
    lab.t = 1020
    lab.reconcile_sources()
    proof = lab.tool("confirm", card=parent, **({"comment": DECISION} if comment else {}))
    assert proof["operator"] == "operator"
    lab.t = 1030
    lab.boot()
    lab.tool("close", card=parent)
    for project_id in ("", lab.project):
        stats = lab.service.read(
            "stats", dict(project=project_id, start=lab.epoch + 1019, end=lab.epoch + 1031)
        )
        approval, completion = stats["timeline"]
        assert approval["at"] == lab.epoch + 1020 and completion["at"] == lab.epoch + 1030
        assert approval["actor"] == completion["actor"] == completion["initiator"] == "GitHubManager"
        assert approval["initiator"] == "operator"
        assert approval["details"]["step"] == "decision" and approval["details"]["state"] == "close"
        assert completion["details"]["step"] == "close" and completion["details"]["target"] == "Complete"
        assert DECISION not in str(approval) and REVIEW not in str(approval)

    # A legacy mark cannot borrow attribution from the card's current proof.
    with lab.store.transaction() as tx:
        tx.execute(
            "UPDATE events SET details=json_remove(details,'$.initiator') WHERE seq=?", approval["seq"]
        )
    past = lab.service.read("stats", dict(start=lab.epoch + 1019, end=lab.epoch + 1021))
    (legacy,) = past["timeline"]
    assert legacy["actor"] == "GitHubManager" and legacy["initiator"] is None


def test_completed_closure_after_review_is_agreement_without_a_github_write(tmp_path, monkeypatch):
    lab, parent, _, report = candidate(tmp_path)
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
    assert lab.tool("cards")[0]["objective_closure"] is None
    issue = completed_umbrella(lab)
    lab.reconcile_sources()
    observed = lab.tool("cards")[0]["objective_closure"]
    assert observed == dict(
        closed_by="operator",
        closed_at=issue["closed_at"],
        state_reason="completed",
        reviewed_at=report["updated_at"],
    )
    accepted = lab.tool("confirm", card=parent)
    assert accepted["comment"] is None
    assert accepted["report"]["closure"] == observed and accepted["report"]["url"] == REVIEW
    lab.boot()
    monkeypatch.setattr(lab.forge, "close", lambda url: pytest.fail("Already closed"))
    lab.tool("close", card=parent)
    assert lab.board()[parent]["closed"]


@pytest.mark.parametrize("action", ["confirm", "close"])
def test_running_manager_rechecks_live_targets(tmp_path, monkeypatch, action):
    lab, parent, _, _ = candidate(tmp_path)
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
    completed_umbrella(lab)
    manager = Manager(lab.store, lab.project, lab.forge)
    manager.reconcile()
    if action == "close":
        manager.confirm({"card": parent})
    prior = lab.board()[parent]
    # The running Manager still reads the old branch, which has advanced.
    monkeypatch.setattr(lab.service.projects, "verify", None)
    edit = lab.tool("configuration")
    edit["config"]["resources"][0]["branch"] = "release"
    lab.operator("configure", **edit)
    lab.forge.targets["demo/project"] = "2" * 40
    lab.forge.advances.add(("demo/project", HEAD, "2" * 40))
    with pytest.raises(Error, match="changed during verification"):
        manager.reconcile()
    with pytest.raises(Error, match="changed during verification"):
        getattr(manager, action)({"card": parent})
    row = lab.board()[parent]
    assert row["phase"] == prior["phase"] and row["acceptance"] == prior["acceptance"]
    lab.reconcile_sources()
    assert lab.board()[parent]["node"] == "assess"


@pytest.mark.parametrize("scan", [False, True])
def test_completed_closure_after_comment_confirmation(tmp_path, monkeypatch, scan):
    lab, parent, _, _ = candidate(tmp_path)
    approve(lab, parent)
    accepted = lab.tool("confirm", card=parent, comment=DECISION)
    issue = completed_umbrella(lab, closed_at="2026-01-01T05:10:00Z")
    lab.forge.targets["demo/project"] = "2" * 40
    lab.forge.advances.add(("demo/project", HEAD, "2" * 40))
    if scan:
        lab.reconcile_sources()
        lab.engine.tick(timers=False)
        assert not lab.pending and lab.board()[parent]["phase"] == "verify"
        lab.boot()
    monkeypatch.setattr(lab.forge, "close", lambda url: pytest.fail("Already closed"))
    lab.tool("close", card=parent)
    row = lab.board()[parent]
    assert row["closed"] and row["acceptance"]["comment"] == DECISION
    proof = row["acceptance"]["report"]
    assert proof["closure"]["closed_at"] == issue["closed_at"]
    assert accepted["report"].items() <= proof.items()
    assert sum(event["operation"] == "worker.request" for event in lab.trace) == 2


@pytest.mark.parametrize("change", ["comment", "review", "withdraw", "reopen", "child"])
def test_later_closure_cannot_override_invalid_evidence(tmp_path, change):
    lab, parent, _, report = candidate(tmp_path)
    comment = approve(lab, parent)
    lab.tool("confirm", card=parent, comment=DECISION)
    issue = completed_umbrella(lab, closed_at="2026-01-01T05:10:00Z")
    lab.forge.targets["demo/project"] = "2" * 40
    lab.forge.advances.add(("demo/project", HEAD, "2" * 40))
    lab.reconcile_sources()
    assert lab.board()[parent]["phase"] == "verify"
    if change == "comment":
        comment["body"] = "Wait"
    elif change == "review":
        report["body"] += "\nMore findings"
    elif change == "withdraw":
        issue["comments_log"].append(
            item("operator", ISSUE + "#issuecomment-4", "Wait", updated_at="2026-01-01T05:15:00Z")
        )
    elif change == "reopen":
        issue["state"] = "open"
    else:
        lab.forge.issues[CHILD]["state"] = "open"
    with pytest.raises(Error):
        lab.tool("close", card=parent)
    row = lab.board()[parent]
    assert not row["closed"] and not row["acceptance"]
    if change == "reopen":
        assert issue["state"] == "open"


def test_confirmed_closure_cannot_be_replaced_even_with_a_comment(tmp_path):
    lab, parent, _, _ = candidate(tmp_path)
    approve(lab, parent)
    issue = completed_umbrella(lab, closed_at="2026-01-01T05:10:00Z")
    accepted = lab.tool("confirm", card=parent, comment=DECISION)
    assert accepted["report"]["closure"]["closed_at"] == issue["closed_at"]
    issue["closed_at"] = "2026-01-01T05:20:00Z"
    with pytest.raises(Error, match="accepted report changed"):
        lab.tool("close", card=parent)
    assert not lab.board()[parent]["closed"]


@pytest.mark.parametrize("legacy", [False, True])
def test_completed_goal_keeps_review_across_target_advances(tmp_path, monkeypatch, legacy):
    lab, parent, _, _ = candidate(tmp_path)
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
    issue = completed_umbrella(lab)
    if legacy:
        # An assessment from before branch names were recorded.
        with lab.store.transaction() as tx:
            plan = tx.option("plan-" + parent)
            plan.pop("branches", None)
            tx.set_option("plan-" + parent, plan)
    reviewed = lab.board()[parent]["plan"]
    lab.forge.advances.update(("demo/project", HEAD, revision * 40) for revision in "234567")
    for revision in "234":
        lab.forge.targets["demo/project"] = revision * 40
        lab.boot()
        lab.reconcile_sources()
        lab.engine.tick(timers=False)
        assert not lab.pending
        assert lab.board()[parent]["plan"]["targets"] == reviewed["targets"]
        assert lab.tool("cards")[0]["objective_closure"]["closed_at"] == issue["closed_at"]

    lab.forge.targets["demo/project"] = "5" * 40
    accepted = lab.tool("confirm", card=parent)
    assert accepted["report"]["url"] == REVIEW
    lab.forge.targets["demo/project"] = "6" * 40
    lab.reconcile_sources()
    assert lab.board()[parent]["acceptance"] == accepted
    lab.forge.targets["demo/project"] = "7" * 40
    monkeypatch.setattr(lab.forge, "close", lambda url: pytest.fail("Already closed"))
    lab.tool("close", card=parent)
    assert lab.board()[parent]["closed"]
    assert sum(event["operation"] == "worker.request" for event in lab.trace) == 2


@pytest.mark.parametrize(
    "change", ["scope", "plan", "child", "review", "early", "withdraw", "outsider", "branch"]
)
def test_target_advance_cannot_hide_changed_evidence(tmp_path, change, monkeypatch):
    lab, parent, note, report = candidate(tmp_path)
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
    issue = completed_umbrella(lab)
    lab.reconcile_sources()
    assert lab.tool("cards")[0]["objective_closure"]["closed_by"] == "operator"
    lab.forge.targets["demo/project"] = "2" * 40
    lab.forge.advances.add(("demo/project", HEAD, "2" * 40))
    if change == "scope":
        issue["title"] += " and support another adapter"
    elif change == "plan":
        note["body"] = note["body"].replace("verify", "tracking")
    elif change == "child":
        lab.forge.issues[CHILD]["state"] = "open"
    elif change == "review":
        report["body"] += "\nChanged findings"
    elif change == "early":
        issue["closed_at"] = "2026-01-01T04:09:00Z"
    elif change == "withdraw":
        issue["comments_log"].append(item("operator", DECISION, "Wait", updated_at="2026-01-01T04:15:00Z"))
    elif change == "outsider":
        issue["closed_by"] = {"login": "outsider"}
    elif change == "branch":
        monkeypatch.setattr(lab.service.projects, "verify", None)
        edit = lab.tool("configuration")
        edit["config"]["resources"][0]["branch"] = "release"
        lab.operator("configure", **edit)
    with pytest.raises(Error):
        lab.tool("confirm", card=parent)
    lab.reconcile_sources()
    row = lab.board()[parent]
    assert row["phase"] in {"work", "tracking"} and not row["acceptance"]


UNRELATED = """Unrelated path: demo/project examples/c/
Unrelated path: demo/project docs/clients.md#L40-L90
Unrelated path: demo/project notes.txt"""


def advance_client(lab, revision, *extra):
    head = revision * 40
    lab.forge.targets["demo/project"] = head
    lab.forge.comparisons["demo/project", HEAD, head] = {
        "status": "ahead",
        "files": [
            {"filename": "examples/c/client.c", "status": "added"},
            {"filename": "notes.txt", "status": "removed"},
            {
                "filename": "docs/clients.md",
                "status": "modified",
                "patch": "@@ -52,2 +52,3 @@ C example\n before\n+extra\n after",
                "additions": 1,
                "deletions": 0,
            },
            *extra,
        ],
    }


def test_open_goal_waits_for_explicit_approval_across_unrelated_advances(tmp_path):
    texts = documents.seed()["prompt_templates"]
    texts["assessment_exceptions"] = "Declare exclusions. " + texts["assessment_exceptions"]
    texts["verify_exceptions"] = "Audit exclusions. " + texts["verify_exceptions"]
    lab, parent, _, _ = candidate(tmp_path, extra=UNRELATED, prompt_templates=texts)
    request = next(e["prompt"] for e in lab.trace if e.get("worker") == "Architect" and "prompt" in e)
    assert "Declare exclusions." in request and "Unrelated path:" in request
    assert "Audit exclusions." in lab.trace[-1]["prompt"]
    assert "Check every Unrelated path" in lab.trace[-1]["prompt"]
    assert "docs/clients.md#L40-L90" in lab.trace[-1]["prompt"]
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
    original = lab.board()[parent]
    for revision in "23456":
        advance_client(lab, revision)
        lab.boot()
        lab.reconcile_sources()
        lab.engine.tick(timers=False)
        row = lab.board()[parent]
        assert row["node"] == "decision" and not row["acceptance"] and not lab.pending
        assert row["plan"] == original["plan"] and row["links"] == original["links"]
    with pytest.raises(Error, match="operator"):
        lab.tool("confirm", card=parent)
    assert lab.forge.issues[ISSUE]["state"] == "open"
    decision = item("operator", DECISION, "I approve the goal", updated_at="2026-01-01T05:00:00Z")
    lab.forge.issues[ISSUE]["comments_log"].append(decision)
    advance_client(lab, "7")
    accepted = lab.tool("confirm", card=parent, comment=DECISION)
    advance_client(lab, "8")
    lab.reconcile_sources()
    assert lab.board()[parent]["acceptance"] == accepted
    advance_client(lab, "9")
    lab.tool("close", card=parent)
    assert lab.board()[parent]["closed"]
    assert sum(event["operation"] == "worker.request" for event in lab.trace) == 2


@pytest.mark.parametrize("change", ["shared", "plan", "goal", "child", "review"])
def test_open_goal_rechecks_live_evidence_after_unrelated_work(tmp_path, change):
    lab, parent, note, report = candidate(tmp_path, extra=UNRELATED)
    approve(lab, parent)
    lab.t += 10
    advance_client(lab, "2")
    lab.reconcile_sources()
    assert lab.board()[parent]["node"] == "decision"
    lab.t += 10
    if change == "shared":
        advance_client(lab, "3", {"filename": "shared/library.rs", "status": "modified"})
    elif change == "plan":
        note["body"] = note["body"].replace("examples/c/", "examples/")
    elif change == "goal":
        lab.forge.issues[ISSUE]["body"] += "Include the C client."
    elif change == "child":
        lab.forge.issues[CHILD]["state"] = "open"
    else:
        report["body"] += " Amended"
    with pytest.raises(Error):
        lab.tool("confirm", card=parent, comment=DECISION)
    lab.reconcile_sources()
    row = lab.board()[parent]
    assert row["phase"] in {"tracking", "work"} and not row["acceptance"]
    if change == "shared":
        for project_id in ("", lab.project):
            stats = lab.service.read(
                "stats", dict(project=project_id, start=lab.now() - 11, end=lab.now() + 1)
            )
            (move,) = stats["timeline"]
            assert move["at"] == lab.now() and move["initiator"] == "GitHubManager"
            assert move["details"]["state"] == "assess"


@pytest.mark.parametrize("scan", [False, True])
@pytest.mark.parametrize("interruption", ["acknowledgement", "commit"])
def test_scoped_comment_approval_survives_interrupted_close(tmp_path, monkeypatch, scan, interruption):
    lab, parent, _, _ = candidate(tmp_path, extra=UNRELATED)
    approve(lab, parent)
    advance_client(lab, "2")
    accepted = lab.tool("confirm", card=parent, comment=DECISION)
    issue = lab.forge.issues[ISSUE]
    manager = Manager(lab.store, lab.project, lab.forge)
    if interruption == "acknowledgement":
        lab.forge.lose_close = True
    else:
        check = manager._check_closing

        def interrupt_after_write(tx, row):
            if issue["state"] == "closed":
                issue.update(state_reason="completed", closed_by={"login": "example[bot]"})
                raise Error("interrupted commit")
            return check(tx, row)

        monkeypatch.setattr(manager, "_check_closing", interrupt_after_write)
    with pytest.raises(Error, match=interruption):
        manager.close({"card": parent})
    assert issue["state"] == "closed" and not lab.board()[parent]["closed"]
    lab.boot()
    if scan:
        lab.reconcile_sources()
        assert lab.board()[parent]["acceptance"] == accepted
    lab.tool("close", card=parent)
    row = lab.board()[parent]
    assert row["closed"] and row["acceptance"] == accepted
    assert sum(event.get("action") == "close" for event in lab.trace) == 1
    assert sum(event["operation"] == "worker.request" for event in lab.trace) == 2


@pytest.mark.parametrize("attempt", ["first", "retry", "reconcile"])
@pytest.mark.parametrize("change", ["shared", "withdraw"])
def test_comment_approval_still_checked_at_close_after_unrelated_work(tmp_path, change, attempt):
    lab, parent, _, _ = candidate(tmp_path, extra=UNRELATED)
    comment = approve(lab, parent)
    lab.tool("confirm", card=parent, comment=DECISION)
    advance_client(lab, "2")
    if attempt != "first":
        lab.forge.lose_close = True
        with pytest.raises(Error, match="acknowledgement"):
            lab.tool("close", card=parent)
        lab.boot()
    if change == "shared":
        advance_client(lab, "3", {"filename": "shared/library.rs", "status": "modified"})
        lab.forge.advances.add(("demo/project", HEAD, "3" * 40))
    else:
        comment["body"] = "Wait"
    if attempt == "reconcile":
        lab.reconcile_sources()
    with pytest.raises(Error):
        lab.tool("close", card=parent)
    row = lab.board()[parent]
    assert not row["closed"] and not row["acceptance"]
    assert lab.forge.issues[ISSUE]["state"] == ("open" if attempt == "first" else "closed")


def test_scope_only_applies_after_independent_acceptance(tmp_path):
    lab, parent, _, _ = candidate(tmp_path, extra=UNRELATED)
    advance_client(lab, "2")
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
    assert lab.board()[parent]["node"] == "assess"


def test_repeated_target_changes_pause_at_the_visit_limit(tmp_path):
    lab, parent, _, _ = candidate(tmp_path)
    for revision in "234":
        lab.forge.advances.add(("demo/project", lab.forge.targets["demo/project"], revision * 40))
        lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
        assert lab.board()[parent]["node"] == "decision"
        lab.forge.targets["demo/project"] = revision * 40
        lab.boot()
        lab.reconcile_sources()
        lab.engine.tick(timers=False)
        if revision != "4":
            assessment(lab, lab.active("Architect"), verify=True)
            lab.act("Architect", links=dict(task=ISSUE, plan=PLAN))
            assert lab.active("Reviewer")["context"]["verification"]["targets"] == lab.forge.targets

    lab.reconcile_sources()
    lab.engine.tick(timers=False)
    stopped = lab.board()[parent]
    assert not lab.pending and stopped["phase"] == "stalled"
    assert "Loop paused after 3 visits to umbrella/assess" in stopped["reason"]
    assert "umbrella/review (accept)" in stopped["reason"]
    assert "integrated revision changed" in stopped["reason"]
    assert len(stopped["loop"]["path"]) == 6
    assert sum(event["operation"] == "worker.request" for event in lab.trace) == 6
    lab.operator("card.retry", card=parent)
    lab.engine.tick(timers=False)
    assert lab.active("Architect")["card"] == parent


def test_cached_closure_follows_current_operator_before_reconciliation(tmp_path, monkeypatch):
    lab, parent, _, _ = candidate(tmp_path)
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
    issue = completed_umbrella(lab)
    lab.reconcile_sources()
    observed = lab.tool("cards")[0]["objective_closure"]
    assert observed["closed_by"] == "operator"

    # No external installation in this fixture. Change settings without another Manager scan.
    monkeypatch.setattr(lab.service.projects, "verify", None)

    def advice_after_change(login):
        edit = lab.tool("configuration")
        edit["config"]["operator"] = login
        lab.operator("configure", **edit)
        return lab.service.read("detail", {"card": parent})["card"]["objective_closure"]

    assert advice_after_change("OPERATOR") == observed
    assert "Another account" in advice_after_change("successor")["reason"]
    with pytest.raises(Error, match="fresh operator approval"):
        lab.tool("confirm", card=parent)
    issue["comments_log"].append(
        item("successor", DECISION, "I approve the whole goal.", updated_at="2026-01-01T05:00:00Z")
    )
    lab.tool("confirm", card=parent, comment=DECISION)
    assert lab.board()[parent]["phase"] == "verify"


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"closed_at": "2026-01-01T04:09:59Z"}, "before"),
        ({"closed_at": "2026-01-01T04:10:00Z"}, "same second"),
        ({"closed_at": None}, "timestamps"),
        ({"closed_at": "unknown"}, "timestamps"),
        ({"closed_by": None}, "operator"),
        ({"closed_by": {"login": "outsider"}}, "operator"),
        ({"state_reason": "not_planned"}, "not planned"),
        ({"state_reason": None}, "completed"),
    ],
)
def test_ineligible_closure_explains_why_and_allows_new_comment(tmp_path, change, reason):
    lab, parent, _, _ = candidate(tmp_path)
    issue = completed_umbrella(lab, **change)
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
    assert reason in lab.tool("cards")[0]["objective_closure"]["reason"]
    with pytest.raises(Error, match=reason + ".*fresh operator approval"):
        lab.tool("confirm", card=parent)
    assert lab.board()[parent]["phase"] == "approval"
    issue["comments_log"].append(
        item("operator", DECISION, "I approve the whole goal.", updated_at="2026-01-01T05:00:00Z")
    )
    lab.tool("confirm", card=parent, comment=DECISION)
    lab.tool("close", card=parent)
    assert issue["state"] == "closed" and lab.board()[parent]["closed"]


@pytest.mark.parametrize(
    "change", ["reopen", "reclose", "closer", "reason", "withdraw", "review", "diverged"]
)
def test_closure_consent_is_rechecked_before_card_closure(tmp_path, change):
    lab, parent, _, report = candidate(tmp_path)
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
    issue = completed_umbrella(lab)
    lab.tool("confirm", card=parent)
    if change == "reopen":
        issue["state"] = "open"
    elif change == "reclose":
        issue["closed_at"] = "2026-01-01T04:12:00Z"
    elif change == "closer":
        issue["closed_by"] = {"login": "outsider"}
    elif change == "reason":
        issue["state_reason"] = "not_planned"
    elif change == "withdraw":
        issue["comments_log"].append(item("operator", DECISION, "Wait", updated_at="2026-01-01T04:15:00Z"))
    elif change == "review":
        report["body"] += "\nChanged findings"
    else:
        lab.forge.targets["demo/project"] = "2" * 40
    with pytest.raises(Error):
        lab.tool("close", card=parent)
    assert not lab.board()[parent]["acceptance"] and not lab.board()[parent]["closed"]
    if change == "reopen":
        assert issue["state"] == "open"


def test_closure_hint_refreshes_but_cannot_replace_live_review_and_consent(tmp_path):
    lab, parent, _, report = candidate(tmp_path)
    issue = completed_umbrella(lab)
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
    assert lab.tool("cards")[0]["objective_closure"]["closed_at"]
    issue["comments_log"].append(item("operator", DECISION, "Wait", updated_at="2026-01-01T04:15:00Z"))
    with pytest.raises(Error, match="supersede"):
        lab.tool("confirm", card=parent)
    lab.reconcile_sources()
    assert "supersede" in lab.tool("cards")[0]["objective_closure"]["reason"]
    issue["state"] = "open"
    lab.reconcile_sources()
    assert lab.tool("cards")[0]["objective_closure"] is None
    completed_umbrella(lab, closed_at="2026-01-01T04:20:00Z")
    report["body"] += "\nNew findings"
    with pytest.raises(Error, match="independent review changed"):
        lab.tool("confirm", card=parent)
    lab.reconcile_sources()
    assert lab.board()[parent]["node"] == "assess"


@pytest.mark.parametrize("change", ["plan", "target", "child", "scope"])
def test_stale_evidence_invalidates_approval(tmp_path, change):
    lab, parent, note, _ = candidate(tmp_path)
    approve(lab, parent)
    lab.tool("confirm", card=parent, comment=DECISION)
    if change == "target":
        lab.forge.targets["demo/project"] = "2" * 40
        lab.forge.advances.add(("demo/project", HEAD, "2" * 40))
    if change == "plan":
        note["body"] = note["body"].replace("verify", "tracking")
    if change == "child":
        lab.forge.issues[CHILD]["state"] = "open"
    if change == "scope":
        lab.forge.issues[ISSUE]["body"] = "Additional requirement"
    with pytest.raises(Error):
        lab.tool("close", card=parent)
    lab.reconcile_sources()
    assert lab.board()[parent]["phase"] in {"tracking", "work"}
    assert lab.board()[parent]["acceptance"] is None
    assert lab.forge.issues[ISSUE]["state"] == "open"


def test_verification_rechecks_real_publication_before_exposing_approval(tmp_path):
    from galere.scheduler import complete

    lab, parent, _, report = candidate(tmp_path)
    manager = Manager(lab.store, lab.project, lab.forge)
    reviewer = lab.active("Reviewer")
    response = json.dumps(
        dict(request=reviewer["request"], status="accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
    )
    roadmap.verify_reply(manager, reviewer, response)
    report["user"]["login"] = "outsider"
    with pytest.raises(Error, match="current signed objective review"):
        roadmap.verify_reply(manager, reviewer, response)
    report["user"]["login"] = "example[bot]"
    lab.forge.targets["demo/project"] = "2" * 40
    with pytest.raises(roadmap.Reassess) as changed:
        roadmap.verify_reply(manager, reviewer, response)
    lab.pending.clear()
    complete(lab.store, reviewer["request"], error=str(changed.value), metrics={"reassess": True})
    lab.engine.tick(timers=False)
    assert lab.board()[parent]["node"] == "assess"
    assert not lab.service.read("overview", {})["notices"]


def test_scheduled_verify_cannot_bypass_card_assessment(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    parent = objective(lab)
    lab.forge.open(CHILD)
    note = publish(lab, verify=True)
    assert lab.board()[parent]["phase"] == "tracking"
    lab.engine.tick(timers=False)
    assert not lab.pending
    lab.forge.issues[CHILD]["state"] = "closed"
    lab.reconcile_sources()
    lab.engine.tick(timers=False)
    assert lab.active("Architect")["card"] == parent
    assert "Reviewer" not in [r["worker"] for r in lab.pending.values()]
    note["body"] = note["body"].replace("- [x]", "- [ ]")
    lab.act("Architect", links=dict(task=ISSUE, plan=PLAN))
    # The card and source are closed even if a stale checkbox is unchecked.
    assert lab.active("Reviewer")["card"] == parent


def test_reactive_planning_keeps_evidence_while_waiting_for_codex_quota(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB)
    lab.operator("settings", settings=dict(codex_allowance_percent=100))
    objective(lab)
    window = dict(remaining=50, minutes=300, resets_at=lab.now() + 9000)
    lab.engine.sample(quotas={"codex": {"primary": window}})
    lab.engine.plan_changes()
    assert not lab.pending
    with lab.store.transaction(read=True) as tx:
        assert not tx.one("SELECT 1 FROM occurrences WHERE job='plan'")
    lab.t += 60
    lab.engine.plan_changes()
    assert lab.active("Architect")["config"]["trigger"] == "idle"


def test_reactive_planning_leaves_last_global_slot_for_queued_message(tmp_path):
    from .test_manager import deliver

    lab = Lab(tmp_path, schedules=PLAN_JOB, slots=2)
    lab.operator("settings", settings={"global_slots": 1})
    deliver(lab)
    card = lab.create()
    lab.engine.dispatch()
    dev = lab.active("Developer")
    lab.operator("card.take", card=card)
    lab.operator("say", card=card, session=dev["session"], text="Discuss")
    lab.engine.plan_changes()
    lab.reply(dev["request"])
    lab.engine.tick()
    assert lab.active("Developer")["purpose"] == "dialogue"
    with lab.store.transaction(read=True) as tx:
        assert not tx.one("SELECT 1 FROM occurrences WHERE job='plan'")
    lab.reply(lab.active("Developer")["request"], raw="Done")
    lab.t += 1
    lab.engine.tick()
    assert lab.active("Architect")["job"] == "plan"


def test_reactive_planning_honors_pause_pressure_overlap_and_job_toggle(tmp_path):
    lab = Lab(tmp_path, schedules={"plan": {**PLAN_JOB["plan"], "enabled": False}}, slots=2)
    first = objective(lab)
    lab.forge.open(CHILD)
    lab.engine.tick()
    assert lab.active("Architect")["card"] == first
    run = lab.active("Architect")
    assessment(lab, run)
    lab.act("Architect", "more_work", links=dict(task=ISSUE, plan=PLAN))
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
    assessment(lab, plan, source=SECOND, priority=800)
    lab.reply(plan["request"])
    lab.engine.reconcile()
    lab.reconcile_sources()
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
    lab.reply(run["request"])
    lab.engine.reconcile()
    lab.reconcile_sources()
    lab.t += 320
    lab.engine.tick()
    assert lab.active("Architect")["context"]["planning"]["priority_ties"] == [[ISSUE, other]]
    lab.act("Architect")
    lab.t += 320
    lab.reconcile_sources()
    lab.engine.tick()
    assert not lab.pending
    note["body"] = note["body"].replace("Priority: 900", "Priority: 700")
    lab.reconcile_sources()
    lab.engine.tick()
    assert not lab.pending
    assert {r["effective"] for r in lab.board().values()} == {700, 900}


def test_missing_assessment_retries_with_feedback_and_budget(tmp_path):
    lab = Lab(tmp_path)
    key = objective(lab)
    lab.engine.tick()
    first = lab.active("Architect")
    for n in range(3):
        assert lab.active("Architect")["session"] == first["session"]
        lab.act("Architect")
        assert "/links/plan" in lab.board()[key]["reason"]
    assert not lab.pending and lab.board()[key]["phase"] == "stalled"
    lab.operator("card.retry", card=key)
    lab.engine.tick()
    lab.forge.open(CHILD)
    assessment(lab, lab.active("Architect"))
    lab.act("Architect", "more_work", links=dict(task=ISSUE, plan=PLAN))
    assert not lab.board()[key]["reason"] and lab.board()[key]["effective"] == 900


def test_closed_without_completion_counts_but_goal_still_requires_review(tmp_path):
    lab = Lab(tmp_path)
    key = objective(lab)
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD].update(state="closed", state_reason="not_planned")
    lab.engine.tick()
    run = lab.active("Architect")
    note = assessment(lab, run, verify=True)
    note["body"] += f"\n* [ ] {SECOND} Further work"
    lab.act("Architect", links=dict(task=ISSUE, plan=PLAN))
    assert "subtask lookup" in lab.board()[key]["reason"]
    assessment(lab, lab.active("Architect"), verify=True, extra="No change was needed.")
    lab.act("Architect", links=dict(task=ISSUE, plan=PLAN))
    assert lab.active("Reviewer")["card"] == key
    assert lab.forge.issues[ISSUE]["state"] == "open"


def test_idle_planner_waits_for_current_intake_but_keeps_its_evidence(tmp_path):
    schedules = {**PLAN_JOB, "intake": dict(agent="GitHubManager", cron="* * * * *")}
    lab = Lab(tmp_path, schedules=schedules)
    lab.t = 60
    lab.engine.tick()
    lab.active("GitHubManager")
    objective(lab)
    lab.engine.plan_changes()
    assert [r["worker"] for r in lab.pending.values()] == ["GitHubManager"]
    lab.reply(lab.active("GitHubManager")["request"])
    lab.engine.reconcile()
    lab.t = 120
    lab.engine.tick()
    # Even a new intake every minute cannot starve the previous turn's evidence.
    assert lab.active("Architect")["config"]["trigger"] == "idle"


@pytest.mark.parametrize(
    "change_source,fact",
    [
        ("target", "The integrated revision changed."),
        ("objective", "The objective or its evidence changed."),
        ("review", "The independent review changed."),
        ("child", "A required task is still outstanding."),
        ("missing", "The signed plan is missing."),
    ],
)
def test_reconciled_manager_first_read_has_only_observations(tmp_path, monkeypatch, change_source, fact):
    from .test_cards import change
    from .test_forum import registered_handler

    lab, parent, note, report = candidate(tmp_path)
    approve(lab, parent)

    def schedule(cfg):
        cfg["schedules"]["intake"] = dict(agent="GitHubManager", cron="* * * * *")
        cfg["prompt_templates"]["github_targets"] = "Reserved instruction"

    change(lab, schedule)
    if change_source == "target":
        lab.forge.targets["demo/project"] = "2" * 40
    elif change_source == "objective":
        lab.forge.issues[ISSUE]["body"] += "Added requirement"
    elif change_source == "review":
        report["body"] += "New findings"
    elif change_source == "child":
        lab.forge.issues[CHILD]["state"] = "open"
    else:
        lab.forge.issues[ISSUE]["comments_log"].remove(note)
    lab.t = 60
    lab.engine.tick()
    run = lab.active("GitHubManager")
    change(lab, lambda cfg: cfg["prompt_templates"].update(github_targets="Interactive instruction"))
    monkeypatch.setenv("GALERE_STAFF_RUN", run["id"])
    handler = registered_handler(lab, lab.profile)
    for _ in range(2):
        first = json.loads(handler({"action": "help"}))["result"]["first_read"]
        assert first == {"action": "cards"}
        (card,) = json.loads(handler(first))["result"]
        assert card["id"] == parent and card["reason"] == fact
        assert card["node"] == ("tasks" if change_source == "child" else "assess")
        assert not card["acceptance"]
        if change_source == "child":
            assert CHILD in card["unfinished"]
        monkeypatch.delenv("GALERE_STAFF_RUN", raising=False)
