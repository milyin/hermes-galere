"""Card commands and transitions. Links and evidence are opaque to this module."""

from __future__ import annotations

import json
import re
from collections import defaultdict, deque

from .store import Error, encode

RUNNABLE = {"work", "delivery", "report_review", "report_apply"}
STACKABLE = {"approval", "delivery", "verify", "closed"}


def tracking(row):
    return bool((row["snapshot"] or {}).get("tracking"))


def reporting(row):
    """Keep the selected branch even while a turn is interrupted, blocked or held."""
    return bool((row["snapshot"] or {}).get("report_worker"))


def architect(cfg):
    return next((s["steps"][0] for s in cfg["pipelines"].values() if s.get("tracking")), None)


def snapshot(row, cfg):
    spec = cfg["pipelines"].get(row["pipeline"])
    if spec and row["source"] and not spec.get("tracking"):
        return {**spec, "report_to": architect(cfg)}
    return spec


def plan(tx, row):
    return tx.option("plan-" + row["id"], {}) if tracking(row) else {}


def priority_ties(rows):
    priorities = defaultdict(list)
    for row in rows:
        if not row["closed"] and not row["hold"] and row.get("plan", {}).get("priority"):
            priorities[row["plan"]["priority"]].append(row["source"])
    return [sorted(urls) for urls in priorities.values() if len(urls) > 1]


def planned_order(rows):
    """Rank even sources not yet admitted, so intake and dispatch use the same order."""
    memberships = defaultdict(list)
    for parent in rows:
        if parent["phase"] == "closed" or parent["hold"]:
            continue
        assessment = parent.get("plan", {})
        for i, url in enumerate(assessment.get("children", []), 1):
            memberships[url].append((-assessment["priority"], i, parent["id"]))
    return {url: sorted(entries) for url, entries in memberships.items()}


def _priorities(tx, rows):
    """A plan orders its members without making them prerequisites or blocking planning."""
    for row in rows.values():
        row.update(
            dependencies=[],
            require_closed=row.pop("settings") or [],
            waiting=[],
            effective=row["priority"],
            position=0,
            parents=[],
            run=None,
        )
        if tracking(row):
            row["plan"] = plan(tx, row)
            row["effective"] = row["plan"].get("priority", row["priority"])
    order = planned_order(rows.values())
    for member in rows.values():
        if not (entries := order.get(member["source"])):
            continue
        member["parents"] = [key for _, _, key in entries]
        if not tracking(member):
            rank, position, _ = entries[0]
            member.update(effective=-rank, position=position)


def links(raw):
    if (
        not isinstance(raw, dict)
        or not 1 <= len(raw) <= 64
        or not all(
            isinstance(k, str)
            and re.fullmatch(r"[\w .:/-]{1,100}", k)
            and isinstance(v, str)
            and 1 <= len(v) <= 2048
            and not any(ord(c) < 32 for c in v)
            for k, v in raw.items()
        )
    ):
        raise Error("Supply one or more named links")
    return raw


def _fields(title, priority):
    if not isinstance(title, str) or not title.strip() or len(title) > 250:
        raise Error("Supply a short card title")
    if type(priority) is not int or not -9999 <= priority <= 9999:
        raise Error("Choose an integer priority from -9999 to 9999")


def board(tx, project):
    """Compute effective priority from dependents to prerequisites in one DAG walk."""
    rows = {
        r["id"]: r
        for r in tx.all(
            """SELECT c.*, o.settings FROM cards c
            LEFT JOIN options o ON o.name='require-closed-' || c.id
            WHERE c.project=? AND c.deleted IS NULL ORDER BY c.created,c.id""",
            project,
        )
    }
    counts = defaultdict(int)
    _priorities(tx, rows)
    for edge in tx.all(
        """SELECT d.* FROM dependencies d JOIN cards c ON c.id=d.card
        WHERE c.project=? AND c.deleted IS NULL ORDER BY d.card,d.prerequisite""",
        project,
    ):
        child, parent = rows[edge["card"]], rows[edge["prerequisite"]]
        child["dependencies"].append(parent["id"])
        counts[parent["id"]] += 1
        can_stack = child["phase"] in {"work", "approval"} and parent["id"] not in child["require_closed"]
        allowed = STACKABLE if can_stack else {"closed"}
        if parent["phase"] not in allowed or parent["hold"]:
            child["waiting"].append(parent["id"])
    queue = deque(i for i in rows if not counts[i])
    visited = 0
    while queue:
        child = rows[queue.popleft()]
        visited += 1
        for parent_id in child["dependencies"]:
            parent = rows[parent_id]
            if child["phase"] != "closed" and not child["hold"]:
                if (child["effective"], -child["position"]) > (parent["effective"], -parent["position"]):
                    parent.update(effective=child["effective"], position=child["position"])
            counts[parent_id] -= 1
            if counts[parent_id] == 0:
                queue.append(parent_id)
    if visited != len(rows):
        raise Error("A dependency would create a cycle")
    for run in tx.all("SELECT id,card FROM runs WHERE project=? AND handled=0", project):
        if run["card"] in rows:
            rows[run["card"]]["run"] = run["id"]
    for row in rows.values():
        row["closed"] = row["phase"] == "closed"
        row["blocked"] = row["phase"] == "blocked" or bool(row["waiting"])
        row["eligible"] = bool(row["phase"] in RUNNABLE and not (row["run"] or row["hold"] or row["waiting"]))
        row["state"] = (
            row["hold"]
            or ("running" if row["run"] else "")
            or ("waiting" if row["waiting"] and row["phase"] in RUNNABLE else "")
            or row["phase"]
        )
    return rows


def _closure_requirements(tx, card, required):
    key = "require-closed-" + card
    if required:
        tx.set_option(key, sorted(set(required)))
    else:
        tx.execute("DELETE FROM options WHERE name=?", key)


def dependencies(tx, row, targets, *, require_closed=...):
    if not isinstance(targets, list) or not all(isinstance(v, str) for v in targets):
        raise Error("Dependencies must be an array of card IDs")
    for target in targets:
        tx.card(target, row["project"])
    if require_closed is ...:
        # Older callers may reconcile the same set repeatedly. Keep an existing
        # requirement until explicitly cleared or the edge itself is removed.
        require_closed = set(tx.option("require-closed-" + row["id"], ())).intersection(targets)
    elif not isinstance(require_closed, list) or any(v not in targets for v in require_closed):
        raise Error("require_closed must be an array of selected prerequisite card IDs")
    _closure_requirements(tx, row["id"], require_closed)
    tx.execute("DELETE FROM dependencies WHERE card=?", row["id"])
    for target in dict.fromkeys(targets):
        tx.execute("INSERT INTO dependencies VALUES(?,?)", row["id"], target)
    board(tx, row["project"])  # reject the entire transaction on a cycle


def create(tx, ident, project, data, *, source=None):
    cfg = tx.project(project)["config"]
    if source:
        existing = tx.one("SELECT id FROM cards WHERE project=? AND source=?", project, source)
        if existing:
            return existing["id"]
    title = data.get("title", "")
    priority = data.get("priority", 0)
    _fields(title, priority)
    refs = links(data.get("links"))
    pipeline = data.get("pipeline") or cfg["default_pipeline"]
    if pipeline not in cfg["pipelines"]:
        raise Error("Unknown pipeline")
    spec = cfg["pipelines"][pipeline]
    if spec.get("tracking") and not source:
        raise Error("A tracking pipeline needs an external source.")
    card = ident()
    tx.execute(
        """INSERT INTO cards(id,project,title,source,links,priority,pipeline,phase,snapshot,created,changed)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        card,
        project,
        title,
        source,
        encode(refs),
        priority,
        pipeline,
        "tracking" if spec.get("tracking") else "work",
        encode(spec) if spec.get("tracking") else None,
        tx.at,
        tx.at,
    )
    if "dependencies" in data or "require_closed" in data:
        dependencies(
            tx, tx.card(card), data.get("dependencies", []), require_closed=data.get("require_closed", [])
        )
    tx.event("card.created", project, card=card, pipeline=pipeline, priority=priority)
    return card


def change(tx, row, **fields):
    for key in fields:
        if key not in {
            "priority",
            "step",
            "phase",
            "hold",
            "links",
            "title",
            "source",
            "snapshot",
            "acceptance",
            "purpose",
            "reason",
            "failures",
            "generation",
            "pipeline",
            "deleted",
        }:
            raise RuntimeError("Unknown card field")
    clause = ",".join(key + "=?" for key in fields)
    values = [encode(v) if isinstance(v, dict) else v for v in fields.values()]
    tx.execute("UPDATE cards SET " + clause + ",changed=? WHERE id=?", *values, tx.at, row["id"])
    row.update(fields)
    if "phase" in fields and row["phase"] not in {"approval", "report_decision"}:
        tx.clear("approval-" + row["id"])
    if "phase" in fields and row["phase"] not in {"invalid", "stalled"}:
        tx.clear("incident-" + row["id"])
    if row["phase"] != "blocked":
        tx.clear("question-" + row["id"])


def cleanup(tx, row):
    key = row["id"]
    tx.execute("INSERT OR REPLACE INTO cleanup VALUES(?,?,?,?)", key, "cards/" + key, row["project"], key)


def finish(tx, row):
    change(tx, row, phase="closed")
    tx.execute("UPDATE notices SET resolved=? WHERE card=? AND resolved IS NULL", tx.at, row["id"])
    cleanup(tx, row)


def _reset(tx, row, snapshot):
    tx.execute("DELETE FROM sessions WHERE card=?", row["id"])
    tx.execute("DELETE FROM messages WHERE card=?", row["id"])
    cleanup(tx, row)
    tx.execute("DELETE FROM options WHERE name=?", "plan-" + row["id"])
    tx.execute("DELETE FROM options WHERE name=?", "proposal-" + row["id"])
    is_plan = (snapshot or {}).get("tracking")
    if is_plan and not row["source"]:
        raise Error("A tracking pipeline needs an external source.")
    change(
        tx,
        row,
        phase="tracking" if is_plan else "work",
        links={"task": row["source"]} if is_plan or tracking(row) or reporting(row) else row["links"],
        step=0,
        generation=row["generation"] + 1,
        hold="",
        reason="",
        failures=0,
        purpose="task",
        acceptance=None,
        snapshot=snapshot,
    )


def worker_for(row, snapshot):
    if reporting(row):
        return snapshot["report_worker"]
    if row["step"] >= len(snapshot["steps"]):
        return snapshot["delivery"]
    return snapshot["steps"][row["step"]]


def discuss(tx, row, *, refs=None, feedback=None, reason=""):
    """Branch from a completed investigation, or return to its existing discussion."""
    spec = row["snapshot"]
    worker = (
        spec.get("report_worker") or spec.get("report_to") or architect(tx.project(row["project"])["config"])
    )
    links = dict(refs if refs is not None else row["links"])
    links.pop("approval", None)
    links.pop("question", None)
    if feedback:
        links["feedback"] = feedback
    change(
        tx,
        row,
        phase="report_review",
        snapshot={**spec, "report_worker": worker or "Architect"},
        links=links,
        purpose="task",
        acceptance=None,
        failures=0,
        reason=reason,
    )
    tx.execute("DELETE FROM options WHERE name=?", "proposal-" + row["id"])
    tx.event(
        "report.review",
        row["project"],
        card=row["id"],
        worker=worker,
        report=links["report"],
        feedback=feedback,
        reason=reason,
    )


def track(tx, row, pipeline):
    """Explicitly adopt a former task as a plan. Preserve its identity, archive and history."""
    spec = tx.project(row["project"])["config"]["pipelines"][pipeline]
    if not spec.get("tracking") or not row["source"] or tracking(row):
        raise Error("Choose an existing task and a tracking pipeline.")
    if (
        row["hold"]
        or row["phase"] == "closed"
        or row["acceptance"]
        or tx.one("SELECT id FROM runs WHERE card=? AND handled=0", row["id"])
    ):
        raise Error("Only an idle, open task without operator agreement can become a plan.")
    tx.event(
        "card.tracking",
        row["project"],
        card=row["id"],
        previous=row["pipeline"],
        report=row["links"].get("report"),
    )
    change(
        tx,
        row,
        snapshot=spec,
        pipeline=pipeline,
        generation=row["generation"] + 1,
        phase="tracking",
        step=0,
        reason="",
        failures=0,
        purpose="task",
        links={"task": row["source"]},
    )
    cleanup(tx, row)
    return row["id"]


def reconsider(tx, row, reason):
    """A failed assessment must not re-enter verification with the same evidence."""
    current = plan(tx, row)
    if current.get("candidate"):
        current["rejected"] = current["candidate"]
        tx.set_option("plan-" + row["id"], current)
    change(tx, row, step=0, phase="tracking", reason=reason, purpose="task", failures=0, acceptance=None)
    tx.event("plan.reconsider", row["project"], card=row["id"], reason=reason)


def command(tx, project, card, action, data=None):
    """One path for operator and Staff actions. Caller enforces actor capabilities."""
    data = data or {}
    row = tx.card(card, project)
    cfg = tx.project(project)["config"]
    active = tx.one("SELECT * FROM runs WHERE card=? AND handled=0", card)
    if active and action in {"park", "restart", "delete", "terminate"}:
        tx.execute("UPDATE runs SET cancel=? WHERE id=?", action, active["id"])
    elif active and action not in {"take", "edit", "dependencies", "question"}:
        raise Error("Wait for the current turn to finish first")
    if row["hold"] and action not in {
        "edit",
        "dependencies",
        "restart",
        "delete",
        "park",
        "unpark",
        "release",
        "terminate",
    }:
        raise Error("The operator controls this card")
    if action == "edit":
        title = data.get("title", row["title"])
        priority = data.get("priority", row["priority"])
        _fields(title, priority)
        pipeline = data.get("pipeline", row["pipeline"])
        if pipeline != row["pipeline"] and pipeline not in cfg["pipelines"]:
            raise Error("Unknown pipeline")
        refs = links(data.get("links", row["links"]))
        if row["source"] and refs.get("task") != row["source"]:
            raise Error("Keep the original task link")
        if refs != row["links"] and reporting(row):
            raise Error("Keep the report and its discussion links. Restart to begin a new investigation.")
        if refs != row["links"] and (active or row["acceptance"]):
            raise Error("Cannot replace links during a turn or after acceptance")
        change(tx, row, title=title, priority=priority, pipeline=pipeline, links=refs)
        if "dependencies" in data or "require_closed" in data:
            targets = data.get("dependencies")
            if "dependencies" not in data:
                targets = [
                    e["prerequisite"]
                    for e in tx.all("SELECT prerequisite FROM dependencies WHERE card=?", card)
                ]
            dependencies(tx, row, targets, require_closed=data.get("require_closed", ...))
    elif action == "dependencies":
        dependencies(tx, row, data.get("dependencies"), require_closed=data.get("require_closed", ...))
    elif action == "take":
        if row["phase"] == "closed" or not tx.one(
            "SELECT id FROM sessions WHERE card=? AND generation=?", card, row["generation"]
        ):
            raise Error("Choose a card with an open session")
        change(tx, row, hold="controlled")
    elif action == "release":
        if row["hold"] != "controlled":
            raise Error("The operator does not control this card")
        if tx.one("SELECT id FROM messages WHERE card=?", card):
            raise Error("Wait for the queued conversation to finish")
        change(tx, row, hold="")
    elif action == "park":
        if row["phase"] == "closed":
            raise Error("A closed card already released its workspace")
        tx.execute("DELETE FROM messages WHERE card=?", card)
        change(tx, row, hold="parked")
        cleanup(tx, row)
    elif action == "unpark":
        if row["hold"] != "parked":
            raise Error("This card is not parked")
        change(tx, row, hold="")
    elif action == "restart":
        if row["pipeline"] not in cfg["pipelines"]:
            raise Error("Select an existing pipeline before restarting")
        _reset(tx, row, snapshot(row, cfg))
        tx.execute("UPDATE notices SET resolved=? WHERE card=? AND resolved IS NULL", tx.at, card)
    elif action == "delete":
        _reset(tx, row, None)
        _closure_requirements(tx, card, ())
        for edge in tx.all("SELECT card FROM dependencies WHERE prerequisite=?", card):
            required = tx.option("require-closed-" + edge["card"], [])
            if card in required:
                _closure_requirements(tx, edge["card"], set(required) - {card})
        tx.execute("DELETE FROM dependencies WHERE card=? OR prerequisite=?", card, card)
        tx.execute("DELETE FROM notices WHERE card=?", card)
        change(tx, row, deleted=tx.at, source=None, title="Deleted card", links={})
    elif action == "terminate":
        if not active:
            raise Error("This card has no active Worker")
    elif action == "retry":
        if row["phase"] not in {"blocked", "stalled", "invalid"}:
            raise Error("This step is not waiting for a retry")
        stage = "delivery" if row["acceptance"] else "work"
        if reporting(row):
            stage = "report_apply" if row["acceptance"] else "report_review"
        change(tx, row, phase=stage, failures=0, reason="")
    elif action in {"route", "repair"}:
        if reporting(row):
            if action != "repair" or row["phase"] not in {"invalid", "stalled"}:
                raise Error("Discuss the plan on the original task. The Architect handles revisions.")
            worker = architect(cfg)
            if not worker:
                raise Error("Configure an Architect for project planning first.")
            change(
                tx,
                row,
                snapshot={**row["snapshot"], "report_worker": worker},
                phase="report_apply" if row["acceptance"] else "report_review",
                failures=0,
                reason="",
            )
            tx.event("card.repair", project, card=card, worker=worker, phase=row["phase"])
            return card
        if action == "repair":
            if row["phase"] not in {"invalid", "stalled"}:
                raise Error("Only interrupted pipelines can be repaired")
            name = data.get("pipeline", row["pipeline"])
            if name not in cfg["pipelines"]:
                raise Error("Select a valid replacement pipeline")
            change(tx, row, pipeline=name, snapshot=snapshot({**row, "pipeline": name}, cfg))
        sequence = row["snapshot"] or cfg["pipelines"].get(row["pipeline"])
        if not sequence:
            raise Error("Select an existing pipeline")
        if tracking(row):
            reconsider(tx, row, "Requested a new assessment")
            return card
        worker = data.get("worker") or sequence["steps"][0]
        if worker not in sequence["steps"]:
            raise Error("Choose a step in this card's pipeline")
        change(
            tx,
            row,
            step=sequence["steps"].index(worker),
            phase="work",
            reason="",
            acceptance=None,
            failures=0,
            purpose="task",
        )
    elif action == "accept":
        if row["phase"] == "report_decision" and reporting(row) and data.get("evidence", {}).get("proposal"):
            proof = data["evidence"]
            change(
                tx,
                row,
                acceptance=proof,
                phase="report_apply",
                links={**row["links"], "approval": proof["comment"]},
            )
        elif row["phase"] != "approval" or not data.get("evidence"):
            raise Error("This card needs completed review and operator agreement")
        else:
            change(
                tx, row, acceptance=data["evidence"], phase="delivery" if data.get("delivery") else "verify"
            )
    elif action == "close":
        if row["phase"] != "verify" or not row["acceptance"] or board(tx, project)[card]["waiting"]:
            raise Error("Verify agreement, delivery and prerequisites first")
        finish(tx, row)
    elif action == "question":
        title = data.get("title")
        if not isinstance(title, str) or not title.strip():
            raise Error("Supply the question for the operator")
        tx.notice(
            "question-" + card,
            "question",
            title[:500],
            project=project,
            card=card,
            url=data.get("url") or next(iter(row["links"].values())),
        )
    else:
        raise Error("Unknown card command")
    tx.event(
        "card." + action,
        project,
        card=card,
        phase=row["phase"],
        step=row["step"],
        hold=row["hold"],
        generation=row["generation"],
    )
    return card


def decode(raw, run):
    try:
        if not isinstance(raw, (str, bytes)) or len(raw) > 64000:
            raise Error("Missing or oversized response")
        result = json.loads(raw)
    except (ValueError, RecursionError):
        raise Error("Invalid JSON response") from None
    if not isinstance(result, dict) or result.get("request") != run["request"]:
        raise Error("Result does not identify this request")
    allowed = {"blocked", "changes_requested", "approved" if run["config"]["role"] == "Reviewer" else "ready"}
    stage = run["config"].get("report_stage")
    if not run["card"] or stage:
        allowed = {"ready", "blocked"}
        if stage == "apply":
            allowed.add("changes_requested")
    if not isinstance(result.get("status"), str) or result["status"] not in allowed:
        raise Error("Unexpected verdict")
    if "links" in result:
        if not run["card"] and result["links"] == {}:
            result.pop("links")
        else:
            links(result["links"])
        task = run["context"]["links"].get("task")
        if task and result["links"].get("task") != task:
            raise Error("Missing original task")
    if stage:
        before = run["context"]["links"]
        refs = result.get("links", before)
        if any(
            refs.get(k) != before[k]
            for k in ("task", "report", "proposal", "approval")
            if k in before and not (k == "proposal" and stage == "review")
        ):
            raise Error("Keep the original report and decision links")
        if result["status"] == "ready":
            if stage == "review" and (not refs.get("proposal") or refs["proposal"] == before.get("proposal")):
                raise Error("Provide a new proposal comment for the operator")
            if stage == "apply" and not refs.get("plan"):
                raise Error("Include the updated plan comment link")
    if run["context"].get("verification") and result["status"] in {"ready", "changes_requested"}:
        refs = result.get("links", {})
        if (
            refs.get("plan") != run["context"]["links"].get("plan")
            or not refs.get("report")
            or refs["report"] == refs["plan"]
        ):
            raise Error("Include the plan and an independent QA report link")
    for key in ("reason", "memory"):
        if key in result and (not isinstance(result[key], str) or len(result[key]) > 4096):
            raise Error("Invalid " + key)
    if result["status"] == "blocked" and not result.get("reason", "").strip():
        raise Error("Blocked result needs a reason")
    return result


def ask_approval(tx, row):
    refs = row["links"]
    target = refs.get("delivery") or refs.get("report") or refs.get("task") or next(iter(refs.values()))
    title = row["title"]
    if reporting(row):
        target = refs["proposal"]
        title = "Decide on the Architect’s proposal for " + title
    tx.notice(
        "approval-" + row["id"],
        "proposal" if reporting(row) else "approval",
        title,
        project=row["project"],
        card=row["id"],
        url=target,
    )


def transition(tx, row, run, result, *, investigation=False, proof=None):
    status = result["status"]
    refs = result.get("links", row["links"])
    common = dict(links=refs, failures=0, purpose="task", reason=result.get("reason", ""))
    if status == "blocked":
        if reporting(row):
            common["links"] = {
                **row["links"],
                **({"question": refs["question"]} if refs.get("question") else {}),
            }
        change(tx, row, phase="blocked", **common)
        if refs.get("question"):
            tx.notice(
                "question-" + row["id"],
                "question",
                result["reason"][:500],
                project=row["project"],
                card=row["id"],
                url=refs["question"],
            )
    elif investigation:
        discuss(tx, row, refs=refs)
    elif row["phase"] == "report_review":
        updated = {**row["links"], "proposal": refs["proposal"]}
        updated.pop("question", None)
        change(tx, row, phase="report_decision", **{**common, "links": updated})
        tx.set_option("proposal-" + row["id"], proof)
        tx.event("report.proposed", row["project"], card=row["id"], url=updated["proposal"])
        ask_approval(tx, row)
    elif row["phase"] == "report_apply" and status == "changes_requested":
        discuss(tx, row, reason=result.get("reason") or "The Architect needs a new plan decision.")
    elif row["phase"] == "report_apply":
        updated = {**row["links"], **proof["plans"]}
        updated.pop("question", None)
        change(tx, row, **{**common, "links": updated})
        finish(tx, row)
        tx.event(
            "card.close",
            row["project"],
            card=row["id"],
            phase="closed",
            generation=row["generation"],
            worker=run["worker"],
            plans=proof["plans"],
        )
    elif status == "changes_requested":
        if tracking(row):
            change(tx, row, links=refs)
            reconsider(tx, row, result.get("reason") or "QA found gaps in the integrated result")
            return
        sequence = row["snapshot"]["steps"]
        step = next(
            (i for i in range(len(sequence)) if run["context"]["roles"].get(sequence[i]) == "Developer"), 0
        )
        change(tx, row, phase="work", step=step, acceptance=None, **common)
    elif row["phase"] == "delivery":
        change(tx, row, phase="verify", **common)
    else:
        step = row["step"] + 1
        if step >= len(row["snapshot"]["steps"]):
            change(tx, row, phase="approval", step=step, **common)
            ask_approval(tx, row)
        else:
            change(tx, row, phase="work", step=step, **common)
