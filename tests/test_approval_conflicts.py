"""Delivery decisions against disposable Git origins, before queue admission."""

import pytest

from galere import workspace
from galere.github import InvalidAgreement, Unavailable
from galere.merge_git import Candidate

from .fake import ISSUE, PR, Lab, item
from .queue_fixture import GENERATOR, REPO, SECOND, Repo, resource
from .test_manager import OTHER, intake


def review(tmp_path, monkeypatch, repo, *, second=False):
    name, url = (SECOND, OTHER) if second else (REPO, PR)
    resources = [resource(name, generators={"build": GENERATOR}, checks=[GENERATOR])]
    if second:
        resources.insert(0, resource())
    lab = Lab(tmp_path / "lab", resources=resources)
    card = intake(lab)
    dev = lab.active("Developer")
    lab.forge.grants = {name: "fixture-grant"}
    lab.forge.targets[name] = repo.tip()
    monkeypatch.setattr(workspace, "repository", lambda n: {name: repo.url}[n])
    links = dict(task=ISSUE, delivery=PR)
    if second:
        lab.forge.publish(dev)
        links["delivery-2"] = OTHER
    lab.forge.publish(dev, url=url, head=repo.head)
    pull = lab.forge.pulls[url]
    pull["base"]["sha"] = repo.tip()
    lab.act("Developer", links=links)
    reviewer = lab.active("Reviewer")
    if second:
        lab.forge.report(reviewer)
    lab.forge.report(reviewer, url=url, head=repo.head)
    return lab, card, pull


def pending(lab, card):
    with lab.store.transaction(read=True) as tx:
        return bool(tx.one("SELECT 1 FROM notices WHERE id=? AND resolved IS NULL", "approval-" + card))


def test_destination_advance_turns_generated_conflict_into_mixed_rework(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo", conflict="output.txt")
    repo.git("-C", "src", "switch", "feature")
    repo.head = repo.commit({"src.txt": "right"})
    repo.git("-C", "src", "push", repo.url, "feature")
    repo.git("-C", "src", "switch", "main")
    lab, card, pull = review(tmp_path, monkeypatch, repo, second=True)
    pull.update(mergeable=False, mergeable_state="dirty")
    monkeypatch.setattr(Candidate, "_command", lambda *args: pytest.fail("Only the queue runs commands"))
    lab.act("Reviewer", "accept")
    assert pending(lab, card)
    consent = ISSUE + "#issuecomment-42"
    lab.forge.issues[ISSUE]["comments_log"].append(item("operator", consent, "Approved"))
    lab.reconcile_sources()
    assert lab.board()[card]["phase"] == "approval"
    repo.base = repo.commit({"src.txt": "left"})
    repo.git("-C", "src", "push", repo.url, "main")
    pull["base"]["sha"] = lab.forge.targets[SECOND] = repo.tip()
    lab.reconcile_sources()
    lab.reconcile_sources()
    row = lab.board()[card]
    assert row["node"] == "develop" and not row["acceptance"] and not pending(lab, card)
    assert row["links"] == {"task": ISSUE, "delivery": PR, "delivery-2": OTHER}
    for detail in (OTHER, repo.head, SECOND, "main", repo.base, "src.txt"):
        assert detail in row["reason"]
    assert "output.txt" not in row["reason"]
    assert repo.tip() == repo.base and repo.git("-C", "origin.git", "rev-parse", "feature") == repo.head
    lab.engine.tick()
    assert lab.active("Developer")["context"]["reason"] == row["reason"]
    # A corrected delivery needs a new review and operator decision across the set.
    pull.update(mergeable=True, mergeable_state="clean")
    pull["head"]["sha"] = "a" * 40
    lab.act("Developer", links=row["links"])
    reviewer = lab.active("Reviewer")
    assert reviewer["context"]["fresh_review"]
    lab.forge.report(reviewer)
    lab.forge.report(reviewer, url=OTHER, head=pull["head"]["sha"])
    lab.act("Reviewer", "accept")
    with pytest.raises(InvalidAgreement, match="fresh review"):
        lab.tool("confirm", card=card, comment=consent)


@pytest.mark.parametrize("stage", ["review", "confirm", "scan"])
def test_source_conflict_cannot_reach_the_queue(tmp_path, monkeypatch, stage):
    # The PR itself claims that the conflicted source is generated.
    repo = Repo(tmp_path / "repo", conflict="src.txt", attributes=False)
    lab, card, pull = review(tmp_path, monkeypatch, repo)
    if stage != "review":
        lab.act("Reviewer", "accept")
        assert pending(lab, card)
    pull.update(mergeable=None, mergeable_state="dirty")
    if stage == "review":
        lab.act("Reviewer", "accept")
    elif stage == "confirm":
        lab.forge.approve(head=repo.head)
        with pytest.raises(InvalidAgreement, match="src.txt"):
            lab.tool("confirm", card=card)
    else:
        lab.operator("card.park", card=card)
        lab.reconcile_sources()
        assert lab.board()[card]["phase"] == "approval"
        lab.operator("card.unpark", card=card)
        lab.reconcile_sources()
    row = lab.board()[card]
    assert row["node"] == "develop" and not pending(lab, card)
    assert "Source conflicts in src.txt" in row["reason"] and not row["acceptance"]
    assert not any(e["operation"] == "merge.start" for e in lab.trace)


@pytest.mark.parametrize("path", [None, "output.txt"])
def test_dirty_hint_alone_preserves_normal_approval(tmp_path, monkeypatch, path):
    repo = Repo(tmp_path / "repo", conflict=path)
    lab, card, pull = review(tmp_path, monkeypatch, repo)
    lab.act("Reviewer", "accept")
    pull.update(mergeable=False)
    lab.reconcile_sources()
    assert pending(lab, card)
    monkeypatch.setattr(Candidate, "inspect", lambda *args: pytest.fail("Already checked these revisions"))
    lab.forge.approve(head=repo.head)
    lab.tool("confirm", card=card)
    lab.engine.tick()
    assert lab.active("Merge queue")["context"]["evidence"]["pulls"][PR]["head"] == repo.head


@pytest.mark.parametrize("race", ["head", "target", "hold", "access"])
def test_do_not_act_on_obsolete_or_incomplete_conflict_evidence(tmp_path, monkeypatch, race):
    repo = Repo(tmp_path / "repo", conflict="src.txt")
    lab, card, pull = review(tmp_path, monkeypatch, repo)
    lab.act("Reviewer", "accept")
    pull.update(mergeable=False)
    original = Candidate.inspect

    def change(*args):
        if race == "head":
            pull["head"]["sha"] = "c" * 40
        elif race == "target":
            lab.forge.targets[REPO] = "d" * 40
        elif race == "hold":
            lab.operator("card.park", card=card)
        return original(*args)

    if race == "access":
        lab.forge.grants.clear()
    monkeypatch.setattr(Candidate, "inspect", change)
    lab.reconcile_sources()
    assert lab.board()[card]["phase"] == "approval"
    if race == "access":
        lab.forge.approve(head=repo.head)
        with pytest.raises(Unavailable):
            lab.tool("confirm", card=card)
        assert not lab.board()[card]["acceptance"]


def test_stacked_pr_uses_the_final_destination_after_its_parent_lands(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo", conflict="src.txt")
    lab, card, pull = review(tmp_path, monkeypatch, repo)
    parent = repo.git("-C", "src", "rev-parse", "feature^")
    pull["base"].update(ref="parent", sha=parent)
    pull.update(mergeable=False)
    lab.act("Reviewer", "accept")
    assert pending(lab, card)
    # GitHub reports the merge against parent as clean, but main has since diverged.
    lab.forge.advances.add((REPO, parent, repo.base))
    pull.update(mergeable=True)
    lab.reconcile_sources()
    row = lab.board()[card]
    assert row["node"] == "develop" and "main " + repo.base in row["reason"]
    assert pull["base"]["ref"] == "parent"
