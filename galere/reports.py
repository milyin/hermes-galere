"""GitHub evidence for an Architect discussion on a Developer's report."""

from __future__ import annotations

import re

from . import cards, roadmap, steps
from .config import UMBRELLA
from .github import (
    GitHubResponseError,
    InvalidAgreement,
    Unavailable,
    actor,
    canonical,
    digest,
    edited,
    labels,
    pull_links,
    reference,
    report_only,
    signed_by,
)
from .store import Error


def _note(issue, url):
    return next((c for c in issue["comments_log"] if url and c["html_url"] == url), None)


def _version(note):
    return dict(url=note["html_url"], digest=digest(note), at=edited(note))


def check_developer(gh, run, raw):
    """Keep missing publication links on the author's own session for correction."""
    result = cards.decode(raw, run)
    cfg = run["config"]
    operation = steps.publication(cfg, result["status"])
    report_result = operation == "report" or (not steps.structured(cfg) and result["status"] == "report")
    if (
        operation != "delivery"
        and not report_result
        and (steps.structured(cfg) or result["status"] != "ready")
    ):
        return
    refs = result.get("links", run["context"]["links"])
    if any(pull_links(refs)):
        if report_result:
            raise Error("The report result cannot include PR deliveries.")
        return
    if not report_result and "contract" in run["context"]:
        if steps.structured(cfg):
            raise Error("Return the pull request in links.delivery.")
        raise Error("Return a delivery for ready, or report for an investigation.")
    if not refs.get("report"):
        raise Error("Return the full PR link or the signed issue comment permalink named report.")
    source = run["context"]["source"]
    repo = reference(run["context"]["project"], source, "issues")[0]["name"]
    report = _note(gh.issue(source), refs["report"])
    if not report:
        raise Error("Publish the report on the original issue and return its exact comment permalink.")
    _attribution(run, repo, report)


def _later(issue, note, earlier):
    """GitHub orders issue comments by creation, including ties within one second."""
    notes = issue["comments_log"]
    return notes.index(note) > notes.index(earlier) and (note.get("created_at") or edited(note)) >= edited(
        earlier
    )


def _publication(manager, row, issue, run=None, refs=None):
    """Bind the decision to the exact publications. Their meaning belongs to the participants."""
    refs = refs or row["links"]
    repo = reference(manager.cfg, row["source"], "issues")[0]["name"]
    manager._scope(row, issue, [])
    report = _note(issue, refs["report"])
    if not report or not report_only(refs):
        raise InvalidAgreement(
            "Expected the Developer’s signed report on the original issue without a delivery."
        )
    manager._signed(row, "Developer", repo, [report])
    proposal = _note(issue, refs.get("proposal"))
    if not proposal or not _later(issue, proposal, report):
        raise InvalidAgreement("Publish a fresh proposal on this issue after the report.")
    if run:
        _attribution(run, repo, proposal)
    else:
        manager._signed(row, "Architect", repo, [proposal])
    return dict(report=_version(report), proposal=_version(proposal))


def _attribution(run, repo, note):
    cfg = run["config"]
    if not signed_by(note, cfg, repo):
        raise Error(f"Publish the {cfg['role']} comment with the configured App and this turn’s attribution.")


def current(manager, row, issue):
    with manager.store.transaction(read=True) as tx:
        saved = tx.option("proposal-" + row["id"])
    # A decision recorded by an earlier release may also contain a list
    # parsed from the proposal. Preserve the receipt without parsing prose.
    if not saved or any(saved.get(key) != value for key, value in _publication(manager, row, issue).items()):
        raise InvalidAgreement("The report or proposal changed. The Architect must ask for a new decision.")
    return saved


def decision(manager, row, issue, comment):
    saved = current(manager, row, issue)
    reply = manager._decision(issue, comment)
    proposal = _note(issue, row["links"]["proposal"])
    if not reply or not (reply.get("body") or "").strip() or not _later(issue, reply, proposal):
        raise InvalidAgreement("Reply on this issue after the latest Architect proposal.")
    latest = max(
        (i for i in reversed(issue["comments_log"]) if actor(i) == manager.operator),
        key=edited,
    )
    if reply != latest:
        raise InvalidAgreement("Check the operator’s latest comment before continuing.")
    return {
        **saved,
        "comment": comment,
        "digest": digest(reply),
        "at": edited(reply),
        "operator": manager.operator,
    }


def reconcile(manager, table):
    """A deleted or edited proposal cannot keep a stale approval request alive."""
    for row in table.values():
        if row["phase"] != "report_decision" or row["hold"] or row["run"]:
            continue
        issue = manager.gh.issue(row["source"])
        try:
            current(manager, row, issue)
        except InvalidAgreement as exc:
            with manager.store.transaction("GitHubManager") as tx:
                latest = tx.card(row["id"], manager.project)
                if (
                    latest["phase"] == row["phase"]
                    and not latest["hold"]
                    and latest["links"] == row["links"]
                    and latest["generation"] == row["generation"]
                ):
                    cards.discuss(tx, latest, reason=str(exc))


def _active(manager, run):
    with manager.store.transaction(read=True) as tx:
        cfg = tx.project(run["project"])["config"]
        if cfg["operator"].casefold() != manager.operator or cfg["label"] != manager.cfg["label"]:
            raise InvalidAgreement("The operator or intake label changed. Request a new discussion.")
        latest = cards.board(tx, run["project"]).get(run["card"])
        if (
            not latest
            or latest["run"] != run["id"]
            or latest["hold"]
            or latest["waiting"]
            or latest["generation"] != run["generation"]
            or latest["links"] != run["context"]["links"]
            or latest["phase"] != "report_" + run["config"]["report_stage"]
            or latest["acceptance"] != run["context"]["evidence"]
            or tx.run(run["id"])["cancel"]
        ):
            raise Error("The card or its prerequisites changed during the Architect turn.")
        return latest


def preflight(manager, run):
    row = _active(manager, run)
    issue = manager.gh.issue(row["source"])
    if run["config"]["report_stage"] == "apply":
        accepted = row["acceptance"]
        if not accepted or decision(manager, row, issue, accepted["comment"]) != accepted:
            raise InvalidAgreement("The operator’s decision changed. Revisit the proposal on the issue.")
    else:
        note = _note(issue, row["links"]["report"])
        repo = reference(manager.cfg, row["source"], "issues")[0]["name"]
        if not note or issue["state"] != "open":
            raise Error("Check the original issue and the Developer’s report before reviewing it.")
        try:
            manager._signed(row, "Developer", repo, [note])
            manager._scope(row, issue, [])
        except InvalidAgreement as exc:
            raise Error(str(exc)) from exc
    return row, issue


def before_turn(manager, run):
    row, issue = preflight(manager, run)
    if run["config"]["report_stage"] == "review":
        report = _version(_note(issue, row["links"]["report"]))
        # A signature can be identical across card generations. Remember which
        # comments already existed before the first attempt, using GitHub links
        # rather than comparing the gateway clock with the forge's clock.
        with manager.store.transaction("supervisor") as tx:
            active = tx.run(run["id"])
            if active["cancel"] or active["handled"]:
                raise Error("This review was cancelled or superseded.")
            key = "proposal-" + row["id"]
            snapshot = tx.option(key)
            if not snapshot or snapshot.get("report") != report or "existing" not in snapshot:
                snapshot = {"report": report, "existing": [c["html_url"] for c in issue["comments_log"]]}
                tx.set_option(key, snapshot)
            # A resend can recover an answer published after this snapshot.
            # A new discussion or restart clears it. Successful review replaces
            # it with the proof used for the operator decision.
            return snapshot


def _check_plans(manager, row, run, refs):
    """Verify each returned publication. The applying Worker owns scope and completeness."""
    plans = {k: v for k, v in refs.items() if k == "plan" or k.startswith("plan-")}
    if "plan" not in plans or any(not re.fullmatch(r"plan(?:-(?:[2-9]|[1-9]\d+))?", k) for k in plans):
        raise Error("Return signed plan comment links as plan, plan-2 and so on.")
    with manager.store.transaction(read=True) as tx:
        tracked = {r["source"]: r for r in cards.board(tx, manager.project).values() if r["source"]}
    seen, lists = set(), {}
    for url in plans.values():
        source = canonical(manager.cfg, url, "issues")
        if source in seen or source == row["source"]:
            raise Error("Return different umbrella issues, separate from the report.")
        seen.add(source)
        target = tracked.get(source)
        if target and (not cards.tracking(target) or target["hold"] or target["closed"]):
            raise Error("An affected plan is held, closed or tracked as an ordinary task.")
        issue = manager.gh.issue(source)
        tags = labels(issue)
        if (
            issue["state"] != "open"
            or UMBRELLA not in tags
            or (not target and manager.cfg["label"].casefold() not in tags)
        ):
            raise Error("Update an open umbrella. Newly admitted plans need both labels.")
        repo = reference(manager.cfg, source, "issues")[0]["name"]
        note = _note(issue, url)
        if not note or edited(note) < row["acceptance"]["at"]:
            raise Error("Supply a comment published or updated on the umbrella after approval.")
        _attribution(run, repo, note)
        # Import administrative data when supplied. Free-form notes can
        # record a decision without replacing the umbrella's task list.
        if plan := roadmap.published_list(manager, source, issue, note):
            lists[source] = plan
    return plans, lists


def verify_reply(manager, run, raw, *, original=None, check=lambda: None):
    """The Architect's supervisor validates external evidence using that Worker's App."""
    result = cards.decode(raw, run)
    if (
        steps.structured(run["config"])
        and steps.publication(run["config"], result["status"]) not in {"proposal", "plan"}
    ) or (not steps.structured(run["config"]) and result["status"] != "ready"):
        return None
    refs = result["links"]
    try:
        row, issue = preflight(manager, run)
    except InvalidAgreement as exc:
        if run["config"]["report_stage"] == "apply" and "publications" not in run["config"]:
            return {"plans": {}, "check": "stale", "reason": str(exc)}
        raise
    if not report_only(refs):
        raise Error("Keep PR deliveries separate from a report discussion.")
    if run["config"]["report_stage"] == "review":
        try:
            proof = _publication(manager, row, issue, run, refs)
        except InvalidAgreement as exc:
            raise Error(str(exc)) from exc
        if not original or proof["report"] != original["report"]:
            raise InvalidAgreement("The report changed while the Architect was reviewing it.")
        if refs["proposal"] in original["existing"]:
            raise Error(
                "Publish a new proposal on the original issue for this review. The previous discussion is over."
            )
        proposal = _note(issue, refs["proposal"])
        for key in ("proposal", "feedback"):
            previous = _note(issue, row["links"].get(key))
            if previous and not _later(issue, proposal, previous):
                raise Error("Publish a new proposal after the last exchange on the issue.")
        return proof

    path = run["context"].get("operations", {}).get(result["status"], [])
    direct = "publications" in run["config"]
    if direct:
        if path != ["close"]:
            raise Error("The plan update must lead to the close operation.")
    elif not path or path[0] != "verify_plans":
        return {"plans": {}, "closed": False}
    try:
        plans, lists = _check_plans(manager, row, run, refs)
    except GitHubResponseError as exc:
        if direct or exc.status != 404 or not steps.structured(run["config"]):
            raise
        return {"plans": {}, "check": "incomplete", "reason": str(exc)}
    except Unavailable:
        raise
    except Error as exc:
        if direct:
            raise
        return {"plans": {}, "check": "incomplete", "reason": str(exc)}
    if not direct and path[1:] != ["close"]:
        return {"plans": plans, "closed": False, "published_lists": lists}
    if not manager._peers_landed(issue, []):
        raise Unavailable("Waiting for other participating installations to land.")
    check()
    # Re-read after the potentially slow cross-repository checks. Only the
    # Architect's own grant may perform this close, including lost-ack retries.
    try:
        row, _ = preflight(manager, run)
    except InvalidAgreement as exc:
        if direct:
            raise
        return {"plans": plans, "closure": "stale", "reason": str(exc)}
    _active(manager, run)
    manager.gh.close(row["source"])
    return {"plans": plans, "published_lists": lists}
