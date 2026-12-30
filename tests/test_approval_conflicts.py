"""Delivery decisions against disposable Git origins, before queue admission."""

import pytest

from galere import workspace
from galere.github import InvalidAgreement, Unavailable
from galere.manager import Manager
from galere.merge_git import Candidate

from .fake import ISSUE, PR, Lab, item
from .queue_fixture import GENERATOR, REPO, SECOND, Repo, resource
from .test_manager import OTHER, intake
from .test_steps import defaults


def review(tmp_path, monkeypatch, repo, *, second=False, cfg=None):
    name, url = (SECOND, OTHER) if second else (REPO, PR)
    resources = [resource(name, generators={"build": GENERATOR}, checks=[GENERATOR])]
    if second:
        resources.insert(0, resource())
    lab = Lab(tmp_path / "lab", **{**(cfg or {}), "resources": resources})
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
    if lab.board()[card]["phase"] == "approval":
        return lab, card, pull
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
    # The PR still advertises the previously checked destination.
    lab.forge.targets[SECOND] = repo.tip()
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
        lab.t += 10
        lab.reconcile_sources()
        for project_id in ("", lab.project):
            stats = lab.service.read(
                "stats", dict(project=project_id, start=lab.now() - 1, end=lab.now() + 1)
            )
            (move,) = stats["timeline"]
            assert move["details"]["result"] == "revise"
            assert move["initiator"] == move["actor"] == "GitHubManager"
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


@pytest.mark.parametrize("path", ["output.txt", "src.txt"])
@pytest.mark.parametrize("refresh", [False, True])
def test_confirm_with_lagging_pr_base(tmp_path, monkeypatch, path, refresh):
    repo = Repo(tmp_path / "repo", conflict=path)
    lab, card, pull = review(tmp_path, monkeypatch, repo)
    lab.act("Reviewer", "accept")
    lab.forge.approve(head=repo.head)
    pull.update(mergeable=False, mergeable_state="dirty")
    pull["base"]["sha"] = repo.git("-C", "src", "rev-parse", "main^")
    original = Candidate.inspect

    def inspect(candidate, base, head):
        if refresh:
            pull["base"]["sha"] = repo.base
        return original(candidate, base, head)

    monkeypatch.setattr(Candidate, "inspect", inspect)
    if path == "src.txt":
        with pytest.raises(InvalidAgreement, match="Source conflicts in src.txt"):
            lab.tool("confirm", card=card)
        row = lab.board()[card]
        assert row["node"] == "develop" and not row["acceptance"]
        assert repo.base in row["reason"]
    else:
        lab.tool("confirm", card=card)
        assert lab.board()[card]["node"] == "merge"
        with lab.store.transaction(read=True) as tx:
            assert tx.option("checked-merge-" + card, {})[PR] == ["main", repo.base, repo.head]


@pytest.mark.parametrize("race", ["head", "target", "title", "body", "retarget", "parent", "hold", "access"])
def test_do_not_act_on_obsolete_or_incomplete_conflict_evidence(tmp_path, monkeypatch, race):
    repo = Repo(tmp_path / "repo", conflict="src.txt")
    lab, card, pull = review(tmp_path, monkeypatch, repo)
    lab.act("Reviewer", "accept")
    pull.update(mergeable=False)
    if race == "parent":
        pull["base"]["ref"] = "parent"
    original = Candidate.inspect

    def change(*args):
        if race == "head":
            pull["head"]["sha"] = "c" * 40
        elif race == "target":
            lab.forge.targets[REPO] = "d" * 40
        elif race in {"title", "body"}:
            pull[race] = "Different task"
        elif race == "retarget":
            pull["base"]["ref"] = "release"
        elif race == "parent":
            pull["base"]["sha"] = "e" * 40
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


@pytest.mark.parametrize("automatic", [False, True])
@pytest.mark.parametrize("change", ["unchanged", "resolved", "introduced"])
def test_check_the_live_destination_after_intervening_steps(tmp_path, monkeypatch, automatic, change):
    cfg = defaults()
    cfg["workers"]["Tester"] = {"role": "Custom", "prompt": "Run the benchmark."}
    cfg["steps"]["test"] = {
        "worker": "Tester",
        "prompt": "Test. {{choices}}",
        "choices": {"ready": {"prompt": "Tests passed."}},
    }
    states = cfg["pipelines"]["develop"]["states"]
    states["review"]["on"]["accept"] = {"to": "test"}
    states["test"] = {"step": "test", "on": {"ready": {"to": "decision"}}}
    if automatic:
        states["test"]["on"]["ready"] = {"to": "check"}
        states["check"] = {
            "operation": "prerequisites",
            "on": {"satisfied": {"to": "decision"}, "pending": {"wait": "event"}},
        }
    repo = Repo(tmp_path / "repo", conflict="src.txt")
    lab, card, pull = review(tmp_path, monkeypatch, repo, cfg=cfg)
    if change == "introduced":
        pull["base"]["sha"] = lab.forge.targets[REPO] = repo.git("-C", "src", "rev-parse", "main^")
    pull.update(mergeable=change == "introduced")
    lab.t += 10
    lab.act("Reviewer", "accept")
    tester = lab.active("Tester")
    lab.t += 10
    if automatic:
        lab.reply(tester["request"])
        lab.engine.reconcile()
        assert lab.board()[card]["node"] == "check"
        lab.boot()
    if change == "resolved":
        repo.commit({"src.txt": "right"})
        repo.git("-C", "src", "push", repo.url, "main")
    pull["base"]["sha"] = lab.forge.targets[REPO] = repo.tip()
    pull.update(mergeable=False)
    if automatic:
        lab.t += 10
        lab.engine.tick()
    else:
        lab.act("Tester")
    row = lab.board()[card]
    if change == "resolved":
        assert pending(lab, card) and row["node"] == "decision"
    else:
        assert not pending(lab, card) and row["node"] == "develop"
        assert repo.tip() in row["reason"] and "src.txt" in row["reason"]

    expected = [("check" if automatic else "test", "decision", "scheduler" if automatic else "Tester")]
    if change != "resolved":
        expected.append(("decision", "develop", "scheduler"))
    for project in ("", lab.project):
        stats = lab.service.read("stats", dict(project=project, start=lab.now() - 1, end=lab.now() + 1))
        moves = [e for e in stats["timeline"] if e["kind"] == "status"]
        assert [(e["details"]["step"], e["details"]["state"], e["initiator"]) for e in moves] == expected
        assert all(e["at"] == lab.now() and e["actor"] == "scheduler" for e in moves)


@pytest.mark.parametrize("same_head", [False, True])
def test_direct_decision_requires_new_consent_without_adding_a_reviewer(tmp_path, monkeypatch, same_head):
    cfg = defaults()
    states = cfg["pipelines"]["develop"]["states"]
    del states["review"]
    states["develop"]["on"]["ready"] = {"to": "decision"}
    repo = Repo(tmp_path / "repo", conflict="src.txt")
    lab, card, pull = review(tmp_path, monkeypatch, repo, cfg=cfg)
    consent = ISSUE + "#issuecomment-42"
    lab.forge.issues[ISSUE]["comments_log"].append(item("operator", consent, "Approved"))
    lab.forge.approve(head=repo.head)
    pull.update(mergeable=False)
    lab.reconcile_sources()
    assert lab.board()[card]["node"] == "develop" and not pending(lab, card)
    lab.engine.tick()
    if same_head:
        repo.commit({"src.txt": "right"})
        repo.git("-C", "src", "push", repo.url, "main")
        pull["base"]["sha"] = lab.forge.targets[REPO] = repo.tip()
    else:
        repo.git("-C", "src", "switch", "feature")
        pull["head"]["sha"] = repo.commit({"src.txt": "left"})
        repo.git("-C", "src", "push", repo.url, "feature")
    pull.update(mergeable=True)
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    assert pending(lab, card)
    with pytest.raises(InvalidAgreement, match="fresh operator approval"):
        lab.tool("confirm", card=card, comment=consent)
    with pytest.raises(InvalidAgreement, match="approval"):
        lab.tool("confirm", card=card)
    lab.forge.approve(head=pull["head"]["sha"])
    proof = lab.tool("confirm", card=card)
    assert proof["pulls"][PR]["head"] == pull["head"]["sha"]
    row = lab.board()[card]
    assert row["node"] == "merge"
    Manager(lab.store, lab.project, lab.forge).preflight(row)


def test_recheck_after_review_reply_is_saved(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo", conflict="src.txt")
    lab, card, pull = review(tmp_path, monkeypatch, repo)
    pull.update(mergeable=False)
    lab.reply(lab.active("Reviewer")["request"], "accept")
    repo.commit({"src.txt": "right"})
    repo.git("-C", "src", "push", repo.url, "main")
    pull["base"]["sha"] = lab.forge.targets[REPO] = repo.tip()
    lab.boot()
    lab.engine.tick()
    assert pending(lab, card) and lab.board()[card]["node"] == "decision"
