"""Card commands and transitions. Links and evidence are opaque to this module."""

from __future__ import annotations

import json
import re
from collections import defaultdict, deque

from .store import Error, encode

RUNNABLE = {"work", "delivery"}
STACKABLE = {"approval", "delivery", "verify", "closed"}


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
            "SELECT * FROM cards WHERE project=? AND deleted IS NULL ORDER BY created,id", project
        )
    }
    counts = defaultdict(int)
    for row in rows.values():
        row.update(dependencies=[], waiting=[], effective=row["priority"], run=None)
    for edge in tx.all(
        """SELECT d.* FROM dependencies d JOIN cards c ON c.id=d.card
        WHERE c.project=? AND c.deleted IS NULL ORDER BY d.card,d.prerequisite""",
        project,
    ):
        child, parent = rows[edge["card"]], rows[edge["prerequisite"]]
        child["dependencies"].append(parent["id"])
        counts[parent["id"]] += 1
        allowed = STACKABLE if child["phase"] in {"work", "approval"} else {"closed"}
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
                parent["effective"] = max(parent["effective"], child["effective"])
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


def dependencies(tx, row, targets):
    if not isinstance(targets, list) or not all(isinstance(v, str) for v in targets):
        raise Error("Dependencies must be an array of card IDs")
    for target in targets:
        tx.card(target, row["project"])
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
    card = ident()
    tx.execute(
        """INSERT INTO cards(id,project,title,source,links,priority,pipeline,phase,created,changed)
                  VALUES(?,?,?,?,?,?,?,'work',?,?)""",
        card,
        project,
        title,
        source,
        encode(refs),
        priority,
        pipeline,
        tx.at,
        tx.at,
    )
    if data.get("dependencies"):
        dependencies(tx, tx.card(card), data["dependencies"])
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
    if "phase" in fields and row["phase"] != "approval":
        tx.clear("approval-" + row["id"])
    if "phase" in fields and row["phase"] not in {"invalid", "stalled"}:
        tx.clear("incident-" + row["id"])
    if row["phase"] != "blocked":
        tx.clear("question-" + row["id"])


def cleanup(tx, row):
    key = row["id"]
    tx.execute("INSERT OR REPLACE INTO cleanup VALUES(?,?,?,?)", key, "cards/" + key, row["project"], key)


def _reset(tx, row, snapshot):
    tx.execute("DELETE FROM sessions WHERE card=?", row["id"])
    tx.execute("DELETE FROM messages WHERE card=?", row["id"])
    cleanup(tx, row)
    change(
        tx,
        row,
        phase="work",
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
    if row["step"] >= len(snapshot["steps"]):
        return snapshot["delivery"]
    return snapshot["steps"][row["step"]]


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
        if refs != row["links"] and (active or row["acceptance"]):
            raise Error("Cannot replace links during a turn or after acceptance")
        change(tx, row, title=title, priority=priority, pipeline=pipeline, links=refs)
        if "dependencies" in data:
            dependencies(tx, row, data["dependencies"])
    elif action == "dependencies":
        dependencies(tx, row, data.get("dependencies"))
    elif action == "take":
        if row["phase"] == "closed" or not tx.one("SELECT id FROM sessions WHERE card=?", card):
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
        _reset(tx, row, cfg["pipelines"][row["pipeline"]])
        tx.execute("UPDATE notices SET resolved=? WHERE card=? AND resolved IS NULL", tx.at, card)
    elif action == "delete":
        _reset(tx, row, None)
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
        change(tx, row, phase=stage, failures=0, reason="")
    elif action in {"route", "repair"}:
        if action == "repair":
            if row["phase"] not in {"invalid", "stalled"}:
                raise Error("Only interrupted pipelines can be repaired")
            name = data.get("pipeline", row["pipeline"])
            if name not in cfg["pipelines"]:
                raise Error("Select a valid replacement pipeline")
            change(tx, row, pipeline=name, snapshot=cfg["pipelines"][name])
        sequence = row["snapshot"] or cfg["pipelines"].get(row["pipeline"])
        if not sequence:
            raise Error("Select an existing pipeline")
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
        if row["phase"] != "approval" or not data.get("evidence"):
            raise Error("This card needs completed review and operator agreement")
        change(tx, row, acceptance=data["evidence"], phase="delivery" if data.get("delivery") else "verify")
    elif action == "close":
        if row["phase"] != "verify" or not row["acceptance"] or board(tx, project)[card]["waiting"]:
            raise Error("Verify agreement, delivery and prerequisites first")
        change(tx, row, phase="closed")
        tx.execute("UPDATE notices SET resolved=? WHERE card=? AND resolved IS NULL", tx.at, card)
        cleanup(tx, row)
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
    if not run["card"]:
        allowed = {"ready", "blocked"}
    if not isinstance(result.get("status"), str) or result["status"] not in allowed:
        raise Error("Unexpected verdict")
    if "links" in result:
        refs = links(result["links"])
        task = run["context"]["links"].get("task")
        if task and refs.get("task") != task:
            raise Error("Missing original task")
    for key in ("reason", "memory"):
        if key in result and (not isinstance(result[key], str) or len(result[key]) > 4096):
            raise Error("Invalid " + key)
    if result["status"] == "blocked" and not result.get("reason", "").strip():
        raise Error("Blocked result needs a reason")
    return result


def ask_approval(tx, row):
    refs = row["links"]
    target = refs.get("delivery") or refs.get("report") or refs.get("task") or next(iter(refs.values()))
    tx.notice(
        "approval-" + row["id"], "approval", row["title"], project=row["project"], card=row["id"], url=target
    )


def transition(tx, row, run, result):
    status = result["status"]
    refs = result.get("links", row["links"])
    common = dict(links=refs, failures=0, purpose="task", reason=result.get("reason", ""))
    if status == "blocked":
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
    elif status == "changes_requested":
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
