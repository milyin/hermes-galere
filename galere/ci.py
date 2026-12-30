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
        for key, path in (("check_runs", "check-runs?filter=latest"), ("statuses", "status")):
            try:
                items = gh.pages(repo, f"commits/{head}/{path}", key=key)
                count += len(items)
                for item in items:
                    link = url + "/checks"
                    if key == "check_runs":
                        if item.get("head_sha") != head:
                            raise Unavailable("Check revision changed.")
                        state = item.get("status")
                        if state == "completed":
                            state = item.get("conclusion")
                        elif not isinstance(state, str) or state not in PENDING:
                            raise Unavailable("Unrecognized check status.")
                        # Do not open arbitrary URLs supplied by a check provider.
                        details = item.get("details_url") or ""
                        if isinstance(details, str) and re.fullmatch(
                            rf"https://github\.com/{re.escape(repo)}/actions/runs/[0-9]+/job/[0-9]+",
                            details,
                            re.I,
                        ):
                            link = details
                        problem = _problem(item.get("name"), state, link)
                    else:
                        problem = _problem(item.get("context"), item.get("state"), link)
                    if problem:
                        problems.append(problem)
            except Error:
                name = "Checks" if key == "check_runs" else "Commit statuses"
                problems.append(dict(name=name, state="unavailable", url=url + "/checks"))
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
