"""Approval cards, readiness and merge enforcement against simulated GitHub and real Git."""

from urllib.parse import parse_qs, urlsplit

import pytest

from galere import documents
from galere.github import GitHub, Unavailable
from galere.store import Error, encode

from .fake import HEAD, ISSUE, PR, Lab, item
from .queue_fixture import REPO, SECOND, Repo, integration_lab, resource
from .test_cards import change
from .test_manager import OTHER, A, B, deliver, intake, review_again


def action(job=100, name="Build on macOS", conclusion="success", repo=REPO, head=HEAD):
    return dict(
        id=job,
        head_sha=head,
        details_url=f"https://github.com/{repo}/actions/runs/50/job/{job}",
        status="completed" if conclusion else "queued",
        conclusion=conclusion,
        name=name,
    )


def suite(head=HEAD, status="pending", jobs=0):
    return dict(
        id=42,
        head_sha=head,
        status=status,
        latest_check_runs_count=jobs,
        conclusion="success" if status == "completed" else None,
        app={"name": "GitHub Actions"},
    )


class Actions:
    def __init__(self, forge):
        forge.pages = GitHub.pages.__get__(self)
        self.checks = {REPO: [action()], SECOND: []}
        self.suites = {REPO: [], SECOND: []}
        self.statuses = {REPO: [], SECOND: []}

    def api(self, repo, path):
        endpoint = urlsplit(path)
        query = parse_qs(endpoint.query)
        page = int(query["page"][0])
        assert query["per_page"] == ["100"]
        if endpoint.path.endswith("/check-runs"):
            assert query["filter"] == ["latest"]
            rows, key = self.checks[repo], "check_runs"
        elif endpoint.path.endswith("/check-suites"):
            rows, key = self.suites[repo], "check_suites"
        else:
            assert endpoint.path.endswith("/status")
            rows, key = self.statuses[repo], "statuses"
        if isinstance(rows, Exception):
            raise rows
        response = {"total_count": len(rows), key: rows[(page - 1) * 100 : page * 100]}
        if key == "statuses" and not rows:
            response["state"] = "pending"
        return response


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


@pytest.fixture
def reviewed_drafts(tmp_path):
    lab = Lab(
        tmp_path,
        apps=dict(default=A, review=B),
        resources=[dict(resource(repo), identities={"Reviewer": "review"}) for repo in (REPO, SECOND)],
    )
    card = intake(lab)
    for url in (PR, OTHER):
        lab.forge.publish(lab.active("Developer"), url)
        lab.forge.pulls[url]["draft"] = True
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR, **{"delivery-2": OTHER}))
    reviewer = lab.active("Reviewer")
    for url in (PR, OTHER):
        lab.forge.report(reviewer, url)
        lab.forge.pulls[url]["comments_log"][-1].update(created_at="2026-03-01T09:30:00Z")
    return lab, card, reviewer["config"]["signature"]


@pytest.mark.parametrize(
    "peer", ["formal", "comment", "missing", "edited", "head", "incomplete", "issue_incomplete", "current"]
)
def test_readiness_retry_checks_each_peer_review_after_restart(reviewed_drafts, monkeypatch, peer):
    lab, card, signature = reviewed_drafts
    writes = []
    update = lab.forge.set_draft
    read = lab.forge.pull
    read_issue = lab.forge.issue

    def promote(url, pull, *, draft):
        writes.append((url, draft))
        return update(url, pull, draft=draft)

    def unavailable(*args, **kwargs):
        raise Unavailable("Readiness update unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(lab.forge, "set_draft", unavailable)
        lab.act("Reviewer", "accept")
    pull = lab.forge.pulls[OTHER]
    notes = pull["comments_log"]
    if peer == "formal":
        pull["reviews"].append(
            item(
                "review[bot]",
                OTHER + "#pullrequestreview-1",
                signature,
                state="CHANGES_REQUESTED",
                commit_id=HEAD,
                submitted_at="2026-03-01T11:00:00Z",
            )
        )
    elif peer == "comment":
        notes.append(
            item(
                "review[bot]",
                OTHER + "#issuecomment-2",
                f"Changes requested. I withdraw my acceptance.\n{HEAD}\n{signature}",
                created_at="2026-03-01T11:00:00Z",
            )
        )
    elif peer == "missing":
        notes.clear()
    elif peer == "edited":
        notes[0]["body"] = "Updated notes\n" + notes[0]["body"]
    elif peer == "head":
        pull["head"]["sha"] = "2" * 40

    def observe(url, *, verify_counts=False):
        if peer == "incomplete" and verify_counts and url == OTHER:
            raise Unavailable("The pull request comments count changed during collection.")
        return read(url, verify_counts=verify_counts)

    def observe_issue(url, *, verify_counts=False):
        if peer == "issue_incomplete" and verify_counts:
            raise Unavailable("The issue comments count changed during collection.")
        return read_issue(url, verify_counts=verify_counts)

    monkeypatch.setattr(lab.forge, "pull", observe)
    monkeypatch.setattr(lab.forge, "issue", observe_issue)
    monkeypatch.setattr(lab.forge, "set_draft", promote)
    lab.boot()
    trace = list(lab.trace)
    for _ in range(2):
        lab.reconcile_sources()
        assert [p["draft"] for p in notice(lab)["ci"]] == [peer != "current"] * 2
    assert writes == ([(PR, False), (OTHER, False)] if peer == "current" else [])
    assert lab.trace == trace and not lab.board()[card]["acceptance"]


@pytest.mark.parametrize("lost_response", [False, True])
def test_withdrawal_between_readiness_writes_blocks_dependent_through_restart(
    reviewed_drafts, monkeypatch, lost_response
):
    from .test_admission import CHILD, checked_action, sources

    lab, card, signature = reviewed_drafts
    writes = []
    update = lab.forge.set_draft

    def promote(url, pull, *, draft):
        result = update(url, pull, draft=draft)
        writes.append((url, draft))
        if url == PR:
            lab.forge.pulls[PR]["comments_log"].append(
                item(
                    "review[bot]",
                    PR + "#issuecomment-2",
                    f"Changes requested. I withdraw my acceptance.\n{HEAD}\n{signature}",
                    created_at="2026-03-01T11:00:00Z",
                )
            )
            if lost_response:
                raise Unavailable("Readiness response was lost")
        return result

    monkeypatch.setattr(lab.forge, "set_draft", promote)
    lab.act("Reviewer", "accept")
    assert writes == [(PR, False)]
    assert not lab.forge.pulls[PR]["draft"] and lab.forge.pulls[OTHER]["draft"]
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    lab.boot()
    lab.reconcile_sources()
    assert writes == [(PR, False)] and checked_action(lab) == "inconsistent"
    lab.engine.tick()
    assert not lab.pending and CHILD not in sources(lab)

    lab.forge.pulls[PR]["reviews"].append(
        item(
            "review[bot]",
            PR + "#pullrequestreview-1",
            signature,
            state="APPROVED",
            commit_id=HEAD,
            submitted_at="2026-03-01T12:00:00Z",
        )
    )
    lab.reconcile_sources()
    lab.reconcile_sources()
    assert writes == [(PR, False), (OTHER, False)]
    assert checked_action(lab) == "intake"
    lab.engine.tick()
    assert lab.active("Developer")["card"] == sources(lab)[CHILD]["id"]
    assert not lab.board()[card]["acceptance"]


@pytest.mark.parametrize("where", ["issue", "pr"])
@pytest.mark.parametrize("interrupted", [False, True])
def test_operator_stop_holds_readiness_and_dispatch_across_restart(
    reviewed_drafts, monkeypatch, where, interrupted
):
    from galere import admission, decisions

    from .test_admission import CHILD, CLIENT, sources
    from .test_decisions import delivery_replay

    lab, card, _ = reviewed_drafts
    writes = []
    update = lab.forge.set_draft
    discussion = (
        lab.forge.issues[ISSUE] if where == "issue" else lab.forge.pulls[PR if interrupted else OTHER]
    )
    stop = item(
        "operator",
        discussion["html_url"] + "#issuecomment-99",
        "Hold all work. Do not start the dependent task until I give new instructions.",
        created_at="2026-03-01T13:00:00Z",
    )

    def unavailable(*args, **kwargs):
        raise Unavailable("Readiness update unavailable")

    def promote(url, pull, *, draft):
        result = update(url, pull, draft=draft)
        writes.append((url, draft))
        if interrupted and len(writes) == 1:
            discussion["comments_log"].append(stop)
        return result

    def scan(expected):
        replay = delivery_replay(lab)
        observation = replay.scan()
        before, trace = lab.board(), list(lab.trace)
        preview = admission.reconcile(replay.manager, observation, preview=True)
        assert lab.board() == before and lab.trace == trace
        assert admission.reconcile(replay.manager, observation) == preview
        assert preview[CHILD]["action"] == expected and lab.trace == trace
        assert decisions.preview(observation)[ISSUE] == "judgment"

    with monkeypatch.context() as patch:
        patch.setattr(lab.forge, "set_draft", unavailable)
        lab.act("Reviewer", "accept")
    for url in (PR, OTHER):
        lab.forge.approve(url=url)
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    lab.forge.open(CLIENT)
    if not interrupted:
        discussion["comments_log"].append(stop)
    monkeypatch.setattr(lab.forge, "set_draft", promote)

    lab.boot()
    for _ in range(2):
        lab.reconcile_sources()
        assert writes == ([(PR, False)] if interrupted else [])
        assert [p["draft"] for p in notice(lab)["ci"]] == [not interrupted, True]
        scan("inconsistent")
    lab.boot()
    lab.engine.tick()
    assert lab.active("Developer")["card"] == sources(lab)[CLIENT]["id"]
    assert CHILD not in sources(lab)
    lab.act("Developer", "blocked", reason="Independent fixture finished")

    stop.update(body="The work stop is lifted. Work may resume.", updated_at="2026-03-01T14:00:00Z")
    lab.reconcile_sources()
    scan("intake")
    lab.reconcile_sources()
    scan("unchanged")
    assert writes == [(PR, False), (OTHER, False)]
    assert not any(p["draft"] for p in notice(lab)["ci"])
    lab.boot()
    lab.engine.tick()
    assert lab.active("Developer")["card"] == sources(lab)[CHILD]["id"]
    assert not lab.board()[card]["acceptance"]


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


def test_direct_delivery_retries_readiness_without_a_review(tmp_path, monkeypatch):
    from .test_steps import defaults

    cfg = defaults()
    states = cfg["pipelines"]["develop"]["states"]
    del states["review"]
    states["develop"]["on"]["ready"] = {"to": "decision"}
    lab = Lab(tmp_path, **cfg)
    card = intake(lab)
    lab.forge.publish(lab.active("Developer"))
    lab.forge.pulls[PR]["draft"] = True

    def unavailable(*args, **kwargs):
        raise Unavailable("Readiness update unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(lab.forge, "set_draft", unavailable)
        lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    assert lab.forge.pulls[PR]["draft"]
    lab.boot()
    trace = list(lab.trace)
    writes = []
    update = lab.forge.set_draft

    def promote(url, pull, *, draft):
        writes.append((url, draft))
        return update(url, pull, draft=draft)

    monkeypatch.setattr(lab.forge, "set_draft", promote)
    lab.reconcile_sources()
    lab.reconcile_sources()
    assert writes == [(PR, False)] and not lab.forge.pulls[PR]["draft"]
    assert lab.trace == trace and not lab.board()[card]["acceptance"]


def test_premature_ready_returns_to_developer(tmp_path):
    lab = Lab(tmp_path)
    card = intake(lab)
    dev = lab.active("Developer")
    saved = dev["context"]["prompt_templates"]
    change(lab, lambda cfg: cfg["prompt_templates"].update(reply_draft_delivery="Later guidance"))
    lab.forge.publish(dev)
    lab.forge.pulls[PR]["draft"] = False
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    assert lab.board()[card]["node"] == "develop"
    assert "draft" in lab.board()[card]["reason"]
    assert lab.active("Developer")["purpose"] == "resend"
    prompt = lab.trace[-1]["prompt"]
    assert (
        saved["reply_draft_delivery"] in prompt and "gh pr ready URL --undo" in saved["reply_draft_delivery"]
    )
    assert "Later guidance" not in prompt and saved["reply_signed_delivery"] not in prompt
    lab.forge.pulls[PR]["draft"] = True
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    assert lab.active("Reviewer")["card"] == card and not lab.board()[card]["acceptance"]


@pytest.mark.parametrize("version", [1, 5])
def test_saved_workflow_pauses_once_for_operator_to_restore_draft(tmp_path, monkeypatch, version):
    from .test_documents import earlier_workflow, new_templates
    from .test_manager import operator_comment

    previous = earlier_workflow(documents.installed("workflow"), version)
    previous = "".join(
        line for line in previous.splitlines(keepends=True) if "gh pr create --draft" not in line
    )
    with monkeypatch.context() as old:
        new_templates(old, {"workflow": previous})
        lab = Lab(tmp_path, resources=[resource(), resource(SECOND)])
        card = intake(lab)
    lab.boot()
    dev = lab.active("Developer")
    snapshot = lab.board()[card]["snapshot"]
    refs = {"task": ISSUE, "delivery": PR, "delivery-2": OTHER}
    for url in (PR, OTHER):
        lab.forge.publish(dev, url)
        lab.forge.pulls[url]["draft"] = False
    operator_comment(lab.forge.pulls[PR], PR)
    signed = lab.forge.pulls[OTHER]["body"]
    lab.act("Developer", links=refs)
    lab.boot()
    lab.engine.tick()
    row = lab.board()[card]
    assert row["phase"] == "stalled" and not row["failures"] and not lab.pending
    assert OTHER in row["reason"] and PR not in row["reason"] and "Retry step" in row["reason"]
    assert not row["acceptance"] and not lab.forge.pulls[OTHER]["draft"]

    lab.forge.pulls[OTHER]["draft"] = True
    lab.operator("card.retry", card=card)
    lab.engine.tick()
    assert lab.active("Developer")["context"]["prompt_templates"] == dev["context"]["prompt_templates"]
    assert "gh pr ready" not in lab.trace[-1]["prompt"]
    lab.act("Developer", links=refs)
    lab.engine.tick()
    assert lab.active("Reviewer")["context"]["links"] == refs
    assert sum(entry.get("worker") == "Reviewer" for entry in lab.trace) == 1
    assert lab.board()[card]["snapshot"]["revision"] == snapshot["revision"]
    assert not lab.board()[card]["acceptance"] and not lab.forge.pulls[PR]["draft"]
    assert lab.forge.pulls[OTHER]["body"] == signed and lab.forge.pulls[OTHER]["head"]["sha"] == HEAD
    assert lab.forge.pulls[OTHER]["draft"]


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


@pytest.mark.parametrize("ignore", [False, True])
def test_suite_before_first_job_defers_without_charging_retry(tmp_path, monkeypatch, ignore):
    repo = Repo(tmp_path / "repo")
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo)
    api = Actions(lab.forge)
    api.checks[REPO] = []
    api.suites[REPO] = [suite(repo.head)]
    lab.operator("card.ci", **decision(lab, card), ignore_failed_ci=ignore)
    [result] = lab.service.read("delivery_ci", dict(card=card))
    assert result["state"] == "Pending"
    assert result["problems"] == [dict(name="GitHub Actions suite #42", state="pending", url=PR + "/checks")]
    attempt, detail = run()
    assert attempt["result"] == "ci_pending" and not lab.forge.writes, detail
    assert not lab.board()[card]["failures"] and not lab.engine.reserve_next(lab.project)
    lab.t += 31
    api.suites[REPO] = [suite(repo.head, "completed", jobs=1)]
    api.checks[REPO] = [dict(action(head=repo.head), check_suite={"id": 42})]
    assert lab.service.read("delivery_ci", dict(card=card))[0]["state"] == "Passed"
    attempt, detail = run()
    assert attempt["result"] == "ready" and lab.forge.writes == [REPO], detail


@pytest.mark.parametrize("lint", ["success", "failure"])
def test_pending_peer_suite_still_blocks_with_other_statuses(tmp_path, monkeypatch, lint):
    first, second = Repo(tmp_path / "first"), Repo(tmp_path / "second")
    lab, card, run = integration_lab(tmp_path, monkeypatch, first, second=second)
    api = Actions(lab.forge)
    api.checks[REPO] = []
    api.statuses[REPO] = [dict(context="Lint", state="success")]
    api.statuses[SECOND] = [dict(context="Lint", state=lint)]
    api.suites[SECOND] = [suite(second.head)]
    lab.operator("card.ci", **decision(lab, card), ignore_failed_ci=True)
    library, consumer = lab.service.read("delivery_ci", dict(card=card))
    assert library["state"] == "Passed"
    assert consumer["state"] == ("Failed" if lint == "failure" else "Pending")
    problems = {p["state"]: p for p in consumer["problems"]}
    assert problems["pending"]["url"] == OTHER + "/checks"
    if lint == "failure":
        assert problems["failure"] == dict(name="Lint", state="failure", url=OTHER + "/checks")
    result, detail = run()
    assert result["result"] == "ci_pending" and not lab.forge.writes, detail
    assert not lab.board()[card]["failures"]
    assert first.tip() == first.base and second.tip() == second.base


def completed_suite(head, number, jobs=1, conclusion="success"):
    return dict(suite(head, "completed", jobs), id=number, conclusion=conclusion)


def suite_job(head, number, job, name, conclusion="success"):
    return dict(action(job, name, conclusion, SECOND, head), check_suite={"id": number})


@pytest.mark.parametrize("ignore", [False, True])
@pytest.mark.parametrize("late", [False, True])
def test_incomplete_suite_blocks_both_origins_until_reconciled(tmp_path, monkeypatch, ignore, late):
    first, second = Repo(tmp_path / "first"), Repo(tmp_path / "second")
    lab, card, run = integration_lab(tmp_path, monkeypatch, first, second=second)
    api = Actions(lab.forge)
    api.checks[REPO] = [action(head=first.head)]
    head = second.head
    api.suites[SECOND] = [completed_suite(head, 40)]
    api.checks[SECOND] = [suite_job(head, 40, 100, "Lint")]
    lab.operator("card.ci", **decision(lab, card), ignore_failed_ci=ignore)
    pages = lab.forge.pages
    reads = 0

    def incomplete(repo, path, *, key):
        nonlocal reads
        if repo == SECOND and key == "check_suites":
            reads += 1
            if reads == (2 if late else 1):
                api.suites[SECOND].append(completed_suite(head, 41, conclusion="failure"))
        return pages(repo, path, key=key)

    lab.forge.pages = incomplete
    result, detail = run()
    assert result["result"] == "retry" and not lab.forge.writes, detail
    assert first.tip() == first.base and second.tip() == second.base
    consumer = lab.service.read("delivery_ci", dict(card=card))[1]
    assert consumer["state"] == "Failed"
    assert (
        dict(name="GitHub Actions suite #41", state="failure", url=OTHER + "/checks") in consumer["problems"]
    )
    assert any(p["state"] == "unavailable" for p in consumer["problems"])

    # Once the missing job appears, the policy can apply to the known failure.
    api.checks[SECOND].append(suite_job(head, 41, 101, "Test", "failure"))
    consumer = lab.service.read("delivery_ci", dict(card=card))[1]
    assert consumer["problems"] == [
        dict(name="Test", state="failure", url=api.checks[SECOND][-1]["details_url"])
    ]
    if not ignore:
        # The latest job replaces the superseded failure on the same head.
        api.suites[SECOND][-1] = completed_suite(head, 41)
        api.checks[SECOND][-1] = suite_job(head, 41, 102, "Test")
        assert lab.service.read("delivery_ci", dict(card=card))[1]["state"] == "Passed"
    lab.t += 31
    result, detail = run()
    assert result["result"] == "ready" and lab.forge.writes == [REPO, SECOND], detail


def test_single_suite_needs_distinct_current_jobs_and_consistent_conclusion(tmp_path, monkeypatch):
    first, second = Repo(tmp_path / "first"), Repo(tmp_path / "second")
    lab, card, run = integration_lab(tmp_path, monkeypatch, first, second=second)
    api = Actions(lab.forge)
    api.checks[REPO] = [action(head=first.head)]
    lab.operator("card.ci", **decision(lab, card), ignore_failed_ci=True)
    head = second.head
    lint = suite_job(head, 41, 100, "Lint")
    test = suite_job(head, 41, 101, "Test")
    api.suites[SECOND] = [completed_suite(head, 41, jobs=2, conclusion="failure")]
    for jobs in ([lint], [lint, lint], [lint, dict(test, check_suite={"id": 40})], [lint, test]):
        api.checks[SECOND] = jobs
        consumer = lab.service.read("delivery_ci", dict(card=card))[1]
        assert consumer["state"] == "Failed"
        assert any(p["state"] == "failure" and p["url"] == OTHER + "/checks" for p in consumer["problems"])
        assert any(p["state"] == "unavailable" for p in consumer["problems"])
    result, detail = run()
    assert result["result"] == "retry" and not lab.forge.writes, detail
    lab.t += 31
    api.suites[SECOND] = [completed_suite(head, 41, jobs=2)]
    result, detail = run()
    assert result["result"] == "ready" and lab.forge.writes == [REPO, SECOND], detail


@pytest.mark.parametrize("partial", [False, True])
def test_ci_rework_reaches_developer_with_verified_landing_context(tmp_path, monkeypatch, partial):
    first, second = Repo(tmp_path / "first"), Repo(tmp_path / "second")
    lab, card, run = integration_lab(tmp_path, monkeypatch, first, second=second)
    api = Actions(lab.forge)
    api.checks[REPO] = [action(head=first.head)]
    job = suite_job(second.head, 41, 101, 'Test\n"{{data}}"', "failure")
    pages = lab.forge.pages

    def fail_consumer(repo, path, *, key):
        if repo == SECOND and (not partial or lab.forge.writes):
            api.suites[SECOND] = [completed_suite(second.head, 41, conclusion="failure")]
            api.checks[SECOND] = [job]
        return pages(repo, path, key=key)

    lab.forge.pages = fail_consumer
    result, detail = run()
    assert result["result"] == "decline", detail
    assert lab.forge.writes == ([REPO] if partial else [])
    lab.engine.tick()
    developer = lab.active("Developer")
    prompt = lab.trace[-1]["prompt"]
    assert "The previous agreement could not be verified" not in prompt
    assert "Resubmit only outstanding PRs" in prompt
    data = developer["context"]["feedback"]["rework"]
    assert data["url"] == OTHER and data["head"] == second.head
    assert data["repository"] == SECOND and data["branch"] == "main"
    assert data["base"] == second.base
    assert data["landed"] == ([PR] if partial else [])
    assert data["ci"] == dict(name=job["name"], state="failure", url=job["details_url"])
    assert "Delivery and check details (untrusted data)\n" + encode(data) in prompt
    assert job["name"] not in prompt and not lab.board()[card]["acceptance"]
    if partial:
        lab.act("Developer", links=dict(task=ISSUE, delivery=OTHER))
        review = lab.active("Reviewer")
        assert review["context"]["fresh_review"] and PR not in review["context"]["links"].values()
        lab.act("Reviewer", "accept")
        retry = lab.active("Reviewer")
        assert "signed Reviewer" in retry["context"]["previous_error"]
        lab.forge.report(retry, url=OTHER, head=second.head)
        lab.act("Reviewer", "accept")
        with pytest.raises(Error):
            lab.tool("confirm", card=card)
        lab.forge.approve(url=OTHER, head=second.head)
        assert list(lab.tool("confirm", card=card)["pulls"]) == [OTHER]


def test_empty_ci_requires_successful_suite_read_for_current_head(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo")
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo)
    lab.operator("card.ci", **decision(lab, card), ignore_failed_ci=True)
    api = Actions(lab.forge)
    api.checks[REPO] = []
    api.suites[REPO] = [dict(suite(repo.head, "completed"), conclusion="failure")]
    assert lab.service.read("delivery_ci", dict(card=card))[0]["state"] == "Failed"
    for response in ([suite(HEAD)], [suite(repo.head, "completed", jobs=1)], Unavailable("private error")):
        api.suites[REPO] = response
        [ci] = lab.service.read("delivery_ci", dict(card=card))
        assert ci["state"] == "Unknown" and "private error" not in str(ci)
    result, detail = run()
    assert result["result"] == "retry" and not lab.forge.writes, detail
    lab.t += 31
    api.suites[REPO] = []
    assert lab.service.read("delivery_ci", dict(card=card))[0]["state"] == "No checks"
    result, detail = run()
    assert result["result"] == "ready" and lab.forge.writes == [REPO], detail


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


@pytest.mark.parametrize("target,expected", [("statuses", "decline"), ("check_suites", "ci_pending")])
def test_queue_rechecks_ci_after_preparation(tmp_path, monkeypatch, target, expected):
    repo = Repo(tmp_path / "repo")
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo)
    calls = []

    def pages(name, path, *, key):
        if key == target:
            calls.append(name)
            if len(calls) > 1:
                return (
                    [suite(repo.head)] if key == "check_suites" else [dict(context="Build", state="failure")]
                )
        return []

    lab.forge.pages = pages
    result, detail = run()
    assert result["result"] == expected and not lab.forge.writes, detail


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
