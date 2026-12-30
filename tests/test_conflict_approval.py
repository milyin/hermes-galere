"""Only a fresh independent review can preserve consent across queue conflict resolution."""

import json
import subprocess

import pytest

from galere import prompts, protocol, workspace
from galere.github import InvalidAgreement
from galere.manager import Manager
from galere.scheduler import complete
from galere.store import encode

from .fake import HEAD, ISSUE, PR, Lab, item
from .queue_fixture import Repo, integration_lab
from .test_approval_conflicts import pending
from .test_manager import deliver, operator_comment, republish
from .test_steps import defaults

FIX = "b" * 40


def test_queue_tests_and_lands_only_the_reviewed_resolution(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo", conflict="src.txt")
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo)
    original = lab.board()[card]["acceptance"]["pulls"][PR]
    result, log = run()
    assert result["result"] == "decline", log
    assert not lab.board()[card]["acceptance"] and not lab.forge.writes
    lab.boot()
    lab.engine.dispatch()
    repo.git("-C", "src", "switch", "feature")
    repo.git("-C", "src", "merge", "--no-edit", "-X", "ours", "main")
    repo.git("-C", "src", "push", repo.url, "feature")
    repo.head = repo.git("-C", "src", "rev-parse", "HEAD")
    repo.git("-C", "src", "switch", "main")
    lab.forge.pulls[PR]["draft"] = False
    Manager(lab.store, lab.project, lab.forge).before_delivery(lab.active("Developer"), lambda: None)
    assert lab.forge.pulls[PR]["draft"]
    republish(lab, repo.head)
    review = lab.active("Reviewer")
    prompt = prompts.worker(review, "", [])
    for value in ("keep_approval", original["head"], repo.base, repo.head, PR):
        assert value in prompt
    lab.act("Reviewer", "accept", keep_approval=True)
    retry = lab.active("Reviewer")
    assert "signed Reviewer" in retry["context"]["previous_error"]
    lab.forge.report(retry, head=repo.head)
    lab.reply(retry["request"], "accept", keep_approval=True)
    lab.engine.reconcile()
    row = lab.board()[card]
    assert row["node"] == "merge" and not pending(lab, card)
    record = row["acceptance"]["pulls"][PR]
    assert record["approval"] == original["approval"]
    assert record["approved_head"] == original["head"] != record["head"] == repo.head
    lab.boot()
    result, log = run()
    assert result["result"] == "ready", log
    assert not lab.forge.pulls[PR]["draft"]
    assert repo.landed(repo.head) and len(lab.forge.writes) == 1
    assert lab.tool("close", card=card)


def return_conflict(lab):
    request = lab.active("Merge queue")["request"]
    lab.pending.pop(request)
    complete(lab.store, request, metrics=dict(merge_result="decline", conflict=dict(url=PR, base="c" * 40)))
    lab.engine.tick()


def returned(lab, approval="review", *, draft=False):
    card = deliver(lab)
    if "Tester" in [run["worker"] for run in lab.pending.values()]:
        lab.act("Tester")
    pull = lab.forge.pulls[PR]
    if approval == "review":
        lab.forge.approve()
        comment = None
    elif approval == "issue":
        comment = ISSUE + "#issuecomment-42"
        lab.forge.issues[ISSUE]["comments_log"].append(item("operator", comment, "Approved"))
    else:
        comment = operator_comment(pull, PR)["html_url"]
    lab.tool("confirm", card=card, comment=comment)
    lab.engine.tick()
    return_conflict(lab)
    if draft:
        pull["draft"] = True
    pull["head"]["pushed_at"] = "2026-03-01T11:00:00Z"
    republish(lab, FIX)
    lab.forge.report(lab.active("Reviewer"), head=FIX)
    return card, pull


@pytest.mark.parametrize("change", ["title", "push", "withdraw"])
def test_retained_draft_promotion_requires_current_evidence(tmp_path, change):
    lab = Lab(tmp_path)
    card, pull = returned(lab, draft=True)
    lab.act("Reviewer", "accept", keep_approval=True)
    row = lab.board()[card]
    manager = Manager(lab.store, lab.project, lab.forge)
    with pytest.raises(InvalidAgreement):
        manager.preflight(row)
    assert manager.preflight(row, retained_drafts=True)[PR]["draft"]
    if change == "title":
        pull["title"] += " Updated"
    elif change == "push":
        pull["head"]["pushed_at"] = "2026-03-01T12:00:00Z"
    else:
        pull["reviews"][0]["state"] = "DISMISSED"
    with pytest.raises(InvalidAgreement):
        manager.preflight(row, retained_drafts=True)
    assert pull["draft"]


@pytest.mark.parametrize("choice", [{}, {"keep_approval": False}])
def test_ordinary_acceptance_still_requires_fresh_consent(tmp_path, choice):
    lab = Lab(tmp_path)
    card, pull = returned(lab, "issue")
    lab.act("Reviewer", "accept", **choice)
    assert pending(lab, card) and not lab.board()[card]["acceptance"]
    with pytest.raises(InvalidAgreement, match="fresh review"):
        lab.tool("confirm", card=card, comment=ISSUE + "#issuecomment-42")
    lab.forge.approve(head=FIX)
    lab.tool("confirm", card=card)


@pytest.mark.parametrize("approval", ["review", "issue", "own"])
def test_operator_consent_and_correction_are_independently_rechecked(tmp_path, approval):
    lab = Lab(tmp_path)
    card, pull = returned(lab, approval)
    lab.act("Reviewer", "accept", keep_approval=True)
    merge = lab.active("Merge queue")
    manager = Manager(lab.store, lab.project, lab.forge)
    row = lab.board()[card]
    manager.preflight(row)
    pull["head"]["sha"] = HEAD
    with pytest.raises(InvalidAgreement):
        manager.preflight(row)
    pull["head"]["sha"] = FIX
    lab.forge.merge(merge, head=FIX)
    lab.act("Merge queue")
    if approval == "own":
        next(n for n in pull["comments_log"] if n["user"]["login"] == "OPERATOR")["body"] = "Wait"
    elif approval == "issue":
        lab.forge.issues[ISSUE]["comments_log"][0]["body"] = "Wait"
    else:
        pull["reviews"][0]["state"] = "DISMISSED"
    with pytest.raises(InvalidAgreement):
        lab.tool("close", card=card)
    assert lab.forge.issues[ISSUE]["state"] == "open"


@pytest.mark.parametrize("change", ["operator", "review", "push", "base", "late_push"])
def test_stale_review_cannot_carry_approval_into_queue(tmp_path, change):
    lab = Lab(tmp_path)
    card, pull = returned(lab)
    request = lab.active("Reviewer")["request"]
    if change == "push":
        pull["head"]["sha"] = "d" * 40
        lab.forge.report(lab.active("Reviewer"), head="d" * 40)
    lab.reply(request, "accept", keep_approval=True)
    if change == "operator":
        lab.forge.issues[ISSUE]["comments_log"].append(item("operator", ISSUE + "#issuecomment-1", "Wait"))
    elif change == "review":
        pull["comments_log"][-1]["body"] += " withdrawn"
    elif change == "base":
        pull["base"]["ref"] = "different"
    elif change == "late_push":
        pull["head"]["sha"] = "d" * 40
    lab.engine.tick()
    assert pending(lab, card) and not lab.board()[card]["acceptance"]


def test_failed_checks_cannot_offer_retention_even_if_output_mentions_a_conflict(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    lab.forge.approve()
    lab.tool("confirm", card=card)
    lab.engine.tick()
    lab.act("Merge queue", "decline", reason="Source conflicts in src.txt")
    republish(lab, FIX)
    review = lab.active("Reviewer")
    assert "keep_approval" not in str(protocol.schema(review))
    assert "keep_approval" not in lab.trace[-1]["prompt"]


def test_only_positive_review_can_preserve_consent_and_decline_ends_the_offer(tmp_path):
    lab = Lab(tmp_path)
    card, pull = returned(lab)
    review = lab.active("Reviewer")
    for status, value in (("accept", "true"), ("decline", True), ("blocked", True)):
        with pytest.raises(protocol.InvalidReply):
            protocol.decode(
                encode(dict(request=review["request"], status=status, keep_approval=value, reason="test")),
                review,
            )
    lab.act("Reviewer", "decline")
    republish(lab, FIX)
    assert "keep_approval" not in str(protocol.schema(lab.active("Reviewer")))
    lab.forge.report(lab.active("Reviewer"), head=FIX)
    lab.act("Reviewer", "accept")
    assert pending(lab, card)


@pytest.mark.parametrize("change", ["unchanged", "changed", "omitted"])
def test_other_deliveries_must_be_unchanged_and_freshly_reviewed(tmp_path, change):
    lab = Lab(tmp_path)
    other = PR + "1"
    card = deliver(lab, (PR, other))
    for url in (PR, other):
        lab.forge.pulls[url]["head"]["pushed_at"] = "2026-03-01T09:00:00Z"
    lab.forge.approve()
    lab.forge.approve(url=other)
    lab.tool("confirm", card=card)
    lab.engine.tick()
    return_conflict(lab)
    lab.forge.pulls[PR]["head"].update(sha=FIX, pushed_at="2026-03-01T11:00:00Z")
    links = dict(task=ISSUE, delivery=PR)
    if change != "omitted":
        links["delivery-2"] = other
    if change == "changed":
        lab.forge.pulls[other]["head"]["sha"] = FIX
    lab.act("Developer", links=links)
    review = lab.active("Reviewer")
    if change != "unchanged":
        assert "keep_approval" not in str(protocol.schema(review))
        return
    lab.forge.report(review, head=FIX)
    lab.act("Reviewer", "accept", keep_approval=True)
    lab.forge.report(lab.active("Reviewer"), url=other)
    lab.act("Reviewer", "accept", keep_approval=True)
    proof = lab.active("Merge queue")["context"]["evidence"]
    assert {url: record["head"] for url, record in proof["pulls"].items()} == {PR: FIX, other: HEAD}


def with_tester(tmp_path, automatic):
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
    return Lab(tmp_path, **cfg)


@pytest.mark.parametrize("automatic", [True, False])
def test_extra_steps_still_run_and_recheck_approval_at_the_decision(tmp_path, automatic):
    lab = with_tester(tmp_path, automatic)
    card, pull = returned(lab)
    lab.act("Reviewer", "accept", keep_approval=True)
    assert not lab.board()[card]["acceptance"]
    lab.boot()
    if not automatic:
        pull["reviews"][0]["state"] = "DISMISSED"
    lab.t += 10
    lab.act("Tester")
    if automatic:
        assert lab.active("Merge queue")["context"]["evidence"]["pulls"][PR]["head"] == FIX
        for project in ("", lab.project):
            stats = lab.service.read("stats", dict(project=project, start=lab.now() - 1, end=lab.now() + 1))
            moves = [e for e in stats["timeline"] if e["kind"] == "status"]
            assert [(e["details"]["step"], e["details"]["state"], e["initiator"]) for e in moves] == [
                ("test", "check", "Tester"),
                ("check", "decision", "scheduler"),
                ("decision", "merge", "scheduler"),
            ]
    else:
        assert pending(lab, card) and not lab.board()[card]["acceptance"]


def review_plan(lab):
    prompt = prompts.worker(lab.active("Reviewer"), "", [])
    return next(json.loads(line) for line in prompt.splitlines() if '"corrected":' in line)


def second_correction(lab, approval):
    card, pull = returned(lab, approval)
    first_review = pull["comments_log"][-1]
    lab.act("Reviewer", "accept", keep_approval=True)
    return_conflict(lab)
    republish(lab, "d" * 40)
    lab.forge.report(lab.active("Reviewer"), head="d" * 40)
    return card, first_review


def test_second_conflict_compares_the_full_correction_to_the_operator_approved_head(tmp_path):
    lab = Lab(tmp_path)
    card, _ = second_correction(lab, "review")
    plan = review_plan(lab)
    assert plan["approved"] == {PR: HEAD}
    assert plan["previous"] == {PR: FIX}
    assert plan["corrected"] == {PR: "d" * 40}
    lab.act("Reviewer", "accept", keep_approval=True)
    lab.forge.merge(lab.active("Merge queue"), head="d" * 40)
    lab.act("Merge queue")
    assert lab.tool("close", card=card)


@pytest.mark.parametrize("approval", ["review", "issue", "own"])
def test_second_conflict_still_checks_the_first_signed_correction(tmp_path, approval):
    lab = Lab(tmp_path)
    card, first_review = second_correction(lab, approval)
    lab.act("Reviewer", "accept", keep_approval=True)
    manager = Manager(lab.store, lab.project, lab.forge)
    row = lab.board()[card]
    manager.preflight(row)
    original = first_review["body"]
    first_review["body"] += " withdrawn"
    with pytest.raises(InvalidAgreement):
        manager.preflight(row)
    first_review["body"] = original
    lab.forge.merge(lab.active("Merge queue"), head="d" * 40)
    lab.act("Merge queue")
    first_review["body"] += " withdrawn"
    with pytest.raises(InvalidAgreement):
        lab.tool("close", card=card)
    assert lab.forge.issues[ISSUE]["state"] == "open"


def test_stacked_conflict_can_be_reproduced_from_both_handoffs(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo")
    repo.base = repo.commit({"src.txt": "target"})
    repo.git("-C", "src", "switch", "-c", "child", "feature")
    child = repo.commit({"src.txt": "child"})
    repo.git("-C", "src", "push", repo.url, "main", "child")
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo, child=child)
    result, log = run()
    assert result["result"] == "decline" and not lab.forge.writes, log
    lab.engine.dispatch()
    developer = prompts.worker(lab.active("Developer"), "", [])
    repo.git("-C", "src", "merge", "--no-edit", "-X", "ours", "main")
    repo.git("-C", "src", "push", repo.url, "child")
    lab.forge.pulls[PR + "1"]["head"]["sha"] = repo.git("-C", "src", "rev-parse", "child")
    lab.act("Developer", links=lab.board()[card]["links"])
    assert repo.base in developer and child in developer and repo.head in developer
    plan = review_plan(lab)
    assert plan["base"] == repo.base and plan["preceding_heads"] == [repo.head]
    repo.git("clone", "--no-local", repo.url, "independent")

    def git(*args):
        return repo.git(
            "-C", "independent", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args
        )

    git("switch", "--detach", plan["base"])
    for head in plan["preceding_heads"]:
        git("merge", "--no-ff", "--no-edit", head)
    with pytest.raises(subprocess.CalledProcessError):
        git("merge", "--no-commit", plan["previous"][PR + "1"])
    assert git("diff", "--name-only", "--diff-filter=U") == "src.txt"


@pytest.mark.parametrize("changed", [False, True])
@pytest.mark.parametrize("automatic", [False, True])
def test_workspace_retry_preserves_only_the_dispatched_correction(tmp_path, changed, automatic):
    lab = with_tester(tmp_path, automatic)
    card, pull = returned(lab)
    lab.act("Reviewer", "accept", keep_approval=True)
    folder = workspace.directory(lab.store, lab.active("Tester"))
    folder.mkdir()
    artifact = folder / "output"
    artifact.write_text("test results")
    if changed:
        pull["head"]["sha"] = "e" * 40
    lab.act("Tester")
    retry = lab.active("Reviewer")
    assert retry["purpose"] == "resend" and "outside the card checkouts" in retry["context"]["previous_error"]
    artifact.unlink()
    assert "keep_approval" in str(protocol.schema(retry))
    if changed:
        lab.forge.report(retry, head=pull["head"]["sha"])
    lab.act("Reviewer", "accept", keep_approval=True)
    lab.act("Tester")
    if changed:
        assert pending(lab, card) and not lab.board()[card]["acceptance"]
    else:
        assert lab.active("Merge queue")["context"]["evidence"]["pulls"][PR]["head"] == FIX


def test_conflict_uses_captured_rule_and_actual_review_choice(tmp_path):
    cfg = defaults()
    choices = cfg["steps"]["review"]["choices"]
    routes = cfg["pipelines"]["develop"]["states"]["review"]["on"]
    choices["verified"] = choices.pop("accept")
    routes["verified"] = routes.pop("accept")
    cfg["prompt_templates"].update(
        conflict_review="Compare before keep_approval on {{choices}}.\n{{comparison}}",
        private_evidence="Archive for {{choices}} in {{folder}}",
        fresh_review="Check this revision again.",
    )
    lab = Lab(tmp_path, **cfg)
    lab.forge.open()
    card = lab.tool("intake", issue=ISSUE)
    lab.engine.tick()
    lab.forge.publish(lab.active("Developer"))
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    ordinary = lab.active("Reviewer")
    assert "Archive for verified" in lab.trace[-1]["prompt"]
    assert "keep_approval" not in lab.trace[-1]["prompt"] and "keep_approval" not in str(
        protocol.schema(ordinary)
    )
    lab.forge.report(ordinary)
    lab.act("Reviewer", "verified")
    lab.forge.approve()
    lab.tool("confirm", card=card)
    lab.engine.tick()
    return_conflict(lab)
    edit = lab.tool("configuration")
    edit["config"]["prompt_templates"]["conflict_review"] = "New rule {{choices}} {{comparison}}"
    lab.operator("configure", **edit)
    republish(lab, FIX)
    review = lab.active("Reviewer")
    text = lab.trace[-1]["prompt"]
    assert "Compare before keep_approval on verified." in text
    assert "New rule" not in text and "Check this revision again." not in text
    assert review["context"]["prompt_templates"] == lab.board()[card]["snapshot"]["prompt_templates"]
    assert review_plan(lab) == dict(
        url=PR,
        base="c" * 40,
        preceding_heads=[],
        approved={PR: HEAD},
        previous={PR: HEAD},
        corrected={PR: FIX},
    )
    lab.act("Reviewer", "verified", keep_approval=True)
    retry = lab.active("Reviewer")
    assert "signed Reviewer" in retry["context"]["previous_error"]
    lab.forge.report(retry, head=FIX)
    lab.act("Reviewer", "verified", keep_approval=True)
    assert lab.active("Merge queue")["context"]["evidence"]["pulls"][PR]["head"] == FIX
