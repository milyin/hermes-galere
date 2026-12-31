"""Approval boundaries across a release upgrade, review collection and a repeated push."""

import pytest

from galere import cards, decisions
from galere.github import InvalidAgreement
from galere.store import Error

from .fake import HEAD, ISSUE, PR, Lab, item
from .test_completion import Landing, events, landed_pair
from .test_conflict_approval import FIX, return_conflict
from .test_decisions import assert_queue_stops, delivery_replay, route, self_review
from .test_intake import RESOURCES
from .test_manager import OTHER, deliver, deliver_pair, intake, republish


def old_approval(lab, stage):
    """Keep the original fields stored on main, without the newer scope and review evidence."""
    if stage == "queue":
        lab.forge.targets["demo/consumer"] = HEAD
        card, _ = deliver_pair(lab)
        lab.forge.pulls[OTHER]["base"]["ref"] = "release/v2"
        lab.forge.approve()
        lab.tool("confirm", card=card)
    else:
        card = landed_pair(lab, False)
        if stage == "lost":
            first = Landing(lab)
            first.after_write = lambda: first.fail.update({("demo/project/issues/1", 1): 503})
            assert first.check() == {ISSUE: "retry"} and first.writes == [ISSUE]
    with lab.store.transaction() as tx:
        row = tx.card(card)
        proof = row["acceptance"]
        del proof["task_revision"]
        for record in proof["pulls"].values():
            for key in ("description", "author", "pushed_at", "review", "review_digest"):
                record.pop(key, None)
        cards.change(tx, row, acceptance=proof)
        tx.execute(
            """UPDATE runs SET metrics=json_remove(metrics, '$.review_evidence', '$.reviewed_pulls', '$.task_revision',
                '$.delivery_scopes') WHERE card=?""",
            card,
        )
    child = lab.create(dependencies=[card], require_closed=[card])
    lab.boot()
    return card, child


def renew(lab, manager, card):
    prompt = manager.confirm(dict(card=card))
    note = item("operator", ISSUE + "#issuecomment-81", prompt["reply"], created_at="2026-03-01T14:00:00Z")
    lab.forge.issues[ISSUE]["comments_log"].append(note)
    return note


@pytest.mark.parametrize("delay", [None, "outage", "withdrawal"])
def test_renewed_queue_review_restores_readiness_but_still_requires_scope(tmp_path, monkeypatch, delay):
    lab = Lab(tmp_path, resources=RESOURCES)
    card, _ = old_approval(lab, "queue")
    for pull in lab.forge.pulls.values():
        pull["draft"] = False
    lab.tool("confirm", card=card, renew_review=True)
    lab.engine.tick()
    review = lab.active("Reviewer")
    for url, pull in lab.forge.pulls.items():
        assert pull["draft"]
        lab.forge.report(review, url, pull["head"]["sha"])
        pull["comments_log"][-1]["created_at"] = "2026-03-01T09:30:00Z"

    def unavailable(*args, **kwargs):
        raise Error("Unavailable")

    with monkeypatch.context() as patch:
        if delay:
            patch.setattr(lab.forge, "set_draft", unavailable)
        lab.act("Reviewer", "accept")
    if delay:
        assert all(p["draft"] for p in lab.forge.pulls.values())
        if delay == "withdrawal":
            pull = lab.forge.pulls[OTHER]
            head = pull["head"]["sha"]
            signed = pull["comments_log"][-1]
            reviewer = signed["user"]["login"]
            signature = review["config"]["signature"]
            pull["comments_log"].append(
                item(
                    reviewer,
                    OTHER + "#issuecomment-99",
                    f"Changes requested. I withdraw my acceptance.\n{head}\n{signature}",
                    created_at="2026-03-01T11:00:00Z",
                )
            )
        lab.boot()
        lab.reconcile_sources()
        if delay == "withdrawal":
            assert all(p["draft"] for p in lab.forge.pulls.values())
            pull["reviews"].append(
                item(
                    reviewer,
                    OTHER + f"#pullrequestreview-{len(pull['reviews']) + 1}",
                    signature,
                    state="APPROVED",
                    commit_id=head,
                    submitted_at="2026-03-01T12:00:00Z",
                )
            )
            lab.reconcile_sources()
    assert all(not p["draft"] for p in lab.forge.pulls.values())
    row = lab.board()[card]
    assert row["phase"] == "blocked"
    manager = Landing(lab).manager
    with pytest.raises(Error, match="scope"):
        manager.preflight(row)
    note = renew(lab, manager, card)
    manager.confirm(dict(card=card, comment=note["html_url"]))
    manager.preflight(lab.board()[card])


@pytest.mark.parametrize("stage", ["queue", "landed", "lost"])
@pytest.mark.parametrize("change", ["task", "second", "unchanged"])
def test_upgrade_needs_one_explicit_scope_confirmation(tmp_path, stage, change):
    lab = Lab(tmp_path, resources=RESOURCES)
    card, child = old_approval(lab, stage)
    if change == "task":
        lab.forge.issues[ISSUE]["body"] += " Keep open."
    if change == "second":
        lab.forge.pulls[OTHER]["title"] = "Keep open."
    replay = Landing(lab)
    manager = replay.manager
    if stage == "queue":
        with pytest.raises(Error, match="scope"):
            manager.preflight(lab.board()[card])
    else:
        assert replay.check(apply=False) == manager.reconcile() == {ISSUE: "inconsistent"}
        with pytest.raises(Error, match="scope"):
            manager.close(dict(card=card))
        lab.engine.dispatch()
        assert not events(lab, child, "run.reserved") and not replay.writes
    fresh_review(lab, card)
    note = renew(lab, manager, card)
    approval = dict(card=card, comment=note["html_url"])
    if change != "unchanged":
        lab.forge.pulls[OTHER]["title"] += " Another edit"
        with pytest.raises(Error):
            manager.confirm(approval)
        assert not events(lab, card, "approval.scope")
        return
    manager.confirm(approval)
    lab.boot()
    with pytest.raises(Error):
        manager.confirm(approval)
    assert len(events(lab, card, "approval.scope")) == 1
    if stage == "queue":
        manager.preflight(lab.board()[card])
        lab.forge.pulls[OTHER]["reviews"][0]["state"] = "DISMISSED"
        with pytest.raises(InvalidAgreement):
            manager.preflight(lab.board()[card])
    else:
        assert manager.reconcile() == {ISSUE: "closed"}
        assert manager.reconcile() == {}
        assert replay.writes == ([] if stage == "lost" else [ISSUE])
        lab.engine.dispatch()
        lab.engine.dispatch()
        assert len(events(lab, child, "run.reserved")) == 1


@pytest.mark.parametrize("change", ["dismiss", "wrong_author", "edit", "quote", "hold"])
def test_upgrade_cannot_override_contrary_evidence(tmp_path, change):
    lab = Lab(tmp_path, resources=RESOURCES)
    card, child = old_approval(lab, "landed")
    landing = Landing(lab)
    fresh_review(lab, card)
    note = renew(lab, landing.manager, card)
    if change == "dismiss":
        lab.forge.pulls[OTHER]["reviews"][0]["state"] = "DISMISSED"
    elif change == "wrong_author":
        note["user"]["login"] = "other"
    elif change == "edit":
        note.update(updated_at="2026-03-01T15:00:00Z")
    elif change == "quote":
        note["body"] = "> " + note["body"]
    else:
        lab.forge.issues[ISSUE]["comments_log"].append(item("operator", ISSUE + "#issuecomment-82", "Hold"))
    with pytest.raises(Error):
        landing.manager.confirm(dict(card=card, comment=note["html_url"]))
    assert landing.check() == {ISSUE: "inconsistent"}
    assert not landing.writes and lab.board()[child]["waiting"] == [card]


@pytest.mark.parametrize("method", ["formal", "issue", "own"])
@pytest.mark.parametrize("change", ["title", "body", "push", "unchanged"])
def test_correction_covers_only_the_reviewed_push(tmp_path, method, change):
    lab = Lab(tmp_path)
    if method == "own":
        card, pull, note, _ = self_review(lab)
        note.update(html_url=PR + "#issuecomment-48")
        pull["comments_log"].append(note)
        comment = note["html_url"]
    else:
        card = deliver(lab)
        pull = lab.forge.pulls[PR]
        comment = None
        if method == "formal":
            lab.forge.approve()
        else:
            comment = ISSUE + "#issuecomment-42"
            lab.forge.issues[ISSUE]["comments_log"].append(item("operator", comment, "Approved"))
    replay = delivery_replay(lab)
    replay.manager.confirm(dict(card=card, comment=comment))
    lab.engine.tick()
    return_conflict(lab)
    if change in {"title", "body"}:
        pull[change] = "[HOLD] Do not merge tomorrow. " + pull[change]
    pull["head"]["pushed_at"] = "2026-03-01T11:00:00Z"
    republish(lab, FIX)
    lab.forge.report(lab.active("Reviewer"), head=FIX)
    pull["comments_log"][-1]["created_at"] = "2026-03-01T11:03:00Z"
    if change == "push":
        pull["head"]["pushed_at"] = "2026-03-01T11:04:00Z"
    lab.act("Reviewer", "accept", keep_approval=True)
    row = lab.board()[card]
    if change == "unchanged":
        delivery_replay(lab).manager.preflight(row)
    else:
        assert row["phase"] == "approval" and not row["acceptance"]


@pytest.mark.parametrize("own", [False, True])
@pytest.mark.parametrize("change", ["text", "permalink", "head"])
def test_manager_cannot_replace_the_accepted_review(tmp_path, own, change):
    lab = Lab(tmp_path)
    comment = None
    if own:
        card, pull, note, _ = self_review(lab)
        note.update(html_url=PR + "#issuecomment-45", body="Looks good, please merge")
        pull["comments_log"].append(note)
        comment = note["html_url"]
    else:
        card = deliver(lab)
        pull = lab.forge.pulls[PR]
        lab.forge.approve()
    review = next(n for n in pull["comments_log"] if HEAD in n["body"])
    if change == "text":
        review["body"] = "I withdraw acceptance.\n" + review["body"]
    elif change == "permalink":
        review["html_url"] = PR + "#issuecomment-91"
    else:
        pull["head"]["sha"] = "f" * 40
        review["body"] = review["body"].replace(HEAD, "f" * 40)
        if not own:
            lab.forge.approve(head="f" * 40)
    replay = delivery_replay(lab)
    assert route(replay) == "judgment"
    with pytest.raises(InvalidAgreement):
        replay.manager.confirm(dict(card=card, comment=comment))
    assert not lab.board()[card]["acceptance"]


@pytest.mark.parametrize("hour", ["09", "10", "11", None])
def test_manager_formal_approval_order(tmp_path, hour):
    lab = Lab(tmp_path)
    card = deliver(lab)
    lab.forge.approve()
    replay = delivery_replay(lab)
    activity = replay.routes["demo/project/activity"]
    if hour:
        activity[0]["timestamp"] = f"2026-03-01T{hour}:00:00Z"
    else:
        activity.clear()
    if hour == "09":
        replay.manager.confirm(dict(card=card))
        replay.manager.preflight(lab.board()[card])
    else:
        with pytest.raises(InvalidAgreement):
            replay.manager.confirm(dict(card=card))


@pytest.mark.parametrize("example", ["developer", "review", "comparison"])
def test_examples_cannot_authorize_automatic_decisions(tmp_path, example):
    lab = Lab(tmp_path)
    card = intake(lab)
    lab.forge.publish(lab.active("Developer"))
    pull = lab.forge.pulls[PR]
    if example == "developer":
        pull["body"] = "```\n" + pull["body"] + "\n```"
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    lab.forge.report(lab.active("Reviewer"))
    note = pull["comments_log"][0]
    if example == "review":
        note["body"] = "```\n" + note["body"] + "\n```"
    elif example == "comparison":
        note["body"] = "Compared against " + HEAD + "\n" + note["body"].replace(HEAD, "e" * 40)
    lab.act("Reviewer", "accept")
    lab.forge.approve()
    replay = delivery_replay(lab)
    if example == "developer":
        assert decisions.preview(replay.scan()) == {ISSUE: "judgment"}
        assert route(replay) == "judgment"
    else:
        retry = lab.active("Reviewer")
        assert retry["card"] == card and retry["purpose"] == "resend"
        assert decisions.preview(replay.scan()) == {}
    assert not lab.board()[card]["acceptance"]
    assert all(run["kind"] != "merge" for run in lab.pending.values())


def fresh_review(lab, card, *, created_at=None):
    lab.tool("confirm", card=card, renew_review=True)
    lab.engine.tick()
    review = lab.active("Reviewer")
    for url, pull in lab.forge.pulls.items():
        lab.forge.report(review, url, pull["head"]["sha"])
        if created_at:
            pull["comments_log"][-1]["created_at"] = created_at
    lab.act("Reviewer", "accept")
    lab.boot()


@pytest.mark.parametrize("stage", ["queue", "landed", "lost"])
@pytest.mark.parametrize("change", ["withdraw", "replace", "unchanged"])
def test_scope_does_not_infer_independent_acceptance(tmp_path, stage, change):
    lab = Lab(tmp_path, resources=RESOURCES)
    card, child = old_approval(lab, stage)
    review = lab.forge.pulls[OTHER]["comments_log"][0]
    review["created_at"] = "2026-03-01T09:30:00Z"
    if change == "withdraw":
        review.update(body="I withdraw acceptance.\n" + review["body"], updated_at="2026-03-01T13:00:00Z")
    if change == "replace":
        review.update(html_url=OTHER + "#issuecomment-51")
    with pytest.raises(Error, match="review"):
        lab.tool("confirm", card=card)
    assert not events(lab, card, "approval.scope")
    fresh_review(lab, card, created_at="2026-03-01T13:30:00Z")
    landing = Landing(lab)
    note = renew(lab, landing.manager, card)
    proof = landing.manager.confirm(dict(card=card, comment=note["html_url"]))
    assert proof["pulls"][OTHER]["review"] == lab.forge.pulls[OTHER]["comments_log"][-1]["html_url"]
    assert proof["pulls"][OTHER]["review"] != review["html_url"]
    if stage == "queue":
        landing.manager.preflight(lab.board()[card])
    else:
        assert landing.check() == {ISSUE: "closed"}
        assert landing.writes == ([] if stage == "lost" else [ISSUE])
        lab.engine.dispatch()
        assert len(events(lab, child, "run.reserved")) == 1


@pytest.mark.parametrize("stage", ["queue", "scheduled", "explicit", "retained"])
@pytest.mark.parametrize("change", ["task", "fence", "replace", "edit", "unchanged"])
def test_automatic_approval_pins_developer_declaration(tmp_path, monkeypatch, stage, change):
    lab = Lab(tmp_path)
    card, pull, note, text = self_review(lab)
    note.update(body=text, html_url=PR + "#issuecomment-4")
    pull["comments_log"].append(note)
    developer = pull["comments_log"][0]
    assert route(delivery_replay(lab)) == "confirm"
    head = HEAD
    if stage == "retained":
        lab.engine.tick()
        return_conflict(lab)
        head = FIX
        pull["head"]["pushed_at"] = "2026-03-01T11:00:00Z"
        republish(lab, head)
        lab.forge.report(lab.active("Reviewer"), head=head)
        lab.act("Reviewer", "accept", keep_approval=True)
    if stage in ("scheduled", "explicit"):
        lab.engine.tick()
        lab.forge.merge(lab.active("Merge queue"), head=head)
        lab.act("Merge queue")
    child = lab.create(dependencies=[card], require_closed=[card])
    lab.boot()
    if change == "task":
        developer["body"] = developer["body"].replace(ISSUE, ISSUE + "1")
    elif change == "fence":
        developer["body"] = "```\n" + developer["body"] + "\n```"
    elif change == "replace":
        developer["html_url"] = PR + "#issuecomment-77"
    elif change == "edit":
        developer["body"] = "Withdrawing this delivery.\n" + developer["body"]
    landing = Landing(lab)
    manager = landing.manager
    if stage in ("queue", "retained"):
        if change == "unchanged":
            manager.preflight(lab.board()[card])
        elif stage == "queue":
            assert_queue_stops(lab, card, lab.engine.reserve_next(lab.project), landing, monkeypatch)
        else:
            with pytest.raises(InvalidAgreement):
                manager.preflight(lab.board()[card])
        return
    if stage == "scheduled":
        assert manager.reconcile() == {ISSUE: "closed" if change == "unchanged" else "inconsistent"}
    elif change == "unchanged":
        manager.close(dict(card=card))
    else:
        with pytest.raises(InvalidAgreement):
            manager.close(dict(card=card))
    lab.engine.dispatch()
    assert len(landing.writes) == len(events(lab, child, "run.reserved")) == int(change == "unchanged")


@pytest.mark.parametrize("change", ["typo", "retitle", "hold", "dismiss", "edit", "trailing_hold"])
def test_retry_scope_reply_without_deleting_history(tmp_path, change):
    lab = Lab(tmp_path, resources=RESOURCES)
    card, child = old_approval(lab, "landed")
    landing = Landing(lab)
    manager = landing.manager
    fresh_review(lab, card)
    first = renew(lab, manager, card)
    if change == "retitle":
        lab.forge.pulls[OTHER]["title"] += " Updated"
    elif change == "trailing_hold":
        first["body"] += " Please hold."
    else:
        first["body"] += "."
    with pytest.raises(Error):
        manager.confirm(dict(card=card, comment=first["html_url"]))
    notes = lab.forge.issues[ISSUE]["comments_log"]
    if change == "hold":
        notes.append(item("operator", ISSUE + "#issuecomment-82", "Hold"))
    if change == "dismiss":
        lab.forge.pulls[OTHER]["reviews"][0]["state"] = "DISMISSED"
    if change == "edit":
        first["updated_at"] = "2026-03-01T14:01:00Z"
    if change not in ("typo", "retitle"):
        with pytest.raises(Error):
            manager.confirm(dict(card=card))
        assert not landing.writes and lab.board()[child]["waiting"] == [card]
        return
    lab.boot()
    retry = manager.confirm(dict(card=card))
    assert retry["superseded"] == [first["html_url"]]
    assert retry["reply"] != first["body"].rstrip(".")
    second = item("operator", ISSUE + "#issuecomment-83", retry["reply"], created_at="2026-03-01T15:00:00Z")
    notes.append(second)
    manager.confirm(dict(card=card, comment=second["html_url"]))
    assert notes == [first, second]
    assert landing.check() == {ISSUE: "closed"} and landing.writes == [ISSUE]


@pytest.mark.parametrize("change", ["reuse", "decline", "withdraw", "head", "dismiss"])
def test_failed_scope_review_cannot_release_an_older_agreement(tmp_path, change):
    lab = Lab(tmp_path, resources=RESOURCES)
    card, child = old_approval(lab, "landed")
    lab.tool("confirm", card=card, renew_review=True)
    lab.boot()
    lab.engine.tick()
    review = lab.active("Reviewer")
    if change == "decline":
        lab.act("Reviewer", "decline", reason="Withdrawn")
        assert lab.board()[card]["node"] == "develop"
    else:
        if change != "reuse":
            for url, pull in lab.forge.pulls.items():
                lab.forge.report(review, url, pull["head"]["sha"])
        consumer = lab.forge.pulls[OTHER]
        if change == "head":
            consumer["head"]["sha"] = "e" * 40
        lab.act("Reviewer", "accept")
        if change == "withdraw":
            consumer["comments_log"][-1]["body"] = "Withdrawn.\n" + consumer["comments_log"][-1]["body"]
        if change == "dismiss":
            consumer["reviews"][0]["state"] = "DISMISSED"
    with pytest.raises(Error):
        lab.tool("confirm", card=card)
    assert not events(lab, card, "approval.scope")
    assert lab.board()[child]["waiting"] == [card]
