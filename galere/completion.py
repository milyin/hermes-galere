"""Verify accepted work without granting consent, integrating a PR or starting Staff."""

from __future__ import annotations

from . import cards, host, intake, roadmap
from .github import GitHub, InvalidAgreement, reference
from .manager import Manager, StaleVerification
from .store import Error

# Defer large discussions or delivery sets to the next scheduled scan.
QUEUE_READ_LIMIT = 32


def _eligible(row):
    return (
        row["source"]
        and row["phase"] == "verify"
        and cards.current(row).get("operation") == "close"
        and not cards.reporting(row)
        and row["acceptance"]
        and (cards.tracking(row) or row["acceptance"].get("pulls"))
    )


def _wait_status(row, scan, prerequisite_problems):
    if row["run"] or row["hold"] or row["unfinished"]:
        return "wait"
    if not row["waiting"]:
        return None
    # A cached wait blocks closure but cannot classify the current GitHub evidence.
    case = scan and scan["cases"].get(row["source"])
    if case and case["card"] == row["id"] and case["generation"] == row["generation"]:
        problems = {url: p["status"] for url, p in case["problems"].items()}
    else:
        problems = (prerequisite_problems or {}).get((row["id"], row["generation"]), {})
    return intake.problem_status({problems[url] for url in row["waiting"] if url in problems})


def _check(manager, row, scan, apply):
    case = scan["cases"].get(row["source"])
    if not case or case["card"] != row["id"] or case["phase"] != "verify":
        return "stale"
    if any(
        row[key] != case[key]
        for key in ("generation", "links", "acceptance", "dependencies", "require_closed")
    ):
        return "stale"
    if case["action"] != "inspect":
        return case["action"]
    try:
        issue, report = manager._verify_landing(row, case)
        if not issue:
            return "wait"
        if not apply:
            return "close"
        # Targets are read before discussions. A concurrent push invalidates the comparison.
        targets = {reference(manager.cfg, url, "pull")[0]["name"] for url in case["pulls"]}
        for repo in manager.cfg["resources"]:
            name = repo["name"]
            if name in targets and manager.gh.target(repo) != scan["heads"][name]:
                return "retry"
        row["scan"] = (scan["revision"], scan["pause"])
        manager._finish(row, issue, report)
        return "closed"
    except StaleVerification:
        return "stale"
    except (InvalidAgreement, roadmap.Reassess):
        return "inconsistent"
    except (Error, KeyError, TypeError) as exc:
        return intake._problem(exc)["status"]


def reconcile(manager, scan=None, *, apply=True, run=None, prerequisite_problems=None):
    """Return one decision per accepted source. A queue wake-up examines just its own generation."""
    with manager.store.transaction(read=True) as tx:
        project = tx.project(manager.project)
        if project["paused"] or tx.option("cron", {}).get("enabled") is False or host.paused(manager.store):
            return {manager.project: "stale"}
        pause = intake.pause_marker(tx, manager.project)
        rows = [r for r in cards.board(tx, manager.project).values() if _eligible(r)]
    if run:
        rows = [
            r
            for r in rows
            if r["id"] == run["card"]
            and r["generation"] == run["generation"]
            and r["acceptance"] == run["context"]["evidence"]
            and r["links"] == run["context"]["links"]
        ]

    def current(observed):
        return (
            observed["status"] != "stale"
            and observed["project"] == manager.project
            and observed["operator"] == manager.operator
            and observed["revision"] == project["revision"]
            and observed["pause"] == pause
        )

    if scan is not None and not current(scan):
        return {manager.project: "stale"}
    result = {}
    for row in rows:
        url = row["source"]
        if wait := _wait_status(row, scan, prerequisite_problems):
            result[url] = wait
            continue
        if scan is not None:
            result[url] = _check(manager, row, scan, False)
            if not apply or result[url] != "close":
                continue
        # A previous PATCH can change another task's consent, requirements or
        # closure. Collect this generation after any earlier writes, never in bulk.
        fresh = intake.collect(
            manager, verify={row["id"]: row["generation"]}, limit=QUEUE_READ_LIMIT if run else None
        )
        if not current(fresh):
            return {manager.project: "stale"}
        result[url] = _check(manager, row, fresh, apply)
    return result


def after_merge(scheduler, run):
    """The queue reservation is released. Use only Manager access for the separate close."""
    with scheduler.store.transaction(read=True) as tx:
        project = tx.project(run["project"])
        if project["paused"] or project["revision"] != run["config"]["version"]:
            return
    cfg = project["config"]
    gh = scheduler.github or GitHub(cfg, scheduler.apps.grants(cfg, "GitHubManager"), scheduler.apps.client)
    manager = Manager(scheduler.store, run["project"], gh, cfg, apps=scheduler.apps)
    return reconcile(manager, run=run)
