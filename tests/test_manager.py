from copy import deepcopy

import pytest

from galere import cards, documents, prompts, queues, runtime, workspace
from galere.config import Project
from galere.github import canonical, reference
from galere.manager import InvalidAgreement, Manager
from galere.store import Error

from .fake import HEAD, ISSUE, PR, Lab, item, project
from .test_cards import change

A = dict(id=1, installation=1, slug="example")
B = dict(id=2, installation=2, slug="review")
C = dict(id=3, installation=3, slug="admin")
OTHER = "https://github.com/demo/consumer/pull/42"


def intake(lab):
    lab.forge.open()
    card = lab.tool("intake", issue=ISSUE)
    lab.engine.tick()
    return card


def deliver(lab, urls=(PR,)):
    card = intake(lab)
    run = lab.active("Developer")
    refs = dict(task=ISSUE)
    for i, url in enumerate(urls):
        lab.forge.publish(run, url=url)
        refs["delivery" if i == 0 else f"delivery-{i + 1}"] = url
    lab.act("Developer", links=refs)
    for url in urls:
        lab.forge.report(lab.active("Reviewer"), url=url)
    lab.act("Reviewer", "accept")
    return card


def agreement(lab, card):
    lab.forge.approve()
    lab.tool("confirm", card=card)
    lab.engine.tick()
    return lab.active("Merge queue")


def land(lab, card):
    run = agreement(lab, card)
    lab.forge.merge(run)
    lab.act("Merge queue")
    assert lab.board()[card]["phase"] == "verify"


def start_review_again(lab, card):
    lab.operator("card.restart", card=card, step="review")
    workspace.clean(lab.store)
    lab.engine.tick()
    review = lab.active("Reviewer")
    assert review["context"]["links"] == {"task": ISSUE}
    assert PR in lab.trace[-1]["prompt"]
    return review


def review_again(lab, card):
    review = start_review_again(lab, card)
    lab.forge.report(review)
    note = lab.forge.pulls[PR]["comments_log"][-1]
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, delivery=PR))
    assert lab.board()[card]["phase"] == "approval"
    return note


def test_restart_review_revalidates_the_existing_delivery_through_confirmation(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    change(lab, lambda cfg: cfg["workers"]["Developer"].update(model="new-model"))
    review_again(lab, card)
    lab.boot()
    queued = agreement(lab, card)
    assert queued["generation"] == 2
    assert queued["context"]["evidence"]["pulls"][PR]["head"] == HEAD
    manager = Manager(lab.store, lab.project, lab.forge)
    manager.preflight(lab.board()[card])
    lab.forge.pulls[PR]["body"] = ISSUE
    with pytest.raises(InvalidAgreement, match="signed Developer"):
        manager.preflight(lab.board()[card])


def test_restart_review_requires_the_original_delivery_receipt(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    with lab.store.transaction() as tx:
        tx.execute(
            """UPDATE runs SET metrics=json_remove(metrics, '$.delivery_heads')
               WHERE card=? AND json_extract(metrics, '$.published')='delivery'""",
            card,
        )
    review = start_review_again(lab, card)
    lab.forge.report(review)
    manager = Manager(lab.store, lab.project, lab.forge)
    with pytest.raises(Error, match="fresh Developer publication"):
        manager.check_review(review, dict(task=ISSUE, delivery=PR))


def test_restart_review_of_operator_pr_needs_new_comment_and_review(tmp_path):
    lab = Lab(tmp_path)
    card, pull, old = self_authored(lab)
    fresh = review_again(lab, card)
    with pytest.raises(InvalidAgreement, match="fresh review"):
        lab.tool("confirm", card=card, comment=old["html_url"])
    comment = PR + "#issuecomment-5"
    pull["comments_log"].append(item("operator", comment, "Approved", created_at="2026-03-01T11:00:00Z"))
    proof = lab.tool("confirm", card=card, comment=comment)
    assert proof["pulls"][PR]["review"] == fresh["html_url"]
    Manager(lab.store, lab.project, lab.forge).preflight(lab.board()[card])


def republish(lab, head):
    pull = lab.forge.pulls[PR]
    pull["head"]["sha"] = head
    update = item(
        "example[bot]", PR + "#issuecomment-10", "Republished\n" + prompts.signature(lab.active("Developer"))
    )
    pull["comments_log"].append(update)
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    assert "restart_review" not in lab.active("Reviewer")["context"]
    return update


def restart_for_rework(lab, card, start):
    if start == "review":
        start_review_again(lab, card)
        lab.act("Reviewer", "decline", reason="Please revise.")
    else:
        lab.operator("card.restart", card=card, **({"step": start} if start else {}))
        workspace.clean(lab.store)
        lab.engine.tick()


@pytest.mark.parametrize("start", ["review", "develop", None])
def test_restart_review_superseded_by_report_dispatches_architect(tmp_path, start):
    from .test_reports import approve, comment, propose, reply

    lab = Lab(tmp_path)
    card = deliver(lab)
    if start == "review":
        review_again(lab, card)
    else:
        restart_for_rework(lab, card, start)
        republish(lab, HEAD)
        lab.forge.report(lab.active("Reviewer"))
        lab.act("Reviewer", "accept")

    feedback = reply(lab, 1, text="Please investigate and report instead of delivering code.")
    assert lab.tool("feedback", card=card, evidence=feedback) == "routed"
    lab.engine.tick()
    developer = lab.active("Developer")
    report = ISSUE + "#issuecomment-2"
    comment(lab, report, "example[bot]", "Evidence\n" + prompts.signature(developer), 2)
    lab.act("Developer", "report", links=dict(task=ISSUE, report=report))
    proposal = propose(lab, 3, targets=())["html_url"]
    assert lab.board()[card]["phase"] == "report_decision"
    lab.boot()
    with pytest.raises(InvalidAgreement):
        lab.tool("confirm", card=card, comment=feedback)
    decision = approve(lab, card, 4)
    run = lab.active("Architect")
    assert run["config"]["report_stage"] == "apply"
    assert run["context"]["links"] == dict(task=ISSUE, report=report, proposal=proposal, approval=decision)
    assert "pulls" not in run["context"]["evidence"]


@pytest.mark.parametrize("start", ["review", "develop", None])
def test_restart_review_republished_same_head_needs_a_new_signed_review(tmp_path, start):
    lab = Lab(tmp_path)
    card = deliver(lab)
    change(
        lab,
        lambda cfg: cfg["prompt_templates"].update(
            restart_review="Check previous links {{links}}",
            fresh_review="Review the new publication.",
        ),
    )
    restart_for_rework(lab, card, start)
    if start == "review":
        prior = next(
            e["prompt"] for e in reversed(lab.trace) if e.get("worker") == "Reviewer" and "prompt" in e
        )
        assert "Check previous links" in prior and "Review the new publication." not in prior
    republish(lab, HEAD)
    assert "Review the new publication." in lab.trace[-1]["prompt"]
    assert "keep_approval" not in lab.trace[-1]["prompt"]
    lab.act("Reviewer", "accept")
    assert lab.active("Reviewer")["purpose"] == "resend"
    assert not lab.service.read("overview", {})["notices"]
    lab.forge.report(lab.active("Reviewer"))
    lab.act("Reviewer", "accept")
    agreement(lab, card)
    lab.forge.pulls[PR]["comments_log"].pop()  # Only the pre-restart review remains.
    with pytest.raises(InvalidAgreement, match="signed Reviewer"):
        Manager(lab.store, lab.project, lab.forge).preflight(lab.board()[card])


@pytest.mark.parametrize("start", ["review", "develop", None])
@pytest.mark.parametrize("approval", ["review", "issue", "own_pr"])
def test_restart_review_republished_delivery_needs_new_operator_approval(tmp_path, approval, start):
    lab = Lab(tmp_path)
    card = deliver(lab)
    pull = lab.forge.pulls[PR]
    comments = lab.forge.issues[ISSUE]["comments_log"]
    head = HEAD
    old = None
    if approval == "review":
        lab.forge.approve()
    elif approval == "issue":
        old = ISSUE + "#issuecomment-4"
        comments.append(item("operator", old, "Approved"))
        head = "b" * 40
    else:
        old = operator_comment(pull, PR)["html_url"]

    change(lab, lambda cfg: cfg["workers"]["Developer"].update(model="new-model"))
    restart_for_rework(lab, card, start)
    update = republish(lab, head)
    lab.forge.report(lab.active("Reviewer"), head=head)
    lab.act("Reviewer", "accept")
    lab.boot()
    with pytest.raises(InvalidAgreement, match="fresh review"):
        lab.tool("confirm", card=card, comment=old)
    lab.engine.tick()
    assert not lab.pending and not lab.board()[card]["acceptance"]

    fresh = None
    if approval == "review":
        lab.forge.approve(head=head)
    elif approval == "issue":
        fresh = ISSUE + "#issuecomment-5"
        comments.append(item("operator", fresh, "Approved again"))
    else:
        fresh = PR + "#issuecomment-11"
        pull["comments_log"].append(
            item("operator", fresh, "Approved again", created_at="2026-03-01T11:00:00Z")
        )
    lab.tool("confirm", card=card, comment=fresh)
    lab.engine.tick()
    assert lab.active("Merge queue")["context"]["evidence"]["pulls"][PR]["head"] == head
    manager = Manager(lab.store, lab.project, lab.forge)
    manager.preflight(lab.board()[card])
    pull["comments_log"].remove(update)
    with pytest.raises(InvalidAgreement, match="signed Developer"):
        manager.preflight(lab.board()[card])


def deliver_pair(lab):
    card = intake(lab)
    refs = {"task": ISSUE, "delivery": PR, "delivery-2": OTHER}
    heads = {PR: HEAD, OTHER: "b" * 40}
    for url, head in heads.items():
        lab.forge.publish(lab.active("Developer"), url=url, head=head)
    lab.act("Developer", links=refs)
    for url, head in heads.items():
        lab.forge.report(lab.active("Reviewer"), url=url, head=head)
    lab.act("Reviewer", "accept")
    lab.forge.approve(url=OTHER, head="b" * 40)
    return card, refs


@pytest.mark.parametrize("start", ["develop", None])
@pytest.mark.parametrize("addition", ["reply", "edit", "preflight"])
def test_restart_review_rejects_late_delivery(tmp_path, start, addition):
    lab = Lab(
        tmp_path,
        resources=[
            dict(type="github_repository", name="demo/project"),
            dict(type="github_repository", name="demo/consumer"),
        ],
    )
    card, both = deliver_pair(lab)
    restart_for_rework(lab, card, start)
    republish(lab, HEAD)
    lab.forge.report(lab.active("Reviewer"))
    if addition == "reply":
        lab.act("Reviewer", "accept", links=both)
        assert lab.active("Reviewer")["purpose"] == "resend"
        assert not lab.service.read("overview", {})["notices"]
        lab.act("Reviewer", "decline", reason="Publish both PRs for review.")
        assert lab.active("Developer")["generation"] == 2
        return

    lab.act("Reviewer", "accept")
    lab.forge.approve()
    if addition == "edit":
        lab.operator("card.edit", card=card, links=both)
        lab.boot()
        with pytest.raises(InvalidAgreement, match="delivery set"):
            lab.tool("confirm", card=card)
        lab.engine.tick()
        assert not lab.pending and not lab.board()[card]["acceptance"]
        lab.operator("card.edit", card=card, links={"task": ISSUE})
        with pytest.raises(InvalidAgreement, match="delivery set"):
            lab.tool("confirm", card=card)
        return

    lab.tool("confirm", card=card)
    lab.boot()
    row = lab.board()[card]
    manager = Manager(lab.store, lab.project, lab.forge)
    manager.preflight(row)
    # Model an approval saved before late additions were rejected.
    row["links"] = both
    with pytest.raises(InvalidAgreement, match="delivery set"):
        manager.preflight(row)
    row["acceptance"]["pulls"][OTHER] = dict(
        head="b" * 40, approval=lab.forge.pulls[OTHER]["reviews"][0]["html_url"], target="main"
    )
    with pytest.raises(InvalidAgreement, match="delivery set"):
        manager.preflight(row)


def test_restart_review_cannot_restore_an_earlier_pr_after_republication(tmp_path):
    lab = Lab(
        tmp_path,
        resources=[
            dict(type="github_repository", name="demo/project"),
            dict(type="github_repository", name="demo/consumer"),
        ],
    )
    card, both = deliver_pair(lab)
    review = start_review_again(lab, card)
    lab.forge.report(review, url=OTHER, head="b" * 40)
    lab.forge.approve(url=OTHER, head="b" * 40)
    lab.act("Reviewer", "decline", reason="Only the first PR belongs in this delivery.")
    republish(lab, HEAD)
    lab.forge.report(lab.active("Reviewer"))
    lab.act("Reviewer", "accept", links=both)
    assert lab.active("Reviewer")["purpose"] == "resend"
    lab.act("Reviewer", "accept")
    lab.forge.approve()
    lab.operator("card.edit", card=card, links=both)
    with pytest.raises(InvalidAgreement, match="delivery set"):
        lab.tool("confirm", card=card)


def test_restart_review_excludes_old_publications_on_a_pr_added_during_rework(tmp_path):
    lab = Lab(
        tmp_path,
        resources=[
            dict(type="github_repository", name="demo/project"),
            dict(type="github_repository", name="demo/consumer"),
        ],
    )
    card, both = deliver_pair(lab)
    restart_for_rework(lab, card, "develop")
    republish(lab, HEAD)
    lab.act("Reviewer", "decline", reason="Publish both PRs for review.")
    lab.act("Developer", links=both)
    lab.forge.report(lab.active("Reviewer"))
    lab.act("Reviewer", "accept")
    assert lab.active("Reviewer")["purpose"] == "resend"
    lab.forge.report(lab.active("Reviewer"), url=OTHER, head="b" * 40)
    lab.act("Reviewer", "accept")
    lab.forge.approve()
    with pytest.raises(InvalidAgreement, match="fresh review"):
        lab.tool("confirm", card=card)
    lab.forge.approve(url=OTHER, head="b" * 40)
    assert set(lab.tool("confirm", card=card)["pulls"]) == {PR, OTHER}
    lab.boot()
    Manager(lab.store, lab.project, lab.forge).preflight(lab.board()[card])
    lab.engine.tick()
    assert set(lab.active("Merge queue")["context"]["evidence"]["pulls"]) == {PR, OTHER}


def test_repeated_restart_review_keeps_the_whole_delivery_and_requires_new_reviews(tmp_path):
    lab = Lab(
        tmp_path,
        resources=[
            dict(type="github_repository", name="demo/project"),
            dict(type="github_repository", name="demo/consumer"),
        ],
    )
    card = deliver(lab, (PR, OTHER))
    for _ in range(2):
        review = start_review_again(lab, card)
        for url in (PR, OTHER):
            lab.forge.report(review, url)
            lab.forge.approve(url=url)
        lab.act("Reviewer", "accept", links={"task": ISSUE, "delivery": PR, "delivery-2": OTHER})
        assert lab.board()[card]["phase"] == "approval"
    assert set(lab.tool("confirm", card=card)["pulls"]) == {PR, OTHER}


@pytest.mark.parametrize("problem", ["developer", "review", "approval", "comment", "head", "task"])
def test_restart_review_requires_live_publication_fresh_review_and_new_approval(tmp_path, problem):
    lab = Lab(tmp_path)
    card = deliver(lab)
    lab.forge.approve()
    comment = ISSUE + "#issuecomment-4"
    lab.forge.issues[ISSUE]["comments_log"].append(item("operator", comment, "Approved"))
    note = review_again(lab, card)
    pull = lab.forge.pulls[PR]
    if problem == "developer":
        pull["user"]["login"] = "stranger"
    if problem == "review":
        pull["comments_log"].remove(note)
    if problem == "task":
        pull["body"] = pull["body"].replace(ISSUE, ISSUE + "1")
    if problem == "head":
        pull["head"]["sha"] = "b" * 40
        note["body"] = note["body"].replace(HEAD, pull["head"]["sha"])
    if problem != "approval":
        lab.forge.approve(head=pull["head"]["sha"])
    with pytest.raises(Error if problem == "task" else InvalidAgreement):
        lab.tool("confirm", card=card, comment=comment if problem == "comment" else None)
    assert not lab.board()[card]["acceptance"]


@pytest.mark.parametrize("problem", ["stale", "missing", "substitution", "partial"])
def test_restart_review_rejects_bad_evidence_before_asking_for_approval(tmp_path, problem):
    lab = Lab(tmp_path)
    second = PR + "3"
    card = deliver(lab, (PR, second) if problem == "partial" else (PR,))
    review = start_review_again(lab, card)
    url = PR
    if problem == "substitution":
        url = second
        lab.forge.pulls[url] = deepcopy(lab.forge.pulls[PR])
        lab.forge.pulls[url]["html_url"] = url
    pull = lab.forge.pulls[url]
    if problem == "missing":
        pull["body"] = ISSUE
    if problem != "stale":
        pull["comments_log"].append(
            item("example[bot]", url + "#issuecomment-2", HEAD + "\n" + prompts.signature(review))
        )
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, delivery=url))
    assert lab.active("Reviewer")["purpose"] == "resend"
    assert not lab.service.read("overview", {})["notices"]
    lab.act("Reviewer", "decline", reason="Please publish again.")
    assert lab.active("Developer")["generation"] == 2


@pytest.mark.parametrize("transfer", [False, True])
def test_restart_decision_feedback_survives_settings_save_before_dispatch(tmp_path, transfer):
    lab = Lab(tmp_path)
    card = deliver(lab)
    comments = lab.forge.issues[ISSUE]["comments_log"]
    old = ISSUE + "#issuecomment-8"
    comments.append(item("operator", old, "Approved"))
    lab.forge.approve()
    if transfer:

        def revise_elsewhere(cfg):
            cfg["pipelines"]["rework"] = deepcopy(cfg["pipelines"]["develop"])
            decision = cfg["pipelines"]["develop"]["states"]["decision"]
            decision["on"]["revise"] = {"pipeline": "rework"}

        change(lab, revise_elsewhere)
    lab.operator("card.restart", card=card, step="decision")
    feedback = ISSUE + "#issuecomment-9"
    comments.append(item("operator", feedback, "Please revise."))
    assert lab.tool("feedback", card=card, evidence=feedback) == "routed"
    assert lab.board()[card]["node"] == "develop"
    change(lab, lambda cfg: cfg["workers"]["Developer"].update(model="revised-model"))
    assert lab.board()[card]["node"] == "develop"
    assert not lab.service.read("overview", {})["notices"]
    assert lab.tool("feedback", card=card, evidence=feedback) == "already routed"
    workspace.clean(lab.store)
    lab.engine.tick()
    run = lab.active("Developer")
    assert run["config"]["model"] == "revised-model"
    assert run["config"]["pipeline"] == ("rework" if transfer else "develop")
    assert run["context"]["links"]["feedback"] == feedback

    head = HEAD if transfer else "b" * 40
    republish(lab, head)
    lab.forge.report(lab.active("Reviewer"), head=head)
    lab.act("Reviewer", "accept")
    lab.boot()
    with pytest.raises(InvalidAgreement, match="fresh review"):
        lab.tool("confirm", card=card, comment=old)
    if head == HEAD:
        with pytest.raises(InvalidAgreement, match="fresh review"):
            lab.tool("confirm", card=card)
    assert not lab.board()[card]["acceptance"]
    fresh = ISSUE + "#issuecomment-11"
    comments.append(item("operator", fresh, "Approved again"))
    lab.tool("confirm", card=card, comment=fresh)
    lab.engine.tick()
    assert lab.active("Merge queue")["context"]["evidence"]["pulls"][PR]["head"] == head
    manager = Manager(lab.store, lab.project, lab.forge)
    manager.preflight(lab.board()[card])
    lab.forge.pulls[PR]["comments_log"].pop()
    with pytest.raises(InvalidAgreement, match="signed Reviewer"):
        manager.preflight(lab.board()[card])
    lab.operator("card.restart", card=card)
    assert lab.board()[card]["pipeline"] == "develop"


def test_intake_existing_and_deletion(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open(label="irrelevant")
    issue = lab.forge.issues[ISSUE]
    with pytest.raises(Error, match="open issues"):
        lab.tool("intake", issue=ISSUE)
    issue.update(state="closed", labels=[dict(name="BUILD"), dict(name="Urgent")])
    with pytest.raises(Error, match="open issues"):
        lab.tool("intake", issue=ISSUE)
    issue["state"] = "open"
    key = lab.tool("intake", issue=ISSUE, priority=5)
    assert lab.board()[key]["pipeline"] == "develop" and lab.board()[key]["priority"] == 5
    lab.operator("card.park", card=key)
    issue["labels"] = []
    assert lab.tool("intake", issue=ISSUE.replace("/demo/", "/DEMO/") + "#issuecomment-2") == key
    assert lab.board()[key]["hold"] == "parked"
    lab.operator("card.delete", card=key)
    issue["labels"] = [dict(name="build")]
    assert lab.tool("intake", issue=ISSUE) != key and len(lab.board()) == 1


@pytest.mark.parametrize("kind", ["delivery", "report", "umbrella"])
def test_timeline_feedback_attributes_verified_revision_to_operator(tmp_path, kind):
    from .test_planning import PLAN, REVIEW, candidate
    from .test_reports import propose, reply, start

    if kind == "umbrella":
        lab, card, _, _ = candidate(tmp_path)
        lab.t = 1000
        lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
        target = "assess"
    else:
        lab = Lab(tmp_path)
        lab.t = 1000
        if kind == "report":
            card = start(lab)
            propose(lab)
            target = "propose"
        else:
            card = deliver(lab)
            target = "develop"
    lab.t = 1010
    evidence = reply(lab, text="Please revise")
    assert lab.tool("feedback", card=card, evidence=evidence) == "routed"
    lab.boot()
    for project_id in ("", lab.project):
        stats = lab.service.read(
            "stats", dict(project=project_id, start=lab.epoch + 1009, end=lab.epoch + 1011)
        )
        (move,) = stats["timeline"]
        assert move["event"] == "pipeline.transition" and move["at"] == lab.epoch + 1010
        assert move["details"]["step"] == "decision" and move["details"]["state"] == target
        assert move["initiator"] == "operator" and move["actor"] == "GitHubManager"
        assert evidence not in str(move) and "Please revise" not in str(move)


@pytest.mark.parametrize("worker,step", [("Developer", "develop"), ("Reviewer", "review")])
def test_timeline_feedback_only_marks_actual_routes(tmp_path, worker, step):
    from .test_reports import reply

    lab = Lab(tmp_path)
    lab.t = 1000
    card = intake(lab)
    lab.act("Developer", "blocked")
    for n, at in enumerate((1010, 1015), start=1):
        lab.t = at
        evidence = reply(lab, n, text="Please take another look")
        assert lab.tool("feedback", card=card, evidence=evidence, worker=worker) == "routed"
    lab.boot()
    assert lab.board()[card]["links"]["feedback"] == evidence
    for project_id in ("", lab.project):
        stats = lab.service.read(
            "stats", dict(project=project_id, start=lab.epoch + 1009, end=lab.epoch + 1016)
        )
        (move,) = stats["timeline"]
        assert move["event"] == "card.route" and move["at"] == lab.epoch + 1010
        assert move["initiator"] == "operator" and move["actor"] == "GitHubManager"
        assert move["details"] == dict(
            pipeline="develop",
            step="develop",
            destination="develop",
            state=step,
            from_status="Blocked",
            to_status="Work",
            generation=1,
        )
        later = lab.service.read(
            "stats", dict(project=project_id, start=lab.epoch + 1014, end=lab.epoch + 1016)
        )
        assert not later["timeline"]


def test_external_intake_and_operator_feedback(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open(author="outsider")
    issue = lab.forge.issues[ISSUE]
    issue["comments_log"] = [
        item(name, ISSUE + f"#issuecomment-{i}", "@operator: take this")
        for i, name in enumerate(("bystander", "OPERATOR"), 10)
    ]
    for link in (None, issue["comments_log"][0]["html_url"]):
        with pytest.raises(Error):
            lab.tool("intake", issue=ISSUE, authorization=link)
    key = lab.tool("intake", issue=ISSUE, authorization=issue["comments_log"][1]["html_url"])
    lab.engine.tick()
    lab.act("Developer", "blocked")
    with pytest.raises(Error, match="configured operator"):
        lab.tool("feedback", card=key, evidence=issue["comments_log"][0]["html_url"])
    feedback = item("operator", ISSUE + "#issuecomment-23", "Please review")
    issue["comments_log"].append(feedback)
    assert lab.tool("feedback", card=key, evidence=feedback["html_url"], worker="Reviewer") == "routed"
    lab.engine.tick()
    assert lab.active("Reviewer")["context"]["links"]["feedback"] == feedback["html_url"]
    assert lab.tool("feedback", card=key, evidence=feedback["html_url"]) == "already routed"
    assert lab.board()[key]["node"] == "review"


def test_manager_records_issue_prerequisites_before_dispatch_and_reconciles_pr_comments(tmp_path):
    lab = Lab(
        tmp_path,
        resources=[
            dict(type="github_repository", name="demo/project"),
            dict(type="github_repository", name="demo/consumer"),
        ],
    )
    baseline = deliver(lab)
    issue = "https://github.com/demo/consumer/issues/12"
    lab.forge.open(url=issue)
    lab.forge.issues[issue]["body"] = f"Blocked by {ISSUE}. Wait for merge."
    card = lab.tool("intake", issue=issue, dependencies=[ISSUE], require_closed=[PR])
    lab.engine.tick()
    assert not lab.pending and lab.board()[card]["waiting"] == [baseline]
    assert lab.tool("intake", issue=issue, dependencies=[]) == card
    assert lab.board()[card]["require_closed"] == [baseline]

    lab.forge.issues[issue]["body"] = f"Stack on {PR} instead."
    lab.tool("dependencies", card=card, dependencies=[PR], require_closed=[])
    lab.engine.tick()
    run = lab.active("Developer")
    assert run["card"] == card
    lab.forge.publish(run, url=OTHER, issue=issue)
    lab.act("Developer", links={"task": issue, "delivery": OTHER})
    lab.forge.pulls[OTHER]["comments_log"].append(
        item("operator", OTHER + "#issuecomment-1", f"Wait for merge of {PR} before testing.")
    )
    assert next(c for c in lab.tool("cards") if c["id"] == card)["links"]["delivery"] == OTHER
    ref = PR.replace("demo", "DEMO") + "#issuecomment-1"
    lab.tool("dependencies", card=card, dependencies=[ref, ISSUE], require_closed=[ref])
    assert lab.board()[card]["dependencies"] == lab.board()[card]["waiting"] == [baseline]
    assert lab.active("Reviewer")["card"] == card


def test_manager_does_not_guess_prerequisites_or_partially_admit_an_issue(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    for missing in (ISSUE, ISSUE.replace("demo", "elsewhere"), PR, PR.replace("demo", "elsewhere")):
        with pytest.raises(Error):
            lab.tool("intake", issue=ISSUE, dependencies=[missing])
        assert not lab.board()
    first = lab.tool("intake", issue=ISSUE)
    second = lab.create(links={"task": ISSUE + "2"})
    lab.operator("card.edit", card=first, links={"task": ISSUE, "feedback": PR})
    with pytest.raises(Error, match="one tracked card"):
        lab.tool("dependencies", card=second, dependencies=[PR])
    for key in (first, second):
        lab.operator("card.edit", card=key, links={**lab.board()[key]["links"], "delivery": PR})
    with pytest.raises(Error, match="one tracked card"):
        lab.tool("dependencies", card=second, dependencies=[PR])
    assert not lab.board()[second]["dependencies"]


PAST = "https://github.com/demo/project/issues/926"
DELIVERY = "https://github.com/demo/project/pull/1097"


def adoption(tmp_path):
    lab = Lab(tmp_path, resources=[dict(type="github_repository", name="demo/project", branch="develop")])
    lab.forge.open()
    lab.forge.open(PAST, label="legacy")
    lab.forge.issues[PAST].update(state="closed", state_reason="completed")
    lab.forge.pulls[DELIVERY] = item(
        "legacy", DELIVERY, "Task " + PAST, merged=True, base={"ref": "develop"}, merge_commit_sha=HEAD
    )
    return lab


def test_completed_before_installation_and_wait_for_merge(tmp_path):
    lab = adoption(tmp_path)
    with pytest.raises(Error, match="Only open issues"):
        lab.tool("intake", issue=PAST)
    alias = PAST.replace("demo", "DEMO") + "#issuecomment-1"
    card = lab.tool("intake", issue=ISSUE, dependencies=[alias, PAST], require_closed=[alias])
    (row,) = lab.tool("cards")
    assert row["dependencies"] == row["waiting"] == row["require_closed"] == [PAST]
    assert row["unmet"][0]["url"] == PAST and "delivery PRs" in row["unmet"][0]["title"]
    lab.engine.tick()
    assert not lab.pending
    assert lab.tool("intake", issue=ISSUE, dependencies=[]) == card
    lab.tool("dependencies", card=card, dependencies=[alias], merge_evidence={alias: [DELIVERY]})
    lab.boot()
    lab.reconcile_sources()
    assert lab.board()[card]["issue_dependencies"][PAST]["commits"] == {DELIVERY: HEAD}
    lab.engine.tick()
    run = lab.active("Developer")
    assert run["card"] == card and run["context"]["dependencies"] == [{"task": PAST, "delivery": DELIVERY}]
    assert len(lab.board()) == 1 and not [e for e in lab.trace if e["operation"] == "github.writes"]


def test_new_intake_rejects_merge_evidence_without_prerequisites(tmp_path):
    lab = adoption(tmp_path)
    for evidence in ({PAST: [DELIVERY]}, {PAST: []}, None):
        with pytest.raises(Error):
            lab.tool("intake", issue=ISSUE, merge_evidence=evidence)
        assert not lab.board()


@pytest.mark.parametrize("pulls", [[], [DELIVERY, PR]])
def test_reopen_replaces_merge_evidence_without_repeating_prerequisites(tmp_path, pulls):
    lab = adoption(tmp_path)
    lab.forge.pulls[PR] = item("legacy", PR, PAST, merged=False, base={"ref": "develop"})
    child = lab.tool(
        "intake", issue=ISSUE, dependencies=[PAST], require_closed=[PAST], merge_evidence={PAST: [DELIVERY]}
    )
    assert lab.board()[child]["eligible"]
    with lab.store.transaction() as tx:
        cards.finish(tx, tx.card(child))
    assert lab.tool("intake", issue=ISSUE, merge_evidence={PAST: pulls}) == child
    workspace.clean(lab.store)
    lab.engine.tick()
    assert not lab.pending
    row = lab.board()[child]
    assert row["generation"] == 2 and row["waiting"] == row["require_closed"] == [PAST]
    assert row["issue_dependencies"][PAST]["pulls"] == pulls
    assert "commits" not in row["issue_dependencies"][PAST]


def test_reopen_waits_for_fresh_check_of_retained_prerequisites(tmp_path, monkeypatch):
    lab = adoption(tmp_path)
    child = lab.tool(
        "intake", issue=ISSUE, dependencies=[PAST], require_closed=[PAST], merge_evidence={PAST: [DELIVERY]}
    )
    with lab.store.transaction() as tx:
        cards.finish(tx, tx.card(child))
    original = lab.forge.issue_record

    def during_check(url):
        if url == PAST:
            assert lab.board()[child]["waiting"] == [PAST]
        return original(url)

    monkeypatch.setattr(lab.forge, "issue_record", during_check)
    assert lab.tool("intake", issue=ISSUE) == child
    assert lab.board()[child]["eligible"]


def recase_repository(lab, monkeypatch):
    monkeypatch.setattr(lab.service.projects, "verify", None)
    change(lab, lambda cfg: cfg["resources"][0].update(name="Demo/Project"))
    lab.forge.targets["Demo/Project"] = HEAD
    alias = PAST.replace("demo/project", "Demo/Project")
    lab.forge.issues[alias] = lab.forge.issues[PAST]
    return alias


def test_reconcile_after_repository_case_change_preserves_merge_wait(tmp_path, monkeypatch):
    lab = adoption(tmp_path)
    lab.forge.pulls[DELIVERY]["merged"] = False
    child = lab.tool(
        "intake", issue=ISSUE, dependencies=[PAST], require_closed=[PAST], merge_evidence={PAST: [DELIVERY]}
    )
    alias = recase_repository(lab, monkeypatch)
    assert lab.tool("intake", issue=ISSUE) == child
    lab.tool("dependencies", card=child, dependencies=[PAST, alias])
    lab.engine.tick()
    assert not lab.pending
    row = lab.board()[child]
    assert row["waiting"] == row["dependencies"] == row["require_closed"] == [alias]
    assert row["issue_dependencies"][alias]["pulls"] == [DELIVERY]
    lab.forge.pulls[DELIVERY]["merged"] = True
    lab.reconcile_sources()
    assert lab.board()[child]["eligible"]


def test_late_intake_after_repository_case_change_binds_parked_card(tmp_path, monkeypatch):
    lab = adoption(tmp_path)
    child = lab.tool(
        "intake", issue=ISSUE, dependencies=[PAST], require_closed=[PAST], merge_evidence={PAST: [DELIVERY]}
    )
    alias = recase_repository(lab, monkeypatch)
    lab.forge.issues[alias].update(state="open", labels=[dict(name="build")])
    parent = lab.tool("intake", issue=PAST)
    lab.operator("card.park", card=parent)
    lab.forge.issues[alias].update(state="closed", state_reason="completed")
    lab.reconcile_sources()
    lab.engine.tick()
    assert not lab.pending
    row = lab.board()[child]
    assert not row["issue_dependencies"]
    assert row["waiting"] == row["dependencies"] == row["require_closed"] == [parent]


def test_recheck_each_merge_and_current_target(tmp_path, monkeypatch):
    lab = adoption(tmp_path)
    lab.forge.pulls[PR] = item(
        "legacy", PR, PAST, merged=True, base={"ref": "develop"}, merge_commit_sha=HEAD
    )
    card = lab.tool(
        "intake",
        issue=ISSUE,
        dependencies=[PAST],
        require_closed=[PAST],
        merge_evidence={PAST: [DELIVERY, PR]},
    )
    assert lab.board()[card]["eligible"]
    pull = lab.forge.pulls[PR]
    for fields, reason in [
        ({"merged": False}, "Waiting for merge"),
        ({"merged": True, "base": {"ref": "main"}}, "Waiting for merge"),
        ({"base": {"ref": "develop"}, "body": PAST + "1"}, "does not reference"),
        ({"body": PAST, "merge_commit_sha": None}, "confirmed merge commit"),
        ({"merge_commit_sha": "2" * 40}, "missing from"),
    ]:
        pull.update(fields)
        lab.reconcile_sources()
        row = lab.board()[card]
        assert row["waiting"] == [PAST] and not row["eligible"]
        edge = row["issue_dependencies"][PAST]
        assert reason in edge["status"] and edge["obstacle"] == PR
    lab.forge.advances.add(("demo/project", "2" * 40, HEAD))
    lab.reconcile_sources()
    assert lab.board()[card]["eligible"]
    monkeypatch.setattr(lab.service.projects, "verify", None)
    change(lab, lambda cfg: cfg["resources"][0].update(branch="release"))
    assert lab.board()[card]["waiting"] == [PAST]
    lab.reconcile_sources()
    assert "release" in lab.board()[card]["issue_dependencies"][PAST]["status"]


def test_lookup_failure_incomplete_closure_and_reopen_block_dispatch(tmp_path):
    lab = adoption(tmp_path)
    prior = lab.forge.issues.pop(PAST)
    card = lab.tool("intake", issue=ISSUE, dependencies=[PAST])
    assert "lookup failed" in lab.tool("cards")[0]["unmet"][0]["title"]
    lab.forge.issues[PAST] = prior
    for reason in ("not_planned", "duplicate", None, "completed"):
        prior.update(state_reason=reason)
        lab.reconcile_sources()
        assert lab.board()[card]["eligible"] == (reason == "completed")
    prior["state"] = "open"
    lab.reconcile_sources()
    assert lab.board()[card]["waiting"] == [PAST]
    lab.engine.tick()
    assert not lab.pending
    with pytest.raises(Error, match="intake label"):
        lab.tool("intake", issue=PAST)
    lab.tool("dependencies", card=card, dependencies=[])
    lab.reconcile_sources()
    assert not lab.board()[card]["issue_dependencies"] and lab.board()[card]["eligible"]


def test_late_intake_replaces_url_in_graph_and_preserves_closure_requirement(tmp_path):
    lab = adoption(tmp_path)
    lab.forge.issues[PAST].update(state="open", labels=[dict(name="build")])
    child = lab.tool("intake", issue=ISSUE, dependencies=[PAST], require_closed=[PAST], priority=17)
    with pytest.raises(Error, match="cycle"):
        lab.tool("intake", issue=PAST, dependencies=[ISSUE])
    assert lab.board()[child]["waiting"] == [PAST]
    parent = lab.tool("intake", issue=PAST)
    row = lab.board()[child]
    assert not row["issue_dependencies"]
    assert row["waiting"] == row["dependencies"] == row["require_closed"] == [parent]
    assert lab.board()[parent]["effective"] == 17
    lab.operator("card.park", card=parent)
    lab.reconcile_sources()
    assert lab.board()[child]["waiting"] == [parent]


def test_stale_lookup_cannot_restore_removed_dependency(tmp_path, monkeypatch):
    lab = adoption(tmp_path)
    card = lab.tool("intake", issue=ISSUE, dependencies=[PAST])

    def remove(url):
        lab.operator("card.dependencies", card=card, dependencies=[])
        return {"state": "open"}

    monkeypatch.setattr(lab.forge, "issue_record", remove)
    lab.reconcile_sources()
    assert not lab.board()[card]["dependencies"]


def test_reject_foreign_or_unselected_evidence(tmp_path):
    lab = adoption(tmp_path)
    for evidence in ({ISSUE: [PR]}, {PAST: [PR.replace("demo", "foreign")]}, {PAST: [ISSUE]}):
        with pytest.raises(Error):
            lab.tool(
                "intake", issue=ISSUE, dependencies=[PAST], require_closed=[PAST], merge_evidence=evidence
            )
        assert not lab.board()


def test_preserve_mixed_requirements_through_edit_and_restart(tmp_path):
    lab = adoption(tmp_path)
    parent = lab.create()
    child = lab.tool("intake", issue=ISSUE, dependencies=[parent, PAST])
    assert lab.board()[child]["waiting"] == [parent]
    lab.operator("card.edit", card=child, require_closed=[PAST])
    lab.operator("card.restart", card=child)
    row = lab.board()[child]
    assert set(row["waiting"]) == {PAST, parent} and row["require_closed"] == [PAST]
    lab.operator("card.delete", card=parent)
    assert lab.board()[child]["waiting"] == [PAST]
    lab.tool("dependencies", card=child, dependencies=[PAST], require_closed=[])
    assert lab.board()[child]["eligible"]


def test_reopened_issue_blocks_approved_queue_and_closure(tmp_path):
    lab = Lab(tmp_path)
    child = deliver(lab)
    lab.forge.open(PAST)
    lab.forge.issues[PAST].update(state="closed", state_reason="completed")
    lab.tool("dependencies", card=child, dependencies=[PAST])
    lab.forge.approve()
    lab.tool("confirm", card=child)
    lab.forge.issues[PAST]["state"] = "open"
    lab.reconcile_sources()
    lab.engine.tick()
    assert not lab.pending
    with lab.store.transaction(read=True) as tx:
        item = queues.view(tx)["queues"][0]["items"][0]
    assert PAST in item["reasons"][0] and item["position"] is None
    lab.forge.issues[PAST]["state"] = "closed"
    lab.reconcile_sources()
    lab.engine.tick()
    lab.forge.merge(lab.active("Merge queue"))
    lab.act("Merge queue")
    lab.forge.issues[PAST]["state"] = "open"
    with pytest.raises(Error, match="prerequisites"):
        lab.tool("close", card=child)
    assert lab.forge.issues[ISSUE]["state"] == "open" and lab.board()[child]["waiting"] == [PAST]


def test_manager_direct_chat_defers_new_issue_checks_until_scan(tmp_path):
    lab = adoption(tmp_path)
    child = lab.tool("intake", issue=ISSUE)
    lab.service.github = None
    lab.tool("dependencies", card=child, dependencies=[PAST])
    assert lab.board()[child]["waiting"] == [PAST]
    lab.service.github = lab.forge
    lab.reconcile_sources()
    assert lab.board()[child]["eligible"]


def test_measurement_needs_the_integrated_baseline_even_after_retry(tmp_path):
    """Replay a real stack that was runnable for code but too early for a benchmark."""
    lab = Lab(tmp_path)
    baseline = deliver(lab)
    measurement = ISSUE + "3"
    lab.forge.open(url=measurement)
    key = lab.tool("intake", issue=measurement)
    lab.tool("dependencies", card=key, dependencies=[baseline])
    lab.engine.tick()
    trial = lab.active("Developer")
    assert trial["card"] == key
    lab.forge.issues[measurement]["comments_log"].append(
        item("example[bot]", measurement + "#issuecomment-1", f"Blocked by {ISSUE}. Measure after merge.")
    )
    lab.act("Developer", "blocked", reason="Need the integrated baseline")
    assert next(c for c in lab.tool("cards") if c["id"] == key)["reason"] == "Need the integrated baseline"
    lab.tool("dependencies", card=key, dependencies=[baseline], require_closed=[baseline])
    lab.tool("retry", card=key)
    lab.boot()
    for _ in range(6):
        lab.t += 600
        lab.tool("dependencies", card=key, dependencies=[baseline])
        lab.engine.tick()
        assert not lab.pending
        row = next(c for c in lab.tool("cards") if c["id"] == key)
        assert row["require_closed"] == row["waiting"] == [baseline] and not row["run"]
    land(lab, baseline)
    assert not lab.pending and lab.board()[key]["waiting"] == [baseline]
    lab.tool("close", card=baseline)
    lab.engine.tick()
    resumed = lab.active("Developer")
    assert resumed["card"] == key and resumed["session"] == trial["session"]
    assert len([r for r in lab.trace if r.get("session") == trial["session"]]) == 2


def test_linking_existing_card_to_github_reserves_issue_and_requires_external_evidence(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    bound, other = lab.create(), lab.create()
    refs = dict(task=ISSUE.replace("/demo/", "/DEMO/") + "#issuecomment-20")
    lab.operator("card.edit", card=bound, links=refs)
    assert lab.board()[bound]["links"] == {"task": ISSUE}
    assert lab.tool("intake", issue=ISSUE) == bound
    with pytest.raises(Error, match="already tracks"):
        lab.operator("card.edit", card=other, links=refs)
    with pytest.raises(Error, match="original task"):
        lab.operator("card.edit", card=bound, links={"task": ISSUE + "2"})
    with pytest.raises(Error, match="on GitHub"):
        lab.operator("card.accept", card=bound)
    assert lab.board()[other]["source"] is None


def test_previous_pull_feedback_remains_context_when_delivery_is_replaced(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    link = PR + "#issuecomment-37"
    lab.forge.pulls[PR]["comments_log"].append(item("operator", link, "Rework this"))
    lab.tool("feedback", card=card, evidence=link)
    lab.engine.tick()
    dev = lab.active("Developer")
    assert dev["context"]["links"] == {"task": ISSUE, "delivery": PR, "feedback": link}
    replacement = PR + "3"
    lab.forge.publish(dev, url=replacement)
    lab.act("Developer", links={**dev["context"]["links"], "delivery": replacement})
    lab.forge.report(lab.active("Reviewer"), url=replacement)
    lab.act("Reviewer", "accept")
    lab.forge.approve(url=replacement)
    assert list(lab.tool("confirm", card=card)["pulls"]) == [replacement]


def test_reopened_source_reuses_card_but_starts_once_with_current_route(tmp_path):
    from galere.workspace import clean

    lab = Lab(tmp_path)
    card = deliver(lab)
    land(lab, card)
    lab.tool("close", card=card)
    assert lab.tool("intake", issue=ISSUE) == card and lab.board()[card]["closed"]
    issue = lab.forge.issues[ISSUE]
    edit = lab.tool("configuration")
    cfg = edit["config"]
    cfg["pipelines"]["updated"] = deepcopy(cfg["pipelines"]["develop"])
    cfg["default_pipeline"] = "updated"
    lab.operator("configure", revision=edit["revision"], config=cfg)
    issue.update(state="open", labels=[dict(name="new-label")])
    assert lab.tool("intake", issue=ISSUE) == card and lab.board()[card]["closed"]
    issue["labels"].append(dict(name="build"))
    assert lab.tool("intake", issue=ISSUE) == lab.tool("intake", issue=ISSUE) == card
    latest = lab.board()[card]
    assert latest["generation"] == 2 and latest["pipeline"] == "updated"
    assert latest["phase"] == "work" and not latest["acceptance"]
    assert list(lab.board()) == [card]
    with lab.store.transaction(read=True) as tx:
        assert not tx.one("SELECT 1 FROM sessions WHERE card=?", card)
    clean(lab.store)
    lab.engine.tick()
    assert lab.active("Developer")["generation"] == 2


def test_contributor_policy_and_worker_issue(tmp_path):
    for policy, author in (("allow", "someone"), ("authorize", "example[bot]")):
        lab = Lab(tmp_path / policy, external_issues=policy)
        lab.forge.open(author=author)
        assert lab.tool("intake", issue=ISSUE)
    cfg = lab.tool("configuration")["config"]
    for url in (
        ISSUE + "/../../other",
        ISSUE + "?access=x",
        ISSUE.replace("/demo/", "/other/"),
        "https://github.com.attacker.invalid/demo/project/issues/1",
        "http://localhost/",
    ):
        with pytest.raises(Error):
            reference(cfg, url, "issues")
    assert canonical(cfg, ISSUE + "#issuecomment-100", "issues") == ISSUE


@pytest.mark.parametrize(
    "problem",
    [
        "no_developer",
        "quoted_signature",
        "review_actor",
        "old_review",
        "negative_review",
        "other_review_revision",
        "another_task",
        "stale",
        "changes",
        "draft",
        "withdrawn",
        "closed",
        "no_agreement",
    ],
)
def test_delivery_never_uses_stale_or_unattributed_work(tmp_path, problem):
    lab = Lab(tmp_path)
    card = deliver(lab)
    pr = lab.forge.pulls[PR]
    lab.forge.approve(actor="somebody" if problem == "no_agreement" else "operator")
    if problem == "no_developer":
        pr["body"] = ISSUE
    if problem == "quoted_signature":
        pr["body"] = pr["body"].replace("\n", "\n> ")
    if problem == "negative_review":
        pr["comments_log"][0].update(state="CHANGES_REQUESTED")
    if problem == "other_review_revision":
        pr["comments_log"][0].update(commit_id="2" * 40)
    if problem == "review_actor":
        pr["comments_log"][0]["user"]["login"] = "other"
    if problem == "old_review":
        pr["comments_log"][0]["body"] = pr["comments_log"][0]["body"].replace(HEAD, "0" * 40)
    if problem == "another_task":
        pr["body"] = pr["body"].replace(ISSUE, ISSUE + "1")
    if problem == "stale":
        pr["reviews"][0]["commit_id"] = "2" * 40
    if problem == "changes":
        pr["reviews"].append(item("operator", PR + "#no", state="CHANGES_REQUESTED", commit_id=HEAD))
    if problem == "draft":
        pr["draft"] = True
    if problem == "withdrawn":
        pr["reviews"][0].update(state="DISMISSED")
    if problem == "closed":
        pr["state"] = "closed"
    with pytest.raises(Error):
        lab.tool("confirm", card=card)
    lab.engine.tick()
    assert not lab.pending and lab.board()[card]["phase"] == "approval"
    assert lab.forge.issues[ISSUE]["state"] == "open"


def self_authored(lab, urls=(PR,)):
    card = deliver(lab, urls)
    approval = operator_comment(lab.forge.pulls[PR], PR)
    return card, lab.forge.pulls[PR], approval


def operator_comment(pull, url):
    pull["head"]["pushed_at"] = "2026-03-01T09:30:00Z"
    # The Developer signed a follow-up on an existing Operator PR.
    pull["comments_log"].append(item("example[bot]", url + "#issuecomment-2", pull["body"]))
    pull["user"]["login"] = "Operator"
    pull["body"] = ISSUE
    approval = item("OPERATOR", url + "#issuecomment-3", "Approved", created_at="2026-03-01T10:00:00Z")
    pull["comments_log"].append(approval)
    return approval


@pytest.mark.parametrize("body", ["Approved", "Looks good to me, go ahead and merge.", "Можно сливать!"])
def test_operator_can_approve_own_pr_at_independently_reviewed_head(tmp_path, body):
    lab = Lab(tmp_path)
    card, pull, approval = self_authored(lab)
    approval["body"] = body
    # The Manager interprets intent and selects the permalink. No prose is auto-approved.
    with pytest.raises(InvalidAgreement):
        lab.tool("confirm", card=card)
    proof = lab.tool("confirm", card=card, comment=approval["html_url"])
    assert proof["comment"] is None
    assert proof["pulls"][PR]["approval"] == approval["html_url"]
    assert proof["pulls"][PR]["head"] == HEAD
    lab.engine.tick()
    run = lab.active("Merge queue")
    assert run["context"]["evidence"] == proof
    Manager(lab.store, lab.project, lab.forge).preflight(lab.board()[card])
    lab.forge.merge(run)
    lab.act("Merge queue")
    assert lab.tool("close", card=card) == card


def test_pr_approval_comment_only_covers_its_own_delivery(tmp_path):
    lab = Lab(
        tmp_path,
        resources=[
            dict(type="github_repository", name="demo/project"),
            dict(type="github_repository", name="demo/consumer"),
        ],
    )
    card, pull, approval = self_authored(lab, (PR, OTHER))
    with pytest.raises(InvalidAgreement, match="current head"):
        lab.tool("confirm", card=card, comment=approval["html_url"])
    lab.forge.approve(url=OTHER)
    proof = lab.tool("confirm", card=card, comment=approval["html_url"])
    assert proof["pulls"][OTHER]["approval"] == lab.forge.pulls[OTHER]["reviews"][0]["html_url"]
    lab.engine.tick()
    lab.forge.merge(lab.active("Merge queue"))
    pull["comments_log"].remove(approval)
    with pytest.raises(InvalidAgreement):
        Manager(lab.store, lab.project, lab.forge).preflight(lab.board()[card])


def test_manager_selects_approval_separately_for_each_operator_pr(tmp_path):
    lab = Lab(
        tmp_path,
        resources=[
            dict(type="github_repository", name="demo/project"),
            dict(type="github_repository", name="demo/consumer"),
        ],
    )
    card, _, first = self_authored(lab, (PR, OTHER))
    second = operator_comment(lab.forge.pulls[OTHER], OTHER)
    with pytest.raises(InvalidAgreement):
        lab.tool("confirm", card=card, comment=first["html_url"])
    links = [first["html_url"], second["html_url"]]
    proof = lab.tool("confirm", card=card, comment=links)
    assert [proof["pulls"][url]["approval"] for url in (PR, OTHER)] == links


def test_preflight_rechecks_push_time_even_if_the_branch_returns_to_the_same_commit(tmp_path):
    lab = Lab(tmp_path)
    card, pull, approval = self_authored(lab)
    lab.tool("confirm", card=card, comment=approval["html_url"])
    pull["head"]["pushed_at"] = "2026-03-01T10:01:00Z"
    with pytest.raises(InvalidAgreement, match="push"):
        Manager(lab.store, lab.project, lab.forge).preflight(lab.board()[card])


def test_new_head_needs_fresh_consent_and_renewed_independent_review(tmp_path):
    lab = Lab(tmp_path)
    card, pull, approval = self_authored(lab)
    new = "b" * 40
    pull["head"].update(sha=new, pushed_at="2026-03-01T10:01:00Z")
    reviewer = pull["comments_log"][0]
    reviewer["body"] = reviewer["body"].replace(HEAD, new)
    approval["updated_at"] = "2026-03-01T10:02:00Z"
    with pytest.raises(InvalidAgreement, match="push"):
        lab.tool("confirm", card=card, comment=approval["html_url"])
    fresh = item("operator", PR + "#issuecomment-4", "Ship it", created_at="2026-03-01T10:03:00Z")
    pull["comments_log"].append(fresh)
    with pytest.raises(InvalidAgreement, match="fresh review"):
        lab.tool("confirm", card=card, comment=fresh["html_url"])


@pytest.mark.parametrize(
    "problem",
    [
        "other_author",
        "other_operator",
        "no_link",
        "other_pr",
        "inline",
        "empty",
        "no_push_time",
        "same_second",
        "missing_date",
        "wrong_link",
        "no_reviewer",
        "old_review",
        "withdrawn",
    ],
)
def test_operator_pr_comment_requires_current_consent_and_review(tmp_path, problem):
    lab = Lab(tmp_path)
    card, pull, approval = self_authored(lab)
    selected = approval["html_url"]
    if problem == "other_author":
        pull["user"]["login"] = "someone-else"
    elif problem == "other_operator":
        approval["user"]["login"] = "someone-else"
    elif problem == "no_link":
        del approval["html_url"]
    elif problem == "other_pr":
        approval["html_url"] = OTHER + "#issuecomment-3"
    elif problem == "inline":
        approval["html_url"] = PR + "#discussion_r3"
    elif problem == "empty":
        approval["body"] = "  "
    elif problem == "no_push_time":
        del pull["head"]["pushed_at"]
    elif problem == "same_second":
        pull["head"]["pushed_at"] = approval["created_at"]
    elif problem == "missing_date":
        del approval["created_at"]
    elif problem == "wrong_link":
        selected = PR + "#issuecomment-99"
    elif problem == "no_reviewer":
        pull["comments_log"].pop(0)
    elif problem == "old_review":
        note = pull["comments_log"][0]
        note["body"] = note["body"].replace(HEAD, "2" * 40)
    elif problem == "withdrawn":
        pull["comments_log"].append(item("operator", PR + "#issuecomment-4", "Wait"))
    with pytest.raises(InvalidAgreement):
        lab.tool("confirm", card=card, comment=selected)
    assert lab.board()[card]["acceptance"] is None


@pytest.mark.parametrize("landed", [False, True])
@pytest.mark.parametrize(
    "change", ["deleted", "edited", "replaced", "withdrawn", "changes", "review", "review_edit", "author"]
)
def test_operator_pr_comment_rechecked_before_integration_and_closure(tmp_path, landed, change):
    lab = Lab(tmp_path)
    card, pull, approval = self_authored(lab)
    lab.tool("confirm", card=card, comment=approval["html_url"])
    if landed:
        lab.engine.tick()
        lab.forge.merge(lab.active("Merge queue"))
        lab.act("Merge queue")
    if change == "deleted":
        pull["comments_log"].remove(approval)
    elif change == "edited":
        approval["body"] = "Please wait"
    elif change == "replaced":
        approval["html_url"] = PR + "#issuecomment-5"
    elif change == "withdrawn":
        pull["comments_log"].append(item("operator", PR + "#issuecomment-4", "Withdrawn"))
    elif change == "changes":
        pull["reviews"].append(
            item(
                "operator",
                PR + "#pullrequestreview-1",
                state="CHANGES_REQUESTED",
                submitted_at="2026-03-01T11:00:00Z",
            )
        )
    elif change == "review":
        pull["comments_log"].pop(0)
    elif change == "review_edit":
        pull["comments_log"][0]["body"] += "\nWithdrawn"
    elif change == "author":
        pull["user"]["login"] = "someone-else"
    with pytest.raises(InvalidAgreement):
        if landed:
            lab.tool("close", card=card)
        else:
            Manager(lab.store, lab.project, lab.forge).preflight(lab.board()[card])
    assert lab.forge.issues[ISSUE]["state"] == "open"


def invalidate_preflight(lab, card, monkeypatch, prepare):
    lab.forge.approve()
    lab.tool("confirm", card=card)
    r = lab.engine.reserve_next(lab.project)
    prepare(lab.store, r)  # Material left by a previous run before the queue starts.
    lab.forge.pulls[PR]["head"]["sha"] = "3" * 40
    monkeypatch.setattr(runtime, "GitHub", lambda *_: lab.forge)
    monkeypatch.setattr(runtime.codex, "execute", lambda *_: pytest.fail("Queue must not start a model"))

    class Apps:
        client = None

        def grants(self, *_):
            return {"demo/project": "fixture"}

    runtime.supervise(
        lab.store,
        r["id"],
        apps=Apps(),
        prepare=lambda *_: pytest.fail("Preflight should stop before checkout"),
    )
    assert lab.engine.collect(r["request"])
    assert "approval.invalidated" in [e["kind"] for e in lab.service.read("activity", {})]


@pytest.mark.parametrize("stage", ["preflight", "closure"])
@pytest.mark.parametrize("case", ["clean", "dirty", "custom"])
def test_stale_approval_rechecks_card_scratch(tmp_path, monkeypatch, stage, case):
    cfg = Project.parse(project())
    if case == "custom":
        cfg["pipelines"]["develop"]["states"]["close"]["on"]["stale"] = {"to": "develop"}
        cfg["pipelines"]["develop"]["states"]["merge"]["on"]["stale"] = {"to": "develop"}
    lab = Lab(tmp_path, **cfg)
    card = deliver(lab)
    session = next(e["session"] for e in lab.trace if e.get("worker") == "Reviewer")
    artifact = None

    def prepare(store, run, *_):
        nonlocal artifact
        artifact = workspace.directory(store, run) / ".tmp" / "output"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        if case != "clean":
            artifact.write_text("keep")
        return ()

    if stage == "preflight":
        invalidate_preflight(lab, card, monkeypatch, prepare)
        reason = "Delivery changed while waiting for integration"
    else:
        run = agreement(lab, card)
        prepare(lab.store, run)
        lab.forge.merge(run)
        lab.act("Merge queue")
        lab.forge.pulls[PR]["reviews"][-1]["state"] = "DISMISSED"
        with pytest.raises(InvalidAgreement) as exc:
            lab.tool("close", card=card)
        reason = str(exc.value)

    row = lab.board()[card]
    assert not row["acceptance"] and reason in row["reason"]
    assert lab.forge.issues[ISSUE]["state"] == "open"
    notices = [n for n in lab.service.read("overview", {})["notices"] if n["kind"] == "approval"]
    if case == "clean":
        assert row["phase"] == "approval" and len(notices) == 1
        return
    assert artifact.read_text() == "keep" and not notices
    if case == "custom":
        assert row["node"] == "develop" and row["reason"] == reason
        return
    assert row["phase"] == "work" and row["node"] == "review" and row["purpose"] == "resend"
    lab.engine.tick()
    retry = lab.active("Reviewer")
    assert retry["session"] == session
    assert "outside the card checkouts" in retry["context"]["previous_error"]
    assert reason in retry["context"]["previous_error"]


def test_restart_during_stale_closure_check_supersedes_approval(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    card = deliver(lab)
    land(lab, card)
    lab.forge.pulls[PR]["reviews"][-1]["state"] = "DISMISSED"

    def restart(store, review, cfg, apps):
        assert review["worker"] == "Reviewer" and apps is lab.service.apps
        lab.operator("card.restart", card=card)

    monkeypatch.setattr(workspace, "verify_review", restart)
    with pytest.raises(Error, match="Card changed during verification"):
        lab.tool("close", card=card)
    row = lab.board()[card]
    assert row["generation"] == 2 and row["phase"] != "approval"
    assert lab.forge.issues[ISSUE]["state"] == "open"


def test_coordinated_repositories_use_the_queue_identity(tmp_path):
    lab = Lab(
        tmp_path,
        apps=dict(default=A, review=B, queue=C),
        resources=[
            dict(
                type="github_repository", name=name, identities={"Reviewer": "review", "MergeQueue": "queue"}
            )
            for name in ("demo/project", "demo/consumer")
        ],
    )
    card = deliver(lab, (PR, OTHER))
    lab.forge.approve()
    with pytest.raises(Error, match="current head"):
        lab.tool("confirm", card=card)
    lab.forge.approve(url=OTHER)
    lab.tool("confirm", card=card)
    lab.engine.tick()
    run = lab.active("Merge queue")
    assert list(run["context"]["evidence"]["pulls"]) == [PR, OTHER]
    lab.forge.merge(run)
    Manager(lab.store, lab.project, lab.forge).preflight(lab.board()[card])
    lab.forge.merge(run, url=OTHER)
    lab.act("Merge queue")
    assert lab.tool("close", card=card)
    assert [r["actor"] for r in lab.trace if r["operation"] == "github.writes"] == [
        "example[bot]",
        "example[bot]",
        "review[bot]",
        "review[bot]",
        "admin[bot]",
        "admin[bot]",
        "example[bot]",
    ]
    assert lab.board()[card]["closed"] and not lab.service.read("overview", {})["notices"]


@pytest.mark.parametrize(
    ("problem", "expected_error"),
    [
        (None, None),
        ("changed_head", "differs from the approved delivery"),
        ("dismissed", "Approval was withdrawn"),
        ("replacement_review", "configured operator"),
        ("wrong_author", "configured operator"),
        ("other_revision", "unrelated revision"),
        ("wrong_target", "must land on its configured target"),
    ],
)
def test_verify_landing_requires_the_original_approval_and_revision(tmp_path, problem, expected_error):
    lab = Lab(tmp_path)
    card = deliver(lab)
    run = agreement(lab, card)
    before = lab.board()[card]
    pull = lab.forge.pulls[PR]
    review = pull["reviews"][0]
    assert before["acceptance"]["pulls"][PR]["approval"] == review["html_url"]
    assert before["acceptance"]["pulls"][PR]["head"] == HEAD
    lab.forge.merge(run)
    if problem == "changed_head":
        adjusted = "b" * 40
        pull["head"]["sha"] = adjusted
        review["commit_id"] = adjusted
        pull["comments_log"].append(
            item(run["config"]["identity"]["demo/project"], PR + "#issuecomment-44", f"{HEAD} to {adjusted}")
        )
    if problem in {"dismissed", "replacement_review", "wrong_author", "other_revision"}:
        # A later valid approval passes the current-head check. The original
        # review must still independently satisfy the recorded agreement.
        lab.forge.approve(head=HEAD)
    if problem == "dismissed":
        review["state"] = "DISMISSED"
    elif problem == "replacement_review":
        pull["reviews"].remove(review)
    elif problem == "wrong_author":
        review["user"]["login"] = "someone-else"
    elif problem == "other_revision":
        review["commit_id"] = "c" * 40
    elif problem == "wrong_target":
        pull["base"]["ref"] = "not-main"
    lab.act("Merge queue")
    if expected_error:
        with pytest.raises(Error, match=expected_error):
            lab.tool("close", card=card)
        assert lab.forge.issues[ISSUE]["state"] == "open" and not lab.board()[card]["closed"]
    else:
        # The source may already have been closed manually. Verification should
        # complete the original saved route without publishing twice.
        lab.forge.issues[ISSUE]["state"] = "closed"
        assert lab.tool("close", card=card) == card
        after = lab.board()[card]
        assert after["closed"] and after["generation"] == before["generation"]
        assert after["snapshot"]["revision"] == before["snapshot"]["revision"]
        assert not lab.pending
    assert [r["action"] for r in lab.trace if r["operation"] == "github.writes"] == [
        "publish",
        "report",
        "merge",
    ]


@pytest.mark.parametrize("by_comment", [False, True])
def test_late_request_for_changes_prevents_closure(tmp_path, by_comment):
    lab = Lab(tmp_path)
    card = deliver(lab)
    pull = lab.forge.pulls[PR]
    if by_comment:
        decision = item("operator", ISSUE + "#issuecomment-6", "Proceed", created_at="2026-03-01T10:00:00Z")
        lab.forge.issues[ISSUE]["comments_log"].append(decision)
        pull.update(created_at="2026-03-01T11:00:00Z")
        with pytest.raises(InvalidAgreement, match="created after"):
            lab.tool("confirm", card=card, comment=decision["html_url"])
        decision["updated_at"] = "2026-03-01T12:00:00Z"
        lab.tool("confirm", card=card, comment=decision["html_url"])
        lab.engine.tick()
    else:
        agreement(lab, card)
    pull["reviews"].append(
        item(
            "operator",
            PR + "#no",
            state="CHANGES_REQUESTED",
            commit_id=HEAD,
            submitted_at="2026-03-01T12:25:00Z",
        )
    )
    lab.forge.merge(lab.active("Merge queue"))
    lab.act("Merge queue")
    with pytest.raises(InvalidAgreement):
        lab.tool("close", card=card)
    assert lab.forge.issues[ISSUE]["state"] == "open" and not lab.board()[card]["closed"]


def test_rejected_integration_returns_to_development(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    agreement(lab, card)
    lab.act("Merge queue", "decline", reason="Substantive work needed")
    assert lab.active("Developer")["context"]["links"]["delivery"] == PR
    assert not lab.board()[card]["acceptance"]
    assert lab.forge.issues[ISSUE]["state"] == "open"


def analyst_project(tmp_path):
    # A custom research pipeline can still specify its own independent review.
    cfg = documents.seed()
    cfg.update(label="build", schedules={})
    cfg["workers"]["Analyst"] = {"role": "Custom"}
    cfg["steps"]["develop"] = {
        "worker": "Analyst",
        "prompt": "Publish an analysis. {{choices}}",
        "choices": {"ready": {"prompt": "Request review.", "require": ["links.report"]}},
    }
    cfg["pipelines"]["develop"]["states"]["develop"]["on"] = {"ready": {"to": "review"}}
    return Lab(tmp_path, **cfg)


def test_custom_report_needs_review_and_current_operator_agreement(tmp_path):
    lab = analyst_project(tmp_path)
    card = intake(lab)
    report = ISSUE + "#issuecomment-1"
    notes = lab.forge.issues[ISSUE]["comments_log"]
    notes.append(item("example[bot]", report, "Report\n" + prompts.signature(lab.active("Analyst"))))
    lab.act("Analyst", links={"task": ISSUE, "report": report})
    lab.act("Reviewer", "accept")
    assert lab.board()[card]["phase"] != "approval" and lab.active("Reviewer")["purpose"] == "resend"
    notes.append(
        item(
            "example[bot]",
            ISSUE + "#issuecomment-2",
            "Approved " + report + "\n" + prompts.signature(lab.active("Reviewer")),
        )
    )
    lab.act("Reviewer", "accept")
    original = notes.pop()  # A publication can disappear before approval.
    with pytest.raises(Error, match="agreement"):
        lab.tool("confirm", card=card)
    consent = ISSUE + "#issuecomment-3"
    notes.append(item("operator", consent, "I accept this report"))
    with pytest.raises(Error, match="Reviewer"):
        lab.tool("confirm", card=card, comment=consent)
    notes.append(original)
    lab.tool("confirm", card=card, comment=consent)
    lab.engine.tick()
    assert lab.board()[card]["phase"] == "verify" and not lab.pending
    notes[1]["body"] = "Wait"
    with pytest.raises(InvalidAgreement, match="agreement changed"):
        lab.tool("close", card=card)
    assert lab.board()[card]["phase"] == "approval" and not lab.board()[card]["acceptance"]
    notes[1]["body"] = "I accept this report"
    lab.tool("confirm", card=card, comment=consent)
    notes[0]["body"] += " New conclusion"
    with pytest.raises(InvalidAgreement, match="report changed"):
        lab.tool("close", card=card)
    assert lab.board()[card]["phase"] == "approval" and not lab.board()[card]["acceptance"]
    notes[0]["body"] = notes[0]["body"].removesuffix(" New conclusion")
    lab.tool("confirm", card=card, comment=consent)
    lab.tool("close", card=card)
    assert lab.forge.issues[ISSUE]["state"] == "closed"


def test_revised_custom_report_needs_review_and_consent_for_the_latest_text(tmp_path):
    lab = analyst_project(tmp_path)
    card = intake(lab)
    url = ISSUE + "#issuecomment-14"
    notes = lab.forge.issues[ISSUE]["comments_log"]
    developer = lab.act("Analyst", links={"task": ISSUE, "report": url})
    reviewer = lab.active("Reviewer")
    signature = prompts.signature(reviewer)
    notes.extend(
        [
            item(
                "example[bot]",
                url,
                "Revised\n" + prompts.signature(developer),
                updated_at="2026-03-03T20:00:00Z",
            ),
            item(
                "example[bot]",
                ISSUE + "#issuecomment-15",
                "Read " + url + "\n" + signature,
                created_at="2026-03-02T20:00:00Z",
            ),
            item(
                "example[bot]",
                ISSUE + "#issuecomment-16",
                "Old link " + url + "0\n" + signature,
                created_at="2026-03-04T20:00:00Z",
            ),
            item("operator", ISSUE + "#issuecomment-17", "I accept", created_at="2026-03-02T20:10:00Z"),
        ]
    )
    notes[0]["updated_at"] = "2026-03-01T20:00:00Z"
    lab.act("Reviewer", "accept")
    assert lab.board()[card]["phase"] == "approval"
    notes[0]["updated_at"] = "2026-03-03T20:00:00Z"
    with pytest.raises(InvalidAgreement, match="operator"):
        lab.tool("confirm", card=card, comment=notes[3]["html_url"])
    notes[3].update(updated_at="2026-03-04T23:00:00Z")
    with pytest.raises(InvalidAgreement, match="after its review"):
        lab.tool("confirm", card=card, comment=notes[3]["html_url"])
    notes.append(
        item(
            "example[bot]",
            ISSUE + "#issuecomment-18",
            "Reviewed " + url + "\n" + signature,
            created_at="2026-03-04T20:00:00Z",
        )
    )
    lab.tool("confirm", card=card, comment=notes[3]["html_url"])
    lab.tool("close", card=card)
    assert lab.board()[card]["closed"]


def test_unrelated_label_and_pull_do_not_delay_closure_after_lost_ack(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    issue = lab.forge.issues[ISSUE]
    issue["labels"].append(dict(name="release"))
    land(lab, card)
    unrelated = PR + "1"
    lab.forge.pulls[unrelated] = deepcopy(lab.forge.pulls[PR])
    lab.forge.pulls[unrelated].update(html_url=unrelated, merged=False, state="open", base={"ref": "stable"})
    lab.forge.lose_close = True
    with pytest.raises(Error, match="acknowledgement"):
        lab.tool("close", card=card)
    assert issue["state"] == "closed" and not lab.board()[card]["closed"]
    lab.tool("close", card=card)
    assert lab.board()[card]["closed"]
    assert len([r for r in lab.trace if r.get("action") == "close"]) == 1


def test_passive_manager_can_apply_project_label_only(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open(label="misc")
    with lab.store.transaction() as tx:
        tx.execute("INSERT INTO profiles VALUES('projecthelper','ProjectManager',?,1)", lab.project)
        pm = tx.one("SELECT * FROM profiles WHERE role='ProjectManager'")

    def label(name):
        return lab.service.staff(pm, "label", dict(label=name, issue=ISSUE))

    with pytest.raises(Error, match="intake label"):
        label("external")
    with pytest.raises(Error, match="outside"):
        lab.service.staff(pm, "intake", dict(issue=ISSUE))
    with pytest.raises(Error, match="open issues"):
        lab.tool("intake", issue=ISSUE)
    label("build")
    label("build")
    assert len(lab.forge.issues[ISSUE]["labels"]) == 2
    assert lab.tool("intake", issue=ISSUE)
    with lab.store.transaction(read=True) as tx:
        assert not tx.one("SELECT 1 FROM options WHERE name LIKE 'label-%'")


@pytest.mark.parametrize("change_head", [True, False])
def test_rework_requires_fresh_review_and_operator_approval(tmp_path, change_head):
    lab = Lab(tmp_path)
    card = deliver(lab)
    comments = lab.forge.issues[ISSUE]["comments_log"]
    consent = ISSUE + "#issuecomment-42"
    comments.append(item("operator", consent, "Approved"))
    lab.tool("confirm", card=card, comment=consent)
    lab.engine.tick()
    lab.act(queues.NAME, "decline", reason="Check failed on the latest base")
    assert lab.active("Developer")["context"]["reason"] == "Check failed on the latest base"
    pull = lab.forge.pulls[PR]
    if change_head:
        pull["head"]["sha"] = "e" * 40
    lab.act("Developer", links={"task": ISSUE, "delivery": PR})
    review = lab.active("Reviewer")
    assert review["context"]["fresh_review"]
    lab.act("Reviewer", "accept")
    retry = lab.active("Reviewer")
    assert "signed Reviewer" in retry["context"]["previous_error"]
    lab.forge.report(retry, head=pull["head"]["sha"])
    lab.act("Reviewer", "accept")
    with pytest.raises(Error, match="fresh review"):
        lab.tool("confirm", card=card, comment=consent)
    lab.forge.approve(head=pull["head"]["sha"])
    lab.tool("confirm", card=card)
    lab.engine.tick()
    assert lab.active(queues.NAME)["context"]["evidence"]["pulls"][PR]["head"] == pull["head"]["sha"]
