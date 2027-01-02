"""From simulated GitHub observations through actual review, confirmation and queue checks."""

import pytest

from galere import decisions, roadmap, views
from galere.github import InvalidAgreement, digest
from galere.store import Error

from . import test_planning, test_reports
from .fake import HEAD, ISSUE, PR, Lab, item
from .queue_fixture import REPO, Repo
from .test_approval_conflicts import review
from .test_intake import Replay
from .test_manager import A, B, deliver, intake, operator_comment
from .test_steps import transitions


def suggestion(lab, card, target=ISSUE):
    with lab.store.transaction(read=True) as tx:
        return views.card_views(tx, lab.project)[card]["approval_replies"][target]


def delivery_replay(lab):
    """Model one source branch per repository and timed formal reviews."""
    replay = Replay(lab)
    for url, pull in lab.forge.pulls.items():
        repo = url.removeprefix("https://github.com/").split("/pull/")[0]
        pull["head"].update(ref="topic", repo={"full_name": repo})
        pull["head"].setdefault("pushed_at", "2026-03-01T09:00:00Z")
        for note in pull["reviews"]:
            note["submitted_at"] = "2026-03-01T10:00:00Z"
        head = pull["head"]
        replay.routes[repo + "/activity"] = [
            dict(ref="refs/heads/topic", after=head["sha"], timestamp=head["pushed_at"])
        ]
    return replay


def route(replay):
    return decisions.apply(replay.manager, replay.scan(), ISSUE)


def test_promoted_draft_keeps_evidence_for_automatic_confirmation(tmp_path):
    lab = Lab(tmp_path)
    card = intake(lab)
    lab.forge.publish(lab.active("Developer"))
    pull = lab.forge.pulls[PR]
    pull["draft"] = True
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    lab.forge.report(lab.active("Reviewer"))
    assert pull["draft"]
    lab.act("Reviewer", "accept")
    assert not pull["draft"]
    lab.forge.approve()
    replay = delivery_replay(lab)
    assert route(replay) == "confirm"
    row = lab.board()[card]
    replay.manager.preflight(row)
    pull["draft"] = True
    with pytest.raises(InvalidAgreement):
        replay.manager.preflight(row, retained_drafts=True)


def test_confirm_exact_receipts_once_without_model_or_publication(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    replay = Replay(lab)
    assert route(replay) == "wait"
    lab.forge.approve(actor="OPERATOR")
    replay = delivery_replay(lab)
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
    replay = delivery_replay(lab)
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
    replay = delivery_replay(lab)
    push = replay.routes[REPO + "/activity"][0]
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


@pytest.mark.parametrize("explicit", [True, False])
def test_formal_change_request_revises_once_and_competing_requests_need_judgment(tmp_path, explicit):
    lab = Lab(tmp_path)
    second = PR + "1"
    card = deliver(lab, (PR, second))
    for url in (PR, second):
        lab.forge.approve(url=url)
        body = f"Galère revise PR {url} {HEAD}" if explicit else ""
        lab.forge.pulls[url]["reviews"][0].update(state="CHANGES_REQUESTED", body=body)
    replay = delivery_replay(lab)
    assert route(replay) == "judgment"
    lab.forge.pulls[second]["reviews"].clear()
    before = list(lab.trace)
    assert route(replay) == "feedback"
    lab.boot()
    assert route(delivery_replay(lab)) == "skip"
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
    replay = delivery_replay(lab)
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


def self_review(lab):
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
    return card, pull, note, text


def test_only_new_exact_self_approval_on_the_reviewed_pr(tmp_path):
    lab = Lab(tmp_path)
    card, pull, note, text = self_review(lab)
    replay = delivery_replay(lab)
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
    replay = delivery_replay(lab)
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
    from .test_manager import A, B

    lab = Lab(
        tmp_path,
        apps=dict(default=A, review=B),
        resources=[dict(type="github_repository", name=REPO, identities={"Reviewer": "review"})],
    )
    card = deliver(lab)
    assert lab.forge.pulls[PR]["comments_log"][0]["user"]["login"] == "review[bot]"
    lab.forge.approve()
    replay = delivery_replay(lab)
    assert route(replay) == "confirm"
    lab.boot()
    run = lab.engine.reserve_next(lab.project)
    replay.routes[REPO + "/pulls/2/comments"].append(
        item("operator", PR + "#discussion_r21", "Hold until tomorrow")
    )
    assert_queue_stops(lab, card, run, replay, monkeypatch)


@pytest.mark.parametrize(
    "kind",
    [
        "comment",
        "formal_comment",
        "approval_with_feedback",
        "approval",
        "repeat",
        "saved_edited",
        "same_second",
        "approval_after",
    ],
)
@pytest.mark.parametrize("stage", ["decision", "preflight"])
def test_same_head_later_reviewer_feedback_requires_judgment(tmp_path, kind, stage):
    lab = Lab(
        tmp_path,
        apps=dict(default=A, review=B),
        resources=[dict(type="github_repository", name=REPO, identities={"Reviewer": "review"})],
    )
    card = deliver(lab)
    pull = lab.forge.pulls[PR]
    saved = pull["comments_log"][0]
    saved.update(created_at="2026-03-01T09:30:00Z", updated_at="2026-03-01T09:30:00Z")
    signature = saved["body"].splitlines()[-1]
    reviewer = saved["user"]["login"]
    assert reviewer == "review[bot]"
    lab.forge.approve()
    replay = delivery_replay(lab)
    if stage == "preflight":
        assert route(replay) == "confirm"

    text = "Changes requested. I withdraw my acceptance."
    later = "2026-03-01T11:00:00Z"
    if kind in {"comment", "repeat", "saved_edited", "same_second", "approval_after"}:
        body = saved["body"] if kind == "repeat" else text + "\n" + saved["body"]
        pull["comments_log"].append(item(reviewer, PR + "#issuecomment-2", body, created_at=later))
    if kind == "saved_edited":
        saved["updated_at"] = "2026-03-01T11:30:00Z"
    formal = kind in {"formal_comment", "approval_with_feedback", "approval", "same_second", "approval_after"}
    if formal:
        body = text + "\n" + signature if kind in {"formal_comment", "approval_with_feedback"} else signature
        state = "COMMENTED" if kind == "formal_comment" else "APPROVED"
        pull["reviews"].append(
            item(reviewer, PR + "#pullrequestreview-2", body, state=state, commit_id=HEAD, submitted_at=later)
        )

    lab.boot()
    replay = delivery_replay(lab)
    # The fixture normally timestamps all formal reviews at 10:00.
    if formal:
        pull["reviews"][-1]["submitted_at"] = "2026-03-01T11:00:01Z" if kind == "approval_after" else later
    allowed = kind in {"repeat", "approval", "approval_after"}
    if stage == "decision":
        assert decisions.preview(replay.scan()) == {ISSUE: "confirm" if allowed else "judgment"}
        if allowed:
            assert route(replay) == "confirm"
        else:
            assert route(replay) == "judgment"
            with pytest.raises(InvalidAgreement, match="newer signed Reviewer feedback"):
                replay.manager.confirm(dict(card=card))
            assert not lab.board()[card]["acceptance"]
            return
    row = lab.board()[card]
    assert row["acceptance"]["pulls"][PR]["review"] == saved["html_url"]
    if allowed:
        replay.manager.preflight(row)
    else:
        with pytest.raises(InvalidAgreement, match="newer signed Reviewer feedback"):
            replay.manager.preflight(row)


def test_reviewer_withdrawal_uses_reserved_manager_guidance(tmp_path, monkeypatch):
    from galere import channel

    from .test_cards import change
    from .test_forum import registered_error

    lab = Lab(
        tmp_path,
        apps=dict(default=A, review=B),
        resources=[dict(type="github_repository", name=REPO, identities={"Reviewer": "review"})],
    )
    card = deliver(lab)
    lab.forge.approve()
    pull = lab.forge.pulls[PR]
    saved = pull["comments_log"][0]
    saved.update(created_at="2026-03-01T09:30:00Z", updated_at="2026-03-01T09:30:00Z")
    pull["comments_log"].append(
        item(
            saved["user"]["login"],
            PR + "#issuecomment-2",
            "Changes requested. I withdraw my acceptance.\n" + saved["body"],
            created_at="2026-03-01T11:00:00Z",
        )
    )
    lab.boot()
    replay = delivery_replay(lab)
    assert decisions.preview(replay.scan()) == {ISSUE: "judgment"}

    earlier, later = "Review the original withdrawal.", "Review the updated withdrawal."
    change(lab, lambda cfg: cfg["prompt_templates"].update(github_independent=earlier))
    error = registered_error(lab, lab.profile)
    for wording in (earlier, later):
        topic = lab.operator("forum.create", body="@GitHubManager " + wording)
        lab.engine.deliver_forum(topic)
        run = lab.active("GitHubManager")
        if wording == earlier:
            change(lab, lambda cfg: cfg["prompt_templates"].update(github_independent=later))
        writes_before = len(lab.trace)
        with monkeypatch.context() as invocation:
            invocation.setenv("GALERE_STAFF_RUN", run["id"])
            invocation.setattr(lab.service, "github", None)
            with channel.serve(lab.store, run, replay.manager):
                assert error("confirm", card=card) == (
                    "The accepted review was superseded by newer signed Reviewer feedback. " + wording
                )
        row = lab.board()[card]
        assert row["phase"] == "approval" and not row["acceptance"]
        assert lab.forge.issues[ISSUE]["state"] == "open"
        assert not any(event["operation"] == "github.writes" for event in lab.trace[writes_before:])
        lab.act("GitHubManager")


def assert_queue_stops(lab, card, run, replay, monkeypatch):
    from galere import runtime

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
    replay = delivery_replay(lab)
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
    assert route(delivery_replay(lab)) == "judgment"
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
    assert route(delivery_replay(lab)) == "confirm"
    lab.engine.tick()
    return_conflict(lab)
    lab.forge.pulls[PR]["head"]["pushed_at"] = "2026-03-01T11:00:00Z"
    republish(lab, FIX)
    lab.forge.report(lab.active("Reviewer"), head=FIX)
    lab.act("Reviewer", "accept", keep_approval=True)
    record = lab.board()[card]["acceptance"]["pulls"][PR]
    assert record["approved_head"] == HEAD and record["head"] == FIX
    assert route(delivery_replay(lab)) == "skip"


def test_task_edit_before_review_collection(tmp_path):
    lab = Lab(tmp_path)
    card = intake(lab)
    lab.forge.publish(lab.active("Developer"))
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    lab.forge.report(lab.active("Reviewer"))
    lab.forge.approve()
    issue = lab.forge.issues[ISSUE]
    old = issue["body"]
    issue["body"] = "Hold until tomorrow"
    lab.act("Reviewer", "accept")
    replay = delivery_replay(lab)
    assert route(replay) == "judgment"
    issue["body"] = old
    assert route(replay) == "judgment"
    assert not lab.board()[card]["acceptance"]


@pytest.mark.parametrize("change", ["description", "push"])
def test_corrected_operator_delivery_needs_current_proof(tmp_path, change):
    from .test_conflict_approval import FIX, return_conflict
    from .test_manager import republish

    lab = Lab(tmp_path)
    card, pull, note, text = self_review(lab)
    note.update(body=text, html_url=PR + "#issuecomment-4")
    pull["comments_log"].append(note)
    assert route(delivery_replay(lab)) == "confirm"
    lab.engine.tick()
    return_conflict(lab)
    pull["head"]["pushed_at"] = "2026-03-01T11:00:00Z"
    republish(lab, FIX)
    lab.forge.report(lab.active("Reviewer"), head=FIX)
    lab.act("Reviewer", "accept", keep_approval=True)
    lab.boot()
    row = lab.board()[card]
    record = row["acceptance"]["pulls"][PR]
    assert record["approved_head"] == HEAD
    assert record["approved_pushed_at"] == "2026-03-01T09:30:00Z"
    assert record["pushed_at"] == "2026-03-01T11:00:00Z"
    delivery_replay(lab).manager.preflight(row)
    if change == "description":
        pull["body"] += " Hold until tomorrow"
    else:
        pull["head"]["pushed_at"] = "2026-03-01T12:00:00Z"
    with pytest.raises(InvalidAgreement):
        delivery_replay(lab).manager.preflight(row)


@pytest.mark.parametrize("stage", ["scan", "close", "fresh", "tie"])
def test_ineligible_goal_closure_orders_reply(tmp_path, stage):
    lab, card, _, _ = test_planning.candidate(tmp_path)
    reply = test_planning.approve(lab, card)
    reply.update(body=suggestion(lab, card), created_at=reply["updated_at"])
    replay = Replay(lab)
    if stage == "close":
        assert route(replay) == "confirm"
    when = {"fresh": "04:30", "tie": "05:00"}.get(stage, "05:30")
    test_planning.completed_umbrella(lab, state_reason="not_planned", closed_at=f"2026-01-01T{when}:00Z")
    if stage == "close":
        with pytest.raises(InvalidAgreement):
            lab.tool("close", card=card)
    elif stage == "fresh":
        assert route(replay) == "confirm"
        lab.tool("close", card=card)
        assert lab.board()[card]["closed"]
        return
    else:
        assert route(replay) == "judgment"
    assert not lab.board()[card]["acceptance"]


def test_fresh_goal_reply_after_superseded_approval(tmp_path):
    lab, card, _, _ = test_planning.candidate(tmp_path)
    reply = test_planning.approve(lab, card)
    reply.update(body=suggestion(lab, card), created_at=reply["updated_at"])
    issue = test_planning.completed_umbrella(
        lab, state_reason="not_planned", closed_at="2026-01-01T05:30:00Z"
    )
    when = "2026-01-01T06:00:00Z"
    fresh = dict(reply, html_url=ISSUE + "#issuecomment-456", created_at=when, updated_at=when)
    issue["comments_log"].append(fresh)
    assert route(Replay(lab)) == "confirm"
    assert lab.board()[card]["acceptance"]["comment"] == fresh["html_url"]
    lab.tool("close", card=card)
    assert lab.board()[card]["closed"]


def test_recover_app_close_after_automatic_goal_approval(tmp_path):
    lab, card, _, _ = test_planning.candidate(tmp_path)
    reply = test_planning.approve(lab, card)
    reply.update(body=suggestion(lab, card), created_at=reply["updated_at"])
    assert route(Replay(lab)) == "confirm"
    lab.forge.lose_close = True
    with pytest.raises(Error, match="lost acknowledgement"):
        lab.tool("close", card=card)
    test_planning.completed_umbrella(
        lab, closed_by={"login": "example[bot]"}, closed_at="2026-01-01T05:30:00Z"
    )
    lab.boot()
    lab.tool("close", card=card)
    assert lab.board()[card]["closed"]
    assert sum(event.get("action") == "close" for event in lab.trace) == 1


def test_report_closed_as_not_planned_before_architect_dispatch(tmp_path):
    lab = Lab(tmp_path)
    card = test_reports.start(lab)
    test_reports.propose(lab)
    test_reports.reply(lab, text=suggestion(lab, card))
    assert route(Replay(lab)) == "confirm"
    lab.forge.issues[ISSUE].update(state="closed", state_reason="not_planned")
    lab.boot()
    lab.engine.dispatch()
    assert not lab.pending
    lab.engine.reconcile()
    assert not lab.board()[card]["acceptance"]


@pytest.mark.parametrize("missing", ["repo", "ref", "activity", "submission"])
def test_incomplete_branch_or_review_time(tmp_path, missing):
    lab = Lab(tmp_path)
    card = deliver(lab)
    lab.forge.approve()
    replay = delivery_replay(lab)
    pull = lab.forge.pulls[PR]
    if missing == "activity":
        replay.routes[REPO + "/activity"].clear()
    elif missing == "submission":
        del pull["reviews"][0]["submitted_at"]
    else:
        pull["head"][missing] = None
    assert route(replay) == "judgment"
    assert not lab.board()[card]["acceptance"]


@pytest.mark.parametrize("middle", ["APPROVED", "CHANGES_REQUESTED", "DISMISSED"])
@pytest.mark.parametrize("last", ["APPROVED", "CHANGES_REQUESTED"])
def test_intervening_review_hold_survives_rescan(tmp_path, middle, last):
    lab = Lab(tmp_path)
    card = deliver(lab)
    for _ in range(3):
        lab.forge.approve()
    lab.boot()
    replay = delivery_replay(lab)
    reviews = lab.forge.pulls[PR]["reviews"]
    reviews[1].update(state=middle, submitted_at="2026-03-01T10:30:00Z")
    reviews[2].update(state=last, submitted_at="2026-03-01T11:00:00Z")
    before = transitions(lab, card)
    scan = replay.scan()
    expected = "confirm" if last == "APPROVED" else "feedback"
    assert decisions.preview(scan) == {ISSUE: expected}

    reviews[1]["body"] = "Hold all work until tomorrow, regardless of review status."
    assert decisions.apply(replay.manager, scan, ISSUE) in {"judgment", "retry"}
    fresh = replay.scan()
    preview = decisions.preview(fresh)
    action = decisions.apply(replay.manager, fresh, ISSUE)
    lab.engine.dispatch()
    assert (preview[ISSUE], action, list(lab.pending)) == ("judgment", "judgment", [])
    row = lab.board()[card]
    assert row["phase"] == "approval" and not row["acceptance"] and "feedback" not in row["links"]
    assert transitions(lab, card) == before


def test_dismissed_review_with_instructions_blocks_feedback_on_another_pr(tmp_path):
    lab = Lab(tmp_path)
    second = PR + "1"
    card = deliver(lab, (PR, second))
    for url in (PR, second):
        lab.forge.approve(url=url)
    lab.forge.pulls[PR]["reviews"][0]["state"] = "CHANGES_REQUESTED"
    lab.forge.pulls[second]["reviews"][0].update(state="DISMISSED", body="Hold all work until tomorrow.")
    replay = delivery_replay(lab)
    assert route(replay) == "judgment"
    lab.engine.dispatch()
    assert not lab.pending and lab.board()[card]["phase"] == "approval"


def test_conditional_change_request_needs_judgment(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    lab.forge.approve()
    lab.forge.pulls[PR]["reviews"][0].update(
        state="CHANGES_REQUESTED", body="Hold until tomorrow. Do not start any work yet."
    )
    assert route(delivery_replay(lab)) == "judgment"
    lab.engine.dispatch()
    assert not lab.pending and lab.board()[card]["phase"] == "approval"


@pytest.mark.parametrize("change", ["unchanged", "task", "title", "prior"])
def test_publication_scope_for_early_approval(tmp_path, change):
    lab = Lab(tmp_path)
    card = intake(lab)
    dev = lab.active("Developer")
    lab.forge.publish(dev)
    if change == "prior":
        lab.forge.approve()
    lab.reply(dev["request"], links=dict(task=ISSUE, delivery=PR))
    lab.engine.reconcile()
    if change != "prior":
        lab.forge.approve()
    if change == "task":
        lab.forge.issues[ISSUE].update(body="Hold until tomorrow", updated_at="2026-03-01T10:04:00Z")
    if change == "title":
        lab.forge.pulls[PR]["title"] = "Hold until tomorrow"
    lab.engine.dispatch()
    lab.forge.report(lab.active("Reviewer"))
    lab.act("Reviewer", "accept")
    replay = delivery_replay(lab)
    if change == "unchanged":
        assert route(replay) == "confirm"
        replay.manager.preflight(lab.board()[card])
    else:
        assert route(replay) == "judgment"
        assert not lab.board()[card]["acceptance"]


@pytest.mark.parametrize("stage", ["scan", "queue", "landing"])
def test_pr_title_hold(tmp_path, monkeypatch, stage):
    lab = Lab(tmp_path)
    card, pull, note, text = self_review(lab)
    note.update(body=text, html_url=PR + "#issuecomment-4")
    pull["comments_log"].append(note)
    replay = delivery_replay(lab)
    if stage != "scan":
        assert route(replay) == "confirm"
        lab.boot()
    pull["title"] = "[HOLD] Do not merge until tomorrow"
    if stage == "scan":
        assert route(replay) == "judgment"
    elif stage == "queue":
        assert_queue_stops(lab, card, lab.engine.reserve_next(lab.project), replay, monkeypatch)
    else:
        lab.engine.dispatch()
        lab.forge.merge(lab.active("Merge queue"))
        lab.act("Merge queue")
        with pytest.raises(InvalidAgreement):
            lab.tool("close", card=card)
    assert not lab.board()[card]["acceptance"]


@pytest.mark.parametrize("stage", ["scan", "dispatch", "application"])
@pytest.mark.parametrize("field", ["title", "body"])
def test_report_scope_hold(tmp_path, stage, field):
    lab = Lab(tmp_path)
    card = test_reports.start(lab)
    test_reports.propose(lab)
    link = test_reports.reply(lab, text=suggestion(lab, card))
    replay = Replay(lab)
    if stage != "scan":
        assert route(replay) == "confirm"
        lab.boot()
    if stage == "application":
        lab.engine.dispatch()
        test_reports.record(lab, link)
    lab.forge.issues[ISSUE][field] = "Hold until tomorrow. Do not apply this proposal."
    if stage == "scan":
        assert route(replay) == "judgment"
    elif stage == "dispatch":
        lab.engine.dispatch()
        assert not lab.pending
        lab.engine.reconcile()
    else:
        test_reports.apply(lab)
    assert not lab.board()[card]["acceptance"]
    assert lab.forge.issues[ISSUE]["state"] == "open" and not lab.board()[card]["closed"]


@pytest.mark.parametrize("automatic", [True, False])
@pytest.mark.parametrize("push", ["unchanged", "before", "after"])
def test_unaffected_delivery_keeps_original_push(tmp_path, push, automatic):
    from .test_conflict_approval import return_conflict
    from .test_manager import OTHER, deliver_pair

    lab = Lab(
        tmp_path, resources=[dict(type="github_repository", name=name) for name in (REPO, "demo/consumer")]
    )
    card, refs = deliver_pair(lab)
    lab.forge.approve()
    replay = delivery_replay(lab)
    if automatic:
        assert route(replay) == "confirm"
    else:
        replay.manager.confirm(dict(card=card))
    lab.engine.tick()
    return_conflict(lab)
    fixed = "a" * 40
    lab.forge.pulls[PR]["head"].update(sha=fixed, pushed_at="2026-03-01T11:00:00Z")
    lab.act("Developer", links=refs)
    other = lab.forge.pulls[OTHER]["head"]
    if push == "before":
        other["pushed_at"] = "2026-03-01T11:01:00Z"
    lab.forge.report(lab.active("Reviewer"), head=fixed)
    lab.forge.report(lab.active("Reviewer"), url=OTHER, head=other["sha"])
    lab.act("Reviewer", "accept", keep_approval=True)
    lab.boot()
    row = lab.board()[card]
    if push == "before":
        assert not row["acceptance"] and row["phase"] == "approval"
    elif push == "after":
        other["pushed_at"] = "2026-03-01T11:02:00Z"
        with pytest.raises(InvalidAgreement):
            delivery_replay(lab).manager.preflight(row)
    else:
        delivery_replay(lab).manager.preflight(row)
        assert row["acceptance"]["pulls"][OTHER]["pushed_at"] == "2026-03-01T09:00:00Z"


@pytest.mark.parametrize("stage", ["dispatch", "collection"])
def test_early_approval_on_another_base_needs_judgment(tmp_path, stage):
    lab = Lab(tmp_path)
    card = intake(lab)
    dev = lab.active("Developer")
    lab.forge.publish(dev, base="release")
    lab.reply(dev["request"], links=dict(task=ISSUE, delivery=PR))
    lab.engine.reconcile()
    lab.forge.approve()
    base = lab.forge.pulls[PR]["base"]
    if stage == "dispatch":
        base["ref"] = "main"
    lab.engine.dispatch()
    lab.forge.report(lab.active("Reviewer"))
    base["ref"] = "main"
    lab.act("Reviewer", "accept")
    assert route(delivery_replay(lab)) == "judgment"
    assert not lab.board()[card]["acceptance"]


@pytest.mark.parametrize("change", ["title", "body", "base", "unchanged"])
def test_restarted_review_scope(tmp_path, change):
    from .test_manager import start_review_again

    lab = Lab(tmp_path)
    card, pull, note, text = self_review(lab)
    if change == "base":
        pull["base"]["ref"] = "release"
    review = start_review_again(lab, card)
    note.update(body=text, html_url=PR + "#issuecomment-42")
    pull["comments_log"].append(note)
    lab.forge.report(review)
    if change in {"title", "body"}:
        pull[change] += " Hold until tomorrow."
    pull["base"]["ref"] = "main"
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, delivery=PR))
    lab.boot()
    replay = delivery_replay(lab)
    if change == "unchanged":
        assert route(replay) == "confirm"
        replay.manager.preflight(lab.board()[card])
    else:
        assert route(replay) == "judgment"
        assert not lab.board()[card]["acceptance"]


@pytest.mark.parametrize("where", ["task", "title", "body", "push"])
def test_manager_prose_approval_stops_at_queue(tmp_path, monkeypatch, where):
    lab = Lab(tmp_path)
    card, pull, note, _ = self_review(lab)
    note.update(body="Looks good, please merge", html_url=PR + "#issuecomment-4")
    pull["comments_log"].append(note)
    replay = delivery_replay(lab)
    assert route(replay) == "judgment"
    proof = replay.manager.confirm(dict(card=card, comment=note["html_url"]))
    assert proof["task_revision"] == roadmap.scope_revision(lab.forge.issues[ISSUE])
    record = proof["pulls"][PR]
    assert record["description"] == roadmap.scope_revision(pull)
    assert record["author"] == "operator" and record["pushed_at"] == pull["head"]["pushed_at"]
    lab.boot()
    replay.manager.preflight(lab.board()[card])
    if where == "task":
        lab.forge.issues[ISSUE]["body"] += " Hold until tomorrow."
    elif where == "push":
        replay.routes[REPO + "/activity"][0]["timestamp"] = "2026-03-01T09:45:00Z"
    else:
        pull[where] += " Hold until tomorrow."
    assert_queue_stops(lab, card, lab.engine.reserve_next(lab.project), replay, monkeypatch)


def test_manager_checks_push_on_second_delivery(tmp_path):
    from .test_manager import deliver_pair

    lab = Lab(
        tmp_path, resources=[dict(type="github_repository", name=name) for name in (REPO, "demo/consumer")]
    )
    card, _ = deliver_pair(lab)
    lab.forge.approve()
    replay = delivery_replay(lab)
    replay.manager.confirm(dict(card=card))
    replay.routes["demo/consumer/activity"][0]["timestamp"] = "2026-03-01T11:00:00Z"
    with pytest.raises(InvalidAgreement):
        replay.manager.preflight(lab.board()[card])


def test_manager_pins_the_signed_review_and_keeps_legacy_queue_checks(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    lab.forge.approve()
    replay = delivery_replay(lab)
    replay.manager.confirm(dict(card=card))
    row = lab.board()[card]
    record = row["acceptance"]["pulls"][PR]
    review = lab.forge.pulls[PR]["comments_log"][0]
    assert record["review"] == review["html_url"] and record["review_digest"] == digest(review)
    original = review["body"]
    review["body"] = "Hold this revision.\n" + original
    with pytest.raises(InvalidAgreement, match="signed Reviewer"):
        replay.manager.preflight(row)

    # Simulate the receipt produced before task and review fingerprints were added.
    review["body"] = original
    del row["acceptance"]["task_revision"]
    for key in ("description", "author", "pushed_at", "review", "review_digest"):
        del record[key]
    with pytest.raises(Error, match="scope"):
        replay.manager.preflight(row)
