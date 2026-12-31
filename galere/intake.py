"""One project's GitHub intake observations. No scheduling, publications or card commands."""

from __future__ import annotations

from . import cards, conflicts, issue_dependencies, publications, reports, roadmap
from .config import UMBRELLA
from .github import (
    LINK,
    GitHub,
    MissingGrant,
    Unavailable,
    actor,
    canonical,
    digest,
    integrated,
    labels,
    pull_links,
    read_status,
    reference,
)
from .manager import Manager, needs_authorization
from .store import Error, Tx


def _tags(issue):
    tags = issue.get("labels")
    if not isinstance(tags, list) or any(
        not isinstance(tag, dict) or not isinstance(tag.get("name"), str) for tag in tags
    ):
        raise Unavailable("Missing or invalid issue labels.")
    return labels(issue)


class _Reads(GitHub):
    """Share GETs (including failures) across plans, active sources and prerequisites for one scan."""

    def __init__(self, manager, limit=None):
        self.limit = limit
        super().__init__(manager.cfg, manager.gh.grants)
        self.origin = manager.gh
        self.cache = {}

    def api(self, repo, path, method="GET", body=None):
        if method != "GET" or body is not None:
            raise Error("Intake collection only reads GitHub.")
        key = repo, path
        if not self.grants.get(repo):
            raise MissingGrant(repo)
        if key not in self.cache:
            if self.limit is not None and len(self.cache) >= self.limit:
                raise Unavailable("Check the remaining evidence on the next scheduled scan.")
            try:
                self.cache[key] = self.origin.api(repo, path)
            except Error as exc:
                self.cache[key] = exc
        result = self.cache[key]
        if isinstance(result, Error):
            raise result
        # GitHub.issue and pull add discussion fields to the returned record.
        if not isinstance(result, (dict, list)):
            raise Unavailable("Incomplete GitHub response.")
        return result.copy()

    def comparison(self, repo, base, head):
        result = super().comparison(repo, base, head)
        if not result:
            raise Unavailable("GitHub could not confirm the target history.")
        return result

    def issue_record(self, url):
        issue = super().issue_record(url)
        if issue.get("state") not in {"open", "closed"}:
            raise Unavailable("Missing issue state.")
        if not isinstance(issue.get("html_url"), str) or issue["html_url"].casefold() != url.casefold():
            raise Unavailable("Unexpected prerequisite issue.")
        _tags(issue)
        if issue.get("closed_by") is not None and not isinstance(issue["closed_by"], dict):
            raise Unavailable("Invalid closure record.")
        return issue

    def pull_record(self, url):
        pull = super().pull_record(url)
        if not isinstance(pull.get("html_url"), str) or pull["html_url"].casefold() != url.casefold():
            raise Unavailable("Unexpected delivery record.")
        if not isinstance(pull.get("merged"), bool):
            raise Unavailable("Missing delivery merge state.")
        if pull.get("body") is not None and not isinstance(pull["body"], str):
            raise Unavailable("Invalid delivery description.")
        if pull.get("base") is not None and not isinstance(pull["base"], dict):
            raise Unavailable("Invalid delivery base.")
        return pull

    def pages(self, repo, path):
        rows = super().pages(repo, path)
        urls = {row.get("html_url") for row in rows}
        if not all(urls) or len(urls) != len(rows):
            raise Unavailable("Missing or repeated GitHub permalinks. Retry the scan.")
        return rows


def _problem(exc):
    if isinstance(exc, MissingGrant):
        return dict(status="unavailable", reason=str(exc))
    if isinstance(exc, Error):
        return dict(status=read_status(exc), reason=str(exc))
    return dict(status="retry", reason="Incomplete GitHub response.")


def _publication(item):
    """Keep content and authorship, excluding volatile profile, reaction and transport fields."""
    user = item.get("user")
    if not isinstance(user, dict) or not isinstance(user.get("login"), str):
        raise Unavailable("Invalid publication author.")
    if item.get("body") is not None and not isinstance(item["body"], str):
        raise Unavailable("Invalid publication body.")
    author = actor(item)
    if not author or not isinstance(item.get("html_url"), str) or not item["html_url"]:
        raise Unavailable("Missing publication author or permalink.")
    fields = (
        "created_at",
        "updated_at",
        "submitted_at",
        "state",
        "commit_id",
        "original_commit_id",
        "pull_request_review_id",
        "in_reply_to_id",
        "path",
        "line",
    )
    return dict(
        html_url=item["html_url"],
        user=dict(login=author),
        body=item["body"],
        digest=digest(item),
        **{k: item[k] for k in fields if k in item},
    )


def _discussion(manager, url, record):
    if (
        not isinstance(record.get("html_url"), str)
        or record["html_url"].casefold() != url.casefold()
        or record["state"] not in {"open", "closed"}
    ):
        raise Error("The GitHub record does not match the requested source or delivery.")
    result = _publication(record)
    result["comments_log"] = [_publication(note) for note in record["comments_log"]]
    if "reviews" in record:
        result["reviews"] = [_publication(note) for note in record["reviews"]]
    result["operator_activity"] = manager._operator_activity(result)
    return result


def _delivery(manager, row, url, heads, *, inspect=True):
    pull = manager.gh.pull(url, verify_counts=True)
    repo = reference(manager.cfg, url, "pull")[0]
    head, base = pull["head"], pull["base"]
    if not isinstance(head, dict) or not isinstance(base, dict):
        raise Unavailable("Missing delivery head or base.")
    if head.get("repo") is not None and (
        not isinstance(head["repo"], dict) or not isinstance(head["repo"].get("full_name"), str)
    ):
        raise Unavailable("Invalid delivery repository.")
    if not head["sha"] or not base["ref"]:
        raise Unavailable("Waiting for the delivery head and base.")
    if any(
        not review.get("state") or (review["state"] == "APPROVED" and not review.get("commit_id"))
        for review in pull["reviews"]
    ):
        raise Unavailable("Missing review state or approved revision.")
    result = dict(
        **_discussion(manager, url, pull),
        title=pull.get("title"),
        head=dict(sha=head["sha"], ref=head.get("ref"), repository=(head.get("repo") or {}).get("full_name")),
        base=dict(ref=base["ref"], sha=base.get("sha")),
        pushed_at=manager.gh.head_pushed_at(pull),
        draft=pull.get("draft", False),
        merged=pull["merged"],
        merged_at=pull.get("merged_at"),
        merge_commit_sha=pull.get("merge_commit_sha"),
        target=repo["branch"],
    )
    if not publications.visible_reference(pull, row["source"]):
        raise Error("The delivery does not reference its task.")
    if not heads.get(repo["name"]):
        raise Unavailable("Waiting for the configured delivery target.")
    if pull["merged"] and base["ref"] == repo["branch"]:
        commit = pull.get("merge_commit_sha")
        if not commit:
            raise Unavailable("Waiting for the merge commit and destination.")
        result["integrated"] = integrated(manager.gh, repo, commit, heads)
    if (
        inspect
        and row["phase"] == "approval"
        and cards.current(row).get("wait") == "delivery"
        and not (row["run"] or row["hold"])
    ):
        # The post-fetch head and branch checks must bypass the per-scan cache.
        result["conflict"] = conflicts.check(
            manager, row["id"], url, pull, remember=False, fresh=manager.gh.origin
        )
    return result


def _source(manager, case, row, heads):
    url = case["source"]
    issue = manager.gh.issue(url, verify_counts=True)
    tags = labels(issue)
    case["issue"] = dict(
        **_discussion(manager, url, issue),
        title=issue["title"],
        labels=[dict(name=tag) for tag in sorted(tags)],
        closed_at=issue.get("closed_at"),
        closed_by=dict(login=issue["closed_by"]["login"]) if issue.get("closed_by") else None,
        state_reason=issue.get("state_reason"),
    )
    case["umbrella"] = UMBRELLA in tags
    if not row or row["closed"]:
        case["selected"] = issue["state"] == "open" and manager.cfg["label"].casefold() in tags
        case["needs_authorization"] = needs_authorization(manager.cfg, issue)
        if case["selected"] and case["umbrella"] and not case["needs_authorization"]:
            # The incoming generation has no prior assessment or approval.
            incoming = dict(id=None, source=url, phase="tracking")
            case["objective"] = roadmap.observe(manager, incoming, issue, heads, verify=True)
    elif row["phase"] == "report_decision":
        case["proposal"] = reports.current(manager, row, issue)
    elif cards.tracking(row):
        if heads.keys() != roadmap.branches(manager.cfg).keys():
            raise Unavailable("Waiting for all configured targets before checking the objective.")
        objective = roadmap.observe(manager, row, issue, heads, verify=True)
        if objective["report"]:
            objective["report"] = _publication(objective["report"])
        if row["phase"] in {"approval", "verify"} and not objective["reason"]:
            with manager.store.transaction(read=True) as tx:
                review = tx.option("review-" + row["id"], {})
            if not roadmap.matches_review(review, objective["report"], objective["plan"]):
                objective["reason"] = "The independent review changed."
        case["objective"] = objective


def _explicit_publications(manager, row, pull, receipt):
    """Only explicit declarations can bypass Manager interpretation of prose."""
    reviewers = manager._authors(row, "Reviewer")
    notes = pull["comments_log"] + pull["reviews"]
    try:
        manager._verify_signed_review(reviewers, pull["html_url"], pull, notes, receipt)
        return manager.developer_reference(row, pull)
    except Error:
        return None


def _related(manager, case, row, heads, *, inspect=True):
    case.update(hold=row["hold"], run=row["run"], links=row["links"], acceptance=row["acceptance"])
    case["dependencies"] = row["dependencies"]
    case["require_closed"] = row["require_closed"]
    case["board_waiting"] = row["waiting"]
    if row["phase"] in {"approval", "report_decision"}:
        case["wait"] = cards.current(row).get("wait")
        case["position"] = roadmap.fingerprint(row["snapshot"], row["selection"])
        with manager.store.transaction(read=True) as tx:
            case["feedback"] = tx.option("feedback-" + row["id"], [])
            if case["wait"] == "delivery":
                receipt = cards.latest_publication(tx, row["id"], row["generation"])
                case["review"] = receipt.get("review_evidence", {})
    case["pulls"] = {}
    case["prerequisites"] = {}
    for link in pull_links(row["links"]):
        try:
            link = canonical(manager.cfg, link, "pull")
            if link not in case["pulls"] and link not in case["problems"]:
                pull = case["pulls"][link] = _delivery(manager, row, link, heads, inspect=inspect)
                if receipt := case.get("review", {}).get(link):
                    receipt["developer"] = _explicit_publications(manager, row, pull, receipt)
        except (Error, KeyError, TypeError) as exc:
            case["problems"][link] = _problem(exc)
    for link, edge in row["issue_dependencies"].items():
        try:
            check = issue_dependencies.observe(manager, link, edge["merge"], edge["pulls"], heads)
            case["prerequisites"][link] = dict(merge=edge["merge"], pulls=edge["pulls"], **check)
            if "problem" in check:
                case["problems"][link] = dict(status=check["problem"], reason=check["status"])
        except (Error, KeyError, TypeError) as exc:
            case["problems"][link] = _problem(exc)


def problem_status(statuses):
    """An incomplete read takes priority over a contradictory observation."""
    return next((s for s in ("retry", "unavailable", "inconsistent") if s in statuses), "wait")


def _propose(case):
    if case["problems"]:
        statuses = {problem["status"] for problem in case["problems"].values()}
        return problem_status(statuses)
    if case.get("operator_stop"):
        return "inconsistent"
    if "selected" in case:
        if not case["selected"]:
            return "stale"
        if case["needs_authorization"]:
            return "check_authorization"
        return "reopen" if case["card"] else "intake"
    if case["hold"] or case["run"]:
        return "wait"
    if case.get("objective", {}).get("reason"):
        return "inconsistent"
    if case["umbrella"] and "objective" not in case:
        return "manual_conversion"
    if any(pull.get("conflict") for pull in case["pulls"].values()):
        return "conflict"
    if any(not edge.get("verified") for edge in case["prerequisites"].values()):
        return "wait"
    # Approval, feedback, dependency changes and closure require separate decisions.
    return "inspect"


def _snapshot(tx, project):
    """Keep local dependency paths for cycle checks without treating manual cards as sources."""
    table = cards.board(tx, project)
    tracked = {r["source"].casefold(): r for r in table.values() if r["source"]}
    manual = {r["id"]: r["dependencies"] for r in table.values() if not r["source"] and r["dependencies"]}
    return tracked, manual


def same_settings(manager, project):
    keys = (
        "resources",
        "apps",
        "operator",
        "label",
        "external_issues",
        "default_pipeline",
        "umbrella_pipeline",
    )
    return all(manager.cfg[key] == project["config"][key] for key in keys)


def checkpoint(tracked, manual):
    """Identify the observed card states without serializing every workflow definition."""
    return roadmap.fingerprint(
        [
            {**row, "snapshot": Tx.position(row["snapshot"]) if row["snapshot"] else None}
            for row in tracked.values()
        ],
        manual,
    )


def pause_marker(tx, project):
    return tx.one(
        "SELECT COALESCE(MAX(seq), 0) AS seq FROM events WHERE project=? AND kind='project.paused'",
        project,
    )["seq"]


def collect(manager, *, verify=None, limit=None):
    """Collect once with the scheduled Manager's existing App grants. Never reuse a previous scan."""
    with manager.store.transaction(read=True) as tx:
        project = tx.project(manager.project)
        tracked, manual = _snapshot(tx, manager.project)
        pause = pause_marker(tx, manager.project)
    scan = dict(
        project=manager.project,
        revision=project["revision"],
        pause=pause,
        operator=manager.operator,
        branches=roadmap.branches(manager.cfg),
        heads={},
        problems={},
        cases={},
        status="complete",
        checkpoint=checkpoint(tracked, manual),
    )
    if project["paused"] or not same_settings(manager, project):
        scan["status"] = "stale"
        return scan

    gh = _Reads(manager, limit)
    reader = Manager(manager.store, manager.project, gh, manager.cfg, apps=manager.apps)
    sources = {key: row["source"] for key, row in tracked.items() if not row["closed"]}
    if verify is not None:
        # Queue completion and recovery only need the selected verification steps.
        sources = {
            k: url
            for k, url in sources.items()
            if tracked[k]["phase"] == "verify" and verify.get(tracked[k]["id"]) == tracked[k]["generation"]
        }
        targets = {
            LINK.fullmatch(link)[1].casefold() for k in sources for link in pull_links(tracked[k]["links"])
        }
        if any(cards.tracking(tracked[k]) for k in sources):
            targets.update(name.casefold() for name in scan["branches"])
    for repo in manager.cfg["resources"]:
        name = repo["name"]
        if verify is not None and name.casefold() not in targets:
            continue
        try:
            head = gh.target(repo)
            if not head:
                raise Unavailable("The destination revision is missing.")
            scan["heads"][name] = head
        except (Error, KeyError, TypeError) as exc:
            scan["problems"][name + "/target"] = _problem(exc)
        if verify is not None:
            continue
        try:
            listed = gh.open_issues(repo)
        except (Error, KeyError, TypeError) as exc:
            scan["problems"][name + "/issues"] = _problem(exc)
            continue
        for record in listed:
            try:
                url = canonical(manager.cfg, record["html_url"], "issues")
                if reference(manager.cfg, url)[0] != repo:
                    raise Error("The intake listing returned an issue from another repository.")
                if record["state"] == "open" and manager.cfg["label"].casefold() in _tags(record):
                    sources[url.casefold()] = url
            except (Error, KeyError, TypeError) as exc:
                scan["problems"][name + "/issues"] = _problem(exc)

    for key, url in sorted(sources.items()):
        row = tracked.get(key)
        case = dict(
            source=url,
            card=row and row["id"],
            generation=row and row["generation"],
            phase=row and row["phase"],
            problems={},
        )
        scan["cases"][url] = case
        try:
            if row and not row["closed"]:
                _related(reader, case, row, scan["heads"])
            _source(reader, case, row, scan["heads"])
            for discussion in (case["issue"], *case.get("pulls", {}).values()):
                if stop := publications.operator_stop(discussion, reader.operator):
                    case["operator_stop"] = stop
                    break
        except (Error, KeyError, TypeError) as exc:
            case["problems"][url] = _problem(exc)
        case["action"] = _propose(case)
        if case["problems"] or case["action"] == "stale":
            scan["status"] = "partial"
    if scan["problems"]:
        scan["status"] = "partial"
    with manager.store.transaction(read=True) as tx:
        current = tx.project(manager.project)
        # A pause followed by resume leaves the revision and running flag unchanged.
        if (
            pause_marker(tx, manager.project) != pause
            or current["paused"]
            or current["revision"] != project["revision"]
            or _snapshot(tx, manager.project) != (tracked, manual)
        ):
            scan.update(status="stale", cases={}, heads={})
    return scan


def recheck(manager, row, scan):
    """Refresh a single pending decision after Git inspection, without another discovery or trial."""
    source = row["source"]
    case = scan["cases"][source]
    reader = Manager(manager.store, manager.project, _Reads(manager), manager.cfg, apps=manager.apps)
    targets = {reference(manager.cfg, url)[0]["name"] for url in case["pulls"]}
    if cards.tracking(row) or row["issue_dependencies"]:
        targets.update(scan["branches"])
    heads = {r["name"]: reader.gh.target(r) for r in manager.cfg["resources"] if r["name"] in targets}
    if any(heads[name] != scan["heads"].get(name) for name in targets):
        raise Unavailable("The destination moved. Refresh the scan.")
    live = dict(source=source, problems={})
    _related(reader, live, row, heads, inspect=False)
    _source(reader, live, row, heads)

    # Conflict inspection is separate. GitHub may also catch up to a stable live tip.
    def evidence(pulls):
        results = {}
        for url, pull in pulls.items():
            facts = pull.copy()
            facts.pop("conflict", None)
            if pull["base"]["ref"] == pull["target"]:
                facts["base"] = {"ref": pull["target"]}
            results[url] = facts
        return results

    if evidence(live.pop("pulls")) != evidence(case["pulls"]) or any(
        case.get(key) != value for key, value in live.items()
    ):
        raise Unavailable("The decision evidence changed. Refresh the scan.")


def preview(scan):
    """Keep missing inventories explicit. No action grants consent or removes work."""
    if scan["status"] == "stale":
        return {scan["project"]: "stale"}
    actions = {url: case["action"] for url, case in scan["cases"].items()}
    actions.update({key: problem["status"] for key, problem in scan["problems"].items()})
    return actions


def compare(proposed, expected):
    """Report extra, missing and different decisions, including decisions from later handlers."""
    return {
        key: dict(proposed=proposed.get(key), expected=expected.get(key))
        for key in sorted(proposed.keys() | expected.keys())
        if proposed.get(key) != expected.get(key)
    }
