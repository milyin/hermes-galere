"""One view of GitHub checks for the operator and the merge queue."""

from __future__ import annotations

import re

from .github import Unavailable, reference
from .store import Error

FAILURES = {"failure", "error", "cancelled", "timed_out", "action_required", "startup_failure", "stale"}
PENDING = {"queued", "pending", "in_progress", "requested", "waiting"}


def _problem(name, state, link):
    if not isinstance(name, str) or not name or not isinstance(state, str):
        raise Unavailable("Incomplete CI result.")
    if state in {"success", "neutral", "skipped"}:
        return
    if state not in FAILURES | PENDING:
        raise Unavailable("Unrecognized CI result.")
    return dict(name=name[:160], state=state, url=link)


def _check_problem(item, key, repo, head, link):
    if key == "statuses":
        return _problem(item.get("context"), item.get("state"), link)
    if item.get("head_sha") != head:
        raise Unavailable("Check revision changed.")
    state = item.get("status")
    if state == "completed":
        # The latest runs supply individual conclusions and job links. A suite
        # can also finish before creating its first job.
        if key == "check_suites" and item.get("latest_check_runs_count"):
            return
        state = item.get("conclusion")
    elif not isinstance(state, str) or state not in PENDING:
        raise Unavailable("Unrecognized check status.")
    if key == "check_suites":
        app = item.get("app")
        name = app.get("name") if isinstance(app, dict) else None
        name = f"{name} suite" if name else "Check suite"
        if isinstance(item.get("id"), int):
            name += f" #{item['id']}"
        return _problem(name, state, link)

    # Do not open arbitrary URLs supplied by a check provider.
    details = item.get("details_url")
    if isinstance(details, str) and re.fullmatch(
        rf"https://github\.com/{re.escape(repo)}/actions/runs/[0-9]+/job/[0-9]+", details, re.I
    ):
        link = details
    return _problem(item.get("name"), state, link)


def inspect(gh, cfg, pulls):
    """Report each PR independently. Never accept a missing read as a passing check."""
    results = []
    for url, pull in pulls.items():
        resource, _, number = reference(cfg, url, "pull")
        repo = resource["name"]
        head = (pull or {}).get("head", {}).get("sha")
        problems = []
        result = dict(
            pull=f"{repo}#{number}",
            url=url,
            head=head,
            draft=(pull or {}).get("draft"),
            state="Unknown",
            problems=problems,
        )
        results.append(result)
        if not pull or not re.fullmatch("[a-f0-9]{40}", head or ""):
            continue
        count = 0
        # If a pending suite finishes between reads, wait for the next scan.
        # Reading jobs first could miss all its results during that transition.
        expect_jobs = False
        for key, path, label in (
            ("check_suites", "check-suites", "Check suites"),
            ("check_runs", "check-runs?filter=latest", "Checks"),
            ("statuses", "status", "Commit statuses"),
        ):
            try:
                items = gh.pages(repo, f"commits/{head}/{path}", key=key)
                if key == "check_suites":
                    expect_jobs = any(
                        s.get("status") == "completed" and s.get("latest_check_runs_count") for s in items
                    )
                elif key == "check_runs" and expect_jobs and not items:
                    raise Unavailable("Missing check runs for a completed suite.")
                count += len(items)
                for item in items:
                    problem = _check_problem(item, key, repo, head, url + "/checks")
                    if problem:
                        problems.append(problem)
            except Error:
                problems.append(dict(name=label, state="unavailable", url=url + "/checks"))
        states = {p["state"] for p in problems}
        if states & FAILURES:
            result["state"] = "Failed"
        elif "unavailable" in states:
            result["state"] = "Unknown"
        elif states & PENDING:
            result["state"] = "Pending"
        else:
            result["state"] = "Passed" if count else "No checks"
    return results
