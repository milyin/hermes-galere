"""GitHub planning conventions. Only the Architect decides scope, order and readiness.

The installed GitHub Manager mirrors signed plans. The card engine only sees
ordered source links, a priority and a checkpoint for independent verification.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime

from . import cards, review_scope, steps
from .github import (
    GitHubResponseError,
    Unavailable,
    actor,
    canonical,
    digest,
    edited,
    labels,
    reference,
    signed,
    signed_by,
)
from .prompt_templates import FollowUp, diagnostic
from .store import Error, encode


class Reassess(Error):
    """New evidence superseded the plan. A retry of the same review would be stale."""


class ReassessmentRequired(FollowUp, Reassess):
    """Preserve the stale-review signal while the caller selects guidance."""


def pipeline(cfg):
    return cfg["umbrella_pipeline"]


def fingerprint(*items):
    return hashlib.sha256(encode(items).encode()).hexdigest()


def scope_revision(record):
    """Issue and PR titles can carry instructions just like their descriptions."""
    return fingerprint(record.get("title"), record["body"])


def marker(label):
    return "Galère plan / " + label


def _field(lines, name):
    values = [s.split(":", 1)[1].strip() for s in lines if s.lower().startswith(name + ":")]
    if len(values) != 1:
        raise Error(f"The plan requires exactly one {name} field.")
    return values[0]


def parse(cfg, source, issue, note):
    lines = [line.strip() for line in note["body"].splitlines()]
    priority = _field(lines, "priority")
    if not re.fullmatch(r"[1-9][0-9]{0,3}", priority):
        raise Error("Plan priority must be an integer from 1 to 9999.")
    children, open_items = [], []
    for line in lines:
        if re.match(r"(?:[-+*]|\d+[.)])\s+\[[ xX]?\]", line):
            match = re.match(r"(?:[-+*]|\d+[.)])\s+\[([ xX])\]\s+(\S+)", line)
            if not match:
                raise Error("A plan checkbox is missing its leading task URL.")
            child = canonical(cfg, match[2], "issues")
            if child == source or child in children:
                raise Error("A plan cannot list itself or repeat a task.")
            children.append(child)
            if match[1] == " ":
                open_items.append(child)
    # Reordering priorities is administrative. A real scope, evidence or target
    # change invalidates the independent review.
    content = [s for s in lines if not s.lower().startswith("priority:")]
    if content and re.search(r" \d+\.\d+\.\d+\+[a-f0-9]{8}, ", content[-1]):
        content.pop()
    revision = fingerprint(note["html_url"], content)
    return dict(
        url=note["html_url"],
        revision=revision,
        assessed_at=edited(note),
        priority=int(priority),
        children=children,
        remaining=open_items,
        targets={},
        status="tracking",
        candidate=None,
    )


def marked(cfg, note):
    return (note.get("body") or "").strip().split("\n", 1)[0].strip() == marker(cfg["label"])


def published_list(manager, source, issue, note):
    """Import a list when available. It is independent of the report's delivery."""
    if not marked(manager.cfg, note):
        return None
    try:
        plan = parse(manager.cfg, source, issue, note)
    except Error:
        # A malformed list is addressed on the target umbrella by reconciliation.
        return None
    outcomes(manager, plan)
    return plan


def _assessment_note(cfg, source, issue, note, prior):
    if marked(cfg, note):
        return parse(cfg, source, issue, note)
    # A signed explanation can stand on its own. Preserve the last known
    # administrative list until an explicit plan changes it.
    return dict(
        url=note["html_url"],
        revision=fingerprint(note["html_url"], note["body"]),
        standalone=True,
        assessed_at=edited(note),
        priority=prior.get("priority", 0),
        children=prior.get("children", []),
        remaining=prior.get("remaining", []),
        targets={},
        status="tracking",
        candidate=None,
    )


def current(manager, row, issue):
    """Match the installation and a successful, authorized plan-writing invocation."""
    cfg = manager.cfg
    repo = reference(cfg, row["source"], "issues")[0]["name"]
    with manager.store.transaction(read=True) as tx:
        prior = cards.plan(tx, row)
        authors = tx.all(
            """SELECT DISTINCT json_extract(config,'$.signature') signature,
              json_extract(config,?) identity, proof.value AS publication
              FROM runs LEFT JOIN json_each(metrics,'$.report_proof.plans') AS proof
              WHERE project=? AND state='finished' AND (
                (job IS NOT NULL AND json_extract(config,'$.assignment')='plan' AND result IN ('ready','blocked'))
                OR (card=? AND json_type(metrics,'$.assessment')='object')
                OR (json_extract(config,'$.report_stage')='apply' AND proof.value IS NOT NULL))""",
            '$.identity."' + repo + '"',
            manager.project,
            row["id"],
        )
    notes = []
    for note in issue["comments_log"]:
        if not marked(cfg, note) and not (prior.get("standalone") and prior.get("url") == note["html_url"]):
            continue
        if any(
            (a["publication"] is None or a["publication"] == note["html_url"])
            and signed(note, a["identity"], a["signature"])
            for a in authors
        ):
            notes.append(note)
    if not notes:
        return {}
    note = max(reversed(notes), key=edited)
    latest = _assessment_note(cfg, row["source"], issue, note, prior)
    if prior.get("candidate") and latest["revision"] == prior.get("revision"):
        if "unrelated" in prior:
            latest["unrelated"] = prior["unrelated"]
        latest.update(
            targets=prior["targets"],
            branches=prior.get("branches"),
            status="verify",
            candidate=fingerprint(prior["revision"], issue["title"], issue["body"]),
        )
    return latest


def outcomes(manager, plan, *, verify=False):
    """Record actual outcomes, including a deletion before an external issue was closed."""
    with manager.store.transaction(read=True) as tx:
        temporary = {"id": "_", "plan": plan, "source": None}
        rows = {
            r["id"]: r
            for r in tx.all(
                "SELECT id,source,phase,hold FROM cards WHERE project=? AND deleted IS NULL", manager.project
            )
        }
        cards.membership(tx, manager.project, {**rows, "_": temporary})
    external = {}
    states = temporary["subtasks"]
    for url, status in list(states.items()):
        if status == "awaiting intake":
            # A checkbox can lag behind the source. Never convert a failed
            # lookup into a deletion or let it discharge the parent's wait.
            try:
                record = manager.gh.issue_record(url)
            except (GitHubResponseError, Unavailable):
                if verify:
                    # A submitted worklist needs evidence. Preserve the provider
                    # error so verification can retry an outage on the same reply.
                    raise
                external[url] = states[url] = "lookup failed"
            else:
                if record["state"] == "closed":
                    external[url] = states[url] = "closed"
                elif "labels" in record and manager.cfg["label"].casefold() not in labels(record):
                    # The intake label matters only before a card exists. A
                    # required issue can intentionally remain unselected.
                    external[url] = states[url] = "not selected"
    if external:
        plan["external"] = external
    return states


def branches(config):
    return {r["name"]: r["branch"] for r in config["resources"]}


def _scoped_review(row, issue, operator):
    """A confirmed comment still requires path checks after an interrupted GitHub close."""
    if row["phase"] == "approval":
        return issue["state"] == "open"
    accepted = row["acceptance"]
    return (
        row["phase"] == "verify"
        and bool(accepted)
        and accepted["operator"] == operator
        and bool(accepted.get("comment"))
        and "closure" not in accepted["report"]
    )


def obstacle(manager, plan, heads, *, completed=False, scoped_review=False):
    reviewed = plan["targets"]
    # Older assessments only recorded repository names and commit IDs.
    if plan.get("branches") and plan["branches"] != branches(manager.cfg):
        return ReassessmentRequired("github_targets", "The target branches changed.")
    if reviewed.keys() != heads.keys():
        return ReassessmentRequired("github_targets", "The target repositories changed.")
    for name, sha in reviewed.items():
        head = heads[name]
        if sha == head:
            continue
        if completed:
            if manager.gh.advanced(name, sha, head):
                continue
        elif scoped_review and review_scope.unrelated_advance(
            manager.gh, name, sha, head, plan.get("unrelated", {}).get(name)
        ):
            continue
        return ReassessmentRequired("github_targets", "The integrated revision changed.")
    for link, status in outcomes(manager, plan).items():
        if status == "deleted":
            continue
        if status != "closed" or manager.gh.issue_record(link)["state"] != "closed":
            return ReassessmentRequired("github_child", f"A required task is still open. {link}")
    return ""


def before_assessment(manager, run):
    """Pin the objective and revisions the Worker is asked to assess."""
    issue = manager.gh.issue(run["context"]["source"])
    heads = manager.gh.heads()
    run["context"]["assessment"]["targets"] = heads
    return {"objective": fingerprint(issue["title"], issue["body"]), "targets": heads}


def assessment(manager, run, result, original=None):
    """Only an individual card's assessment can advance to independent review."""
    output = steps.publication(run["config"], result["status"])
    if steps.duty(output) != "assessment":
        return None
    source = run["context"]["source"]
    cfg = manager.cfg
    issue = manager.gh.issue(source)
    url = result["links"]["plan"]
    repo = reference(cfg, source, "issues")[0]["name"]
    note = next((c for c in issue["comments_log"] if c["html_url"] == url), None)
    if not signed_by(note, run["config"], repo):
        raise Error("Return the signed plan comment on the current objective using this turn’s attribution.")
    plan = _assessment_note(cfg, source, issue, note, run["context"]["assessment"].get("plan", {}))
    heads = manager.gh.heads()
    if original and (
        original["objective"] != fingerprint(issue["title"], issue["body"]) or original["targets"] != heads
    ):
        raise Reassess("The goal or integrated revisions changed during assessment.")
    if output == "worklist":
        if plan.get("standalone") or not cards.unfinished(outcomes(manager, plan, verify=True)):
            raise Error("Return a signed checklist with at least one outstanding task.")
        return plan
    if paths := review_scope.parse(branches(cfg), note):
        plan["unrelated"] = paths
    plan.update(
        targets=heads,
        branches=branches(manager.cfg),
        status="verify",
        candidate=fingerprint(plan["revision"], issue["title"], issue["body"]),
    )
    if reason := obstacle(manager, plan, heads):
        if "lookup failed" in plan.get("external", {}).values():
            raise Unavailable("Waiting for the subtask lookup.")
        plan.update(candidate=None, status="tracking", target_result="incomplete", target_reason=reason.fact)
    return plan


def check(manager, row, issue, expected, *, completed=False):
    """Revalidate the plan and all its evidence before approval and again before closure."""
    try:
        latest = current(manager, row, issue)
    except FollowUp as exc:
        raise ReassessmentRequired(exc.key, exc.fact) from exc
    except Error as exc:
        raise Reassess(str(exc)) from exc
    if (
        not latest.get("candidate")
        or latest["candidate"] != expected.get("candidate")
        or latest["url"] != row["links"].get("plan")
    ):
        raise ReassessmentRequired("github_assessment", "The current plan no longer matches the review.")
    if reason := obstacle(
        manager,
        latest,
        manager.gh.heads(),
        completed=completed,
        scoped_review=_scoped_review(row, issue, manager.operator),
    ):
        raise reason
    latest["assessed_at"] = expected["assessed_at"]
    return latest


def matches_review(saved, report, plan):
    """Match the successful review receipt independently of any cached closure observation."""
    return (
        report is not None
        and plan.get("candidate") is not None
        and saved.get("url") == report["html_url"]
        and saved.get("digest") == digest(report)
        and saved.get("candidate") == plan.get("candidate")
        and edited(report) >= plan["assessed_at"]
    )


def _timestamp(value):
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError
    return stamp


def after_closure(issue, reply, *, strict=True):
    """An edit to an old reply cannot override a later closure."""
    try:
        closed = _timestamp(issue.get("closed_at"))
        created = reply.get("created_at") if strict else reply.get("created_at") or edited(reply)
        return _timestamp(created) > closed
    except (TypeError, ValueError):
        # A Manager can assess prose when the closure time is unavailable.
        return not strict


def closure(issue, report, operator):
    """Describe the current closure for the card. Only live GitHub reads can authorize it."""
    if issue.get("state") != "closed":
        return None
    if issue.get("state_reason") == "not_planned":
        return {"reason": "The umbrella was closed as not planned."}
    if issue.get("state_reason") != "completed":
        return {"reason": "GitHub does not show a completed closure."}
    closer = (issue.get("closed_by") or {}).get("login")
    if not closer or closer.casefold() != operator:
        return {"reason": "GitHub does not show a closure by the configured operator."}

    try:
        closed = _timestamp(issue.get("closed_at"))
        reviewed = _timestamp(edited(report))
        if closed < reviewed:
            return {"reason": "The umbrella was closed before the latest review."}
        if closed == reviewed:
            return {"reason": "The closure and latest review happened in the same second."}
        if any(
            actor(note) == operator and _timestamp(edited(note)) >= closed for note in issue["comments_log"]
        ):
            return {"reason": "An operator comment may supersede the closure."}
    except (TypeError, ValueError):
        return {"reason": "GitHub timestamps cannot establish the order of the review and closure."}
    return {
        "closed_at": issue["closed_at"],
        "closed_by": closer.casefold(),
        "state_reason": issue["state_reason"],
        "reviewed_at": edited(report),
    }


def verify_reply(manager, run, raw):
    """Keep stale or incomplete reviews out of the operator's approval queue."""
    result = cards.decode(raw, run)
    if steps.duty(steps.publication(run["config"], result["status"])) != "findings":
        return
    row = manager.card(run["card"])
    issue = manager.gh.issue(row["source"])
    plan = check(manager, row, issue, run["context"]["verification"])
    repo = reference(manager.cfg, row["source"], "issues")[0]["name"]
    notes = {n["html_url"]: n for n in issue["comments_log"]}
    report = notes.get(result["links"]["report"])
    if not signed_by(report, run["config"], repo) or edited(report) < plan["assessed_at"]:
        raise Error("Publish a current signed objective review on this umbrella.")
    return {
        "url": report["html_url"],
        "digest": digest(report),
        "candidate": plan["candidate"],
        "closure": closure(issue, report, manager.operator),
    }


def _completed(row, observed, operator):
    """A qualifying completed closure only needs ancestry for advancing targets."""
    if not observed or "reason" in observed:
        return False
    if row["phase"] == "approval":
        return True
    accepted = row["acceptance"]
    if not accepted or accepted["operator"] != operator:
        return False
    if "closure" in accepted["report"]:
        return accepted["report"]["closure"] == observed
    # The operator may have closed the issue after approving by comment.
    # Keep the review while close rechecks both sources of consent.
    return bool(accepted.get("comment"))


def observe(manager, row, issue, heads, *, verify=False):
    """Read the current plan and closure without applying changes to the card."""
    old = row.get("plan", {})
    reason = ""
    report = observed = None
    try:
        plan = current(manager, row, issue)
    except Error as exc:
        # A malformed replacement cannot silently discharge the previous list.
        plan = dict(old, candidate=None, status="tracking") if old else {}
        reason = diagnostic(exc)
    states = outcomes(manager, plan, verify=verify) if plan else {}
    if plan:
        if old.get("revision") == plan["revision"] and old.get("assessed_at"):
            plan["assessed_at"] = old["assessed_at"]
        if not old.get("candidate") and row["phase"] == "tracking":
            # A global planning pass may update a list, never request review.
            plan["candidate"] = None
        if old.get("candidate") and row["phase"] not in {"tracking", "blocked", "stalled", "invalid"}:
            if old["candidate"] != plan["candidate"]:
                reason = "The objective or its evidence changed."
            else:
                if row["phase"] in {"approval", "verify"}:
                    url = row["links"].get("report")
                    report = next((c for c in issue["comments_log"] if c["html_url"] == url), None)
                    if report:
                        observed = closure(issue, report, manager.operator)
                problem = obstacle(
                    manager,
                    plan,
                    heads,
                    completed=_completed(row, observed, manager.operator),
                    scoped_review=report is not None and _scoped_review(row, issue, manager.operator),
                )
                # Card observations outlive the caller's turn and have no prompt scope.
                if problem:
                    reason = problem.fact
    elif old and not reason:
        reason = "The signed plan is missing."
    return dict(plan=plan, subtasks=states, report=report, closure=observed, reason=reason)


def _sync(manager, row, issue, heads):
    old = row.get("plan", {})
    observation = observe(manager, row, issue, heads)
    plan, reason = observation["plan"], observation["reason"]
    report, observed = observation["report"], observation["closure"]
    with manager.store.transaction("GitHubManager") as tx:
        fresh = tx.card(row["id"], manager.project)
        manager.check_settings(tx, fresh)
        if (
            fresh["generation"] != row["generation"]
            or fresh["phase"] != row["phase"]
            or fresh["hold"]
            or tx.project(manager.project)["paused"]
            or tx.one("SELECT 1 FROM runs WHERE card=? AND handled=0", row["id"])
            or fresh["links"] != row["links"]
            or fresh["acceptance"] != row["acceptance"]
            or cards.plan(tx, fresh) != old
        ):
            return
        if (
            not plan
            and old
            and tx.one(
                """SELECT 1 FROM runs WHERE project=? AND handled=0 AND
               (json_extract(config,'$.assignment')='plan' OR json_extract(config,'$.report_stage')='apply')""",
                manager.project,
            )
        ):
            # A writer may have just replaced its signature. Its new proof is
            # authoritative only after collection. Do not lose the old list.
            return
        if old != plan and not cards.record_plan(tx, fresh, plan, old):
            return
        if not reason and fresh["phase"] in {"approval", "verify"}:
            key = "review-" + row["id"]
            review = tx.option(key, {})
            if not matches_review(review, report, plan):
                reason = "The independent review changed."
            elif fresh["phase"] == "approval" and observed != review.get("closure"):
                tx.set_option(key, {**review, "closure": observed})
        if reason and (row["reason"] != reason or row["phase"] not in {"tracking", "work"}):
            cards.reconsider(tx, fresh, reason)


def reconcile(manager, table):
    """Run before a scheduled Manager turn. Network reads are deliberately outside write transactions."""
    active = [r for r in table.values() if cards.tracking(r) and not r["closed"] and not r["hold"]]
    if not active:
        return
    heads = manager.gh.heads()
    observations = []
    for row in active:
        issue = manager.gh.issue(row["source"])
        operator = [
            (c["html_url"], c.get("body"))
            for c in issue["comments_log"]
            if (c.get("user") or {}).get("login", "").casefold() == manager.operator
        ]
        observations.append((row["source"], issue["title"], issue["body"], operator))
        if not row["run"]:
            _sync(manager, row, issue, heads)
    # Never wake the planner for its own routine progress comments.
    key = "planning-sources-" + manager.project
    seen = fingerprint(sorted(heads.items()), observations)
    with manager.store.transaction("GitHubManager") as tx:
        previous = tx.option(key)
        if previous != seen:
            tx.set_option(key, seen)
            if previous:
                tx.event(
                    "plan.evidence", manager.project, reason="Project targets or operator direction changed"
                )
        # Ask the Architect to resolve each new tie once. The Manager must
        # never choose the winner or repeatedly start an unchanged assessment.
        conflict_key = "planning-ties-" + manager.project
        ties = cards.priority_ties(cards.board(tx, manager.project).values())
        if ties != tx.option(conflict_key, []):
            tx.set_option(conflict_key, ties)
            if ties:
                tx.event(
                    "plan.evidence", manager.project, reason="Assign distinct priorities to the tied plans"
                )
