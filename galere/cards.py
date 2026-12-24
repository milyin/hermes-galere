"""Card commands and state transitions. Workspace evidence stays opaque to this module."""

from __future__ import annotations

import re
from collections import defaultdict, deque

from . import forum, loops, protocol, steps, terminal
from . import pipelines as flow
from .store import Error, encode

RUNNABLE = {"work", "delivery", "report_review", "report_apply"}


def tracking(row):
    return category(row) == "objective"


def reporting(row):
    return category(row) == "report"


def category(row):
    snap = row.get("snapshot") or {}
    if "active" in snap:
        return flow.definition(snap).get("input", "task")
    if not snap:
        return (row.get("selection") or {}).get("input", "task")
    # Read-only historical rows may have a pre-upgrade snapshot.
    return "objective" if snap.get("tracking") else "report" if snap.get("report_worker") else "task"


def current(row):
    snap = row.get("snapshot") or {}
    return flow.step(snap) if "active" in snap else row.get("selection") or {}


def route(cfg, labels, kind):
    if kind == "objective":
        return cfg["umbrella_pipeline"]
    return next(
        (name for label, name in cfg["routes"].items() if label.casefold() in labels),
        cfg["default_pipeline"],
    )


def queued(cfg, name, *, labels=None, manual=False, target=None, position=None):
    """Project a live queue position without copying the graph or its instructions."""
    if name not in cfg["pipelines"]:
        raise Error(f"Pipeline {name} has waiting cards. Reassign them or rename it in Pipelines.")
    spec = cfg["pipelines"][name]
    pos = position or dict(
        active=name, state=target or spec["entry"], pipelines=cfg["pipelines"], steps=cfg["steps"]
    )
    selection = {"input": spec.get("input", "task"), "active": pos["active"], "state": pos["state"]}
    selection["labels"] = sorted(labels or ())
    selection["manual"] = labels is None or manual
    if target:
        selection["target"] = target
    node = flow.step(pos)
    for key in ("operation", "wait"):
        if key in node:
            selection[key] = node[key]
    return dict(
        pipeline=name, selection=selection, phase=flow.phase(pos), step=flow.number(pos), snapshot=None
    )


def live_position(row, cfg):
    """The queue reads current settings. A started card owns its definition."""
    if row["snapshot"]:
        return row["snapshot"]
    name = row["pipeline"]
    if name not in cfg["pipelines"]:
        return None
    if "steps" not in cfg:  # inline graph while a pre-upgrade turn finishes
        return flow.capture(cfg, name)
    selected = row["selection"] or {}
    return dict(
        origin=name,
        active=selected.get("active", name),
        state=selected.get("state", cfg["pipelines"][name]["entry"]),
        pipelines=cfg["pipelines"],
        steps=cfg["steps"],
        revision=None,
    )


def bind(tx, row, project):
    snap = flow.capture(project["config"], row["pipeline"])
    if selected := row["selection"]:
        snap.update(active=selected["active"], state=selected["state"])
    ready = flow.prepare(project["config"], snap, row["project"], project["revision"])
    change(tx, row, snapshot=ready, phase=flow.phase(ready), step=flow.number(ready))
    tx.event(
        "pipeline.captured",
        row["project"],
        card=row["id"],
        generation=row["generation"],
        pipeline=ready["active"],
        step=ready["state"],
        revision=ready["revision"],
        version=ready["version"],
    )


def reselect(tx, project, cfg):
    """Activate a workflow and update every unstarted card in the same transaction."""
    for row in tx.all(
        """SELECT * FROM cards WHERE project=? AND deleted IS NULL
                         AND phase!='closed' AND snapshot IS NULL""",
        project,
    ):
        selected = row["selection"] or {}
        labels = selected.get("labels")
        kind = selected.get("input", "task")
        manual = selected.get("manual", True)
        name = row["pipeline"] if manual else route(cfg, labels, kind)
        target = selected.get("target")
        if target and name in cfg["pipelines"]:
            state = cfg["pipelines"][name]["states"].get(target)
            if (
                not state
                or "step" not in state
                or steps.has(
                    steps.placement(cfg["pipelines"], name, state, cfg["steps"]),
                    "integration",
                    "plan",
                )
            ):
                raise Error(
                    f"Reassign the waiting card {row['title']} before removing its chosen step {target}."
                )
        fields = queued(cfg, name, labels=labels, manual=manual, target=target)
        if selected and fields["selection"]["input"] != kind:
            raise Error(f"Keep the input type of {name} or reassign its waiting cards.")
        if row["phase"] in {"invalid", "stalled", "blocked"}:
            fields.pop("phase")
        if any(row[key] != value for key, value in fields.items()):
            change(tx, row, **fields)
            if "wait" in current(row) and row["phase"] == "approval":
                ask_approval(tx, row)


def plan(tx, row):
    return tx.option("plan-" + row["id"], {}) if tracking(row) else {}


def record_plan(tx, row, update, prior, *, batch=None):
    """Record verified membership. Return whether the caller can continue this step."""
    project, card = row["project"], row["id"]
    key = "plan-" + card
    if batch is None:
        tx.set_option(key, update)
    try:
        view = (board(tx, project) if batch is None else batch)[card]
    except Error as exc:
        tx.set_option(key, prior)
        change(tx, row, phase="blocked", reason=str(exc), acceptance=None)
        tx.notice(
            "cycle-" + card,
            "configuration",
            "Correct circular subtask links in " + row["title"],
            project=project,
            card=card,
            url=row["source"],
        )
        tx.event("plan.cycle", project, card=card)
        return False
    tx.clear("cycle-" + card)
    tx.event(
        "plan.updated",
        project,
        card=card,
        priority=update.get("priority"),
        count=len(update.get("children", [])),
        status=update.get("status"),
        url=update.get("url"),
    )
    if view["unfinished"] and row["phase"] != "tracking" and not row["hold"]:
        wait_again(tx, row, "A required task is still outstanding.")
        return False
    if row["phase"] == "tracking" and update:
        change(tx, row, links={**row["links"], "plan": update["url"]})
    return True


def published_lists(tx, project, updates):
    """Install verified lists before dispatch can assess an apparently empty goal.

    Only refresh a live subtask wait. All other states, including independent
    review, are reconciled by the Manager against current external evidence.
    """
    changed = []
    for source, update in updates.items():
        row = tx.one(
            """SELECT * FROM cards WHERE project=? AND source=? AND deleted IS NULL
               AND hold='' AND phase='tracking'""",
            project,
            source,
        )
        if not row or not tracking(row) or current(row).get("operation") != "subtasks":
            continue
        old = plan(tx, row)
        if old == update or old.get("assessed_at", "") > update.get("assessed_at", ""):
            continue
        changed.append((row, update, old))
    if not changed:
        return
    # When regrouping A under B, B may still belong to A in the old lists.
    # Check the final membership together, independent of publication order.
    batch = None
    if len(changed) > 1:
        tx.execute("SAVEPOINT published_lists")
        try:
            for row, update, _ in changed:
                tx.set_option("plan-" + row["id"], update)
            batch = board(tx, project)
        except Error:
            # Isolate actual cycles using the normal per-card diagnostic.
            tx.execute("ROLLBACK TO published_lists")
        finally:
            tx.execute("RELEASE published_lists")
    for row, update, old in changed:
        record_plan(tx, row, update, old, batch=batch)


def unfinished(outcomes):
    return [url for url, status in outcomes.items() if status not in {"closed", "deleted"}]


def membership(tx, project, rows):
    """Classify each required link, preserving recorded deletion vs unknown intake."""
    live = {r["source"]: r for r in rows.values() if r["source"]}
    for row in rows.values():
        children = row.get("plan", {}).get("children", [])
        outcomes = {}
        for link in children:
            if task := live.get(link):
                outcomes[link] = "closed" if task["phase"] == "closed" else task["hold"] or task["phase"]
            elif tx.option(tombstone(project, link)):
                outcomes[link] = "deleted"
            else:
                outcomes[link] = row["plan"].get("external", {}).get(link, "awaiting intake")
        row["subtasks"] = outcomes
        row["unfinished"] = unfinished(outcomes)


def tombstone(project, source):
    from hashlib import sha256

    return "deleted-" + project + "-" + sha256(source.encode()).hexdigest()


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
        rank, position, _ = entries[0]
        if not tracking(member) or -rank > member["effective"]:
            member.update(effective=-rank, position=position)
    membership(tx, next(iter(rows.values()))["project"] if rows else "", rows)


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
    cfg = tx.project(project)["config"] if rows else {}
    _priorities(tx, rows)
    # Both kinds of edge affect ordering and cycle detection. Only prerequisites
    # constrain stacking. A parent waits for members at its configured wait step.
    children = defaultdict(set)
    for row in rows.values():
        for parent in row["parents"]:
            children[parent].add(row["id"])
    for edge in tx.all(
        """SELECT d.* FROM dependencies d JOIN cards c ON c.id=d.card
        WHERE c.project=? AND c.deleted IS NULL ORDER BY d.card,d.prerequisite""",
        project,
    ):
        child, parent = rows[edge["card"]], rows[edge["prerequisite"]]
        child["dependencies"].append(parent["id"])
        children[child["id"]].add(parent["id"])
        view = live_position(child, cfg)
        # Archived cards can still have pre-graph positions.
        state = flow.step(view) if view and "active" in view else {}
        can_stack = (
            not state.get("requires_closed")
            and (child["snapshot"] or not (child["selection"] or {}).get("passed_prerequisites"))
            and state.get("operation")
            not in {"prerequisites", "verify_delivery", "verify_objective", "close"}
            and parent["id"] not in child["require_closed"]
        )
        if parent["hold"] or (
            parent["phase"] != "closed"
            and not (
                can_stack
                and current(parent).get("stackable")
                and parent["phase"] not in {"blocked", "invalid", "stalled"}
            )
        ):
            child["waiting"].append(parent["id"])
    for edges in children.values():
        for target in edges:
            counts[target] += 1
    queue = deque(i for i in rows if not counts[i])
    visited = 0
    while queue:
        child = rows[queue.popleft()]
        visited += 1
        for parent_id in children[child["id"]]:
            parent = rows[parent_id]
            if child["phase"] != "closed" and not child["hold"]:
                position = child["position"]
                if child["id"] in parent["parents"]:
                    position = child["plan"]["children"].index(parent["source"]) + 1
                if (child["effective"], -position) > (parent["effective"], -parent["position"]):
                    parent.update(effective=child["effective"], position=position)
            counts[parent_id] -= 1
            if counts[parent_id] == 0:
                queue.append(parent_id)
    if visited != len(rows):
        raise Error("A dependency would create a cycle")
    for run in tx.all("SELECT id,card,state FROM runs WHERE project=? AND handled=0", project):
        if run["card"] in rows:
            rows[run["card"]]["run"] = run["id"]
            rows[run["card"]]["checking"] = run["state"] == "verifying"
    for row in rows.values():
        row["closed"] = row["phase"] == "closed"
        row["blocked"] = row["phase"] == "blocked" or bool(row["waiting"])
        snap = row.get("snapshot") or {}
        cursor = snap or row.get("selection") or {}
        row["active_pipeline"] = cursor.get("active", row["pipeline"])
        row["node"] = cursor.get("state")
        selection = row.get("selection") or {}
        row["automatic_pipeline"] = route(
            cfg, selection.get("labels", ()), "objective" if tracking(row) else "task"
        )
        if row["phase"] == "stalled":
            visits = loops.read(tx, row)
            if visits.get("paused"):
                row["loop"] = {
                    "position": visits["paused"],
                    "limit": snap.get("loop_limit", 3),
                    "path": visits["path"],
                }
        row["eligible"] = bool(
            row["phase"] in RUNNABLE
            and (not snap or current(row).get("worker"))
            and not (row["run"] or row["hold"] or row["waiting"])
        )
        row["state"] = (
            row["hold"]
            or ("verifying" if row.get("checking") else "running" if row["run"] else "")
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


def create(tx, ident, project, data, *, source=None, labels=None):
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
    if spec.get("input") == "objective" and not source:
        raise Error("An umbrella needs an external source.")
    if spec.get("input") == "report":
        raise Error("A report discussion needs an incoming task and report.")
    if not data.get("pipeline"):
        labels = []
    initial = queued(cfg, pipeline, labels=labels)
    if source:
        tx.execute("DELETE FROM options WHERE name=?", tombstone(project, source))
    card = ident()
    tx.execute(
        """INSERT INTO cards(id,project,title,source,links,priority,pipeline,phase,selection,step,created,changed)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        card,
        project,
        title,
        source,
        encode(refs),
        priority,
        pipeline,
        initial["phase"],
        encode(initial["selection"]),
        initial["step"],
        tx.at,
        tx.at,
    )
    if "dependencies" in data or "require_closed" in data:
        dependencies(
            tx, tx.card(card), data.get("dependencies", []), require_closed=data.get("require_closed", [])
        )
    tx.event("card.created", project, card=card, pipeline=pipeline, priority=priority)
    if "wait" in initial["selection"]:
        ask_approval(tx, tx.card(card))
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
            "selection",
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
    values = [
        encode(tx.cursor(v) if key == "snapshot" else v) if isinstance(v, dict) else v
        for key, v in fields.items()
    ]
    tx.execute("UPDATE cards SET " + clause + ",changed=? WHERE id=?", *values, tx.at, row["id"])
    if "snapshot" in fields:
        tx.release(row["snapshot"], fields["snapshot"])
    row.update(fields)
    if "phase" in fields and row["phase"] not in {"approval", "report_decision"}:
        tx.clear("approval-" + row["id"])
    if "phase" in fields and row["phase"] not in {"invalid", "stalled"}:
        tx.clear("incident-" + row["id"])
    if row["phase"] != "blocked":
        forum.resolved(tx, "worker-question-" + row["id"], "The Worker block has cleared.")


def cleanup(tx, row):
    key = row["id"]
    tx.execute("INSERT OR REPLACE INTO cleanup VALUES(?,?,?,?)", key, "cards/" + key, row["project"], key)


def finish(tx, row):
    loops.reset(tx, row["id"])
    change(tx, row, phase="closed")
    tx.execute("UPDATE notices SET resolved=? WHERE card=? AND resolved IS NULL", tx.at, row["id"])
    cleanup(tx, row)


def _reset(tx, row, pending):
    loops.reset(tx, row["id"])
    tx.execute("DELETE FROM sessions WHERE card=?", row["id"])
    tx.execute("DELETE FROM messages WHERE card=?", row["id"])
    cleanup(tx, row)
    tx.execute("DELETE FROM options WHERE name IN (?,?)", "plan-" + row["id"], "review-" + row["id"])
    tx.execute("DELETE FROM options WHERE name=?", "proposal-" + row["id"])
    if pending and pending["selection"]["input"] == "objective" and not row["source"]:
        raise Error("An umbrella needs an external source.")
    change(
        tx,
        row,
        **(pending or dict(phase="work", step=0, snapshot=None, selection=None)),
        links={"task": row["source"]} if row["source"] else row["links"],
        generation=row["generation"] + 1,
        hold="",
        reason="",
        failures=0,
        purpose="task",
        acceptance=None,
    )


def track(tx, row, pipeline):
    """Adopt a former task as an objective without losing its history."""
    cfg = tx.project(row["project"])["config"]
    spec = queued(cfg, pipeline, labels=[])
    if spec["selection"]["input"] != "objective" or not row["source"] or tracking(row):
        raise Error("Choose an existing task and an objective pipeline.")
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
    _reset(tx, row, spec)
    return row["id"]


def enter(tx, row, snap, *, reason="", links=None, approval=None, run=None):
    """Expose the current state to existing board, notice and recovery consumers."""
    previous = current(row)
    state = flow.step(snap)
    if not row["snapshot"]:
        # Automatic gates may advance while all slots are occupied. Until
        # admission their result is a preview under the current settings.
        cfg = tx.project(row["project"])["config"]
        selected = row["selection"] or {}
        pending = queued(
            cfg,
            row["pipeline"],
            labels=selected.get("labels"),
            manual=selected.get("manual", True),
            target=selected.get("target"),
            position=snap,
        )
        if previous.get("operation") == "prerequisites" or previous.get("passed_prerequisites"):
            pending["selection"]["passed_prerequisites"] = True
        change(tx, row, **pending, reason=reason, acceptance=None)
        if "wait" in state:
            ask_approval(tx, row)
        return
    phase = flow.phase(snap)
    refs = dict(row["links"] if links is None else links)
    if steps.has(state, "assessment"):
        tx.execute("DELETE FROM options WHERE name=?", "review-" + row["id"])
    if steps.has(state, "proposal"):
        refs.pop("approval", None)
        refs.pop("question", None)
        tx.execute("DELETE FROM options WHERE name=?", "proposal-" + row["id"])
        tx.event(
            "report.review",
            row["project"],
            card=row["id"],
            worker=state["worker"],
            report=refs.get("report"),
            feedback=refs.get("feedback"),
            reason=reason,
        )
    if "wait" in state or steps.has(
        state, "delivery", "report", "review", "proposal", "assessment", "findings"
    ):
        approval = None
    change(
        tx,
        row,
        snapshot=snap,
        phase=phase,
        step=flow.number(snap),
        links=refs,
        purpose="task",
        acceptance=approval,
        failures=0,
        reason=reason,
    )
    if "wait" in state:
        author = previous.get("worker")
        if not author and run:
            author = tx.run(run)["worker"]
        ask_approval(tx, row, author)


def advance(tx, row, result, *, links=None, reason="", run=None):
    """The single routing rule for Workers, operations and verified events."""
    snap = live_position(row, tx.project(row["project"])["config"])
    new = flow.destination(snap, result)
    route = flow.step(snap)["on"][result]
    if "wait" in flow.step(snap) and result == "revise":
        # A verified operator correction is new input. A stale publication
        # can also send the card backwards without any such intervention.
        loops.reset(tx, row["id"])
    if route.get("wait") == "event":
        if reason and row["reason"] != reason:
            change(tx, row, reason=reason)
            tx.event(
                "pipeline.wait",
                row["project"],
                card=row["id"],
                run=run,
                pipeline=snap["active"],
                step=snap["state"],
                revision=snap["revision"],
                result=result,
                reason=reason,
            )
        return
    tx.event(
        "pipeline.transition",
        row["project"],
        card=row["id"],
        run=run,
        pipeline=snap["active"],
        step=snap["state"],
        revision=snap["revision"],
        result=result,
        destination=new["active"],
        state=new["state"],
        target="Complete" if route.get("complete") else "Wait for resolution" if route.get("wait") else None,
        generation=row["generation"],
    )
    if route.get("complete"):
        finish(tx, row)
    elif route.get("wait") == "resolution":
        refs = links or row["links"]
        change(tx, row, phase="blocked", links=refs, reason=reason, failures=0, purpose="task")
        if refs.get("question"):
            forum.automatic(
                tx,
                "worker-question-" + row["id"],
                "Worker question · " + row["title"],
                reason or "A Worker needs your input on the linked discussion.",
                forum.OPERATOR,
                include=["GitHubManager"],
                project=row["project"],
                card=row["id"],
                url=refs["question"],
            )
    else:
        node = flow.step(snap)
        if steps.structured(node):
            keep = not steps.has(node, "plan", "integration") or steps.publication(node, result) in {
                "plan",
                "integration",
            }
        else:
            keep = result not in {"revise", "decline", "stale", "invalid"}
        enter(tx, row, new, links=links, reason=reason, approval=row["acceptance"] if keep else None, run=run)


def settle(tx, project, *, updating_plans=False):
    """Resolve local wait conditions on the clock, even without any scheduled agent."""
    cfg = tx.project(project)["config"]
    for row in board(tx, project).values():
        if row["closed"] or row["hold"] or row["run"] or row["phase"] in {"invalid", "stalled", "blocked"}:
            continue
        pos = live_position(row, cfg)
        node = flow.step(pos) if pos else {}
        op = node.get("operation")
        if op == "subtasks" and row["unfinished"]:
            loops.reset(tx, row["id"])
        if (
            tracking(row)
            and row["unfinished"]
            and (
                op in {"targets", "verify_objective", "close"}
                or steps.has(node, "assessment", "findings")
                or "wait" in node
            )
        ):
            wait_again(tx, row, "A required task is still outstanding.")
            continue
        # Validation excludes automatic cycles. Walk consecutive local checks
        # in one pulse, re-evaluating stacking rules when the step changes.
        while op in {"subtasks", "prerequisites"} and not row["waiting"]:
            # A plan writer can be publishing the initial list. Treating its
            # empty predecessor as done would reawaken the same writer on sync.
            if op == "subtasks" and (row["unfinished"] or updating_plans):
                break
            advance(tx, row, "done" if op == "subtasks" else "satisfied", reason=row["reason"])
            op = current(row).get("operation")
            if op in {"subtasks", "prerequisites"} and row["dependencies"]:
                row = board(tx, project)[row["id"]]


def reject_evidence(tx, row, reason, outcome="stale"):
    """An invalidated precondition has no Worker reply. Use the actual check's route."""
    snap = row["snapshot"]
    positions = [
        flow.destination(snap, k)
        for k, kind in steps.publications(current(row)).items()
        if steps.duty(kind) in {"integration", "proposal", "plan", "assessment", "findings"}
    ]
    if not positions:
        raise Error("Missing check for a changed precondition.")
    dest = positions[0]
    if "publications" in current(row):
        # A lost approval stops the action before it starts. Follow the
        # configured stale route of its close or decision, never a fake reply.
        if steps.has(current(row), "findings", "assessment"):
            wait_again(tx, row, reason)
            return
        if steps.has(current(row), "proposal"):
            enter(tx, row, snap, reason=reason)
            return
        if flow.step(dest).get("operation") != "close":
            raise Error("An approved write must lead to closure.")
        dest = flow.destination(dest, "stale")
    tx.event(
        "pipeline.preflight",
        row["project"],
        card=row["id"],
        pipeline=snap["active"],
        step=snap["state"],
        state=dest["state"],
        reason=reason,
    )
    enter(tx, row, dest, reason=reason)
    if "publications" not in flow.step(snap):
        advance(tx, row, outcome, reason=reason)


def discuss(tx, row, *, feedback=None, reason=""):
    refs = dict(row["links"])
    if feedback:
        refs["feedback"] = feedback
    if steps.structured(current(row)) and not feedback and steps.has(current(row), "proposal", "plan"):
        reject_evidence(tx, row, reason)
    elif steps.has(current(row), "proposal") and not feedback:
        # The source publication changed while the proposal was being written.
        enter(tx, row, row["snapshot"], links=refs, reason=reason)
    else:
        advance(tx, row, "revise" if feedback else "stale", links=refs, reason=reason)


def wait_again(tx, row, reason):
    snap = live_position(row, tx.project(row["project"])["config"])
    pipeline = flow.definition(snap)
    target = flow.state_for(pipeline, operation="subtasks") or pipeline["entry"]
    view = plan(tx, row)
    view["candidate"] = None
    tx.set_option("plan-" + row["id"], view)
    if "incomplete" in current(row).get("on", {}) and "operation" in current(row):
        advance(tx, row, "incomplete", reason=reason)
    else:
        enter(tx, row, {**snap, "state": target}, reason=reason)
    tx.event("plan.reconsider", row["project"], card=row["id"], reason=reason)


def reconsider(tx, row, reason):
    """Invalidate a signed assessment when the underlying scope has changed."""
    plan_data = plan(tx, row)
    plan_data.pop("candidate", None)
    tx.set_option("plan-" + row["id"], plan_data)
    snap = live_position(row, tx.project(row["project"])["config"])
    step = current(row)
    if step.get("wait") == "objective" or step.get("operation") in {"targets", "verify_objective", "close"}:
        advance(tx, row, "stale", reason=reason)
    elif steps.has(step, "findings"):
        if steps.structured(step):
            reject_evidence(tx, row, reason, "stale")
        else:
            advance(tx, row, "decline", reason=reason)
    else:
        enter(tx, row, {**snap, "state": flow.definition(snap)["entry"]}, reason=reason)
    tx.event("plan.reconsider", row["project"], card=row["id"], reason=reason)


def _repair(tx, row, cfg, name):
    """Return a workflow to route, or restore a protected review in place."""
    if row["phase"] not in {"invalid", "stalled"}:
        raise Error("Only interrupted pipelines can be repaired")
    if name not in cfg["pipelines"]:
        raise Error("Select a valid replacement pipeline")
    snap = row["snapshot"]
    kind = category(row)
    if kind != "report" and cfg["pipelines"][name].get("input", "task") != kind:
        raise Error("Repair requires a compatible destination pipeline.")
    if not snap:
        # Repairing an invalid entry before admission still leaves the card
        # on the live queue. Changes before the first reservation must apply.
        pending = queued(cfg, name, labels=(row["selection"] or {}).get("labels"), manual=True)
        change(tx, row, **pending, failures=0, reason="")
        return live_position(row, cfg)

    project = row["project"]
    updated = flow.prepare(cfg, flow.capture(cfg, name), project, tx.project(project)["revision"])
    if kind == "task":
        change(tx, row, pipeline=name, snapshot=updated, selection=None)
        return updated

    # A report or umbrella must retain its evidence and approval requirements.
    active = snap["active"]
    compatible = [key for key, pipe in updated["pipelines"].items() if pipe.get("input") == kind]
    if not compatible:
        raise Error("Repair requires a compatible destination pipeline.")
    if active not in compatible:
        active = compatible[0]
    required = steps.protections(flow.step(snap))
    choices = flow.definition(updated, active)["states"]
    step = next((k for k, s in choices.items() if s.get("worker") and steps.protections(s) == required), None)
    if not step:
        raise Error("Repair requires a compatible step.")
    updated.update(active=active, state=step)
    change(
        tx, row, snapshot=updated, phase=flow.phase(updated), step=flow.number(updated), failures=0, reason=""
    )
    tx.event("card.repair", project, card=row["id"], worker=current(row).get("worker"), phase=row["phase"])
    return None


def command(tx, project, card, action, data=None, *, intake_labels=None):
    """One path for operator and Staff actions. Caller enforces actor capabilities."""
    data = data or {}
    row = tx.card(card, project)
    cfg = tx.project(project)["config"]
    if action in {"park", "restart", "delete", "terminate", "release"} and terminal.attached(tx, row):
        raise Error(terminal.BUSY)
    active = tx.one("SELECT * FROM runs WHERE card=? AND handled=0", card)
    if active and action in {"park", "restart", "delete", "terminate"}:
        tx.execute("UPDATE runs SET cancel=? WHERE id=?", action, active["id"])
    elif active and action not in {"take", "edit", "dependencies"}:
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
    if action in {"retry", "route", "repair", "release"}:
        loops.reset(tx, row["id"])
    if action == "edit":
        title = data.get("title", row["title"])
        priority = data.get("priority", row["priority"])
        _fields(title, priority)
        selected = row["selection"] or {}
        labels = selected.get("labels", [])
        kind = "objective" if tracking(row) else "task"
        manual = bool(data["pipeline"]) if "pipeline" in data else selected.get("manual", True)
        pipeline = data.get("pipeline", row["pipeline"]) or route(cfg, labels, kind)
        if pipeline != row["pipeline"] and pipeline not in cfg["pipelines"]:
            raise Error("Unknown pipeline")
        if pipeline != row["pipeline"] and cfg["pipelines"][pipeline].get("input") == "report":
            raise Error("A report discussion needs an incoming task and report.")
        if (
            pipeline != row["pipeline"]
            and cfg["pipelines"][pipeline].get("input") == "objective"
            and not tracking(row)
            and row["phase"] != "closed"
        ):
            raise Error("Use Track as umbrella to convert this task.")
        refs = links(data.get("links", row["links"]))
        if row["source"] and refs.get("task") != row["source"]:
            raise Error("Keep the original task link")
        if refs != row["links"] and reporting(row):
            raise Error("Keep the report and its discussion links. Restart to begin a new investigation.")
        if refs != row["links"] and (active or row["acceptance"]):
            raise Error("Cannot replace links during a turn or after acceptance")
        fields = {}
        if "pipeline" in data and (
            pipeline != row["pipeline"] or manual != selected.get("manual", True) or selected.get("target")
        ):
            if not row["snapshot"] and row["phase"] != "closed":
                if cfg["pipelines"][pipeline].get("input", "task") != kind:
                    raise Error("Choose an umbrella pipeline to keep this card’s goal and required tasks.")
                fields = queued(cfg, pipeline, labels=labels, manual=manual)
            else:
                fields = {
                    "pipeline": pipeline,
                    "selection": {"labels": labels, "manual": manual, "input": kind},
                }
        change(tx, row, title=title, priority=priority, links=refs, **fields)
        if fields and row["phase"] == "approval" and not row["snapshot"]:
            ask_approval(tx, row)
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
        if active and active["state"] == "verifying":
            # A held reply cannot be applied after an operator conversation.
            # End the dormant check so it cannot block dialogue or release.
            tx.execute("UPDATE runs SET cancel='take' WHERE id=?", active["id"])
            change(tx, row, purpose="resend")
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
        tx.clear("disk-" + card)
    elif action == "restart":
        selected = row["selection"] or {}
        labels = selected.get("labels") if intake_labels is None else intake_labels
        name = row["pipeline"]
        kind = (
            cfg["pipelines"][name].get("input", "task")
            if intake_labels is not None
            else selected.get("input", "task")
        )
        manual = intake_labels is None and selected.get("manual", True)
        if not manual:
            name = route(cfg, labels, kind)
        if name not in cfg["pipelines"]:
            raise Error("Select an existing pipeline before restarting")
        if cfg["pipelines"][name].get("input") == "report":
            raise Error("Choose an original entry pipeline before restarting a report.")
        # Cleanup runs after cancellation. Repeated restarts before it runs
        # still refer to the same original workspace.
        if not tx.option("restart-" + card):
            tx.set_option(
                "restart-" + card,
                dict(generation=row["generation"], repositories=[r["name"] for r in cfg["repositories"]]),
            )
        _reset(tx, row, queued(cfg, name, labels=labels, manual=manual))
        tx.execute("UPDATE notices SET resolved=? WHERE card=? AND resolved IS NULL", tx.at, card)
        if "wait" in current(row):
            ask_approval(tx, row)
    elif action == "delete":
        if row["source"]:
            tx.set_option(tombstone(project, row["source"]), {"at": tx.at, "card": row["id"]})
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
        change(tx, row, phase=flow.phase(live_position(row, cfg)), failures=0, reason="")
    elif action in {"route", "repair"}:
        if action == "repair":
            snap = _repair(tx, row, cfg, data.get("pipeline", row["pipeline"]))
            if snap is None:
                return card
        else:
            snap = live_position(row, cfg)
        if not snap:
            raise Error("Select an existing pipeline")
        if reporting(row):
            raise Error("Discuss the plan on the original task. The Architect handles revisions.")
        worker = data.get("worker")
        explicit = data.get("step")
        if action == "route" and not worker and not explicit and "wait" in current(row):
            advance(tx, row, "revise")
        elif tracking(row):
            reconsider(tx, row, "Requested a new assessment")
        else:
            spec = flow.definition(snap)
            state = explicit or (flow.state_for(spec, worker=worker) if worker else spec["entry"])
            if (
                not isinstance(state, str)
                or state not in spec["states"]
                or (explicit and "worker" not in spec["states"][state])
                or steps.has(spec["states"][state], "integration", "plan")
            ):
                raise Error("Choose a step in this card's pipeline")
            if row["snapshot"]:
                enter(tx, row, {**snap, "state": state})
            else:
                change(
                    tx,
                    row,
                    **queued(
                        cfg,
                        snap["active"],
                        labels=(row["selection"] or {}).get("labels"),
                        manual=True,
                        target=state if worker or explicit else None,
                    ),
                    reason="",
                )
                if "wait" in current(row):
                    ask_approval(tx, row)
    elif action == "accept":
        state = current(row)
        proof = data.get("evidence")
        if row["phase"] not in {"approval", "report_decision"} or not proof or "wait" not in state:
            raise Error("This card needs completed review and operator agreement")
        refs = dict(row["links"])
        if state["wait"] == "proposal":
            if not proof.get("proposal") or not proof.get("comment"):
                raise Error("Verify the latest proposal before agreement.")
            refs["approval"] = proof["comment"]
        local = state["wait"] == "delivery" and not data.get("delivery")
        if not row["snapshot"]:
            # An operator decision can be the first irreversible action in a custom flow.
            bind(tx, row, tx.project(project))
        loops.decision(tx, row, proof)
        change(tx, row, acceptance=proof)
        advance(tx, row, "approve_local" if local else "approve", links=refs)
        if current(row).get("operation") == "prerequisites" and not board(tx, project)[card]["waiting"]:
            advance(tx, row, "satisfied")
    elif action == "close":
        if row["phase"] != "verify" or not row["acceptance"] or board(tx, project)[card]["waiting"]:
            raise Error("Verify agreement, delivery and prerequisites first")
        if current(row).get("operation") in {"verify_delivery", "verify_objective"}:
            advance(tx, row, "verified")
        if current(row).get("operation") != "close":
            raise Error("Complete the verification steps before closure.")
        advance(tx, row, "closed")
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
    return protocol.decode(raw, run)


def ask_approval(tx, row, author=None):
    refs = row["links"]
    target = refs.get("delivery") or refs.get("report") or refs.get("task") or next(iter(refs.values()))
    title = row["title"]
    if reporting(row):
        target = refs["proposal"]
        title = "Decide on " + (author + "’s proposal" if author else "the proposal") + " for " + title
    elif tracking(row):
        target = refs.get("report") or refs.get("plan") or target
        title = (
            "Check " + (author + "’s review" if author else "the review") + " of the whole goal · " + title
        )
    elif author:
        title = "Review the result from " + author + " · " + title
    tx.notice(
        "approval-" + row["id"],
        "proposal" if reporting(row) else "approval",
        title,
        project=row["project"],
        card=row["id"],
        url=target,
    )


def transition(tx, row, run, result, *, proof=None, assessment=None, check=None):
    """Apply the validated result to the captured state, preserving source and sessions."""
    status = result["status"]
    refs = result.get("links", row["links"])
    node = current(row)
    publication = steps.publication(node, status)
    operation = node.get("checks", {}).get(status)
    if check and (
        check["outcome"] == "invalid" or (check["outcome"] == "stale" and not assessment and not proof)
    ):
        # No unverified link can become the next Worker's input.
        advance(tx, row, status, reason=check["reason"], run=run["id"])
        advance(tx, row, check["outcome"], reason=check["reason"], run=run["id"])
        return
    if publication == "report" and not row["source"]:
        raise protocol.InvalidReply("/links/task", "A report discussion needs an external task.")
    if assessment:
        assessment = dict(assessment)
        checked = assessment.pop("target_result", "verified")
        problem = assessment.pop("target_reason", "")
        tx.set_option("plan-" + row["id"], assessment)
        # A cycle introduced by a publication rolls back the assessment.
        board(tx, row["project"])
    if publication == "proposal" and proof:
        refs = {**row["links"], "proposal": refs["proposal"]}
        refs.pop("question", None)
        tx.set_option("proposal-" + row["id"], proof)
        tx.event("report.proposed", row["project"], card=row["id"], url=refs["proposal"])
    if publication == "plan" and proof:
        refs = {**row["links"], **proof["plans"]}
        refs.pop("question", None)
    if node["on"][status].get("wait") == "resolution" and reporting(row):
        refs = {**row["links"], **({"question": refs["question"]} if refs.get("question") else {})}
    advance(tx, row, status, links=refs, reason=result.get("reason", ""), run=run["id"])
    # Follow the configured outcome even when the publication adds more
    # tasks. Only an independent goal review needs all tasks to be finished.
    if assessment and checked == "incomplete" and steps.has(current(row), "findings"):
        wait_again(tx, row, problem)
    if "checks" in node and check and operation in steps.PUBLICATIONS:
        if current(row).get("operation") != operation:
            raise Error("The evidence check changed during the Worker turn.")
        advance(
            tx, row, check["outcome"], reason=check.get("reason", result.get("reason", "")), run=run["id"]
        )
    if assessment and current(row).get("operation") == "targets":
        advance(tx, row, checked, reason=problem, run=run["id"])
    if proof and publication == "plan":
        if current(row).get("operation") == "verify_plans":
            advance(tx, row, proof.get("check", "verified"), reason=proof.get("reason", ""), run=run["id"])
        if proof.get("closure") == "stale":
            advance(tx, row, "stale", reason=proof["reason"], run=run["id"])
            return
        if current(row).get("operation") == "close" and proof.get("closed", True):
            advance(tx, row, "closed", run=run["id"])
            tx.event(
                "card.close",
                row["project"],
                card=row["id"],
                phase="closed",
                generation=row["generation"],
                worker=run["worker"],
                plans=proof["plans"],
            )
