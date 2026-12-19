"""Admission and reconciliation shared by the Hermes clock and deterministic tests."""

from __future__ import annotations

import shutil
from datetime import datetime, timezone

import psutil
from croniter import croniter

from . import cards
from .config import STAFF, selected_app, settings
from .github import report_only
from .store import Error, encode


def next_due(expression, at):
    return croniter(expression, datetime.fromtimestamp(at, timezone.utc)).get_next(float)


def set_jobs(tx, project, jobs):
    """Preserve the timer of each unchanged job across config edits."""
    active = {name: j for name, j in jobs.items() if j["enabled"]}
    for row in tx.all("SELECT * FROM schedules WHERE project=?", project):
        if row["job"] in active and row["expression"] == active[row["job"]]["cron"]:
            del active[row["job"]]
        else:
            tx.execute("DELETE FROM schedules WHERE project=? AND job=?", project, row["job"])
    for name, job in active.items():
        tx.execute(
            "INSERT INTO schedules VALUES(?,?,?,?)", project, name, job["cron"], next_due(job["cron"], tx.at)
        )


def slots(tx, project):
    return tx.one(
        "SELECT count(*) AS used FROM runs WHERE project=? AND kind='worker' AND handled=0", project
    )["used"]


def planning_evidence(tx, project):
    # Read a durable watermark. A routine scan, an Architect's own output or an
    # unchanged idle board never starts another pass. Missed timers are not queued.
    return tx.one(
        """SELECT seq,kind,at FROM events WHERE project=? AND (
            kind IN ('card.close','card.tracking','plan.reconsider','plan.evidence')
            OR (kind IN ('card.created','card.restart','card.unpark','card.release') AND
                EXISTS(SELECT 1 FROM cards c WHERE c.id=events.card AND c.phase='tracking'))
            OR (kind='result.applied' AND card IS NOT NULL AND
                json_extract(details,'$.phase') IN ('approval','blocked','verify'))
        ) ORDER BY seq DESC LIMIT 1""",
        project,
    )


def planning_context(tx, project, name, trigger):
    latest = planning_evidence(tx, project)
    previous = tx.option("planning-cursor-" + project, {}).get("seq", 0)
    tx.set_option("planning-cursor-" + project, {"at": tx.at, "seq": latest["seq"] if latest else 0})
    rows = sorted(
        cards.board(tx, project).values(), key=lambda r: (-r["effective"], r["position"], r["created"])
    )
    plans, held, pending = [], [], []
    recent = tx.all(
        """SELECT c.links, max(e.seq) AS last_seen FROM events e JOIN cards c ON c.id=e.card
        WHERE e.project=? AND e.seq>? AND c.deleted IS NULL AND c.source IS NOT NULL AND c.hold=''
        AND (c.phase='closed' OR json_extract(c.snapshot,'$.report_worker') IS NULL)
        AND e.kind IN ('card.close','result.applied','plan.reconsider')
        GROUP BY e.card ORDER BY last_seen DESC LIMIT 40""",
        project,
        previous,
    )
    for row in rows:
        if not row["source"] or row["closed"]:
            continue
        if cards.reporting(row):
            pending.append(dict(task=row["source"], report=row["links"]["report"]))
            held.append(row["source"])
            continue
        if row["hold"] or (cards.tracking(row) and row["snapshot"]["steps"][0] != name):
            held.append(row["source"])
            continue
        if not cards.tracking(row):
            continue
        plans.append(
            dict(
                links=row["links"],
                priority=row["effective"],
                reason=row["reason"],
                checking=row["phase"] != "tracking",
            )
        )
    return dict(
        trigger=trigger,
        objectives=plans,
        priority_ties=cards.priority_ties(rows),
        recent_results=[
            {k: v for k, v in item["links"].items() if k in {"task", "report", "delivery", "plan"}}
            for item in recent
        ],
        leave_unchanged=held,
        pending_reports=pending,
    )


def adopt_reports(tx):
    """Keep the original generation, holds and sessions on upgrades from ordinary review."""
    for row in tx.all(
        """SELECT * FROM cards c WHERE c.source IS NOT NULL AND c.deleted IS NULL
        AND c.phase IN ('work','approval') AND c.step>0 AND c.acceptance IS NULL
        AND json_type(c.links,'$.report')='text' AND c.snapshot IS NOT NULL
        AND NOT EXISTS (SELECT 1 FROM runs WHERE card=c.id AND handled=0)
        AND EXISTS (SELECT 1 FROM runs WHERE card=c.id AND generation=c.generation
                    AND result='ready' AND state='finished' AND json_extract(config,'$.role')='Developer')
        AND EXISTS (SELECT 1 FROM projects WHERE id=c.project AND removed IS NULL)"""
    ):
        if not cards.tracking(row) and not cards.reporting(row) and report_only(row["links"]):
            cards.discuss(tx, row, reason="This report needs an Architect proposal and your decision.")


def planning_busy(tx, project):
    return tx.one(
        """SELECT 1 FROM runs WHERE project=? AND handled=0
                     AND json_extract(config,'$.role')='Architect'""",
        project,
    )


def measure(path):
    return {
        "available_mib": round(psutil.virtual_memory().available / 1048576, 2),
        "disk_mib": round(shutil.disk_usage(path).free / 1048576, 2),
        "cpu_percent": psutil.cpu_percent(interval=0.1),
    }


def refusal(metrics, limits):
    for reading, threshold, reason in (
        ("available_mib", "memory_mib", "memory"),
        ("disk_mib", "disk_mib", "disk"),
    ):
        if metrics[reading] < limits[threshold]:
            return reason
    if limits["cpu_percent"] and metrics["cpu_percent"] >= limits["cpu_percent"]:
        return "cpu"
    return ""


def session_for(tx, ident, project, card, name, harness):
    if card:
        prev = tx.one(
            """SELECT id FROM sessions WHERE card=? AND generation=? AND worker=? AND harness=?""",
            card["id"],
            card["generation"],
            name,
            harness,
        )
        if prev:
            return prev["id"]
    session = ident()
    tx.execute(
        """INSERT INTO sessions(id,project,card,generation,worker,harness,created)
                  VALUES(?,?,?,?,?,?,?)""",
        session,
        project,
        card and card["id"],
        card and card["generation"],
        name,
        harness,
        tx.at,
    )
    return session


def complete(store, request, raw=None, *, error="", metrics=None, at=None, observed=None):
    """Durably publish a terminal result, even if the gateway is down."""
    with store.transaction("supervisor", at=at) as tx:
        run = tx.one("SELECT id,state,owner,heartbeat FROM runs WHERE request=? AND handled=0", request)
        if not run:
            return False
        if observed and any(run[k] != observed[k] for k in ("state", "owner", "heartbeat")):
            # A supervisor claimed the reservation or checked in while we probed.
            return False
        return bool(
            tx.execute(
                "INSERT OR IGNORE INTO completions VALUES(?,?,?,?,?)",
                request,
                tx.at,
                raw,
                error[:1000],
                encode(metrics or {}),
            ).rowcount
        )


def incident(tx, run, title, *, repair=False):
    key = "triage-" + ("repair" if repair else "technician")
    if not tx.option(key):
        tx.set_option(key, {"run": run["id"] if run else None, "reason": title, "at": tx.at})
        tx.event(
            "health.escalated",
            run["project"] if run else "",
            run=run["id"] if run else None,
            target="RepairService" if repair else "Technician",
            reason=title,
        )


class Scheduler:
    def __init__(self, store, transport, *, probe=None, memory=None):
        self.store = store
        self.transport = transport
        self.probe = probe or (lambda: measure(store.root))
        self.memory = memory

    def sample(self):
        value = self.probe()
        with self.store.transaction() as tx:
            value["slots"] = {
                r["id"]: slots(tx, r["id"]) for r in tx.all("SELECT id FROM projects WHERE removed IS NULL")
            }
            tx.execute("INSERT OR REPLACE INTO samples VALUES(?,?)", tx.at, encode(value))
        return value

    def _reserve(
        self, tx, project, name, *, card=None, job=None, due=None, prompt="", message=None, trigger="schedule"
    ):
        ident = self.store.ident
        cfg = tx.project(project)["config"] if project else settings(tx)
        staff = name in STAFF
        kind = "staff" if staff else "worker"
        agent = cfg["staff" if staff else "workers"][name].copy()
        agent.setdefault("role", name)
        agent.setdefault("harness", "hermes")
        agent["cron_prompt"] = prompt
        agent["version"] = tx.project(project)["revision"] if project else "installation"
        agent["identity"] = (
            {r["name"]: selected_app(cfg, r, name)["slug"] + "[bot]" for r in cfg.get("repositories", [])}
            if not staff or name == "GitHubManager"
            else {}
        )
        context = dict(
            links=card["links"] if card else {},
            roles={k: v["role"] for k, v in cfg.get("workers", {}).items()},
        )
        if project:
            # Snapshot only non-secret execution inputs. Credentials are scoped
            # and exchanged at launch. No model prompt or raw output in events.
            context["project"] = {
                k: cfg[k]
                for k in ("name", "repositories", "apps", "operator", "label", "peers", "instructions")
            }
            context["project"]["workers"] = {name: {"app": agent.get("app")}}
            if name == "GitHubManager":
                for key in ("default_pipeline", "routes", "external_issues", "pipelines"):
                    context["project"][key] = cfg[key]
            if agent["role"] == "Architect" and job:
                context["planning"] = planning_context(tx, project, name, trigger)
                agent["trigger"] = trigger
        if card:
            context["source"] = card["source"]
            if card["purpose"] == "resend" and card["reason"]:
                context["previous_error"] = card["reason"]
            if cards.tracking(card):
                context["verification"] = cards.plan(tx, card)
            if cards.reporting(card) and not message:
                agent["report_stage"] = "apply" if card["phase"] == "report_apply" else "review"
                context["report_reason"] = card["reason"]
                context["leave_unchanged"] = [
                    r["source"]
                    for r in tx.all(
                        "SELECT source FROM cards WHERE project=? AND source IS NOT NULL AND hold!=''",
                        project,
                    )
                ]
            context["evidence"] = card["acceptance"]
            context["dependencies"] = [
                d["links"]
                for d in tx.all(
                    """SELECT c.links FROM cards c JOIN dependencies d
                    ON d.prerequisite=c.id WHERE d.card=? ORDER BY c.id""",
                    card["id"],
                )
            ]
        session = None if staff else session_for(tx, ident, project, card, name, agent["harness"])
        purpose = "dialogue" if message else card["purpose"] if card else "schedule"
        if message:
            if session != message["session"]:
                raise Error("The selected conversation is no longer available")
            context["input"] = message["body"]
            tx.execute("DELETE FROM messages WHERE id=?", message["id"])
        run, request = ident(), ident()
        card_id = card and card["id"]
        tx.execute(
            """INSERT INTO runs(id,request,project,card,generation,job,due,worker,kind,purpose,
            session,state,config,context,start) VALUES(?,?,?,?,?,?,?,?,?,?,?,'reserved',?,?,?)""",
            run,
            request,
            project,
            card_id,
            card and card["generation"],
            job,
            due,
            name,
            kind,
            purpose,
            session,
            encode(agent),
            encode(context),
            tx.at,
        )
        tx.event(
            "run.reserved",
            project,
            card=card_id,
            run=run,
            worker=name,
            purpose=purpose,
            job=job,
            request=request,
            session=session,
        )
        return tx.run(run)

    def _admit(self, tx, proj, metrics, *, card=None, job=None, staff=False):
        project = proj["id"] if proj else ""
        if not staff and slots(tx, project) >= proj["config"]["slots"]:
            return "slots"
        limits = settings(tx)
        why = refusal(metrics, limits)
        if why:
            tx.event(
                "admission.refused",
                project,
                card=card and card["id"],
                job=job,
                reason=why,
                floor_mib=limits["memory_mib"],
                disk_floor_mib=limits["disk_mib"],
                ceiling=limits["cpu_percent"],
                **metrics,
            )
        return why

    def reserve_next(self, project):
        metrics = self.probe()
        with self.store.transaction() as tx:
            proj = tx.project(project)
            cfg = proj["config"]
            if proj["paused"] or slots(tx, project) >= cfg["slots"]:
                return None
            rows = cards.board(tx, project)
            candidates = [(r, None, None) for r in rows.values() if r["eligible"]]
            candidates.sort(key=lambda i: (-i[0]["effective"], i[0]["position"], i[0]["created"], i[0]["id"]))
            for msg in tx.all(
                """SELECT m.*,s.worker FROM messages m JOIN sessions s ON m.session=s.id
                                 WHERE s.project=? ORDER BY m.at DESC,m.rowid DESC""",
                project,
            ):
                row = rows.get(msg["card"])
                if row and row["hold"] == "controlled" and not row["run"]:
                    candidates.insert(0, (row, msg, msg["worker"]))
            for card, message, override in candidates:
                if tx.one("SELECT id FROM cleanup WHERE card=?", card["id"]):
                    continue
                snap = card["snapshot"] or cards.snapshot(card, cfg)
                name = override or (cards.worker_for(card, snap) if snap else None)
                if message and name not in cfg["workers"]:
                    tx.execute("DELETE FROM messages WHERE id=?", message["id"])
                    tx.event("session.unavailable", project, card=card["id"], worker=name)
                    continue
                if cfg["workers"].get(name, {}).get("role") == "Architect" and planning_busy(tx, project):
                    continue
                if cards.reporting(card):
                    invalid = cfg["workers"].get(name, {}).get("role") != "Architect"
                else:
                    invalid = (
                        not snap
                        or (
                            snap.get("tracking")
                            and (
                                card["step"] != 1
                                or not cards.plan(tx, card).get("candidate")
                                or [cfg["workers"].get(n, {}).get("role") for n in snap["steps"]]
                                != ["Architect", "QA"]
                            )
                        )
                        or any(
                            n not in cfg["workers"] or cfg["workers"][n]["role"] == "Merger"
                            for n in snap["steps"]
                        )
                        or cfg["workers"].get(snap["delivery"], {}).get("role") != "Merger"
                    )
                if not override and invalid:
                    reason = f"Unavailable Worker or incompatible pipeline at step {card['step'] + 1}"
                    cards.change(tx, card, phase="invalid", reason=reason)
                    tx.event("pipeline.invalid", project, card=card["id"], worker=name)
                    incident(tx, None, reason)
                    continue
                if self._admit(tx, proj, metrics, card=card):
                    return None
                if not card["snapshot"]:
                    cards.change(tx, card, snapshot=snap)
                return self._reserve(tx, project, name, card=card, message=message)
        return None

    def _occurrence(self, tx, project, name, job, due, metrics, *, missed=False, trigger="schedule"):
        reason = "missed" if missed else ""
        agent = job["agent"]
        proj = tx.project(project) if project else None
        planning = proj and proj["config"]["workers"].get(agent, {}).get("role") == "Architect"
        if proj and proj["paused"]:
            reason = "paused"
        if not reason and planning and planning_busy(tx, project):
            reason = "running"
        if not reason and tx.one(
            """SELECT id FROM runs WHERE project=? AND handled=0
                                    AND (job=? OR ((kind='staff' OR ?) AND worker=?))""",
            project,
            name,
            bool(planning),
            agent,
        ):
            reason = "running"
        if not reason:
            reason = self._admit(tx, proj, metrics, job=name, staff=agent in STAFF)
        run = None
        if not reason:
            run = self._reserve(tx, project, agent, job=name, due=due, prompt=job["prompt"], trigger=trigger)
        tx.execute(
            "INSERT INTO occurrences VALUES(?,?,?,?,?,?)",
            project,
            name,
            due,
            "skipped" if reason else "running",
            reason,
            run and run["id"],
        )
        if reason:
            tx.event("schedule.skipped", project, job=name, due=due, reason=reason)
        return run

    def timers(self, *, checked_at=None):
        with self.store.transaction(read=True) as tx:
            # Hermes can tick just before a minute boundary. Allow one poll
            # interval and a little CLI startup time, measured at pulse entry.
            interval = tx.option("cron", {}).get("minutes", 1) * 60
            cutoff = (tx.at if checked_at is None else checked_at) - interval - 15
            timers = tx.all("SELECT * FROM schedules WHERE due<=? ORDER BY due,project,job", tx.at)
        for timer in timers:
            project, name = timer["project"], timer["job"]
            metrics = self.probe()
            with self.store.transaction() as tx:
                if not tx.one(
                    "SELECT * FROM schedules WHERE project=? AND job=? AND due=?", project, name, timer["due"]
                ):
                    continue
                job = (
                    tx.project(project)["config"]["schedules"][name]
                    if project
                    else settings(tx)["technician"]
                )
                due = timer["due"]
                # A long outage must not delay the first healthy pulse.
                # Summarize very old gaps and never replay a missed occurrence.
                if due < tx.at - 86400:
                    tx.event("schedule.gap", project, job=name, start=due, finish=tx.at - 86400)
                    due = next_due(job["cron"], tx.at - 86400)
                iterator = croniter(job["cron"], datetime.fromtimestamp(due, timezone.utc))
                run = None
                while due <= tx.at:
                    following = iterator.get_next(float)
                    if not tx.one(
                        "SELECT 1 FROM occurrences WHERE project=? AND job=? AND at=?", project, name, due
                    ):
                        # Even within the tolerance, never reserve an old run
                        # when a more recent occurrence is already due.
                        missed = following <= tx.at or due < cutoff
                        run = self._occurrence(tx, project, name, job, due, metrics, missed=missed)
                    due = following
                tx.execute("UPDATE schedules SET due=? WHERE project=? AND job=?", due, project, name)
            if run:
                self.launch(run)
        self.plan_changes()

    def plan_changes(self):
        """One enabled Architect job per project reacts to new evidence within normal limits."""
        with self.store.transaction(read=True) as tx:
            projects = tx.all("SELECT id FROM projects WHERE removed IS NULL AND paused=0")
        for project in projects:
            key = project["id"]
            with self.store.transaction(read=True) as tx:
                latest = planning_evidence(tx, key)
                if not latest or latest["seq"] <= tx.option("planning-cursor-" + key, {}).get("seq", 0):
                    continue
            metrics = self.probe()
            with self.store.transaction() as tx:
                proj = tx.project(key)
                cfg = proj["config"]
                cursor = tx.option("planning-cursor-" + key, {})
                latest = planning_evidence(tx, key)
                if not latest or latest["seq"] <= cursor.get("seq", 0) or proj["paused"]:
                    continue
                planners = {spec["steps"][0] for spec in cfg["pipelines"].values() if spec.get("tracking")}
                job = next(
                    ((n, j) for n, j in cfg["schedules"].items() if j["enabled"] and j["agent"] in planners),
                    None,
                )
                if not job or slots(tx, key) >= cfg["slots"] or refusal(metrics, settings(tx)):
                    continue
                name, spec = job
                if planning_busy(tx, key):
                    continue
                if tx.one("SELECT 1 FROM occurrences WHERE project=? AND job=? AND at=?", key, name, tx.at):
                    continue
                rows = cards.board(tx, key).values()
                # Do not take the last available slots from a pending handoff,
                # a final check, or an operator already waiting for a reply.
                urgent = sum(
                    r["eligible"] and (r["phase"] == "delivery" or cards.tracking(r) or cards.reporting(r))
                    for r in rows
                )
                urgent += tx.one(
                    """SELECT COUNT(DISTINCT m.card) AS total FROM messages m
                    JOIN sessions s ON s.id=m.session WHERE s.project=?""",
                    key,
                )["total"]
                if urgent + slots(tx, key) >= cfg["slots"]:
                    continue
                if not any(
                    r["source"] and not r["hold"] and (not r["closed"] or latest["kind"] == "card.close")
                    for r in rows
                ):
                    continue
                idle = not any(r["eligible"] or r["run"] for r in rows)
                # Coalesce a burst of results. An active project gives productive work
                # precedence, while a newly idle one can get a planning pass sooner.
                if cursor and tx.at - cursor["at"] < (300 if idle else 1800):
                    continue
                trigger = "idle" if idle else "evidence"
                run = self._occurrence(tx, key, name, spec, tx.at, metrics, trigger=trigger)
                if run:
                    tx.event("plan.triggered", key, run=run["id"], reason=trigger, source=latest["kind"])
            if run:
                self.launch(run)

    def now(self, project, name):
        metrics = self.probe()
        with self.store.transaction("operator") as tx:
            job = tx.project(project)["config"]["schedules"].get(name)
            if not job:
                raise Error("Choose a schedule listed in this project. Refresh Schedules if it was renamed.")
            if tx.one("SELECT * FROM occurrences WHERE project=? AND job=? AND at=?", project, name, tx.at):
                raise Error("This occurrence has already been processed")
            run = self._occurrence(tx, project, name, job, tx.at, metrics, trigger="manual")
        if run:
            self.launch(run)
        return run and run["id"]

    def launch(self, run):
        try:
            self.transport.start(run)
        except (OSError, Error) as exc:
            complete(self.store, run["request"], error="Launch failed. " + str(exc)[:300])
            self.collect(run["request"])

    def collect(self, request):
        memory = None
        with self.store.transaction() as tx:
            run = tx.one("SELECT * FROM runs WHERE request=? AND handled=0", request)
            reply = tx.one("SELECT * FROM completions WHERE request=?", request)
            if not run or not reply:
                return False
            project, card, key = run["project"], run["card"], run["id"]
            row = tx.one("SELECT * FROM cards WHERE id=? AND deleted IS NULL", card) if card else None
            reason = reply["error"]
            outcome, state = None, "finished"
            if run["cancel"] or (card and (not row or row["generation"] != run["generation"])):
                reason, state = run["cancel"] or "superseded", "cancelled"
                if reason == "terminate" and row and row["generation"] == run["generation"]:
                    cards.change(tx, row, phase="stalled", reason="Terminated by Technician")
            elif run["kind"] == "staff":
                outcome = "error" if reason else "ready"
                if reason and run["worker"] == "RepairService":
                    tx.notice(
                        "repair-service", "repair", "Repair Service failed. Check its profile and model."
                    )
                elif reason:
                    incident(tx, run, reason, repair=run["worker"] == "Technician")
            elif run["purpose"] == "dialogue":
                outcome = "dialogue"
            elif row and row["hold"]:
                outcome = "held"
                if row["hold"] == "controlled":
                    cards.change(tx, row, purpose="resend")
            elif row and cards.tracking(row) and reply["metrics"].get("reassess"):
                cards.reconsider(tx, row, reason)
                outcome, reason = "reassess", ""
            elif row and cards.reporting(row) and reply["metrics"].get("approval_invalidated"):
                cards.discuss(tx, row, reason=reason)
                outcome, reason = "approval_invalidated", ""
            elif row and row["phase"] == "delivery" and reply["metrics"].get("approval_invalidated"):
                outcome = "approval_invalidated"
                cards.change(
                    tx, row, phase="approval", acceptance=None, reason=reason, purpose="task", failures=0
                )
                cards.ask_approval(tx, row)
                tx.event("approval.invalidated", project, card=card, run=key, reason=reason)
            else:
                result, proof, investigation = None, reply["metrics"].get("report_proof"), False
                if not reason:
                    try:
                        result = cards.decode(reply["raw"], run)
                        if row and row["source"] and result["status"] == "ready":
                            refs = result.get("links", row["links"])
                            if run["config"]["role"] == "Developer" and not cards.tracking(row):
                                investigation = report_only(refs)
                            if cards.reporting(row) and not proof:
                                raise Error("Missing verified Architect publication")
                    except Error as exc:
                        result = None
                        reason = str(exc)
                if result:
                    outcome = result["status"]
                    if row:
                        cards.transition(tx, row, run, result, investigation=investigation, proof=proof)
                    if "planning" in run["context"] and outcome == "ready":
                        tx.set_option(
                            "planning-assessed-" + project,
                            dict(
                                at=run["start"],
                                sources=[
                                    o["links"]["task"] for o in run["context"]["planning"]["objectives"]
                                ],
                            ),
                        )
                    if not run["config"].get("report_stage"):
                        memory = result.get("memory")
                    tx.event(
                        "result.applied",
                        project,
                        card=card,
                        run=key,
                        worker=run["worker"],
                        result=outcome,
                        request=request,
                        phase=row and row["phase"],
                    )
                elif row:
                    failures = row["failures"] + 1
                    limit = settings(tx)["retries"]
                    if failures > limit:
                        cards.change(
                            tx, row, failures=failures, purpose="resend", phase="stalled", reason=reason
                        )
                        incident(tx, run, "Repeated missing or invalid replies")
                    else:
                        cards.change(tx, row, failures=failures, purpose="resend", reason=reason)
                        tx.event("result.retry", project, card=card, run=key, attempt=failures)
            if reason and state != "cancelled":
                state = "failed"
            # The private dialogue is in the expiring log. Retain the identity,
            # configuration revision and structured outcome in long-term history.
            summary = {k: v for k, v in run["config"].items() if k not in ("prompt", "cron_prompt")}
            tx.execute(
                """UPDATE runs SET handled=1,state=?,finish=?,result=?,message=?,metrics=?,
                       context='{}',config=? WHERE id=?""",
                state,
                reply["finish"],
                outcome,
                reason or "",
                encode(reply["metrics"]),
                encode(summary),
                key,
            )
            tx.execute("DELETE FROM completions WHERE request=?", request)
            if run["job"]:
                tx.execute("UPDATE occurrences SET outcome=?,reason=? WHERE run=?", state, reason or "", key)
                if run["kind"] == "worker":
                    tx.execute(
                        "INSERT OR REPLACE INTO cleanup VALUES(?,?,?,NULL)", key, "jobs/" + key, project
                    )
                    tx.execute("DELETE FROM sessions WHERE id=?", run["session"])
            tx.event(
                "run." + state,
                project,
                card=card,
                run=key,
                worker=run["worker"],
                result=outcome,
                finish=reply["finish"],
            )
        if memory and self.memory:
            try:
                self.memory(project, run["worker"], memory)
            except (OSError, Error):
                with self.store.transaction() as tx:
                    incident(tx, run, "Worker memory could not be committed")
        return True

    def reconcile(self):
        with self.store.transaction(read=True) as tx:
            active = tx.all("SELECT * FROM runs WHERE handled=0 ORDER BY start,rowid")
        for run in active:
            if self.collect(run["request"]):
                continue
            if run["cancel"]:
                self.transport.stop(run)
            state = self.transport.observe(run)
            if state == "lost":
                complete(
                    self.store,
                    run["request"],
                    error="Process exited before a result was received",
                    observed=run,
                )
            if state == "uncertain":
                with self.store.transaction() as tx:
                    incident(tx, run, "Cannot verify Worker ownership")
            self.collect(run["request"])
        with self.store.transaction() as tx:
            adopt_reports(tx)

    def health(self):
        with self.store.transaction() as tx:
            limits = settings(tx)
            cursor = max(tx.at - limits["miss_minutes"] * 60, tx.option("counted-through", 0))
            count = tx.one(
                """SELECT count(*) AS n FROM occurrences WHERE at>? AND
                 ((outcome='skipped' AND reason!='paused') OR outcome='failed')""",
                cursor,
            )["n"]
            if count >= limits["miss_limit"]:
                incident(tx, None, f"{count} missed or failed occurrences across services", repair=True)
                tx.set_option("counted-through", tx.at)
            for run in tx.all(
                "SELECT * FROM runs WHERE handled=0 AND start<?", tx.at - limits["run_minutes"] * 60
            ):
                incident(tx, run, "Run exceeded its expected duration", repair=run["worker"] == "Technician")

    def triage(self):
        for role, key in [("RepairService", "triage-repair"), ("Technician", "triage-technician")]:
            with self.store.transaction(read=True) as tx:
                if not tx.option(key):
                    continue
            metrics = self.probe()
            with self.store.transaction() as tx:
                case = tx.option(key)
                if (
                    not case
                    or tx.one("SELECT id FROM runs WHERE worker=? AND handled=0", role)
                    or not tx.one("SELECT name FROM profiles WHERE role=? AND managed=1", role)
                    or self._admit(tx, None, metrics, job=key, staff=True)
                ):
                    continue
                tx.set_option(key, None)
                run = self._reserve(tx, "", role, job=key, due=tx.at, prompt=encode(case))
            self.launch(run)

    def dispatch(self):
        with self.store.transaction(read=True) as tx:
            projects = tx.all(
                "SELECT id FROM projects WHERE removed IS NULL AND paused=0 ORDER BY created,id"
            )
        for project in projects:
            while run := self.reserve_next(project["id"]):
                self.launch(run)

    def tick(self, *, timers=True):
        self.reconcile()
        if timers:
            self.timers()
            self.health()
            self.triage()
        self.dispatch()
