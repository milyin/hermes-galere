"""Exercise the actual supervisor completion, restart and publication checks."""

from collections import deque
from unittest.mock import Mock

import pytest

from galere import cards, codex, runtime, workspace
from galere.github import InvalidAgreement, Unavailable
from galere.manager import Manager
from galere.store import Error

from .fake import HEAD, ISSUE, PR, Lab
from .test_manager import intake

PUSH = "b" * 40
LINKS = dict(task=ISSUE, delivery=PR)


def rejected_rework(lab, monkeypatch, *, unavailable=False):
    card = intake(lab)
    lab.forge.publish(lab.active("Developer"))
    lab.act("Developer", links=LINKS)
    lab.forge.report(lab.active("Reviewer"))
    lab.reply(lab.active("Reviewer")["request"], "decline", reason="Fix the release build.")
    lab.engine.reconcile()
    run = lab.engine.reserve_next(lab.project)
    assert run["worker"] == "Developer"

    def reject(store, request, *_):
        runtime.runs.identify(store, request, "test", thread="same-session")
        lab.forge.pulls[PR]["head"]["sha"] = PUSH
        failure = dict(message="Sensitive server output", codexErrorInfo="misalignmentPolicyViolation")
        turn = dict(id="turn", status="failed", error=failure)
        client = Mock(pending=deque([dict(method="turn/completed", params=dict(turn=turn))]))
        return codex.Client.answer(client, "thread", "turn", 0)

    apps = Mock()
    apps.grants.return_value = {"demo/project": "fixture"}
    monkeypatch.setattr(runtime, "GitHub", lambda *_: lab.forge)
    monkeypatch.setattr(codex, "execute", reject)
    if unavailable:
        monkeypatch.setattr(lab.forge, "pull_record", Mock(side_effect=Unavailable("private failure")))
    runtime.supervise(lab.store, run["id"], apps=apps, prepare=lambda *_: None)
    lab.boot()
    for _ in range(3):
        lab.engine.tick()
    assert not lab.pending
    row = lab.board()[card]
    assert row["phase"] == "stalled" and row["node"] == "develop"
    assert row["failures"] == 0 and row["purpose"] == "task" and row["links"] == LINKS
    assert "Developer handoff" in row["reason"] and "independent review" in row["reason"]
    with lab.store.transaction(read=True) as tx:
        saved = tx.run(run["id"])
        assert saved["state"] == "failed" and saved["result"] is None
        assert saved["metrics"]["provider_rejection"] == "misalignmentPolicyViolation"
        assert "published" not in saved["metrics"] and "delivery_heads" not in saved["metrics"]
        assert not tx.one("SELECT 1 FROM events WHERE kind='result.retry' AND card=?", card)
        (post,) = tx.all(
            """SELECT body,mentions FROM forum_posts p JOIN forum_topics t ON t.id=p.topic
               WHERE t.run=?""",
            run["id"],
        )
        assert post["mentions"] == ["Operator"] and post["body"] == row["reason"]
        assert "Sensitive" not in str(saved) + post["body"]
    return card


@pytest.mark.parametrize("restart", [False, True])
def test_recover_pushed_head_through_new_handoff_review_and_approval(tmp_path, monkeypatch, restart):
    lab = Lab(tmp_path)
    card = rejected_rework(lab, monkeypatch)
    reason = lab.board()[card]["reason"]
    assert all(value in reason for value in (PR, HEAD, PUSH))
    for action in ("repair", "retry"):
        with lab.store.transaction("Technician") as tx, pytest.raises(Error, match="operator"):
            cards.command(tx, lab.project, card, action)
    if restart:
        lab.operator("card.restart", card=card, step="develop")
        workspace.clean(lab.store)
    else:
        lab.operator("card.retry", card=card)
    lab.engine.tick()
    developer = lab.active("Developer")
    assert developer["purpose"] == "task"
    assert developer["context"]["recovery"] == {PR: dict(recorded=HEAD, observed=PUSH)}
    assert "provider rejection" in lab.trace[-1]["prompt"]
    if not restart:
        assert "Fix the release build." in lab.trace[-1]["prompt"]
    lab.act("Developer", links=LINKS)
    with lab.store.transaction(read=True) as tx:
        assert tx.run(developer["id"])["metrics"]["delivery_heads"] == {PR: PUSH}
    assert lab.active("Reviewer")["context"]["fresh_review"]
    lab.act("Reviewer", "accept")
    review = lab.active("Reviewer")
    assert "signed Reviewer" in review["context"]["previous_error"]
    pull = lab.forge.pulls[PR]
    pull["head"]["sha"] = "c" * 40
    lab.forge.report(review, head="c" * 40)
    lab.act("Reviewer", "accept")
    review = lab.active("Reviewer")
    assert "new Developer handoff" in review["context"]["previous_error"]
    pull["head"]["sha"] = PUSH
    lab.forge.report(review, head=PUSH)
    lab.act("Reviewer", "accept")
    assert lab.board()[card]["phase"] == "approval"
    pull["head"]["sha"] = "c" * 40
    lab.forge.approve(head="c" * 40)
    with pytest.raises(InvalidAgreement, match="new Developer handoff"):
        lab.tool("confirm", card=card)
    pull["head"]["sha"] = PUSH
    lab.forge.approve(head=PUSH)
    assert lab.tool("confirm", card=card)["pulls"][PR]["head"] == PUSH
    Manager(lab.store, lab.project, lab.forge).preflight(lab.board()[card])


def test_rejection_survives_github_outage_and_review_only_restart(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    card = rejected_rework(lab, monkeypatch, unavailable=True)
    assert "comparison unavailable" in lab.board()[card]["reason"]
    with pytest.raises(Error, match="new Developer handoff"):
        lab.operator("card.restart", card=card, step="review")
    assert lab.board()[card]["phase"] == "stalled"
    lab.operator("card.retry", card=card)
    lab.engine.tick()
    assert lab.active("Developer")["context"]["recovery"] == {}


def test_compare_only_current_links_with_verified_delivery_heads(tmp_path):
    lab = Lab(tmp_path)
    intake(lab)
    lab.forge.publish(lab.active("Developer"))
    other = PR + "1"
    lab.forge.publish(lab.active("Developer"), url=other)
    lab.act("Developer", links={**LINKS, "delivery-2": other})
    lab.act("Reviewer", "decline", reason="Please revise.")
    run = lab.active("Developer")
    manager = Manager(lab.store, lab.project, lab.forge)
    run["context"]["links"].update(feedback=PR + "9#issuecomment-1")
    assert manager.changed_heads(run, lambda: None) == {}
    for pull in lab.forge.pulls.values():
        pull["head"]["sha"] = PUSH
    lab.forge.pulls[other]["body"] = ISSUE + "9"
    assert manager.changed_heads(run, lambda: None) == {PR: dict(recorded=HEAD, observed=PUSH)}
    assert manager.changed_heads(dict(run, generation=2), lambda: None) == {}
    lab.forge.pulls[PR]["state"] = "closed"
    assert manager.changed_heads(run, lambda: None) == {}
