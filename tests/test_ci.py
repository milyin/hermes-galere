"""Approval cards, readiness and merge enforcement against simulated GitHub and real Git."""

from urllib.parse import parse_qs, urlsplit

import pytest

from galere import documents
from galere.github import GitHub, Unavailable
from galere.store import Error

from .fake import HEAD, ISSUE, PR, Lab
from .queue_fixture import REPO, SECOND, Repo, integration_lab, resource
from .test_cards import change
from .test_manager import OTHER, deliver, intake, review_again


def action(job=100, name="Build on macOS", conclusion="success", repo=REPO, head=HEAD):
    return dict(
        id=job,
        head_sha=head,
        details_url=f"https://github.com/{repo}/actions/runs/50/job/{job}",
        status="completed" if conclusion else "queued",
        conclusion=conclusion,
        name=name,
    )


class Actions:
    def __init__(self, forge):
        forge.pages = GitHub.pages.__get__(self)
        self.checks = {REPO: [action()], SECOND: []}
        self.statuses = {REPO: [], SECOND: []}

    def api(self, repo, path):
        endpoint = urlsplit(path)
        query = parse_qs(endpoint.query)
        page = int(query["page"][0])
        assert query["per_page"] == ["100"]
        if endpoint.path.endswith("/check-runs"):
            assert query["filter"] == ["latest"]
            rows, key = self.checks[repo], "check_runs"
        else:
            assert endpoint.path.endswith("/status")
            rows, key = self.statuses[repo], "statuses"
        if isinstance(rows, Exception):
            raise rows
        return {"total_count": len(rows), key: rows[(page - 1) * 100 : page * 100]}


def decision(lab, card):
    current = lab.service.read("detail", dict(card=card))
    return dict(
        card=card, generation=current["card"]["generation"], decision_revision=current["decision_revision"]
    )


def notice(lab):
    return next(n for n in lab.service.read("overview", {})["notices"] if n["kind"] == "approval")


def test_reviewed_drafts_and_live_results_across_repositories(tmp_path):
    lab = Lab(tmp_path, resources=[resource(), resource(SECOND)])
    api = Actions(lab.forge)
    api.checks[SECOND] = [action(i, repo=SECOND) for i in range(1000, 1100)] + [
        action(112, "Integration tests", "failure", SECOND)
    ]
    api.statuses[SECOND] = [dict(context="Coverage", state="error")]
    card = intake(lab)
    for url in (PR, OTHER):
        lab.forge.publish(lab.active("Developer"), url)
        lab.forge.pulls[url]["draft"] = True
    lab.act("Developer", links={"task": ISSUE, "delivery": PR, "delivery-2": OTHER})
    assert all(p["draft"] for p in lab.forge.pulls.values())
    for url in (PR, OTHER):
        lab.forge.report(lab.active("Reviewer"), url)
    lab.act("Reviewer", "accept")
    first, second = notice(lab)["ci"]
    assert first["url"] == PR and second["url"] == OTHER and first["head"] == second["head"] == HEAD
    assert not first["draft"] and not second["draft"]
    assert [first["state"], second["state"]] == ["Passed", "Failed"]
    assert second["problems"][0]["url"] == action(112, repo=SECOND)["details_url"]
    assert [p["state"] for p in second["problems"]] == ["failure", "error"]
    api.checks[REPO] = Unavailable("private error")
    api.checks[SECOND] = [action(113, "Lint", None, SECOND)]
    api.statuses[SECOND] = []
    live = lab.service.read("delivery_ci", dict(card=card))
    assert [p["state"] for p in live] == ["Unknown", "Pending"]
    assert "private error" not in str(live)
    lab.reconcile_sources()
    assert live == notice(lab)["ci"]


@pytest.mark.parametrize("legacy", [False, True])
def test_draft_promotion_requires_current_reviewed_set(tmp_path, legacy):
    lab = Lab(tmp_path, resources=[resource(), resource(SECOND)])
    card = intake(lab)
    for url in (PR, OTHER):
        lab.forge.publish(lab.active("Developer"), url)
        lab.forge.pulls[url]["draft"] = True
    lab.act("Developer", links={"task": ISSUE, "delivery": PR, "delivery-2": OTHER})
    for url in (PR, OTHER):
        lab.forge.report(lab.active("Reviewer"), url)
    if legacy:
        use_legacy_receipts(lab, card)
    lab.reply(lab.active("Reviewer")["request"], "accept")
    lab.forge.pulls[OTHER]["head"]["sha"] = "2" * 40
    lab.engine.tick()
    assert all(p["draft"] for p in lab.forge.pulls.values())
    lab.forge.pulls[OTHER]["head"]["sha"] = HEAD
    lab.operator("card.park", card=card)
    lab.reconcile_sources()
    assert all(p["draft"] for p in lab.forge.pulls.values())
    lab.operator("card.unpark", card=card)
    lab.reconcile_sources()
    assert not any(p["draft"] for p in lab.forge.pulls.values())


def test_failed_promotion_survives_restart_without_conveying_approval(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    card = intake(lab)
    lab.forge.publish(lab.active("Developer"))
    lab.forge.pulls[PR]["draft"] = True
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    lab.forge.report(lab.active("Reviewer"))

    def fail(*args, **kwargs):
        raise Unavailable("Readiness update unavailable")

    with monkeypatch.context() as context:
        context.setattr(lab.forge, "set_draft", fail)
        lab.act("Reviewer", "accept")
        assert notice(lab)["ci"][0]["draft"]
        lab.operator("card.ci", **decision(lab, card), ignore_failed_ci=True)
        lab.operator("card.read", **decision(lab, card), read=True)
        with pytest.raises(Error, match="ready PR"):
            lab.tool("confirm", card=card)
        assert not lab.board()[card]["acceptance"]
    lab.boot()
    review_again(lab, card)
    assert not notice(lab)["ci"][0]["draft"]
    assert not notice(lab)["decision_read"]
    assert lab.service.read("detail", dict(card=card))["ignore_failed_ci"] is None
    with pytest.raises(Error, match="operator"):
        lab.tool("confirm", card=card)


def test_premature_ready_returns_to_developer(tmp_path):
    lab = Lab(tmp_path)
    card = intake(lab)
    lab.forge.publish(lab.active("Developer"))
    lab.forge.pulls[PR]["draft"] = False
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    assert lab.board()[card]["node"] == "develop"
    assert "draft" in lab.board()[card]["reason"]


def test_read_only_during_decision_and_reset_on_restart(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    assert not notice(lab)["decision_read"]
    lab.operator("card.read", **decision(lab, card), read=True)
    lab.boot()
    lab.reconcile_sources()
    assert notice(lab)["decision_read"]
    lab.operator("card.read", **decision(lab, card), read=False)
    assert not notice(lab)["decision_read"]
    lab.operator("card.read", **decision(lab, card), read=True)
    lab.operator("card.restart", card=card)
    with pytest.raises(Error):
        lab.operator("card.read", **decision(lab, card), read=True)
    assert "decision_read" not in lab.service.read("detail", dict(card=card))["card"]


@pytest.mark.parametrize(
    "project,override,allow",
    [(False, None, False), (False, True, True), (True, None, True), (True, False, False)],
)
def test_queue_rejects_entire_set_unless_failure_ignored(tmp_path, monkeypatch, project, override, allow):
    first, second = Repo(tmp_path / "first"), Repo(tmp_path / "second")
    lab, card, run = integration_lab(tmp_path, monkeypatch, first, second=second)
    api = Actions(lab.forge)
    api.checks[REPO] = [action(head=first.head)]
    lab.forge.pulls[OTHER]["mergeable_state"] = "unstable"
    api.checks[SECOND] = [action(112, "Unit tests", "failure", SECOND, second.head)]
    api.statuses[SECOND] = [dict(context="Coverage", state="failure")]
    change(lab, lambda cfg: cfg.update(ignore_failed_ci=project))
    with pytest.raises(Error):
        lab.operator("card.ci", **decision(lab, card), ignore_failed_ci="false")
    lab.operator("card.ci", **decision(lab, card), ignore_failed_ci=not allow)
    lab.operator("card.ci", **decision(lab, card), ignore_failed_ci=override)
    detail = lab.service.read("detail", dict(card=card))
    assert detail["ignore_failed_ci"] is override and detail["project_ignore_failed_ci"] is project
    result, detail = run()
    if allow:
        assert result["result"] == "ready" and lab.forge.writes == [REPO, SECOND], detail
    else:
        assert result["result"] == "decline" and not lab.forge.writes, detail
        assert OTHER in lab.board()[card]["reason"]
        assert lab.board()[card]["node"] == "develop"


def test_pending_and_unavailable_are_not_failures(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo")
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo)
    api = Actions(lab.forge)
    lab.operator("card.ci", **decision(lab, card), ignore_failed_ci=True)
    api.checks[REPO] = [action(head=repo.head, conclusion=None)]
    result, detail = run()
    assert result["result"] == "ci_pending" and not lab.forge.writes, detail
    assert not lab.engine.reserve_next(lab.project)
    assert not lab.board()[card]["failures"]
    lab.t += 31
    api.checks[REPO] = Unavailable("no permission")
    result, detail = run()
    assert result["result"] == "retry" and not lab.forge.writes, detail
    lab.t += 31
    api.checks[REPO] = [action(head=repo.head)]
    result, detail = run()
    assert result["result"] == "ready", detail


def test_queue_rechecks_ci_after_preparation(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo")
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo)
    calls = []

    def pages(name, path, *, key):
        if key == "statuses":
            calls.append(name)
            return [] if len(calls) == 1 else [dict(context="Build", state="failure")]
        return []

    lab.forge.pages = pages
    result, detail = run()
    assert result["result"] == "decline" and not lab.forge.writes, detail


@pytest.mark.parametrize("change", ["draft", "withdrawn", "peer"])
def test_ignore_ci_still_requires_current_approval_before_every_write(tmp_path, monkeypatch, change):
    first, second = Repo(tmp_path / "first"), Repo(tmp_path / "second")
    lab, card, run = integration_lab(tmp_path, monkeypatch, first, second=second)
    lab.operator("card.ci", **decision(lab, card), ignore_failed_ci=True)
    calls = []

    def pages(name, path, *, key):
        if name == SECOND and key == "statuses":
            calls.append(name)
            if len(calls) == 2:
                if change == "draft":
                    lab.forge.pulls[OTHER]["draft"] = True
                elif change == "withdrawn":
                    lab.forge.pulls[OTHER]["reviews"][0]["state"] = "DISMISSED"
                else:
                    lab.forge.pulls[OTHER]["head"]["sha"] = "2" * 40
            return [dict(context="Build", state="failure")]
        return []

    lab.forge.pages = pages
    result, detail = run()
    assert result["result"] == "stale" and not lab.forge.writes, detail


def test_old_project_defaults_to_enforcing_ci():
    assert not documents.seed()["ignore_failed_ci"]
    documents.validate_base("project", documents.installed("project").replace("ignore_failed_ci: false", ""))


def promoted(lab):
    card = intake(lab)
    lab.forge.publish(lab.active("Developer"))
    lab.forge.pulls[PR]["draft"] = True
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    lab.forge.report(lab.active("Reviewer"))
    lab.act("Reviewer", "accept")
    assert not lab.forge.pulls[PR]["draft"]
    return card


def test_old_decision_cannot_change_rework_or_next_approval(tmp_path):
    from .test_manager import republish
    from .test_reports import reply

    lab = Lab(tmp_path)
    card = promoted(lab)
    request = decision(lab, card)
    lab.operator("card.ci", **request, ignore_failed_ci=True)
    evidence = reply(lab, text="Please revise")
    lab.tool("feedback", card=card, evidence=evidence, worker="Developer")
    with pytest.raises(Error):
        lab.operator("card.ci", **request, ignore_failed_ci=True)
    lab.engine.tick()
    assert lab.forge.pulls[PR]["draft"]
    head = "b" * 40
    republish(lab, head)
    lab.forge.report(lab.active("Reviewer"), head=head)
    lab.act("Reviewer", "accept")
    assert not lab.forge.pulls[PR]["draft"]
    lab.boot()
    with pytest.raises(Error):
        lab.operator("card.read", **request, read=True)
    with pytest.raises(Error):
        lab.operator("card.ci", **request, ignore_failed_ci=True)
    assert not notice(lab)["decision_read"]
    lab.forge.approve(head=head)
    lab.tool("confirm", card=card)
    with pytest.raises(Error):
        lab.operator("card.ci", **request, ignore_failed_ci=True)
    queued = lab.service.read("detail", dict(card=card))
    assert queued["ignore_failed_ci"] is None
    for value in (True, False):
        lab.operator(
            "card.ci",
            card=card,
            generation=1,
            decision_revision=queued["decision_revision"],
            ignore_failed_ci=value,
        )
    assert lab.engine.reserve_next(lab.project)["context"]["ignore_failed_ci"] is False


@pytest.mark.parametrize("route", ["feedback", "review", "decline", "develop", "default"])
def test_promoted_pr_returns_to_draft_for_fresh_work(tmp_path, route):
    from .test_manager import A, B, republish, restart_for_rework, start_review_again
    from .test_reports import reply

    repo = resource()
    repo.update(identities=dict(Reviewer="other"))
    lab = Lab(tmp_path, resources=[repo], apps=dict(default=A, other=B))
    card = promoted(lab)
    if route == "feedback":
        evidence = reply(lab, text="Check again")
        lab.tool("feedback", card=card, evidence=evidence, worker="Reviewer")
        lab.engine.tick()
    elif route in {"review", "decline"}:
        start_review_again(lab, card)
        assert lab.forge.pulls[PR]["draft"]
        if route == "decline":
            lab.forge.pulls[PR]["draft"] = False
            lab.act("Reviewer", "decline", reason="Please revise.")
    else:
        restart_for_rework(lab, card, "develop" if route == "develop" else None)
    assert lab.forge.pulls[PR]["draft"]
    if route in {"decline", "develop", "default"}:
        republish(lab, HEAD)
    lab.forge.report(lab.active("Reviewer"))
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, delivery=PR))
    assert lab.board()[card]["phase"] == "approval"
    assert not lab.forge.pulls[PR]["draft"]


@pytest.mark.parametrize("field", ["user", "body", "head"])
def test_return_to_draft_requires_the_verified_publication(tmp_path, field):
    from .test_manager import start_review_again

    lab = Lab(tmp_path)
    card = promoted(lab)
    pull = lab.forge.pulls[PR]
    pull[field] = dict(user={"login": "operator"}, body="Other task", head={"sha": "2" * 40})[field]
    start_review_again(lab, card)
    assert not pull["draft"]


def use_legacy_receipts(lab, card):
    """Match the publication fields stored before draft management."""
    with lab.store.transaction() as tx:
        tx.execute(
            """UPDATE runs SET metrics=json_remove(metrics, '$.drafts', '$.reviewed_heads')
               WHERE card=? AND json_extract(metrics, '$.published') IN ('delivery', 'review')""",
            card,
        )


def legacy_delivery(lab):
    card = promoted(lab)
    use_legacy_receipts(lab, card)
    lab.boot()
    return card


@pytest.mark.parametrize("route", ["restart", "feedback"])
@pytest.mark.parametrize("outage", [False, True])
def test_legacy_delivery_becomes_ready_after_fresh_review(tmp_path, monkeypatch, route, outage):
    from .test_manager import start_review_again
    from .test_reports import reply

    lab = Lab(tmp_path)
    card = legacy_delivery(lab)
    if route == "restart":
        start_review_again(lab, card)
    else:
        evidence = reply(lab, text="Please review again")
        lab.tool("feedback", card=card, worker="Reviewer", evidence=evidence)
        lab.engine.tick()
    assert lab.forge.pulls[PR]["draft"]
    lab.forge.report(lab.active("Reviewer"))
    attempts = []
    update = lab.forge.set_draft

    def promote(url, pull, *, draft):
        attempts.append((url, draft))
        if outage and len(attempts) == 1:
            raise Unavailable("Readiness update failed")
        return update(url, pull, draft=draft)

    monkeypatch.setattr(lab.forge, "set_draft", promote)
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, delivery=PR))
    assert attempts == [(PR, False)]
    assert notice(lab)["ci"][0]["draft"] is outage
    lab.boot()
    lab.reconcile_sources()
    lab.reconcile_sources()
    assert attempts == [(PR, False)] * (2 if outage else 1)
    assert not lab.forge.pulls[PR]["draft"]
    assert not lab.board()[card]["acceptance"]
    lab.forge.approve()
    assert PR in lab.tool("confirm", card=card)["pulls"]


@pytest.mark.parametrize("draft", [True, False])
def test_legacy_operator_pr_is_never_toggled(tmp_path, monkeypatch, draft):
    from .test_manager import operator_comment

    lab = Lab(tmp_path)
    card = legacy_delivery(lab)
    pull = lab.forge.pulls[PR]
    operator_comment(pull, PR)
    pull["draft"] = draft
    monkeypatch.setattr(lab.forge, "set_draft", lambda *a, **kw: pytest.fail("Changed operator PR"))
    review_again(lab, card)
    lab.reconcile_sources()
    assert pull["draft"] is draft


def test_legacy_promotion_needs_fresh_review_and_live_owner(tmp_path):
    from galere.manager import Manager

    from .test_manager import operator_comment, start_review_again

    lab = Lab(tmp_path)
    card = legacy_delivery(lab)
    pull = lab.forge.pulls[PR]
    pull["draft"] = True
    lab.reconcile_sources()
    assert pull["draft"]

    start_review_again(lab, card)
    lab.forge.report(lab.active("Reviewer"))
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, delivery=PR))
    assert not pull["draft"]
    pull["draft"] = True
    earlier = lab.forge.pull_record(PR)
    operator_comment(pull, PR)
    manager = Manager(lab.store, lab.project, lab.forge)
    manager.refresh_pulls(manager.card(card), {PR: earlier})
    assert pull["draft"]
