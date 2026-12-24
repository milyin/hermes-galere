"""Read models for the WebApp, Staff and scenario assertions."""

from __future__ import annotations

from collections import defaultdict

from . import VERSION, cards, diagnostics, forum, host, pipelines, terminal
from .config import legacy_prompts, settings
from .scheduler import slots
from .store import Error

RUN_FIELDS = """id,request,project,card,generation,job,due,worker,kind,purpose,session,turn,state,
    start,finish,result,message,metrics,config,cancel,handled,heartbeat,
    EXISTS(SELECT 1 FROM completions WHERE completions.request=runs.request) AS awaiting_collection"""


def run_view(row):
    row["config"] = {k: v for k, v in row["config"].items() if k not in {"prompt", "cron_prompt"}}
    return row


def activity(tx, project="", card=None, limit=120, before=None):
    rows = tx.all(
        """SELECT e.*, json_extract(o.settings,'$.id') log_id,
                  json_extract(o.settings,'$.action') log_action
        FROM events e LEFT JOIN options o ON o.name=json_extract(e.details,'$._log')
        WHERE (?='' OR project=? OR project='')
        AND (? IS NULL OR card=?) AND (? IS NULL OR seq<?) ORDER BY seq DESC LIMIT ?""",
        project,
        project,
        card,
        card,
        before,
        before,
        max(1, min(int(limit), 500)),
    )
    for row in rows:
        row["details"].pop("_log", None)
    return rows


def summary(tx, project="", staff=None, *, compact=False):
    rows = tx.all("""SELECT id,config,revision,paused,created,last_sync,sync_message
        FROM projects WHERE removed IS NULL ORDER BY created,id""")
    upgrades, choices = [], []
    for row in rows:
        if row["config"].get("version") == 3 and tx.option("yaml-" + row["id"]):
            choices.append(row)
            continue
        note = tx.one("SELECT title FROM notices WHERE id=? AND resolved IS NULL", "migration-" + row["id"])
        upgrades.append(
            {
                "id": row["id"],
                "name": row["config"].get("name", row["id"]),
                "problem": note["title"] if note else "Configuration upgrade in progress.",
            }
        )
    selected = project or (choices[0]["id"] if choices else "")
    if project:
        tx.project(project)
    for p in choices:
        p["used"] = slots(tx, p["id"])
    projects = [
        dict(
            id=p["id"],
            name=p["config"]["name"],
            revision=p["revision"],
            slots=p["config"]["slots"],
            backup=bool(p["config"].get("backup")),
            used=p["used"],
            paused=bool(p["paused"]),
        )
        for p in choices
    ]
    current = next((p for p in choices if p["id"] == selected), None)
    if current and "base_prompts" not in current["config"]:
        current["config"]["base_prompts"] = legacy_prompts()
    rows = list(cards.board(tx, selected).values()) if current else []
    shared = {}
    if compact:
        # Keep the regular API self-contained. In the polling response, send
        # each set of prepared instructions once, even for long-lived boards.
        for row in rows:
            snap = row["snapshot"]
            if snap and "prepared" in snap:
                row["snapshot"] = tx.position(snap)
                shared[snap["revision"]] = tx.workflows[selected, snap["revision"]]
    return {
        "version": VERSION,
        "catalog": pipelines.catalog(),
        "now": tx.at,
        "staff": staff,
        "prerequisites": host.prerequisites(),
        "settings": settings(tx),
        "cron": tx.option("cron", {}),
        "pulse": tx.option("pulse"),
        "background": diagnostics.active(tx),
        "projects": projects,
        "upgrades": upgrades,
        "project": current,
        "profiles": tx.all("SELECT * FROM profiles ORDER BY role"),
        "cards": rows,
        **({"workflows": shared} if compact else {}),
        "forum": forum.summary(tx),
        "notices": tx.all("""SELECT * FROM notices WHERE resolved IS NULL AND (kind!='proposal' OR
                            EXISTS(SELECT 1 FROM cards WHERE id=notices.card AND hold=''))
                            ORDER BY created DESC"""),
        "active": [
            run_view(r) for r in tx.all(f"SELECT {RUN_FIELDS} FROM runs WHERE handled=0 ORDER BY start")
        ],
        "schedules": tx.all("SELECT * FROM schedules WHERE project=? OR project='' ORDER BY due", selected),
        "occurrences": tx.all(
            """SELECT * FROM occurrences WHERE project=? OR project=''
                                 ORDER BY at DESC LIMIT 50""",
            selected,
        ),
        "events": activity(tx, selected, limit=60),
        "sample": tx.one("SELECT * FROM samples ORDER BY at DESC LIMIT 1"),
        "repairs": tx.all("SELECT * FROM repairs ORDER BY created DESC LIMIT 50"),
    }


def detail(tx, card):
    row = tx.card(card)
    sessions = tx.all(
        "SELECT * FROM sessions WHERE card=? AND generation=? ORDER BY created DESC",
        card,
        row["generation"],
    )
    sessions = [s for s in sessions if terminal.current_session(row, s)]
    connected = terminal.attached(tx, row)
    if not connected and row["phase"] != "closed" and row["hold"] != "parked":
        for session in sessions:
            if command := terminal.resume_command(session):
                session["command"] = command
    return {
        "card": cards.board(tx, row["project"])[card],
        "cleanup_pending": bool(tx.one("SELECT 1 FROM cleanup WHERE card=?", card)),
        "topics": forum.listing(tx, {"card": card, "status": "all", "limit": 5}),
        "events": activity(tx, row["project"], card, limit=500),
        # Recovery locations must outlive the recent activity window.
        "saved_workspaces": tx.all(
            """SELECT seq, json_extract(details,'$.message') AS message FROM events
               WHERE card=? AND kind='workspace.saved' ORDER BY seq DESC""",
            card,
        ),
        "sessions": sessions,
        "terminal": connected,
        "runs": [
            run_view(r)
            for r in tx.all(f"SELECT {RUN_FIELDS} FROM runs WHERE card=? ORDER BY start DESC", card)
        ],
        "queued": tx.all("SELECT id,session,at FROM messages WHERE card=?", card),
    }


def health(tx):
    return {
        "now": tx.at,
        "pulse": tx.option("pulse"),
        "sample": tx.one("SELECT * FROM samples ORDER BY at DESC LIMIT 1"),
        "problems": tx.all("""SELECT id,project,title,phase,reason,step,pipeline,snapshot,hold
                   FROM cards WHERE deleted IS NULL AND phase IN ('blocked','invalid','stalled') LIMIT 100"""),
        "incidents": tx.all("""SELECT * FROM events WHERE kind IN
                ('health.escalated','pipeline.invalid','schedule.skipped','run.failed','sync.failed','workspace.cleanup_failed')
                ORDER BY seq DESC LIMIT 40"""),
        "failures": tx.all("""SELECT id,project,worker,job,card,purpose,message,finish
                   FROM runs WHERE state='failed' ORDER BY finish DESC LIMIT 25"""),
        "runs": tx.all("""SELECT id,worker,project,card,job,start,state,heartbeat,cancel
                    FROM runs WHERE handled=0 ORDER BY start"""),
    }


def validation_failures(tx, project, start, end):
    """Include later corrections in the same attempt group, even after the time window."""
    events = tx.all(
        """SELECT e.at,e.project,e.run,e.card,e.details,r.state,r.result,r.generation,
                 json_extract(r.config,'$.attempt_group') AS attempt_group
             FROM events e JOIN runs r ON r.id=e.run
             WHERE e.kind='result.invalid' AND (?='' OR e.project=?) AND e.at BETWEEN ? AND ?
             ORDER BY e.seq DESC""",
        project,
        project,
        start,
        end,
    )
    latest = {}
    failures = []
    for event in events:
        group = event.pop("attempt_group")
        if group and event["card"]:
            if group not in latest:
                latest[group] = tx.one(
                    """SELECT state,result FROM runs WHERE card=? AND generation=?
                       AND json_extract(config,'$.attempt_group')=? ORDER BY rowid DESC LIMIT 1""",
                    event["card"],
                    event["generation"],
                    group,
                )
            event.update(latest[group])
        details = event.pop("details")
        details.pop("_log", None)
        failures.append({**event, **details, "outcome": event["result"] or event["state"]})
    return failures


def stats(tx, project="", start=None, end=None):
    start = tx.at - 86400 if start is None else float(start)
    end = tx.at if end is None else float(end)
    if not start < end:
        raise Error("Choose a valid time range")
    runs = tx.all(
        f"""SELECT {RUN_FIELDS} FROM runs WHERE (?='' OR project=?) AND start<=?
            AND (finish IS NULL OR finish>=?) ORDER BY start,rowid""",
        project,
        project,
        end,
        start,
    )
    timeline = []
    usage = defaultdict(
        lambda: {"runs": 0, "seconds": 0, "tokens": 0, "cost": None, "retries": 0, "changes": 0}
    )
    totals = defaultdict(float)
    for r in runs:
        r = run_view(r)
        if r["metrics"].get("worker_finished") is not None:
            r["finish"] = r["metrics"]["worker_finished"]
            if r["finish"] < start:
                continue
        elapsed = max(0, min(end, r["finish"] if r["finish"] is not None else tx.at) - max(r["start"], start))
        if r["card"]:
            totals[r["card"]] += elapsed
        if r["state"] == "reserved":
            continue
        timeline.append({**r, "kind": "run", "agent_type": r["kind"], "run": r["id"], "at": r["start"]})
        group = usage[(r["project"], r["worker"])]
        group["runs"] += 1
        group["seconds"] += elapsed
        group["retries"] += int(r["purpose"] == "resend")
        group["changes"] += int(r["result"] in {"changes_requested", "decline"})
        group["tokens"] += r["metrics"].get("tokens", 0)
        if r["metrics"].get("cost") is not None:
            group["cost"] = (group["cost"] or 0) + r["metrics"]["cost"]
    refusals = tx.all(
        """SELECT * FROM events WHERE kind='admission.refused' AND
                 (?='' OR project=?) AND at BETWEEN ? AND ? ORDER BY at,seq""",
        project,
        project,
        start,
        end,
    )
    for r in refusals:
        timeline.append({**r, **r["details"], "kind": "refusal"})
    occurrences = tx.all(
        """SELECT * FROM occurrences WHERE (?='' OR project=?) AND
            at BETWEEN ? AND ? ORDER BY at,job""",
        project,
        project,
        start,
        end,
    )
    timeline.extend({**r, "kind": "skip"} for r in occurrences if r["outcome"] == "skipped")
    lanes = tx.all(
        """SELECT id,project,title,created,phase,changed,deleted FROM cards
            WHERE (?='' OR project=?) AND created<=? AND
            (CASE WHEN deleted IS NOT NULL THEN deleted WHEN phase='closed' THEN changed ELSE ? END)>=?
            ORDER BY project,created,id""",
        project,
        project,
        end,
        tx.at,
        start,
    )
    for row in lanes:
        finish = row["deleted"] or (row["changed"] if row["phase"] == "closed" else tx.at)
        row["from"] = max(start, row["created"])
        row["to"] = min(end, finish)
        row["working"] = totals[row["id"]]
        row["waiting"] = max(0, row["to"] - row["from"] - row["working"])
    return {
        "start": start,
        "end": end,
        "now": tx.at,
        "lanes": lanes,
        "timeline": sorted(timeline, key=lambda x: x["at"]),
        "occurrences": occurrences,
        "validation": validation_failures(tx, project, start, end),
        "jobs": tx.all(
            "SELECT * FROM schedules WHERE (?='' OR project=?) ORDER BY project,job", project, project
        ),
        "usage": [dict(project=p, worker=w, **v) for (p, w), v in usage.items()],
        "samples": [
            dict(at=r["at"], **r["metrics"])
            for r in tx.all("SELECT * FROM samples WHERE at BETWEEN ? AND ? ORDER BY at", start, end)
        ],
    }
