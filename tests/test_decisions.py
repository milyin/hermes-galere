"""From simulated GitHub observations through actual review, confirmation and queue checks."""

import pytest

from galere import decisions, views
from galere.github import InvalidAgreement, digest

from . import test_planning, test_reports
from .fake import HEAD, ISSUE, PR, Lab, item
from .queue_fixture import REPO, Repo
from .test_approval_conflicts import review
from .test_intake import Replay
from .test_manager import deliver, intake, operator_comment
from .test_steps import transitions


def suggestion(lab, card, target=ISSUE):
    with lab.store.transaction(read=True) as tx:
        return views.card_views(tx, lab.project)[card]["approval_replies"][target]


def route(replay):
    return decisions.apply(replay.manager, replay.scan(), ISSUE)


def test_confirm_exact_receipts_once_without_model_or_publication(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    replay = Replay(lab)
    assert route(replay) == "wait"
    lab.forge.approve(actor="OPERATOR")
    before = list(lab.trace)
    scan = replay.scan()
    assert decisions.preview(scan) == {ISSUE: "confirm"}
    assert decisions.apply(replay.manager, scan, ISSUE) == "confirm"
    row = lab.board()[card]
    assert row["node"] == "merge"
    proof = row["acceptance"]
    observation = scan["cases"][ISSUE]
    assert proof["operator_activity"] == observation["issue"]["operator_activity"]
    record = proof["pulls"][PR]
    pull = lab.forge.pulls[PR]
    assert record["head"] == HEAD and record["target"] == "main"
    assert record["review"] == pull["comments_log"][0]["html_url"]
    assert record["review_digest"] == digest(pull["comments_log"][0])
    assert record["approval"] == pull["reviews"][0]["html_url"]
    assert record["operator_activity"] == observation["pulls"][PR]["operator_activity"]
    lab.boot()
    replay = Replay(lab)
    assert decisions.apply(replay.manager, scan, ISSUE) == "retry"
    assert route(replay) == "skip"
    assert lab.trace == before
    assert [r for _, r in transitions(lab, card)].count("approve") == 1
    replay.manager.preflight(lab.board()[card])


@pytest.mark.parametrize("change", ["issue", "inline", "review", "dismiss", "push", "reviewer", "edit"])
def test_withdrawal_before_action_and_again_at_queue_preflight(tmp_path, change):
    lab = Lab(tmp_path)
    card = deliver(lab)
    lab.forge.approve()
    pull = lab.forge.pulls[PR]
    pull["head"].update(ref="topic", repo={"full_name": REPO})
    pull["reviews"][0]["submitted_at"] = "2026-03-01T10:00:00Z"
    replay = Replay(lab)
    push = dict(ref="refs/heads/topic", after=HEAD, timestamp="2026-03-01T09:00:00Z")
    replay.routes[REPO + "/activity"] = [push]
    scan = replay.scan()
    note = item("operator", ISSUE + "#issuecomment-42", "Hold until tomorrow")
    if change in {"issue", "inline", "review"}:
        stream = {"issue": "issues/1/comments", "inline": "pulls/2/comments", "review": "pulls/2/reviews"}[
            change
        ]
        notes = replay.routes[REPO + "/" + stream]
        if change == "inline":
            note.update(html_url=PR + "#discussion_r42", pull_request_review_id=1)
        if change == "review":
            note.update(html_url=PR + "#pullrequestreview-2", state="COMMENTED")

        def withdraw():
            notes.append(note)

        restore = notes.pop
    else:
        obj, key, value = {
            "dismiss": (pull["reviews"][0], "state", "DISMISSED"),
            "edit": (pull["reviews"][0], "body", "Only after release"),
            "push": (push, "timestamp", "2026-03-01T11:00:00Z"),
            "reviewer": (pull["comments_log"][0], "body", "Withdrawn"),
        }[change]
        old = obj[key]

        def withdraw():
            obj[key] = value

        def restore():
            obj[key] = old

    withdraw()
    assert decisions.apply(replay.manager, scan, ISSUE) in {"judgment", "retry"}
    assert route(replay) in {"judgment", "wait"}
    assert not lab.board()[card]["acceptance"]
    restore()
    assert route(replay) == "confirm"
    lab.boot()
    withdraw()
    with pytest.raises(InvalidAgreement):
        replay.manager.preflight(lab.board()[card])


def test_formal_change_request_revises_once_and_competing_requests_need_judgment(tmp_path):
    lab = Lab(tmp_path)
    second = PR + "1"
    card = deliver(lab, (PR, second))
    for url in (PR, second):
        lab.forge.approve(url=url)
        lab.forge.pulls[url]["reviews"][0].update(state="CHANGES_REQUESTED", body="Fix the regression")
    replay = Replay(lab)
    assert route(replay) == "judgment"
    lab.forge.pulls[second]["reviews"].clear()
    before = list(lab.trace)
    assert route(replay) == "feedback"
    lab.boot()
    assert route(Replay(lab)) == "skip"
    row = lab.board()[card]
    assert row["node"] == "develop" and row["links"]["feedback"] == PR + "#pullrequestreview-1"
    assert lab.trace == before
    assert [r for _, r in transitions(lab, card)].count("revise") == 1


def test_all_heads_scope_signatures_and_delegated_operator(tmp_path):
    lab = Lab(tmp_path)
    second = PR + "1"
    card = deliver(lab, (PR, second))
    lab.forge.approve()
    lab.forge.approve(actor="colleague", url=second)
    pull = lab.forge.pulls[second]
    review = pull["reviews"][0]
    review["on_behalf_of"] = ["operator"]
    replay = Replay(lab)
    assert route(replay) == "wait"
    review["user"]["login"] = "Operator"
    for obj, key, bad in (
        (lab.forge.issues[ISSUE], "body", "A different task"),
        (pull["head"], "sha", "a" * 40),
        (review, "commit_id", "b" * 40),
        (pull["base"], "ref", "other"),
        (pull, "body", ISSUE),
        (pull, "body", ISSUE + "1"),
        (pull["user"], "login", "other"),
        (review, "body", "If CI passes"),
        (review, "html_url", PR + "#pullrequestreview-1"),
    ):
        old = obj[key]
        obj[key] = bad
        assert route(replay) == "judgment"
        assert not lab.board()[card]["acceptance"]
        obj[key] = old
    assert route(replay) == "confirm"
    assert set(lab.board()[card]["acceptance"]["pulls"]) == {PR, second}


def test_only_new_exact_self_approval_on_the_reviewed_pr(tmp_path):
    lab = Lab(tmp_path)
    card = intake(lab)
    lab.forge.publish(lab.active("Developer"))
    pull = lab.forge.pulls[PR]
    note = operator_comment(pull, PR)
    pull["comments_log"][0]["html_url"] = PR + "#issuecomment-1"
    pull["comments_log"].remove(note)
    pull["head"].update(ref="topic", repo={"full_name": REPO})
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    lab.forge.report(lab.active("Reviewer"))
    lab.act("Reviewer", "accept")
    text = suggestion(lab, card, PR)
    assert HEAD in text
    replay = Replay(lab)
    replay.routes[REPO + "/activity"] = [
        dict(ref="refs/heads/topic", after=HEAD, timestamp=pull["head"]["pushed_at"])
    ]
    assert route(replay) == "wait"
    note.update(html_url=PR + "#issuecomment-4")
    pull["comments_log"].append(note)
    for body in ("Approved", "> " + text, "    " + text, text + " if green", text.replace(HEAD, "a" * 40)):
        note["body"] = body
        assert route(replay) == "judgment"
    note.update(body=text, updated_at="2026-03-01T11:00:00Z")
    assert route(replay) == "judgment"
    del note["updated_at"]
    assert route(replay) == "confirm"
    assert lab.board()[card]["acceptance"]["pulls"][PR]["comment_digest"] == digest(note)


def test_proposal_and_fresh_reply_remain_with_architect(tmp_path):
    lab = Lab(tmp_path)
    card = test_reports.start(lab)
    proposal = test_reports.propose(lab)
    text = suggestion(lab, card)
    assert test_reports.PROPOSAL in text and digest(proposal) in text
    link = test_reports.reply(lab, text=text)
    replay = Replay(lab)
    scan = replay.scan()
    old = proposal["body"]
    proposal["body"] += " Amended"
    assert decisions.apply(replay.manager, scan, ISSUE) == "judgment"
    assert route(replay) == "judgment"
    proposal["body"] = old
    assert route(replay) == "confirm"
    assert lab.board()[card]["links"]["approval"] == link
    lab.engine.dispatch()
    assert lab.active("Architect")["config"]["report_stage"] == "apply"
    test_reports.record(lab, link)
    test_reports.apply(lab)
    assert lab.board()[card]["closed"]


@pytest.mark.parametrize("completed", [True, False])
def test_reviewed_goal_and_unrelated_advance(tmp_path, completed):
    lab, card, _, report = test_planning.candidate(tmp_path, extra="Unrelated path: demo/project docs/")
    reply = test_planning.approve(lab, card)
    reply.update(body=suggestion(lab, card), created_at=reply["updated_at"])
    assert report["html_url"] in reply["body"]
    if completed:
        lab.forge.issues[ISSUE]["comments_log"].remove(reply)
        test_planning.completed_umbrella(lab)
    replay = Replay(lab)
    new = "3" * 40
    replay.routes[REPO + "/branches/main"]["commit"]["sha"] = new
    replay.routes[f"{REPO}/compare/{HEAD}...{new}"] = dict(
        status="ahead", files=[dict(filename="docs/readme", status="added")]
    )
    assert route(replay) == "confirm"
    row = lab.board()[card]
    assert row["phase"] == "verify"
    assert ("closure" in row["acceptance"]["report"]) == completed


@pytest.mark.parametrize("path", ["output.txt", "src.txt"])
def test_live_target_with_lagging_pr_snapshot(tmp_path, monkeypatch, path):
    repo = Repo(tmp_path / "repo", conflict=path)
    lab, card, pull = review(tmp_path, monkeypatch, repo)
    lab.act("Reviewer", "accept")
    lab.forge.approve(head=repo.head)
    pull.update(mergeable=False, mergeable_state="dirty")
    tip = repo.commit({"unrelated": "advance"})
    repo.git("-C", "src", "push", repo.url, "main")
    replay = Replay(lab)
    replay.routes[REPO + "/branches/main"]["commit"]["sha"] = tip
    before = list(lab.trace)
    if path == "src.txt":
        assert route(replay) == "conflict"
        assert lab.board()[card]["node"] == "develop"
        assert path in lab.board()[card]["reason"]
    else:
        assert route(replay) == "confirm"
        assert lab.board()[card]["node"] == "merge"
    assert lab.trace == before and not lab.forge.pulls[PR]["merged"]


def test_delegated_reviewer_and_withdrawal_before_queue_execution(tmp_path, monkeypatch):
    from galere import runtime

    from .test_manager import A, B

    lab = Lab(
        tmp_path,
        apps=dict(default=A, review=B),
        resources=[dict(type="github_repository", name=REPO, identities={"Reviewer": "review"})],
    )
    card = deliver(lab)
    assert lab.forge.pulls[PR]["comments_log"][0]["user"]["login"] == "review[bot]"
    lab.forge.approve()
    replay = Replay(lab)
    assert route(replay) == "confirm"
    lab.boot()
    run = lab.engine.reserve_next(lab.project)
    replay.routes[REPO + "/pulls/2/comments"].append(
        item("operator", PR + "#discussion_r21", "Hold until tomorrow")
    )
    monkeypatch.setattr(runtime, "GitHub", lambda *_: replay.manager.gh)

    class Apps:
        client = None

        def grants(self, *_):
            return replay.manager.gh.grants

    runtime.supervise(
        lab.store, run["id"], apps=Apps(), prepare=lambda *_: pytest.fail("Unexpected checkout")
    )
    assert lab.engine.collect(run["request"])
    assert not lab.board()[card]["acceptance"]
    assert lab.board()[card]["phase"] == "approval"
    assert not lab.forge.pulls[PR]["merged"]


def test_withdrawal_during_git_inspection_and_pause_during_recheck(tmp_path, monkeypatch):
    from galere import conflicts

    lab = Lab(tmp_path)
    card = deliver(lab)
    lab.forge.approve()
    replay = Replay(lab)
    lab.forge.pulls[PR]["mergeable"] = False
    monkeypatch.setattr(conflicts, "_inspect", lambda *_: None)
    scan = replay.scan()

    def hold(*_):
        test_reports.reply(lab, text="Hold until tomorrow")

    monkeypatch.setattr(conflicts, "_inspect", hold)
    assert decisions.apply(replay.manager, scan, ISSUE) == "retry"
    assert route(replay) == "judgment"
    lab.forge.issues[ISSUE]["comments_log"].clear()

    def pause():
        lab.service.projects.pause(lab.project, True)
        lab.service.projects.pause(lab.project, False)

    replay.interrupt = pause
    assert decisions.apply(replay.manager, scan, ISSUE) == "retry"
    assert not lab.board()[card]["acceptance"]


def test_formal_approval_for_unpublished_head_cannot_advance(tmp_path):
    lab = Lab(tmp_path)
    card = intake(lab)
    lab.forge.publish(lab.active("Developer"))
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    changed = "a" * 40
    lab.forge.pulls[PR]["head"]["sha"] = changed
    lab.forge.report(lab.active("Reviewer"), head=changed)
    lab.act("Reviewer", "accept")
    lab.forge.approve(head=changed)
    assert route(Replay(lab)) == "judgment"
    assert not lab.board()[card]["acceptance"]


def test_proposal_revision_and_competing_text(tmp_path):
    lab = Lab(tmp_path)
    card = test_reports.start(lab)
    test_reports.propose(lab)
    text = suggestion(lab, card)
    link = test_reports.reply(lab, text=text.replace("approve", "revise"))
    test_reports.reply(lab, 4, text="Actually, wait")
    replay = Replay(lab)
    assert route(replay) == "judgment"
    lab.forge.issues[ISSUE]["comments_log"].pop()
    assert route(replay) == "feedback"
    lab.boot()
    assert route(Replay(lab)) == "skip"
    lab.engine.dispatch()
    architect = lab.active("Architect")
    assert architect["config"]["report_stage"] == "review"
    assert architect["context"]["links"]["feedback"] == link


def test_automatic_approval_can_only_be_kept_through_reviewed_conflict(tmp_path):
    from .test_conflict_approval import FIX, return_conflict
    from .test_manager import republish

    lab = Lab(tmp_path)
    card = deliver(lab)
    lab.forge.approve()
    assert route(Replay(lab)) == "confirm"
    lab.engine.tick()
    return_conflict(lab)
    republish(lab, FIX)
    lab.forge.report(lab.active("Reviewer"), head=FIX)
    lab.act("Reviewer", "accept", keep_approval=True)
    record = lab.board()[card]["acceptance"]["pulls"][PR]
    assert record["approved_head"] == HEAD and record["head"] == FIX
    assert route(Replay(lab)) == "skip"
