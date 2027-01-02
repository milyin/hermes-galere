"""Card commands and state transitions. Workspace evidence stays opaque to this module."""

from __future__ import annotations

import re
from collections import defaultdict, deque

from . import (
    card_names,
    ci,
    forum,
    intake_requirements,
    issue_dependencies,
    loops,
    mergeability,
    ollama_shell,
    protocol,
    steps,
    terminal,
)
from . import pipelines as flow
from .github import canonical, pull_links
from .prompt_templates import FollowUp
from .store import Error, encode

DEPENDENCY_FIELDS = {"dependencies", "require_closed", "merge_evidence"}
RUNNABLE = {"work", "delivery", "report_review", "report_apply"}
STOPS = {"blocked", "stalled", "invalid", "quiet_host"}


def tracking(row):
    return category(row) == "objective"


def reporting(row):
    return category(row) == "report"


def category(row):
    snap = row.get("snapshot") or {}
    return (
        flow.definition(snap).get("input", "task")
        if snap
        else (row.get("selection") or {}).get("input", "task")
    )


def current(row):
    snap = row.get("snapshot") or {}
    return flow.step(snap) if snap else row.get("selection") or {}


def default_pipeline(cfg, kind):
    return cfg["umbrella_pipeline" if kind == "objective" else "default_pipeline"]


def restart_pipeline(row, cfg, *, reopened=False):
    """Resolve the next generation independently of the captured route."""
    selected = row["selection"] or {}
    name = row["pipeline"]
    if not reopened and selected.get("manual", True):
        return name, True
    kind = cfg["pipelines"][name].get("input", "task") if reopened else selected.get("input", "task")
    return default_pipeline(cfg, kind), False


def queued(cfg, name, *, manual=False, target=None, position=None, revise=None):
    """Project a live queue position without copying the graph or its instructions."""
    if name not in cfg["pipelines"]:
        raise FollowUp("project_waiting_pipeline", f"Pipeline {name} has waiting cards.")
    spec = cfg["pipelines"][name]
    pos = position or dict(
        active=name, state=target or spec["entry"], pipelines=cfg["pipelines"], steps=cfg["steps"]
    )
    if revise and not position:
        # Keep the decision's revision route live until dispatch, including
        # handoffs, without changing the card's pipeline for future restarts.
        if spec["states"].get(revise, {}).get("wait") != "delivery":
            raise FollowUp(
                "project_waiting_decision", f"Cards awaiting revision depend on decision {name} / {revise}."
            )
        pos = flow.destination({**pos, "state": revise}, "revise")
    selection = {"input": spec.get("input", "task"), "active": pos["active"], "state": pos["state"]}
    selection["manual"] = manual
    if revise:
        selection["revise"] = revise
    elif target:
        selection["target"] = target
    node = flow.step(pos)
    for key in ("operation", "wait"):
        if key in node:
            selection[key] = node[key]
    return dict(pipeline=name, selection=selection, phase=flow.phase(pos), snapshot=None)


def live_position(row, cfg):
    """The queue reads current settings. A started card owns its definition."""
    if row["snapshot"]:
        return row["snapshot"]
    name = row["pipeline"]
    if name not in cfg["pipelines"]:
        return None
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
    change(tx, row, snapshot=ready, phase=flow.phase(ready))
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


def status_position(row):
    """Capture a cursor before change() replaces it, including changes under the same key."""
    position = row["snapshot"] or row["selection"] or {}
    return position.get("active"), position.get("state"), row["phase"]


def _move_details(row, previous):
    current = status_position(row)
    if current == previous:
        return {}
    pipeline, step, before = previous
    destination, state, after = current
    move = dict(pipeline=pipeline, step=step, destination=destination, state=state)
    if before != after:
        move.update(
            from_status=before.replace("_", " ").capitalize(),
            to_status=after.replace("_", " ").capitalize(),
        )
    return move


def record_move(tx, row, previous, kind, **details):
    """Record a direct change of position without inventing a pipeline outcome."""
    move = _move_details(row, previous)
    # Reconsideration must also wake the planner when the position stays put.
    if move or kind == "plan.reconsider":
        tx.event(kind, row["project"], card=row["id"], generation=row["generation"], **move, **details)


def reselect(tx, project, cfg):
    """Activate a workflow and update every unstarted card in the same transaction."""
    for row in tx.all(
        """SELECT * FROM cards WHERE project=? AND deleted IS NULL
                         AND phase!='closed' AND snapshot IS NULL""",
        project,
    ):
        selected = row["selection"] or {}
        kind = selected.get("input", "task")
        manual = selected.get("manual", True)
        name = row["pipeline"] if manual else default_pipeline(cfg, kind)
        target = selected.get("target")
        if target and name in cfg["pipelines"] and target not in flow.starting_steps(cfg, name):
            saved_pipeline = selected.get("active", row["pipeline"])
            saved_step = selected.get("state", target)
            raise FollowUp(
                "project_waiting_step",
                f"Card {row['name']} is waiting at {saved_pipeline} / {saved_step}. "
                f"The proposed pipeline {name} cannot start it at {target}.",
            )
        fields = queued(cfg, name, manual=manual, target=target, revise=selected.get("revise"))
        if selected and fields["selection"]["input"] != kind:
            raise FollowUp(
                "project_waiting_input", f"The input type changed for pipeline {name} with waiting cards."
            )
        if row["phase"] in {"invalid", "stalled", "blocked"}:
            fields.pop("phase")
        if any(row[key] != value for key, value in fields.items()):
            previous = status_position(row)
            change(tx, row, **fields)
            record_move(tx, row, previous, "pipeline.reselected")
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
        entering = row["phase"] != "blocked"
        change(tx, row, phase="blocked", reason=str(exc), acceptance=None)
        tx.notice(
            "cycle-" + card,
            "configuration",
            "Correct circular subtask links in " + row["title"],
            project=project,
            card=card,
            url=row["source"],
        )
        position = row["snapshot"] or row["selection"] or {}
        tx.event(
            "plan.cycle",
            project,
            card=card,
            generation=row["generation"],
            pipeline=position.get("active"),
            step=position.get("state"),
            target="Blocked" if entering else None,
        )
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
                outcomes[link] = "closed" if task["phase"] == "closed" else "open"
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
        if parent["closed"] or parent["hold"]:
            continue
        assessment = parent.get("plan", {})
        for i, url in enumerate(assessment.get("children", []), 1):
            memberships[url].append((-assessment["priority"], i, parent["id"]))
    return {url: sorted(entries) for url, entries in memberships.items()}


def _priorities(tx, rows):
    """A plan orders its members without making them prerequisites or blocking planning."""
    for row in rows.values():
        row.update(
            closed=row["phase"] == "closed",
            dependencies=[],
            issue_dependencies=row.pop("payload") or {},
            require_closed=row.pop("settings") or [],
            waiting=[],
            effective=row["priority"],
            position=0,
            parents=[],
            run=None,
            run_state=None,
            run_worker=None,
            run_purpose=None,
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
        raise FollowUp("tool_priority")


def stackable(parent):
    return (
        current(parent).get("stackable")
        and not parent.get("merge_retry_wait")
        and (parent["phase"] not in STOPS or ci_blocked(parent))
    )


def ci_blocked(parent):
    return bool(
        parent["phase"] == "blocked"
        and parent.get("ci_block_run")
        and parent["acceptance"]
        and current(parent).get("operation") == "merge"
    )


def _merge_stack_evidence(tx, row):
    snap = row["snapshot"]
    if not (
        row["phase"] in {"blocked", "delivery"}
        and row["acceptance"]
        and current(row).get("operation") == "merge"
    ):
        return {}
    attempt = tx.one(
        """SELECT r.id, r.kind, r.generation, r.result, r.metrics, e.details, e.seq
           FROM events e JOIN runs r ON r.id=e.run
           WHERE e.seq=(SELECT seq FROM events WHERE card=? AND kind='pipeline.transition'
                        ORDER BY seq DESC LIMIT 1)""",
        row["id"],
    )
    if not (
        attempt
        and attempt["kind"] == "merge"
        and attempt["generation"] == row["generation"]
        and attempt["result"] == "blocked"
        and attempt["details"]["step"] == snap["state"]
        and attempt["details"]["pipeline"] == snap["active"]
        and attempt["details"]["revision"] == snap["revision"]
        and attempt["metrics"].get("merge_result") == "retry"
    ):
        return {}
    if row["phase"] == "delivery":
        # A retry starts from the saved evidence until another attempt reports.
        # Pausing the queue supplies no evidence about the delivery.
        attempt = (
            tx.one(
                """SELECT r.id, r.result, r.metrics FROM events e JOIN runs r ON r.id=e.run
               WHERE e.card=? AND e.seq>? AND e.kind='merge.deferred' AND r.kind='merge'
                 AND r.generation=? AND r.result IN ('retry','ci_pending')
               ORDER BY e.seq DESC LIMIT 1""",
                row["id"],
                attempt["seq"],
                row["generation"],
            )
            or attempt
        )
    metrics = attempt["metrics"]
    results = metrics.get("ci", [])
    approved = row["acceptance"].get("pulls", {})
    if results and all(
        p["state"] != "Failed" and p["head"] == approved.get(p["url"], {}).get("head") for p in results
    ):
        unreadable = any(ci.unreadable(p) for p in results)
        if attempt["result"] == "ci_pending":
            if not unreadable:
                return dict(ci_block_run=attempt["id"])
        elif unreadable and metrics.get("ci_unreadable", True):
            # Older runs recorded the exact CI observations without a typed cause.
            return dict(ci_block_run=attempt["id"])
    return dict(merge_retry_wait=True)


def waits_for(child, parent, cfg, require_closed):
    """Apply the same release rule to proposed and installed card dependencies."""
    if parent["hold"]:
        return True
    if parent["closed"]:
        return bool(
            require_closed and parent["source"] and not issue_dependencies.current_targets(cfg, parent)
        )
    if require_closed or not stackable(parent):
        return True
    view = live_position(child, cfg)
    state = flow.step(view) if view else {}
    return bool(
        state.get("requires_closed")
        or (ci_blocked(parent) and not state.get("worker"))
        or (not child["snapshot"] and (child["selection"] or {}).get("passed_prerequisites"))
        or state.get("operation") in {"prerequisites", "close"}
    )


def board(tx, project):
    """Compute effective priority from dependents to prerequisites in one DAG walk."""
    rows = {
        r["id"]: r
        for r in tx.all(
            """SELECT c.*, o.settings, x.settings AS payload FROM cards c
            LEFT JOIN options x ON x.name='issue-dependencies-' || c.id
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
        row.update(_merge_stack_evidence(tx, row))
        issue_dependencies.apply(row, cfg)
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
        if waits_for(child, parent, cfg, parent["id"] in child["require_closed"]):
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
    # A failed intake check can concern an edge rejected by cycle detection.
    # Keep it out of the graph but enforce the wait wherever the board is consumed.
    sources = {r["source"]: r["id"] for r in rows.values() if r["source"]}
    for check in tx.all(
        """SELECT c.id, json_extract(o.settings, '$.pending_check.targets') AS payload
           FROM cards c JOIN options o ON o.name='intake-requirements-' || c.id
           WHERE c.project=? AND c.deleted IS NULL AND c.phase!='closed'
             AND json_extract(o.settings,'$.pending_check.generation')=c.generation
             AND (c.hold='' OR json_extract(o.settings,'$.pending_check.on_resume') IS NULL)
             AND NOT EXISTS (SELECT 1 FROM runs r WHERE r.handled=0
                 AND r.id=json_extract(o.settings,'$.pending_check.after_run'))""",
        project,
    ):
        row = rows[check["id"]]
        targets = [sources.get(ref, ref) for ref in check["payload"]]
        valid = [ref for ref in targets if ref in rows or ref in row["issue_dependencies"]]
        for ref in valid or [row["source"]]:
            if ref not in row["waiting"]:
                row["waiting"].append(ref)
    # Reserving and claiming a verification retry changes the supervisor state only.
    for run in tx.all(
        """SELECT id,card,worker,purpose,
            CASE WHEN json_type(context,'$.pending_check') IS NOT NULL THEN 'verifying' ELSE state END AS state
            FROM runs WHERE project=? AND handled=0""",
        project,
    ):
        if run["card"] in rows:
            rows[run["card"]].update(
                run=run["id"], run_state=run["state"], run_worker=run["worker"], run_purpose=run["purpose"]
            )
    for row in rows.values():
        row["stop"] = row["phase"] if row["phase"] in STOPS else None
        if row["phase"] == "quiet_host":
            row["quiet_host"] = tx.option("quiet-host-" + row["id"])
        snap = row.get("snapshot") or {}
        cursor = snap or row.get("selection") or {}
        row["active_pipeline"] = cursor.get("active", row["pipeline"])
        row["node"] = cursor.get("state")
        row["automatic_pipeline"] = default_pipeline(cfg, category(row))
        if row["phase"] == "stalled":
            visits = loops.read(tx, row)
            if visits.get("paused"):
                row["loop"] = {
                    "position": visits["paused"],
                    "limit": snap["loop_limit"],
                    "path": visits["path"],
                }
        row["eligible"] = row["phase"] in RUNNABLE and available(row)
    return rows


def available(row):
    return bool(
        (not row["snapshot"] or current(row).get("worker"))
        and not (row["run"] or row["hold"] or row["waiting"])
    )


def _closure_requirements(tx, card, required):
    key = "require-closed-" + card
    if required:
        tx.set_option(key, sorted(set(required)))
    else:
        tx.execute("DELETE FROM options WHERE name=?", key)


def source_card(tx, project, source):
    """Canonical GitHub URLs retain the configured repository's spelling, which can change."""
    return tx.one(
        "SELECT id,phase,generation FROM cards WHERE project=? AND source=? COLLATE NOCASE",
        project,
        source,
    )


def _bind_dependencies(tx, row):
    """Replace outstanding URL references atomically when their issue gains a card."""
    source = row["source"]
    matches = tx.all(
        """SELECT c.id, o.settings, issue.key AS original FROM cards c
           JOIN options o ON o.name='issue-dependencies-' || c.id
           JOIN json_each(o.settings) issue ON issue.key=? COLLATE NOCASE
           WHERE c.project=? AND c.deleted IS NULL""",
        source,
        row["project"],
    )
    for match in matches:
        child, issues = match["id"], match["settings"]
        edge = issues.pop(match["original"])
        issue_dependencies.save(tx, child, issues)
        tx.execute("INSERT INTO dependencies VALUES(?,?)", child, row["id"])
        if edge["merge"]:
            required = set(tx.option("require-closed-" + child))
            required.remove(match["original"])
            _closure_requirements(tx, child, required | {row["id"]})
    if matches:
        board(tx, row["project"])  # also rejects cycles through plans and existing cards


def dependency_ids(tx, project, values, field):
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise Error(f"{field} must be an array of card names, IDs or issue URLs")

    ids = []
    cfg = None
    for value in values:
        if value.startswith("https://"):
            cfg = cfg or tx.project(project)["config"]
            url = canonical(cfg, value, "issues")
            owner = source_card(tx, project, url)
            ids.append(owner["id"] if owner else url)
        else:
            ids.append(tx.card(value, project)["id"])
    return ids


def dependencies(tx, row, targets, *, require_closed=..., merge_evidence=...):
    targets = dependency_ids(tx, row["project"], targets, "dependencies")
    if require_closed is ...:
        # Reconciliation preserves a closure requirement until the caller clears
        # it explicitly or removes the dependency.
        saved = tx.option("require-closed-" + row["id"], ())
        required = {issue_dependencies.identity(ref) for ref in saved}
        require_closed = {ref for ref in targets if issue_dependencies.identity(ref) in required}
    else:
        require_closed = dependency_ids(tx, row["project"], require_closed, "require_closed")
        if not set(require_closed).issubset(targets):
            raise Error("require_closed must be a subset of the selected prerequisites")
    evidence = {}
    if merge_evidence is not ...:
        evidence = issue_dependencies.evidence(tx.project(row["project"])["config"], merge_evidence, targets)
    if not set(evidence).issubset(require_closed):
        raise FollowUp("tool_require_closed")
    issue_dependencies.select(tx, row, targets, require_closed, evidence)
    _closure_requirements(tx, row["id"], require_closed)
    tx.execute("DELETE FROM dependencies WHERE card=?", row["id"])
    for target in dict.fromkeys(targets):
        if not target.startswith("https://"):
            tx.execute("INSERT INTO dependencies VALUES(?,?)", row["id"], target)
    board(tx, row["project"])  # reject the entire transaction on a cycle


def create(tx, ident, project, data, *, source=None, kind="task"):
    cfg = tx.project(project)["config"]
    if source:
        existing = source_card(tx, project, source)
        if existing:
            return existing["id"]
    title = data.get("title", "")
    priority = data.get("priority", 0)
    _fields(title, priority)
    refs = links(data.get("links"))
    pipeline = data.get("pipeline") or default_pipeline(cfg, kind)
    if pipeline not in cfg["pipelines"]:
        raise Error("Unknown pipeline")
    spec = cfg["pipelines"][pipeline]
    if spec.get("input") == "objective" and not source:
        raise Error("An umbrella needs an external source.")
    if spec.get("input") == "report":
        raise Error("A report discussion needs an incoming task and report.")
    initial = queued(cfg, pipeline, manual=bool(data.get("pipeline")))
    if source:
        tx.execute("DELETE FROM options WHERE name=?", tombstone(project, source))
    if "name" in data:
        name = card_names.allocate(tx.conn, cfg, data["name"])
    else:
        base = card_names.github_name(cfg, source)
        if not base:
            number = tx.one("SELECT count(*)+1 AS n FROM cards WHERE project=?", project)["n"]
            base = f"local-{number}"
        name = card_names.allocate(tx.conn, cfg, base, generated=True)
    card = ident()
    tx.execute(
        """INSERT INTO cards(id,project,name,title,source,links,priority,pipeline,phase,selection,created,changed)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        card,
        project,
        name,
        title,
        source,
        encode(refs),
        priority,
        pipeline,
        initial["phase"],
        encode(initial["selection"]),
        tx.at,
        tx.at,
    )
    if source:
        _bind_dependencies(tx, tx.card(card))
    if DEPENDENCY_FIELDS.intersection(data):
        dependencies(
            tx,
            tx.card(card),
            data.get("dependencies", []),
            require_closed=data.get("require_closed", []),
            merge_evidence=data.get("merge_evidence", ...),
        )
    tx.event("card.created", project, card=card, pipeline=pipeline, priority=priority)
    if "wait" in initial["selection"]:
        ask_approval(tx, tx.card(card))
    return card


def feedback(tx, row):
    """Only tagged findings and classified failures can enter the next Worker message."""
    return tx.option("worker-feedback-" + row["id"], {})


def attention(row):
    return row["phase"] in {"approval", "report_decision"} or (
        row["phase"] == "blocked" and bool(row["links"].get("question"))
    )


def ci_choice(row):
    return row["phase"] in {"approval", "delivery"} and bool(row["source"]) and any(pull_links(row["links"]))


def blocked_merge(row):
    return row["phase"] == "blocked" and current(row).get("operation") == "merge"


def change(tx, row, *, feedback=None, **fields):
    for key in fields:
        if key not in {
            "priority",
            "phase",
            "hold",
            "links",
            "title",
            "name",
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
    # Stats uses changed as the closure time. Editing metadata must not extend a closed card's life.
    if row["phase"] != "closed" or "phase" in fields:
        clause += ",changed=?"
        values.append(tx.at)
    tx.execute("UPDATE cards SET " + clause + " WHERE id=?", *values, row["id"])
    if "generation" in fields or fields.get("phase") == "closed":
        tx.execute("DELETE FROM options WHERE name=?", "review-findings-" + row["id"])
    if "reason" in fields or fields.get("phase") == "closed":
        key = "worker-feedback-" + row["id"]
        if feedback and fields.get("phase") != "closed":
            tx.set_option(key, feedback)
        else:
            tx.execute("DELETE FROM options WHERE name=?", key)
    if "snapshot" in fields:
        tx.release(row["snapshot"], fields["snapshot"])
    if row["phase"] == "stalled" and fields.get("phase", "stalled") != "stalled":
        key = "rejection-" + row["id"]
        tx.execute("DELETE FROM options WHERE name=?", key)
        forum.resolved(tx, key, "The card left the rejected step.")
    if row["phase"] == "quiet_host" and "phase" in fields and fields["phase"] != "quiet_host":
        tx.execute("DELETE FROM options WHERE name=?", "quiet-host-" + row["id"])
    if row["phase"] == "approval" and ("phase" in fields or "links" in fields):
        tx.execute("DELETE FROM options WHERE name=?", "ci-" + row["id"])
    if "phase" in fields or "generation" in fields or ("links" in fields and fields["links"] != row["links"]):
        tx.execute("DELETE FROM options WHERE name=?", "read-" + row["id"])
        # A rework round can reuse both the generation and every delivery URL.
        updated = row | fields
        if attention(row) or ci_choice(row) or attention(updated) or ci_choice(updated):
            key = "decision-revision-" + row["id"]
            tx.set_option(key, tx.option(key, 0) + 1)
    if (
        "generation" in fields
        or fields.get("phase") == "closed"
        or ("links" in fields and set(pull_links(fields["links"])) != set(pull_links(row["links"])))
        or ("phase" in fields and steps.has(current(row | fields), "delivery", "review"))
    ):
        tx.execute(
            "DELETE FROM options WHERE name IN (?,?)", "ignore-ci-" + row["id"], "dormant-suites-" + row["id"]
        )
    if row["phase"] == "delivery" and "phase" in fields:
        tx.execute("DELETE FROM options WHERE name=?", "ci-after-" + row["id"])
    row.update(fields)
    if fields.get("source"):
        _bind_dependencies(tx, row)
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


def _restart_review(tx, row, pending):
    """Keep only a reference to the original publication, never the old decision."""
    key = "restart-review-" + row["id"]
    prior = tx.option(key, {})
    tx.execute("DELETE FROM options WHERE name IN (?,?)", key, "restart-publications-" + row["id"])
    # The operator can change workflows to add review. A task restart discards
    # the old decision, but cannot release a pending recovery.
    if not pending or pending["selection"]["input"] != "task":
        tx.execute("DELETE FROM options WHERE name=?", "delivery-recovery-" + row["id"])
    if not (
        row["source"]
        and pending
        and pending["selection"].get("target")
        and pending["selection"]["input"] == "task"
    ):
        return
    author = tx.one(
        """SELECT id FROM runs WHERE card=? AND generation=? AND state='finished'
           AND purpose!='dialogue' AND json_extract(metrics,'$.published')='delivery'
           ORDER BY rowid DESC LIMIT 1""",
        row["id"],
        row["generation"],
    )
    refs = {k: v for k, v in row["links"].items() if re.fullmatch(r"delivery(?:-\d+)?", k)}
    tx.set_option(
        key,
        dict(
            generation=row["generation"] + 1,
            source=row["source"],
            run=author["id"] if author else prior.get("run"),
            links=refs or prior.get("links", {}),
        ),
    )


def _reset(tx, row, pending):
    forget_conflict(tx, row)
    _restart_review(tx, row, pending)
    if pending and row["source"]:
        intake_requirements.restart(tx, row)
    tx.execute("DELETE FROM options WHERE name=?", "scope-review-" + row["id"])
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
        **(pending or dict(phase="work", snapshot=None, selection=None)),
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
    spec = queued(cfg, pipeline)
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


def enter(tx, row, snap, *, reason="", links=None, approval=None, run=None, feedback=None):
    """Expose the current state to existing board, notice and recovery consumers."""
    previous = current(row)
    if steps.has(previous, "review"):
        tx.execute("DELETE FROM options WHERE name=?", "scope-review-" + row["id"])
    state = flow.step(snap)
    if reason and feedback is None:
        # Automatic invalidations have an operator diagnostic, never Worker-authored findings.
        feedback = {"reassess": True} if tracking(row) else {"approval_changed": True}
    if not row["snapshot"]:
        # Automatic gates may advance while all slots are occupied. Until
        # admission their result is a preview under the current settings.
        cfg = tx.project(row["project"])["config"]
        selected = row["selection"] or {}
        pending = queued(
            cfg,
            row["pipeline"],
            manual=selected.get("manual", True),
            target=selected.get("target"),
            position=snap,
            revise=selected["state"] if previous.get("wait") == "delivery" else selected.get("revise"),
        )
        if previous.get("operation") == "prerequisites" or previous.get("passed_prerequisites"):
            pending["selection"]["passed_prerequisites"] = True
        change(tx, row, **pending, reason=reason, acceptance=None, feedback=feedback)
        if "wait" in state:
            ask_approval(tx, row)
        return
    phase = flow.phase(snap)
    refs = dict(row["links"] if links is None else links)
    if phase == "approval" or steps.has(state, "delivery", "report", "review", "assessment", "findings"):
        tx.execute("DELETE FROM options WHERE name=?", "review-findings-" + row["id"])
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
    if "wait" in state or steps.has(state, "delivery", "report"):
        forget_conflict(tx, row)
    if "wait" in state or steps.has(
        state, "delivery", "report", "review", "proposal", "assessment", "findings"
    ):
        approval = None
    change(
        tx,
        row,
        snapshot=snap,
        phase=phase,
        links=refs,
        purpose="task",
        acceptance=approval,
        failures=0,
        reason=reason,
        feedback=feedback,
    )
    if "wait" in state:
        author = previous.get("worker")
        if not author and run:
            author = tx.run(run)["worker"]
        ask_approval(tx, row, author)


def forget_conflict(tx, row):
    tx.execute("DELETE FROM options WHERE name=?", "conflict-approval-" + row["id"])


def latest_publication(tx, card, generation, *, include_review=True):
    """A repeated review needs the delivery or report that preceded the first attempt."""
    latest = tx.one(
        """SELECT metrics FROM runs WHERE card=? AND generation=? AND state='finished'
           AND purpose!='dialogue' AND json_extract(metrics,'$.published') IN ('delivery','report',?)
           ORDER BY rowid DESC LIMIT 1""",
        card,
        generation,
        "review" if include_review else None,
    )
    return latest["metrics"] if latest else {}


def conflict_review(tx, row):
    """Offer the exception only for the republished set and the PR returned by Git."""
    conflict = tx.option("conflict-approval-" + row["id"])
    if not conflict:
        return
    receipt = latest_publication(tx, row["id"], row["generation"])
    heads = receipt.get("delivery_heads", {})
    retry = receipt.get("conflict_retry")
    if (
        retry
        and row["purpose"] == "resend"
        and retry["run"] == conflict["run"]
        and retry["pipeline"] == row["snapshot"]["active"]
        and retry["step"] == row["snapshot"]["state"]
    ):
        heads = retry["heads"]
    pulls = conflict["evidence"]["pulls"]
    if heads.keys() == pulls.keys() and all(
        heads[url] == record["head"] or url == conflict["url"] for url, record in pulls.items()
    ):
        return dict(conflict, heads=heads)


def fresh_publications(tx, row):
    """After rework, prior reviews and operator comments cannot approve a fix."""
    tx.set_option(
        "restart-publications-" + row["id"],
        dict(generation=row["generation"], pulls=[], existing=[]),
    )


def return_delivery(tx, row, conflict):
    """Follow the decision's revision route without simulating operator feedback."""
    reason = conflict["reason"]
    advance(
        tx,
        row,
        "revise",
        reason=reason,
        automatic=True,
        initiator=tx.actor,
        feedback={"rework": conflict["rework"]},
    )
    fresh_publications(tx, row)
    key = "delivery-recovery-" + row["id"]
    if tx.option(key):
        # The returned revision cannot authorize the next correction.
        tx.set_option(key, {"observations": {}})
    tx.event("approval.invalidated", row["project"], card=row["id"], reason=reason)


def quiet_host_run(tx, row):
    """Offer the operator the same choice the captured Worker result allowed."""
    snap = row["snapshot"]
    if (
        row["phase"] != "blocked"
        or row["hold"]
        or row["links"].get("question")
        or not snap
        or not current(row).get("worker")
    ):
        return None
    # A cycle can replace a Worker block without changing the step or phase.
    event = tx.one(
        """SELECT run,details FROM events WHERE card=? AND kind IN ('pipeline.transition','plan.cycle')
           ORDER BY seq DESC LIMIT 1""",
        row["id"],
    )
    if not event or not event["run"]:
        return None
    details = event["details"]
    choices = protocol.contract(snap, external=bool(row["source"]))
    if (
        details.get("generation") == row["generation"]
        and details.get("revision") == snap["revision"]
        and details.get("pipeline") == snap["active"]
        and details.get("step") == snap["state"]
        and choices.get(details.get("result"), {}).get("quiet_host")
    ):
        return event["run"]
    return None


def _wait_for_host(tx, row, limits, run=None):
    # Give the outgoing turn time to release the host before measuring.
    wait = dict(limits=limits, after=tx.at + 60)
    tx.set_option("quiet-host-" + row["id"], wait)
    tx.event("host.wait", row["project"], card=row["id"], run=run, **wait)


def advance(
    tx,
    row,
    result,
    *,
    links=None,
    reason="",
    run=None,
    automatic=False,
    quiet_host=None,
    initiator=None,
    feedback=None,
):
    """The single routing rule for Workers, operations and verified events."""
    snap = live_position(row, tx.project(row["project"])["config"])
    new = flow.destination(snap, result)
    route = flow.step(snap)["on"][result]
    if "wait" in flow.step(snap) and result == "revise" and not automatic:
        # A verified operator correction is new input. A stale publication
        # can also send the card backwards without any such intervention.
        loops.reset(tx, row["id"])
    if route.get("wait") == "event":
        if reason and row["reason"] != reason:
            change(tx, row, reason=reason, feedback=feedback)
            tx.event(
                "pipeline.wait",
                row["project"],
                generation=row["generation"],
                card=row["id"],
                run=run,
                pipeline=snap["active"],
                step=snap["state"],
                revision=snap["revision"],
                result=result,
                reason=reason,
            )
        return
    target = None
    if route.get("complete"):
        target = "Complete"
    elif route.get("wait"):
        target = "Wait for quiet host" if quiet_host else "Wait for resolution"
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
        target=target,
        generation=row["generation"],
        **({"initiator": initiator} if initiator else {}),
    )
    if route.get("complete"):
        finish(tx, row)
    elif route.get("wait") == "resolution":
        refs = links or row["links"]
        phase = "quiet_host" if quiet_host else "blocked"
        change(tx, row, phase=phase, links=refs, reason=reason, failures=0, purpose="task", feedback=feedback)
        if quiet_host:
            _wait_for_host(tx, row, quiet_host, run)
        elif refs.get("question"):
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
        if feedback and "rework" in feedback and steps.has(flow.step(new), "delivery"):
            mergeability.record(tx, row["project"], feedback["rework"])
        node = flow.step(snap)
        if "worker" in node:
            keep = not steps.has(node, "plan") or steps.publication(node, result) == "plan"
        else:
            keep = result not in {"revise", "decline", "stale", "invalid"}
        enter(
            tx,
            row,
            new,
            links=links,
            reason=reason,
            approval=row["acceptance"] if keep else None,
            run=run,
            feedback=feedback,
        )


def settle(tx, project, *, before_advance, updating_plans=False):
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
            and (op == "close" or steps.has(node, "assessment", "findings") or "wait" in node)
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
            result = "done" if op == "subtasks" else "satisfied"
            # A correction reroutes this card. A pending check must leave
            # the transaction before the scheduler can inspect Git.
            decision = before_advance(tx, row, result)
            if decision is False:
                break
            if decision is not True:
                return decision
            advance(tx, row, result, reason=row["reason"], feedback=feedback(tx, row))
            op = current(row).get("operation")
            if op in {"subtasks", "prerequisites"} and row["dependencies"]:
                row = board(tx, project)[row["id"]]


def reject_evidence(tx, row, reason, *, before_enter=None):
    """An invalidated precondition has no Worker reply. Use the actual check's route."""
    snap = row["snapshot"]
    positions = [
        flow.destination(snap, k)
        for k, kind in steps.publications(current(row)).items()
        if steps.duty(kind) in {"proposal", "plan", "assessment", "findings"}
    ]
    if not positions:
        raise Error("Missing check for a changed precondition.")
    dest = positions[0]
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
    if before_enter:
        decision = before_enter(dest)
        if decision is not True:
            return decision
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


def discuss(tx, row, *, feedback=None, reason=""):
    refs = dict(row["links"])
    if feedback:
        refs["feedback"] = feedback
    if not feedback and steps.has(current(row), "proposal", "plan"):
        reject_evidence(tx, row, reason)
    else:
        advance(tx, row, "revise" if feedback else "stale", links=refs, reason=reason)


def _return_to_plan_step(tx, row, snap, target, reason):
    """Keep the original positions when reconsideration bypasses advance()."""
    previous = status_position(row)
    enter(tx, row, {**snap, "state": target}, reason=reason)
    record_move(tx, row, previous, "plan.reconsider", reason=reason)


def wait_again(tx, row, reason):
    snap = live_position(row, tx.project(row["project"])["config"])
    pipeline = flow.definition(snap)
    target = flow.state_for(pipeline, operation="subtasks") or pipeline["entry"]
    view = plan(tx, row)
    view["candidate"] = None
    tx.set_option("plan-" + row["id"], view)
    _return_to_plan_step(tx, row, snap, target, reason)


def reconsider(tx, row, reason):
    """Invalidate a signed assessment when the underlying scope has changed."""
    plan_data = plan(tx, row)
    plan_data.pop("candidate", None)
    tx.set_option("plan-" + row["id"], plan_data)
    snap = live_position(row, tx.project(row["project"])["config"])
    step = current(row)
    if step.get("wait") == "objective" or step.get("operation") == "close":
        advance(tx, row, "stale", reason=reason)
        # Wake the planner. The transition already records the change of step.
        tx.event("plan.reconsider", row["project"], card=row["id"], reason=reason)
    elif steps.has(step, "findings"):
        reject_evidence(tx, row, reason)
    else:
        _return_to_plan_step(tx, row, snap, flow.definition(snap)["entry"], reason)


def _repair(tx, row, cfg, name):
    """Return a workflow to route, or restore a protected review in place."""
    if row["phase"] not in {"invalid", "stalled"}:
        raise Error("Only interrupted pipelines can be repaired")
    if name not in cfg["pipelines"]:
        raise FollowUp("tool_pipeline", "Unknown replacement pipeline.")
    snap = row["snapshot"]
    kind = category(row)
    if kind != "report" and cfg["pipelines"][name].get("input", "task") != kind:
        raise Error("Repair requires a compatible destination pipeline.")
    if not snap:
        # Repairing an invalid entry before admission still leaves the card
        # on the live queue. Changes before the first reservation must apply.
        pending = queued(cfg, name, manual=True)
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
    change(tx, row, snapshot=updated, phase=flow.phase(updated), failures=0, reason="")
    tx.event("card.repair", project, card=row["id"], worker=current(row).get("worker"), phase=row["phase"])
    return None


def command(tx, project, card, action, data=None, *, reopened=False):
    """One path for operator and Staff actions. Caller enforces actor capabilities."""
    from . import runs

    data = data or {}
    row = tx.card(card, project)
    card = row["id"]
    cfg = tx.project(project)["config"]
    if action in {"park", "restart", "delete", "terminate", "release"} and terminal.attached(tx, row):
        raise Error(terminal.BUSY)
    active = tx.one("SELECT * FROM runs WHERE card=? AND handled=0", card)
    if action in {"park", "restart", "delete"}:
        if active:
            runs.cancel(tx, active, action)
        ollama_shell.check_cleanup(tx, project, card)
    elif active and action not in {"take", "edit", "dependencies", "terminate"}:
        raise FollowUp("tool_wait_turn")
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
    rejection = tx.option("rejection-" + card) if row["phase"] == "stalled" else None
    if rejection and action in {"retry", "route", "repair"} and tx.actor != "operator":
        raise Error("Only the operator can resume work after a provider rejection.")
    if action in {"retry", "route", "repair", "release"}:
        loops.reset(tx, row["id"])
    if action in {"route", "repair"} or (action == "edit" and "links" in data):
        forget_conflict(tx, row)
    previous = status_position(row)
    route_move = {}
    if action == "edit":
        title = data.get("title", row["title"])
        priority = data.get("priority", row["priority"])
        _fields(title, priority)
        selected = row["selection"] or {}
        kind = "objective" if tracking(row) else "task"
        manual = bool(data["pipeline"]) if "pipeline" in data else selected.get("manual", True)
        pipeline = data.get("pipeline", row["pipeline"]) or default_pipeline(cfg, kind)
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
            pipeline != row["pipeline"]
            or manual != selected.get("manual", True)
            or selected.get("target")
            or selected.get("revise")
        ):
            if not row["snapshot"] and row["phase"] != "closed":
                if cfg["pipelines"][pipeline].get("input", "task") != kind:
                    raise Error("Choose an umbrella pipeline to keep this card’s goal and required tasks.")
                fields = queued(cfg, pipeline, manual=manual)
            else:
                fields = {
                    "pipeline": pipeline,
                    "selection": {"manual": manual, "input": kind},
                }
        if "name" in data and data["name"] != row["name"]:
            fields["name"] = card_names.allocate(tx.conn, cfg, data["name"], current=card)
        change(tx, row, title=title, priority=priority, links=refs, **fields)
        if "selection" in fields and not row["snapshot"] and row["phase"] != "closed":
            record_move(tx, row, previous, "pipeline.reselected")
            if row["phase"] == "approval":
                ask_approval(tx, row)
        if DEPENDENCY_FIELDS.intersection(data):
            targets = data.get("dependencies")
            if "dependencies" not in data:
                targets = [
                    e["prerequisite"]
                    for e in tx.all("SELECT prerequisite FROM dependencies WHERE card=?", card)
                ] + list(tx.option(issue_dependencies.key(card), {}))
            dependencies(
                tx,
                row,
                targets,
                require_closed=data.get("require_closed", ...),
                merge_evidence=data.get("merge_evidence", ...),
            )
    elif action == "dependencies":
        dependencies(
            tx,
            row,
            data.get("dependencies"),
            require_closed=data.get("require_closed", ...),
            merge_evidence=data.get("merge_evidence", ...),
        )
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
            raise Error("A closed card already released its local checkouts")
        tx.execute("DELETE FROM messages WHERE card=?", card)
        change(tx, row, hold="parked")
        cleanup(tx, row)
    elif action == "unpark":
        if row["hold"] != "parked":
            raise Error("This card is not parked")
        change(tx, row, hold="")
        tx.clear("disk-" + card)
    elif action == "restart":
        name, manual = restart_pipeline(row, cfg, reopened=reopened)
        if name not in cfg["pipelines"]:
            raise Error("Select an existing pipeline before restarting")
        if cfg["pipelines"][name].get("input") == "report":
            raise Error("Choose an original entry pipeline before restarting a report.")
        target = data.get("step")
        if "step" in data and (
            data.get("pipeline", name) != name
            or not isinstance(target, str)
            or target not in flow.starting_steps(cfg, name)
        ):
            raise Error("Choose a starting step in the latest pipeline. Refresh the card and try again.")
        recovery = tx.option("delivery-recovery-" + card)
        if target and recovery and not recovery.get("heads"):
            step = steps.bind(cfg["pipelines"][name]["states"][target], cfg["steps"])
            if steps.has(step, "review"):
                raise Error("Restart at development for a new Developer handoff before review.")
        # Cleanup runs after cancellation. Repeated restarts before it runs
        # still refer to the same original workspace.
        if not tx.option("restart-" + card):
            tx.set_option(
                "restart-" + card,
                dict(generation=row["generation"], repositories=[r["name"] for r in cfg["resources"]]),
            )
        _reset(tx, row, queued(cfg, name, manual=manual, target=target))
        tx.execute("UPDATE notices SET resolved=? WHERE card=? AND resolved IS NULL", tx.at, card)
        if "wait" in current(row):
            ask_approval(tx, row)
    elif action == "delete":
        if row["source"]:
            tx.set_option(tombstone(project, row["source"]), {"at": tx.at, "card": row["id"]})
        _reset(tx, row, None)
        _closure_requirements(tx, card, ())
        issue_dependencies.save(tx, card, {})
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
        runs.cancel(tx, active, action)
    elif action == "quiet_host":
        run = quiet_host_run(tx, row)
        if not run or run != data.get("run"):
            raise Error("Refresh the card and choose a blocked Worker result without an operator question.")
        limits = protocol.quiet_host_limits(data.get("limits"))
        change(tx, row, phase="quiet_host")
        _wait_for_host(tx, row, limits)
        return card
    elif action == "retry":
        if row["phase"] not in STOPS:
            raise Error("This step is not waiting for a retry")
        # A manual resend resets the budget, but still owes the same correction.
        saved = feedback(tx, row) if rejection or row["purpose"] == "resend" else None
        change(
            tx,
            row,
            phase=flow.phase(live_position(row, cfg)),
            failures=0,
            feedback=saved,
            reason=rejection["reason"] if rejection else "",
        )
    elif action in {"route", "repair"}:
        if action == "repair":
            snap = _repair(tx, row, cfg, data.get("pipeline", row["pipeline"]))
            if snap is None:
                return card
        else:
            snap = live_position(row, cfg)
        if not snap:
            raise FollowUp("tool_pipeline")
        if reporting(row):
            raise FollowUp("tool_report")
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
                or steps.has(spec["states"][state], "plan")
            ):
                raise FollowUp("tool_step")
            if row["snapshot"]:
                enter(tx, row, {**snap, "state": state})
            else:
                change(
                    tx,
                    row,
                    **queued(
                        cfg,
                        snap["active"],
                        manual=True,
                        target=state if worker or explicit else None,
                    ),
                    reason="",
                )
                if "wait" in current(row):
                    ask_approval(tx, row)
            if action == "route":
                # Only a direct route needs a mark. Decision and planning
                # routes above already journal their own transitions.
                route_move = _move_details(row, previous)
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
        if data.get("delivery"):
            # Queue preflight now rechecks the approved heads and fresh publications.
            tx.execute("DELETE FROM options WHERE name=?", "delivery-recovery-" + card)
        # Keep the verified role, never the proof or the operator's login.
        advance(
            tx,
            row,
            "approve_local" if local else "approve",
            links=refs,
            initiator="operator" if proof.get("operator") else None,
        )
        if current(row).get("operation") == "prerequisites" and not board(tx, project)[card]["waiting"]:
            advance(tx, row, "satisfied")
    elif action == "close":
        if row["phase"] != "verify" or not row["acceptance"] or board(tx, project)[card]["waiting"]:
            raise Error("Verify agreement, delivery and prerequisites first")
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
        step=(row["snapshot"] or row["selection"] or {}).get("state"),
        hold=row["hold"],
        generation=row["generation"],
        **({"target_run": active["id"]} if action == "terminate" else {}),
        **({"move": route_move} if route_move else {}),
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


def transition(tx, row, run, result, *, proof=None, assessment=None, delivery_heads=None):
    """Apply the validated result to the captured state, preserving source and sessions."""
    status = result["status"]
    refs = result.get("links", row["links"])
    node = current(row)
    publication = steps.publication(node, status)
    if publication in {"delivery", "report"}:
        tx.execute("DELETE FROM options WHERE name=?", "restart-review-" + row["id"])
        key = "delivery-recovery-" + row["id"]
        if tx.option(key):
            if publication == "delivery":
                if not delivery_heads or delivery_heads != result.get("delivery_heads"):
                    raise Error("A new Developer handoff must verify the current PR heads.")
                tx.set_option(key, {"heads": delivery_heads})
                fresh_publications(tx, row)
            else:
                tx.execute("DELETE FROM options WHERE name=?", key)
    protocol.check_report_source(publication, row["source"])
    if publication in {"review", "findings"}:
        # The completed run drops its private context. Only the inputs to this
        # review can be needed again across intervening steps before approval.
        findings = protocol.turn_feedback(run["context"]).get("findings")
        if findings:
            tx.set_option("review-findings-" + row["id"], dict(run=run["id"], findings=findings))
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
    advance(
        tx,
        row,
        status,
        links=refs,
        reason=result.get("reason", ""),
        feedback={"findings": result["reason"]} if result.get("reason") else {},
        run=run["id"],
        quiet_host=result.get("quiet_host"),
    )
    # Follow the configured outcome even when the publication adds more
    # tasks. Only an independent goal review needs all tasks to be finished.
    if assessment and checked == "incomplete" and steps.has(current(row), "findings"):
        wait_again(tx, row, problem)
    if proof and publication == "plan" and current(row).get("operation") == "close":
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
