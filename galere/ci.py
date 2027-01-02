"""One view of GitHub checks for the operator and the merge queue."""

from __future__ import annotations

import re
from collections import defaultdict
from urllib.parse import quote

from .github import GitHubResponseError, Unavailable, reference
from .store import Error

FAILURES = {"failure", "error", "cancelled", "timed_out", "action_required", "startup_failure", "stale"}
PENDING = {"queued", "pending", "in_progress", "requested", "waiting"}
HEAD_SHA = re.compile(r"[a-f0-9]{40}")
SUITE_UPDATED = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def suite_version(suite, head):
    """Record the identity of a queued, still-empty third-party suite."""
    app = suite.get("app")
    updated = suite.get("updated_at")
    number = suite.get("id")
    if (
        suite.get("head_sha") == head
        and suite.get("status") == "queued"
        and suite.get("conclusion", ...) is None
        and type(suite.get("latest_check_runs_count")) is int
        and suite["latest_check_runs_count"] == 0
        and type(number) is int
        and number > 0
        and isinstance(app, dict)
        and type(app.get("id")) is int
        and app["id"] > 0
        and isinstance(app.get("slug"), str)
        and app["slug"]
        and app["slug"] != "github-actions"
        and isinstance(updated, str)
        and SUITE_UPDATED.fullmatch(updated)
    ):
        return dict(id=number, app=app["id"], updated_at=updated)


def _other_apps(checks, app, field):
    """A check with no specific provider could belong to the empty suite's App."""
    if not isinstance(checks, list) or not all(
        isinstance(c, dict) and isinstance(c.get("context"), str) and c["context"] for c in checks
    ):
        raise Unavailable("Incomplete required status checks.")
    return all(type(c.get(field)) is int and c[field] > 0 and c[field] != app for c in checks)


def _optional_suite(gh, resource, app):
    repo, branch = resource["name"], resource["branch"]
    ref = quote(branch, safe="")
    target = gh.api(repo, f"branches/{ref}")
    if (
        not isinstance(target, dict)
        or target.get("name") != branch
        or type(target.get("protected")) is not bool
    ):
        raise Unavailable("Could not verify the destination branch.")
    if target["protected"]:
        protection = target.get("protection")
        required = protection.get("required_status_checks") if isinstance(protection, dict) else None
        if not isinstance(required, dict):
            raise Unavailable("Could not verify classic branch protection.")
        checks, contexts = required.get("checks"), required.get("contexts")
        if checks is None and contexts == [] and required.get("enforcement_level") == "off":
            checks = []
        if not isinstance(contexts, list) or not _other_apps(checks, app, "app_id"):
            return False
        bound = {c["context"] for c in checks}
        if any(not isinstance(context, str) or context not in bound for context in contexts):
            return False
    for rule in gh.pages(repo, f"rules/branches/{ref}"):
        kind = rule.get("type")
        if not isinstance(kind, str) or not kind:
            raise Unavailable("Incomplete destination rules.")
        if kind in {"workflows", "required_workflows", "code_scanning", "code_quality"}:
            return False
        if kind == "required_status_checks":
            params = rule.get("parameters")
            if not isinstance(params, dict):
                raise Unavailable("Incomplete required status check rule.")
            if not _other_apps(params.get("required_status_checks"), app, "integration_id"):
                return False
    return True


def _dormant_suites(gh, resource, result, marked):
    """Apply the operator's designation only while GitHub corroborates its scope."""
    url, head = result["url"], result["head"]
    unavailable = any(p["state"] == "unavailable" for p in result["problems"])
    for problem in list(result["problems"]):
        suite = problem.get("empty_suite")
        if not suite or dict(suite, url=url, head=head, branch=resource["branch"]) not in marked:
            continue
        problem["marked_dormant"] = True
        if unavailable:
            continue
        try:
            if not _optional_suite(gh, resource, suite["app"]):
                problem["dormant_blocked"] = "The destination may still require CI or analysis."
                continue
            fresh = gh.api(resource["name"], f"check-suites/{suite['id']}")
            if not isinstance(fresh, dict) or fresh.get("id") != suite["id"] or fresh.get("head_sha") != head:
                raise Unavailable("Could not confirm the check suite.")
            if suite_version(fresh, head) != suite:
                problem["dormant_blocked"] = "The suite changed. Refresh CI to see its current state."
                continue
        except Error:
            result["problems"].append(
                dict(
                    name="Could not verify the dormant suite or destination rules",
                    state="unavailable",
                    url=problem["url"],
                )
            )
            continue
        problem["state"] = "dormant"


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


def _checks(suites, runs, repo, head, link, *, open_pull):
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

    seen_suites = set()
    for suite in suites:
        try:
            problem = _check_problem(suite, "check_suites", repo, head, link)
        except Error:
            yield dict(name="Check suites", state="unavailable", url=link)
            continue
        number = suite.get("id")
        if type(number) is not int or number in seen_suites:
            if problem:
                yield problem
            yield dict(name="Invalid or duplicate check suite", state="unavailable", url=link)
            continue
        seen_suites.add(number)
        states = by_suite.pop(number, [])
        if suite["status"] != "completed":
            # A pending suite may still be adding jobs between the two reads.
            if open_pull and not states and (version := suite_version(suite, head)):
                problem["empty_suite"] = version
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


def inspect(gh, cfg, pulls, *, marked=(), denied=None):
    """Report each PR independently and optionally collect explicit CI read denials."""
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
            branch=resource["branch"],
            draft=(pull or {}).get("draft"),
            state="Unknown",
            problems=problems,
        )
        results.append(result)
        if not pull or not isinstance(head, str) or not HEAD_SHA.fullmatch(head):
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
            except Error as exc:
                if denied is not None and isinstance(exc, GitHubResponseError) and exc.status == 403:
                    denied.add(url)
                pages[key] = []
                problems.append(dict(name=label, state="unavailable", url=link))
        open_pull = pull.get("state") == "open" and not pull.get("merged")
        problems.extend(
            _checks(pages["check_suites"], pages["check_runs"], repo, head, link, open_pull=open_pull)
        )
        for status in pages["statuses"]:
            try:
                problem = _problem(status.get("context"), status.get("state"), link)
                if problem:
                    problems.append(problem)
            except Error:
                problems.append(dict(name="Commit statuses", state="unavailable", url=link))
        if open_pull:
            _dormant_suites(gh, resource, result, marked)
        states = {p["state"] for p in problems}
        if states & FAILURES:
            result["state"] = "Failed"
        elif "unavailable" in states:
            result["state"] = "Unknown"
        elif states & PENDING:
            result["state"] = "Pending"
        else:
            dormant = sum(p["state"] == "dormant" for p in problems)
            has_checks = pages["check_runs"] or pages["statuses"] or len(pages["check_suites"]) > dormant
            result["state"] = "Passed" if has_checks else "No checks"
    return results
