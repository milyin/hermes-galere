"""A report is a discussion with the Architect. Consent applies to a concrete plan."""

import json

import pytest
from jsonschema import Draft202012Validator

from galere import cards, documents, prompts, protocol, reports
from galere.manager import Manager
from galere.store import Error, encode

from .fake import ISSUE, PR, Lab, item

ROOT = ISSUE + "1"
OTHER = ISSUE + "2"
REPORT = ISSUE + "#issuecomment-1"
PROPOSAL = ISSUE + "#issuecomment-2"
PLAN = ROOT + "#issuecomment-81"
PLAN_JOB = {"plan": {"agent": "Architect", "assignment": "plan", "cron": "0 8 * * *"}}


def comment(lab, url, author, text, n, *, source=ISSUE):
    when = f"2026-03-01T10:{n:02d}:00Z"
    result = item(author, url, text, created_at=when, updated_at=when)
    lab.forge.issues[source]["comments_log"].append(result)
    return result


def start(lab):
    lab.forge.open()
    lab.forge.open(ROOT)
    lab.forge.label(ROOT, "umbrella")
    card = lab.tool("intake", issue=ISSUE)
    lab.engine.dispatch()
    developer = lab.active("Developer")
    comment(lab, REPORT, "example[bot]", "Evidence\n" + prompts.signature(developer), 1)
    lab.act("Developer", "report", links=dict(task=ISSUE, report=REPORT))
    return card


def propose(lab, n=2, *, worker="Architect", targets=(ROOT,), author="example[bot]", link=REPORT):
    run = lab.active(worker)
    url = ISSUE + f"#issuecomment-{n}"
    scope = "\n".join("Umbrella: " + t for t in targets)
    text = f"Review of {link}\nPrioritize the regression. Approve or correct this plan?\n{scope}\n"
    note = comment(lab, url, author, text + prompts.signature(run), n)
    lab.act(worker, links={**run["context"]["links"], "proposal": url})
    return note


def reply(lab, n=3, *, text="I approve this plan.", actor="operator"):
    url = ISSUE + f"#issuecomment-{n}"
    comment(lab, url, actor, text, n)
    return url


def approve(lab, card, n=3):
    approval = reply(lab, n)
    lab.tool("confirm", card=card, comment=approval)
    lab.engine.dispatch()
    return approval


def record(lab, approval, *, source=ROOT, n=9, author="example[bot]", worker="Architect"):
    run = lab.active(worker)
    url = source + "#issuecomment-81"
    body = (
        f"Galère plan / build\nPriority: 876\nStatus: tracking\n\n"
        f"Record {REPORT} with agreement {approval}.\n" + prompts.signature(run)
    )
    return comment(lab, url, author, body, n, source=source)


def apply(lab, worker="Architect", **links):
    run = lab.active(worker)
    return lab.act(worker, links={**run["context"]["links"], "plan": PLAN, **links})


@pytest.mark.parametrize("old_syntax", [False, True])
def test_architect_owns_the_meaning_and_coverage_of_the_update(tmp_path, old_syntax):
    from .test_steps import transitions

    lab = Lab(tmp_path)
    card = start(lab)
    run = lab.active("Architect")
    assert "operations" not in run["context"] and "report_results" not in run["config"]
    body = "Keep the current scope. May I record that decision and close the investigation?"
    if old_syntax:
        # A discussion can quote old instructions, other reports or rejected
        # targets. None of the prose is a second protocol.
        body = f"An earlier draft mentioned {REPORT}2\nUmbrella: {OTHER}\nUmbrella: new\n" + body
    comment(lab, PROPOSAL, "example[bot]", body + "\n" + prompts.signature(run), 2)
    lab.act("Architect", links={**run["context"]["links"], "proposal": PROPOSAL})
    assert lab.board()[card]["phase"] == "report_decision"
    approve(lab, card)
    comment(
        lab,
        PLAN,
        "example[bot]",
        "Décision enregistrée. Le périmètre reste inchangé.\n" + prompts.signature(lab.active("Architect")),
        4,
        source=ROOT,
    )
    apply(lab)
    assert lab.board()[card]["closed"] and lab.forge.issues[ISSUE]["state"] == "closed"
    assert lab.forge.issues[ROOT]["state"] == "open"
    assert transitions(lab, card) == [
        ("develop", "report"),
        ("propose", "ready"),
        ("decision", "approve"),
        ("apply", "ready"),
        ("close", "closed"),
    ]


def rendered_example(lab, run):
    turn = lab.trace[-1]
    assert turn["request"] == run["request"]
    raw = turn["prompt"].rsplit("Format\n", 1)[1]
    example = json.loads(raw)
    Draft202012Validator(protocol.schema(run)).validate(example)
    assert protocol.decode(raw, run) == example
    return example


def test_report_example_after_delivery_feedback_uses_publication_type(tmp_path):
    cfg = documents.seed()
    cfg.update(label="build", schedules={})
    cfg["prompt_templates"]["example_link"] = "work:sample-report"
    choices = cfg["steps"]["develop"]["choices"]
    routes = cfg["pipelines"]["develop"]["states"]["develop"]["on"]
    for mapping in (choices, routes):
        mapping["published"] = mapping.pop("ready")
        mapping["ready"] = mapping.pop("report")
    lab = Lab(tmp_path, **cfg)
    lab.forge.open()
    card = lab.tool("intake", issue=ISSUE)
    lab.engine.dispatch()
    deliveries = {"delivery": PR, "delivery-2": PR + "1"}
    for url in deliveries.values():
        lab.forge.publish(lab.active("Developer"), url=url)
    lab.act("Developer", "published", links={"task": ISSUE, **deliveries})
    for url in deliveries.values():
        lab.forge.report(lab.active("Reviewer"), url=url)
    lab.act("Reviewer", "accept")
    feedback = reply(lab, text="Please provide an investigation report instead.")
    lab.tool("feedback", card=card, evidence=feedback)
    lab.engine.dispatch()
    developer = lab.active("Developer")
    example = rendered_example(lab, developer)
    assert example["status"] == "ready"
    assert example["links"] == dict(task=ISSUE, feedback=feedback, report="work:sample-report")
    assert developer["context"]["links"] == {"task": ISSUE, "feedback": feedback, **deliveries}
    with pytest.raises(protocol.InvalidReply) as error:
        protocol.decode(encode(dict(example, links={**example["links"], **deliveries})), developer)
    assert (error.value.path, error.value.code) == ("/links", "report_only")


def test_proposal_sample_cannot_repeat_the_actual_comment(tmp_path):
    texts = documents.seed()["prompt_templates"]
    texts["example_link"] = PROPOSAL
    lab = Lab(tmp_path, prompt_templates=texts)
    card = start(lab)
    propose(lab)
    lab.tool("feedback", card=card, evidence=reply(lab, text="Please revise."))
    lab.engine.dispatch()
    run = lab.active("Architect")
    assert run["context"]["links"]["proposal"] == PROPOSAL
    assert rendered_example(lab, run)["links"]["proposal"] != PROPOSAL


def test_revise_then_apply_and_close_as_architect(tmp_path):
    texts = documents.seed()["prompt_templates"]
    texts.update(
        example_link="work:sample-proposal",
        held_issues="Leave alone {{issues}}",
        discussion_memory="No project notes.",
        plan_header="Use this heading {{marker}}",
        agreement="Consent {{evidence}}",
    )
    lab = Lab(tmp_path, prompt_templates=texts)
    card = start(lab)
    assert "Leave alone []" in lab.trace[-1]["prompt"] and "No project notes." in lab.trace[-1]["prompt"]
    assert "Use this heading" not in lab.trace[-1]["prompt"]
    run = lab.active("Architect")
    assert run["config"]["report_stage"] == "review"
    assert lab.board()[card]["phase"] == "report_review"
    assert "Do not change plans or create tasks yet" in lab.trace[-1]["prompt"]
    assert "Compare alternatives" in lab.trace[-1]["prompt"]
    assert "On each planning pass" not in lab.trace[-1]["prompt"]
    assert run["card"] == card and not run["job"]
    propose(lab)
    row = lab.board()[card]
    assert row["phase"] == "report_decision" and not row["eligible"] and not lab.pending
    (notice,) = lab.service.read("overview", {})["notices"]
    assert notice["url"] == PROPOSAL and "proposal" in notice["title"]
    assert next(r for r in lab.tool("cards") if r["id"] == card)["destination"] == {"wait": "proposal"}
    for action in ("close", "confirm"):
        with pytest.raises(Error):
            lab.tool(action, card=card)
    with pytest.raises(Error):
        lab.operator("card.route", card=card, worker="Developer")
    with pytest.raises(Error):
        lab.operator("card.edit", card=card, links={"task": ISSUE})
    for n in (3, 5):
        feedback = reply(lab, n, text="Reject. Can we fix the regression without changing the API?")
        lab.tool("feedback", card=card, evidence=feedback, worker="Developer")
        assert not lab.service.read("overview", {})["notices"]
        lab.boot()
        lab.engine.tick()
        revised = lab.active("Architect")
        assert revised["session"] == run["session"]
        assert revised["context"]["links"]["feedback"] == feedback
        assert revised["context"]["links"]["report"] == REPORT
        example = rendered_example(lab, revised)
        prior = ISSUE + f"#issuecomment-{n - 1}"
        assert revised["context"]["links"]["proposal"] == prior
        assert example["links"] == {**revised["context"]["links"], "proposal": "work:sample-proposal"}
        with pytest.raises(protocol.InvalidReply, match="new proposal"):
            protocol.decode(encode(dict(example, links=revised["context"]["links"])), revised)
        propose(lab, n + 1)
        with pytest.raises(Error):
            lab.tool("confirm", card=card, comment=feedback)
    decision = approve(lab, card, 7)
    active = lab.active("Architect")
    assert active["session"] == run["session"] and active["config"]["report_stage"] == "apply"
    assert active["context"]["links"]["approval"] == decision
    assert rendered_example(lab, active)["links"]["proposal"] == ISSUE + "#issuecomment-6"
    assert "umbrellas" not in active["context"]["evidence"]
    assert active["context"]["evidence"]["proposal"]["url"] == ISSUE + "#issuecomment-6"
    assert "Apply only the agreed changes" in lab.trace[-1]["prompt"]
    assert "Use this heading Galère plan / build" in lab.trace[-1]["prompt"]
    assert "Consent " + encode(active["context"]["evidence"]) in lab.trace[-1]["prompt"]
    assert "No project notes." in lab.trace[-1]["prompt"]
    assert "Link the report and exact operator approval" in lab.trace[-1]["prompt"]
    assert lab.forge.issues[ISSUE]["state"] == "open"
    assert not lab.service.read("overview", {})["notices"]
    record(lab, decision)
    apply(lab)
    finished = lab.board()[card]
    assert finished["closed"] and finished["links"]["plan"] == PLAN
    assert finished["links"]["approval"] == decision and finished["links"]["report"] == REPORT
    assert lab.forge.issues[ISSUE]["state"] == "closed"
    assert lab.forge.issues[ROOT]["state"] == "open" and not lab.pending
    parent = lab.tool("intake", issue=ROOT)
    lab.reconcile_sources()
    assert lab.board()[parent]["plan"]["priority"] == 876
    assert lab.board()[parent]["phase"] == "tracking"
    assert not any(e.get("worker") == "Reviewer" or e["operation"] == "merge.start" for e in lab.trace)


@pytest.mark.parametrize("reset", ["restart", "recreate"])
def test_fresh_discussion_cannot_reuse_old_consent_with_the_same_signatures(tmp_path, reset):
    from galere.workspace import clean

    lab = Lab(tmp_path)
    key = start(lab)
    propose(lab)
    old_consent = reply(lab)
    lab.tool("confirm", card=key, comment=old_consent)
    assert lab.board()[key]["phase"] == "report_apply"
    if reset == "restart":
        lab.operator("card.restart", card=key)
    else:
        lab.operator("card.delete", card=key)
        key = lab.tool("intake", issue=ISSUE)
    clean(lab.store)
    lab.engine.tick()
    # The Developer rechecks the same evidence. The proposal and consent still
    # belong to the previous discussion even if both signatures match.
    lab.act("Developer", "report", links=dict(task=ISSUE, report=REPORT))
    lab.act("Architect", links=dict(task=ISSUE, report=REPORT, proposal=PROPOSAL))
    assert lab.board()[key]["phase"] == "report_review"
    assert not lab.service.read("overview", {})["notices"]
    with pytest.raises(Error):
        lab.tool("confirm", card=key, comment=old_consent)
    propose(lab, n=4)
    with pytest.raises(Error):
        lab.tool("confirm", card=key, comment=old_consent)
    approve(lab, key, n=5)
    assert lab.board()[key]["phase"] == "report_apply"


def test_recover_a_newly_published_proposal_after_a_lost_reply_and_reboot(tmp_path):
    lab = Lab(tmp_path)
    key = start(lab)
    first = lab.active("Architect")
    comment(
        lab,
        PROPOSAL,
        "example[bot]",
        f"Recheck {REPORT}. Approve?\nUmbrella: {ROOT}\n" + prompts.signature(first),
        2,
    )
    consent = reply(lab)
    lab.reply(first["request"], raw="")
    lab.boot()
    lab.engine.tick()
    resumed = lab.active("Architect")
    assert resumed["purpose"] == "resend" and resumed["session"] == first["session"]
    lab.act("Architect", links=dict(task=ISSUE, report=REPORT, proposal=PROPOSAL))
    assert lab.board()[key]["phase"] == "report_decision"
    lab.tool("confirm", card=key, comment=consent)
    assert lab.board()[key]["phase"] == "report_apply"
    assert len(lab.forge.issues[ISSUE]["comments_log"]) == 3


@pytest.mark.parametrize("source", ["report", "task"])
def test_edit_during_review_requires_a_new_proposal(tmp_path, source):
    from .test_cards import change

    lab = Lab(tmp_path)
    change(lab, lambda c: c["prompt_templates"].update(approval_changed="Revisit consent"))
    key = start(lab)
    issue = lab.forge.issues[ISSUE]
    note = issue["comments_log"][0] if source == "report" else issue
    note["body"] = "New evidence\n" + note["body"]
    propose(lab)
    assert lab.board()[key]["phase"] == "report_review"
    assert "Revisit consent" in lab.trace[-1]["prompt"]
    assert lab.board()[key]["reason"] not in lab.trace[-1]["prompt"]
    assert not lab.service.read("overview", {})["notices"]
    obsolete = reply(lab)
    propose(lab, n=4)
    assert lab.board()[key]["phase"] == "report_decision"
    with pytest.raises(Error, match="latest Architect"):
        lab.tool("confirm", card=key, comment=obsolete)


def test_upgrade_preserves_a_pending_proposal_without_requiring_republication(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    key = start(lab)
    original = lab.active("Architect")
    propose(lab)
    monkeypatch.setattr(prompts, "VERSION", "next")
    lab.boot()
    lab.engine.tick()
    lab.reconcile_sources()
    assert lab.board()[key]["phase"] == "report_decision" and not lab.pending
    decision = approve(lab, key)
    apply_run = lab.active("Architect")
    assert apply_run["session"] == original["session"]
    # The signature identifies the saved instructions throughout this discussion.
    assert apply_run["config"]["signature"] == original["config"]["signature"]
    record(lab, decision)
    apply(lab)
    assert lab.board()[key]["closed"] and lab.forge.issues[ROOT]["state"] == "open"
    fresh = lab.create()
    lab.engine.tick()
    assert lab.active("Developer")["card"] == fresh
    assert lab.active("Developer")["config"]["signature"].startswith("Developer next+")


def test_pending_conclusions_excluded_from_periodic_planning(tmp_path):
    lab = Lab(tmp_path, schedules=PLAN_JOB, slots=3)
    card = start(lab)
    assert lab.engine.now(lab.project, "plan") is None
    propose(lab)
    assert lab.board()[card]["phase"] == "report_decision"
    lab.t += 60
    lab.engine.now(lab.project, "plan")
    current = lab.active("Architect")["context"]["planning"]
    assert current["pending_reports"] == [{"task": ISSUE, "report": REPORT}]
    assert current["leave_unchanged"] == [ISSUE] and not current["recent_results"]
    response = reply(lab, text="Please revise")
    lab.tool("feedback", card=card, evidence=response)
    assert lab.engine.reserve_next(lab.project) is None
    lab.act("Architect")
    assert lab.active("Architect")["card"] == card


def test_mixed_delivery_and_report_goes_through_reviewer(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    card = lab.tool("intake", issue=ISSUE)
    lab.engine.dispatch()
    lab.forge.publish(lab.active("Developer"))
    lab.act("Developer", links=dict(task=ISSUE, report=REPORT, delivery=PR))
    lab.forge.report(lab.active("Reviewer"))
    lab.act("Reviewer", "accept")
    assert not cards.reporting(lab.board()[card])
    lab.forge.approve()
    lab.tool("confirm", card=card)
    lab.engine.dispatch()
    assert lab.active("Merge queue")["card"] == card


def test_local_card_unchanged(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.dispatch()
    lab.act("Developer", links={"task": "work:X", "report": "notes:X"})
    assert lab.active("Reviewer")["card"] == card


def test_named_planner_is_the_assigned_architect(tmp_path):
    cfg = documents.seed()
    cfg.update(label="build", schedules={})
    cfg["workers"]["Strategist"] = cfg["workers"].pop("Architect")
    for step in cfg["steps"].values():
        if step["worker"] == "Architect":
            step["worker"] = "Strategist"
    lab = Lab(tmp_path, **cfg)
    card = start(lab)
    assert lab.active("Strategist")["card"] == card
    propose(lab, worker="Strategist")
    assert lab.board()[card]["phase"] == "report_decision"


def test_wrong_actor_older_reply_or_later_objection_cannot_authorize(tmp_path):
    lab = Lab(tmp_path)
    card = start(lab)
    early = reply(lab, 1, text="Okay with the old plan")
    # Give the earlier note a unique URL.
    notes = lab.forge.issues[ISSUE]["comments_log"]
    early = notes[-1]["html_url"] = early + "0"
    propose(lab)
    false = reply(lab, actor="someone")
    with pytest.raises(Error, match="configured operator"):
        lab.tool("confirm", card=card, comment=false)
    with pytest.raises(Error, match="latest Architect"):
        lab.tool("confirm", card=card, comment=early)
    consent = reply(lab, 4)
    reply(lab, 5, text="Please revise this first")
    with pytest.raises(Error, match="latest comment"):
        lab.tool("confirm", card=card, comment=consent)
    assert lab.board()[card]["phase"] == "report_decision"


@pytest.mark.parametrize("index", [0, 1])
def test_changed_publications_before_approval_need_new_proposal(tmp_path, index):
    lab = Lab(tmp_path)
    card = start(lab)
    propose(lab)
    consent = reply(lab)
    lab.forge.issues[ISSUE]["comments_log"][index]["body"] = (
        "New evidence\n" + lab.forge.issues[ISSUE]["comments_log"][index]["body"]
    )
    with pytest.raises(Error, match="changed"):
        lab.tool("confirm", card=card, comment=consent)
    lab.reconcile_sources()
    assert lab.board()[card]["phase"] == "report_review"
    assert not lab.service.read("overview", {})["notices"]


@pytest.mark.parametrize("change", ["proposal", "decision", "removed", "correction", "report"])
def test_changed_after_approval_reopens_discussion(tmp_path, change):
    lab = Lab(tmp_path)
    card = start(lab)
    propose(lab)
    decision = approve(lab, card)
    record(lab, decision)
    notes = lab.forge.issues[ISSUE]["comments_log"]
    if change == "removed":
        notes.pop()
    elif change == "correction":
        reply(lab, 8, text="Stop and revise.")
    else:
        changed = notes[["report", "proposal", "decision"].index(change)]
        changed["body"] = "Updated findings\n" + changed["body"]
    with pytest.raises(Error):
        reports.before_turn(Manager(lab.store, lab.project, lab.forge), lab.active("Architect"))
    apply(lab)
    row = lab.board()[card]
    assert row["phase"] == "report_review" and not row["acceptance"]
    assert row["links"].get("approval") is None
    assert lab.active("Architect")["config"]["report_stage"] == "review"
    assert lab.forge.issues[ISSUE]["state"] == "open"


@pytest.mark.parametrize(
    "problem",
    ["missing", "label", "actor", "wrong-source", "premature", "role", "held", "outside"],
)
def test_unverified_or_incomplete_application_fails_closed(tmp_path, problem):
    lab = Lab(tmp_path)
    card = start(lab)
    propose(lab)
    decision = approve(lab, card)
    plan = record(lab, decision)
    if problem == "missing":
        lab.forge.issues[ROOT]["comments_log"].clear()
    elif problem == "label":
        lab.forge.issues[ROOT]["labels"].pop()
    elif problem == "actor":
        plan["user"]["login"] = "outsider"
    elif problem == "wrong-source":
        plan["html_url"] = ISSUE + "#issuecomment-81"
    elif problem == "outside":
        plan["html_url"] = "https://github.com/outside/org/issues/1#issuecomment-81"
    elif problem == "premature":
        plan["updated_at"] = "2026-03-01T10:01:00Z"
    elif problem == "role":
        plan["body"] = plan["body"].replace("Architect", "Developer")
    elif problem == "held":
        key = lab.tool("intake", issue=ROOT)
        lab.operator("card.park", card=key)
    apply(lab, plan=plan["html_url"])
    assert lab.forge.issues[ISSUE]["state"] == "open"
    assert lab.board()[card]["phase"] == "report_apply"
    assert lab.active("Architect")["purpose"] == "resend"


def test_multiple_umbrellas_including_a_new_one_and_lost_ack(tmp_path):
    lab = Lab(tmp_path)
    card = start(lab)
    propose(lab, targets=(ROOT, "new"))
    consent = approve(lab, card)
    record(lab, consent)
    lab.forge.open(OTHER, author="example[bot]")
    lab.forge.issues[OTHER]["created_at"] = "2026-03-01T10:08:00Z"
    lab.forge.label(OTHER, "umbrella")
    plan = record(lab, consent, source=OTHER)
    links = {"plan-2": plan["html_url"]}
    apply(lab, **{"plan-2": OTHER + "#issuecomment-999"})
    assert lab.forge.issues[ISSUE]["state"] == "open"
    assert lab.active("Architect")["purpose"] == "resend"
    lab.forge.lose_close = True
    apply(lab, **links)
    assert lab.forge.issues[ISSUE]["state"] == "closed" and not lab.board()[card]["closed"]
    lab.boot()
    apply(lab, **links)
    assert lab.board()[card]["closed"] and lab.board()[card]["links"]["plan-2"] == plan["html_url"]
    assert len([e for e in lab.trace if e.get("action") == "close"]) == 1


def test_architect_objects_to_ambiguous_decision(tmp_path):
    lab = Lab(tmp_path)
    card = start(lab)
    propose(lab)
    approve(lab, card)
    lab.act("Architect", "stale", reason="Approval depends on the next release.")
    assert lab.board()[card]["phase"] == "report_review"
    assert "next release" in lab.active("Architect")["context"]["report_reason"]


def test_wrong_proposal_link_cannot_ask_for_approval(tmp_path):
    lab = Lab(tmp_path)
    card = start(lab)
    run = lab.active("Architect")
    lab.act("Architect", links={**run["context"]["links"], "proposal": PROPOSAL + "2"})
    assert lab.board()[card]["phase"] == "report_review" and not lab.service.read("overview", {})["notices"]
    propose(lab, n=3, author="someone")
    assert lab.board()[card]["phase"] == "report_review"
    propose(lab, n=4)
    assert lab.board()[card]["phase"] == "report_decision"


@pytest.mark.parametrize("stage", ["review", "apply"])
def test_blocked_stage_and_park_resume_the_same_session(tmp_path, stage):
    lab = Lab(tmp_path)
    card = start(lab)
    if stage == "apply":
        propose(lab)
        approve(lab, card)
    run = lab.act("Architect", "blocked", reason="No repository access")
    lab.operator("card.park", card=card)
    lab.boot()
    lab.engine.tick()
    assert not lab.pending
    lab.operator("card.unpark", card=card)
    lab.tool("retry", card=card)
    from galere.workspace import clean

    clean(lab.store)
    lab.engine.dispatch()
    resumed = lab.active("Architect")
    assert resumed["config"]["report_stage"] == stage
    assert resumed["session"] == run["session"]


def test_developer_must_return_verifiable_publication(tmp_path):

    lab = Lab(tmp_path)
    lab.forge.open()
    lab.tool("intake", issue=ISSUE)
    lab.engine.dispatch()
    run = lab.active("Developer")

    def check(**links):
        raw = encode(
            dict(
                status="report" if "report" in links and "delivery" not in links else "ready",
                request=run["request"],
                links=dict(task=ISSUE, **links),
            )
        )
        reports.check_developer(lab.forge, run, raw)

    with pytest.raises(Error, match="delivery"):
        check()
    with pytest.raises(Error, match="exact comment"):
        check(report=REPORT)
    note = comment(lab, REPORT, "example[bot]", "Incorrect attribution", 1)
    with pytest.raises(Error, match="Developer comment"):
        check(report=REPORT)
    note["body"] += "\n" + prompts.signature(run)
    check(report=REPORT)
    check(delivery=PR)
    check(delivery=PR, report=REPORT)


def test_hold_before_dispatch_stops_application_and_hides_action(tmp_path):
    lab = Lab(tmp_path)
    card = start(lab)
    propose(lab)
    lab.operator("card.take", card=card)
    assert not lab.service.read("overview", {})["notices"]
    comment_url = reply(lab)
    for action, field in [("confirm", "comment"), ("feedback", "evidence")]:
        with pytest.raises(Error):
            lab.tool(action, card=card, **{field: comment_url})
    lab.operator("card.release", card=card)
    assert lab.service.read("overview", {})["notices"][0]["kind"] == "proposal"
    lab.tool("confirm", card=card, comment=comment_url)
    lab.operator("card.take", card=card)
    lab.engine.dispatch()
    assert not lab.pending
    assert lab.forge.issues[ISSUE]["state"] == "open"


def test_reviewer_and_qa_cannot_impersonate_report_author(tmp_path):
    lab = Lab(tmp_path)
    card = start(lab)
    note = lab.forge.issues[ISSUE]["comments_log"][0]
    note["body"] = note["body"].replace("Developer", "Reviewer")
    with pytest.raises(Error, match="signed Developer"):
        reports.before_turn(Manager(lab.store, lab.project, lab.forge), lab.active("Architect"))
    propose(lab)
    assert lab.board()[card]["phase"] == "report_review" and not lab.pending
    assert not lab.service.read("overview", {})["notices"]
    assert lab.forge.issues[ISSUE]["state"] == "open"


def test_approved_plan_changes_precede_the_next_umbrella_assessment(tmp_path):
    lab = Lab(tmp_path)
    card = start(lab)
    propose(lab)
    approval = approve(lab, card)
    parent = lab.tool("intake", issue=ROOT)
    lab.forge.open(OTHER)
    plan = record(lab, approval)
    plan["body"] = plan["body"].replace("Status: tracking", "Status: tracking\n- [ ] " + OTHER)
    apply(lab)
    assert not lab.pending
    assert lab.board()[card]["closed"]
    assert lab.board()[parent]["node"] == "tasks"
    assert lab.board()[parent]["unfinished"] == [OTHER]
    assert lab.board()[parent]["links"]["plan"] == PLAN
