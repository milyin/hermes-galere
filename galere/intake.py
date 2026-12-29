"""One project's GitHub intake observations. No scheduling, publications or card commands."""

from __future__ import annotations

from . import cards, conflicts, issue_dependencies, reports, roadmap
from .config import UMBRELLA
from .github import (
    GitHub,
    GitHubResponseError,
    Unavailable,
    actor,
    canonical,
    deliveries,
    digest,
    labels,
    linked,
    reference,
)
from .manager import Manager, needs_authorization
from .store import Error


class _MissingGrant(Error):
    """The Manager cannot observe this repository."""


class _Reads(GitHub):
    """Share GETs (including failures) across plans, active sources and prerequisites for one scan."""

    def __init__(self, manager):
        super().__init__(manager.cfg, manager.gh.grants)
        self.origin = manager.gh
        self.cache = {}

    def api(self, repo, path, method="GET", body=None):
        if method != "GET" or body is not None:
            raise Error("Intake collection only reads GitHub.")
        key = repo, path
        if not self.grants.get(repo):
            raise _MissingGrant("No GitHub Manager grant for " + repo)
        if key not in self.cache:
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
        if issue.get("state") not in {"open", "closed"} or not isinstance(issue.get("labels"), list):
            raise Unavailable("Missing issue state or labels.")
        return issue

    def pull_record(self, url):
        pull = super().pull_record(url)
        if not isinstance(pull.get("merged"), bool):
            raise Unavailable("Missing delivery merge state.")
        return pull

    def pages(self, repo, path):
        rows = super().pages(repo, path)
        urls = {row.get("html_url") for row in rows}
        if not all(urls) or len(urls) != len(rows):
            raise Unavailable("Missing or repeated GitHub permalinks. Retry the scan.")
        return rows


def _problem(exc):
    if isinstance(exc, _MissingGrant):
        return dict(status="unavailable", reason=str(exc))
    if isinstance(exc, GitHubResponseError):
        retry = exc.status in {408, 429} or exc.status >= 500
        return dict(status="retry" if retry else "unavailable", reason=str(exc))
    if isinstance(exc, Unavailable):
        return dict(status="retry", reason=str(exc))
    if isinstance(exc, Error):
        return dict(status="inconsistent", reason=str(exc))
    return dict(status="retry", reason="Incomplete GitHub response.")


def _publication(item):
    """Keep content and authorship, excluding volatile profile, reaction and transport fields."""
    author = actor(item)
    if not author or not item.get("html_url"):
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
        not record.get("html_url")
        or record["html_url"].casefold() != url.casefold()
        or record["state"] not in {"open", "closed"}
    ):
        raise Error("The GitHub record does not match the requested source or delivery.")
    comments = record["comments_log"]
    if "comments" in record and len(comments) != record["comments"] + record.get("review_comments", 0):
        raise Unavailable("The discussion changed while reading comments.")
    return dict(
        **_publication(record),
        comments_log=[_publication(note) for note in comments],
        operator_activity=manager._operator_activity(record),
    )


def _delivery(manager, original, row, url, heads):
    pull = manager.gh.pull(url)
    repo = reference(manager.cfg, url, "pull")[0]
    head, base = pull["head"], pull["base"]
    if not head["sha"] or not base["ref"]:
        raise Unavailable("Waiting for the delivery head and base.")
    if any(
        not review.get("state") or (review["state"] == "APPROVED" and not review.get("commit_id"))
        for review in pull["reviews"]
    ):
        raise Unavailable("Missing review state or approved revision.")
    result = dict(
        **_discussion(manager, url, pull),
        reviews=[_publication(note) for note in pull["reviews"]],
        head=dict(sha=head["sha"], ref=head.get("ref"), repository=(head.get("repo") or {}).get("full_name")),
        base=dict(ref=base["ref"], sha=base.get("sha")),
        pushed_at=manager.gh.head_pushed_at(pull),
        draft=pull.get("draft", False),
        merged=pull["merged"],
        merged_at=pull.get("merged_at"),
        merge_commit_sha=pull.get("merge_commit_sha"),
        target=repo["branch"],
    )
    if not linked(pull.get("body"), row["source"]):
        raise Error("The delivery does not reference its task.")
    if pull["merged"] and base["ref"] == repo["branch"]:
        commit = pull.get("merge_commit_sha")
        target = heads.get(repo["name"])
        if not commit or not target:
            raise Unavailable("Waiting for the merge commit and destination.")
        result["integrated"] = commit == target or manager.gh.advanced(repo["name"], commit, target)
    if (
        row["phase"] == "approval"
        and cards.current(row).get("wait") == "delivery"
        and not (row["run"] or row["hold"])
    ):
        # The post-fetch head and branch checks must bypass the per-scan cache.
        result["conflict"] = conflicts.check(original, row["id"], url, pull, remember=False)
    return result


def _source(manager, case, row, heads):
    url = case["source"]
    issue = manager.gh.issue(url)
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
    elif row["phase"] == "report_decision":
        case["proposal"] = reports.current(manager, row, issue)
    elif cards.tracking(row):
        objective = roadmap.observe(manager, row, issue, heads, verify=True)
        if objective["report"]:
            objective["report"] = _publication(objective["report"])
        if row["phase"] in {"approval", "verify"} and not objective["reason"]:
            with manager.store.transaction(read=True) as tx:
                review = tx.option("review-" + row["id"], {})
            if not roadmap.matches_review(review, objective["report"], objective["plan"]):
                objective["reason"] = "The independent review changed."
        case["objective"] = objective


def _related(manager, original, case, row, heads):
    case.update(hold=row["hold"], run=row["run"], links=row["links"], acceptance=row["acceptance"])
    case["dependencies"] = row["dependencies"]
    case["require_closed"] = row["require_closed"]
    case["board_waiting"] = row["waiting"]
    case["pulls"] = {}
    case["prerequisites"] = {}
    for link in deliveries(manager.cfg, row["links"]):
        try:
            case["pulls"][link] = _delivery(manager, original, row, link, heads)
        except (Error, KeyError, TypeError) as exc:
            case["problems"][link] = _problem(exc)
    for link, edge in row["issue_dependencies"].items():
        try:
            check = issue_dependencies._check(manager, link, edge["merge"], edge["pulls"], heads)
            case["prerequisites"][link] = dict(merge=edge["merge"], pulls=edge["pulls"], **check)
        except (Error, KeyError, TypeError) as exc:
            case["problems"][link] = _problem(exc)


def _propose(case):
    if case["problems"]:
        statuses = {problem["status"] for problem in case["problems"].values()}
        return next(status for status in ("retry", "unavailable", "inconsistent") if status in statuses)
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


def _snapshot(manager):
    with manager.store.transaction(read=True) as tx:
        project = tx.project(manager.project)
        table = cards.board(tx, manager.project)
    return project, {r["source"].casefold(): r for r in table.values() if r["source"]}


def collect(manager):
    """Collect once with the scheduled Manager's existing App grants. Never reuse a previous scan."""
    project, tracked = _snapshot(manager)
    scan = dict(
        project=manager.project,
        revision=project["revision"],
        operator=manager.operator,
        branches=roadmap.branches(manager.cfg),
        heads={},
        problems={},
        cases={},
        status="complete",
    )
    keys = (
        "resources",
        "apps",
        "operator",
        "label",
        "external_issues",
        "default_pipeline",
        "umbrella_pipeline",
    )
    if project["paused"] or any(manager.cfg[k] != project["config"][k] for k in keys):
        scan["status"] = "stale"
        return scan

    gh = _Reads(manager)
    reader = Manager(manager.store, manager.project, gh, manager.cfg, apps=manager.apps)
    sources = {key: row["source"] for key, row in tracked.items() if not row["closed"]}
    for repo in manager.cfg["resources"]:
        name = repo["name"]
        try:
            head = gh.target(repo)
            if not head:
                raise Unavailable("The destination revision is missing.")
            scan["heads"][name] = head
        except (Error, KeyError, TypeError) as exc:
            scan["problems"][name + "/target"] = _problem(exc)
        try:
            for record in gh.open_issues(repo):
                url = canonical(manager.cfg, record["html_url"], "issues")
                if reference(manager.cfg, url)[0] != repo:
                    raise Error("The intake listing returned an issue from another repository.")
                if record["state"] == "open" and manager.cfg["label"].casefold() in labels(record):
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
                _related(reader, manager, case, row, scan["heads"])
            _source(reader, case, row, scan["heads"])
        except (Error, KeyError, TypeError) as exc:
            case["problems"][url] = _problem(exc)
        case["action"] = _propose(case)
        if case["problems"] or case["action"] == "stale":
            scan["status"] = "partial"
    if scan["problems"]:
        scan["status"] = "partial"
    current, latest = _snapshot(manager)
    if current["paused"] or current["revision"] != project["revision"] or latest != tracked:
        scan.update(status="stale", cases={}, heads={})
    return scan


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
