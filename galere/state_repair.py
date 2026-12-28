"""One reviewed local state change. Never execute caller SQL or rewrite the audit trail."""

import hashlib
import sqlite3

from . import activation, cards, forum, issue_dependencies, logs
from .safe_text import public
from .store import Error, encode

# Object keys and writable state. Identity, access grants, process ownership,
# historical evidence and executable configuration stay with their owning APIs.
OBJECTS = {
    "cards": (
        "id",
        "phase reason purpose failures priority title links generation dependencies require_closed",
    ),
    "projects": ("id", "paused sync_message last_sync"),
    "runs": ("id", "state message cancel"),
    "sessions": ("id", "thread"),
    "messages": ("id", "body"),
    "notices": ("id", "title url resolved"),
    "schedules": ("project job", "expression due"),
    "occurrences": ("project job at", "outcome reason"),
    "forum_topics": ("id", "title closed"),
    "forum_members": ("topic member", "seen"),
    "repairs": ("id", "status"),
}


def _digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def _read(tx, kind, key):
    if not isinstance(kind, str) or kind not in OBJECTS:
        raise Error("Choose an object from state.inspect")
    keys, fields = (part.split() for part in OBJECTS[kind])
    if (
        not isinstance(key, dict)
        or set(key) != set(keys)
        or any(type(v) not in (str, int, float) for v in key.values())
    ):
        raise Error("Supply the exact object key fields " + ", ".join(keys))
    if kind == "cards":
        key = {"id": tx.card_id(key["id"])}
    where = " AND ".join(name + "=?" for name in keys)
    args = [key[name] for name in keys]
    row = tx.one(f"SELECT * FROM {kind} WHERE {where}", *args)
    if not row:
        raise Error("Unknown repair object")
    card = row["id"] if kind == "cards" else row.get("card")
    project = row.get("project", "")
    if kind == "projects":
        project = row["id"]
    if kind in {"forum_members", "forum_topics"}:
        topic = row["topic"] if kind == "forum_members" else row["id"]
        membership = tx.one(
            """SELECT project,origin FROM forum_topics t JOIN forum_members m ON m.topic=t.id
                            WHERE t.id=? AND m.member='RepairService'""",
            topic,
        )
        if not membership or (membership["origin"] or "").startswith("state-repair-"):
            raise Error("Choose a participating topic outside the repair review")
        project = membership["project"]
    if kind == "messages":
        project = tx.card(card)["project"]
    if kind == "cards":
        row["dependencies"] = [
            d["prerequisite"]
            for d in tx.all("SELECT prerequisite FROM dependencies WHERE card=? ORDER BY prerequisite", card)
        ]
        row["dependencies"].extend(tx.option(issue_dependencies.key(card), {}))
        row["require_closed"] = tx.option("require-closed-" + card, [])
    # Include the expanded workflow, even when only the cursor lives on the card.
    state = {name: row[name] for name in fields}
    view = dict(
        kind=kind,
        key={k: row[k] for k in keys},
        project=project,
        card=card,
        card_name=row.get("name") if kind == "cards" else None,
        revision=_digest(row),
        state=state,
    )
    return row, view, where, args


def _validate(tx, row, view, changes):
    kind, state = view["kind"], view["state"]
    if not isinstance(changes, dict) or not changes or changes.keys() - state.keys():
        raise Error("Choose writable fields from state.inspect")
    for field, value in changes.items():
        old = state[field]
        if field in {"last_sync", "resolved", "closed", "due", "seen"}:
            valid = type(value) in (float, int) or (value is None and field not in {"due", "seen"})
        elif field in {"dependencies", "require_closed"}:
            valid = isinstance(value, list) and all(isinstance(v, str) for v in value)
        elif field in {"priority", "failures", "generation", "paused"}:
            valid = type(value) is int and -(2**63) <= value < 2**63
        elif field == "links":
            valid = bool(cards.links(value))
        else:
            valid = isinstance(value, str) or (value is None and field in {"thread", "url"})
        if not valid or value == old:
            raise Error("Supply a changed value of the correct type for " + field)
    if kind == "projects" and changes.get("paused", 0) not in (0, 1):
        raise Error("Use 0 or 1 for paused")
    if kind == "schedules" and "expression" in changes:
        from .config import schedule_preview

        schedule_preview(changes["expression"], tx.at)
    if kind == "runs" and not row["handled"] and changes != {"cancel": "terminate"}:
        raise Error("Only termination can be requested on a live run")
    if kind in {"cards", "sessions", "messages"} and view["card"]:
        card = tx.card(view["card"])
        if card["hold"] or tx.one("SELECT 1 FROM runs WHERE card=? AND handled=0", card["id"]):
            raise Error("Wait for the hold or active turn to end")
    if kind == "cards":
        updated = state | changes
        cards._fields(updated["title"], updated["priority"])
        if (
            updated["purpose"] not in {"task", "resend"}
            or min(updated["failures"], updated["generation"] - 1) < 0
        ):
            raise Error("Check the card purpose, failures and generation")
        if changes.get("phase") == "closed":
            item = cards.board(tx, row["project"])[row["id"]]
            if item["waiting"] or item["unfinished"]:
                raise Error("Resolve outstanding prerequisites before closing")
            for parent in updated["dependencies"]:
                if parent.startswith("https://"):
                    edge = item["issue_dependencies"].get(parent)
                    if edge and (edge["merge"] or parent not in updated["require_closed"]):
                        continue
                elif tx.card(parent, row["project"])["phase"] == "closed":
                    continue
                raise Error("Resolve outstanding prerequisites before closing")


def _review_text(tx, view, change):
    """Show current names in the Forum while keeping the reviewed IDs in the audit record."""
    if view["kind"] == "cards":
        change = {**change, "key": {"name": view["card_name"]}}
        for side in ("before", "after"):
            fields = change[side].copy()
            for field in ("dependencies", "require_closed"):
                if field in fields:
                    fields[field] = [
                        key if key.startswith("https://") else tx.card(key)["name"] for key in fields[field]
                    ]
            change[side] = fields
    return public(encode(change))


def _propose(tx, data):
    row, view, _, _ = _read(tx, data["kind"], data["key"])
    if data.get("revision") != view["revision"]:
        raise Error("State changed. Inspect again.")
    changes, reason = data.get("changes"), data.get("reason")
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 1000:
        raise Error("Explain the diagnosis, evidence and reason for this repair")
    # Freeze references before review so a later rename cannot redirect an approved change.
    if view["kind"] == "cards" and isinstance(changes, dict):
        changes = dict(changes)
        for field in ("dependencies", "require_closed"):
            if field in changes:
                changes[field] = cards.dependency_ids(tx, view["project"], changes[field], field)
    _validate(tx, row, view, changes)
    change = dict(
        kind=view["kind"],
        key=view["key"],
        revision=view["revision"],
        before={k: view["state"][k] for k in changes},
        after=changes,
        reason=reason,
        build=activation.LOADED_BUILD,
    )
    body = _review_text(tx, view, change)
    if len(body) > 7200 or logs.redact(body) != body:
        raise Error("Keep the repair small and free of private data")
    origin = "state-repair-" + _digest(change)
    existing = tx.one("SELECT id FROM forum_topics WHERE origin=? AND closed IS NULL", origin)
    if existing:
        return existing["id"]
    topic = forum.automatic(
        tx,
        origin,
        "Review local state change · " + view["kind"],
        "Review this exact change. This overrides normal workflow checks locally. "
        "It does not verify or change GitHub. To authorize it, reply exactly "
        "“@RepairService apply”. Close this topic to decline.\n\n" + body,
        forum.OPERATOR,
        author="RepairService",
        project=view["project"],
        card=view["card"],
    )
    tx.event("repair.requested", view["project"], card=view["card"], topic=topic, change=change)
    return topic


def _apply(tx, topic):
    proposal = tx.one(
        """SELECT * FROM events WHERE kind='repair.requested' AND actor='RepairService'
                         AND json_extract(details,'$.topic')=?""",
        topic,
    )
    if not proposal:
        raise Error("Choose a state repair topic")
    if tx.one(
        "SELECT 1 FROM events WHERE kind='repair.applied' AND json_extract(details,'$.topic')=?", topic
    ):
        return {"changed": False}
    post = tx.one(
        """SELECT p.* FROM forum_topics t JOIN forum_posts p ON p.seq=t.latest
                     WHERE t.id=? AND t.closed IS NULL""",
        topic,
    )
    if not post or post["author"] != forum.OPERATOR or post["body"] != "@RepairService apply":
        raise Error("Await explicit operator authorization on the repair topic")
    change = proposal["details"]["change"]
    kind, changes = change["kind"], change["after"]
    row, view, where, args = _read(tx, kind, change["key"])
    if view["revision"] != change["revision"] or change["build"] != activation.LOADED_BUILD:
        raise Error("State or build changed. Inspect again and request a new repair.")
    _validate(tx, row, view, changes)
    if kind == "cards":
        closing = changes.get("phase") == "closed"
        fields = dict(changes)
        if closing:
            del fields["phase"]
        if "dependencies" in fields or "require_closed" in fields:
            cards.dependencies(
                tx,
                row,
                fields.pop("dependencies", row["dependencies"]),
                require_closed=fields.pop("require_closed", row["require_closed"]),
            )
        if fields:
            cards.change(tx, row, **fields)
        if closing:
            cards.finish(tx, row)
    else:
        assignments = ",".join(name + "=?" for name in changes)
        tx.execute(f"UPDATE {kind} SET {assignments} WHERE {where}", *changes.values(), *args)
    tx.event(
        "repair.applied",
        view["project"],
        card=view["card"],
        topic=topic,
        authorization=post["seq"],
        change=change,
    )
    forum.resolved(tx, "state-repair-" + _digest(change), "Applied the authorized local state change.")
    return {"changed": True}


def execute(tx, action, data):
    try:
        if action == "state.inspect":
            if not data:
                return {k: dict(key=a.split(), fields=b.split()) for k, (a, b) in OBJECTS.items()}
            view = _read(tx, data["kind"], data["key"])[1]
            content = public(encode(view))
            if logs.redact(content) != content:
                raise Error("State contains private data")
            return view
        if action == "state.propose":
            return _propose(tx, data)
        if action == "state.apply" and set(data) == {"topic"} and isinstance(data["topic"], str):
            return _apply(tx, data["topic"])
        raise Error("Supply only the state repair topic ID")
    except (sqlite3.IntegrityError, OverflowError) as exc:
        raise Error("The requested change conflicts with stored state") from exc
