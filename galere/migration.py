"""Translate pre-graph cards and replies. New runs never infer a signal from links."""

from __future__ import annotations

from . import cards, protocol
from . import pipelines as flow
from .github import report_only
from .store import Error, encode


def migrate_cards(tx, project, old, cfg):
    """Update cursors only. Do not clear decisions, sessions or holds."""
    # A running v1 supervisor must finish with its historical instructions.
    # Convert its cursor to a v2 snapshot. Future starts use the v3 library.
    original = flow.legacy(old)
    cfg = {**cfg, "pipelines": original["pipelines"], "signals": original["signals"]}
    mapping = {n: cfg["umbrella_pipeline"] for n, p in old.get("pipelines", {}).items() if p.get("tracking")}
    roles = {n: w["role"] for n, w in old["workers"].items()}
    retired = {n for n, r in roles.items() if r == "QA"}
    roles.update({n: w["role"] for n, w in cfg["workers"].items()})
    reviewer = cfg["pipelines"][cfg["umbrella_pipeline"]]["states"]["review"]["worker"]
    report = next(n for n, p in cfg["pipelines"].items() if p.get("input") == "report")
    for row in tx.all("SELECT * FROM cards WHERE project=? AND deleted IS NULL", project):
        legacy = row["snapshot"] or {}
        if "active" in legacy:
            continue
        name = mapping.get(row["pipeline"], row["pipeline"])
        if row["phase"] == "closed" or not legacy:
            if row["pipeline"] != name:
                tx.execute("UPDATE cards SET pipeline=? WHERE id=?", name, row["id"])
            continue
        phase = row["phase"]
        if legacy.get("tracking"):
            snap = flow.capture(cfg, cfg["umbrella_pipeline"])
            if phase in {"approval", "verify"}:
                snap["state"] = "decision" if phase == "approval" else "verify"
                old_review(tx, row)
            elif phase in {"work", "stalled", "invalid", "blocked"}:
                snap["state"] = "review" if row["step"] else "assess"
        else:
            # Settings might have changed since this generation was pinned.
            steps = [reviewer if n in retired else n for n in legacy["steps"]]
            template = flow.delivery(steps, legacy["delivery"], roles, report)
            # A v1 turn already in progress can request rework even as a
            # Developer or a custom Worker. Preserve that reply's destination
            # in its captured graph without changing future project defaults.
            if row["step"] < len(steps) and tx.one(
                """SELECT 1 FROM runs WHERE card=? AND generation=? AND handled=0
                AND state!='reserved' AND purpose!='dialogue' AND json_type(context,'$.contract') IS NULL""",
                row["id"],
                row["generation"],
            ):
                state = list(template["states"].values())[row["step"]]
                start = flow.state_for(template, assignment="develop") or template["entry"]
                state["on"].setdefault("decline", flow.to(start))
            agent = legacy.get("report_worker") or legacy.get("report_to")
            pipes = {**cfg["pipelines"], name: template}
            if agent:
                pipes[report] = flow.discussion(agent)
            snap = flow.capture({**cfg, "pipelines": pipes}, name)
            investigation = legacy.get("report_worker") or (
                phase in ("approval", "work")
                and row["step"] > 0
                and not row["acceptance"]
                and row["source"]
                and report_only(row["links"])
                and tx.one(
                    """SELECT 1 FROM runs WHERE card=? AND generation=? AND
                    json_extract(config,'$.role')='Developer' AND result='ready' AND state='finished'""",
                    row["id"],
                    row["generation"],
                )
            )
            if investigation:
                snap["pipelines"][report] = pipes[report]
                state = (
                    "decision" if phase == "report_decision" else "apply" if row["acceptance"] else "propose"
                )
                snap.update(active=report, state=state)
                if phase in {"approval", "work"}:
                    phase = flow.phase(snap)
                    tx.clear("approval-" + row["id"])
            elif phase == "approval":
                snap["state"] = "decision"
            elif phase == "verify":
                snap["state"] = "verify"
            elif phase == "delivery" or row["acceptance"]:
                snap["state"] = "merge"
                if phase == "delivery" and not tx.one(
                    "SELECT 1 FROM runs WHERE card=? AND handled=0", row["id"]
                ):
                    snap["state"], phase = "check", "prerequisites"
            else:
                snap["state"] = list(template["states"])[min(row["step"], len(steps) - 1)]
        tx.execute(
            "UPDATE cards SET pipeline=?,snapshot=?,step=?,phase=? WHERE id=?",
            name,
            encode(snap),
            flow.number(snap),
            phase,
            row["id"],
        )
        tx.event(
            "pipeline.migrated",
            project,
            card=row["id"],
            previous=row["pipeline"],
            pipeline=snap["active"],
            step=snap["state"],
            generation=row["generation"],
        )
    prepare_reservations(tx, project)
    if any(j["enabled"] and roles.get(j["agent"]) == "QA" for j in old["schedules"].values()):
        tx.notice(
            "migrated-" + project,
            "configuration",
            "The Architect now checks integrations. Review its schedule after retiring the separate checks.",
            project=project,
        )


def old_review(tx, row):
    tx.set_option(
        "review-" + row["id"],
        {
            "legacy": True,
            "url": row["links"].get("report"),
            "candidate": tx.option("plan-" + row["id"], {}).get("candidate"),
        },
    )


def prepare_reservations(tx, project):
    """Only unclaimed reservations can safely start under the new instructions."""
    from .scheduler import operation_path

    for run in tx.all(
        """SELECT * FROM runs WHERE project=? AND state='reserved' AND handled=0
                       AND kind='worker' AND purpose!='dialogue'""",
        project,
    ):
        context, agent = run["context"], run["config"]
        if "contract" in context:
            continue
        if agent["role"] == "QA":
            # No external work has begun. Allow a fresh reservation under the
            # independently configured Reviewer, without relabeling this identity.
            tx.execute(
                "UPDATE runs SET handled=1,state='cancelled',finish=?,cancel='upgrade' WHERE id=?",
                tx.at,
                run["id"],
            )
            if run["job"]:
                tx.execute(
                    "UPDATE occurrences SET outcome='cancelled',reason='upgrade' WHERE run=?", run["id"]
                )
            continue
        if run["card"]:
            snap = tx.card(run["card"])["snapshot"]
            state = flow.step(snap)
            context.update(
                contract=protocol.contract(snap, external=bool(context.get("source"))),
                operations={k: operation_path(snap, k) for k in state["on"]},
            )
            agent.update(
                pipeline=snap["active"],
                step=snap["state"],
                graph_revision=snap["revision"],
                assignment=state.get("assignment", "task"),
                attempt=1,
                report_results=flow.report_results(snap),
            )
            if agent["assignment"] == "assess":
                card = cards.board(tx, project)[run["card"]]
                context["assessment"] = {"plan": cards.plan(tx, card), "subtasks": card["subtasks"]}
        else:
            context["contract"] = protocol.schedule()
        tx.execute("UPDATE runs SET config=?,context=? WHERE id=?", encode(agent), encode(context), run["id"])


def old_reply(raw, run):
    """A supervisor started on v1 can finish after the new code was installed."""
    reply = protocol._parse(raw)
    if not isinstance(reply, dict) or reply.get("request") != run["request"]:
        raise Error("Result does not identify this request")
    cfg = run["config"]
    status = reply.get("status")
    stage = cfg.get("report_stage")
    allowed = {"blocked", "approved" if cfg["role"] == "Reviewer" else "ready", "changes_requested"}
    if not run["card"] or stage:
        allowed = {"ready", "blocked"} | ({"changes_requested"} if stage == "apply" else set())
    if not isinstance(status, str) or status not in allowed:
        raise Error("Unexpected verdict")
    before = run["context"].get("links", {})
    if "links" in reply:
        if not run["card"] and reply["links"] == {}:
            reply.pop("links")
        else:
            refs = cards.links(reply["links"])
            if before.get("task") and before["task"] != refs.get("task"):
                raise Error("Missing original task")
    refs = reply.get("links", before)
    if stage and any(
        refs.get(k) != before[k]
        for k in ("task", "report", "proposal", "approval")
        if k in before and not (k == "proposal" and stage == "review")
    ):
        raise Error("Keep the original report and decision links")
    if (
        stage == "review"
        and status == "ready"
        and (not refs.get("proposal") or refs["proposal"] == before.get("proposal"))
    ):
        raise Error("Provide a new proposal comment for the operator")
    if stage == "apply" and status == "ready" and not refs.get("plan"):
        raise Error("Include the updated plan comment link")
    if (
        run["context"].get("verification")
        and status != "blocked"
        and (
            refs.get("plan") != before.get("plan") or not refs.get("report") or refs["report"] == refs["plan"]
        )
    ):
        raise Error("Include the current plan and independent review")
    if any(
        not isinstance(reply.get(k, ""), str) or len(reply.get(k, "")) > 4096 for k in ("memory", "reason")
    ):
        raise Error("Invalid reason or memory")
    if status == "blocked" and not reply.get("reason", "").strip():
        raise Error("Blocked result needs a reason")
    if status == "approved" or (cfg.get("role") == "QA" and status == "ready" and run["card"]):
        reply["status"] = "accept"
    elif status == "changes_requested":
        reply["status"] = "stale" if cfg.get("report_stage") == "apply" else "decline"
    elif (
        run["card"]
        and run["context"].get("source")
        and cfg.get("role") == "Developer"
        and status == "ready"
        and report_only(reply.get("links", {}))
    ):
        reply["status"] = "report"
    return reply


def prepare_cards(tx, project, cfg, version, *, legacy=False):
    """Distinguish old eager snapshots from cards that have actually started."""
    for row in tx.all(
        """SELECT * FROM cards WHERE project=? AND deleted IS NULL
                         AND phase!='closed' AND snapshot IS NOT NULL""",
        project,
    ):
        snap = row["snapshot"]
        if "prepared" in snap:
            continue
        if (
            # Pre-graph cards lack reliable run history. Only the initial
            # umbrella wait is unambiguously still at intake in that format.
            (not legacy or row["phase"] == "tracking")
            and row["phase"] in {"tracking", "prerequisites", "work", "approval"}
            and not row["acceptance"]
            and not cards.reporting(row)
            and row["pipeline"] in cfg["pipelines"]
            and not tx.one(
                "SELECT 1 FROM runs WHERE card=? AND generation=? LIMIT 1", row["id"], row["generation"]
            )
        ):
            # Older releases captured an umbrella on intake and ordinary
            # cards on restart, even if they had never had a turn.
            if cards.tracking(row):
                cards.change(tx, row, **cards.queued(cfg, cfg["umbrella_pipeline"], labels=[]))
            else:
                cards.change(tx, row, **cards.queued(cfg, row["pipeline"]))
            continue
        ready = flow.prepare(cfg, snap, project, version)
        visits = tx.option("visits-" + row["id"])
        if visits and visits.get("identity") == [row["generation"], snap["revision"]]:
            visits["identity"] = [row["generation"], ready["revision"]]
            tx.set_option("visits-" + row["id"], visits)
        cards.change(tx, row, snapshot=ready)
    cards.reselect(tx, project, cfg)
