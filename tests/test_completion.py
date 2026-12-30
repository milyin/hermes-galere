"""Replay accepted deliveries through the scheduler, paginated reads and real issue PATCH."""

import json
from unittest.mock import patch

import httpx
import pytest

from galere import completion
from galere.github import GitHubResponseError, Unavailable

from . import test_planning, test_reports
from .fake import HEAD, ISSUE, PR, Lab, item
from .test_cards import change
from .test_intake import RESOURCES, Replay
from .test_manager import OTHER, PAST, agreement, deliver, deliver_pair, land, self_authored


class Landing(Replay):
    def __init__(self, lab):
        self.writes = []
        self.after_write = None
        self.lose_response = True
        super().__init__(lab)
        for url, pull in lab.forge.pulls.items():
            head = pull.get("head", {})
            if head.get("pushed_at") and (not pull["merged"] or head.get("repo")):
                repo = url.removeprefix("https://github.com/").split("/pull/")[0]
                head.setdefault("repo", dict(full_name=repo))
                head.setdefault("ref", "topic")
                self.routes[repo + "/activity"] = [
                    dict(ref="refs/heads/" + head["ref"], after=head["sha"], timestamp=head["pushed_at"])
                ]

    def request(self, req):
        if req.method == "PATCH":
            source = "https://github.com/" + req.url.path.removeprefix("/repos/")
            assert req.headers["authorization"] == "Bearer fixture-demo/project"
            assert json.loads(req.content) == {"state": "closed"}
            self.writes.append(source)
            issue = self.lab.forge.issues[source]
            issue.update(state="closed", state_reason="completed")
            if self.after_write:
                callback, self.after_write = self.after_write, None
                callback()
                if self.lose_response:
                    raise httpx.ReadTimeout("Lost acknowledgement")
            return httpx.Response(200, json=issue)
        return super().request(req)

    def check(self, **kw):
        return completion.reconcile(self.manager, **kw)


def events(lab, card, kind):
    with lab.store.transaction(read=True) as tx:
        return tx.all("SELECT details FROM events WHERE card=? AND kind=?", card, kind)


def test_partial_then_advanced_release_once_after_restart(tmp_path):
    lab = Lab(tmp_path, resources=RESOURCES)
    lab.forge.targets["demo/consumer"] = HEAD
    card, _ = deliver_pair(lab)
    lab.forge.pulls[OTHER]["base"]["ref"] = "release/v2"
    run = agreement(lab, card)
    child = lab.create(dependencies=[card], require_closed=[card])
    lab.forge.merge(run)
    replay = Landing(lab)
    lab.engine.github = replay.manager.gh
    lab.act("Merge queue")
    assert lab.board()[card]["phase"] == "verify" and lab.board()[child]["waiting"] == [card]
    assert replay.reads.total() == 13 and not replay.writes
    before = events(lab, card, "pipeline.transition")
    requests = [r for r in lab.trace if r["operation"] in {"worker.request", "staff.request"}]
    assert replay.check() == replay.check() == {ISSUE: "wait"}
    assert events(lab, card, "pipeline.transition") == before and not lab.pending
    lab.forge.merge(run, OTHER, "b" * 40)
    lab.boot()
    replay = Landing(lab)
    tip = "3" * 40
    replay.routes["demo/consumer/branches/release/v2"]["commit"]["sha"] = tip
    path = f"demo/consumer/compare/{HEAD}...{tip}"
    replay.routes[path] = dict(status="ahead")
    replay.fail[path, 1] = 503
    assert replay.check() == {ISSUE: "retry"} and not replay.writes
    replay.fail.clear()
    scan = replay.scan()
    assert replay.check(scan=scan, apply=False) == {ISSUE: "close"}
    assert not replay.writes and lab.board()[child]["waiting"] == [card]
    assert replay.check(scan=scan) == {ISSUE: "closed"}
    assert replay.check() == replay.check(scan=scan) == {}
    assert lab.board()[child]["eligible"] and lab.board()[card]["closed"]
    assert len(events(lab, card, "card.close")) == 1
    assert len(events(lab, card, "pipeline.transition")) == len(before) + 1
    assert replay.writes == [ISSUE]
    assert [r for r in lab.trace if r["operation"] in {"worker.request", "staff.request"}] == requests
    lab.engine.dispatch()
    lab.engine.dispatch()
    assert len(events(lab, child, "run.reserved")) == 1


def test_queue_success_checks_one_card_with_manager_access(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    run = agreement(lab, card)
    lab.forge.merge(run)
    lab.forge.open(PAST)
    replay = Landing(lab)
    lab.engine.github = None
    lab.engine.apps.client = replay.manager.gh.client
    with patch.object(lab.engine.apps, "grants", return_value=replay.manager.gh.grants) as grants:
        lab.act("Merge queue")
    assert grants.call_count == 1 and grants.call_args.args[1] == "GitHubManager"
    assert lab.board()[card]["closed"] and not lab.pending
    assert replay.reads.total() == 12 and replay.writes == [ISSUE]
    assert not any(r["operation"] == "staff.request" for r in lab.trace)
    assert len(events(lab, card, "card.close")) == 1


@pytest.mark.parametrize(
    "problem",
    [
        "head",
        "new_approval",
        "withdrawn",
        "hold",
        "inline",
        "unsigned",
        "review",
        "wrong_issue",
        "wrong_branch",
        "removed",
        "replacement",
        "reopened",
        "not_planned",
    ],
)
def test_contradictions_never_close(tmp_path, problem):
    lab = Lab(tmp_path)
    card = deliver(lab)
    land(lab, card)
    replay = Landing(lab)
    pull = lab.forge.pulls[PR]
    issue = lab.forge.issues[ISSUE]
    if problem == "head":
        pull["head"]["sha"] = "8" * 40
    elif problem == "new_approval":
        lab.forge.approve()
    elif problem == "withdrawn":
        pull["reviews"][0]["state"] = "DISMISSED"
    elif problem == "hold":
        issue["comments_log"].append(item("operator", ISSUE + "#issuecomment-6", "Stop"))
    elif problem == "inline":
        replay.routes["demo/project/pulls/2/comments"].append(item("operator", PR + "#discussion_r6", "Hold"))
    elif problem == "unsigned":
        pull["body"] = ISSUE
    elif problem == "review":
        pull["comments_log"].clear()
    elif problem == "wrong_issue":
        pull["body"] = pull["body"].replace(ISSUE, PAST)
    elif problem == "wrong_branch":
        pull["base"]["ref"] = "stack"
    elif problem == "removed":
        # A mismatched stored delivery set must never reduce the checks to zero.
        with lab.store.transaction() as tx:
            tx.execute("UPDATE cards SET links=json_remove(links, '$.delivery') WHERE id=?", card)
    elif problem == "replacement":
        pull["merge_commit_sha"] = "7" * 40
        replay.routes[f"demo/project/compare/{'7' * 40}...{HEAD}"] = dict(status="diverged")
    elif problem == "reopened":
        issue.update(state_reason="reopened")
    elif problem == "not_planned":
        issue.update(state="closed", state_reason="not_planned")
    assert replay.check() == {ISSUE: "inconsistent"}
    assert not replay.writes and not lab.board()[card]["closed"]


def test_unmerged_stack_waits_for_the_final_target(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    pull = lab.forge.pulls[PR]
    pull["base"]["ref"] = "stack"
    run = agreement(lab, card)
    lab.act("Merge queue")
    replay = Landing(lab)
    assert replay.check() == {ISSUE: "wait"}
    lab.forge.merge(run)
    assert replay.check() == {ISSUE: "inconsistent"} and not replay.writes
    pull["base"]["ref"] = "main"
    assert replay.check() == {ISSUE: "closed"}


@pytest.mark.parametrize("action", ["pause", "restart", "settings", "park", "dependencies"])
def test_stale_scan_never_finishes_a_changed_card(tmp_path, action):
    lab = Lab(tmp_path)
    card = deliver(lab)
    land(lab, card)
    replay = Landing(lab)
    scan = replay.scan()
    if action == "pause":
        lab.service.projects.pause(lab.project, True)
        lab.service.projects.pause(lab.project, False)
    elif action == "settings":
        lab.service.projects.verify = None
        change(lab, lambda cfg: cfg["resources"][0].update(branch="new"))
    elif action == "dependencies":
        lab.tool("dependencies", card=card, dependencies=[lab.create()])
    else:
        lab.operator("card." + action, card=card)
    replay.check(scan=scan)
    assert not replay.writes and not lab.board()[card]["closed"]


@pytest.mark.parametrize("reopen", [False, True])
def test_lost_acknowledgement_then_unavailable_read_and_reboot(tmp_path, reopen):
    lab = Lab(tmp_path)
    card = deliver(lab)
    land(lab, card)
    replay = Landing(lab)
    replay.after_write = lambda: replay.fail.update({("demo/project/issues/1", 1): 503})
    assert replay.check() == {ISSUE: "retry"}
    assert replay.writes == [ISSUE] and not lab.board()[card]["closed"]
    lab.boot()
    later = Landing(lab)
    if reopen:
        lab.forge.issues[ISSUE].update(state="open", state_reason=None)
        assert later.check() == {ISSUE: "inconsistent"} and not lab.board()[card]["closed"]
    else:
        assert later.manager.reconcile() == {ISSUE: "closed"}
        assert lab.board()[card]["closed"] and len(events(lab, card, "card.close")) == 1
    later.check()
    assert not later.writes


@pytest.mark.parametrize("closed", [True, False])
def test_accepted_objective_keeps_the_review_and_route(tmp_path, closed):
    lab, card, _, _ = test_planning.candidate(tmp_path)
    if closed:
        lab.act(
            "Reviewer", "accept", links=dict(task=ISSUE, plan=test_planning.PLAN, report=test_planning.REVIEW)
        )
        test_planning.completed_umbrella(lab)
        lab.tool("confirm", card=card)
    else:
        test_planning.approve(lab, card)
        lab.tool("confirm", card=card, comment=test_planning.DECISION)
    replay = Landing(lab)
    assert replay.check() == {ISSUE: "closed"}
    assert lab.board()[card]["closed"] and replay.writes == ([] if closed else [ISSUE])


def test_approved_report_stays_with_architect(tmp_path):
    lab = Lab(tmp_path)
    card = test_reports.start(lab)
    test_reports.propose(lab)
    test_reports.approve(lab, card)
    replay = Landing(lab)
    assert replay.check() == {} and not replay.writes
    assert lab.active("Architect")["card"] == card


def test_budget_exhaustion_defers_to_the_next_scan(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    run = agreement(lab, card)
    lab.forge.merge(run)
    replay = Landing(lab)
    notes = replay.routes["demo/project/pulls/2/comments"]
    notes.extend(item("peer", PR + f"#discussion_r{i}") for i in range(3000))
    lab.engine.github = replay.manager.gh
    lab.act("Merge queue")
    assert replay.reads.total() == 32 and not replay.writes
    assert lab.board()[card]["phase"] == "verify"
    assert replay.check() == {ISSUE: "closed"} and replay.writes == [ISSUE]


@pytest.mark.parametrize("event", ["withdraw", "reopen", "requirement", "receipt"])
def test_verify_again_after_preview(tmp_path, event):
    lab = Lab(tmp_path)
    card = deliver(lab)
    run = agreement(lab, card)
    lab.forge.merge(run)
    lab.act("Merge queue")
    lab.forge.open(PAST)
    lab.forge.issues[PAST].update(state="closed", state_reason="completed")
    lab.tool("dependencies", card=card, dependencies=[PAST])
    replay = Landing(lab)
    scan = replay.scan()
    assert replay.check(scan=scan, apply=False) == {ISSUE: "close"}
    if event == "withdraw":
        lab.forge.pulls[PR]["reviews"][0]["state"] = "DISMISSED"
    elif event == "reopen":
        lab.forge.issues[ISSUE].update(state_reason="reopened")
    elif event == "requirement":
        lab.forge.issues[PAST].update(state="open")
    else:
        with lab.store.transaction() as tx:
            tx.event("merge.landed", lab.project, card=card, run=run["id"], url=PR, commit="9" * 40)
    expected = "wait" if event == "requirement" else "inconsistent"
    assert replay.check(scan=scan) == {ISSUE: expected}
    assert not replay.writes and not lab.board()[card]["closed"]


@pytest.mark.parametrize("event", ["pause", "target", "restart"])
def test_last_read_guards_before_patch(tmp_path, event):
    lab = Lab(tmp_path)
    card = deliver(lab)
    land(lab, card)
    replay = Landing(lab)
    gh = replay.manager.gh
    target = gh.target

    def final_read(repo):
        if event == "pause":
            lab.service.projects.pause(lab.project, True)
            lab.service.projects.pause(lab.project, False)
        elif event == "target":
            return "4" * 40
        else:
            lab.operator("card.restart", card=card)
        return target(repo)

    with patch.object(gh, "target", final_read):
        assert replay.check() == {ISSUE: "retry" if event == "target" else "stale"}
    assert not replay.writes and not lab.board()[card]["closed"]


def test_recover_after_pause_between_patch_and_local_completion(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    land(lab, card)
    replay = Landing(lab)
    replay.after_write = lambda: lab.service.projects.pause(lab.project, True)
    assert replay.check() == {ISSUE: "stale"}
    assert replay.writes == [ISSUE] and not lab.board()[card]["closed"]
    lab.service.projects.pause(lab.project, False)
    assert replay.check() == {ISSUE: "closed"}
    assert replay.writes == [ISSUE] and len(events(lab, card, "card.close")) == 1


def test_active_discussion_and_hold_wait_for_release(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    land(lab, card)
    with lab.store.transaction(read=True) as tx:
        session = tx.one("SELECT session FROM runs WHERE card=? AND worker='Developer'", card)["session"]
    replay = Landing(lab)
    lab.operator("card.take", card=card)
    lab.operator("say", card=card, session=session, text="Discuss")
    lab.engine.dispatch()
    assert lab.active("Developer")["purpose"] == "dialogue"
    assert replay.check() == {ISSUE: "wait"}
    lab.act("Developer", raw="Discussion")
    assert replay.check() == {ISSUE: "wait"} and not replay.reads and not replay.writes
    lab.operator("card.release", card=card)
    assert replay.check() == {ISSUE: "closed"}


@pytest.mark.parametrize("event", ["unchanged", "dismiss", "hold", "requirement", "reopen"])
@pytest.mark.parametrize("preview", [False, True])
def test_each_close_uses_evidence_after_the_previous_write(tmp_path, event, preview):
    lab = Lab(tmp_path)
    first = deliver(lab)
    land(lab, first)
    source = "https://github.com/demo/project/issues/3"
    url = "https://github.com/demo/project/pull/4"
    lab.forge.open(source)
    second = lab.tool("intake", issue=source)
    lab.engine.dispatch()
    lab.forge.publish(lab.active("Developer"), url=url, issue=source)
    lab.act("Developer", links=dict(task=source, delivery=url))
    lab.forge.report(lab.active("Reviewer"), url=url)
    lab.act("Reviewer", "accept")
    lab.forge.approve(url=url)
    lab.tool("confirm", card=second)
    lab.engine.dispatch()
    lab.forge.merge(lab.active("Merge queue"), url)
    lab.act("Merge queue")
    child = lab.create(dependencies=[second], require_closed=[second])
    if event == "requirement":
        lab.forge.open(PAST)
        lab.forge.issues[PAST].update(state="closed", state_reason="completed")
        lab.tool("dependencies", card=second, dependencies=[PAST])
    if event == "reopen":
        lab.operator("card.park", card=first)
        prior = Landing(lab)
        prior.after_write = lambda: prior.fail.update({("demo/project/issues/3", 1): 503})
        assert prior.check()[source] == "retry" and prior.writes == [source]
        lab.boot()
        lab.operator("card.unpark", card=first)

    replay = Landing(lab)
    before = events(lab, second, "pipeline.transition")
    scan = replay.scan() if preview else None

    def change_second():
        if event == "dismiss":
            lab.forge.pulls[url]["reviews"][0]["state"] = "DISMISSED"
        elif event == "hold":
            replay.routes["demo/project/pulls/4/comments"].append(
                item("operator", url + "#discussion_r4", "Hold")
            )
        elif event == "requirement":
            lab.forge.issues[PAST].update(state="open")
        elif event == "reopen":
            lab.forge.issues[source].update(state="open", state_reason="reopened")

    replay.lose_response = False
    replay.after_write = change_second
    result = replay.check(scan=scan) if preview else replay.manager.reconcile()
    assert result[ISSUE] == "closed"
    if event == "unchanged":
        assert result[source] == "closed" and replay.writes == [ISSUE, source]
        assert lab.board()[child]["eligible"]
    else:
        assert result[source] == ("wait" if event == "requirement" else "inconsistent")
        assert replay.writes == [ISSUE]
        assert not lab.board()[second]["closed"] and lab.board()[child]["waiting"] == [second]
        assert events(lab, second, "pipeline.transition") == before
        assert not events(lab, second, "card.close")
        lab.engine.dispatch()
        assert not events(lab, child, "run.reserved")


@pytest.mark.parametrize("field", ["comments", "review_comments"])
def test_explicit_close_rejects_partial_pr_discussion(tmp_path, field):
    lab = Lab(tmp_path)
    card = deliver(lab)
    land(lab, card)
    replay = Landing(lab)
    lab.forge.pulls[PR].update(comments=1, review_comments=0)
    lab.forge.pulls[PR][field] += 1
    assert replay.check() == {ISSUE: "retry"}
    with pytest.raises(Unavailable):
        replay.manager.close({"card": card})
    assert not replay.writes and lab.board()[card]["phase"] == "verify"


@pytest.mark.parametrize("stage", ["before", "after", "lost", "recovery", "reopened", "changed"])
def test_last_source_read_before_completion(tmp_path, stage):
    lab = Lab(tmp_path)
    card = deliver(lab)
    land(lab, card)
    replay = Landing(lab)
    issue = lab.forge.issues[ISSUE]
    recovering = stage in {"recovery", "reopened", "changed"}
    if recovering:
        issue.update(state="closed", state_reason="completed")
    issue["comments"] = 0
    gh = replay.manager.gh
    target = gh.target

    def change_source(repo):
        if stage == "reopened":
            issue.update(state="open", state_reason="reopened")
        elif stage == "changed":
            issue["comments_log"].append(item("operator", ISSUE + "#issuecomment-6", "Hold"))
            issue["comments"] = 1
        elif stage in {"lost", "after"}:
            replay.lose_response = stage == "lost"
            replay.after_write = lambda: issue.update(comments=1)
        else:
            issue.update(comments=1)
        return target(repo)

    with patch.object(gh, "target", change_source):
        expected = "inconsistent" if stage in {"reopened", "changed"} else "retry"
        assert replay.check() == {ISSUE: expected}
    assert replay.writes == ([ISSUE] if stage in {"lost", "after"} else [])
    assert not lab.board()[card]["closed"]


@pytest.mark.parametrize("late", [False, True])
def test_operator_authored_pr_uses_observed_push_time(tmp_path, late):
    lab = Lab(tmp_path)
    card, pull, approval = self_authored(lab)
    lab.tool("confirm", card=card, comment=approval["html_url"])
    lab.engine.tick()
    lab.act("Merge queue")
    pull["head"].update(repo=dict(full_name="demo/project"), ref="topic")
    replay = Landing(lab)
    when = approval["created_at"] if late else pull["head"]["pushed_at"]
    replay.routes["demo/project/activity"] = [dict(ref="refs/heads/topic", after=HEAD, timestamp=when)]
    scan = replay.scan()
    expected = {ISSUE: "inconsistent" if late else "wait"}
    assert replay.check(scan=scan, apply=False) == replay.check(scan=scan) == replay.check() == expected
    assert not replay.writes and replay.reads["demo/project/activity", 1] == 2


@pytest.mark.parametrize(
    "event, expected", [("outage", "retry"), ("reopened", "wait"), ("not_planned", "inconsistent")]
)
def test_external_wait_preserves_scan_result(tmp_path, event, expected):
    lab = Lab(tmp_path)
    card = deliver(lab)
    land(lab, card)
    lab.forge.open(PAST)
    issue = lab.forge.issues[PAST]
    issue.update(state="closed", state_reason="completed")
    lab.tool("dependencies", card=card, dependencies=[PAST])
    replay = Landing(lab)
    if event == "outage":
        replay.fail["demo/project/issues/926", 1] = 503
    elif event == "reopened":
        issue.update(state="open")
    else:
        issue.update(state_reason="not_planned")
    scan = replay.scan()
    assert scan["cases"][ISSUE]["action"] == expected
    assert replay.manager.reconcile() == {ISSUE: expected}
    assert lab.board()[card]["waiting"] == [PAST]
    assert replay.check(scan=scan) == {ISSUE: expected}
    assert not replay.writes and not lab.board()[card]["closed"]


def landed_pair(lab, external):
    lab.forge.targets["demo/consumer"] = HEAD
    if external:
        card = deliver(lab)
        land(lab, card)
        lab.forge.open(PAST)
        lab.forge.issues[PAST].update(state="closed", state_reason="completed")
        lab.forge.pulls[OTHER] = item(
            "legacy", OTHER, PAST, merged=True, base={"ref": "release/v2"}, merge_commit_sha=HEAD
        )
        lab.tool(
            "dependencies",
            card=card,
            dependencies=[PAST],
            require_closed=[PAST],
            merge_evidence={PAST: [OTHER]},
        )
    else:
        card, _ = deliver_pair(lab)
        lab.forge.pulls[OTHER]["base"]["ref"] = "release/v2"
        run = agreement(lab, card)
        lab.forge.merge(run)
        lab.forge.merge(run, OTHER, "b" * 40)
        lab.act("Merge queue")
    return card


def assert_recovery(replay, card, child, before, explicit):
    manager = replay.manager
    lab = replay.lab
    if not explicit:
        assert manager.reconcile() == {ISSUE: "closed"}
    else:
        manager.close({"card": card})
    assert manager.reconcile() == {} and replay.writes == [ISSUE]
    assert len(events(lab, card, "pipeline.transition")) == len(before) + 1
    assert len(events(lab, card, "card.close")) == 1 and lab.board()[child]["eligible"]
    lab.engine.dispatch()
    lab.engine.dispatch()
    assert len(events(lab, child, "run.reserved")) == 1


@pytest.mark.parametrize("external", [False, True])
@pytest.mark.parametrize("explicit", [False, True])
@pytest.mark.parametrize("history", ["ahead", "diverged"])
def test_branch_moves_during_verification(tmp_path, external, explicit, history):
    lab = Lab(tmp_path, resources=RESOURCES)
    card = landed_pair(lab, external)
    child = lab.create(dependencies=[card], require_closed=[card])
    replay = Landing(lab)
    manager = replay.manager
    before = events(lab, card, "pipeline.transition")
    approval = lab.board()[card]["acceptance"]
    repo, branch = ("demo/consumer", "release/v2") if external else ("demo/project", "main")
    trigger = ("demo/project", "issues/1") if external else ("demo/consumer", "pulls/42")
    tip = replay.routes[f"{repo}/branches/{branch}"]["commit"]
    api = manager.gh.api

    def replace(name, path, *args, **kwargs):
        if (name, path) == trigger:
            tip["sha"] = "3" * 40
        return api(name, path, *args, **kwargs)

    with patch.object(manager.gh, "api", replace):
        if explicit:
            with pytest.raises(Unavailable):
                manager.close({"card": card})
        else:
            assert manager.reconcile() == {ISSUE: "retry"}
    assert tip["sha"] != HEAD
    replay.routes[f"{repo}/compare/{HEAD}...{tip['sha']}"] = dict(status=history)
    if history == "diverged":
        assert manager.reconcile() == {ISSUE: "inconsistent"}
    assert not replay.writes and lab.board()[card]["acceptance"] == approval
    assert events(lab, card, "pipeline.transition") == before
    assert not events(lab, card, "card.close") and lab.board()[child]["waiting"] == [card]
    lab.engine.dispatch()
    assert not events(lab, child, "run.reserved")
    if history == "ahead":
        assert_recovery(replay, card, child, before, explicit)


@pytest.mark.parametrize("external", [False, True])
@pytest.mark.parametrize("status", [404, 503])
def test_unavailable_merge_comparison_recovers_once(tmp_path, external, status):
    lab = Lab(tmp_path, resources=RESOURCES)
    card = landed_pair(lab, external)
    child = lab.create(dependencies=[card], require_closed=[card])
    replay = Landing(lab)
    manager = replay.manager
    before = events(lab, card, "pipeline.transition")
    approval = lab.board()[card]["acceptance"]
    tip = "4" * 40
    replay.routes["demo/consumer/branches/release/v2"]["commit"]["sha"] = tip
    path = f"demo/consumer/compare/{HEAD}...{tip}"
    replay.fail[path, 1] = status
    assert replay.scan()["cases"][ISSUE]["action"] == "retry"
    assert manager.reconcile() == {ISSUE: "retry"}
    with pytest.raises(Unavailable if external or status == 404 else GitHubResponseError):
        manager.close({"card": card})
    assert lab.board()[card]["phase"] == "verify" and lab.board()[card]["acceptance"] == approval
    assert not replay.writes and lab.board()[child]["waiting"] == [card]
    assert events(lab, card, "pipeline.transition") == before
    replay.fail.clear()
    replay.routes[path] = dict(status="ahead")
    assert_recovery(replay, card, child, before, explicit=not external)


@pytest.mark.parametrize(
    "event,key,fact",
    [
        ("prerequisite", "github_verify", "GitHub could not confirm a prerequisite."),
        ("target", "github_merge_history", "A target changed during verification."),
        ("discussion", "github_discussion", "The task changed during closure."),
        ("reopen", "github_reopen", "A close was already requested and the issue is open."),
        ("history", "github_history", "GitHub could not confirm the target history."),
    ],
)
def test_reserved_closure_guidance(tmp_path, monkeypatch, event, key, fact):
    from galere import channel

    from .test_forum import registered_error

    lab = Lab(
        tmp_path, resources=RESOURCES, schedules={"intake": dict(agent="GitHubManager", cron="* * * * *")}
    )
    card = landed_pair(lab, external=event == "prerequisite")
    # Exercise explicit close independently of the pre-turn automatic scan.
    monkeypatch.setattr(lab, "reconcile_sources", lambda: None)
    lab.service.github = None

    def policy(version):
        change(lab, lambda cfg: cfg["prompt_templates"].update({key: version}))

    policy("Saved")
    for minute, wording in enumerate(("Saved", "Next"), 1):
        lab.t = minute * 60
        lab.engine.tick()
        run = lab.active("GitHubManager")
        if minute == 1:
            policy("Next")
        monkeypatch.setenv("GALERE_STAFF_RUN", run["id"])
        error = registered_error(lab, lab.profile)
        replay = Landing(lab)
        gh = replay.manager.gh
        if event == "prerequisite":
            replay.fail["demo/consumer/pulls/42", 1] = 503
        elif event == "history":
            tip = "3" * 40
            replay.routes["demo/project/branches/main"]["commit"]["sha"] = tip
            replay.routes[f"demo/project/compare/{HEAD}...{tip}"] = [] if minute == 1 else {}
        elif event == "target":
            original = gh.target

            def target(repo):
                if replay.reads["demo/project/branches/main", 1] and repo["name"] == "demo/project":
                    return "3" * 40
                return original(repo)

            gh.target = target
        else:
            close = gh.close

            def before_close(url, **kwargs):
                if event == "discussion":
                    replay.routes["demo/project/issues/1"] = dict(lab.forge.issues[ISSUE], title="Changed")
                else:
                    with lab.store.transaction() as tx:
                        tx.set_option("close-request-" + card, tx.card(card)["generation"])
                return close(url, **kwargs)

            gh.close = before_close
        with channel.serve(lab.store, run, replay.manager):
            assert error("close", card=card) == f"{fact} {wording}"
        assert not replay.writes and lab.board()[card]["phase"] == "verify"
        if event == "reopen":
            with lab.store.transaction() as tx:
                tx.set_option("close-request-" + card, None)
        lab.act("GitHubManager")


@pytest.mark.parametrize("automatic", [True, False])
@pytest.mark.parametrize("explicit", [True, False])
@pytest.mark.parametrize(
    "source, field", [(ISSUE, "title"), (ISSUE, "body"), (OTHER, "title"), (OTHER, "body"), (None, None)]
)
def test_approved_scope_through_landing(tmp_path, automatic, explicit, source, field):
    from galere.github import InvalidAgreement

    from .test_decisions import delivery_replay, route

    lab = Lab(
        tmp_path,
        resources=[dict(type="github_repository", name=name) for name in ("demo/project", "demo/consumer")],
    )
    card, _ = deliver_pair(lab)
    lab.forge.approve()
    replay = delivery_replay(lab)
    if automatic:
        assert route(replay) == "confirm"
    else:
        replay.manager.confirm(dict(card=card))
    lab.engine.tick()
    run = lab.active("Merge queue")
    lab.forge.merge(run)
    lab.forge.merge(run, OTHER, "b" * 40)
    lab.act("Merge queue")
    child = lab.create(dependencies=[card], require_closed=[card])
    before = events(lab, card, "pipeline.transition")
    if source:
        record = lab.forge.issues[ISSUE] if source == ISSUE else lab.forge.pulls[source]
        record[field] = "Keep open. Do not start the dependent yet. " + record[field]
    lab.boot()
    landing = Landing(lab)
    landing.routes.update({k: v for k, v in replay.routes.items() if k.endswith("/activity")})
    if not source:
        assert landing.check(apply=False) == {ISSUE: "close"}
        assert_recovery(landing, card, child, before, explicit)
        return
    assert landing.check(apply=False) == {ISSUE: "inconsistent"}
    if explicit:
        with pytest.raises(InvalidAgreement):
            landing.manager.close(dict(card=card))
    else:
        assert landing.manager.reconcile() == {ISSUE: "inconsistent"}
    lab.engine.dispatch()
    lab.engine.dispatch()
    assert not landing.writes and not events(lab, card, "card.close")
    assert not events(lab, child, "run.reserved") and not lab.board()[card]["closed"]


@pytest.mark.parametrize("source", [ISSUE, PR])
def test_changed_scope_after_lost_close_reply_holds_child(tmp_path, source):
    lab = Lab(tmp_path)
    card = deliver(lab)
    land(lab, card)
    child = lab.create(dependencies=[card], require_closed=[card])
    replay = Landing(lab)
    replay.after_write = lambda: replay.fail.update({("demo/project/issues/1", 1): 503})
    assert replay.check() == {ISSUE: "retry"} and replay.writes == [ISSUE]
    record = lab.forge.issues[ISSUE] if source == ISSUE else lab.forge.pulls[PR]
    record["title"] += " Keep open."
    lab.boot()
    later = Landing(lab)
    assert later.manager.reconcile() == {ISSUE: "inconsistent"}
    lab.engine.dispatch()
    assert not later.writes and not events(lab, card, "card.close")
    assert not events(lab, child, "run.reserved")
