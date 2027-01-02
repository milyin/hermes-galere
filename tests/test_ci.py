"""Approval cards, readiness and merge enforcement against simulated GitHub and real Git."""

from urllib.parse import parse_qs, urlsplit

import pytest

from galere import documents, workspace
from galere.github import GitHub, Unavailable
from galere.store import Error, encode

from .fake import HEAD, ISSUE, PR, Lab, item
from .queue_fixture import REPO, SECOND, Repo, integration_lab, resource
from .test_admission import CHILD, CLIENT, apply, sources
from .test_cards import change
from .test_dispatch import QUIET, fake_load
from .test_intake import Replay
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


def suite(head=HEAD, status="pending", jobs=0):
    return dict(
        id=42,
        head_sha=head,
        status=status,
        latest_check_runs_count=jobs,
        conclusion="success" if status == "completed" else None,
        app={"name": "GitHub Actions"},
    )


def dormant_suite(head=HEAD):
    return dict(
        suite(head, "queued"),
        app={"name": "CodSpeed", "id": 99, "slug": "codspeed"},
        updated_at="2026-12-31T12:00:00Z",
    )


class Actions:
    def __init__(self, forge):
        forge.pages = GitHub.pages.__get__(self)
        original = getattr(forge, "api", None)
        self.branches = {}
        self.rules = {}
        self.checks = {REPO: [action()], SECOND: []}
        self.suites = {REPO: [], SECOND: []}
        self.statuses = {REPO: [], SECOND: []}

        def direct(repo, path, *args):
            if path == "branches/main" and (repo in self.branches or original is None):
                result = self.branches.get(repo, dict(name="main", protected=False))
            elif path.startswith("check-suites/"):
                result = next(s for s in self.suites[repo] if s["id"] == int(path.rsplit("/", 1)[1]))
            else:
                result = original(repo, path, *args)
            if isinstance(result, Exception):
                raise result
            return result

        forge.api = direct

    def api(self, repo, path):
        endpoint = urlsplit(path)
        query = parse_qs(endpoint.query)
        page = int(query["page"][0])
        assert query["per_page"] == ["100"]
        if endpoint.path == "rules/branches/main":
            rows = self.rules.get(repo, [])
            if isinstance(rows, Exception):
                raise rows
            return rows[(page - 1) * 100 : page * 100]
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


def mark_dormant(lab, card, first, *, dormant=True):
    [empty] = [p for p in first["problems"] if p.get("empty_suite")]
    lab.operator(
        "card.dormant_suite",
        **decision(lab, card),
        url=first["url"],
        head=first["head"],
        branch=first["branch"],
        suite=empty["empty_suite"],
        dormant=dormant,
    )


def withdraw_dormant(lab, card):
    detail = lab.service.read("detail", dict(card=card))
    [saved] = detail["dormant_suites"]
    lab.operator(
        "card.dormant_suite",
        card=card,
        generation=detail["card"]["generation"],
        decision_revision=detail["decision_revision"],
        url=saved["url"],
        head=saved["head"],
        branch=saved["branch"],
        suite={key: saved[key] for key in ("id", "app", "updated_at")},
        dormant=False,
    )


def dormant_queue(tmp_path, monkeypatch):
    first, second = Repo(tmp_path / "first"), Repo(tmp_path / "second")
    lab, card, run = integration_lab(tmp_path, monkeypatch, first, second=second)
    api = Actions(lab.forge)
    api.checks[REPO] = []
    api.branches[SECOND] = dict(name="main", protected=False)
    api.suites[SECOND] = [completed_suite(second.head, 40, jobs=6), dormant_suite(second.head)]
    api.checks[SECOND] = [suite_job(second.head, 40, i, f"Build {i}") for i in range(100, 106)]
    return first, second, lab, card, run, api


@pytest.mark.parametrize("protected", [False, True])
def test_operator_can_unblock_only_the_marked_dormant_suite(tmp_path, monkeypatch, protected):
    first, second, lab, card, run, api = dormant_queue(tmp_path, monkeypatch)
    if protected:
        checks = [dict(context="Build 100", app_id=15368)]
        api.branches[SECOND] = dict(
            name="main",
            protected=True,
            protection=dict(enabled=True, required_status_checks=dict(checks=checks, contexts=["Build 100"])),
        )
        api.rules[SECOND] = [
            dict(
                type="required_status_checks",
                parameters=dict(required_status_checks=[dict(context="Build 101", integration_id=15368)]),
            )
        ]
    for _ in range(4):
        result, detail = run()
        assert result["result"] == "ci_pending" and not lab.forge.writes, detail
        assert not lab.board()[card]["failures"]
        assert first.tip() == first.base and second.tip() == second.base
        lab.t += 31
    _, pending = lab.service.read("delivery_ci", dict(card=card))
    assert pending["state"] == "Pending"
    assert [p["name"] for p in pending["problems"]] == ["CodSpeed suite #42"]
    mark_dormant(lab, card, pending)
    _, passed = lab.service.read("delivery_ci", dict(card=card))
    assert passed["state"] == "Passed"
    assert passed["problems"][0]["state"] == "dormant"
    mark_dormant(lab, card, passed, dormant=False)
    result, detail = run()
    assert result["result"] == "ci_pending" and not lab.forge.writes, detail
    assert not lab.engine.reserve_next(lab.project)
    mark_dormant(lab, card, pending)
    result, detail = run()
    assert result["result"] == "ready" and lab.forge.writes == [REPO, SECOND], detail


@pytest.mark.parametrize(
    "cause,outcome,state",
    [
        ("classic", "ci_pending", "Pending"),
        ("rules", "ci_pending", "Pending"),
        ("unbound", "ci_pending", "Pending"),
        ("code_quality", "ci_pending", "Pending"),
        ("rules_read", "retry", "Unknown"),
        ("jobs_read", "retry", "Unknown"),
        ("statuses_read", "retry", "Unknown"),
        ("refreshed", "ci_pending", "Pending"),
        ("failed_job", "decline", "Failed"),
        ("pending_status", "ci_pending", "Pending"),
    ],
)
def test_marked_suite_keeps_required_pending_failed_and_unreadable_ci(
    tmp_path, monkeypatch, cause, outcome, state
):
    first, second, lab, card, run, api = dormant_queue(tmp_path, monkeypatch)
    mark_dormant(lab, card, lab.service.read("delivery_ci", dict(card=card))[1])
    lab.operator("card.ci", **decision(lab, card), ignore_failed_ci=cause != "failed_job")
    if cause == "classic":
        checks = [dict(context="Benchmark", app_id=99)]
        api.branches[SECOND] = dict(
            name="main",
            protected=True,
            protection=dict(enabled=True, required_status_checks=dict(checks=checks, contexts=["Benchmark"])),
        )
    elif cause in {"rules", "unbound"}:
        api.rules[SECOND] = [
            dict(
                type="required_status_checks",
                parameters=dict(
                    required_status_checks=[
                        dict(context="Benchmark", **({"integration_id": 99} if cause == "rules" else {})),
                    ]
                ),
            )
        ]
    elif cause == "rules_read":
        api.rules[SECOND] = Unavailable("private error")
    elif cause == "code_quality":
        api.rules[SECOND] = [dict(type="code_quality", parameters=dict(severity="errors"))]
        original = lab.forge.api

        def enforce(repo, path, *args):
            if repo == SECOND and path.endswith("/merge"):
                raise Unavailable("Waiting for Code Quality analysis.")
            return original(repo, path, *args)

        lab.forge.api = enforce
    elif cause == "jobs_read":
        api.checks[SECOND] = Unavailable("private error")
    elif cause == "statuses_read":
        api.statuses[SECOND] = Unavailable("private error")
    elif cause == "refreshed":
        api.suites[SECOND][-1]["updated_at"] = "2026-12-31T12:30:00Z"
    elif cause == "failed_job":
        api.suites[SECOND][-1].update(status="completed", conclusion="failure", latest_check_runs_count=1)
        api.checks[SECOND].append(suite_job(second.head, 42, 106, "Benchmark", "failure"))
    else:
        api.statuses[SECOND] = [dict(context="Release", state="pending")]
    consumer = lab.service.read("delivery_ci", dict(card=card))[1]
    result, detail = run()
    assert (result["result"], lab.forge.writes) == (outcome, []), detail
    assert consumer["state"] == state and "private error" not in str(consumer)
    assert first.tip() == first.base and second.tip() == second.base


@pytest.mark.parametrize("confirm_newer", [False, True])
def test_stale_suite_confirmation_preserves_current_choice(tmp_path, monkeypatch, confirm_newer):
    _, _, lab, card, _, api = dormant_queue(tmp_path, monkeypatch)
    original = lab.service.read("delivery_ci", dict(card=card))[1]
    api.suites[SECOND][-1]["updated_at"] = "2026-12-31T12:30:00Z"
    if confirm_newer:
        mark_dormant(lab, card, lab.service.read("delivery_ci", dict(card=card))[1])
    with pytest.raises(Error, match="suite changed"):
        mark_dormant(lab, card, original)
    latest = lab.service.read("delivery_ci", dict(card=card))[1]
    assert latest["state"] == ("Passed" if confirm_newer else "Pending")


def test_suite_confirmation_rechecks_decision_after_github_read(tmp_path, monkeypatch):
    _, _, lab, card, _, api = dormant_queue(tmp_path, monkeypatch)
    original = lab.service.read("delivery_ci", dict(card=card))[1]
    request = lab.forge.api

    def concurrent_mark(repo, path, *args):
        response = request(repo, path, *args)
        if repo == SECOND and path == "check-suites/42":
            lab.forge.api = request
            api.suites[SECOND][-1] = dict(response, updated_at="2026-12-31T12:30:00Z")
            mark_dormant(lab, card, lab.service.read("delivery_ci", dict(card=card))[1])
        return response

    lab.forge.api = concurrent_mark
    with pytest.raises(Error, match="decision changed"):
        mark_dormant(lab, card, original)
    consumer = lab.service.read("delivery_ci", dict(card=card))[1]
    assert consumer["state"] == "Passed"


def test_withdraw_dormant_suite_during_listing_outage_at_approval(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    api = Actions(lab.forge)
    api.checks[REPO] = []
    api.suites[REPO] = [dormant_suite()]
    [pending] = lab.service.read("delivery_ci", dict(card=card))
    mark_dormant(lab, card, pending)
    api.suites[REPO] = Unavailable("Cannot list suites.")
    [unavailable] = lab.service.read("delivery_ci", dict(card=card))
    assert unavailable["state"] == "Unknown"
    assert not any(problem.get("empty_suite") for problem in unavailable["problems"])
    withdraw_dormant(lab, card)
    assert not lab.service.read("detail", dict(card=card))["dormant_suites"]
    api.suites[REPO] = [dormant_suite()]
    [restored] = lab.service.read("delivery_ci", dict(card=card))
    assert restored["state"] == "Pending"


@pytest.mark.parametrize("withdraw", [False, True])
def test_queue_respects_withdrawal_during_suite_listing_outage(tmp_path, monkeypatch, withdraw):
    first, second, lab, card, run, api = dormant_queue(tmp_path, monkeypatch)
    mark_dormant(lab, card, lab.service.read("delivery_ci", dict(card=card))[1])
    suites = api.suites[SECOND]
    api.suites[SECOND] = Unavailable("Cannot list suites.")
    attempt, detail = run()
    assert attempt["result"] == "retry" and not lab.forge.writes, detail
    assert first.tip() == first.base and second.tip() == second.base
    assert lab.board()[card]["phase"] == "delivery"
    if withdraw:
        withdraw_dormant(lab, card)
        assert not lab.service.read("detail", dict(card=card))["dormant_suites"]
    api.suites[SECOND] = suites
    lab.t += 31
    attempt, detail = run()
    if withdraw:
        assert attempt["result"] == "ci_pending" and not lab.forge.writes, detail
        assert first.tip() == first.base and second.tip() == second.base
    else:
        assert attempt["result"] == "ready" and lab.forge.writes == [REPO, SECOND], detail


def test_withdraw_dormant_suite_after_merge_verification_exhausts_retries(tmp_path, monkeypatch):
    first, second, lab, card, run, api = dormant_queue(tmp_path, monkeypatch)
    consumer = lab.service.read("delivery_ci", dict(card=card))[1]
    mark_dormant(lab, card, consumer)
    api.rules[SECOND] = Unavailable("Cannot read destination rules.")
    for outcome in ("retry", "retry", "blocked"):
        attempt, detail = run()
        assert attempt["result"] == outcome, detail
        lab.t += 31
    detail = lab.service.read("detail", dict(card=card))
    assert not detail["ci_choice"] and detail["dormant_suites"][0]["id"] == 42
    with pytest.raises(Error):
        mark_dormant(lab, card, consumer)
    withdraw_dormant(lab, card)
    assert not lab.service.read("detail", dict(card=card))["dormant_suites"]
    assert lab.board()[card]["phase"] == "blocked" and not lab.engine.reserve_next(lab.project)
    assert not lab.forge.writes and first.tip() == first.base and second.tip() == second.base
    lab.operator("card.retry", card=card)
    attempt, detail = run()
    assert attempt["result"] == "ci_pending" and not lab.forge.writes, detail


@pytest.mark.parametrize("change_during_read", ["suite", "head"])
def test_dormant_suite_rechecked_before_either_write(tmp_path, monkeypatch, change_during_read):
    first, second, lab, card, run, api = dormant_queue(tmp_path, monkeypatch)
    mark_dormant(lab, card, lab.service.read("delivery_ci", dict(card=card))[1])
    original = lab.forge.api
    observations = []

    def direct(repo, path, *args):
        if repo == SECOND and path == "check-suites/42":
            observations.append(path)
            if len(observations) == 2:
                if change_during_read == "head":
                    lab.forge.pulls[OTHER]["head"]["sha"] = "2" * 40
                else:
                    api.suites[SECOND][-1]["latest_check_runs_count"] = 1
                    api.checks[SECOND].append(suite_job(second.head, 42, 106, "Benchmark", None))
        return original(repo, path, *args)

    lab.forge.api = direct
    result, detail = run()
    assert result["result"] == ("stale" if change_during_read == "head" else "ci_pending"), detail
    assert not lab.forge.writes and first.tip() == first.base and second.tip() == second.base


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


def reviewed_ci_stack(tmp_path, monkeypatch):
    first, second = Repo(tmp_path / "first"), Repo(tmp_path / "second")
    lab, parent, run = integration_lab(tmp_path, monkeypatch, first, second=second)
    for url, repo in ((PR, REPO), (OTHER, SECOND)):
        lab.forge.pulls[url]["head"].update(ref="feature", repo=dict(full_name=repo))
    api = Actions(lab.forge)
    api.checks[REPO] = [action(head=first.head)]
    return lab, parent, run, first, second, api


def stack_scan(lab):
    replay = Replay(lab)
    for url, repo in ((PR, REPO), (OTHER, SECOND)):
        head = lab.forge.pulls[url]["head"]
        replay.routes[repo + "/activity"] = [
            dict(ref="refs/heads/feature", after=head["sha"], timestamp=head["pushed_at"])
        ]
    preview = apply(lab, replay, preview=True)
    assert apply(lab, replay) == preview
    return preview


def exhaust_ci(lab, run):
    for expected in ("retry", "retry", "blocked"):
        result, detail = run()
        assert result["result"] == expected and not lab.forge.writes, detail
        lab.t += 31
    return result


def quiet_stack(lab, run, second, api):
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    assert stack_scan(lab)[CHILD] == "intake"
    api.checks[SECOND] = [action(conclusion=None, repo=SECOND, head=second.head)]
    result, _ = run()
    assert result["result"] == "ci_pending"
    lab.engine.dispatch()
    original = lab.reply(lab.active("Developer")["request"], "blocked", quiet_host=QUIET)
    lab.engine.reconcile()
    lab.t += 31
    return original


@pytest.mark.parametrize("mode", ["first", "quiet", "legacy"])
def test_ci_read_block_releases_reviewed_stack_only(tmp_path, monkeypatch, mode):
    lab, parent, run, first, second, api = reviewed_ci_stack(tmp_path, monkeypatch)
    initial_tips = (first.tip(), second.tip())
    if mode == "quiet":
        original = quiet_stack(lab, run, second, api)

    api.checks[SECOND] = Unavailable("no permission")
    blocked = exhaust_ci(lab, run)
    if mode == "legacy":
        with lab.store.transaction() as tx:
            tx.execute(
                "UPDATE runs SET metrics=json_remove(metrics, '$.ci_unreadable') WHERE id=?", blocked["id"]
            )
    if mode != "quiet":
        lab.forge.open(CHILD)
        lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    lab.forge.open(CLIENT)
    lab.forge.issues[CLIENT]["body"] = f"Blocked by {ISSUE}. Wait for merge."

    lab.boot()
    stack_scan(lab)
    assert lab.board()[parent]["phase"] == "blocked"
    assert not sources(lab)[CHILD]["waiting"] and sources(lab)[CLIENT]["waiting"] == [parent]
    fake_load(monkeypatch, lambda: [0] * 8)
    lab.engine.dispatch()
    child = lab.active("Developer")
    assert child["card"] == sources(lab)[CHILD]["id"]
    if mode == "quiet":
        assert child["session"] == original["session"] and child["id"] != original["id"]
    stack_scan(lab)
    lab.boot()
    lab.engine.tick(timers=False)
    assert [r["id"] for r in lab.pending.values()] == [child["id"]]
    assert not lab.forge.writes and (first.tip(), second.tip()) == initial_tips

    lab.operator("card.retry", card=parent)
    result, _ = run()
    assert result["result"] == "retry" and not lab.forge.writes
    lab.t += 31
    api.checks[SECOND] = [action(repo=SECOND, head=second.head)]
    result, detail = run()
    assert result["result"] == "ready", detail
    assert lab.forge.writes == [REPO, SECOND]
    assert sources(lab)[CLIENT]["waiting"] == [parent]


@pytest.mark.parametrize("mode", ["first", "quiet"])
@pytest.mark.parametrize(
    "retry_cause", ["failed_check", "landing_receipt", "missing_checkout", "unreadable", "pending"]
)
def test_ci_stack_uses_latest_queue_retry(tmp_path, monkeypatch, mode, retry_cause):
    lab, parent, run, first, second, api = reviewed_ci_stack(tmp_path, monkeypatch)
    if mode == "quiet":
        original = quiet_stack(lab, run, second, api)
    else:
        lab.forge.open(CHILD)
        lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
        assert stack_scan(lab)[CHILD] == "intake"
    child = sources(lab)[CHILD]["id"]
    lab.forge.open(CLIENT)
    lab.forge.issues[CLIENT]["body"] = f"Blocked by {ISSUE}. Wait for merge."
    api.checks[SECOND] = Unavailable("no permission")
    exhaust_ci(lab, run)
    stack_scan(lab)
    lab.operator("card.retry", card=parent)

    if retry_cause == "failed_check":
        api.checks[REPO] = [action(conclusion="failure", head=first.head)]
    elif retry_cause == "pending":
        api.checks[SECOND] = [action(conclusion=None, repo=SECOND, head=second.head)]
    elif retry_cause == "missing_checkout":
        api.checks[SECOND] = [action(repo=SECOND, head=second.head)]
    with monkeypatch.context() as failures:
        if retry_cause == "landing_receipt":

            def unavailable(*_):
                raise Unavailable("Cannot read a landing receipt")

            failures.setattr("galere.integration.Integration.reconcile", unavailable)
        elif retry_cause == "missing_checkout":
            prepare = workspace.prepare

            def missing_checkout(*args, **kwargs):
                folder, env, checkouts = prepare(*args, **kwargs)
                return folder, env, [checkout for checkout in checkouts if checkout["name"] != SECOND]

            monkeypatch.setattr(workspace, "prepare", missing_checkout)
        attempt, _ = run()
    assert attempt["result"] == {"pending": "ci_pending", "missing_checkout": "blocked"}.get(
        retry_cause, "retry"
    )
    assert attempt["metrics"].get("ci_unreadable", False) == (retry_cause == "unreadable")
    lab.boot()
    fake_load(monkeypatch, lambda: [0] * 8)

    if retry_cause == "missing_checkout":
        assert attempt["metrics"]["merge_result"] == "blocked"
        assert attempt["metrics"]["detail"] == "Missing checkouts for approved deliveries."
        assert lab.board()[child]["waiting"] == [parent]
        lab.engine.dispatch()
        assert not lab.pending
        lab.operator("card.retry", card=parent)
        lab.boot()

    if retry_cause in {"failed_check", "landing_receipt", "missing_checkout"}:
        # The board and dispatch must honor the new evidence before another scan.
        assert lab.board()[child]["waiting"] == [parent]
        if retry_cause != "missing_checkout":
            lab.engine.dispatch()
            assert not lab.pending
        for _ in range(2):
            assert stack_scan(lab)[CHILD] == "wait"
            assert lab.board()[child]["waiting"] == [parent]
        assert sources(lab)[CLIENT]["waiting"] == [parent]
        if retry_cause == "missing_checkout":
            lab.engine.dispatch()
            assert [r["kind"] for r in lab.pending.values()] == ["merge"]
            lab.reply(next(iter(lab.pending)), "paused")
            lab.engine.reconcile()
            assert lab.board()[child]["waiting"] == [parent]
            monkeypatch.setattr(workspace, "prepare", prepare)
        lab.t += 31
        if retry_cause == "landing_receipt":
            with monkeypatch.context() as failures:
                failures.setattr("galere.integration.Integration.reconcile", unavailable)
                for expected in ("retry", "blocked"):
                    result, _ = run()
                    assert result["result"] == expected
                    lab.t += 31
            lab.operator("card.retry", card=parent)
            assert lab.board()[child]["waiting"] == [parent]
        api.checks[REPO] = [action(head=first.head)]
        api.checks[SECOND] = Unavailable("no permission")
        recovered, _ = run()
        assert recovered["result"] == "retry" and recovered["metrics"]["ci_unreadable"]
        lab.boot()
    stack_scan(lab)
    assert not lab.board()[child]["waiting"] and sources(lab)[CLIENT]["waiting"] == [parent]
    lab.engine.dispatch()
    worker = lab.active("Developer")
    assert worker["card"] == child
    if mode == "quiet":
        assert worker["session"] == original["session"]
    stack_scan(lab)
    lab.boot()
    lab.engine.dispatch()
    assert list(lab.pending) == [worker["request"]]
    assert not lab.forge.writes and (first.tip(), second.tip()) == (first.base, second.base)


@pytest.mark.parametrize("change", ["head", "child_stop", "sample_expires"])
def test_ci_stack_rechecks_after_quiet_sample(tmp_path, monkeypatch, change):
    lab, parent, run, first, second, api = reviewed_ci_stack(tmp_path, monkeypatch)
    original = quiet_stack(lab, run, second, api)
    lab.forge.open(CLIENT)
    lab.forge.issues[CLIENT]["body"] = f"Blocked by {ISSUE}. Wait for merge."
    api.checks[SECOND] = Unavailable("no permission")
    exhaust_ci(lab, run)
    lab.boot()
    stack_scan(lab)
    pull = lab.forge.pulls[OTHER]
    issue = lab.forge.issues[CHILD]
    read_pull = lab.forge.pull
    sampled = False

    def idle():
        nonlocal sampled
        sampled = True
        if change == "head":
            pull["head"]["sha"] = "b" * 40
        elif change == "child_stop":
            issue["comments_log"].append(item("operator", CHILD + "#issuecomment-99", "Hold all work."))
        return [0] * 8

    def slow_pull(url, **options):
        if sampled and url == OTHER:
            lab.t += 11
        return read_pull(url, **options)

    with monkeypatch.context() as during_sample:
        fake_load(during_sample, idle)
        if change == "sample_expires":
            during_sample.setattr(lab.forge, "pull", slow_pull)
        lab.engine.dispatch()
    assert sampled and not lab.pending
    assert sources(lab)[CHILD]["phase"] == "quiet_host"
    assert sources(lab)[CLIENT]["waiting"] == [parent]

    pull["head"]["sha"] = second.head
    issue["comments_log"].clear()
    stack_scan(lab)
    lab.boot()
    fake_load(monkeypatch, lambda: [0] * 8)
    lab.engine.dispatch()
    resumed = lab.active("Developer")
    assert resumed["session"] == original["session"] and resumed["id"] != original["id"]
    lab.engine.dispatch()
    assert list(lab.pending) == [resumed["request"]] and not lab.forge.writes
    assert (first.tip(), second.tip()) == (first.base, second.base)


@pytest.mark.parametrize("mode", ["first", "quiet"])
@pytest.mark.parametrize("location", ["child_comment", "child_body", "parent_retry", "parent_pr"])
def test_ci_stack_operator_stop_until_resolved(tmp_path, monkeypatch, mode, location):
    lab, parent, run, first, second, api = reviewed_ci_stack(tmp_path, monkeypatch)
    if mode == "quiet":
        original = quiet_stack(lab, run, second, api)
    else:
        lab.forge.open(CHILD)
        lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
        assert stack_scan(lab)[CHILD] == "intake"
    child = sources(lab)[CHILD]["id"]
    lab.forge.open(CLIENT)
    lab.forge.issues[CLIENT]["body"] = f"Blocked by {ISSUE}. Wait for merge."
    api.checks[SECOND] = Unavailable("no permission")
    exhaust_ci(lab, run)
    stack_scan(lab)

    stop = "Hold all work. Do not start the dependent task until I give new instructions."
    record = {
        "parent_retry": lab.forge.issues[ISSUE],
        "parent_pr": lab.forge.pulls[OTHER],
    }.get(location, lab.forge.issues[CHILD])
    field = "body" if location == "child_body" else "comments_log"
    prior = record[field]
    record[field] = (
        prior + "\n\n" + stop
        if field == "body"
        else [
            *prior,
            item(
                "operator", record["html_url"] + "#issuecomment-99", stop, created_at="2026-03-01T13:00:00Z"
            ),
        ]
    )
    lab.boot()
    fake_load(monkeypatch, lambda: [0] * 8)
    if location == "parent_retry":
        lab.operator("card.retry", card=parent)
        lab.engine.dispatch()
        assert [r["kind"] for r in lab.pending.values()] == ["merge"]
        lab.reply(next(iter(lab.pending)), "paused")
        lab.engine.reconcile()
    else:
        # A GitHub hold can appear after admission and before dispatch.
        lab.engine.dispatch()
        assert not lab.pending
    for _ in range(2):
        assert stack_scan(lab)[CHILD] == "inconsistent"
        assert lab.board()[child]["waiting"] == ([CHILD] if location.startswith("child") else [parent])
    lab.boot()
    unrelated = lab.create(title="Unrelated")
    lab.engine.dispatch()
    worker = lab.active("Developer")
    assert worker["card"] == unrelated
    lab.reply(worker["request"], "blocked")
    lab.engine.reconcile()
    assert sources(lab)[CLIENT]["waiting"] == [parent] and not lab.forge.writes

    record[field] = prior
    stack_scan(lab)
    stack_scan(lab)
    assert not lab.board()[child]["waiting"]
    if location == "parent_retry":
        result, _ = run()
        assert result["result"] == "retry" and not lab.forge.writes
    lab.boot()
    lab.engine.dispatch()
    worker = lab.active("Developer")
    assert worker["card"] == child
    if mode == "quiet":
        assert worker["session"] == original["session"]
    lab.engine.dispatch()
    starts = [
        event for event in lab.trace if event["operation"] == "worker.request" and CHILD in event["links"]
    ]
    assert len(starts) == (2 if mode == "quiet" else 1)
    assert sources(lab)[CLIENT]["waiting"] == [parent]
    assert not lab.forge.writes and (first.tip(), second.tip()) == (first.base, second.base)


@pytest.mark.parametrize(
    "obstacle", ["review", "peer", "operator", "operator_pr", "scope", "park", "failed_ci", "other_retry"]
)
def test_ci_stop_does_not_release_unverified_stack(tmp_path, monkeypatch, obstacle):
    lab, parent, run, first, second, api = reviewed_ci_stack(tmp_path, monkeypatch)
    lab.forge.open(CHILD)
    lab.forge.issues[CHILD]["body"] = f"Blocked by {ISSUE}"
    assert stack_scan(lab)[CHILD] == "intake"
    child = sources(lab)[CHILD]["id"]
    api.checks[SECOND] = Unavailable("no permission")
    if obstacle == "failed_ci":
        api.checks[REPO] = [action(conclusion="failure", head=first.head)]
    with monkeypatch.context() as failures:
        if obstacle == "other_retry":

            def unavailable(*_):
                raise Unavailable("Cannot read a landing receipt")

            failures.setattr("galere.integration.Integration.reconcile", unavailable)
        exhaust_ci(lab, run)
    pull = lab.forge.pulls[OTHER]
    original_notes, original_title = pull["comments_log"].copy(), pull["title"]
    if obstacle == "review":
        pull["comments_log"].clear()
    elif obstacle == "peer":
        pull["head"]["sha"] = "b" * 40
    elif obstacle in {"operator", "operator_pr"}:
        discussion = lab.forge.issues[ISSUE] if obstacle == "operator" else pull
        discussion["comments_log"].append(
            item(
                "operator",
                discussion["html_url"] + "#issuecomment-99",
                "Hold all work.",
                created_at="2026-03-01T13:00:00Z",
            )
        )
    elif obstacle == "scope":
        pull["title"] = "[HOLD] Do not start the dependent work"
    elif obstacle == "park":
        lab.operator("card.park", card=parent)

    unrelated = lab.create(title="Unrelated")
    lab.boot()
    # Dispatch also checks evidence when no admission scan has run since the change.
    lab.engine.dispatch()
    assert lab.active("Developer")["card"] == unrelated
    lab.forge.open(CLIENT)
    lab.forge.issues[CLIENT]["body"] = f"Blocked by {ISSUE}"
    plans = stack_scan(lab)
    if obstacle in {"review", "peer", "operator", "operator_pr", "scope"}:
        assert plans[CHILD] == plans[CLIENT] == "inconsistent"
        assert CLIENT not in sources(lab)
    else:
        assert sources(lab)[CLIENT]["waiting"] == [parent]
    assert lab.board()[child]["waiting"] == [parent]
    lab.boot()
    lab.engine.dispatch()
    assert lab.active("Developer")["card"] == unrelated and not lab.forge.writes

    if obstacle in {"park", "failed_ci", "other_retry"}:
        return
    lab.reply(lab.active("Developer")["request"], "blocked")
    lab.engine.reconcile()
    pull["head"]["sha"] = second.head
    pull["comments_log"] = original_notes
    pull["title"] = original_title
    lab.forge.issues[ISSUE]["comments_log"].clear()
    stack_scan(lab)
    lab.boot()
    lab.engine.dispatch()
    stack_scan(lab)
    lab.engine.dispatch()
    assert not lab.board()[child]["waiting"]
    starts = [
        event for event in lab.trace if event["operation"] == "worker.request" and CHILD in event["links"]
    ]
    assert len(starts) == 1 and not lab.forge.writes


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
