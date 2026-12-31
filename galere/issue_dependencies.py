"""GitHub prerequisites and delivery checks. Keep GitHub checks outside card transactions."""

from __future__ import annotations

from . import intake_requirements, publications
from .github import Unavailable, canonical, deliveries, integrated, read_status, reference
from .store import Error


def key(card):
    return "issue-dependencies-" + card


def save(tx, card, issues):
    if issues:
        tx.set_option(key(card), issues)
    else:
        tx.execute("DELETE FROM options WHERE name=?", key(card))


def identity(ref):
    """Compare canonical issue URLs across repository spelling changes. Leave card IDs intact."""
    return ref.casefold() if ref.startswith("https://") else ref


def _pending(merge, pulls):
    return dict(merge=merge, pulls=pulls, status="Awaiting GitHub check")


def reopen(tx, card):
    """Keep the requirements but gate the new generation until the post-commit lookup finishes."""
    invalidate(tx, card)


def invalidate(tx, card, targets=None):
    """Withdraw cached proof while preserving the original deliveries and release conditions."""
    previous = tx.option(key(card), {})
    updated = {
        url: _pending(edge["merge"], edge["pulls"]) if targets is None or url in targets else edge
        for url, edge in previous.items()
    }
    if updated != previous:
        save(tx, card, updated)


def select(tx, row, targets, required, evidence):
    """Keep verified observations only while their requirements are unchanged."""
    previous = tx.option(key(row["id"]), {})
    by_issue = {identity(url): edge for url, edge in previous.items()}
    issues = {}
    for url in targets:
        if not url.startswith("https://"):
            continue
        if row["source"] and identity(url) == identity(row["source"]):
            raise Error("A dependency would create a cycle")
        old = by_issue.get(identity(url), {})
        merge = url in required
        pulls = evidence.get(url, old.get("pulls", [])) if merge else []
        if old.get("merge") == merge and old["pulls"] == pulls:
            issues[url] = old
        else:
            issues[url] = _pending(merge, pulls)
    if previous != issues:
        save(tx, row["id"], issues)
    if evidence:
        # An explicit Manager selection supersedes our inferred delivery list.
        name = intake_requirements.key(row["id"])
        state = tx.option(name, {})
        automatic = state.get("automatic", [])
        if set(automatic).intersection(evidence):
            state["automatic"] = [url for url in automatic if url not in evidence]
            tx.set_option(name, state)


def apply(row, cfg):
    """The board never does I/O. A changed destination invalidates cached proof immediately."""
    issues = row["issue_dependencies"]
    if not issues:
        return
    branches = {r["name"].casefold(): r["branch"] for r in cfg["resources"]}
    for url, edge in issues.items():
        row["dependencies"].append(url)
        if edge.get("verified") and any(
            branches.get(name.casefold()) != branch for name, branch in edge["targets"].items()
        ):
            edge.update(verified=False, status="Project targets changed · awaiting GitHub check")
        if not edge.get("verified"):
            row["waiting"].append(url)


def current_targets(cfg, parent):
    """Check a tracked closure against live settings, even between intake scans."""
    accepted = (parent["acceptance"] or {}).get("pulls", {})
    try:
        if accepted.keys() != set(deliveries(cfg, parent["links"])):
            return False
        return all(
            record.get("target") == reference(cfg, link, "pull")[0]["branch"]
            for link, record in accepted.items()
        )
    except Error:
        return False  # A delivery repository is no longer configured.


def closure_problem(issue):
    """A closed issue can represent abandonment as well as completion."""
    if issue.get("state_reason") != "completed":
        return dict(
            status="Issue closed without confirmed completion",
            problem="inconsistent" if issue.get("state_reason") else "retry",
        )
    return None


def require_completed_discussions(manager, url, pulls=(), *, include_listed=False):
    """Recheck the source and known delivery discussions before release."""
    issue = manager.gh.issue(url, verify_counts=True)
    if issue["state"] != "closed" or closure_problem(issue):
        raise Unavailable("The prerequisite completion changed while reading its discussion")
    if stop := publications.operator_stop(issue, manager.operator):
        raise Error("Resolve the prerequisite work stop at " + stop)
    if include_listed:
        # This is a stop check. Read current declarations alongside any accepted set.
        pulls = dict.fromkeys((*pulls, *intake_requirements.listed_deliveries(manager, issue)))
    discussions = {}
    for link in pulls:
        discussion = manager.gh.pull(link, verify_counts=True)
        if stop := publications.operator_stop(discussion, manager.operator):
            raise Error("Resolve the prerequisite work stop at " + stop)
        discussions[link] = discussion
    return discussions


def _landing(pull):
    return (
        pull.get("state"),
        pull.get("merged"),
        pull.get("merge_commit_sha"),
        (pull.get("base") or {}).get("ref"),
        (pull.get("head") or {}).get("sha"),
    )


def observe(manager, url, merge, pulls, heads):
    """Distinguish a known wait from missing proof or a conflicting publication."""
    cfg, gh = manager.cfg, manager.gh
    repo = reference(cfg, url, "issues")[0]
    issue = gh.issue_record(url)
    if issue.get("state") != "closed":
        return dict(status="Issue open · waiting for completion or intake")
    if problem := closure_problem(issue):
        return problem
    targets = {repo["name"]: repo["branch"]}
    if not merge:
        require_completed_discussions(manager, url, include_listed=True)
        return dict(verified=True, targets=targets, status="Completed on GitHub")
    return observe_merges(manager, url, dict.fromkeys(pulls), heads, targets)


def observe_merges(manager, url, pulls, heads, targets=None):
    """Check each PR on its own target. Tracked PRs also have an acceptance record."""
    cfg, gh = manager.cfg, manager.gh
    if targets is None:
        targets = {}
    if not pulls:
        return dict(status="Waiting for the Manager to identify the delivery PRs", problem="inconsistent")
    commits, landings = {}, {}
    for link, record in pulls.items():
        repo = reference(cfg, link, "pull")[0]
        name, branch = repo["name"], repo["branch"]
        if record is not None and not heads.get(name):
            return dict(status="Missing current delivery target", obstacle=link, problem="retry")
        pull = gh.pull_record(link)
        if record is not None:
            head = (pull.get("head") or {}).get("sha")
            if not head:
                return dict(status="Missing delivery head", obstacle=link, problem="retry")
            if head != record["head"] or pull.get("state") != "closed":
                return dict(status="The accepted delivery changed", obstacle=link, problem="inconsistent")
        if "body" not in pull:
            return dict(status="Missing delivery PR description", obstacle=link, problem="retry")
        if not publications.visible_reference(pull, url):
            return dict(
                status="Delivery PR does not reference this issue", obstacle=link, problem="inconsistent"
            )
        base = (pull.get("base") or {}).get("ref")
        if not base:
            return dict(status="Missing delivery base branch", obstacle=link, problem="retry")
        if pull.get("merged") is not True or base != branch:
            return dict(status=f"Waiting for merge into {name} · {branch}", obstacle=link)
        commit = pull.get("merge_commit_sha")
        if not commit:
            return dict(status="Waiting for a confirmed merge commit", obstacle=link, problem="retry")
        if not integrated(gh, repo, commit, heads):
            return dict(
                status=f"Merge commit missing from {name} · {branch}", obstacle=link, problem="inconsistent"
            )
        targets[name] = branch
        commits[link] = commit
        landings[link] = _landing(pull)
    discussions = require_completed_discussions(manager, url, pulls)
    if any(_landing(pull) != landings[link] for link, pull in discussions.items()):
        raise Unavailable("A prerequisite delivery changed while reading its discussion")
    return dict(verified=True, targets=targets, commits=commits, status="Completed and merged")


def refresh(manager, card=None, *, heads=None):
    """Deduplicate shared prerequisites per scan. Never hold a write lock over GitHub reads."""
    with manager.store.transaction(read=True) as tx:
        rows = tx.all(
            """SELECT c.id, c.generation, o.settings FROM cards c JOIN options o ON o.name='issue-dependencies-' || c.id
               WHERE c.project=? AND c.deleted IS NULL AND c.phase!='closed' AND (? IS NULL OR c.id=?)""",
            manager.project,
            card,
            card,
        )
        for row in rows:
            row["automatic"] = tx.option(intake_requirements.key(row["id"]), {}).get("automatic", [])
    if heads is None:
        heads = {}
    checks, problems = {}, {}
    for row in rows:
        previous = row["settings"]
        updated = {}
        for url, edge in previous.items():
            merge, pulls = edge["merge"], edge["pulls"]
            automatic = url in row["automatic"]
            request = url, merge, tuple(pulls), automatic
            if request not in checks:
                try:
                    checks[request] = observe(manager, url, merge, pulls, heads)
                    if merge and checks[request].get("verified"):
                        intake_requirements.deliveries(manager, url, pulls, automatic=automatic)
                except Error as exc:
                    checks[request] = dict(
                        status="GitHub lookup failed · check links and access", problem=read_status(exc)
                    )
            updated[url] = dict(merge=merge, pulls=pulls, **checks[request])
            # Retry classification belongs to this scan, not the saved dependency.
            if problem := updated[url].pop("problem", None):
                problems.setdefault((row["id"], row["generation"]), {})[url] = problem
        if updated == previous:
            continue
        with manager.store.transaction("GitHubManager") as tx:
            project = tx.project(manager.project)
            if project["paused"] or project["config"]["resources"] != manager.cfg["resources"]:
                continue
            if (
                tx.option(key(row["id"])) == previous
                and tx.card(row["id"])["generation"] == row["generation"]
            ):
                save(tx, row["id"], updated)
    return problems


def evidence(cfg, raw, targets):
    """Staff select the deliveries. Never accept a caller's assertion that they landed."""
    if not isinstance(raw, dict):
        raise Error("Map each issue URL to its delivery PR URLs in merge_evidence")
    result = {}
    for issue, pulls in raw.items():
        url = canonical(cfg, issue, "issues")
        if url not in targets or url in result or not isinstance(pulls, list):
            raise Error("Supply one PR list per selected issue without a card")
        result[url] = list(dict.fromkeys(canonical(cfg, link, "pull") for link in pulls))
    return result
