"""Read models for the WebApp, Staff and scenario assertions."""

from __future__ import annotations

from collections import defaultdict

from . import (
    VERSION,
    card_names,
    cards,
    decisions,
    diagnostics,
    forum,
    host,
    pipelines,
    queues,
    quota,
    terminal,
)
from .app_settings import service_apps
from .config import settings
from .scheduler import WORKER_SLOT, slots
from .store import Error
from .usage import merge as merge_usage

EVENT_FIELDS = "e.*, (SELECT name FROM cards WHERE id=e.card) AS card_name"

RUN_FIELDS = """id,request,project,card,generation,job,due,worker,kind,purpose,session,turn,state,
    start,finish,result,message,metrics,config,cancel,handled,heartbeat,
    (SELECT name FROM cards WHERE id=runs.card) AS card_name,
    EXISTS(SELECT 1 FROM completions WHERE completions.request=runs.request) AS awaiting_collection"""


def run_view(row):
    row["config"] = {k: v for k, v in row["config"].items() if k not in {"prompt", "cron_prompt"}}
    return row


def event_views(rows):
    for row in rows:
        row["details"].pop("_log", None)
        # Historical phase markers are used by the scheduler's planning cursor.
        row["details"].pop("phase", None)
    return rows


def activity(tx, project="", card=None, limit=120, before=None):
    card = tx.card_id(card)
    rows = tx.all(
        f"""SELECT {EVENT_FIELDS}, json_extract(o.settings,'$.id') log_id,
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
    return event_views(rows)


def card_views(tx, project):
    """Use the same current position in Cards and Stats, even in an earlier time window."""
    rows = cards.board(tx, project)
    if not rows:
        return rows
    cfg = tx.project(project)["config"]
    destinations = {queues.destination(repo["name"], repo["branch"]) for repo in cfg["resources"]}
    # Look up the latest operation in this execution via card_history. A decision
    # or automatic check can move the card after the last Worker has finished.
    outcomes = tx.all(
        """SELECT c.id, (
            SELECT json_object(
                'result', CASE e.kind WHEN 'run.failed' THEN 'failed' WHEN 'run.cancelled' THEN 'cancelled'
                               ELSE json_extract(e.details,'$.result') END,
                'pipeline', coalesce(json_extract(e.details,'$.pipeline'),json_extract(r.config,'$.pipeline')),
                'step', coalesce(json_extract(e.details,'$.step'),json_extract(r.config,'$.step'))
            )
            FROM events e LEFT JOIN runs r ON r.id=e.run
            WHERE e.card=c.id AND (
                (e.kind IN ('pipeline.transition','pipeline.wait')
                 AND json_extract(e.details,'$.generation')=c.generation)
                OR (e.kind IN ('run.failed','run.cancelled') AND r.generation=c.generation
                    AND r.purpose!='dialogue'))
            ORDER BY e.seq DESC LIMIT 1
        ) AS details FROM cards c WHERE c.project=? AND c.deleted IS NULL""",
        project,
    )
    for item in outcomes:
        row = rows[item["id"]]
        # Keep the scheduler's internal phase out of card read models.
        if cards.attention(row):
            row["decision_read"] = tx.option("read-" + row["id"], False)
        del row["phase"]
        row["unmet"] = [
            {"id": key, "name": rows[key]["name"], "title": rows[key]["title"]}
            if key in rows
            else {
                "id": key,
                "name": key.split("github.com/")[1].replace("/issues/", "#"),
                "title": row["issue_dependencies"][key]["status"]
                if key in row["issue_dependencies"]
                else "Awaiting a current prerequisite check",
                "url": key,
            }
            for key in row["waiting"]
        ]
        details = item["details"] or {}
        row["last_outcome"] = details.get("result")
        row["last_outcome_pipeline"] = details.get("pipeline")
        row["last_outcome_step"] = details.get("step")
        if row["stop"] == "stalled":
            row["provider_rejection"] = bool(tx.option("rejection-" + row["id"]))
        row["destination"] = None
        if row["closed"]:
            continue
        position = cards.live_position(row, cfg)
        if position:
            try:
                step = pipelines.step(position)
            except KeyError:
                if row["stop"] != "invalid":
                    raise
                continue
            row["active_pipeline"], row["node"] = position["active"], position["state"]
            row["destination"] = _assignment(step)
            if step.get("operation") == "merge":
                # Approvals retain their original targets after a project edit.
                row["in_project_queue"] = not destinations.isdisjoint(queues.targets(row).values())
            if step.get("wait") == "objective":
                row["objective_closure"] = _objective_closure(tx, row, cfg["operator"])
            if step.get("wait") and row["source"] and not row["hold"] and not row["run"]:
                if replies := decisions.suggestions(tx, row, step["wait"], cfg["operator"]):
                    row["approval_replies"] = replies
    return rows


def _objective_closure(tx, row, operator):
    """The configured operator can change between Manager scans."""
    review = tx.option("review-" + row["id"], {})
    if review.get("url") != row["links"].get("report"):
        return None
    closure = review.get("closure")
    if not closure or closure.get("reason"):
        return closure
    if (closure.get("closed_by") or "").casefold() != operator.casefold():
        return {"reason": "Another account closed this umbrella."}
    return closure


def _assignment(node):
    return {k: node[k] for k in ("worker", "operation", "wait") if k in node}


def _step_link(workflow, pipeline, step):
    """Expose just the assignment of a linkable step on another project's board."""
    if not workflow or not pipeline or not step:
        return None
    try:
        node = pipelines.step({**workflow, "active": pipeline, "state": step})
    except KeyError:
        return None  # The route or step is no longer available.
    return _assignment(node)


def _installation(choices, selected, tx):
    """Extra list data for installation screens. Keep drafts and captured workflows local."""
    boards = {}
    for p in choices:
        cfg = p["config"]
        steps = [step for pipe in cfg["pipelines"].values() for step in pipe["states"].values()]
        board = boards[p["id"]] = {
            "resources": [{k: repo[k] for k in ("name", "branch")} for repo in cfg["resources"]],
            "workers": list(cfg["workers"]),
            "staff": list(cfg["staff"]),
            "jobs": list(cfg["schedules"]),
            "steps": sorted({key for pipe in cfg["pipelines"].values() for key in pipe["states"]}),
            "outcomes": sorted({key for step in steps for key in step["on"]}),
        }
        if p["id"] == selected:
            continue  # The selected project's full rows are already in the response.
        rows = card_views(tx, p["id"]).values()
        for row in rows:
            snapshot = row.pop("snapshot")
            workflow = snapshot or (None if row["closed"] else cfg)
            row["step_links"] = {
                "current": _step_link(workflow, row["active_pipeline"], row["node"]),
                "outcome": _step_link(workflow, row["last_outcome_pipeline"], row["last_outcome_step"]),
            }
            if snapshot:
                row["selection"] = {"input": snapshot["pipelines"][snapshot["active"]].get("input")}
        board["cards"] = list(rows)
    return boards


def summary(tx, project="", staff=None, *, compact=False, installation=False):
    choices = tx.all("""SELECT id,config,revision,paused,created,last_sync,sync_message
        FROM projects WHERE removed IS NULL ORDER BY created,id""")
    selected = project or (choices[0]["id"] if choices else "")
    if project:
        tx.project(project)
    for p in choices:
        p["used"] = slots(tx, p["id"])
    projects = [
        dict(
            id=p["id"],
            name=p["config"]["name"],
            pipelines=list(p["config"]["pipelines"]),
            revision=p["revision"],
            slots=p["config"]["slots"],
            backup=bool(p["config"].get("backup")),
            used=p["used"],
            paused=bool(p["paused"]),
        )
        for p in choices
    ]
    current = next((p for p in choices if p["id"] == selected), None)
    if current:
        current["card_prefix"] = card_names.prefix(current["config"])
    rows = list(card_views(tx, selected).values()) if current else []
    shared = {}
    if compact:
        # Keep the regular API self-contained. In the polling response, send
        # each set of prepared instructions once, even for long-lived boards.
        for row in rows:
            snap = row["snapshot"]
            if snap:
                row["snapshot"] = tx.position(snap)
                shared[snap["revision"]] = tx.workflows[selected, snap["revision"]]
    notices = tx.all("""SELECT n.*, c.name AS card_name, o.settings AS payload, r.settings AS settings
                         FROM notices n LEFT JOIN cards c ON c.id=n.card
                         LEFT JOIN options r ON r.name='read-' || n.card
                         LEFT JOIN options o ON n.kind='approval' AND o.name='ci-' || n.card
                         WHERE n.resolved IS NULL AND (n.kind!='proposal' OR c.hold='')
                         ORDER BY n.created DESC""")
    for notice in notices:
        read = notice.pop("settings")
        if notice["kind"] in {"approval", "proposal"}:
            notice["decision_read"] = bool(read)
        if evidence := notice.pop("payload"):
            notice["ci"] = evidence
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
        **({"boards": _installation(choices, selected, tx)} if installation else {}),
        "global_used": slots(tx),
        "project": current,
        "profiles": tx.all("SELECT * FROM profiles ORDER BY role"),
        "cards": rows,
        **({"workflows": shared} if compact else {}),
        "forum": forum.summary(tx),
        "project_forum": forum.summary(tx, selected) if current else None,
        "notices": notices,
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
        "service_apps": service_apps(tx),
        "release": tx.option("release"),
        "local_patch": tx.option("local-patch"),
        "pending_reviews": tx.one("SELECT count(*) AS n FROM repairs WHERE status='reassessing'")["n"],
        "repair_app": tx.option("repair_app"),
        "repairs": tx.all("""SELECT * FROM repairs
            ORDER BY status IN ('applied','reassessing') DESC, created DESC, rowid DESC LIMIT 50"""),
    }


def detail(tx, card):
    row = tx.card(card)
    card = row["id"]
    sessions = tx.all(
        "SELECT * FROM sessions WHERE card=? AND generation=? ORDER BY created DESC",
        card,
        row["generation"],
    )
    sessions = [s for s in sessions if terminal.current_session(row, s)]
    cfg = tx.project(row["project"])["config"]
    name, _ = cards.restart_pipeline(row, cfg)
    connected = terminal.attached(tx, row)
    if not connected and row["phase"] != "closed" and row["hold"] != "parked":
        for session in sessions:
            session["card_name"] = row["name"]
            if command := terminal.resume_command(session):
                session["command"] = command
    view = card_views(tx, row["project"])[card]
    ci_choice = cards.ci_choice(row)
    return {
        "card": view,
        "decision_revision": tx.option("decision-revision-" + card, 0),
        "ci_choice": ci_choice,
        "dormant_suites": tx.option("dormant-suites-" + card, [])
        if ci_choice or cards.blocked_merge(row)
        else [],
        "ignore_failed_ci": tx.option("ignore-ci-" + card),
        "project_ignore_failed_ci": cfg.get("ignore_failed_ci", False),
        "quiet_host_run": None if view["run"] else cards.quiet_host_run(tx, row),
        "restart": {
            "pipeline": name,
            "entry": cfg["pipelines"].get(name, {}).get("entry"),
            "steps": pipelines.starting_steps(cfg, name),
        },
        "cleanup_pending": bool(tx.one("SELECT 1 FROM cleanup WHERE card=?", card)),
        "topics": forum.listing(tx, {"card": card, "status": "all", "limit": 5}),
        "events": activity(tx, row["project"], card, limit=500),
        # Recovery locations must outlive the recent activity window.
        "saved_workspaces": tx.all(
            """SELECT seq, json_extract(details,'$.message') AS message FROM events
               WHERE card=? AND kind='workspace.saved' ORDER BY seq DESC""",
            card,
        ),
        "saved_evidence": tx.all(
            """SELECT seq, at, run, details FROM events
               WHERE card=? AND kind='workspace.evidence' ORDER BY seq DESC""",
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
        "problems": tx.all(
            """SELECT id,project,name,title,phase AS stop,reason,pipeline,snapshot,hold,
                      json_extract(coalesce(snapshot,selection),'$.state') AS node,
                      coalesce(json_extract(coalesce(snapshot,selection),'$.active'),pipeline) AS active_pipeline
               FROM cards WHERE deleted IS NULL AND phase IN ('blocked','invalid','stalled') LIMIT 100"""
        ),
        "incidents": tx.all("""SELECT *, (SELECT name FROM cards WHERE id=events.card) AS card_name FROM events WHERE kind IN
                ('health.escalated','pipeline.invalid','schedule.skipped','run.failed','sync.failed','workspace.cleanup_failed')
                ORDER BY seq DESC LIMIT 40"""),
        "failures": tx.all("""SELECT id,project,worker,job,card,purpose,message,finish,
                   (SELECT name FROM cards WHERE id=runs.card) AS card_name
                   FROM runs WHERE state='failed' ORDER BY finish DESC LIMIT 25"""),
        "runs": tx.all("""SELECT id,worker,project,card,job,start,state,heartbeat,cancel,
                    (SELECT name FROM cards WHERE id=runs.card) AS card_name
                    FROM runs WHERE handled=0 ORDER BY start"""),
    }


def validation_failures(tx, project, start, end):
    """Include later corrections in the same attempt group, even after the time window."""
    events = tx.all(
        """SELECT e.at,e.project,e.run,e.card,(SELECT name FROM cards WHERE id=e.card) AS card_name,e.details,r.state,r.result,r.generation,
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


CARD_STATUS_LABELS = {
    "closed": "Complete",
    "blocked": "Blocked",
    "invalid": "Invalid pipeline",
    "stalled": "Stalled",
    "quiet_host": "Wait for quiet host",
}


def _repair_target(details):
    """Expose only the change in card status, never the repair proposal."""
    change = details.get("change", {})
    if change.get("kind") != "cards" or "phase" not in change["after"]:
        return None
    before = CARD_STATUS_LABELS.get(change["before"]["phase"], "Open")
    after = CARD_STATUS_LABELS.get(change["after"]["phase"], "Open")
    return after if before != after else None


def status_changes(tx, project, start, end):
    """Project historical changes without consulting the card's current workflow."""
    # Approval and closure always advance the pipeline. Their card.accept and
    # card.close receipts would only repeat the transition (sometimes several
    # automatic steps run in that same transaction). Taking control or
    # parking again is a no-op, even when the first hold predates the window.
    rows = tx.all(
        """SELECT e.seq,e.at,e.project,e.card,e.run,e.actor,e.kind,e.details,r.worker
           FROM events e LEFT JOIN runs r ON r.id=e.run AND r.card=e.card AND r.project=e.project
           WHERE e.card IS NOT NULL AND (?='' OR e.project=?) AND e.at BETWEEN ? AND ?
             AND e.kind IN ('pipeline.transition','pipeline.preflight','pipeline.loop','pipeline.invalid',
                            'pipeline.stalled','pipeline.reselected','pipeline.review_restored',
                            'plan.reconsider','plan.cycle','repair.applied','host.wait','host.resumed',
                            'card.restart','card.take','card.release','card.park','card.unpark',
                            'card.delete','card.retry','card.route','card.repair','card.tracking')
             AND (e.kind NOT IN ('card.take','card.park') OR e.kind IS NOT (
                 SELECT h.kind FROM events h WHERE h.card=e.card AND h.seq<e.seq
                   AND h.kind IN ('card.take','card.release','card.park','card.unpark','card.restart')
                 ORDER BY h.seq DESC LIMIT 1))
           ORDER BY e.at,e.seq""",
        project,
        project,
        start,
        end,
    )
    quiet_requests = set()
    for row in rows:
        event = row.pop("kind")
        details = row.pop("details")
        worker = row.pop("worker")
        # The initial request also emits host.wait in the same transaction.
        # A lost reply on a later run returns to waiting without a transition.
        if event == "pipeline.transition" and details.get("target") == CARD_STATUS_LABELS["quiet_host"]:
            quiet_requests.add(row["run"])
        if event == "host.wait":
            if row["run"] in quiet_requests:
                continue
            details = {"target": CARD_STATUS_LABELS["quiet_host"]}
        if event == "repair.applied":
            target = _repair_target(details)
            if not target:
                continue
            details = {"target": target}
        if event == "plan.cycle" and not details.get("target"):
            # Repeated scans observe the same block without entering it again.
            continue
        if event in {"pipeline.transition", "plan.reconsider"}:
            # A planner wake-up without a direct move has no positions.
            source = (details.get("pipeline"), details.get("step"))
            destination = (details.get("destination"), details.get("state"))
            if not details.get("target") and not details.get("from_status") and source == destination:
                continue
        if event == "card.route":
            # A receipt alone cannot distinguish a re-send from a move.
            if not details.get("move"):
                continue
            details.update(details["move"])
        # A run can finish outside the window. Never infer its Worker from
        # the current step, the destination Worker or a nearby run.
        if event == "pipeline.stalled":
            initiator = details.get("initiator")
        elif event == "pipeline.transition" and row["run"]:
            initiator = worker
        elif (
            event == "pipeline.transition"
            and row["actor"] == "GitHubManager"
            and details.get("result") in {"approve", "approve_local", "revise"}
        ):
            # Older receipts identify the recorder alone.
            initiator = details.get("initiator")
        else:
            initiator = details.get("initiator", row["actor"])
        yield dict(
            **row,
            kind="status",
            event=event,
            initiator=initiator or None,
            details={
                key: details[key]
                for key in (
                    "pipeline",
                    "step",
                    "result",
                    "destination",
                    "state",
                    "from_status",
                    "to_status",
                    "target",
                    "generation",
                    "cause",
                )
                if details.get(key) is not None
            },
        )


def _samples(tx, start, end, allowance):
    for row in tx.all("SELECT * FROM samples WHERE at BETWEEN ? AND ? ORDER BY at", start, end):
        metrics = row["metrics"]
        readings = metrics.get("quotas", {}).get("codex", {})
        for window in quota.windows(readings, allowance, row["at"], row["at"]):
            readings[window.key]["threshold"] = window.threshold
        yield dict(at=row["at"], **metrics)


def stats(tx, project="", start=None, end=None):
    start = tx.at - 86400 if start is None else float(start)
    end = tx.at if end is None else float(end)
    if not start < end:
        raise Error("Choose a valid time range")
    limits = settings(tx)
    current = quota.latest(tx) if end >= tx.at else None
    page = {
        "start": start,
        "end": end,
        "now": tx.at,
        "codex_schedule": current.schedule(limits) if current else None,
        "jobs": tx.all(
            "SELECT * FROM schedules WHERE (?='' OR project=?) ORDER BY project,job", project, project
        ),
    }
    if start >= tx.at:
        # Now belongs to the current page. Open cards, active runs and the
        # latest sample must not appear as observations on the next page.
        return dict(page, lanes=[], timeline=[], occurrences=[], validation=[], usage=[], samples=[])
    runs = tx.all(
        f"""SELECT {RUN_FIELDS} FROM runs WHERE (?='' OR project=?) AND start<=?
            AND (finish IS NULL OR finish>=?) ORDER BY start,rowid""",
        project,
        project,
        end,
        start,
    )
    timeline = []
    usage = defaultdict(lambda: {"runs": 0, "seconds": 0, "cost": None, "retries": 0, "changes": 0})
    totals = defaultdict(float)
    for r in runs:
        r = run_view(r)
        if r["metrics"].get("worker_finished") is not None:
            r["finish"] = r["metrics"]["worker_finished"]
        elif r["heartbeat"] is None:
            # Claim sets the first heartbeat and replaces the reservation time.
            # A failed launch can be collected without ever reaching claim.
            continue
        # Finished work belongs to [start, end). Keep a just-started live run
        # inspectable at Now, but never include it in the preceding window.
        finish = r["finish"] if r["finish"] is not None else tx.at
        elapsed = min(end, finish) - max(r["start"], start)
        if elapsed <= 0:
            instant = finish == r["start"] and start <= finish < end
            live = r["finish"] is None and r["start"] == end == tx.at
            if not (instant or live):
                continue
        if r["card"]:
            totals[r["card"]] += elapsed
        timeline.append({**r, "kind": "run", "agent_type": r["kind"], "run": r["id"], "at": r["start"]})
        group = usage[(r["project"], r["worker"])]
        group["runs"] += 1
        group["seconds"] += elapsed
        group["retries"] += int(r["purpose"] == "resend")
        group["changes"] += int(r["result"] in {"changes_requested", "decline"})
        # A merge check runs no model. Only combine whole-run totals, never
        # cumulative session counters or components from different reports.
        if r["kind"] != "merge":
            metrics = r["metrics"]
            fallback = "pending" if r["finish"] is None and "tokens" not in metrics else "unknown"
            report = {"token_status": metrics.get("token_status", fallback)}
            if metrics.get("tokens") is not None:
                report["tokens"] = metrics["tokens"]
            merge_usage(group, report)
        if r["metrics"].get("cost") is not None:
            group["cost"] = (group["cost"] or 0) + r["metrics"]["cost"]
    timeline.extend(status_changes(tx, project, start, end))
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
        """SELECT id,project,name,title,created,phase='closed' AS closed,changed,deleted FROM cards
            WHERE (?='' OR project=?) AND created<=? AND
            (CASE WHEN deleted IS NOT NULL THEN deleted WHEN phase='closed' THEN changed ELSE ? END)>=?
            ORDER BY project,created,id""",
        project,
        project,
        end,
        tx.at,
        start,
    )
    boards = {p: card_views(tx, p) for p in {r["project"] for r in lanes if not r["deleted"]}}
    # Current occupancy is independent of the displayed interval. A claimed
    # verification retry is running again but has already released its slot.
    running = {
        r["card"]
        for r in tx.all(f"SELECT card FROM runs WHERE {WORKER_SLOT} AND state='running' AND card IS NOT NULL")
    }
    for row in lanes:
        row["running_worker"] = row["id"] in running
        if not row["deleted"]:
            current = boards[row["project"]][row["id"]]
            for key in (
                "closed",
                "last_outcome",
                "last_outcome_pipeline",
                "last_outcome_step",
                "destination",
                "active_pipeline",
                "node",
                "run",
                "run_state",
                "run_worker",
                "run_purpose",
                "hold",
                "stop",
                "unmet",
            ):
                row[key] = current[key]
        finish = row["deleted"] or (row["changed"] if row["closed"] else tx.at)
        row["from"] = max(start, row["created"])
        row["to"] = min(end, finish)
        row["working"] = totals[row["id"]]
        row["waiting"] = max(0, row["to"] - row["from"] - row["working"])
    return {
        **page,
        "lanes": lanes,
        "timeline": sorted(timeline, key=lambda x: x["at"]),
        "occurrences": occurrences,
        "validation": validation_failures(tx, project, start, end),
        "usage": [
            {"project": p, "worker": w, "tokens": None, "token_status": None, **v}
            for (p, w), v in usage.items()
        ],
        "samples": list(_samples(tx, start, end, limits["codex_allowance_percent"])),
    }
