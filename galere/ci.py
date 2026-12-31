"""One view of GitHub checks for the operator and the merge queue."""

from __future__ import annotations

import re
from collections import defaultdict

from .github import Unavailable, reference
from .store import Error

FAILURES = {"failure", "error", "cancelled", "timed_out", "action_required", "startup_failure", "stale"}
PENDING = {"queued", "pending", "in_progress", "requested", "waiting"}


def unreadable(result):
    return result["state"] == "Unknown" or any(p["state"] == "unavailable" for p in result["problems"])


def _problem(name, state, link):
    if not isinstance(name, str) or not name or not isinstance(state, str):
        raise Unavailable("Incomplete CI result.")
    if state in {"success", "neutral", "skipped"}:
        return
    if state not in FAILURES | PENDING:
        raise Unavailable("Unrecognized CI result.")
    return dict(name=name[:160], state=state, url=link)


def _check_problem(item, key, repo, head, link):
    if item.get("head_sha") != head:
        raise Unavailable("Check revision changed.")
    state = item.get("status")
    if state == "completed":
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


def _checks(suites, runs, repo, head, link):
    """Match each suite to its own distinct latest runs, preserving direct job links."""
    by_suite = defaultdict(list)
    seen = set()
    jobs = []
    for run in runs:
        try:
            problem = _check_problem(run, "check_runs", repo, head, link)
        except Error:
            yield dict(name="Checks", state="unavailable", url=link)
            continue
        if problem:
            jobs.append(problem)
        parent = run.get("check_suite")
        if parent is None and not suites:
            continue
        if not isinstance(parent, dict) or type(parent.get("id")) is not int:
            yield dict(name="Missing check suite identity", state="unavailable", url=link)
            continue
        job = run.get("id")
        if type(job) is not int or job in seen:
            yield dict(name="Invalid or duplicate check run", state="unavailable", url=link)
            continue
        seen.add(job)
        by_suite[parent["id"]].append(problem["state"] if problem else "success")

    for suite in suites:
        try:
            problem = _check_problem(suite, "check_suites", repo, head, link)
        except Error:
            yield dict(name="Check suites", state="unavailable", url=link)
            continue
        number = suite.get("id")
        if type(number) is not int:
            if problem:
                yield problem
            yield dict(name="Missing check suite identity", state="unavailable", url=link)
            continue
        states = by_suite.pop(number, [])
        if suite["status"] != "completed":
            # A pending suite may still be adding jobs between the two reads.
            yield problem
            continue
        failed = any(state in FAILURES for state in states)
        if problem and not failed:
            # Even without a matching failed job, the suite is evidence of failure.
            yield problem
        expected = suite.get("latest_check_runs_count")
        if type(expected) is not int or expected != len(states) or (states and failed != bool(problem)):
            yield dict(name=f"Check suite #{number} results incomplete", state="unavailable", url=link)
    if by_suite:
        yield dict(name="Missing check suites", state="unavailable", url=link)
    yield from jobs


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
        link = url + "/checks"
        # If a pending suite finishes between reads, wait for the next scan.
        # Reading jobs first could miss all its results during that transition.
        pages = {}
        for key, path, label in (
            ("check_suites", "check-suites", "Check suites"),
            ("check_runs", "check-runs?filter=latest", "Checks"),
            ("statuses", "status", "Commit statuses"),
        ):
            try:
                pages[key] = gh.pages(repo, f"commits/{head}/{path}", key=key)
            except Error:
                pages[key] = []
                problems.append(dict(name=label, state="unavailable", url=link))
        problems.extend(_checks(pages["check_suites"], pages["check_runs"], repo, head, link))
        for status in pages["statuses"]:
            try:
                problem = _problem(status.get("context"), status.get("state"), link)
                if problem:
                    problems.append(problem)
            except Error:
                problems.append(dict(name="Commit statuses", state="unavailable", url=link))
        states = {p["state"] for p in problems}
        if states & FAILURES:
            result["state"] = "Failed"
        elif "unavailable" in states:
            result["state"] = "Unknown"
        elif states & PENDING:
            result["state"] = "Pending"
        else:
            result["state"] = "Passed" if any(pages.values()) else "No checks"
    return results
