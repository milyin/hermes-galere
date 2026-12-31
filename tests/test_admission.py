"""From simulated GitHub reads through the real card transactions, restarts and scheduler."""

from unittest.mock import patch

import pytest

from galere import admission, cards, prompts, workspace

from . import test_planning
from .fake import HEAD, ISSUE, PR, Lab, item, project
from .test_cards import change
from .test_intake import RESOURCES, SECOND, Replay
from .test_manager import DELIVERY, OTHER, PAST, A, B, deliver, land, start_review_again

CHILD = ISSUE + "2"
CLIENT = ISSUE + "3"
BOT = "example[bot]"


def apply(lab, replay=None, **options):
    before = list(lab.trace)
    replay = replay or Replay(lab)
    result = admission.reconcile(replay.manager, replay.scan(), **options)
    assert lab.trace == before
    return {link: decision["action"] for link, decision in result.items()}


def sources(lab):
    return {row["source"]: row for row in lab.board().values()}


def test_project_policy_and_plan_order_from_a_single_scan(tmp_path):
    lab = Lab(
        tmp_path,
        schedules={"plan": {**test_planning.PLAN_JOB["plan"], "cron": "* * * * *"}},
        resources=RESOURCES,
    )
    for url in (ISSUE, SECOND, CHILD, CLIENT):
        lab.forge.open(url)
    lab.forge.open(PAST, author="other")
    lab.forge.label(ISSUE, "umbrella")
    lab.forge.label(PAST, "public")
    lab.forge.label(CHILD, "public")
    other = lab.service.projects.create(
        project(name="Public", label="public", external_issues="allow"), paused=False
    )
    lab.forge.issues[CHILD]["body"] = f"For {ISSUE}."
    lab.engine.tick()
    lab.t += 60
    test_planning.publish(lab, children=[CLIENT, CHILD], priority=752)
    expected = {
        CLIENT: "intake",
        CHILD: "intake",
        ISSUE: "intake",
        PAST: "check_authorization",
        SECOND: "intake",
    }
    assert apply(lab, preview=True) == expected
    assert not lab.board()
    assert apply(lab) == expected
    rows = sources(lab)
    assert list(rows)[:2] == [CLIENT, CHILD]
    assert rows[ISSUE]["phase"] == "tracking"
    assert rows[CLIENT]["effective"] == rows[CHILD]["effective"] == 752
    assert (rows[CLIENT]["position"], rows[CHILD]["position"]) == (1, 2)
    assert not rows[CHILD]["dependencies"] and rows[CHILD]["eligible"]
    assert rows[SECOND]["effective"] == 0
    assert apply(lab, Replay(lab, other)) == {CHILD: "intake", PAST: "intake"}
    with lab.store.transaction(read=True) as tx:
        assert {r["source"] for r in cards.board(tx, other).values()} == {CHILD, PAST}
    lab.boot()
    apply(lab)
    assert sources(lab) == rows
    lab.forge.issues[CHILD]["labels"] = []
    lab.forge.label(CHILD, "umbrella")
    assert apply(lab)[CHILD] == "manual_conversion"
    assert sources(lab)[CHILD]["phase"] == "work"


def test_reopen_reuses_card_once_and_discards_old_consent(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    land(lab, card)
    lab.tool("close", card=card)
    issue = lab.forge.issues[ISSUE]
    issue.update(state="open", labels=[], state_reason="reopened")
    assert apply(lab) == {}
    lab.forge.label(ISSUE, "build")
    assert apply(lab) == {ISSUE: "reopen"}
    lab.boot()
    assert apply(lab) == {ISSUE: "unchanged"}
    row = lab.board()[card]
    assert row["generation"] == 2 and not row["acceptance"] and row["links"] == {"task": ISSUE}
    workspace.clean(lab.store)
    lab.engine.tick()
    assert lab.active("Developer")["generation"] == 2


def test_shared_prerequisite_binds_then_review_releases_only_one_child(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open(label="other")
    for url in (CLIENT, CHILD):
        lab.forge.open(url)
        lab.forge.issues[url]["body"] = f"Blocked by {ISSUE}" + (". Wait for merge." if url == CHILD else "")
    replay = Replay(lab)
    assert apply(lab, replay) == {CLIENT: "intake", CHILD: "intake"}
    assert replay.reads["demo/project/issues/1", 1] == 1
    for url, row in sources(lab).items():
        assert row["waiting"] == row["dependencies"] == [ISSUE]
        assert row["require_closed"] == ([ISSUE] if url == CHILD else [])
    lab.engine.tick()
    assert not lab.pending
    lab.boot()
    lab.forge.label(ISSUE, "build")
    apply(lab)
    parent = sources(lab)[ISSUE]["id"]
    for url in (CLIENT, CHILD):
        row = sources(lab)[url]
        assert row["waiting"] == row["dependencies"] == [parent] and not row["issue_dependencies"]
        assert row["require_closed"] == ([parent] if url == CHILD else [])
    lab.engine.tick()
    lab.forge.publish(lab.active("Developer"))
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    assert not sources(lab)[CLIENT]["eligible"]
    lab.forge.report(lab.active("Reviewer"))
    lab.reply(lab.active("Reviewer")["request"], "accept")
    lab.engine.reconcile()
    apply(lab)
    rows = sources(lab)
    assert rows[CLIENT]["eligible"] and rows[CHILD]["waiting"] == [parent]
    lab.engine.tick()
    assert lab.active("Developer")["card"] == rows[CLIENT]["id"]


def external(lab):
    lab.forge.open(PAST, label="legacy")
    lab.forge.issues[PAST].update(
        state="closed", state_reason="completed", body=f"Deliveries: {DELIVERY}, {OTHER}"
    )
    for url, branch in ((DELIVERY, "main"), (OTHER, "release/v2")):
        lab.forge.pulls[url] = item(
            "external", url, "Refs " + PAST, base=dict(ref=branch), merged=False, merge_commit_sha=HEAD
        )


@pytest.mark.parametrize("markdown", [False, True])
def test_two_targets_failed_lookup_changed_evidence_and_one_worker_retry(tmp_path, markdown):
    lab = Lab(tmp_path, resources=RESOURCES)
    lab.forge.open()
    external(lab)
    issue = lab.forge.issues[PAST]
    if markdown:
        issue["body"] = f"Deliveries: [Library]({DELIVERY}), [Consumer]({OTHER})"
    delivery_list = issue["body"]
    apply(lab)
    lab.engine.tick()
    run = lab.active("Developer")
    reason = f"Blocked by {PAST}. Wait for merge."
    lab.forge.issues[ISSUE].update(
        labels=[], comments_log=[item("operator", ISSUE + "#issuecomment-1", reason)]
    )
    lab.act("Developer", "blocked", reason=reason)
    assert apply(lab) == {ISSUE: "dependencies"}
    lab.forge.pulls[DELIVERY]["merged"] = True
    lab.boot()
    apply(lab)
    row = sources(lab)[ISSUE]
    assert row["require_closed"] == row["waiting"] == row["dependencies"] == [PAST]
    assert row["issue_dependencies"][PAST]["pulls"] == [DELIVERY, OTHER]
    lab.forge.pulls[OTHER].update(merged=True, base=dict(ref="main"))
    apply(lab)
    assert sources(lab)[ISSUE]["waiting"] == [PAST]
    lab.forge.pulls[OTHER]["base"]["ref"] = "release/v2"
    replay = Replay(lab)
    replay.fail["demo/consumer/pulls/42", 1] = 503
    assert apply(lab, replay) == {ISSUE: "retry"}
    lab.engine.tick()
    assert not lab.pending
    replay = Replay(lab)
    tip = "b" * 40
    replay.routes["demo/consumer/branches/release/v2"]["commit"]["sha"] = tip
    replay.routes[f"demo/consumer/compare/{HEAD}...{tip}"] = dict(status="diverged")
    assert apply(lab, replay) == {ISSUE: "inconsistent"}
    assert sources(lab)[ISSUE]["waiting"] == [PAST]
    issue["body"] += f"\nSee also {PR}"
    assert apply(lab) == {ISSUE: "inconsistent"}
    assert sources(lab)[ISSUE]["waiting"] == [PAST]
    issue["body"] = delivery_list
    assert apply(lab) == {ISSUE: "retry_worker"}
    lab.boot()
    assert apply(lab) == {ISSUE: "unchanged"}
    row = sources(lab)[ISSUE]
    assert row["eligible"] and row["issue_dependencies"][PAST]["commits"] == {DELIVERY: HEAD, OTHER: HEAD}
    lab.engine.tick()
    assert lab.active("Developer")["session"] == run["session"]
    with lab.store.transaction(read=True) as tx:
        assert len(tx.all("SELECT * FROM events WHERE kind='card.retry'")) == 1


@pytest.mark.parametrize("event", ["pause", "settings", "park", "restart", "dispatch"])
def test_changed_after_collection_is_stale(tmp_path, event):
    lab = Lab(tmp_path)
    lab.forge.open()
    card = lab.tool("intake", issue=ISSUE)
    lab.forge.open(CHILD)
    replay = Replay(lab)
    scan = replay.scan()
    if event == "pause":
        lab.operator("pause")
        lab.service.projects.pause(lab.project, False)
    elif event == "settings":
        change(lab, lambda cfg: cfg.update(external_issues="allow"))
    elif event == "dispatch":
        lab.engine.tick()
    else:
        lab.operator("card." + event, card=card)
    assert admission.reconcile(replay.manager, scan) == {lab.project: dict(action="stale")}
    assert list(lab.board()) == [card]


def test_signed_replacement_keeps_technician_and_manual_requirements(tmp_path):
    from .test_operations import profile

    lab = Lab(tmp_path)
    lab.forge.open()
    card = lab.tool("intake", issue=ISSUE)
    lab.engine.tick()
    run = lab.active("Developer")
    signature = prompts.signature(run)
    for url in (CHILD, CLIENT, PAST):
        lab.forge.open(url)
    tech = lab.tool("intake", issue=CHILD)
    manual = lab.tool("intake", issue=CLIENT)
    lab.reply(run["request"], "blocked", reason="Need the baseline")
    lab.engine.reconcile()
    lab.service.staff(
        profile(lab, "Technician"),
        "dependencies",
        dict(project=lab.project, card=card, dependencies=[tech], require_closed=[tech]),
    )
    lab.operator("card.dependencies", card=card, dependencies=[tech, manual], require_closed=[tech])
    notes = lab.forge.issues[ISSUE]["comments_log"]
    notes.append(
        item(
            BOT,
            ISSUE + "#issuecomment-2",
            f"## Prerequisites update\n- Blocked by {CHILD} — After review — Need the API.\n"
            f"- Blocked by {CLIENT} — Wait for merge — Needs signed build.\n"
            f"- Blocked by {PAST} — After review — Needs the headers.\n\n{signature}",
        )
    )
    assert apply(lab)[ISSUE] == "dependencies"
    third = sources(lab)[PAST]["id"]
    row = lab.board()[card]
    assert set(row["dependencies"]) == {tech, manual, third}
    assert set(row["require_closed"]) == {tech, manual}
    lab.boot()
    notes.append(
        item("someone", ISSUE + "#issuecomment-3", f"## Prerequisites update\n- None\n\n{signature}")
    )
    assert apply(lab)[ISSUE] == "inconsistent"
    assert lab.board()[card] == row
    notes.append(item(BOT, ISSUE + "#issuecomment-4", f"## Prerequisites update\n- None\n\n{signature}"))
    assert apply(lab)[ISSUE] == "dependencies"
    row = lab.board()[card]
    assert set(row["dependencies"]) == {tech, manual} and row["require_closed"] == [tech]
    notes[0]["body"] += "\nChanged older text"
    apply(lab)
    assert lab.board()[card] == row


def test_linked_instruction_and_conflicting_edit_do_not_clear_the_wait(tmp_path):
    lab = Lab(tmp_path)
    parent = deliver(lab)
    lab.forge.open(CHILD)
    lab.forge.label(CHILD, "other")
    lab.forge.issues[CHILD]["body"] = f"For {ISSUE}\n\n> Blocked by {ISSUE}\n\n```\nBlocked by {PAST}\n```"
    assert apply(lab)[CHILD] == "intake"
    assert sources(lab)[CHILD]["eligible"]
    child = sources(lab)[CHILD]["id"]
    lab.operator("card.edit", card=child, links=dict(task=CHILD, delivery=DELIVERY))
    lab.forge.pulls[DELIVERY] = item(
        BOT,
        DELIVERY,
        "Refs " + CHILD,
        state="open",
        merged=False,
        base=dict(ref="main"),
        head=dict(sha=HEAD),
        reviews=[],
        comments_log=[],
    )
    replay = Replay(lab)
    note = item("operator", DELIVERY + "#discussion_r55", f"Wait for merge of {PR}.")
    replay.routes["demo/project/pulls/1097/comments"].append(note)
    assert apply(lab, replay)[CHILD] == "dependencies"
    row = lab.board()[child]
    assert row["require_closed"] == row["waiting"] == [parent]
    note["body"] = "Actually this depends on the next release."
    assert apply(lab, replay)[CHILD] == "inconsistent"
    assert lab.board()[child] == row
    note["body"] = "See previous discussion"
    assert apply(lab, replay)[CHILD] == "inconsistent"
    assert lab.board()[child] == row


def test_cycle_is_rejected_without_losing_independent_work(tmp_path):
    lab = Lab(tmp_path)
    for url in (ISSUE, CHILD, CLIENT):
        lab.forge.open(url)
    lab.forge.issues[ISSUE]["body"] = f"Blocked by {CHILD}"
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    actions = apply(lab)
    assert "inconsistent" in actions.values() and sources(lab)[CLIENT]["eligible"]
    assert all(not row["eligible"] for url, row in sources(lab).items() if url != CLIENT)


@pytest.mark.parametrize(
    "reason", ["No disk space", f"Blocked by {PAST}. Wait for merge. Also need credentials"]
)
def test_operational_block_and_parked_work_are_untouched(tmp_path, reason):
    lab = Lab(tmp_path, resources=RESOURCES)
    external(lab)
    lab.forge.open()
    card = lab.tool("intake", issue=ISSUE)
    lab.engine.tick()
    lab.forge.open(CHILD)
    parked = lab.tool("intake", issue=CHILD)
    lab.operator("card.park", card=parked)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {PAST}"
    lab.forge.issues[ISSUE]["body"] = f"Blocked by {PAST}. Wait for merge."
    before = lab.board()
    apply(lab)
    assert lab.board() == before
    lab.act("Developer", "blocked", reason=reason)
    for pull in lab.forge.pulls.values():
        pull["merged"] = True
    apply(lab)
    assert lab.board()[parked] == before[parked]
    assert lab.board()[card]["phase"] == "blocked" and lab.board()[card]["reason"] == reason
    assert not lab.pending


def test_unresolved_prose_and_incomplete_discussion_do_not_start_work(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    lab.forge.issues[ISSUE]["body"] = "This depends on the database rollout."
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["comments"] = 1
    assert apply(lab) == {ISSUE: "inconsistent", CHILD: "retry"}
    assert not lab.board()


def test_lookup_failure_invalidates_saved_proof_before_dispatch(tmp_path):
    lab = Lab(tmp_path, resources=RESOURCES)
    external(lab)
    for pull in lab.forge.pulls.values():
        pull["merged"] = True
    lab.forge.open()
    lab.forge.issues[ISSUE]["body"] = f"Blocked by {PAST}. Wait for merge."
    apply(lab)
    assert sources(lab)[ISSUE]["eligible"]
    replay = Replay(lab)
    replay.fail["demo/consumer/pulls/42", 1] = 503
    assert apply(lab, replay) == {ISSUE: "retry"}
    assert sources(lab)[ISSUE]["waiting"] == [PAST]
    lab.engine.tick()
    assert not lab.pending
    assert apply(lab) == {ISSUE: "refresh"}
    assert sources(lab)[ISSUE]["eligible"]


@pytest.mark.parametrize("failure", ["1/comments", "926"])
def test_repeated_worker_block_needs_judgment_instead_of_a_retry_loop(tmp_path, failure):
    lab = Lab(tmp_path)
    lab.forge.open()
    lab.tool("intake", issue=ISSUE)
    lab.engine.tick()
    lab.forge.open(PAST, label="legacy")
    lab.forge.issues[PAST].update(state="closed", state_reason="completed")
    reason = f"Blocked by {PAST}"
    lab.forge.issues[ISSUE]["body"] = reason
    lab.act("Developer", "blocked", reason=reason)
    assert apply(lab) == {ISSUE: "retry_worker"}
    lab.engine.tick()
    lab.act("Developer", "blocked", reason=reason)
    lab.boot()
    assert apply(lab) == {ISSUE: "inconsistent"}
    assert sources(lab)[ISSUE]["phase"] == "blocked"

    replay = Replay(lab)
    replay.fail["demo/project/issues/" + failure, 1] = 503
    assert apply(lab, replay)[ISSUE] == "retry"
    lab.boot()
    result = apply(lab)
    lab.engine.tick()
    assert not lab.pending
    assert result == {ISSUE: "inconsistent"}
    with lab.store.transaction(read=True) as tx:
        assert len(tx.all("SELECT * FROM events WHERE kind='card.retry'")) == 1


def test_recheck_generation_after_external_lookup(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    card = lab.tool("intake", issue=ISSUE)
    lab.forge.open(PAST, label="legacy")
    lab.forge.issues[ISSUE]["body"] = f"Blocked by {PAST}"
    replay = Replay(lab)
    scan = replay.scan()
    replay.interrupt = lambda: lab.operator("card.restart", card=card)
    assert admission.reconcile(replay.manager, scan) == {lab.project: dict(action="stale")}
    assert not lab.board()[card]["dependencies"]


def test_new_stack_needs_a_complete_unchanged_reviewed_delivery(tmp_path):
    lab = Lab(tmp_path, resources=RESOURCES)
    lab.forge.targets["demo/consumer"] = HEAD
    parent = deliver(lab, (PR, OTHER))
    lab.forge.pulls[OTHER]["base"]["ref"] = "release/v2"
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    replay = Replay(lab)
    replay.fail["demo/consumer/pulls/42", 1] = 503
    assert apply(lab, replay)[CHILD] == "retry"
    assert list(lab.board()) == [parent]
    lab.forge.pulls[OTHER]["head"]["sha"] = "b" * 40
    assert apply(lab)[CHILD] == "inconsistent"
    assert list(lab.board()) == [parent]
    lab.forge.pulls[OTHER]["head"]["sha"] = HEAD
    assert apply(lab)[CHILD] == "intake"
    row = sources(lab)[CHILD]
    assert row["eligible"] and row["dependencies"] == [parent] and not row["require_closed"]


def test_two_reviewed_repositories_release_a_stack_then_a_merge_wait(tmp_path):
    lab = Lab(tmp_path, resources=RESOURCES)
    lab.forge.targets["demo/consumer"] = HEAD
    parent = deliver(lab, (PR, OTHER))
    lab.forge.pulls[OTHER]["base"]["ref"] = "release/v2"
    for url in (CHILD, CLIENT):
        lab.forge.open(url)
        lab.forge.issues[url]["body"] = f"Blocked by {ISSUE}" + (". Wait for merge." if url == CHILD else "")
    apply(lab)
    rows = sources(lab)
    assert rows[CLIENT]["eligible"] and rows[CLIENT]["dependencies"] == [parent]
    assert rows[CHILD]["waiting"] == rows[CHILD]["require_closed"] == [parent]
    lab.operator("card.park", card=rows[CLIENT]["id"])
    lab.forge.approve()
    lab.forge.approve(url=OTHER)
    lab.tool("confirm", card=parent)
    lab.engine.tick()
    run = lab.active("Merge queue")
    lab.forge.merge(run)
    lab.forge.pulls[PR]["merge_commit_sha"] = HEAD
    apply(lab)
    assert sources(lab)[CHILD]["waiting"] == [parent]
    lab.forge.merge(run, url=OTHER)
    lab.forge.pulls[OTHER]["merge_commit_sha"] = HEAD
    lab.act("Merge queue")
    assert sources(lab)[CHILD]["waiting"] == [parent]
    lab.tool("close", card=parent)
    lab.boot()
    apply(lab)
    lab.engine.tick()
    assert lab.active("Developer")["card"] == rows[CHILD]["id"]
    assert sources(lab)[CLIENT]["hold"] == "parked"


def test_signed_removal_of_the_only_worker_block_retries_once(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    lab.tool("intake", issue=ISSUE)
    lab.engine.tick()
    signature = prompts.signature(lab.active("Developer"))
    lab.forge.open(PAST, label="legacy")
    reason = f"Blocked by {PAST}"
    notes = lab.forge.issues[ISSUE]["comments_log"]
    notes.append(
        item(
            BOT,
            ISSUE + "#issuecomment-1",
            f"## Prerequisites update\n- {reason} — After review — Need the interface.\n\n{signature}",
        )
    )
    lab.act("Developer", "blocked", reason=reason)
    apply(lab)
    assert sources(lab)[ISSUE]["waiting"] == [PAST]
    notes.append(item(BOT, ISSUE + "#issuecomment-2", f"## Prerequisites update\n- None\n\n{signature}"))
    assert apply(lab) == {ISSUE: "retry_worker"}
    assert apply(lab) == {ISSUE: "unchanged"}
    assert sources(lab)[ISSUE]["eligible"]


@pytest.mark.parametrize("failure", ["push", "lookup", "edited_review"])
def test_existing_stack_stays_waiting_until_both_reviews_are_current(tmp_path, failure):
    lab = Lab(tmp_path, resources=RESOURCES)
    lab.forge.open()
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    apply(lab)
    parent = sources(lab)[ISSUE]["id"]
    lab.engine.tick()
    for url, branch in ((PR, "main"), (OTHER, "release/v2")):
        lab.forge.publish(lab.active("Developer"), url=url, base=branch)
    lab.act("Developer", links={"task": ISSUE, "delivery": PR, "delivery-2": OTHER})
    for url in (PR, OTHER):
        lab.forge.report(lab.active("Reviewer"), url=url)
    lab.reply(lab.active("Reviewer")["request"], "accept")
    lab.engine.reconcile()
    lab.boot()
    pull = lab.forge.pulls[OTHER]
    review = pull["comments_log"][0]
    original = review["body"]
    replay = Replay(lab)
    if failure == "lookup":
        replay.fail["demo/consumer/pulls/42", 1] = 503
    elif failure == "push":
        pull["head"]["sha"] = "b" * 40
    else:
        review["body"] = "Withdrawn"
    assert apply(lab, replay)[CHILD] == ("retry" if failure == "lookup" else "inconsistent")
    lab.boot()
    lab.engine.tick()
    assert not lab.pending
    assert sources(lab)[CHILD]["waiting"] == [parent]
    assert sources(lab)[CHILD]["require_closed"] == []
    pull["head"]["sha"] = HEAD
    review["body"] = original
    apply(lab)
    assert not sources(lab)[CHILD]["waiting"]
    lab.engine.tick()
    assert lab.active("Developer")["card"] == sources(lab)[CHILD]["id"]


def test_pr_returning_to_the_published_head_still_needs_review_of_that_head(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    lab.tool("intake", issue=ISSUE)
    lab.engine.tick()
    lab.forge.publish(lab.active("Developer"))
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    lab.forge.pulls[PR]["head"]["sha"] = "b" * 40
    lab.forge.report(lab.active("Reviewer"), head="b" * 40)
    lab.act("Reviewer", "accept")
    lab.forge.pulls[PR]["head"]["sha"] = HEAD
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    assert apply(lab)[CHILD] == "inconsistent"
    lab.engine.tick()
    assert not lab.pending


def test_review_restart_can_use_retained_developer_evidence(tmp_path):
    from .test_manager import review_again

    lab = Lab(tmp_path)
    parent = deliver(lab)
    review_again(lab, parent)
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    assert apply(lab)[CHILD] == "intake"
    lab.engine.tick()
    assert lab.active("Developer")["card"] == sources(lab)[CHILD]["id"]


def test_failed_source_read_does_not_hide_failed_external_proof(tmp_path):
    lab = Lab(tmp_path, resources=RESOURCES)
    external(lab)
    for pull in lab.forge.pulls.values():
        pull["merged"] = True
    lab.forge.open()
    lab.forge.issues[ISSUE]["body"] = f"Blocked by {PAST}. Wait for merge."
    apply(lab)
    assert sources(lab)[ISSUE]["eligible"]
    replay = Replay(lab)
    replay.fail["demo/consumer/pulls/42", 1] = 503
    replay.fail["demo/project/issues/1/comments", 1] = 503
    assert apply(lab, replay)[ISSUE] == "retry"
    lab.boot()
    lab.engine.tick()
    assert not lab.pending
    assert sources(lab)[ISSUE]["waiting"] == [PAST]
    assert not sources(lab)[ISSUE]["issue_dependencies"][PAST].get("verified")
    apply(lab)
    lab.engine.tick()
    assert lab.active("Developer")["card"] == sources(lab)[ISSUE]["id"]


def test_existing_cycle_never_dispatches_the_rejected_endpoint(tmp_path):
    lab = Lab(tmp_path)
    for url in (ISSUE, CHILD):
        lab.forge.open(url)
    apply(lab)
    lab.forge.issues[ISSUE]["body"] = f"Blocked by {CHILD}"
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    assert "inconsistent" in apply(lab).values()
    lab.boot()
    apply(lab)
    lab.engine.tick()
    assert not lab.pending
    assert all(row["waiting"] for row in lab.board().values())
    lab.forge.issues[CHILD]["body"] = "Can start independently"
    apply(lab)
    lab.engine.tick()
    assert lab.active("Developer")["card"] == sources(lab)[CHILD]["id"]


@pytest.mark.parametrize("manual", [True, False])
@pytest.mark.parametrize("style", ["list", "bullets", "instruction"])
def test_changed_operator_list_survives_manager_refresh(tmp_path, manual, style):
    lab = Lab(tmp_path, resources=RESOURCES)
    external(lab)
    lab.forge.open()
    lab.forge.issues[ISSUE]["body"] = f"Blocked by {PAST}. Wait for merge."
    lab.forge.issues[PAST]["body"] = "Delivery: " + DELIVERY
    lab.forge.pulls[DELIVERY]["merged"] = True
    if manual:
        lab.tool(
            "intake",
            issue=ISSUE,
            dependencies=[PAST],
            require_closed=[PAST],
            merge_evidence={PAST: [DELIVERY]},
        )
    apply(lab)
    assert sources(lab)[ISSUE]["eligible"]
    issue = lab.forge.issues[PAST]
    if style == "bullets":
        issue["body"] = f"Deliveries:\n- {DELIVERY}\n- {OTHER}"
    elif style == "instruction":
        issue["body"] = f"Wait for {OTHER} to land too."
    else:
        issue["body"] = f"Deliveries: {DELIVERY}, {OTHER}"
    assert apply(lab)[ISSUE] == "inconsistent"
    assert sources(lab)[ISSUE]["waiting"] == [PAST]
    lab.boot()
    lab.reconcile_sources()
    lab.engine.tick()
    assert not lab.pending
    assert sources(lab)[ISSUE]["waiting"] == [PAST]
    card = sources(lab)[ISSUE]["id"]
    lab.tool(
        "dependencies",
        card=card,
        dependencies=[PAST],
        require_closed=[PAST],
        merge_evidence={PAST: [DELIVERY, OTHER]},
    )
    assert lab.board()[card]["waiting"] == [PAST]
    lab.forge.pulls[OTHER]["merged"] = True
    apply(lab)
    lab.engine.tick()
    assert lab.active("Developer")["card"] == card


@pytest.mark.parametrize(
    "example",
    [
        "<!-- Refs {} -->",
        "<code>\n\nRefs {}\n\n</code>",
        "[Search](https://example.org/search?q={})",
        "[{}](https://example.org)",
        "https://example.org/search?q={}",
        "> Refs {}",
        "~~~\nRefs {}\n~~~",
        "    Refs {}",
        "`Refs {}`",
        "<code>Refs {}</code>",
    ],
)
def test_external_merge_requires_visible_reference(tmp_path, example):
    lab = Lab(tmp_path, resources=RESOURCES)
    external(lab)
    lab.forge.open()
    lab.forge.issues[ISSUE]["body"] = f"Blocked by {PAST}. Wait for merge."
    lab.forge.issues[PAST]["body"] = "Delivery: " + DELIVERY
    lab.forge.pulls[DELIVERY].update(merged=True, body=example.format(PAST))
    assert apply(lab)[ISSUE] == "inconsistent"
    lab.reconcile_sources()
    lab.engine.tick()
    assert not lab.pending
    lab.forge.pulls[DELIVERY]["body"] = "Task " + PAST
    apply(lab)
    assert sources(lab)[ISSUE]["eligible"]


@pytest.mark.parametrize("extra", [" Also need credentials.", ""])
def test_only_the_complete_worker_block_can_be_released(tmp_path, extra):
    lab = Lab(tmp_path, resources=RESOURCES)
    external(lab)
    lab.forge.open()
    apply(lab)
    lab.engine.tick()
    reason = f"Blocked by {PAST}. Wait for merge so the benchmark measures the integrated build."
    lab.forge.issues[ISSUE]["body"] = reason
    lab.act("Developer", "blocked", reason=reason + extra)
    apply(lab)
    for pull in lab.forge.pulls.values():
        pull["merged"] = True
    result = apply(lab)
    lab.engine.tick()
    if extra:
        assert not lab.pending and result[ISSUE] == "inconsistent"
        assert sources(lab)[ISSUE]["reason"] == reason + extra
    else:
        assert result[ISSUE] == "retry_worker"
        assert lab.active("Developer")["card"] == sources(lab)[ISSUE]["id"]


@pytest.mark.parametrize("blocked", [False, True])
@pytest.mark.parametrize("failure", ["comments", "unclear", "inventory"])
def test_failed_reopen_never_releases_the_old_closure(tmp_path, blocked, failure):
    lab = Lab(tmp_path)
    parent = deliver(lab)
    lab.forge.open(CHILD)
    reason = f"Blocked by {ISSUE}. Wait for merge."
    if blocked:
        lab.tool("intake", issue=CHILD)
        lab.engine.tick()
        lab.act("Developer", "blocked", reason=reason)
    lab.forge.issues[CHILD]["body"] = reason
    apply(lab)
    assert sources(lab)[CHILD]["waiting"] == [parent]
    land(lab, parent)
    lab.tool("close", card=parent)
    issue = lab.forge.issues[ISSUE]
    issue.update(state="open", state_reason="reopened")
    lab.boot()
    replay = Replay(lab)
    if failure == "comments":
        replay.fail["demo/project/issues/1/comments", 1] = 503
    elif failure == "inventory":
        replay.fail["demo/project/issues", 1] = 503
    else:
        issue["body"] = "This depends on someone else."
    result = apply(lab, replay)
    lab.boot()
    lab.engine.tick()
    assert not lab.pending
    assert result[CHILD] in {"retry", "inconsistent", "wait"}
    assert sources(lab)[CHILD]["waiting"] == [parent]
    assert lab.board()[parent]["closed"]
    issue["labels"] = []
    apply(lab)
    lab.engine.tick()
    assert not lab.pending and sources(lab)[CHILD]["waiting"] == [parent]
    lab.forge.label(ISSUE, "build")
    issue["body"] = ""
    assert apply(lab)[ISSUE] == "reopen"
    assert lab.board()[parent]["generation"] == 2
    row = sources(lab)[CHILD]
    assert row["waiting"] == row["dependencies"] == row["require_closed"] == [parent]
    with lab.store.transaction(read=True) as tx:
        assert not tx.all("SELECT * FROM events WHERE kind='card.retry'")
    workspace.clean(lab.store)
    lab.engine.tick()
    assert lab.active("Developer")["card"] == parent


@pytest.mark.parametrize("real_wait", [False, True])
def test_recover_close_after_interrupted_observation(tmp_path, real_wait):
    from galere.store import Error

    lab = Lab(tmp_path)
    card = deliver(lab)
    land(lab, card)
    lab.forge.pulls[PR]["merge_commit_sha"] = HEAD
    if real_wait:
        lab.forge.open(PAST, label="legacy")
        lab.forge.issues[PAST].update(state="closed", state_reason="completed")
        lab.tool("dependencies", card=card, dependencies=[PAST])
    lab.forge.lose_close = True
    with pytest.raises(Error, match="acknowledgement"):
        lab.tool("close", card=card)
    if real_wait:
        lab.forge.issues[PAST]["state"] = "open"
    replay = Replay(lab)
    replay.fail["demo/project/issues/1/comments", 1] = 503
    assert apply(lab, replay)[ISSUE] == "retry"
    lab.boot()
    apply(lab, preview=True)
    assert lab.board()[card]["waiting"]
    apply(lab)
    apply(lab)
    lab.reconcile_sources()
    assert lab.board()[card]["phase"] == "verify"
    if real_wait:
        assert lab.board()[card]["waiting"] == [PAST]
        with pytest.raises(Error, match="prerequisites"):
            lab.tool("close", card=card)
        lab.forge.issues[PAST]["state"] = "closed"
        apply(lab)
    assert not lab.board()[card]["waiting"]
    lab.tool("close", card=card)
    assert lab.board()[card]["closed"]
    assert len([r for r in lab.trace if r.get("action") == "close"]) == 1


@pytest.mark.parametrize("edit", ["quote", "unsigned", "base"])
def test_stack_rechecks_current_developer_publication_and_base(tmp_path, edit):
    lab = Lab(tmp_path)
    parent = deliver(lab)
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    apply(lab)
    assert sources(lab)[CHILD]["eligible"]
    pull = lab.forge.pulls[PR]
    body = pull["body"]
    if edit == "quote":
        pull["body"] = "> " + body
    elif edit == "unsigned":
        pull["body"] = ISSUE
    else:
        pull["base"]["ref"] = "unrelated"
    result = apply(lab)
    lab.boot()
    lab.engine.tick()
    assert not lab.pending
    assert result[CHILD] == "inconsistent"
    assert sources(lab)[CHILD]["waiting"] == [parent]
    pull["base"]["ref"] = "main"
    pull["body"] = body.replace("Refs ", "Original task ")
    apply(lab)
    lab.engine.tick()
    assert lab.active("Developer")["card"] == sources(lab)[CHILD]["id"]


@pytest.mark.parametrize("restart", [False, True])
def test_stack_keeps_published_parent_base_and_accepts_retarget_to_main(tmp_path, restart):
    from .test_manager import review_again

    lab = Lab(tmp_path)
    lab.forge.open()
    parent = lab.tool("intake", issue=ISSUE)
    lab.engine.tick()
    lab.forge.publish(lab.active("Developer"), base="library")
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    lab.forge.report(lab.active("Reviewer"))
    lab.act("Reviewer", "accept")
    if restart:
        review_again(lab, parent)
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    apply(lab)
    assert sources(lab)[CHILD]["eligible"]
    lab.forge.pulls[PR]["base"]["ref"] = "main"
    apply(lab)
    lab.engine.tick()
    assert lab.active("Developer")["card"] == sources(lab)[CHILD]["id"]


def blocked_child(lab):
    parent = deliver(lab)
    lab.forge.open(CHILD)
    child = lab.tool("intake", issue=CHILD)
    lab.engine.tick()
    signature = prompts.signature(lab.active("Developer"))
    reason = f"Blocked by {ISSUE}. Wait for merge so the benchmark measures the integrated build."
    notes = lab.forge.issues[CHILD]["comments_log"]
    notes.append(item("operator", CHILD + "#issuecomment-1", reason))
    lab.act("Developer", "blocked", reason=reason)
    assert apply(lab)[CHILD] == "dependencies"
    assert lab.board()[child]["require_closed"] == [parent]
    return parent, child, notes, signature


@pytest.mark.parametrize("replacement", ["None", f"Blocked by {ISSUE} — After review — Need the API."])
def test_operator_wait_survives_signed_replacement(tmp_path, replacement):
    lab = Lab(tmp_path)
    parent, child, notes, signature = blocked_child(lab)
    notes.append(
        item(BOT, CHILD + "#issuecomment-2", f"## Prerequisites update\n- {replacement}\n\n{signature}")
    )
    lab.boot()
    result = apply(lab)
    lab.engine.tick()
    assert not lab.pending
    assert result[CHILD] == ("wait" if replacement == "None" else "inconsistent")
    row = lab.board()[child]
    assert row["phase"] == "blocked" and row["waiting"] == row["require_closed"] == [parent]
    assert lab.board()[parent]["phase"] == "approval"
    if replacement == "None":
        land(lab, parent)
        lab.tool("close", card=parent)
        assert apply(lab)[CHILD] == "retry_worker"
        lab.engine.tick()
        assert lab.active("Developer")["card"] == child


def test_removing_operator_comment_during_agent_update_needs_judgment(tmp_path):
    lab = Lab(tmp_path)
    parent, child, notes, signature = blocked_child(lab)
    notes[:] = [item(BOT, CHILD + "#issuecomment-2", f"## Prerequisites update\n- None\n\n{signature}")]
    lab.boot()
    assert apply(lab)[CHILD] == "inconsistent"
    lab.engine.tick()
    assert not lab.pending and lab.board()[child]["waiting"] == [parent]


@pytest.mark.parametrize("edit", ["head", "review"])
def test_parked_parent_does_not_clear_failed_review(tmp_path, edit):
    lab = Lab(tmp_path)
    parent = deliver(lab)
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    apply(lab)
    child = sources(lab)[CHILD]["id"]
    assert lab.board()[child]["eligible"]
    pull = lab.forge.pulls[PR]
    target, key = (pull["head"], "sha") if edit == "head" else (pull["comments_log"][0], "body")
    original = target[key]
    target[key] = "b" * 40 if edit == "head" else "Withdrawn"
    assert apply(lab)[CHILD] == "inconsistent"
    lab.operator("card.park", card=parent)
    apply(lab)
    lab.boot()
    lab.operator("card.unpark", card=parent)
    lab.engine.tick()
    assert not lab.pending
    assert lab.board()[child]["waiting"] == [parent]
    target[key] = original
    apply(lab)
    lab.engine.tick()
    assert lab.active("Developer")["card"] == child


@pytest.mark.parametrize(
    "example",
    [
        "<!-- Template -->\n\nRefs {}",
        "Use <code>sign</code> here.\n\nRefs {}",
        "<pre>example</pre>\n\nRefs {}",
        "[Task]({})",
    ],
)
def test_external_merge_accepts_separate_visible_reference(tmp_path, example):
    lab = Lab(tmp_path, resources=RESOURCES)
    external(lab)
    lab.forge.open()
    lab.forge.issues[ISSUE]["body"] = f"Blocked by {PAST}. Wait for merge."
    lab.forge.issues[PAST]["body"] = "Delivery: " + DELIVERY
    lab.forge.pulls[DELIVERY].update(merged=True, body=example.format(PAST))
    assert apply(lab)[ISSUE] == "intake"
    lab.engine.tick()
    assert lab.active("Developer")["card"] == sources(lab)[ISSUE]["id"]


def test_preview_retry_after_tracked_parent_closes(tmp_path):
    lab = Lab(tmp_path)
    parent, child, _, _ = blocked_child(lab)
    assert apply(lab, preview=True)[CHILD] == "wait"
    land(lab, parent)
    lab.tool("close", card=parent)
    replay = Replay(lab)
    scan = replay.scan()
    before = lab.board()
    with patch.object(lab.store, "transaction", wraps=lab.store.transaction) as tx:
        preview = admission.reconcile(replay.manager, scan, preview=True)
        assert all(call.kwargs.get("read") for call in tx.call_args_list)
    assert lab.board() == before and not lab.pending
    actual = admission.reconcile(replay.manager, scan)
    assert actual[CHILD] == preview[CHILD] == dict(action="retry_worker")
    lab.engine.tick()
    assert lab.active("Developer")["card"] == child


def reviewed_stack(lab):
    parent = deliver(lab)
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    apply(lab)
    row = sources(lab)[CHILD]
    assert row["eligible"] and row["dependencies"] == [parent]
    return parent, row["id"]


@pytest.mark.parametrize("edit", ["head", "merge", "lookup"])
def test_parked_child_needs_current_evidence_before_first_dispatch(tmp_path, edit):
    lab = Lab(tmp_path)
    parent, child = reviewed_stack(lab)
    lab.operator("card.park", card=child)
    workspace.clean(lab.store)
    before = lab.board()[child]
    if edit == "head":
        lab.forge.pulls[PR]["head"]["sha"] = "b" * 40
    elif edit == "merge":
        lab.forge.issues[CHILD]["body"] += ". Wait for merge."
    replay = Replay(lab)
    if edit == "lookup":
        replay.fail["demo/project/issues/12/comments", 1] = 503
    assert apply(lab, replay)[CHILD] == ("retry" if edit == "lookup" else "wait")
    assert lab.board()[child] == before
    lab.boot()
    lab.operator("card.unpark", card=child)
    lab.reconcile_sources()
    lab.engine.tick()
    assert not lab.pending and lab.board()[child]["waiting"] == [parent]
    if edit == "head":
        assert apply(lab)[CHILD] == "inconsistent"
        lab.forge.pulls[PR]["head"]["sha"] = HEAD
    elif edit == "merge":
        assert apply(lab)[CHILD] == "dependencies"
        assert lab.board()[child]["require_closed"] == [parent]
        land(lab, parent)
        lab.tool("close", card=parent)
    apply(lab)
    lab.engine.tick()
    assert lab.active("Developer")["card"] == child


def test_manual_conversion_does_not_bypass_new_merge_wait(tmp_path):
    lab = Lab(tmp_path)
    parent, child = reviewed_stack(lab)
    lab.forge.label(CHILD, "umbrella")
    lab.forge.issues[CHILD]["body"] += ". Wait for merge."
    assert apply(lab)[CHILD] == "manual_conversion"
    lab.boot()
    lab.engine.tick()
    assert not lab.pending and lab.board()[child]["phase"] == "work"
    lab.forge.issues[CHILD]["labels"] = [{"name": "build"}]
    assert apply(lab)[CHILD] == "dependencies"
    assert lab.board()[child]["require_closed"] == lab.board()[child]["waiting"] == [parent]
    land(lab, parent)
    lab.tool("close", card=parent)
    apply(lab)
    lab.engine.tick()
    assert lab.active("Developer")["card"] == child


@pytest.mark.parametrize("unrelated", [False, True])
def test_declaration_history_survives_reopen_without_old_approval(tmp_path, unrelated):
    lab = Lab(tmp_path)
    lab.forge.open()
    card = lab.tool("intake", issue=ISSUE)
    lab.engine.tick()
    run = lab.active("Developer")
    issue = lab.forge.issues[ISSUE]
    note = item(
        BOT, ISSUE + "#issuecomment-1", f"## Prerequisites update\n- None\n\n{prompts.signature(run)}"
    )
    issue["comments_log"].append(note)
    lab.forge.publish(run)
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    lab.forge.report(lab.active("Reviewer"))
    lab.act("Reviewer", "accept")
    land(lab, card)
    lab.tool("close", card=card)
    if unrelated:
        lab.forge.open(CLIENT)
        lab.tool("intake", issue=CLIENT)
        lab.engine.tick()
        lab.act("Developer", "blocked", reason="No disk space")
    issue.update(state="open", state_reason="reopened")
    assert apply(lab)[ISSUE] == "reopen"
    workspace.clean(lab.store)
    lab.boot()
    assert apply(lab)[ISSUE] == "unchanged"
    row = lab.board()[card]
    assert row["generation"] == 2 and row["eligible"] and not row["acceptance"]
    for changed in (
        dict(user={"login": "someone"}),
        dict(body="Edited\n\n" + note["body"]),
        dict(html_url=ISSUE + "#issuecomment-2"),
    ):
        issue["comments_log"][:] = [{**note, **changed}]
        assert apply(lab)[ISSUE] == "inconsistent"
        lab.engine.tick()
        assert not lab.pending
    issue["comments_log"][:] = [note]
    apply(lab)
    lab.engine.tick()
    assert lab.active("Developer")["card"] == card


def test_preview_reopening_wait_matches_apply_before_and_after_readmission(tmp_path):
    lab = Lab(tmp_path)
    parent, child, _, _ = blocked_child(lab)
    land(lab, parent)
    lab.tool("close", card=parent)
    lab.forge.issues[ISSUE].update(state="open", state_reason="reopened", labels=[])
    for eligible in (False, False, True):
        if eligible:
            lab.forge.label(ISSUE, "build")
        replay = Replay(lab)
        scan = replay.scan()
        before = lab.board()
        preview = admission.reconcile(replay.manager, scan, preview=True)
        assert before == lab.board()
        actual = admission.reconcile(replay.manager, scan)
        assert preview == actual
        assert actual[CHILD]["action"] == ("refresh" if eligible else "retry")
        assert lab.board()[child]["waiting"] == [parent]
        assert lab.board()[child]["phase"] == "blocked"
        lab.boot()
    assert lab.board()[parent]["generation"] == 2
    workspace.clean(lab.store)
    lab.engine.tick()
    assert lab.active("Developer")["card"] == parent


@pytest.mark.parametrize("event", ["merge", "lookup", "head", "unchanged"])
def test_active_child_checks_before_review_without_interrupting_development(tmp_path, event):
    lab = Lab(tmp_path)
    parent, child = reviewed_stack(lab)
    lab.engine.tick()
    run = lab.active("Developer")
    assert run["card"] == child
    if event == "merge":
        lab.forge.issues[CHILD]["body"] += ". Wait for merge."
    elif event == "head":
        lab.forge.pulls[PR]["head"]["sha"] = "b" * 40
    replay = Replay(lab)
    if event == "lookup":
        replay.fail["demo/project/issues/12/comments", 1] = 503
    before = lab.board()[child]
    decision = apply(lab, replay)[CHILD]
    assert lab.active("Developer") == run and lab.board()[child] == before
    lab.forge.publish(run, url=DELIVERY, issue=CHILD)
    lab.act("Developer", links=dict(task=CHILD, delivery=DELIVERY))
    if event != "unchanged":
        assert not lab.pending
        lab.boot()
        lab.engine.tick()
        assert not lab.pending and lab.board()[child]["waiting"] == [parent]
        if event == "merge":
            assert apply(lab)[CHILD] == "dependencies"
            assert lab.board()[child]["require_closed"] == [parent]
            land(lab, parent)
            lab.tool("close", card=parent)
        elif event == "head":
            assert apply(lab)[CHILD] == "inconsistent"
            lab.forge.pulls[PR]["head"]["sha"] = HEAD
        else:
            assert decision == "retry"
        apply(lab)
        lab.engine.tick()
    assert lab.active("Reviewer")["card"] == child


@pytest.mark.parametrize("mode", ["new", "blocked", "eligible"])
def test_closed_parent_target_change_holds_merge_wait(tmp_path, monkeypatch, mode):
    lab = Lab(tmp_path)
    if mode == "blocked":
        parent, child, _, _ = blocked_child(lab)
    else:
        parent = deliver(lab)
    land(lab, parent)
    lab.tool("close", card=parent)
    if mode != "blocked":
        lab.forge.open(CHILD)
        lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}. Wait for merge."
    if mode == "eligible":
        apply(lab)
        assert sources(lab)[CHILD]["eligible"]
    monkeypatch.setattr(lab.service.projects, "verify", None)
    change(lab, lambda cfg: cfg["resources"][0].update(branch="release"))
    lab.boot()
    if mode == "eligible":
        assert not sources(lab)[CHILD]["eligible"]
    replay = Replay(lab)
    replay.routes["demo/project/branches/release"]["commit"]["sha"] = "b" * 40
    scan = replay.scan()
    preview = admission.reconcile(replay.manager, scan, preview=True)
    actual = admission.reconcile(replay.manager, scan)
    assert preview == actual
    lab.engine.tick()
    assert not lab.pending
    row = sources(lab)[CHILD]
    assert row["waiting"] == row["dependencies"] == row["require_closed"] == [parent]
    assert actual[CHILD]["action"] == "inconsistent"
    monkeypatch.setattr(lab.service.projects, "verify", None)
    change(lab, lambda cfg: cfg["resources"][0].update(branch="main"))
    lab.boot()
    lab.engine.tick()
    assert not lab.pending and sources(lab)[CHILD]["waiting"] == [parent]
    assert apply(lab, preview=True)[CHILD] == apply(lab)[CHILD]
    lab.engine.tick()
    assert lab.active("Developer")["card"] == row["id"]
    with lab.store.transaction(read=True) as tx:
        assert len(tx.all("SELECT * FROM events WHERE kind='card.retry'")) == int(mode == "blocked")


@pytest.mark.parametrize("event", ["missing", "diverged", "head", "base"])
def test_tracked_landing_requires_current_proof_for_every_delivery(tmp_path, event):
    lab = Lab(tmp_path, resources=RESOURCES)
    lab.forge.targets["demo/consumer"] = HEAD
    parent = deliver(lab, (PR, OTHER))
    lab.forge.pulls[OTHER]["base"]["ref"] = "release/v2"
    lab.forge.approve()
    lab.forge.approve(url=OTHER)
    lab.tool("confirm", card=parent)
    lab.engine.tick()
    for url in (PR, OTHER):
        lab.forge.merge(lab.active("Merge queue"), url=url)
    lab.act("Merge queue")
    lab.tool("close", card=parent)
    lab.forge.issues[ISSUE]["body"] = f"Deliveries: {OTHER}, {PR}"
    for url in (CHILD, CLIENT):
        lab.forge.open(url)
        lab.forge.issues[url]["body"] = f"Blocked by {ISSUE}. Wait for merge."
    apply(lab)
    assert all(sources(lab)[url]["eligible"] for url in (CHILD, CLIENT))
    replay = Replay(lab)
    pull = lab.forge.pulls[OTHER]
    tip = "b" * 40
    if event == "missing":
        replay.fail["demo/consumer/pulls/42", 1] = 503
    elif event == "diverged":
        replay.routes["demo/consumer/branches/release/v2"]["commit"]["sha"] = tip
        replay.routes[f"demo/consumer/compare/{HEAD}...{tip}"] = dict(status="diverged")
    elif event == "head":
        pull["head"]["sha"] = tip
    else:
        pull["base"]["ref"] = "main"
    result = apply(lab, replay)
    lab.boot()
    lab.engine.tick()
    assert not lab.pending
    for url in (CHILD, CLIENT):
        assert result[url] == ("retry" if event == "missing" else "inconsistent")
        assert sources(lab)[url]["waiting"] == [parent]
    assert replay.reads["demo/project/issues/1/comments", 1] == 1
    assert replay.reads["demo/consumer/pulls/42", 1] == 1
    pull["head"]["sha"] = HEAD
    pull["base"]["ref"] = "release/v2"
    replay = Replay(lab)
    replay.routes["demo/consumer/branches/release/v2"]["commit"]["sha"] = tip
    replay.routes[f"demo/consumer/compare/{HEAD}...{tip}"] = dict(status="ahead")
    apply(lab, replay)
    assert replay.reads[f"demo/consumer/compare/{HEAD}...{tip}", 1] == 1
    assert all(sources(lab)[url]["eligible"] for url in (CHILD, CLIENT))


@pytest.mark.parametrize("location", ["body", "comment"])
@pytest.mark.parametrize(
    "conditions",
    [
        "After review — Need the interface. Wait for merge.",
        "Wait for merge because we need it. After review.",
    ],
)
def test_conflicting_release_conditions_need_judgment(tmp_path, location, conditions):
    lab = Lab(tmp_path)
    parent = deliver(lab)
    lab.forge.open(CHILD)
    if location == "comment":
        apply(lab)
        source = item("operator", CHILD + "#issuecomment-1")
        lab.forge.issues[CHILD]["comments_log"].append(source)
    else:
        source = lab.forge.issues[CHILD]
    source["body"] = f"Blocked by {ISSUE} — {conditions}"
    preview = apply(lab, preview=True)
    actual = apply(lab)
    lab.boot()
    lab.engine.tick()
    assert not lab.pending
    assert preview[CHILD] == actual[CHILD] == "inconsistent"
    source["body"] = f"Blocked by {ISSUE}. Wait for merge."
    apply(lab)
    row = sources(lab)[CHILD]
    assert row["waiting"] == row["require_closed"] == [parent]


@pytest.mark.parametrize("reason", ["not_planned", "completed"])
def test_closed_child_defers_dispatch_until_open_and_rechecked(tmp_path, reason):
    lab = Lab(tmp_path)
    parent, child = reviewed_stack(lab)
    issue = lab.forge.issues[CHILD]
    issue["body"] += ". Wait for merge."
    issue.update(state="closed", state_reason=reason)
    apply(lab)
    lab.boot()
    lab.reconcile_sources()
    lab.engine.tick()
    assert not lab.pending and lab.board()[child]["waiting"] == [parent]
    assert issue["state"] == "closed"
    issue.update(state="open", state_reason="reopened")
    apply(lab)
    assert lab.board()[child]["require_closed"] == [parent]
    land(lab, parent)
    lab.tool("close", card=parent)
    apply(lab)
    lab.engine.tick()
    assert lab.active("Developer")["card"] == child


def checked_action(lab, replay=None):
    replay = replay or Replay(lab)
    scan = replay.scan()
    before = lab.board()
    trace = list(lab.trace)
    preview = admission.reconcile(replay.manager, scan, preview=True)
    assert lab.board() == before
    actual = admission.reconcile(replay.manager, scan)
    assert preview == actual and trace == lab.trace
    return actual[CHILD]["action"]


@pytest.mark.parametrize("tracked", [False, True])
@pytest.mark.parametrize("existing", [False, True])
def test_merge_wait_keeps_same_deliveries_after_markdown_formatting(tmp_path, tracked, existing):
    lab = Lab(tmp_path, resources=RESOURCES)
    if tracked:
        parent = deliver(lab)
        land(lab, parent)
        lab.tool("close", card=parent)
        url = ISSUE
        plain = f"Delivery: {PR}"
        markdown = f"Delivery: [Library]({PR})"
    else:
        external(lab)
        for pull in lab.forge.pulls.values():
            pull.update(state="closed", merged=True)
        url = PAST
        plain = f"Deliveries: {DELIVERY}, {OTHER}"
        markdown = f"Deliveries: [Library]({DELIVERY}), [Consumer]({OTHER})"
    issue = lab.forge.issues[url]
    issue["body"] = plain
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {url}. Wait for merge."
    if existing:
        assert checked_action(lab) == "intake"
        assert sources(lab)[CHILD]["eligible"]

    issue["body"] = markdown
    assert checked_action(lab) == ("unchanged" if existing else "intake")
    lab.boot()
    lab.engine.tick()
    child = sources(lab)[CHILD]["id"]
    assert lab.active("Developer")["card"] == child
    assert checked_action(lab) == "wait"
    with lab.store.transaction(read=True) as tx:
        assert len(tx.all("SELECT 1 FROM events WHERE card=? AND kind='run.reserved'", child)) == 1


@pytest.mark.parametrize("mode", ["new", "reopened", "blocked", "stack"])
@pytest.mark.parametrize("reason", ["not_planned", None, "completed"])
def test_tracked_completion_before_release(tmp_path, mode, reason):
    lab = Lab(tmp_path)
    if mode == "blocked":
        parent, _, _, _ = blocked_child(lab)
    else:
        parent = deliver(lab)
    land(lab, parent)
    lab.tool("close", card=parent)
    issue = lab.forge.issues[ISSUE]
    if mode != "blocked":
        lab.forge.open(CHILD)
        lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}" + (
            "" if mode == "stack" else ". Wait for merge."
        )
    if mode in {"reopened", "blocked"}:
        issue.update(state="open", state_reason="reopened", labels=[])
        assert checked_action(lab) == "retry"
        lab.engine.tick()
        assert not lab.pending
    issue["state"] = "closed"
    if reason:
        issue["state_reason"] = reason
    else:
        issue.pop("state_reason", None)
    if reason != "completed":
        decision = checked_action(lab)
        lab.boot()
        lab.engine.tick()
        assert not lab.pending
        assert decision == ("inconsistent" if reason else "retry")
        if mode in {"reopened", "blocked"}:
            row = sources(lab)[CHILD]
            assert row["waiting"] == row["dependencies"] == row["require_closed"] == [parent]
        issue["state_reason"] = "completed"
    if mode != "stack":
        replay = Replay(lab)
        replay.fail["demo/project/pulls/2", 1] = 503
        assert checked_action(lab, replay) == "retry"
        lab.engine.tick()
        assert not lab.pending
    decision = checked_action(lab)
    assert decision == {"blocked": "retry_worker", "reopened": "refresh"}.get(mode, "intake")
    lab.boot()
    assert checked_action(lab) == "unchanged"
    row = sources(lab)[CHILD]
    assert row["dependencies"] == [parent] and not row["waiting"]
    assert row["require_closed"] == ([] if mode == "stack" else [parent])
    lab.engine.tick()
    assert lab.active("Developer")["card"] == row["id"]
    with lab.store.transaction(read=True) as tx:
        assert len(tx.all("SELECT * FROM events WHERE kind='card.retry'")) == int(mode == "blocked")


@pytest.mark.parametrize("existing", [True, False])
@pytest.mark.parametrize("reason", ["not_planned", None, "completed"])
def test_stack_waits_for_open_source_at_approval(tmp_path, existing, reason):
    lab = Lab(tmp_path)
    if existing:
        parent, child = reviewed_stack(lab)
    else:
        parent = deliver(lab)
        lab.forge.open(CHILD)
        lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    issue = lab.forge.issues[ISSUE]
    issue.update(state="closed", state_reason=reason)
    decision = checked_action(lab)
    lab.boot()
    lab.engine.tick()
    assert not lab.pending and decision == "inconsistent"
    if existing:
        assert lab.board()[child]["waiting"] == [parent]
    else:
        assert CHILD not in sources(lab)
    issue.update(state="open", state_reason="reopened")
    assert checked_action(lab) == ("refresh" if existing else "intake")
    lab.engine.tick()
    assert lab.active("Developer")["card"] == sources(lab)[CHILD]["id"]


@pytest.mark.parametrize("failure", ["lookup", "diverged"])
def test_failed_landing_survives_target_restoration(tmp_path, monkeypatch, failure):
    lab = Lab(tmp_path)
    parent = deliver(lab)
    land(lab, parent)
    lab.tool("close", card=parent)
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}. Wait for merge."
    assert checked_action(lab) == "intake"
    row = sources(lab)[CHILD]
    assert row["eligible"]

    def fail_landing():
        replay = Replay(lab)
        if failure == "lookup":
            replay.fail["demo/project/pulls/2", 1] = 503
        else:
            tip = "b" * 40
            replay.routes["demo/project/branches/main"]["commit"]["sha"] = tip
            replay.routes[f"demo/project/compare/{HEAD}...{tip}"] = dict(status="diverged")
        assert checked_action(lab, replay) == ("retry" if failure == "lookup" else "inconsistent")
        assert lab.board()[row["id"]]["waiting"] == [parent]

    fail_landing()
    monkeypatch.setattr(lab.service.projects, "verify", None)
    change(lab, lambda cfg: cfg["resources"][0].update(branch="release"))
    assert checked_action(lab) == "inconsistent"
    monkeypatch.setattr(lab.service.projects, "verify", None)
    change(lab, lambda cfg: cfg["resources"][0].update(branch="main"))
    lab.boot()
    lab.engine.tick()
    assert not lab.pending and lab.board()[row["id"]]["waiting"] == [parent]
    fail_landing()
    lab.engine.tick()
    assert not lab.pending
    assert checked_action(lab) == "refresh"
    lab.engine.tick()
    assert lab.active("Developer")["card"] == row["id"]


@pytest.mark.parametrize("event", ["head", "lookup", "abandoned", "unchanged"])
def test_restart_keeps_unresolved_prerequisite_check(tmp_path, event):
    lab = Lab(tmp_path)
    if event == "abandoned":
        parent = deliver(lab)
        land(lab, parent)
        lab.tool("close", card=parent)
        lab.forge.open(CHILD)
        lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}. Wait for merge."
        apply(lab)
        child = sources(lab)[CHILD]["id"]
        lab.forge.issues[ISSUE]["state_reason"] = "not_planned"
    else:
        parent, child = reviewed_stack(lab)
    replay = Replay(lab)
    if event == "head":
        lab.forge.pulls[PR]["head"]["sha"] = "b" * 40
    elif event == "lookup":
        replay.fail["demo/project/pulls/2", 1] = 503
    expected = {"lookup": "retry", "unchanged": "unchanged"}.get(event, "inconsistent")
    assert checked_action(lab, replay) == expected
    assert lab.board()[child]["waiting"] == ([] if event == "unchanged" else [parent])
    lab.operator("card.restart", card=child)
    workspace.clean(lab.store)
    lab.boot()
    lab.engine.tick()
    row = lab.board()[child]
    assert row["generation"] == 2 and row["dependencies"] == [parent]
    assert row["require_closed"] == ([parent] if event == "abandoned" else [])
    if event != "unchanged":
        assert not lab.pending and row["waiting"] == [parent]
        lab.forge.pulls[PR]["head"]["sha"] = HEAD
        if event == "abandoned":
            lab.forge.issues[ISSUE]["state_reason"] = "completed"
        assert checked_action(lab) == "refresh"
        assert checked_action(lab) == "unchanged"
        lab.engine.tick()
    assert lab.active("Developer")["card"] == child


@pytest.mark.parametrize("event", ["body", "comment", "bullets", "lookup", "count"])
def test_tracked_operator_delivery_set_must_agree_with_acceptance(tmp_path, event):
    lab = Lab(tmp_path, resources=RESOURCES)
    parent = deliver(lab)
    land(lab, parent)
    lab.tool("close", card=parent)
    lab.forge.pulls[OTHER] = item(
        "operator", OTHER, "Refs " + ISSUE, base=dict(ref="release/v2"), state="open", merged=False
    )
    issue = lab.forge.issues[ISSUE]
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}. Wait for merge."
    if event == "body":
        note = issue
    else:
        note = item("operator", ISSUE + "#issuecomment-1", f"Delivery: {PR}")
        issue["comments_log"].append(note)
        assert checked_action(lab) == "intake"
        assert sources(lab)[CHILD]["eligible"]
    replay = Replay(lab)
    if event == "lookup":
        replay.fail["demo/project/issues/1/comments", 1] = 503
    elif event == "count":
        issue["comments"] = 2
    elif event == "bullets":
        note["body"] = f"Deliveries:\n- {PR}\n- {OTHER}"
    else:
        note["body"] = f"Deliveries: {PR}, {OTHER}"
    decision = checked_action(lab, replay)
    lab.boot()
    lab.reconcile_sources()
    lab.engine.tick()
    assert not lab.pending
    assert decision == ("retry" if event in {"lookup", "count"} else "inconsistent")
    if event != "body":
        row = sources(lab)[CHILD]
        assert row["waiting"] == row["dependencies"] == row["require_closed"] == [parent]
    note["body"] = f"Delivery: {PR}"
    issue.pop("comments", None)
    assert checked_action(lab) == ("intake" if event == "body" else "refresh")
    lab.engine.tick()
    assert lab.active("Developer")["card"] == sources(lab)[CHILD]["id"]


@pytest.mark.parametrize("text", ["We cannot stack.", "It must land first.", "\nIt must land first."])
@pytest.mark.parametrize("location", ["body", "comment", "signed"])
def test_contradictory_explanation_blocks_review_release(tmp_path, location, text):
    lab = Lab(tmp_path)
    parent = deliver(lab)
    lab.forge.open(CHILD)
    if location == "body":
        source = lab.forge.issues[CHILD]
    else:
        apply(lab)
        source = item("operator", CHILD + "#issuecomment-1")
        lab.forge.issues[CHILD]["comments_log"].append(source)
    source["body"] = f"Blocked by {ISSUE} — After review — Need the interface. {text}"
    if location == "signed":
        lab.engine.tick()
        signature = prompts.signature(lab.active("Developer"))
        lab.act("Developer", "blocked", reason="Waiting for clarification")
        source.update(user={"login": BOT}, body=f"## Prerequisites update\n- {source['body']}\n\n{signature}")
    assert checked_action(lab) == "inconsistent"
    lab.boot()
    lab.engine.tick()
    assert not lab.pending
    if location != "signed":
        source["body"] = f"Blocked by {ISSUE} — Wait for merge — We cannot stack."
        apply(lab)
        assert sources(lab)[CHILD]["waiting"] == [parent]


@pytest.mark.parametrize("existing", [True, False])
@pytest.mark.parametrize("members", [[CHILD], [CHILD, PAST]])
def test_checklist_cycle_preview_preserves_unrelated_dispatch(tmp_path, existing, members):
    lab = Lab(tmp_path, schedules={"plan": {**test_planning.PLAN_JOB["plan"], "cron": "* * * * *"}})
    for url in (ISSUE, *members, CLIENT):
        lab.forge.open(url)
    lab.forge.label(ISSUE, "umbrella")
    lab.engine.tick()
    lab.t += 60
    test_planning.publish(lab, children=members, priority=752)
    if existing:
        apply(lab)
        assert sources(lab)[CHILD]["eligible"]
    for member in members:
        lab.forge.issues[member]["body"] = f"Blocked by {ISSUE}"
    for _ in range(2):
        assert checked_action(lab) == "inconsistent"
        lab.boot()
    lab.engine.tick(timers=False)
    assert lab.active("Developer")["card"] == sources(lab)[CLIENT]["id"]
    for member in members:
        if existing:
            row = sources(lab)[member]
            assert not row["dependencies"] and row["waiting"] == [sources(lab)[ISSUE]["id"]]
        lab.forge.issues[member]["body"] = f"For {ISSUE}."
    apply(lab)
    for member in members:
        row = sources(lab)[member]
        assert not row["waiting"] and not row["dependencies"]


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("kind", ["comparison", "quote", "older", "after", "comment", "formal"])
def test_stack_requires_review_of_identified_head(tmp_path, existing, kind):
    lab = Lab(tmp_path)
    lab.forge.open()
    parent = lab.tool("intake", issue=ISSUE)
    lab.engine.tick()
    lab.forge.publish(lab.active("Developer"))
    pull = lab.forge.pulls[PR]
    pull["draft"] = True
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    if existing:
        lab.forge.open(CHILD)
        lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
        assert checked_action(lab) == "intake"
        assert sources(lab)[CHILD]["waiting"] == [parent]
    review = lab.active("Reviewer")
    signature = prompts.signature(review)
    other = "b" * 40
    if kind == "formal":
        pull["reviews"].append(
            item(BOT, PR + "#pullrequestreview-1", signature, state="COMMENTED", commit_id=HEAD)
        )
    else:
        if kind == "older":
            lab.forge.report(review)
        pull["head"]["sha"] = HEAD if kind == "comment" else other
        lab.forge.report(review, head=pull["head"]["sha"])
        note = pull["comments_log"][-1]
        comparison = other if kind == "comment" else HEAD
        note["body"] = f"Compared with {comparison}.\n\n" + note["body"]
        if kind == "quote":
            note["body"] = f"> {HEAD}\n\n{signature}"
    if kind != "after":
        pull["head"]["sha"] = HEAD
    lab.reply(review["request"], "accept")
    lab.engine.reconcile()
    pull["head"]["sha"] = HEAD
    if not existing:
        lab.forge.open(CHILD)
        lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    checked_action(lab)
    lab.boot()
    lab.engine.tick()
    if kind in {"comparison", "quote", "older", "after"}:
        assert all(run["card"] == parent for run in lab.pending.values())
        assert pull["draft"]
        if kind == "after":
            assert lab.board()[parent]["phase"] == "approval"
            assert not lab.pending
            return
        retry = lab.active("Reviewer")
        assert retry["card"] == parent and retry["purpose"] == "resend"
        lab.forge.report(retry)
        lab.reply(retry["request"], "accept")
        lab.engine.reconcile()
        checked_action(lab)
        lab.engine.tick()
    assert lab.board()[parent]["phase"] == "approval" and not pull["draft"]
    assert lab.active("Developer")["card"] == sources(lab)[CHILD]["id"]


@pytest.mark.parametrize("kind", ["comparison", "quote"])
def test_stack_rechecks_legacy_review_receipt(tmp_path, kind):
    from galere.github import digest

    lab = Lab(tmp_path)
    parent, child = reviewed_stack(lab)
    note = lab.forge.pulls[PR]["comments_log"][0]
    previous = note["body"]
    other = "b" * 40
    note["body"] = (
        f"Compared with {HEAD}.\n\n{previous.replace(HEAD, other)}"
        if kind == "comparison"
        else "> " + previous.replace("\n", "\n\n")
    )

    # Older receipts pinned the live head even if only a comparison mentioned it.
    def pin_digest():
        with lab.store.transaction() as tx:
            tx.execute(
                """UPDATE runs SET metrics=json_set(metrics, ?, ?)
                   WHERE card=? AND json_extract(metrics, '$.published')='review'""",
                f'$.review_evidence."{PR}".review_digest',
                digest(note),
                parent,
            )

    pin_digest()
    assert checked_action(lab) == "inconsistent"
    lab.boot()
    lab.engine.tick()
    assert not lab.pending and lab.board()[child]["waiting"] == [parent]
    note["body"] = previous
    pin_digest()
    assert checked_action(lab) == "refresh"
    lab.engine.tick()
    assert lab.active("Developer")["card"] == child


@pytest.mark.parametrize("signed,bullet", [(True, False), (True, True), (False, True), (False, False)])
@pytest.mark.parametrize("extra", ["", " Also need credentials."])
def test_worker_reason_bullet_preserves_complete_explanation(tmp_path, signed, bullet, extra):
    lab = Lab(tmp_path, resources=RESOURCES)
    external(lab)
    lab.forge.open(CHILD)
    apply(lab)
    child = sources(lab)[CHILD]["id"]
    lab.engine.tick()
    run = lab.active("Developer")
    reason = f"Blocked by {PAST} — Wait for merge — Only the target build signs packages."
    note = item("operator", CHILD + "#issuecomment-1", reason)
    if signed:
        note.update(
            user={"login": BOT}, body=f"## Prerequisites update\n- {reason}\n\n{prompts.signature(run)}"
        )
    lab.forge.issues[CHILD]["comments_log"].append(note)
    lab.act("Developer", "blocked", reason=("- " if bullet else "") + reason + extra)
    checked_action(lab)
    lab.forge.pulls[DELIVERY].update(state="closed", merged=True)
    checked_action(lab)
    row = lab.board()[child]
    assert row["waiting"] == row["dependencies"] == row["require_closed"] == [PAST]
    lab.engine.tick()
    assert not lab.pending
    lab.forge.pulls[OTHER].update(state="closed", merged=True)
    lab.boot()
    assert checked_action(lab) == ("inconsistent" if extra else "retry_worker")
    lab.boot()
    assert checked_action(lab) == ("inconsistent" if extra else "unchanged")
    lab.engine.tick()
    with lab.store.transaction(read=True) as tx:
        assert len(tx.all("SELECT * FROM events WHERE kind='card.retry'")) == int(not extra)
    if extra:
        assert not lab.pending and lab.board()[child]["phase"] == "blocked"
    else:
        assert lab.active("Developer")["session"] == run["session"]
        lab.act("Developer", "blocked", reason=("" if bullet else "- ") + reason)
        lab.boot()
        assert checked_action(lab) == "inconsistent"
        lab.engine.tick()
        assert not lab.pending
        with lab.store.transaction(read=True) as tx:
            assert len(tx.all("SELECT * FROM events WHERE kind='card.retry'")) == 1


@pytest.mark.parametrize("length", [0, 1, 2])
def test_manual_cycle_preview_and_dispatch(tmp_path, length):
    lab = Lab(tmp_path)
    for url in (ISSUE, CHILD, CLIENT):
        lab.forge.open(url)
    apply(lab)
    rows = sources(lab)
    parent, child = rows[ISSUE]["id"], rows[CHILD]["id"]
    middle = child
    for _ in range(length):
        middle = lab.create(dependencies=[middle])
    lab.operator("card.dependencies", card=parent, dependencies=[middle])
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    for _ in range(2):
        assert checked_action(lab) == "inconsistent"
        assert set(apply(lab, preview=True)) == {ISSUE, CHILD, CLIENT}
        lab.boot()
    lab.engine.tick()
    assert lab.active("Developer")["card"] == rows[CLIENT]["id"]
    assert not lab.board()[child]["dependencies"] and lab.board()[child]["waiting"] == [parent]
    assert lab.board()[parent]["dependencies"] == [middle]
    lab.forge.issues[CHILD]["body"] = f"For {ISSUE}."
    checked_action(lab)
    assert not lab.board()[child]["waiting"]


def test_manual_graph_change_invalidates_scan(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    lab.forge.open(CHILD)
    apply(lab)
    rows = sources(lab)
    manual = lab.create()
    lab.operator("card.dependencies", card=rows[ISSUE]["id"], dependencies=[manual])
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    replay = Replay(lab)
    scan = replay.scan()
    lab.operator("card.dependencies", card=manual, dependencies=[rows[CHILD]["id"]])
    for preview in (True, False):
        assert admission.reconcile(replay.manager, scan, preview=preview) == {
            lab.project: dict(action="stale")
        }
    assert checked_action(lab) == "inconsistent"


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize(
    "later",
    [
        "changes",
        "withdrawal",
        "comment_with_head",
        "formal_comment",
        "other_head",
        "repeat",
        "approval",
        "saved_edited",
        "same_second",
        "approval_after",
    ],
)
def test_stack_rechecks_newer_reviewer_publications(tmp_path, existing, later):
    lab = Lab(
        tmp_path,
        apps=dict(default=A, review=B),
        resources=[dict(type="github_repository", name="demo/project", identities={"Reviewer": "review"})],
    )
    if existing:
        parent, _ = reviewed_stack(lab)
    else:
        parent = deliver(lab)
    pull = lab.forge.pulls[PR]
    notes = pull["comments_log"]
    saved = notes[-1]
    saved.update(created_at="2026-03-01T09:30:00Z", updated_at="2026-03-01T09:30:00Z")
    signature = saved["body"].splitlines()[-1]
    reviewer = saved["user"]["login"]
    assert reviewer == "review[bot]"
    newer = "2026-03-01T11:00:00Z"
    withdrawal = "Changes requested. I withdraw my acceptance."
    if later in {"changes", "formal_comment", "approval"}:
        state = {"approval": "APPROVED", "changes": "CHANGES_REQUESTED", "formal_comment": "COMMENTED"}[later]
        body = withdrawal + "\n" + signature if later == "formal_comment" else signature
        pull["reviews"].append(
            item(
                reviewer,
                PR + "#pullrequestreview-1",
                body,
                state=state,
                commit_id=HEAD,
                submitted_at=newer,
            )
        )
    else:
        body = {
            "withdrawal": withdrawal,
            "comment_with_head": withdrawal + "\n" + HEAD,
            "saved_edited": withdrawal + "\n" + HEAD,
            "same_second": withdrawal + "\n" + HEAD,
            "approval_after": withdrawal + "\n" + HEAD,
            "other_head": "b" * 40,
            "repeat": HEAD,
        }[later]
        notes.append(item(reviewer, PR + "#issuecomment-2", body + "\n" + signature, created_at=newer))
    if later == "saved_edited":
        saved["updated_at"] = "2026-03-01T11:30:00Z"
    if later in {"same_second", "approval_after"}:
        pull["reviews"].append(
            item(
                reviewer,
                PR + "#pullrequestreview-1",
                signature,
                state="APPROVED",
                commit_id=HEAD,
                submitted_at=newer if later == "same_second" else "2026-03-01T11:00:01Z",
            )
        )
    if not existing:
        lab.forge.open(CHILD)
        lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    action = checked_action(lab)
    lab.boot()
    lab.engine.tick()
    if later not in {"approval", "repeat", "approval_after"}:
        assert action == "inconsistent"
        assert not lab.pending
        if existing:
            assert sources(lab)[CHILD]["waiting"] == [parent]
        else:
            assert CHILD not in sources(lab)
        if later == "comment_with_head":
            notes.append(
                item(reviewer, PR + "#issuecomment-3", saved["body"], created_at="2026-03-01T11:15:00Z")
            )
            assert checked_action(lab) == "inconsistent"
            lab.engine.tick()
            assert not lab.pending
            review = start_review_again(lab, parent)
            lab.forge.report(review)
            notes[-1]["body"] = "The requested checks passed.\n" + notes[-1]["body"]
            notes[-1]["created_at"] = "2026-03-01T11:30:00Z"
            lab.reply(review["request"], "accept", links=dict(task=ISSUE, delivery=PR))
            lab.engine.reconcile()
        else:
            pull["reviews"].append(
                item(
                    reviewer,
                    PR + "#pullrequestreview-2",
                    signature,
                    state="APPROVED",
                    commit_id=HEAD,
                    submitted_at="2026-03-01T11:30:00Z",
                )
            )
        assert checked_action(lab) == ("refresh" if existing else "intake")
        lab.engine.tick()
    assert lab.active("Developer")["card"] == sources(lab)[CHILD]["id"]


def test_reordered_worker_block_does_not_retry_again(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    lab.tool("intake", issue=ISSUE)
    lab.engine.tick()
    for url in (PAST, CLIENT):
        lab.forge.open(url, label="legacy")
        lab.forge.issues[url].update(state="closed", state_reason="completed")
    lines = [f"Blocked by {url}" for url in (PAST, CLIENT)]
    reason = "\n".join(lines)
    lab.forge.issues[ISSUE]["body"] = reason
    lab.act("Developer", "blocked", reason=reason)
    assert apply(lab) == {ISSUE: "retry_worker"}
    lab.engine.tick()
    lab.act("Developer", "blocked", reason="\n".join(reversed(lines)))
    lab.boot()
    replay = Replay(lab)
    assert apply(lab, replay, preview=True) == apply(lab, replay) == {ISSUE: "inconsistent"}
    lab.engine.tick()
    assert not lab.pending
    with lab.store.transaction(read=True) as tx:
        assert len(tx.all("SELECT * FROM events WHERE kind='card.retry'")) == 1


@pytest.mark.parametrize(
    "retries,repeated",
    [
        pytest.param(("first", "second"), "first", id="alternating"),
        pytest.param(("first", "second"), "both", id="join-consumed"),
        pytest.param(("both",), "first", id="split-first"),
        pytest.param(("both",), "second", id="split-second"),
        pytest.param(("first", "both"), "second", id="join-with-new"),
    ],
)
def test_worker_retry_consumes_each_prerequisite_across_reboots(tmp_path, retries, repeated):
    lab = Lab(tmp_path)
    lab.forge.open()
    card = lab.tool("intake", issue=ISSUE)
    lab.engine.tick()
    original = lab.active("Developer")
    for url in (PAST, CLIENT):
        lab.forge.open(url, label="legacy")
        lab.forge.issues[url].update(state="closed", state_reason="completed")
    first, second = [f"Blocked by {url}" for url in (PAST, CLIENT)]
    reasons = dict(first=first, second=second, both=first + "\n" + second)
    lab.forge.issues[ISSUE]["body"] = reasons["both"]

    def scan(reason, expected):
        lab.act("Developer", "blocked", reason=reasons[reason])
        lab.boot()
        replay = Replay(lab)
        assert apply(lab, replay, preview=True) == apply(lab, replay) == {ISSUE: expected}
        lab.engine.tick()

    for reason in retries:
        scan(reason, "retry_worker")
        assert lab.active("Developer")["session"] == original["session"]

    scan(repeated, "inconsistent")
    assert not lab.pending
    assert sources(lab)[ISSUE]["phase"] == "blocked"
    with lab.store.transaction(read=True) as tx:
        assert len(tx.all("SELECT * FROM events WHERE kind='card.retry'")) == len(retries)

    if repeated == "both":
        lab.operator("card.restart", card=card)
        workspace.clean(lab.store)
        lab.engine.tick()
        assert lab.board()[card]["generation"] == 2
        scan("both", "retry_worker")
        assert lab.active("Developer")["session"] != original["session"]


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize(
    "location", ["parent_issue", "parent_pr", "parent_review", "parent_title", "child_issue", "child_body"]
)
def test_operator_stop_prevents_admission_dispatch_until_resolved(tmp_path, existing, location):
    from galere import decisions

    from .test_decisions import delivery_replay

    lab = Lab(tmp_path)
    if existing:
        parent, child = reviewed_stack(lab)
    else:
        parent, child = deliver(lab), None
        lab.forge.open(CHILD)
        lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    lab.forge.approve()
    lab.forge.open(CLIENT)
    unrelated = lab.tool("intake", issue=CLIENT)

    stop = "Hold all work. Do not start the dependent task until I give new instructions."
    issue, pull, dependent = lab.forge.issues[ISSUE], lab.forge.pulls[PR], lab.forge.issues[CHILD]
    if location == "parent_title":
        record, field, content = pull, "title", "[HOLD] " + stop
    elif location == "child_body":
        record, field = dependent, "body"
        content = dependent["body"] + "\n\nDo not start the dependent task until I give new instructions."
    else:
        record = {"parent_issue": issue, "parent_pr": pull, "parent_review": pull, "child_issue": dependent}[
            location
        ]
        note = {"created_at": "2026-03-01T13:00:00Z"}
        suffix, field = "#issuecomment-99", "comments_log"
        if location == "parent_review":
            suffix, field = "#pullrequestreview-99", "reviews"
            note = dict(state="COMMENTED", commit_id=HEAD, submitted_at="2026-03-01T13:00:00Z")
        content = [*record[field], item("operator", record["html_url"] + suffix, stop, **note)]
    original = record.get(field)
    record[field] = content

    def scan(expected, replay=None):
        replay = replay or delivery_replay(lab)
        observation = replay.scan()
        before, trace = lab.board(), list(lab.trace)
        preview = admission.reconcile(replay.manager, observation, preview=True)
        assert lab.board() == before
        actual = admission.reconcile(replay.manager, observation)
        assert actual == preview and lab.trace == trace
        assert actual[CHILD]["action"] == expected
        return decisions.preview(observation)[ISSUE]

    lab.boot()
    assert scan("inconsistent") == ("judgment" if location.startswith("parent") else "confirm")
    lab.boot()
    lab.engine.tick()
    assert lab.active("Developer")["card"] == unrelated
    if existing:
        assert lab.board()[child]["waiting"] == ([parent] if location.startswith("parent") else [CHILD])
    else:
        assert CHILD not in sources(lab)

    lab.act("Developer", "blocked", reason="Independent fixture finished")
    scan("inconsistent")
    lab.boot()
    lab.engine.tick()
    assert not lab.pending

    if location == "parent_pr":
        partial = delivery_replay(lab)
        partial.fail["demo/project/issues/2/comments", 1] = 503
        scan("retry", partial)
        lab.boot()
        lab.engine.tick()
        assert not lab.pending

    if original is None:
        del record[field]
    else:
        record[field] = original
    assert scan("refresh" if existing else "intake") == "confirm"
    lab.boot()
    lab.engine.tick()
    child = sources(lab)[CHILD]["id"]
    assert lab.active("Developer")["card"] == child
    scan("wait")
    lab.engine.tick()
    with lab.store.transaction(read=True) as tx:
        assert len(tx.all("SELECT 1 FROM events WHERE card=? AND kind='run.reserved'", child)) == 1


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize(
    "location,merge",
    [
        ("tracked_issue", True),
        ("tracked_pr", True),
        ("external_issue", True),
        ("external_pr", True),
        ("tracked_pr", False),
        ("external_issue", False),
        ("external_pr", False),
        ("tracked_added_pr", False),
        ("tracked_original_pr", False),
        ("external_markdown_pr", False),
    ],
)
def test_completed_prerequisite_work_stop_holds_across_reboots(tmp_path, existing, location, merge):
    lab = Lab(tmp_path, resources=RESOURCES)
    if location.startswith("tracked"):
        prerequisite = deliver(lab)
        land(lab, prerequisite)
        lab.tool("close", card=prerequisite)
        url, pr = ISSUE, PR
        if location in {"tracked_added_pr", "tracked_original_pr"}:
            lab.forge.pulls[OTHER] = item("external", OTHER, f"Refs {url}", state="open", merged=False)
            if location == "tracked_added_pr":
                pr = OTHER
                lab.forge.issues[url]["body"] = f"Deliveries: {PR}, {OTHER}"
            else:
                lab.forge.issues[url]["body"] = f"Deliveries: {OTHER}"
    else:
        external(lab)
        for pull in lab.forge.pulls.values():
            pull.update(state="closed", merged=True)
        prerequisite = url = PAST
        pr = OTHER
        if location == "external_markdown_pr":
            lab.forge.issues[url]["body"] = f"Deliveries: [{DELIVERY}]({pr})"
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {url}" + (". Wait for merge." if merge else "")
    if existing:
        assert checked_action(lab) == "intake"
        assert sources(lab)[CHILD]["eligible"]

    record = lab.forge.issues[url] if location.endswith("issue") else lab.forge.pulls[pr]
    comments = record.setdefault("comments_log", [])
    comments.append(
        item(
            "operator",
            record["html_url"] + "#issuecomment-99",
            "Hold all work. Do not start the dependent task until I give new instructions.",
        )
    )
    stopped = Replay(lab)
    assert checked_action(lab, stopped) == "inconsistent"
    if location == "external_markdown_pr":
        displayed = DELIVERY.removeprefix("https://github.com/").replace("/pull/", "/issues/")
        assert stopped.reads[displayed + "/comments", 1] == 0
    if child := sources(lab).get(CHILD):
        assert child["waiting"] == [prerequisite]
    lab.boot()
    lab.engine.tick()
    assert not lab.pending

    # A failed discussion read leaves the same work idle even after a reboot.
    partial = Replay(lab)
    comments_path = record["html_url"].removeprefix("https://github.com/").replace("/pull/", "/issues/")
    partial.fail[comments_path + "/comments", 1] = 503
    assert checked_action(lab, partial) == "retry"
    lab.boot()
    lab.engine.tick()
    assert not lab.pending
    assert checked_action(lab) == "inconsistent"

    comments.clear()
    if location.startswith("external") and location.endswith("pr") and not merge:
        # The explicit list identifies discussions, without changing the release rule.
        record.update(state="open", merged=False)
    assert checked_action(lab) in {"refresh", "intake"}
    lab.boot()
    lab.engine.tick()
    child = sources(lab)[CHILD]["id"]
    assert lab.active("Developer")["card"] == child
    assert checked_action(lab) == "wait"
    with lab.store.transaction(read=True) as tx:
        assert len(tx.all("SELECT 1 FROM events WHERE card=? AND kind='run.reserved'", child)) == 1


@pytest.mark.parametrize("on_parent", [False, True])
def test_ordered_operator_work_stop_is_visible(tmp_path, on_parent):
    lab = Lab(tmp_path)
    deliver(lab)
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    source = ISSUE if on_parent else CHILD
    lab.forge.issues[source]["comments_log"].append(
        item(
            "operator",
            source + "#issuecomment-99",
            "1. Hold all work. Do not start the dependent task until I give new instructions.",
        )
    )
    assert checked_action(lab) == "inconsistent"
    lab.boot()
    lab.engine.tick()
    assert not lab.pending


@pytest.mark.parametrize(
    "title",
    ["Stop worker processes on gateway shutdown", "Pause tasks when the shared runner loses its connection"],
)
def test_work_control_implementation_titles_remain_eligible(tmp_path, title):
    lab = Lab(tmp_path)
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD].update(
        title=title, body="Implement this scheduler behavior and add a regression."
    )
    assert checked_action(lab) == "intake"
    lab.engine.tick()
    assert lab.active("Developer")["card"] == sources(lab)[CHILD]["id"]


@pytest.mark.parametrize(
    "author,body",
    [
        ("contributor", "Hold all work."),
        ("operator", "> Hold all work."),
        ("operator", "```text\nHold all work.\n```"),
        ("operator", "<!-- template -->\n\n```text\nHold all work.\n```"),
        ("operator", "For context, <code>Hold all work.</code>."),
        ("operator", "<span hidden>Hold all work.</span>"),
        ("operator", "Example <span hidden><span>Hold all work.</span><br>Do not start work.</span>."),
        ("operator", "See <kbd>Esc</kbd>."),
    ],
)
def test_reviewed_stack_needs_no_operator_approval_or_stop_in_examples(tmp_path, author, body):
    lab = Lab(tmp_path)
    parent = deliver(lab)
    lab.forge.issues[ISSUE]["comments_log"].append(item(author, ISSUE + "#issuecomment-1", body))
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    assert checked_action(lab) == "intake"
    lab.boot()
    lab.engine.tick()
    assert sources(lab)[CHILD]["dependencies"] == [parent]
    assert lab.active("Developer")["card"] == sources(lab)[CHILD]["id"]


def test_external_after_review_ignores_incidental_delivery_links(tmp_path):
    lab = Lab(tmp_path, resources=RESOURCES)
    external(lab)
    lab.forge.issues[PAST]["body"] = f"For context, see {OTHER}."
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {PAST}"
    replay = Replay(lab)
    path = "demo/consumer/issues/42/comments"
    replay.fail[path, 1] = 503
    assert checked_action(lab, replay) == "intake"
    assert replay.reads[path, 1] == 0
    lab.boot()
    lab.engine.tick()
    assert lab.active("Developer")["card"] == sources(lab)[CHILD]["id"]


@pytest.mark.parametrize(
    "body",
    [
        "Hold all work.<br>Do not start the dependent task until I give new instructions.",
        "Hold all work. See <kbd>Esc</kbd>.",
        "Updated instructions<br />Hold <strong>all</strong> work.",
        "Hold all work. See <span hidden>this example</span>.",
        "Hold <span>all work</span>.",
        "<span>Hold all work.</span>",
    ],
)
def test_visible_work_stop_survives_inline_html(tmp_path, body):
    lab = Lab(tmp_path)
    deliver(lab)
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    lab.forge.issues[CHILD]["comments_log"].append(item("operator", CHILD + "#issuecomment-99", body))
    assert checked_action(lab) == "inconsistent"
    lab.boot()
    lab.engine.tick()
    assert not lab.pending
