"""GitHub planning conventions. Only the Architect decides scope, order and readiness.

The installed GitHub Manager mirrors signed plans. The card engine only sees
ordered source links, a priority and a checkpoint for independent verification.
"""

from __future__ import annotations

import hashlib
import re

from . import cards
from .github import canonical, reference
from .store import Error, encode


class Reassess(Error):
    """New evidence superseded the plan. A retry of the same QA step would be stale."""


def pipeline(cfg):
    name = next((name for name, spec in cfg["pipelines"].items() if spec.get("tracking")), None)
    if not name:
        raise Error("Save project settings to add the Architect and QA tracking pipeline.")
    return name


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
    if status == "verify" and (open_items or not children):
        raise Error("Complete the plan checklist before requesting verification.")
    if status == "verify" and set(targets) != {r["name"] for r in cfg["repositories"]}:
        raise Error("List every repository's integrated revision before requesting verification.")
    revision = fingerprint(note["html_url"], note["body"], note.get("updated_at"))
    return dict(
        url=note["html_url"],
        revision=revision,
        priority=int(priority),
        children=children,
        remaining=open_items,
        targets=targets,
        status=status,
        candidate=fingerprint(revision, issue["title"], issue["body"]) if status == "verify" else None,
    )


def current(manager, row, issue):
    """Match both the installation and the attribution of a real planning invocation."""
    cfg = manager.cfg
    name = row["snapshot"]["steps"][0]
    repo = reference(cfg, row["source"], "issues")[0]["name"]
    with manager.store.transaction(read=True) as tx:
        authors = tx.all(
            """SELECT DISTINCT json_extract(config,'$.signature') signature,
                json_extract(config,?) identity, proof.value AS publication
                FROM runs LEFT JOIN json_each(metrics,'$.report_proof.plans') AS proof
                WHERE project=? AND ((worker=? AND job IS NOT NULL) OR
                     (json_extract(config,'$.report_stage')='apply' AND result='ready' AND proof.value IS NOT NULL))
                AND json_extract(config,'$.role')='Architect'
                AND state='finished' AND result IN ('ready','blocked')""",
            '$.identity."' + repo + '"',
            manager.project,
            name,
        )
    notes = []
    for comment in issue["comments_log"]:
        lines = [s.strip() for s in (comment.get("body") or "").strip().splitlines()]
        if not lines or lines[0] != marker(cfg["label"]):
            continue
        actor = (comment.get("user") or {}).get("login", "").casefold()
        if any(
            a["signature"] in lines
            and (a["identity"] or "").casefold() == actor
            and (a["publication"] is None or a["publication"] == comment["html_url"])
            for a in authors
        ):
            notes.append(comment)
    if not notes:
        return {}
    note = max(reversed(notes), key=lambda c: c.get("updated_at") or c.get("created_at") or "")
    return parse(cfg, row["source"], issue, note)


def obstacle(manager, plan, heads):
    if plan["targets"] != heads:
        return "The integrated revision changed. Reassess the current targets."
    with manager.store.transaction(read=True) as tx:
        live = {
            c["source"]
            for c in tx.all(
                "SELECT source FROM cards WHERE project=? AND deleted IS NULL AND phase!='closed'",
                manager.project,
            )
        }
    for child in plan["children"]:
        if child in live:
            return "A required task is still open. Reassess " + child
        issue = manager.gh.issue_record(child)
        if issue["state"] != "closed":
            return "A required task is still open. Reassess " + child
        if issue.get("state_reason") in {"not_planned", "duplicate"}:
            return "A required task was closed without completion. Reassess " + child
    return ""


def check(manager, row, issue, expected):
    """Revalidate the plan and all its evidence before approval and again before closure."""
    try:
        latest = current(manager, row, issue)
    except Error as exc:
        raise Reassess(str(exc)) from exc
    if (
        not latest.get("candidate")
        or latest["candidate"] != expected.get("candidate")
        or (expected.get("rejected") == latest["candidate"] or latest["url"] != row["links"].get("plan"))
    ):
        raise Reassess("The current plan needs a fresh Architect assessment and independent QA.")
    if reason := obstacle(manager, latest, manager.gh.heads()):
        raise Reassess(reason)
    return latest


def report_matches(plan, report):
    body = report.get("body") or ""
    return bool(re.search(re.escape(plan["url"]) + r"(?![0-9])", body)) and all(
        re.search(r"(?<![a-fA-F0-9])" + head + r"(?![a-fA-F0-9])", body) for head in plan["targets"].values()
    )


def verify_reply(manager, run, raw):
    """Keep stale or incomplete QA results out of the operator's approval queue."""
    result = cards.decode(raw, run)
    if result["status"] not in {"ready", "changes_requested"}:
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
        or (report.get("updated_at") or "") < (notes[plan["url"]].get("updated_at") or "")
    ):
        raise Error("Publish a current signed QA report with the plan permalink and all target commits.")


def _sync(manager, row, issue, heads):
    old = row.get("plan", {})
    reason = ""
    try:
        plan = current(manager, row, issue)
    except Error as exc:
        plan, reason = {}, str(exc)
    if old.get("rejected") and old.get("rejected") == plan.get("candidate"):
        plan["rejected"] = old["rejected"]
    if plan.get("candidate") and not plan.get("rejected"):
        if old.get("revision") == plan["revision"] and old.get("candidate") != plan["candidate"]:
            reason = "The objective changed. Revise the assessment against the current requirements."
        else:
            reason = obstacle(manager, plan, heads)
    # A missing/superseded publication must never authorize the previous assessment.
    if not plan and not reason:
        with manager.store.transaction(read=True) as tx:
            assessed = tx.option("planning-assessed-" + manager.project, {})
        if old or (row["source"] in assessed.get("sources", []) and row["created"] <= assessed["at"]):
            reason = "No signed plan was found. Check the planning log and publish a current assessment."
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
        changed = old != plan
        if changed:
            tx.set_option(key, plan)
            tx.event(
                "plan.updated",
                manager.project,
                card=row["id"],
                priority=plan.get("priority"),
                count=len(plan.get("children", [])),
                status=plan.get("status"),
                url=plan.get("url"),
            )
        if reason:
            if row["reason"] != reason or row["phase"] != "tracking":
                cards.reconsider(tx, fresh, reason)
            return
        if plan.get("rejected"):
            return
        if not changed and fresh["phase"] != "tracking":
            return
        if not plan:
            return
        refs = {"task": row["source"], "plan": plan["url"]}
        if not plan.get("candidate"):
            if changed:
                cards.change(
                    tx,
                    fresh,
                    links=refs,
                    phase="tracking",
                    step=0,
                    reason="",
                    failures=0,
                    purpose="task",
                    acceptance=None,
                )
            return
        cards.change(
            tx,
            fresh,
            links=refs,
            step=1,
            phase="work",
            reason="",
            failures=0,
            purpose="task",
            acceptance=None,
        )
        tx.event("plan.verification", manager.project, card=fresh["id"], url=plan["url"])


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
