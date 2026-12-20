"""GitHub planning conventions. Only the Architect decides scope, order and readiness.

The installed GitHub Manager mirrors signed plans. The card engine only sees
ordered source links, a priority and a checkpoint for independent verification.
"""

from __future__ import annotations

import hashlib
import re

from . import cards
from .github import GitHubResponseError, Unavailable, actor, canonical, digest, edited, reference
from .store import Error, encode


class Reassess(Error):
    """New evidence superseded the plan. A retry of the same review would be stale."""


def pipeline(cfg):
    return cfg["umbrella_pipeline"]


def fingerprint(*items):
    return hashlib.sha256(encode(items).encode()).hexdigest()


def marker(label):
    return "Galère plan / " + label


def _field(lines, name):
    values = [s.split(":", 1)[1].strip() for s in lines if s.lower().startswith(name + ":")]
    if len(values) != 1:
        raise Error(f"Give the plan one {name} field.")
    return values[0]


def parse(cfg, source, issue, note):
    lines = [line.strip() for line in note["body"].splitlines()]
    status = _field(lines, "status").casefold()
    if status not in {"tracking", "verify"}:
        raise Error("Use tracking or verify for plan status.")
    priority = _field(lines, "priority")
    if not re.fullmatch(r"[1-9][0-9]{0,3}", priority):
        raise Error("Give each plan a priority from 1 to 9999, highest first.")
    children, open_items, targets = [], [], {}
    for line in lines:
        if re.match(r"(?:[-+*]|\d+[.)])\s+\[[ xX]?\]", line):
            match = re.match(r"(?:[-+*]|\d+[.)])\s+\[([ xX])\]\s+(\S+)", line)
            if not match:
                raise Error("Start each plan checkbox with a full task URL.")
            child = canonical(cfg, match[2], "issues")
            if child == source or child in children:
                raise Error("A plan cannot list itself or repeat a task.")
            children.append(child)
            if match[1] == " ":
                open_items.append(child)
        if line.lower().startswith("target:"):
            match = re.fullmatch(r"Target:\s*([^@\s]+)@([0-9a-f]{40})", line, re.I)
            if not match or match[1] in targets:
                raise Error("Use one Target line per repository with its full integrated revision.")
            targets[match[1]] = match[2].lower()
    if status == "verify" and open_items:
        raise Error("Complete the plan checklist before requesting verification.")
    if status == "verify" and set(targets) != {r["name"] for r in cfg["repositories"]}:
        raise Error("List every repository's integrated revision before requesting verification.")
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
        targets=targets,
        status=status,
        candidate=fingerprint(revision, issue["title"], issue["body"]) if status == "verify" else None,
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
                (job IS NOT NULL AND (json_extract(config,'$.assignment')='plan' OR
                  (json_type(config,'$.assignment') IS NULL AND json_extract(config,'$.role')='Architect'))
                  AND result IN ('ready','blocked'))
                OR (card=? AND json_extract(config,'$.assignment')='assess' AND result IN ('ready','more_work'))
                OR (json_extract(config,'$.report_stage')='apply' AND result='ready' AND proof.value IS NOT NULL))""",
            '$.identity."' + repo + '"',
            manager.project,
            row["id"],
        )
    notes = []
    for note in issue["comments_log"]:
        lines = {s.strip() for s in (note.get("body") or "").splitlines()}
        if (note.get("body") or "").strip().split("\n", 1)[0].strip() != marker(cfg["label"]):
            continue
        if any(
            a["signature"] in lines
            and (a["identity"] or "").casefold() == actor(note)
            and (a["publication"] is None or a["publication"] == note["html_url"])
            for a in authors
        ):
            notes.append(note)
    if not notes:
        return {}
    note = max(reversed(notes), key=edited)
    latest = parse(cfg, row["source"], issue, note)
    # Keep a verified pre-upgrade decision valid if the exact signed publication
    # and objective are still current. Edits to priority alone remain harmless.
    if (
        latest.get("candidate")
        and prior.get("candidate")
        and (
            prior.get("scope") == latest["revision"]
            or (
                "assessed_at" not in prior
                and prior["revision"] == fingerprint(note["html_url"], note["body"], note.get("updated_at"))
            )
        )
    ):
        latest["scope"] = latest["revision"]
        latest["revision"] = prior["revision"]
        latest["candidate"] = fingerprint(prior["revision"], issue["title"], issue["body"])
    return latest


def outcomes(manager, plan):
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
                external[url] = states[url] = "lookup failed"
            else:
                if record["state"] == "closed":
                    external[url] = states[url] = "closed"
    if external:
        plan["external"] = external
    return states


def obstacle(manager, plan, heads):
    if plan["targets"] != heads:
        return "The integrated revision changed. Reassess the current targets."
    for link, status in outcomes(manager, plan).items():
        if status == "deleted":
            continue
        if status != "closed" or manager.gh.issue_record(link)["state"] != "closed":
            return "A required task is still open. Reassess " + link
    return ""


def assessment(manager, run, result):
    """Only an individual card's assessment can advance to independent review."""
    if result["status"] not in {"ready", "more_work"}:
        return None
    source = run["context"]["source"]
    cfg = manager.cfg
    issue = manager.gh.issue(source)
    url = result["links"]["plan"]
    repo = reference(cfg, source, "issues")[0]["name"]
    note = next((c for c in issue["comments_log"] if c["html_url"] == url), None)
    if (
        not note
        or actor(note) != run["config"]["identity"][repo].casefold()
        or not (body := note.get("body", "").strip().splitlines())
        or body[0].strip() != marker(cfg["label"])
        or run["config"].get("signature") not in {line.strip() for line in body}
    ):
        raise Error("Return the signed plan comment on the current objective using this turn’s attribution.")
    plan = parse(cfg, source, issue, note)
    if result["status"] == "ready":
        if not plan["candidate"]:
            raise Error(
                "Publish an assessment with verify status and integrated revisions before requesting review."
            )
        heads = manager.gh.heads()
        if reason := obstacle(manager, plan, heads):
            if "lookup failed" in plan.get("external", {}).values():
                raise Unavailable("Waiting for the subtask lookup.")
            plan.update(
                candidate=None,
                target_result="stale" if plan["targets"] != heads else "incomplete",
                target_reason=reason,
            )
    else:
        if plan["status"] != "tracking" or not any(
            s not in {"deleted", "closed", "lookup failed"} for s in outcomes(manager, plan).values()
        ):
            raise Error("For more_work publish a tracking plan with at least one outstanding task.")
    return plan


def check(manager, row, issue, expected):
    """Revalidate the plan and all its evidence before approval and again before closure."""
    try:
        latest = current(manager, row, issue)
    except Error as exc:
        raise Reassess(str(exc)) from exc
    if (
        not latest.get("candidate")
        or latest["candidate"] != expected.get("candidate")
        or latest["url"] != row["links"].get("plan")
    ):
        raise Reassess("The current plan needs a fresh Architect assessment and independent review.")
    if reason := obstacle(manager, latest, manager.gh.heads()):
        raise Reassess(reason)
    latest["assessed_at"] = expected.get("assessed_at", latest["assessed_at"])
    return latest


def report_matches(plan, report):
    body = report.get("body") or ""
    return bool(re.search(re.escape(plan["url"]) + r"(?![0-9])", body)) and all(
        re.search(r"(?<![a-fA-F0-9])" + head + r"(?![a-fA-F0-9])", body) for head in plan["targets"].values()
    )


def verify_reply(manager, run, raw):
    """Keep stale or incomplete reviews out of the operator's approval queue."""
    result = cards.decode(raw, run)
    if result["status"] not in {"accept", "decline"}:
        return
    row = manager.card(run["card"])
    issue = manager.gh.issue(row["source"])
    plan = check(manager, row, issue, run["context"]["verification"])
    repo = reference(manager.cfg, row["source"], "issues")[0]["name"]
    notes = {n["html_url"]: n for n in issue["comments_log"]}
    report = notes.get(result["links"]["report"])
    cfg = run["config"]
    if (
        not report
        or not report_matches(plan, report)
        or (report.get("user") or {}).get("login", "").casefold() != cfg["identity"][repo].casefold()
        or cfg.get("signature") not in {s.strip() for s in report["body"].splitlines()}
        or edited(report) < plan["assessed_at"]
    ):
        raise Error(
            "Publish a current signed objective review with the plan permalink and all target commits."
        )
    return {"url": report["html_url"], "digest": digest(report), "candidate": plan["candidate"]}


def _sync(manager, row, issue, heads):
    old = row.get("plan", {})
    reason = ""
    try:
        plan = current(manager, row, issue)
    except Error as exc:
        plan, reason = {}, str(exc)
    if plan:
        outcomes(manager, plan)
        if old.get("revision") == plan["revision"] and old.get("assessed_at"):
            plan["assessed_at"] = old["assessed_at"]
        if not old.get("candidate") and row["phase"] == "tracking":
            # A global planning pass may update a list, never request review.
            plan["candidate"] = None
        if old.get("candidate") and row["phase"] not in {"tracking", "blocked", "stalled", "invalid"}:
            if old["candidate"] != plan["candidate"]:
                reason = "The objective or its evidence changed. Assess the current requirements."
            elif old["candidate"] == plan["candidate"]:
                reason = obstacle(manager, plan, heads)
    elif old and not reason:
        reason = "The signed plan is missing. Publish a current assessment."
    with manager.store.transaction("GitHubManager") as tx:
        fresh = tx.card(row["id"], manager.project)
        if (
            fresh["generation"] != row["generation"]
            or fresh["phase"] != row["phase"]
            or fresh["hold"]
            or tx.project(manager.project)["paused"]
            or tx.one("SELECT 1 FROM runs WHERE card=? AND handled=0", row["id"])
            or cards.plan(tx, fresh) != old
        ):
            return
        key = "plan-" + row["id"]
        if old != plan:
            tx.set_option(key, plan)
            try:
                view = cards.board(tx, manager.project)[row["id"]]
            except Error as exc:
                tx.set_option(key, old)
                cards.change(tx, fresh, phase="blocked", reason=str(exc), acceptance=None)
                tx.notice(
                    "cycle-" + row["id"],
                    "configuration",
                    "Correct circular subtask links in " + row["title"],
                    project=manager.project,
                    card=row["id"],
                    url=row["source"],
                )
                tx.event("plan.cycle", manager.project, card=row["id"])
                return
            tx.clear("cycle-" + row["id"])
            tx.event(
                "plan.updated",
                manager.project,
                card=row["id"],
                priority=plan.get("priority"),
                count=len(plan.get("children", [])),
                status=plan.get("status"),
                url=plan.get("url"),
            )
            if view["unfinished"] and row["phase"] != "tracking" and not row["hold"]:
                cards.wait_again(tx, fresh, "A required task is still outstanding.")
                return
            if row["phase"] == "tracking" and plan:
                cards.change(tx, fresh, links={**row["links"], "plan": plan["url"]})
        if reason and (row["reason"] != reason or row["phase"] not in {"tracking", "work"}):
            cards.reconsider(tx, fresh, reason)


def reconcile(manager, table):
    """Run on a Manager scan. Network reads are deliberately outside write transactions."""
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
        # Ask the Architect to resolve each new tie once. A Manager scan must
        # never choose the winner or repeatedly start an unchanged assessment.
        conflict_key = "planning-ties-" + manager.project
        ties = cards.priority_ties(cards.board(tx, manager.project).values())
        if ties != tx.option(conflict_key, []):
            tx.set_option(conflict_key, ties)
            if ties:
                tx.event(
                    "plan.evidence", manager.project, reason="Assign distinct priorities to the tied plans"
                )
