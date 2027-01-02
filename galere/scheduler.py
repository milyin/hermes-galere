"""Admission and reconciliation shared by the Hermes clock and deterministic tests."""

from __future__ import annotations

import math
import os
import re
import shutil
import sys
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from random import choices

import psutil
from croniter import croniter

from . import (
    cards,
    ci,
    codex,
    conflicts,
    diagnostics,
    forum,
    issue_dependencies,
    logs,
    loops,
    merge_help,
    ollama_shell,
    prompt_templates,
    prompts,
    protocol,
    queues,
    quota,
    reassessment,
    runs,
    staff_models,
    workspace,
)
from . import pipelines as flow
from . import steps as library
from .config import STAFF, InvalidFields, Project, Worker, selected_app, settings
from .forum import incident
from .github import Apps, GitHub, pull_links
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


WORKER_SLOT = "kind='worker' AND handled=0 AND json_type(context,'$.pending_check') IS NULL"


def slots(tx, project=None):
    """Count occupied Worker slots in one project or across this installation."""
    query = f"SELECT count(*) AS used FROM runs WHERE {WORKER_SLOT}"
    if project is None:
        return tx.one(query)["used"]
    return tx.one(query + " AND project=?", project)["used"]


def slot_refusal(tx, proj, limits, *, keep_free=0, count_active=True):
    def full(limit, project=None):
        return keep_free + (slots(tx, project) if count_active else 0) >= limit

    if proj is not None and full(proj["config"]["slots"], proj["id"]):
        return "slots"
    if limits["global_slots"] and full(limits["global_slots"]):
        return "global_slots"
    return ""


def planning_evidence(tx, project):
    # Read a durable watermark. A routine scan, an Architect's own output or an
    # unchanged idle board never starts another pass. Missed timers are not queued.
    return tx.one(
        """SELECT seq,kind,at,card FROM events WHERE project=? AND (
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
        AND (c.phase='closed' OR json_extract(c.snapshot,'$.input') IS NOT 'report')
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
        if row["hold"] or (cards.tracking(row) and row["run"]):
            held.append(row["source"])
            continue
        if not cards.tracking(row):
            continue
        plans.append(
            dict(
                links=row["links"],
                priority=row["effective"],
                reason=cards.feedback(tx, row).get("findings", ""),
                checking=row["phase"] != "tracking",
            )
        )
    return dict(
        trigger=trigger,
        objectives=plans,
        priority_ties=cards.priority_ties(rows),
        recent_results=[
            {
                k: v
                for k, v in item["links"].items()
                if k in {"task", "report", "delivery", "plan"} or k.startswith(("delivery-", "plan-"))
            }
            for item in recent
        ],
        leave_unchanged=held,
        pending_reports=pending,
    )


def failure(tx, store, run, reply, fault, reason):
    """Keep content in expiring logs and only non-sensitive dimensions in Stats."""
    cfg = run["config"]
    data = {
        **fault,
        "attempt": fault.get("attempt", cfg.get("attempt", 1)),
        "pipeline": cfg.get("pipeline"),
        "step": cfg.get("step"),
        "revision": cfg.get("graph_revision"),
        "worker": run["worker"],
        "version": cfg["version"][:8],
        "model": cfg["model"],
        "harness": cfg["harness"],
        "effort": cfg["effort"],
    }
    reply["metrics"]["validation"] = data
    tx.event("result.invalid", run["project"], card=run["card"], run=run["id"], **data)
    try:
        log = logs.Log(store, run)
        log.write("invalid_reply", reply["raw"] or "")
        log.write("correction", reason)
    except OSError:
        tx.event("log.failed", run["project"], card=run["card"], run=run["id"])


def planning_busy(tx, project, assignment="plan"):
    """Protect plan writers from overlapping edits. Individual assessments
    of different objectives can run concurrently in their own workspaces.
    """
    if assignment not in {"plan", "apply", "assess", "propose"}:
        return False
    return tx.one(
        """SELECT 1 FROM runs WHERE project=? AND handled=0
                AND json_type(context,'$.pending_check') IS NULL
                AND (json_type(context,'$.planning') IS NOT NULL OR
                     json_extract(config,'$.report_stage')='apply' OR
                     (? AND (json_type(context,'$.assessment') IS NOT NULL OR
                            json_extract(config,'$.report_stage')='review')))""",
        project,
        int(assignment in {"plan", "apply"}),
    )


def disk_free(path):
    return round(shutil.disk_usage(path).free / 1048576, 2)


def workspace_device(value):
    root = workspace.custom_root(value)
    cards_dir = root / "cards"
    path = cards_dir if cards_dir.exists() else root
    if not path.is_dir() or not os.access(path, os.W_OK | os.X_OK):
        raise Error("Check write access to the project scratch directory.")
    return path, path.stat().st_dev


def check_scratch(value):
    if not isinstance(value, str) or len(value) > 4096:
        raise InvalidFields(
            {"project_scratch_directory": "Enter a project scratch directory or leave it empty."}
        )
    try:
        root = Project.validate_project_scratch_directory(value)
        if root:
            workspace_device(root)
    except (ValueError, OSError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "Check access to the project scratch directory."
        raise InvalidFields({"project_scratch_directory": reason}) from None


def pause_invalid_scratch(store, project=""):
    """Check current settings outside the write lock. Old card bindings are independent."""
    with store.transaction(read=True) as tx:
        rows = tx.all(
            """SELECT id, revision, json_extract(config,'$.project_scratch_directory') AS root
            FROM projects WHERE removed IS NULL AND paused=0 AND (?='' OR id=?)""",
            project,
            project,
        )
    for row in rows:
        try:
            check_scratch(row["root"] or "")
        except InvalidFields as exc:
            key = row["id"]
            with store.transaction() as tx:
                if tx.execute(
                    """UPDATE projects SET paused=1 WHERE id=? AND revision=?
                              AND removed IS NULL AND paused=0""",
                    key,
                    row["revision"],
                ).rowcount:
                    tx.notice("scratch-" + key, "configuration", "Project paused. " + str(exc), project=key)
                    tx.event("project.paused", key, reason="workspace_unavailable")


def workspace_readings(store, project=""):
    """Probe configured and retained folders outside the reservation transaction."""
    with store.transaction(read=True) as tx:
        roots = tx.all(
            """SELECT id AS project, json_extract(config,'$.project_scratch_directory') AS root
            FROM projects WHERE removed IS NULL AND (?='' OR id=?)
            UNION SELECT json_extract(settings,'$.project'), json_extract(settings,'$.root')
            FROM options WHERE name GLOB 'workspace-*' AND (?='' OR json_extract(settings,'$.project')=?)""",
            project,
            project,
            project,
            project,
        )
    # None reuses the Hermes reading. A missing root makes only its cards wait.
    free = {store.root.stat().st_dev: None}
    for row in roots:
        if not row["root"]:
            continue
        try:
            path, device = workspace_device(row["root"])
            if device not in free:
                free[device] = disk_free(path)
        except (Error, OSError):
            continue
        yield row["project"], row["root"], str(device), free[device]


def workspace_disks(store):
    disks = {}
    for project, _, device, free in workspace_readings(store):
        if free is not None:
            disk = disks.setdefault(device, dict(free_mib=free, projects=[]))
            if project not in disk["projects"]:
                disk["projects"].append(project)
    return disks


CPU_CHIPS = {"coretemp", "k8temp", "k10temp", "zenpower", "x86_pkg_temp"}
CPU_CHANNEL = re.compile(
    r"cpu[ _-]*\d*[ _-]*(?:thermal|temp(?:erature)?|tin|package|die|core|socket)?|peci agent \d+", re.I
)


def cpu_temperatures():
    """Keep CPU channels only. Generic thermal zones may belong to other devices."""
    try:
        groups = psutil.sensors_temperatures()
    except (AttributeError, NotImplementedError, OSError, ValueError, psutil.Error):
        return {}
    readings = {}
    for chip, sensors in groups.items():
        cpu = chip.lower() in CPU_CHIPS or CPU_CHANNEL.fullmatch(chip)
        seen = {}
        for index, sensor in enumerate(sensors, 1):
            label = (sensor.label or "").strip()
            if not cpu and not CPU_CHANNEL.fullmatch(label):
                continue
            # Multiple packages can have the same core labels. Count unreadable
            # channels too so a bad value doesn't rename the other package.
            name = f"{chip} · {label or f'Sensor {index}'}"
            seen[name] = seen.get(name, 0) + 1
            if seen[name] > 1:
                name += f" #{seen[name]}"
            value = sensor.current
            if isinstance(value, (int, float)) and math.isfinite(value):
                readings[name] = value
    return readings


def measure(path):
    metrics = {
        "available_mib": round(psutil.virtual_memory().available / 1048576, 2),
        "disk_mib": disk_free(path),
        "cpu_percent": psutil.cpu_percent(interval=0.1),
    }
    if temperatures := cpu_temperatures():
        metrics["cpu_temperatures_c"] = temperatures
    return metrics


def _cpu_ticks():
    """Keep the logical CPU labels from the same snapshot as the counters."""
    result = {}
    with (Path(psutil.PROCFS_PATH) / "stat").open("rb") as stream:
        for line in stream:
            label, *fields = line.split()
            if not label.startswith(b"cpu"):
                break
            if label == b"cpu":
                continue
            # guest and guest_nice already contribute to user and nice.
            user, nice, system, idle, iowait, irq, softirq, steal = map(int, fields[:8])
            busy = user + nice + system + irq + softirq + steal
            result[int(label[3:])] = busy, idle + iowait
    return result


def logical_cpu_load():
    """Return percentages by ID, or None when only host-wide sampling is supported."""
    if not sys.platform.startswith("linux"):
        return None
    before = _cpu_ticks()
    time.sleep(2)
    after = _cpu_ticks()
    if before.keys() != after.keys():
        return {}
    load = {}
    for cpu, (busy, idle) in after.items():
        busy -= before[cpu][0]
        idle -= before[cpu][1]
        if busy < 0 or idle < 0 or busy + idle == 0:
            return {}
        load[cpu] = 100 * busy / (busy + idle)
    return load


@dataclass
class QuietSample:
    """One on-demand, installation-wide observation per dispatch pass."""

    at: float | None = None
    busy: float | None = None
    per_cpu: dict[int, float] | None = None
    consumed: bool = False

    def measure(self, store):
        # Never sleep with a database transaction open. A compact list of
        # percentages is sufficient only for the sum, never for pinned CPUs.
        self.at = store.now()
        try:
            self.per_cpu = logical_cpu_load()
            values = (
                psutil.cpu_percent(interval=2, percpu=True) if self.per_cpu is None else self.per_cpu.values()
            )
            if values and all(0 <= value <= 100 for value in values):
                self.busy = math.fsum(values) / 100
        except (NotImplementedError, OSError, ValueError, TypeError, psutil.Error):
            pass

    def check(self, limits):
        if self.busy is None:
            return False, "CPU readings unavailable"
        summary = f"{self.busy:g} busy CPUs"
        allowed = self.busy <= limits["max_busy_cpus"]
        if selected := limits.get("per_cpu"):
            if self.per_cpu is None or any(i not in self.per_cpu for i in selected["ids"]):
                return False, "Selected CPU unavailable"
            peak = max(self.per_cpu[i] for i in selected["ids"])
            summary += f", selected CPU peak {peak:g}%"
            allowed = allowed and peak <= selected["max_percent"]
        return allowed, summary


def scheduled_project(tx, key):
    """A project captured by the pulse may since have been paused or removed."""
    return tx.one("SELECT * FROM projects WHERE id=? AND removed IS NULL AND paused=0", key)


def planning_request(tx, proj, board=None):
    """Pending reaction to new evidence, before Worker slots and quota admission."""
    key = proj["id"]
    cfg = proj["config"]
    cursor = tx.option("planning-cursor-" + key, {})
    latest = planning_evidence(tx, key)
    if not latest or latest["seq"] <= cursor.get("seq", 0) or proj["paused"]:
        return None
    job = next(
        ((n, j) for n, j in cfg["schedules"].items() if j["enabled"] and j["assignment"] == "plan"),
        None,
    )
    if not job:
        return None
    name, spec = job
    if planning_busy(tx, key):
        return None
    if tx.one("SELECT 1 FROM occurrences WHERE project=? AND job=? AND at=?", key, name, tx.at):
        return None
    if board is None:
        board = cards.board(tx, key)
    # The last review already led to approval. Wait for the
    # publication result before asking the Architect to assess it.
    if latest["kind"] == "result.applied" and board.get(latest["card"], {}).get("phase") == "delivery":
        return None
    rows = board.values()
    # Do not take the last available slots from a pending handoff,
    # a final check, or an operator already waiting for a reply.
    urgent = sum(r["eligible"] and (cards.tracking(r) or cards.reporting(r)) for r in rows)
    urgent += tx.one(
        """SELECT COUNT(DISTINCT m.card) AS total FROM messages m
        JOIN sessions s ON s.id=m.session WHERE s.project=?""",
        key,
    )["total"]
    if not any(
        r["source"] and not r["hold"] and (not r["closed"] or latest["kind"] == "card.close") for r in rows
    ):
        return None
    idle = not any(
        r["eligible"] or r["run"] or (r["phase"] == "delivery" and not r["hold"] and not r["waiting"])
        for r in rows
    )
    # Reconciliation can uncover work before the Manager admits its issues.
    # Give that turn a chance to fill the queue before reacting to new evidence.
    if idle and tx.one(
        """SELECT 1 FROM runs WHERE project=? AND worker='GitHubManager'
           AND handled=0 AND start<=? AND json_type(context,'$.forum') IS NULL""",
        key,
        latest["at"],
    ):
        return None
    # Coalesce a burst of results. An active project gives productive work
    # precedence, while a newly idle one can get a planning pass sooner.
    if cursor and tx.at - cursor["at"] < (300 if idle else 1800):
        return None
    trigger = "idle" if idle else "evidence"
    if not spec.get("on_" + trigger, True):
        return None
    return name, spec, trigger, latest["kind"], urgent


def card_resources(tx, cfg, card, metrics, capacity):
    root = (
        workspace.card_root(tx, card["id"]) if card["snapshot"] else cfg.get("project_scratch_directory", "")
    )
    if root and (root not in capacity or capacity[root] is not None):
        return root, dict(metrics, workspace_mib=capacity.get(root))
    return root, metrics


def worker_candidates(tx, proj, rows=None):
    """Resolve the same ordered queue for dispatch and for shared quota priority.
    Leave invalid work in order for dispatch to report or retire.
    """
    project, cfg = proj["id"], proj["config"]
    if rows is None:
        rows = cards.board(tx, project)
    candidates = [
        (r, None, None)
        for r in rows.values()
        if r["eligible"] or (r.get("quiet_host") and cards.available(r) and tx.at >= r["quiet_host"]["after"])
    ]
    candidates.sort(key=lambda i: (-i[0]["effective"], i[0]["position"], i[0]["created"], i[0]["id"]))
    for msg in tx.all(
        """SELECT m.*,s.worker,s.harness FROM messages m JOIN sessions s ON m.session=s.id
                         WHERE s.project=? ORDER BY m.at DESC,m.rowid DESC""",
        project,
    ):
        row = rows.get(msg["card"])
        if row and row["hold"] == "controlled" and not row["run"]:
            candidates.insert(0, (row, msg, msg["worker"]))
    for card, message, override in candidates:
        if tx.one("SELECT id FROM cleanup WHERE card=?", card["id"]):
            continue
        snap = cards.live_position(card, cfg)
        state = flow.step(snap) if snap else {}
        name = override or state.get("worker")
        workers = (snap or {}).get("workers", cfg["workers"])
        worker = workers.get(name)
        if message:
            if not worker or worker["harness"] != message["harness"]:
                worker = None
        else:
            access = (
                "apply"
                if library.has(state, "plan")
                else "propose"
                if library.has(state, "proposal")
                else "assess"
                if library.has(state, "assessment")
                else None
            )
            if planning_busy(tx, project, access):
                continue
            if (library.has(state, "plan") and not card["acceptance"]) or (
                library.has(state, "findings") and not cards.plan(tx, card).get("candidate")
            ):
                worker = None
        yield card, message, snap, name, worker


def schedule_busy(tx, project, name, job):
    planning = job.get("assignment") == "plan"
    if planning and planning_busy(tx, project):
        return True
    return bool(
        tx.one(
            """SELECT 1 FROM runs WHERE project=? AND handled=0
           AND (job=? OR ((kind='staff' OR ?) AND worker=?)) LIMIT 1""",
            project,
            name,
            bool(planning),
            job["agent"],
        )
    )


def due_codex_work(tx, proj):
    # A deferred scan can become a Worker schedule during dispatch without
    # changing its cron expression. Check the current selection under the lock.
    cfg = proj["config"]
    for timer in tx.all(
        """SELECT job FROM schedules s WHERE project=? AND due<=? AND NOT EXISTS
            (SELECT 1 FROM occurrences o WHERE o.project=s.project AND o.job=s.job AND o.at=s.due)""",
        proj["id"],
        tx.at,
    ):
        name = timer["job"]
        job = cfg["schedules"].get(name)
        if not job or job["agent"] in STAFF:
            continue
        if cfg["workers"][job["agent"]]["harness"] == "codex" and not schedule_busy(
            tx, proj["id"], name, job
        ):
            return True
    return False


class WorkerPriority:
    """Check account demand under the reservation lock using pre-probed resources."""

    def __init__(self, store, metrics):
        self.metrics = metrics
        self.capacity = {root: free for _, root, _, free in workspace_readings(store)}

    def pending(self, tx, limits, since):
        # A Worker can finish or release its slot for verification in the same
        # pulse. Include older reservations still waiting for a supervisor,
        # but not failed launches or cancelled unclaimed reservations.
        if tx.one(
            """SELECT 1 FROM runs WHERE
               ((project IN (SELECT id FROM projects) AND start>=? AND heartbeat IS NOT NULL)
                OR (handled=0 AND heartbeat IS NULL AND cancel=''))
               AND kind='worker' AND json_extract(config,'$.harness')='codex' LIMIT 1""",
            since,
        ):
            return True
        for proj in tx.all("SELECT id,config,paused FROM projects WHERE removed IS NULL AND paused=0"):
            if due_codex_work(tx, proj):
                return True
            board = cards.board(tx, proj["id"])
            cfg = proj["config"]
            request = planning_request(tx, proj, board)
            if request:
                _, spec, _, _, urgent = request
                # Active turns will finish, but the planner must still fit
                # beside the slots reserved for urgent work.
                if cfg["workers"][spec["agent"]]["harness"] == "codex" and not slot_refusal(
                    tx, proj, limits, keep_free=urgent, count_active=False
                ):
                    return True
            # Keep priority while waiting for a slot, including operator
            # replies. A missing scratch disk or a quiet-host wait isn't ready.
            for card, message, _, _, worker in worker_candidates(tx, proj, board):
                if not worker or worker["harness"] != "codex" or not (message or card["eligible"]):
                    continue
                _, readings = card_resources(tx, cfg, card, self.metrics, self.capacity)
                if not refusal(readings, limits):
                    return True
        return False


@dataclass(frozen=True)
class CodexCheck:
    # Keep only numeric readings here, never account identifiers. Workers
    # use the shared pulse reading, including during an operator wake-up.
    sources: tuple[dict, ...] = ()
    priority: WorkerPriority | None = None
    fallback_to_sample: bool = True
    scheduled_profile: staff_models.QuotaRoute | None = None


WORKER_CODEX = CodexCheck()


@dataclass(frozen=True)
class StaffCheck:
    route: staff_models.QuotaRoute
    codex: CodexCheck | None


@dataclass(frozen=True)
class ForumRequest:
    topic: str


def quota_refusal(tx, limits, check=WORKER_CODEX):
    allowance = limits["codex_allowance_percent"]
    if not allowance:
        return None
    sample = quota.latest(tx)
    # Starts during this dispatch have priority even on a machine-only pulse.
    # A previous pulse's active Worker is not a waiting reservation.
    since = max(sample.since if sample else tx.at, tx.option("pulse", 0))
    measured = [w for raw in check.sources for w in quota.windows(raw, allowance, tx.at, tx.at)]
    if not measured and check.fallback_to_sample and sample:
        measured = list(quota.windows(sample.readings, allowance, sample.at, tx.at))
    if window := quota.limiting_window(measured, allowance):
        return dict(
            reason="codex_quota",
            quota_window=window.key,
            used_percent=window.used,
            threshold_percent=round(window.threshold, 4),
            pickup_at=window.pickup(allowance),
        )
    # A newer Staff reading does not erase starts during the shared poll.
    if measured and check.priority and check.priority.pending(tx, limits, since):
        return dict(reason="codex_priority")
    return None


def refusal(metrics, limits):
    for reading, threshold, reason in (
        ("available_mib", "memory_mib", "memory"),
        ("disk_mib", "disk_mib", "disk"),
    ):
        if metrics[reading] < limits[threshold]:
            return reason
    if limits["cpu_percent"] and metrics["cpu_percent"] >= limits["cpu_percent"]:
        return "cpu"
    limit = limits["cpu_temperature_c"]
    if limit and max(metrics.get("cpu_temperatures_c", {}).values(), default=0) >= limit:
        return "cpu_temperature"
    if "workspace_mib" in metrics:
        if metrics["workspace_mib"] is None:
            return "workspace_unavailable"
        if metrics["workspace_mib"] < limits["disk_mib"]:
            return "workspace_disk"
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


def complete(
    store,
    request,
    raw=None,
    *,
    error="",
    metrics=None,
    at=None,
    observed=None,
    unless_cancelled=False,
    check_wait=None,
    shell_groups=None,
):
    """Durably publish a terminal result, even if the gateway is down."""
    with store.transaction("supervisor", at=at, check_wait=check_wait) as tx:
        run = tx.one(
            "SELECT state,owner,heartbeat,cancel,project,card FROM runs WHERE request=? AND handled=0",
            request,
        )
        if not run or (unless_cancelled and run["cancel"]):
            return False
        if observed and any(run[k] != observed[k] for k in ("state", "owner", "heartbeat")):
            # A supervisor claimed the reservation or checked in while we probed.
            return False
        saved = tx.execute(
            "INSERT OR IGNORE INTO completions VALUES(?,?,?,?,?)",
            request,
            tx.at,
            raw,
            error[:1000],
            encode(metrics or {}),
        ).rowcount
        if saved and shell_groups:
            ollama_shell.remember_groups(tx, run["project"], run["card"], shell_groups)
        return bool(saved)


@dataclass
class _CheckTransition:
    """One live check outside SQLite, valid only for this transition."""

    review: dict | None
    project: dict
    root: str
    delivery: tuple | None
    error: str = ""
    code: str = "workspace"
    conflict: dict | None = None
    retained: dict | None = None
    problems: list | None = None
    drafts: tuple | None = None

    @classmethod
    def request(cls, tx, row, review, destination, checked, links=None):
        refs = row["links"] if links is None else links
        delivery = None
        if row["source"] and flow.step(destination).get("wait") == "delivery" and any(pull_links(refs)):
            proposed = review and review["metrics"].get("retained")
            if proposed:
                conflict = tx.option("conflict-approval-" + row["id"], {})
                if conflict.get("run") != proposed["conflict_run"]:
                    proposed = None
            delivery = (row["id"], row["generation"], row["source"], refs, proposed)
        if not review and not delivery:
            return
        project = tx.project(row["project"])
        root = workspace.card_root(tx, row["id"])
        if (
            checked
            and (checked.review or {}).get("id") == (review or {}).get("id")
            and checked.project["revision"] == project["revision"]
            and checked.root == root
            and checked.delivery == delivery
        ):
            if delivery and not checked.error:
                tx.set_option(
                    "ci-" + row["id"],
                    checked.problems if checked.problems is not None else {"unavailable": True},
                )
            return checked
        return cls(review, project, root, delivery)


@dataclass
class _CheckStack:
    project: dict
    parent: dict
    child: dict

    @property
    def key(self):
        return (
            self.project["revision"],
            self.parent["ci_block_run"],
            encode(self.parent["acceptance"]),
            self.child["id"],
            self.child["generation"],
            encode(self.child["links"]),
        )

    def verify(self, store, apps, github):
        from .manager import Manager

        cfg = self.project["config"]
        try:
            gh = github or GitHub(cfg, apps.grants(cfg, "GitHubManager"), apps.client)
            Manager(store, self.project["id"], gh, cfg, apps=apps).verify_ci_blocked_stack(
                self.parent, child=self.child
            )
        except (Error, KeyError, TypeError):
            return False
        return True


def _restore_quiet_wait(tx, row, run, error=""):
    """Return an interrupted workload to admission before its run context expires."""
    if limits := run["context"].get("quiet_host"):
        wait = dict(limits=limits, after=tx.at, previous_error=error)
        tx.set_option("quiet-host-" + row["id"], wait)
        cards.change(
            tx, row, phase="quiet_host", reason=run["context"]["reason"], feedback=cards.feedback(tx, row)
        )
        tx.event("host.wait", row["project"], card=row["id"], run=run["id"], limits=limits, after=tx.at)


def _stall(tx, row, run, *, cause, initiator, **fields):
    """Timestamp the actual stop, which can be much later than the request."""
    stalled = row["phase"] == "stalled"
    cards.change(tx, row, phase="stalled", **fields)
    if stalled:
        return
    position = row["snapshot"] or row["selection"] or {}
    tx.event(
        "pipeline.stalled",
        row["project"],
        card=row["id"],
        run=run["id"],
        generation=row["generation"],
        pipeline=position.get("active"),
        step=position.get("state"),
        target="Stalled",
        cause=cause,
        initiator=initiator,
    )


def _rejected(tx, row, run, reply):
    """Wait for the operator. A changed PR is a lead, never a Worker reply."""
    card = row["id"]
    reason = reply["error"] + " Check the provider decision. Leave the card stalled if it still applies."
    if row["source"] and library.has(run["config"], "delivery"):
        # A missing handoff ends any offer to keep the pre-conflict approval.
        cards.forget_conflict(tx, row)
        changed = reply["metrics"].get("changed_heads")
        reason += (
            f" For permitted work, use Retry step or restart at {run['config']['step']} for a new Developer handoff."
            " Review alone cannot recover it. Each current commit needs fresh independent review."
        )
        if changed is None:
            reason += " GitHub comparison unavailable. Check the PRs manually."
        for url, heads in (changed or {}).items():
            reason += f"\n{url} changed from {heads['recorded']} to {heads['observed']}."
        tx.set_option("delivery-recovery-" + card, {"observations": changed or {}})
    else:
        reason += " Only the operator can retry this step or restart the card."
    tx.set_option("rejection-" + card, {"reason": run["context"].get("reason", "")})
    _stall(
        tx,
        row,
        run,
        cause="Provider rejection",
        initiator=tx.actor,
        purpose="task",
        reason=reason,
        feedback=protocol.turn_feedback(run["context"]),
    )
    forum.automatic(
        tx,
        "rejection-" + card,
        "Codex rejected a Worker request",
        reason,
        forum.OPERATOR,
        project=row["project"],
        card=card,
        run=run["id"],
    )


def _retry(tx, row, run, reason, fault, *, approval_changed=False):
    # Keep prior findings across failures, replacing only the correction for this attempt.
    feedback = dict(protocol.turn_feedback(run["context"]), fault=fault)
    if approval_changed:
        feedback["approval_changed"] = True
    if fault.get("code") == "draft_delivery" and "reply_draft_delivery" not in run["context"].get(
        "prompt_templates", {}
    ):
        # The saved workflow cannot explain the draft requirement. Resume only
        # on explicit retry, retaining findings but no unsupported correction.
        feedback.pop("fault")
        return _stall(
            tx,
            row,
            run,
            cause="Delivery needs draft PRs",
            initiator=tx.actor,
            purpose="resend",
            reason=reason + " This saved workflow lacks draft guidance. After conversion, choose Retry step.",
            feedback=feedback,
        )
    failures = row["failures"] + 1
    if failures > settings(tx)["retries"]:
        _stall(
            tx,
            row,
            run,
            cause="Retry limit reached",
            initiator=tx.actor,
            failures=failures,
            purpose="resend",
            reason=reason,
            feedback=feedback,
        )
        incident(tx, run, "Repeated missing or invalid replies")
    else:
        cards.change(tx, row, failures=failures, purpose="resend", reason=reason, feedback=feedback)
        _restore_quiet_wait(tx, row, run, reason)
        tx.event("result.retry", run["project"], card=row["id"], run=run["id"], attempt=failures)


def _restore_review(tx, row, review):
    cfg = review["config"]
    previous = cards.status_position(row)
    snap = {**row["snapshot"], "active": cfg["pipeline"], "state": cfg["step"]}
    cards.enter(tx, row, snap)
    cards.record_move(tx, row, previous, "pipeline.review_restored")
    # Intervening steps reset failures. Keep the original review's correction budget.
    cards.change(tx, row, failures=cfg.get("attempt", 1) - 1)
    tx.execute("DELETE FROM options WHERE name=?", "review-" + row["id"])


def request_scope_review(tx, row):
    """Repeat the independent check for an older approval whose review receipt is missing."""
    snap = row["snapshot"]
    review = _last_review(tx, row)
    proof = row["acceptance"]
    if (
        not review
        or not library.has(review["config"], "review")
        or not any("review" not in p for p in proof["pulls"].values())
        # On older releases only a restart or rework recorded the PR list.
        or set(review["metrics"].get("reviewed_pulls", proof["pulls"])) != proof["pulls"].keys()
    ):
        raise Error("No matching independent review to renew.")
    previous = dict(active=snap["active"], state=snap["state"], proof=proof, links=row["links"])
    _restore_review(tx, row, review)
    tx.set_option("scope-review-" + row["id"], previous)


def _resume_scope(tx, row, run, result):
    refs = result.get("links", row["links"])
    # Resume the same operation with the incomplete agreement. A fresh
    # review cannot itself approve the scope or release a queued delivery.
    saved = tx.option("scope-review-" + row["id"])
    if not saved or row["links"] != saved["links"] or refs != saved["links"]:
        raise Error("The delivery set changed during scope review.")
    previous = cards.status_position(row)
    snap = dict(row["snapshot"], active=saved["active"], state=saved["state"])
    cards.enter(tx, row, snap, approval=saved["proof"])
    if cards.current(row).get("operation") == "merge":
        cards.change(
            tx, row, phase="blocked", reason="The renewed review still lacks operator scope confirmation."
        )
    cards.record_move(tx, row, previous, "approval.reviewed", run=run["id"])


def _review_for(tx, row, destination):
    """Find the review that led through custom steps or local checks to this decision."""
    snap = row["snapshot"]
    if not snap or flow.phase(destination) != "approval":
        return None
    return _last_review(tx, row)


def _last_review(tx, row):
    snap = row["snapshot"]
    review = tx.one(
        """SELECT * FROM runs WHERE card=? AND generation=? AND state='finished'
           AND result!='held' AND json_extract(config,'$.graph_revision')=?
           AND json_extract(metrics,'$.published') IN ('review','findings')
           ORDER BY rowid DESC LIMIT 1""",
        row["id"],
        row["generation"],
        snap["revision"],
    )
    saved = tx.option("review-findings-" + row["id"])
    if review and saved and saved["run"] == review["id"]:
        review["context"]["feedback"] = {"findings": saved["findings"]}
    return review


def checked_transition(store, apps, apply, *, github=None):
    """Run Git outside SQLite, then revalidate the transition in a fresh transaction."""
    checked = None
    while True:
        result = apply(checked)
        if not isinstance(result, _CheckTransition):
            if checked and checked.drafts:
                manager, pulls = checked.drafts
                card, generation, source, links, _ = checked.delivery
                # The transition is durable now. Never publish readiness for an
                # abandoned transition, a held card or an obsolete delivery.
                try:
                    row = manager.card(card)
                    if row["generation"] == generation and row["links"] == links and row["source"] == source:
                        manager.refresh_pulls(row, pulls)
                except Error:
                    pass  # The scheduled Manager reconciles pending drafts.
            return result
        checked = result
        cfg = checked.project["config"]
        if checked.review:
            try:
                workspace.verify_review(store, checked.review, cfg, apps)
            except Error as exc:
                checked.error = str(exc)
                if isinstance(exc, workspace.ReviewFailure):
                    checked.code = exc.code
                continue
        if checked.delivery:
            from .manager import Manager

            card, generation, source, links, proposed = checked.delivery
            try:
                gh = github or GitHub(cfg, apps.grants(cfg, "GitHubManager"), apps.client)
                manager = Manager(store, checked.project["id"], gh, cfg, apps=apps)
                checked.conflict, pulls = conflicts.find(manager, card, source, links)
                if proposed and not checked.conflict:
                    row = manager.card(card)
                    if row["generation"] == generation and row["source"] == source:
                        manager.preflight(dict(row, links=links, acceptance=proposed), review=checked.review)
                        checked.retained = proposed
                if not checked.conflict and not checked.retained:
                    checked.problems = ci.inspect(gh, cfg, pulls)
                    if any(p["draft"] for p in checked.problems):
                        checked.drafts = manager, pulls
            except Error:
                # An inaccessible PR cannot establish a conflict. The Manager
                # still has to verify the complete delivery before confirmation.
                continue


def _retain_approval(tx, row, proof):
    """Follow the decision's configured route without recording a new human decision."""
    cards.change(tx, row, acceptance=proof)
    tx.event(
        "approval.retained",
        row["project"],
        card=row["id"],
        run=proof["conflict_review"],
        pulls=proof["pulls"],
    )
    cards.advance(tx, row, "approve")


def before_approval(tx, store, row, destination, checked, reason=""):
    """Allow an automatic transition, request a live check, or reroute for correction."""
    review = _review_for(tx, row, destination)
    request = _CheckTransition.request(tx, row, review, destination, checked)
    if not request:
        return True
    if request is not checked:
        return request
    if checked.conflict:
        previous = cards.status_position(row)
        cards.enter(tx, row, destination)
        cards.record_move(tx, row, previous, "pipeline.preflight", cause="Delivery conflict")
        cards.return_delivery(tx, row, checked.conflict)
        return False
    if not checked.error:
        return True
    approval_changed = bool(reason)
    reason = f"{reason}\n{checked.error}" if reason else checked.error
    _restore_review(tx, row, review)
    fault = {"field": "/status", "category": "evidence", "code": checked.code}
    failure(tx, store, review, {"raw": "", "metrics": {}}, fault, reason)
    _retry(tx, row, review, reason, fault, approval_changed=approval_changed)
    return False


class Scheduler:
    def __init__(self, store, transport, *, probe=None, memory=None, apps=None, github=None):
        self.store = store
        self.transport = transport
        self.probe = probe or (lambda: measure(store.root))
        self.memory = memory
        self.apps = apps or Apps()
        self.github = github

    def sample(self, *, quotas=None, quota_started_at=None):
        value = self.probe()
        if disks := workspace_disks(self.store):
            value["workspace_disks"] = disks
        with self.store.transaction() as tx:
            if quotas is not None:
                quota.record(tx, value, quotas, quota_started_at, settings(tx))
            value["slots"] = {
                r["id"]: slots(tx, r["id"]) for r in tx.all("SELECT id FROM projects WHERE removed IS NULL")
            }
            tx.execute("INSERT OR REPLACE INTO samples VALUES(?,?)", tx.at, encode(value))
        return value

    def reserve_local(self, prompt, model="", *, http_only=False):
        """One installation-local text turn. No project, job, timer, Staff or App identity."""
        if not prompt.strip() or len(prompt) > 32000:
            raise Error("Supply a local task of 1–32,000 characters.")
        worker = Worker.parse(dict(harness="ollama", model=model))
        worker.update(trigger="manual", assignment="routine", http_only=http_only)
        # A standalone CLI can outlive a paused gateway, or be killed before
        # collecting its reply. Reclaim only its own slot before starting.
        self.reconcile(local_only=True)
        metrics = self.probe()
        with self.store.transaction("operator") as tx:
            if slots(tx, ""):
                raise Error("Another local task is in progress.")
            limits = settings(tx)
            if slot_refusal(tx, None, limits):
                raise Error("All global Worker slots are in use. Try again when a slot is free.")
            if why := refusal(metrics, limits):
                raise Error(f"Local task paused by Galère’s {why} limit.")
            return self._reserve(tx, "", "Local", prompt=logs.redact(prompt), local=worker)

    def _reserve(
        self,
        tx,
        project,
        name,
        *,
        card=None,
        job=None,
        due=None,
        prompt="",
        message=None,
        trigger="schedule",
        merge=None,
        conversation=None,
        review=None,
        local=None,
    ):
        ident = self.store.ident
        cfg = tx.project(project)["config"] if project else settings(tx)
        staff = name in STAFF
        kind = "staff" if staff else "worker"
        snap = (card and card["snapshot"]) or {}
        workers = snap.get("workers", cfg.get("workers", {}))
        agent = (local or (cfg["staff"] if staff else workers)[name]).copy()
        agent.setdefault("role", name)
        agent.setdefault("harness", "hermes")
        agent["cron_prompt"] = prompt
        agent["version"] = snap.get("version") or (
            tx.project(project)["revision"] if project else "installation"
        )
        agent["identity"] = (
            {r["name"]: selected_app(cfg, r, name)["slug"] + "[bot]" for r in cfg.get("resources", [])}
            if not staff or name == "GitHubManager"
            else {}
        )
        context = dict(
            links=card["links"] if card else {},
            roles={k: v["role"] for k, v in workers.items()},
        )
        if job:
            agent["trigger"] = trigger
        if conversation:
            context["forum"] = conversation
            agent["topic"] = conversation["topic"]
        if review:
            agent["review"] = review
        if merge:
            agent["template_project"] = merge["project"]
            agent["template_file"] = merge["case"]["file"]
            context["merge"] = merge
        if staff:
            agent["staff_resource"] = prompt_templates.STAFF_FILE
            texts = prompt_templates.installation(self.store.root)
            tx.clear(prompt_templates.STAFF_FILE)
            if project:
                context["installation_templates"] = {key: texts[key] for key in prompt_templates.SHARED}
            else:
                context["base_prompts"] = prompts.installation_instructions(name, texts)
                context["installation_templates"] = {
                    key: text
                    for key, text in texts.items()
                    if key not in ("Technician", "RepairService", "forum")
                }
                if review:
                    agent["cron_prompt"] = prompts.repair_review(texts, review)
        if local:
            context["installation_templates"] = prompt_templates.local_instructions(self.store.root)
        if project:
            # Snapshot only non-secret execution inputs. Credentials are scoped
            # and exchanged at launch. No model prompt or raw output in events.
            context["project"] = {
                k: cfg[k] for k in ("name", "resources", "apps", "operator", "label", "instructions")
            }
            context["project"]["workers"] = {name: {"app": cfg["workers"].get(name, {}).get("app")}}
            source = snap or cfg
            context["prompt_templates"] = source.get("prompt_templates", {})
            if snap and "prompt_templates" not in snap:
                # A pre-template run still pending at upgrade may have preserved evidence
                # of the old advice. Never borrow the current project's instructions.
                if tx.one(
                    """SELECT 1 FROM runs WHERE card=? AND generation=?
                              AND json_extract(config,'$.legacy_quiet_host')=1 LIMIT 1""",
                    card["id"],
                    card["generation"],
                ):
                    context["prompt_templates"] = prompt_templates.legacy(True)
            if staff:
                context["base_prompts"] = prompts.instructions(cfg, (name, "forum"))
            elif "workers" not in snap:
                role = "Architect" if job and cfg["schedules"][job]["assignment"] == "plan" else agent["role"]
                context["base_prompts"] = prompts.instructions(
                    cfg, ("common", "github", role, "planning", "plan_format")
                )
            if "workers" in snap:
                context["project"]["instructions"] = snap["instructions"]
                context["base_prompts"] = snap["base_prompts"]
                if "prompt_version" in snap:
                    agent["prompt_version"] = snap["prompt_version"]
            if name == "GitHubManager":
                context["project"]["mergeability_analysis"] = cfg.get("mergeability_analysis", False)
                for key in ("default_pipeline", "external_issues", "umbrella_pipeline"):
                    context["project"][key] = cfg[key]
            if not staff and job:
                agent["assignment"] = cfg["schedules"][job]["assignment"]
            if agent.get("assignment") == "plan":
                context["planning"] = planning_context(tx, project, name, trigger)
        if card and not message:
            snap = card["snapshot"]
            state = flow.step(snap)
            agent.update(
                pipeline=snap["active"],
                step=snap["state"],
                graph_revision=snap["revision"],
                attempt=card["failures"] + 1,
            )
            context["contract"] = protocol.contract(snap, external=bool(card["source"]))
            agent["definition"] = state["step"]
            agent["publications"] = state["publications"]
            context["step_prompt"] = state["prompt"]
            context["feedback"] = cards.feedback(tx, card)
            context["reason"] = card["reason"]
            if card["source"] and library.has(state, "delivery"):
                if recovery := tx.option("delivery-recovery-" + card["id"]):
                    context["recovery"] = recovery.get("observations", {})
            if card.get("quiet_host"):
                context["quiet_host"] = card["quiet_host"]["limits"]
                if not context["feedback"]:
                    context["feedback"] = {"findings": card["reason"]}
            if (
                library.has(state, "review")
                and card["source"]
                and (card["generation"] > 1 or tx.option("restart-publications-" + card["id"]))
            ):
                context["fresh_review"] = True
                prior = tx.option("restart-review-" + card["id"])
                if prior:
                    context["restart_review"] = prior["links"]
                elif conflict := cards.conflict_review(tx, card):
                    context["conflict"] = conflict
            if library.has(state, "review") and (renew := tx.option("scope-review-" + card["id"])):
                context["scope_review"] = {url: p["head"] for url, p in renew["proof"]["pulls"].items()}
            if library.has(state, "assessment"):
                context["assessment"] = dict(plan=cards.plan(tx, card), subtasks=card.get("subtasks", {}))
            if library.has(state, "findings"):
                context["verification"] = cards.plan(tx, card)
            if library.has(state, "proposal", "plan"):
                agent["report_stage"] = "apply" if library.has(state, "plan") else "review"
                context["report_reason"] = card["reason"]
                context["leave_unchanged"] = [
                    r["source"]
                    for r in tx.all(
                        "SELECT source FROM cards WHERE project=? AND source IS NOT NULL AND hold!=''",
                        project,
                    )
                ]
        elif not staff and (job or local):
            context["contract"] = protocol.schedule(context.get("prompt_templates"))
        if card:
            context["source"] = card["source"]
            if card["purpose"] == "resend" and card["reason"]:
                context["previous_error"] = card.get("quiet_host", {}).get("previous_error", card["reason"])
            context["evidence"] = card["acceptance"]
            context["dependencies"] = [
                d["links"]
                for d in tx.all(
                    """SELECT c.links FROM cards c JOIN dependencies d
                    ON d.prerequisite=c.id WHERE d.card=? ORDER BY c.id""",
                    card["id"],
                )
            ]
            for url, edge in tx.option(issue_dependencies.key(card["id"]), {}).items():
                refs = {"task": url}
                for index, link in enumerate(edge["pulls"], 1):
                    refs["delivery" if index == 1 else f"delivery-{index}"] = link
                context["dependencies"].append(refs)
        session = None if staff else session_for(tx, ident, project, card, name, agent["harness"])
        purpose = "dialogue" if message else card["purpose"] if card else "schedule"
        if message:
            if session != message["session"]:
                raise Error("The selected conversation is no longer available")
            context["input"] = message["body"]
            tx.execute("DELETE FROM messages WHERE id=?", message["id"])
        run, request = ident(), ident()
        card_id = card and card["id"]
        if kind == "worker" and not message:
            previous = None
            if card and purpose == "resend" and card["failures"]:
                previous = runs.previous_attempt(tx, card_id, card["generation"], name, agent, context)
            agent["attempt_group"] = previous["config"].get("attempt_group", run) if previous else run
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

    def _schedule_admission(self, reserve, *, manual=False, deferred=None, compare_accounts=None):
        """Only a ready Staff occurrence can ask for a provider check.

        As in checked_transition, do external work without a transaction and
        repeat the actual reservation with the result. A new selection cannot
        reuse a previous reading or jump ahead of the Worker pass.
        """
        checked = None
        metrics = self.probe()
        for attempt in range(3):
            with self.store.transaction("operator" if manual else "scheduler") as tx:
                result = reserve(tx, metrics, checked)
            if isinstance(result, ForumRequest):
                self.deliver_forum(result.topic)
                metrics = self.probe()
                continue
            if not isinstance(result, staff_models.QuotaRoute):
                if result:
                    self.launch(result)
                return result["id"] if manual and result else None
            if attempt == 2:
                break
            route = result
            paced = route == deferred or staff_models.uses_codex(route)
            if paced and not manual and deferred is None:
                return route
            report = staff_models.codex_quota(route) if paced else None
            # Run now has no pulse to supply the CLI login. Compare the
            # current reports without storing identity in the sample.
            worker_quota = (
                compare_accounts(report) if report and report.account and compare_accounts else None
            )
            metrics = self.probe()
            check = None
            if report:
                same = report.same_account(worker_quota)
                priority = WorkerPriority(self.store, metrics) if same is not False and not manual else None
                # Hermes may report only the short window. Keep all valid
                # limits on a confirmed match, including CLI-only windows.
                sources = (report.windows, worker_quota.windows) if same else (report.windows,)
                check = CodexCheck(
                    sources,
                    priority,
                    fallback_to_sample=same is None,
                    scheduled_profile=None if manual else route,
                )
            checked = StaffCheck(route, check)
        if manual:
            raise Error("The Staff provider changed during admission. Refresh and try again.")
        # Leave a repeatedly edited timer due for the next pulse.
        return None

    def _admit(self, tx, proj, metrics, *, job, staff=False, check=None, scheduled=False):
        limits = settings(tx)
        project = proj["id"] if proj else ""
        if not staff:
            if reason := slot_refusal(tx, proj, limits):
                return reason
            cfg = proj["config"]
            if cfg["workers"][cfg["schedules"][job]["agent"]]["harness"] == "codex":
                if scheduled and quota.deferred(tx, limits):
                    return "codex_quota"
                check = WORKER_CODEX
        return self._resources(tx, project, metrics, limits, job=job, check=check)

    def _resources(self, tx, project, metrics, limits, *, card=None, job=None, check=None):
        why = refusal(metrics, limits)
        if not why and check and (denied := quota_refusal(tx, limits, check)):
            why = denied.pop("reason")
            if why == "codex_quota" and check.scheduled_profile:
                quota.defer_profile(tx, project, check.scheduled_profile, limits, denied["pickup_at"])
            metrics = {**metrics, **denied}
        if why:
            # Keep full sensor histories in samples and just the peak in the event.
            metrics = metrics.copy()
            if temperatures := metrics.pop("cpu_temperatures_c", None):
                metrics["hottest_cpu_c"] = max(temperatures.values())
                metrics["temperature_limit_c"] = limits["cpu_temperature_c"]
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

    def _loop(self, tx, project, card):
        repeat = loops.repeated(tx, card)
        if not repeat:
            return False
        reason, source_run = repeat
        if (cards.tracking(card) or card.get("quiet_host")) and card["reason"]:
            reason += " " + card["reason"]
        cards.change(tx, card, phase="stalled", reason=reason)
        tx.notice(
            "incident-" + card["id"],
            "workflow",
            "Pipeline loop · " + card["title"],
            project=project,
            card=card["id"],
        )
        incident(tx, {"project": project, "id": source_run, "card": card["id"]}, reason)
        return True

    def reserve_next(self, project, *, sample=None):
        sample = sample or QuietSample()
        stacks = {}

        def reserve(checked):
            while True:
                result = self._reserve_next(project, checked, sample, stacks)
                if isinstance(result, _CheckStack):
                    stacks[result.key] = result.verify(self.store, self.apps, self.github)
                elif result is sample:
                    sample.measure(self.store)
                    # PR heads can change while sampling CPU load.
                    stacks.clear()
                else:
                    return result

        return checked_transition(self.store, self.apps, reserve, github=self.github)

    def _reserve_next(self, project, checked, sample, stacks):
        def before_advance(tx, row, result):
            if not row["snapshot"]:
                return True
            dest = flow.destination(row["snapshot"], result)
            decision = before_approval(tx, self.store, row, dest, checked)
            if (
                decision is True
                and checked
                and checked.retained
                and flow.step(dest).get("wait") == "delivery"
            ):
                cards.advance(tx, row, result)
                _retain_approval(tx, row, checked.retained)
                return False
            return decision

        metrics = self.probe()
        capacity = {root: free for _, root, _, free in workspace_readings(self.store, project)}
        refused = set()
        with self.store.transaction() as tx:
            proj = scheduled_project(tx, project)
            if not proj or tx.option("cron", {}).get("enabled") is False:
                return None
            cfg = proj["config"]
            pending = cards.settle(
                tx,
                project,
                before_advance=before_advance,
                updating_plans=planning_busy(tx, project, "assess"),
            )
            if pending:
                return pending
            limits = settings(tx)
            if card := queues.next_card(tx, project):
                if not self._loop(tx, project, card):
                    if self._resources(tx, project, metrics, limits, card=card):
                        return None
                    return queues.reserve(tx, proj, card)
            if slot_refusal(tx, proj, limits):
                return None
            codex_waiting = quota.deferred(tx, limits)
            rows = cards.board(tx, project)
            for card, message, snap, name, worker in worker_candidates(tx, proj, rows):
                if message and not worker:
                    tx.execute("DELETE FROM messages WHERE id=?", message["id"])
                    tx.event("session.unavailable", project, card=card["id"], worker=name)
                    continue
                if not worker:
                    position = " / ".join(filter(None, (card["active_pipeline"], card["node"])))
                    reason = f"Unavailable Worker or incompatible pipeline at {position}"
                    cards.change(tx, card, phase="invalid", reason=reason)
                    tx.event("pipeline.invalid", project, card=card["id"], worker=name)
                    incident(tx, {"project": project, "card": card["id"]}, reason)
                    continue
                if codex_waiting and worker["harness"] == "codex":
                    continue
                quiet = card.get("quiet_host") if not message else None
                if not message and (not quiet or sample.at is not None):
                    prerequisites = [
                        rows[key]
                        for key in card["dependencies"]
                        if key in rows and rows[key].get("ci_block_run")
                    ]
                    if any(parent["waiting"] for parent in prerequisites):
                        continue
                    checks = [_CheckStack(proj, parent, card) for parent in prerequisites]
                    if any(stacks.get(check.key) is False for check in checks):
                        continue
                    if request := next((check for check in checks if check.key not in stacks), None):
                        return request
                if not message and self._loop(tx, project, card):
                    continue
                root, readings = card_resources(tx, cfg, card, metrics, capacity)
                if root in refused:
                    continue
                reason = self._resources(
                    tx,
                    project,
                    readings,
                    limits,
                    card=card,
                    check=WORKER_CODEX if worker["harness"] == "codex" else None,
                )
                if reason == "codex_quota":
                    codex_waiting = True
                    continue
                if reason in {"workspace_disk", "workspace_unavailable"}:
                    # Other cards may still be using an earlier scratch directory.
                    refused.add(root)
                    continue
                if reason:
                    return None
                if quiet:
                    # Two resumed benchmarks would immediately compete, even
                    # across projects. An evidence check uses no Worker slot.
                    if tx.one("""
                        SELECT 1 FROM runs WHERE handled=0 AND json_type(context,'$.quiet_host') IS NOT NULL
                        AND json_type(context,'$.pending_check') IS NULL LIMIT 1
                    """):
                        continue
                    # A failed launch releases its slot synchronously. Its sample
                    # cannot authorize a resend or a second benchmark in this pass.
                    if sample.consumed:
                        continue
                    if sample.at is None:
                        return sample
                    # Discard stale observations after slow launches or lock contention.
                    if not quiet["after"] <= sample.at <= tx.at <= sample.at + 10:
                        continue
                    allowed, reading = sample.check(quiet["limits"])
                    if not allowed:
                        if quiet.get("reading") != reading:
                            tx.set_option("quiet-host-" + card["id"], dict(quiet, reading=reading))
                        continue
                    sample.consumed = True
                    cards.change(tx, card, phase=flow.phase(snap))
                    tx.event("host.resumed", project, card=card["id"], reading=reading)
                if not card["snapshot"]:
                    cards.bind(tx, card, proj)
                    if root:
                        tx.set_option("workspace-" + card["id"], dict(root=root, project=project))
                return self._reserve(tx, project, name, card=card, message=message)
        return None

    def _automatic(self, tx, project, name, **kwargs):
        """Refuse a broken Staff policy locally without aborting the scheduler pulse."""
        try:
            return self._reserve(tx, project, name, **kwargs)
        except prompt_templates.InvalidOverride as exc:
            if kwargs.get("trigger") == "manual":
                raise
            tx.notice(prompt_templates.STAFF_FILE, "configuration", str(exc))
            return None

    def _occurrence(
        self,
        tx,
        project,
        name,
        job,
        due,
        metrics,
        *,
        missed=False,
        trigger="schedule",
        checked=None,
        deferred=None,
    ):
        reason = "missed" if missed else ""
        agent = job["agent"]
        proj = tx.project(project) if project else None
        if tx.option("cron", {}).get("enabled") is False or (proj and proj["paused"]):
            reason = "paused"
        if not reason and schedule_busy(tx, project, name, job):
            reason = "running"
        if not reason:
            check = None
            if agent in STAFF:
                limits = settings(tx)
                ready = not refusal(metrics, limits)
                if ready and trigger == "schedule":
                    # A reply may have arrived after the first delivery pass,
                    # including while Hermes was checking this profile.
                    for case in forum.pending(tx):
                        if case["project"] == project and case["member"] == agent:
                            return ForumRequest(case["topic"])
                if ready and limits["codex_allowance_percent"]:
                    cfg = proj["config"] if proj else limits
                    route = staff_models.quota_route(tx, project, agent, cfg["staff"][agent]["provider"])
                    if route == deferred and quota.profile_deferred(tx, project, route, limits):
                        reason = "codex_quota"
                    elif not checked or checked.route != route:
                        return route
                    else:
                        check = checked.codex
            if not reason:
                reason = self._admit(
                    tx,
                    proj,
                    metrics,
                    job=name,
                    staff=agent in STAFF,
                    check=check,
                    scheduled=trigger == "schedule",
                )
        run = None
        if not reason:
            run = self._automatic(
                tx, project, agent, job=name, due=due, prompt=job["prompt"], trigger=trigger
            )
            if run is None:
                reason = prompt_templates.STAFF_FILE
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
            tx.event(
                "schedule.skipped", project, job=name, worker=agent, trigger=trigger, due=due, reason=reason
            )
        return run

    def relieve_disk_pressure(self):
        """Park at most one waiting card per pulse, after routine cleanup and before admission."""
        free_by_device = {device: disk["free_mib"] for device, disk in workspace_disks(self.store).items()}
        free_by_device[str(self.store.root.stat().st_dev)] = self.probe()["disk_mib"]
        with self.store.transaction() as tx:
            floor = settings(tx)["disk_mib"]
            low = {device: free for device, free in free_by_device.items() if free < floor}
            if not low:
                return
            # Selection and parking share the write lock. Manual Park can cancel a
            # run or discard a conversation, neither of which is appropriate here.
            candidates = tx.all(
                """SELECT c.id,c.title,c.project FROM cards c JOIN projects p ON p.id=c.project
                   WHERE p.removed IS NULL AND p.paused=0 AND c.deleted IS NULL AND c.hold=''
                     AND c.phase IN ('approval','report_decision','tracking','prerequisites','blocked')
                     AND c.changed<=?
                     AND NOT EXISTS (SELECT 1 FROM runs WHERE card=c.id AND handled=0)
                     AND NOT EXISTS (SELECT 1 FROM messages WHERE card=c.id)
                     AND NOT EXISTS (SELECT 1 FROM cleanup WHERE card=c.id)
                   ORDER BY c.changed,c.id""",
                tx.at - 7 * 86400,
            )
            for row in candidates:
                card = row["id"]
                free = low.get(workspace.reclaimable_device(tx, card))
                if free is None:
                    continue
                try:
                    cards.command(tx, row["project"], card, "park")
                except ollama_shell.BackgroundCommand:
                    continue
                tx.notice(
                    "disk-" + card,
                    "parked",
                    f"Low disk space ({free:g} MiB free, minimum {floor} MiB). Unpark to resume {row['title']}",
                    project=row["project"],
                    card=card,
                )
                break
            else:
                return
        workspace.clean(self.store)

    def start_work(self, *, checked_at=None, worker_quota=None):
        pause_invalid_scratch(self.store)
        with self.store.transaction(read=True) as tx:
            # Hermes can tick just before a minute boundary. Allow one poll
            # interval and a little CLI startup time, measured at pulse entry.
            interval = tx.option("cron", {}).get("minutes", 1) * 60
            checked_at = tx.at if checked_at is None else checked_at
            cutoff = checked_at - interval - 15
            scheduled = tx.all("SELECT * FROM schedules WHERE due<=? ORDER BY due,project,job", tx.at)
        # A routine scan must not repeatedly take the same profile from a
        # queued conversation. Recovery likewise gets the first available turn.
        diagnostics.step("Deliver outstanding Forum mentions")
        self.deliver_forum()
        self.review_repairs()
        background = []
        for timer in scheduled:
            if route := self._timer(timer, cutoff):
                background.append((timer, route))
        self.plan_changes()
        diagnostics.step("Dispatch eligible work")
        self.dispatch()
        # A routine scan shares the account across projects. Give ordinary
        # dispatch first use of the reading, regardless of cron or project order.
        # The managed Hermes pulse has a 100 s timeout. Start optional profile
        # reads only in its first minute, leaving time for an in-flight call
        # and health checks. Unread timers remain due, oldest first.
        deadline = checked_at + 60

        def compare_accounts(profile):
            # A machine-only pulse has no account identity. Only compare live
            # accounts if the profile could start, once for this group of scans.
            nonlocal worker_quota
            if worker_quota is None:
                with self.store.transaction(read=True) as tx:
                    allowance = settings(tx)["codex_allowance_percent"]
                    if any(w.blocked for w in quota.windows(profile.windows, allowance, tx.at, tx.at)):
                        return None
                worker_quota = codex.quota(self.store)
            return worker_quota

        for timer, route in background:
            if self.store.now() >= deadline:
                break
            self._timer(timer, cutoff, deferred=route, compare_accounts=compare_accounts)
        self.health(checked_at=checked_at)

    def _timer(self, timer, cutoff, *, deferred=None, compare_accounts=None):
        project, name = timer["project"], timer["job"]

        def reserve(tx, metrics, checked):
            if not tx.one(
                "SELECT * FROM schedules WHERE project=? AND job=? AND due=?", project, name, timer["due"]
            ):
                return
            job = tx.project(project)["config"]["schedules"][name] if project else settings(tx)["technician"]
            due = timer["due"]
            # A long outage must not delay the first healthy pulse.
            # Summarize very old gaps and never replay a missed occurrence.
            gap = due < tx.at - 86400
            if gap:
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
                    run = self._occurrence(
                        tx,
                        project,
                        name,
                        job,
                        due,
                        metrics,
                        missed=missed,
                        checked=checked,
                        deferred=deferred,
                    )
                    if isinstance(run, (staff_models.QuotaRoute, ForumRequest)):
                        # The newest occurrence stays due until it has a
                        # decision. Earlier misses are already recorded.
                        break
                due = following
            if gap:
                tx.event("schedule.gap", project, job=name, start=timer["due"], finish=tx.at - 86400)
            if due != timer["due"]:
                tx.execute("UPDATE schedules SET due=? WHERE project=? AND job=?", due, project, name)
                timer["due"] = due
            return run

        return self._schedule_admission(reserve, deferred=deferred, compare_accounts=compare_accounts)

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
                proj = scheduled_project(tx, key)
                limits = settings(tx)
                if not proj or slot_refusal(tx, proj, limits) or refusal(metrics, limits):
                    continue
                request = planning_request(tx, proj)
                if not request:
                    continue
                name, spec, trigger, source, urgent = request
                if urgent and slot_refusal(tx, proj, limits, keep_free=urgent):
                    continue
                if proj["config"]["workers"][spec["agent"]]["harness"] == "codex" and (
                    quota.deferred(tx, limits) or quota_refusal(tx, limits)
                ):
                    continue
                run = self._occurrence(tx, key, name, spec, tx.at, metrics, trigger=trigger)
                if run:
                    tx.event("plan.triggered", key, run=run["id"], reason=trigger, source=source)
            if run:
                self.launch(run)

    def now(self, project, name):
        pause_invalid_scratch(self.store, project)

        def reserve(tx, metrics, checked):
            job = tx.project(project)["config"]["schedules"].get(name)
            if not job:
                raise Error("Choose a schedule listed in this project. Refresh Schedules if it was renamed.")
            if tx.one("SELECT * FROM occurrences WHERE project=? AND job=? AND at=?", project, name, tx.at):
                raise Error("This occurrence has already been processed")
            return self._occurrence(tx, project, name, job, tx.at, metrics, trigger="manual", checked=checked)

        return self._schedule_admission(
            reserve, manual=True, compare_accounts=lambda _: codex.quota(self.store)
        )

    def launch(self, run):
        try:
            self.transport.start(run)
        except (OSError, Error) as exc:
            if runs.retry_lost_check(self.store, run):
                return
            complete(self.store, run["request"], error="Launch failed. " + str(exc)[:300])
            self.collect(run["request"])

    def collect(self, request):
        return checked_transition(
            self.store, self.apps, lambda checked: self._collect(request, checked), github=self.github
        )

    def _collect(self, request, checked):
        memory = None
        with self.store.transaction() as tx:
            run = tx.one("SELECT * FROM runs WHERE request=? AND handled=0", request)
            reply = tx.one("SELECT * FROM completions WHERE request=?", request)
            if not run or not reply:
                return False
            project, card, key = run["project"], run["card"], run["id"]
            row = tx.one("SELECT * FROM cards WHERE id=? AND deleted IS NULL", card) if card else None
            lost_reply = reply["metrics"].pop("lost_reply", False)
            reason = reply["error"]
            outcome, state = None, "finished"
            if run["cancel"] or (card and (not row or row["generation"] != run["generation"])):
                reason, state = run["cancel"] or "superseded", "cancelled"
                if reason in {"park", "take"} and row and row["generation"] == run["generation"]:
                    _restore_quiet_wait(tx, row, run)
                if reason == "terminate" and "forum" in run["context"]:
                    forum.finish_turn(tx, run, reason)
                if reason == "terminate" and row and row["generation"] == run["generation"]:
                    # Card commands keep their diagnostic log, while Staff stop
                    # requests link directly to the run. Match only this invocation.
                    stop = tx.one(
                        """SELECT actor FROM events WHERE card=? AND (
                               (kind='run.terminate' AND run=?) OR
                               (kind='card.terminate' AND json_extract(details,'$.target_run')=?) OR
                               (kind='repair.applied' AND json_extract(details,'$.change.kind')='runs'
                                AND json_extract(details,'$.change.key.id')=?
                                AND json_extract(details,'$.change.after.cancel')='terminate'))
                           ORDER BY seq LIMIT 1""",
                        card,
                        key,
                        key,
                        key,
                    )
                    _stall(
                        tx,
                        row,
                        run,
                        cause="Run terminated",
                        initiator=stop and stop["actor"],
                        reason="Run terminated",
                    )
            elif run["kind"] == "staff":
                if "merge" in run["context"] and not reason:
                    try:
                        merge_help.record(tx, run, reply["raw"])
                    except Error as exc:
                        reason = str(exc)
                if run["config"].get("review") and run["worker"] == "RepairService":
                    reason = reassessment.finish(tx, run, reason)
                elif "forum" in run["context"]:
                    reason = forum.finish_turn(tx, run, reason)
                elif reason and "merge" in run["context"]:
                    tx.event("template.failed", run["context"]["merge"]["project"], run=key, reason=reason)
                elif reason and run["worker"] == "RepairService":
                    forum.automatic(
                        tx,
                        "failed-repair-" + key,
                        "Repair Service failed",
                        "Check the Repair Service profile and model, then inspect the run log.",
                        forum.OPERATOR,
                        run=key,
                        include=["RepairService"],
                    )
                elif reason:
                    incident(tx, run, reason, repair=run["worker"] == "Technician", scheduled=True)
                outcome = "error" if reason else "ready"
            elif run["purpose"] == "dialogue":
                outcome = "dialogue"
            elif row and reply["metrics"].get("provider_rejection"):
                _rejected(tx, row, run, reply)
            elif row and row["hold"]:
                outcome = "held"
                _restore_quiet_wait(tx, row, run)
                if row["hold"] == "controlled":
                    cards.change(tx, row, purpose="resend")
            elif run["kind"] == "merge":
                result = reply["metrics"].get("merge_result")
                if reply["metrics"].get("approval_invalidated"):
                    result = "stale"
                if not result:
                    # An interrupted publisher may have landed a subset. Its next
                    # attempt always starts by reconciling all approved PRs.
                    result = "retry"
                detail = reason or reply["metrics"].get("detail", "")
                if result == "retry" and row["failures"] >= settings(tx)["retries"]:
                    result = "blocked"
                if result == "ci_pending":
                    tx.set_option("ci-after-" + card, tx.at + 30)
                if result in {"paused", "retry", "ci_pending"}:
                    cards.change(tx, row, reason=detail, failures=row["failures"] + int(result == "retry"))
                    tx.event("merge.deferred", project, card=card, run=key, reason=detail)
                else:
                    dest = flow.destination(row["snapshot"], result)
                    decision = before_approval(tx, self.store, row, dest, checked, detail)
                    if isinstance(decision, _CheckTransition):
                        return decision
                    if decision:
                        rework = reply["metrics"].pop("rework", None)
                        cards.advance(
                            tx,
                            row,
                            result,
                            reason=detail,
                            run=key,
                            feedback={"rework": rework} if rework else None,
                        )
                    loops.record(tx, row, run, result)
                    if result == "stale":
                        tx.event("approval.invalidated", project, card=card, run=key, reason=detail)
                    elif result == "decline":
                        cards.fresh_publications(tx, row)
                        conflict = reply["metrics"].get("conflict")
                        if conflict and library.has(cards.current(row), "delivery"):
                            tx.set_option(
                                "conflict-approval-" + card,
                                dict(conflict, run=key, evidence=run["context"]["evidence"]),
                            )
                        for target in run["context"]["destinations"]:
                            tx.event(
                                "merge.returned",
                                project,
                                card=card,
                                run=key,
                                destination=target,
                                reason=detail,
                            )
                outcome = result
                reply["metrics"]["detail"] = detail
                reason = ""
            elif row and cards.tracking(row) and reply["metrics"].get("reassess"):
                cards.reconsider(tx, row, reason)
                outcome, reason = "reassess", ""
                loops.record(tx, row, run, outcome)
            elif row and cards.reporting(row) and reply["metrics"].get("approval_invalidated"):
                cards.discuss(tx, row, reason=reason)
                outcome, reason = "approval_invalidated", ""
                loops.record(tx, row, run, outcome)
            elif row and row["phase"] == "delivery" and reply["metrics"].get("approval_invalidated"):
                outcome = "approval_invalidated"
                decision = cards.reject_evidence(
                    tx,
                    row,
                    reason,
                    before_enter=lambda dest: before_approval(tx, self.store, row, dest, checked, reason),
                )
                if isinstance(decision, _CheckTransition):
                    return decision
                loops.record(tx, row, run, outcome)
                tx.event("approval.invalidated", project, card=card, run=key, reason=reason)
            else:
                result, proof = None, reply["metrics"].get("report_proof")
                assessment = reply["metrics"].get("assessment")
                publications = (proof or reply["metrics"]).pop("published_lists", {})
                fault = reply["metrics"].get("validation")
                correction = None
                if not reason:
                    tx.execute("SAVEPOINT apply_reply")
                    try:
                        result = cards.decode(reply["raw"], run)
                        if row:
                            publication = library.publication(cards.current(row), result["status"])
                            if publication:
                                if (row["source"] or publication != "delivery") and (
                                    reply["metrics"].get("published") != publication
                                ):
                                    raise protocol.InvalidReply(
                                        "/",
                                        "Missing the publication receipt for this reply.",
                                        "evidence",
                                        code="receipt",
                                    )
                            dest = flow.destination(row["snapshot"], result["status"])
                            review = (
                                dict(run, metrics=reply["metrics"])
                                if publication in {"review", "findings"}
                                else _review_for(tx, row, dest)
                            )
                            pending = _CheckTransition.request(
                                tx, row, review, dest, checked, result.get("links")
                            )
                            if pending and pending is not checked:
                                return pending
                            if pending and pending.error:
                                correction = review
                                raise protocol.InvalidReply(
                                    "/status", pending.error, "evidence", code=pending.code
                                )
                            if publication in {"proposal", "plan"} and not proof:
                                raise protocol.InvalidReply(
                                    "/", "Missing verified Architect publication", "evidence", code="receipt"
                                )
                            if library.duty(publication) == "assessment" and not assessment:
                                raise protocol.InvalidReply(
                                    "/",
                                    "Missing verified assessment of the objective.",
                                    "evidence",
                                    code="receipt",
                                )
                            if library.duty(publication) == "findings":
                                if not reply["metrics"].get("review"):
                                    raise protocol.InvalidReply(
                                        "/",
                                        "Missing verified independent review.",
                                        "evidence",
                                        code="receipt",
                                    )
                                if publication == "findings":
                                    tx.set_option("review-" + card, reply["metrics"]["review"])
                            if (
                                publication == "review"
                                and run["context"].get("scope_review")
                                and not pending.conflict
                            ):
                                _resume_scope(tx, row, run, result)
                            else:
                                cards.transition(
                                    tx,
                                    row,
                                    run,
                                    result,
                                    proof=proof,
                                    assessment=assessment,
                                    delivery_heads=reply["metrics"].get("delivery_heads"),
                                )
                            if pending and pending.conflict:
                                cards.return_delivery(tx, row, pending.conflict)
                            elif pending and pending.retained:
                                _retain_approval(tx, row, pending.retained)
                    except Error as exc:
                        tx.execute("ROLLBACK TO apply_reply")
                        result = None
                        reason = str(exc)
                        fault = protocol.failure_facts(exc)
                        if row:
                            row = tx.card(card)
                            if correction and correction["id"] != run["id"]:
                                _restore_review(tx, row, correction)
                    finally:
                        tx.execute("RELEASE apply_reply")
                if fault:
                    failure(
                        tx,
                        self.store,
                        run,
                        reply,
                        fault,
                        reason,
                    )
                    if not card and project:
                        incident(tx, run, "Repeated invalid responses on a scheduled run", scheduled=True)
                if result:
                    outcome = result["status"]
                    if row:
                        loops.record(tx, row, run, outcome)
                    if publications and (
                        "planning" in run["context"] or run["config"].get("report_stage") == "apply"
                    ):
                        cards.published_lists(tx, project, publications)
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
                    if project and not run["config"].get("report_stage"):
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
                    if not fault:
                        code = "lost" if lost_reply else "interrupted"
                        fault = {"field": "/", "category": "execution", "code": code}
                    _retry(tx, row, correction or run, reason, fault)
            if reason and state != "cancelled":
                state = "failed"
            # A cancelled check or lost retry can complete without a supervisor.
            # Keep the Worker metrics saved at deferral when that completion is empty.
            if "pending_check" in run["context"] and not reply["metrics"]:
                reply["metrics"] = run["metrics"]
            # The private dialogue is in the expiring log. Retain the identity,
            # configuration revision and structured outcome in long-term history.
            summary = {k: v for k, v in run["config"].items() if k not in ("prompt", "cron_prompt")}
            if run["card"] and prompt_templates.has_legacy_advice(run["context"]):
                summary["legacy_quiet_host"] = True
            tx.execute(
                """UPDATE runs SET handled=1,state=?,finish=?,result=?,message=?,metrics=?,
                       context='{}',config=? WHERE id=?""",
                state,
                reply["finish"],
                outcome,
                reason or (reply["metrics"].get("detail", "") if run["kind"] == "merge" else ""),
                encode(reply["metrics"]),
                encode(summary),
                key,
            )
            tx.execute("DELETE FROM completions WHERE request=?", request)
            if run["kind"] == "merge":
                tx.execute("INSERT OR REPLACE INTO cleanup VALUES(?,?,?,NULL)", key, "jobs/" + key, project)
            if not project and run["kind"] == "worker":
                tx.execute("DELETE FROM sessions WHERE id=?", run["session"])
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
        if run["kind"] == "merge" and outcome == "ready":
            from . import completion

            try:
                completion.after_merge(self, run)
            except Error:
                # The merge result is durable. A later scan retries verification with fresh grants.
                pass
        if memory and self.memory:
            try:
                self.memory(project, run["worker"], memory)
            except (OSError, Error):
                with self.store.transaction() as tx:
                    incident(tx, run, "Worker memory could not be committed")
        return True

    def reconcile(self, *, local_only=False):
        with self.store.transaction(read=True) as tx:
            active = (
                tx.all("SELECT * FROM runs WHERE handled=0 AND project='' AND kind='worker'")
                if local_only
                else tx.all("SELECT * FROM runs WHERE handled=0 ORDER BY start,rowid")
            )
        for run in active:
            if self.collect(run["request"]):
                continue
            standalone = not run["project"] and run["kind"] == "worker"
            if standalone:
                # The operator's foreground CLI owns this turn. It watches
                # the cancellation flag itself and never needs provider checks.
                if self.transport.observe(run) == "lost":
                    complete(self.store, run["request"], error="Local Worker process exited.", observed=run)
                    self.collect(run["request"])
                continue
            if run["state"] == "verifying":
                with self.store.transaction() as tx:
                    next_run = tx.run(run["id"])
                    if next_run["handled"] or next_run["state"] != "verifying":
                        continue
                    if not next_run["cancel"]:
                        if (
                            next_run["context"]["pending_check"]["after"] > tx.at
                            or tx.project(run["project"])["paused"]
                            or (run["card"] and tx.card(run["card"])["hold"])
                        ):
                            continue
                        tx.execute(
                            "UPDATE runs SET state='reserved',heartbeat=? WHERE id=?", tx.at, run["id"]
                        )
                        next_run = tx.run(run["id"])
                if next_run["cancel"]:
                    complete(self.store, run["request"], error="Pending verification cancelled.")
                    self.collect(run["request"])
                else:
                    self.launch(next_run)
                continue
            if run["cancel"]:
                self.transport.stop(run)
            state = self.transport.observe(run)
            if state == "lost" and not runs.retry_lost_check(self.store, run):
                complete(
                    self.store,
                    run["request"],
                    error="Process exited before a result was received",
                    metrics={"lost_reply": True},
                    observed=run,
                )
            if state == "uncertain":
                with self.store.transaction() as tx:
                    incident(tx, run, "Cannot verify Worker ownership")
            self.collect(run["request"])

    def health(self, *, checked_at=None):
        with self.store.transaction() as tx:
            limits = settings(tx)
            queues.check_blocked(tx)
            tx.execute(
                "DELETE FROM options WHERE name GLOB 'merge-proposal-*' AND json_extract(settings,'$.at')<=?",
                tx.at - 86400,
            )
            # A slow launch can span several windows. Check the peak in any
            # one window since pulse entry without combining distant misses.
            since = tx.at if checked_at is None else checked_at
            window = limits["miss_minutes"] * 60
            cursor = max(since - window, tx.option("counted-through", 0))
            count = 0
            recent = deque()
            for hit in tx.execute(
                """SELECT at FROM occurrences WHERE at>? AND at<=? AND
                   ((outcome='skipped' AND reason NOT IN ('paused','codex_quota','codex_priority'))
                    OR outcome='failed') ORDER BY at""",
                cursor,
                tx.at,
            ):
                while recent and recent[0] <= hit["at"] - window:
                    recent.popleft()
                recent.append(hit["at"])
                count = max(count, len(recent))
            if count >= limits["miss_limit"]:
                incident(tx, None, f"{count} missed or failed occurrences across services", repair=True)
                tx.set_option("counted-through", tx.at)
            for run in tx.all(
                """SELECT * FROM runs WHERE handled=0 AND start<?
                   AND json_type(context,'$.pending_check') IS NULL""",
                tx.at - limits["run_minutes"] * 60,
            ):
                incident(tx, run, "Run exceeded its expected duration", repair=run["worker"] == "Technician")

    def deliver_forum(self, topic=None):
        """One turn per available profile. Claim the posts and reserve its run atomically."""
        with self.store.transaction(read=True) as tx:
            if not forum.pending(tx, topic):
                return
        metrics = self.probe()
        launches = []
        with self.store.transaction() as tx:
            if tx.option("cron", {}).get("enabled") is False:
                return
            selected = set()
            for case in forum.pending(tx, topic):
                project, role = case["project"], case["member"]
                if (project, role) in selected:
                    continue
                # A loop stop can remove other recipients in the same topic.
                if not tx.one(
                    "SELECT 1 FROM forum_deliveries WHERE post=? AND member=? AND run IS NULL",
                    case["last"],
                    role,
                ):
                    continue
                proj = tx.project(project) if project else None
                # These are independent Stats lanes. A project may also have
                # a schedule literally called "forum".
                job = "Forum · " + role
                if self._admit(tx, proj, metrics, job=job, staff=True) or not forum.can_start(tx, case):
                    continue
                run = self._automatic(
                    tx, project, role, job=job, due=tx.at, trigger="forum", conversation=case
                )
                if run is None:
                    # All Staff use this same installation resource. Leave posts unclaimed.
                    break
                forum.claim(tx, case, run)
                selected.add((project, role))
                launches.append(run)
        for run in launches:
            self.launch(run)

    def review_repairs(self):
        reassessment.schedule(self)

    def dispatch(self):
        pause_invalid_scratch(self.store)
        with self.store.transaction(read=True) as tx:
            projects = tx.all(
                """SELECT id, json_extract(config, '$.priority') AS weight
                   FROM projects WHERE removed IS NULL AND paused=0 ORDER BY created,id"""
            )
        sample = QuietSample()
        while projects:
            # Redraw for each slot. Discard failed candidates for this pulse so
            # their weight cannot cost another project a start.
            project = choices(projects, weights=[p["weight"] for p in projects])[0]
            if run := self.reserve_next(project["id"], sample=sample):
                self.launch(run)
            else:
                projects.remove(project)

    def tick(self, *, timers=True):
        self.reconcile()
        if timers:
            self.relieve_disk_pressure()
            self.start_work()
        else:
            self.dispatch()
