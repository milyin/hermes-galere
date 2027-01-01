"""Delivery decisions against disposable Git origins, before queue admission."""

from unittest.mock import Mock

import pytest

from galere import channel, prompts, workspace
from galere.github import GitHub, InvalidAgreement, Unavailable
from galere.manager import Manager
from galere.merge_git import Candidate

from .fake import ISSUE, PR, Lab, item
from .queue_fixture import GENERATOR, REPO, SECOND, Repo, resource
from .test_cards import change
from .test_forum import registered_error
from .test_manager import OTHER, intake, self_authored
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


def manager_turn(lab, monkeypatch, *keys):
    def edit(version):
        change(lab, lambda cfg: cfg["prompt_templates"].update({key: version + " " + key for key in keys}))

    edit("Reserved")
    lab.operator("forum.create", body="@GitHubManager verify")
    lab.engine.deliver_forum()
    run = lab.active("GitHubManager")
    edit("Interactive")
    monkeypatch.setenv("GALERE_STAFF_RUN", run["id"])
    lab.service.github = None
    return run, registered_error(lab, lab.profile)


@pytest.mark.parametrize("reserved", [True, False])
def test_manager_socket_conflict_guidance_and_worker_correction(tmp_path, monkeypatch, reserved):
    repo = Repo(tmp_path / "repo", conflict="src.txt")
    if reserved:
        paths = [f"configuration_section_{i:02d}_defaults.yaml" for i in range(1, 12)]
        for branch in ("feature", "main"):
            repo.git("-C", "src", "switch", branch)
            sha = repo.commit(dict.fromkeys(paths, branch))
            if branch == "feature":
                repo.head = sha
            repo.git("-C", "src", "push", repo.url, branch)
    lab, card, pull = review(tmp_path, monkeypatch, repo)
    lab.act("Reviewer", "accept")
    pull.update(mergeable=False)
    lab.forge.approve(head=repo.head)
    run, error = manager_turn(lab, monkeypatch, "github_verify", "github_conflict")
    if not reserved:
        monkeypatch.delenv("GALERE_STAFF_RUN")
    version = "Reserved" if reserved else "Interactive"
    with channel.serve(lab.store, run, Manager(lab.store, lab.project, lab.forge)):
        grants = lab.forge.grants
        lab.forge.grants = {}
        unavailable = error("confirm", card=card)
        assert "Could not check the delivery" in unavailable and version + " github_verify" in unavailable
        assert pending(lab, card)
        lab.forge.grants = grants
        conflict = error("confirm", card=card)
    for fact in (
        PR,
        repo.head,
        repo.tip(),
        "main",
        "src.txt",
        "Returned for revision.",
        version + " github_conflict",
    ):
        assert fact in conflict
    if reserved:
        assert len(conflict) > 500 and paths[-1] in conflict
    assert "Update the delivery branch" not in conflict and "fixture-grant" not in conflict
    assert lab.board()[card]["node"] == "develop" and not pending(lab, card)
    lab.engine.dispatch()
    correction = prompts.worker(lab.active("Developer"), "", [])
    assert "Update the delivery branch" in correction and "github_conflict" not in correction


def test_manager_socket_refusals_keep_status_and_reserved_guidance(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    card, pull, old = self_authored(lab)
    pull["comments_log"].append(item("operator", PR + "#issuecomment-4", "Wait"))
    run, error = manager_turn(
        lab,
        monkeypatch,
        "github_latest_approval",
        "github_permissions",
        "github_rate_limit",
        "github_throttled",
    )
    manager = Manager(lab.store, lab.project, lab.forge)
    client = Mock()
    github = GitHub(manager.cfg, {REPO: "fixture-grant"}, client=client)
    with channel.serve(lab.store, run, manager):
        for version in ("Reserved", "Interactive"):
            manager.gh = lab.forge
            assert error("confirm", card=card, comment=old["html_url"]) == version + " github_latest_approval"
            assert pending(lab, card) and not lab.board()[card]["acceptance"]
            manager.gh = github
            for status, key in [(403, "github_permissions"), (429, "github_rate_limit")]:
                client.request.return_value = Mock(status_code=status, headers={}, text="private response")
                message = error("intake", issue=ISSUE + "0")
                assert (
                    message
                    == f"GitHub returned {status} for GET /repos/demo/project/issues/10. {version} {key}"
                )
            client.request.return_value = Mock(status_code=403, headers={"retry-after": "5"})
            assert (
                error("intake", issue=ISSUE + "0")
                == "GitHub rate limit reached. " + version + " github_throttled"
            )
            monkeypatch.delenv("GALERE_STAFF_RUN", raising=False)


def test_scheduled_repository_guidance_preserves_scope(tmp_path, monkeypatch):
    lab = Lab(tmp_path, schedules={"intake": dict(agent="GitHubManager", cron="* * * * *")})
    lab.service.github = None

    def policy(cfg):
        cfg["base_prompts"]["GitHubManager"] = "Edited manager plan"
        cfg["prompt_templates"].update(github_repository="Edit resources.", github_grant="Check run scope.")

    for minute in (1, 2):
        lab.t = minute * 60
        lab.engine.tick()
        run = lab.active("GitHubManager")
        if minute == 1:
            change(lab, policy)
        monkeypatch.setenv("GALERE_STAFF_RUN", run["id"])
        error = registered_error(lab, lab.profile)
        manager = Manager(lab.store, lab.project, lab.forge)
        client = Mock()
        manager.gh = GitHub(manager.cfg, {}, client=client)
        with channel.serve(lab.store, run, manager):
            absent = error("intake", issue="https://github.com/demo/workspace/issues/1")
            missing = error("intake", issue=ISSUE)
        assert "demo/workspace is outside this project. Installation access is unverified." in absent
        assert "no scoped grant for demo/project. Installation access is unverified." in missing
        assert ("Find installation" in absent) == (minute == 1)
        assert ("Edit resources." in absent) == (minute == 2)
        assert ("Check run scope." in missing) == (minute == 2)
        assert not lab.board()
        client.request.assert_not_called()
        lab.act("GitHubManager")


@pytest.mark.parametrize("key", ["github_targets", "github_child"])
def test_manager_socket_reassessment_keeps_evidence(tmp_path, monkeypatch, key):
    from . import test_planning as planning

    lab, card, _, _ = planning.candidate(tmp_path)
    planning.approve(lab, card)
    run, error = manager_turn(lab, monkeypatch, key)
    if key == "github_targets":
        lab.forge.targets[REPO] = "2" * 40
        fact = "The integrated revision changed."
    else:
        lab.forge.issues[planning.CHILD]["state"] = "open"
        fact = "A required task is still open. " + planning.CHILD
    with channel.serve(lab.store, run, Manager(lab.store, lab.project, lab.forge)):
        for version in ("Reserved", "Interactive"):
            assert error("confirm", card=card, comment=planning.DECISION) == f"{fact} {version} {key}"
            assert not lab.board()[card]["acceptance"]
            monkeypatch.delenv("GALERE_STAFF_RUN", raising=False)


def test_manager_renewal_uses_reviewed_guidance_and_preserves_a_hold(tmp_path, monkeypatch):
    from .test_approval_evidence import fresh_review, old_approval, renew
    from .test_completion import Landing, events
    from .test_intake import RESOURCES

    lab = Lab(tmp_path, resources=RESOURCES)
    card, child = old_approval(lab, "landed")
    assert "renew_review=true" in lab.tool("help")["actions"]["confirm"]
    run, error = manager_turn(
        lab,
        monkeypatch,
        "github_help_confirm",
        "github_renew_review",
        "github_missing_scope",
        "github_scope_reply",
    )
    lab.boot()
    lab.service.github = None
    with channel.serve(lab.store, run, Landing(lab).manager):
        for version in ("Reserved", "Interactive"):
            assert lab.tool("help")["actions"]["confirm"] == version + " github_help_confirm"
            assert error("close", card=card) == f"Missing approved scope. {version} github_missing_scope"
            assert (
                error("confirm", card=card)
                == f"Missing independent review evidence. {version} github_renew_review"
            )
            monkeypatch.delenv("GALERE_STAFF_RUN", raising=False)
    lab.service.github = lab.forge
    lab.act("GitHubManager")
    fresh_review(lab, card)
    landing = Landing(lab)
    note = renew(lab, landing.manager, card)
    note["body"] += "."
    assert registered_error(lab, lab.profile)("confirm", card=card, comment=note["html_url"]).endswith(
        "Interactive github_scope_reply"
    )
    lab.forge.issues[ISSUE]["comments_log"].append(item("operator", ISSUE + "#issuecomment-82", "Hold"))
    with pytest.raises(InvalidAgreement):
        lab.tool("confirm", card=card)
    assert not events(lab, card, "approval.scope") and not landing.writes
    assert lab.board()[child]["waiting"] == [card]


def test_manager_edited_report_guidance_and_reconciliation(tmp_path, monkeypatch):
    from . import test_reports

    lab = Lab(tmp_path)
    card = test_reports.start(lab)
    test_reports.propose(lab)
    consent = test_reports.reply(lab)
    run, error = manager_turn(lab, monkeypatch, "github_decide_again")
    lab.forge.issues[ISSUE]["comments_log"][0]["body"] = (
        "Changed evidence\n" + lab.forge.issues[ISSUE]["comments_log"][0]["body"]
    )
    manager = Manager(lab.store, lab.project, lab.forge)
    fact = "The report or proposal changed, or the task was edited."
    with channel.serve(lab.store, run, manager):
        for version in ("Reserved", "Interactive"):
            assert error("confirm", card=card, comment=consent) == f"{fact} {version} github_decide_again"
            monkeypatch.delenv("GALERE_STAFF_RUN", raising=False)
    manager.reconcile()
    row = lab.board()[card]
    assert row["phase"] == "report_review" and row["reason"] == fact and not row["acceptance"]
