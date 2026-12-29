"""Advisory CI evidence for delivery decisions. Only scheduled Manager scans retry jobs."""

from __future__ import annotations

import re

from . import cards, harness
from .github import GitHubResponseError, Unavailable, reference
from .store import Error

_HOSTED = "The job was not acquired by Runner of type hosted even after multiple attempts"
_UNKNOWN = "Retry unconfirmed. Check the job on GitHub before retrying manually."


def _action(repo, item):
    """Only build job links and API paths from a matching GitHub Actions check."""
    if (item.get("app") or {}).get("id") != 15368 or type(item.get("id")) is not int:
        return
    root = f"https://github.com/{repo}/actions/runs/"
    match = re.fullmatch(
        re.escape(root) + rf"([1-9]\d*)/job/{item['id']}", item.get("details_url") or "", re.I
    )
    if match:
        return int(match[1])


def _hosted(gh, repo, item, run_id):
    if item.get("status") != "completed" or item.get("conclusion") not in {
        "cancelled",
        "failure",
        "timed_out",
    }:
        return False
    if (item.get("output") or {}).get("annotations_count") == 0:
        return False
    annotations = gh.pages(repo, f"check-runs/{item['id']}/annotations")
    if not any(
        note.get("path") == ".github"
        and note.get("annotation_level") == "failure"
        and note.get("message") == _HOSTED
        for note in annotations
    ):
        return False
    # Workflow steps can also emit annotations. Never treat a job which ran
    # any steps as a hosted runner allocation failure.
    jobs = gh.pages(repo, f"actions/runs/{run_id}/jobs?filter=latest", key="jobs")
    job = next((j for j in jobs if j.get("id") == item["id"]), None)
    if (
        not job
        or job.get("run_id") != run_id
        or any(job.get(k) != item[k] for k in ("head_sha", "name", "status", "conclusion"))
    ):
        raise Unavailable("The job changed during verification.")
    return job.get("runner_id") == 0 and job.get("runner_name") == "" and job.get("steps") == []


def _retry(manager, row, url, pull, item, run_id, check):
    gh = manager.gh
    resource, _, number = reference(manager.cfg, url, "pull")
    repo, head = resource["name"], pull["head"]["sha"]
    path = f"actions/runs/{run_id}"
    run = gh.api(repo, path)
    if (
        run.get("id") != run_id
        or run.get("event") != "pull_request"
        or run.get("head_sha") != head
        or (run.get("head_repository") or {}).get("full_name") != repo
        or not any(
            pr.get("number") == number
            and pr.get("head", {}).get("sha") == head
            and pr.get("base", {}).get("ref") == pull["base"]["ref"]
            for pr in run.get("pull_requests", [])
        )
    ):
        return "Check the workflow manually. Its source could not be matched to this PR."
    if run.get("status") != "completed":
        return "Waiting for the workflow to finish before retrying."
    if type(run.get("run_attempt")) is not int:
        return "Missing workflow attempt. Check the job manually."
    fresh = gh.pull_record(url)
    if (
        fresh["state"] != "open"
        or fresh.get("merged")
        or fresh.get("draft")
        or fresh["head"]["sha"] != head
        or fresh["base"]["ref"] != pull["base"]["ref"]
        or fresh.get("body") != pull["body"]
    ):
        raise Unavailable("Delivery changed during CI verification.")

    check()
    return _submit(manager, row, repo, url, head, run_id, run["run_attempt"], item)


def _submit(manager, row, repo, url, head, run_id, attempt, item):
    # Reserve before POST. An interrupted or ambiguous write consumes the one
    # retry for this job name, even if a new job ID appears on the next attempt.
    key = f"ci-retries-{repo.casefold()}-{run_id}"
    name, job_id = item["name"], item["id"]
    with manager.store.transaction("GitHubManager") as tx:
        manager.pending_decision(tx, row, ci=True)
        attempts = tx.option(key, {})
        if name in attempts:
            if attempts[name]["job"] == job_id:
                return attempts[name]["message"]
            return "Retry limit reached. Check capacity and retry this job manually."
        if any(a["attempt"] == attempt and a["sent"] for a in attempts.values()):
            return "Waiting for the previous job retry in this workflow."
        attempts[name] = dict(job=job_id, attempt=attempt, sent=True, message=_UNKNOWN)
        tx.set_option(key, attempts)
        tx.event("ci.retry", manager.project, card=row["id"], url=url, head=head, job=job_id, workflow=run_id)
    try:
        manager.gh.api(repo, f"actions/jobs/{job_id}/rerun", "POST")
        sent = True
        message = "One retry requested. Check GitHub for progress."
    except GitHubResponseError as exc:
        sent = False
        message = (
            "Retry denied. Check Actions write access or retry manually."
            if exc.status == 403
            else "GitHub rejected the retry. Check the job and retry manually."
        )
    except Error:
        return _UNKNOWN
    with manager.store.transaction("GitHubManager") as tx:
        attempts = tx.option(key)
        attempts[name].update(message=message, sent=sent)
        tx.set_option(key, attempts)
    return message


def _checks(manager, repo, url, pull, problems, row, reviewed, check):
    head = pull["head"]["sha"]
    gh = manager.gh
    for item in gh.pages(repo, f"commits/{head}/check-runs?filter=latest", key="check_runs"):
        if item.get("head_sha") != head or not isinstance(item.get("name"), str):
            raise Unavailable("Check revision changed.")
        state = item.get("conclusion") if item.get("status") == "completed" else item.get("status")
        if not isinstance(state, str):
            raise Unavailable("Check status unavailable.")
        if state in {"success", "neutral", "skipped"}:
            continue
        run_id = _action(repo, item)
        link = item["details_url"] if run_id else url + "/checks"
        problem = dict(name=item["name"][:160], state=state or "unknown", url=link)
        problems.append(problem)
        if not run_id:
            continue
        try:
            hosted = _hosted(gh, repo, item, run_id)
        except Error:
            problem["message"] = (
                "Could not verify the failure. Check Actions and Checks read access or inspect the job manually."
            )
            continue
        if not hosted:
            continue
        problem["state"] = "No hosted runner"
        if row is None:
            problem["message"] = "The next GitHub Manager scan will check retry eligibility."
        elif not reviewed:
            problem["message"] = "Could not match the delivery to a recorded review. Check the job manually."
        else:
            try:
                problem["message"] = _retry(manager, row, url, pull, item, run_id, check)
            except harness.Interrupted:
                raise
            except Error:
                problem["message"] = "Could not verify the retry. Check Actions access and the latest job."


def inspect(manager, pulls, *, row=None, reviewed=False, check=lambda: None):
    """Read each PR independently. Missing access must not hide another PR's failures."""
    results = []
    for url, pull in pulls.items():
        check()
        resource, _, number = reference(manager.cfg, url, "pull")
        repo = resource["name"]
        head = (pull or {}).get("head", {}).get("sha")
        problems = []
        if (
            not pull
            or not re.fullmatch("[a-f0-9]{40}", head or "")
            or pull["state"] != "open"
            or pull.get("draft")
        ):
            problems.append(dict(name="CI unavailable", state="Check the PR and task link", url=url))
        else:
            try:
                _checks(manager, repo, url, pull, problems, row, reviewed, check)
            except harness.Interrupted:
                raise
            except (Error, KeyError, TypeError, AttributeError):
                problems.append(
                    dict(name="Checks unavailable", state="Check access on GitHub", url=url + "/checks")
                )
            try:
                statuses = manager.gh.pages(repo, f"commits/{head}/status", key="statuses")
                for status in statuses:
                    if not isinstance(status["state"], str) or not isinstance(status["context"], str):
                        raise Unavailable("Invalid commit status.")
                    if status["state"] != "success":
                        problems.append(
                            dict(name=status["context"][:160], state=status["state"], url=url + "/checks")
                        )
            except (Error, KeyError, TypeError):
                problems.append(
                    dict(name="Commit statuses unavailable", state="Check access on GitHub", url=url)
                )
        if problems:
            results.append(dict(pull=f"{repo}#{number}", url=url, head=head, problems=problems))
    return results


def refresh(manager, row, pulls, check):
    with manager.store.transaction(read=True) as tx:
        manager.pending_decision(tx, row, ci=True)
        receipt = cards.latest_publication(tx, row["id"], row["generation"])
    reviewed = receipt.get("reviewed_heads")
    current = {url: (pull or {}).get("head", {}).get("sha") for url, pull in pulls.items()}
    results = inspect(manager, pulls, row=row, reviewed=reviewed == current, check=check)
    check()
    with manager.store.transaction("GitHubManager") as tx:
        manager.pending_decision(tx, row, ci=True)
        tx.set_option("ci-" + row["id"], results)
