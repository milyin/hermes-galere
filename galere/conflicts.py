"""Read-only delivery checks before the merge queue owns an approval."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

from . import cards, workspace
from .config import selected_app
from .github import RetryLater, Unavailable, deliveries, git_auth, linked, reference
from .merge_git import Candidate, Rework
from .store import Error


def _inspect(manager, repo, base, head):
    """Fetch only the two histories. No Worker checkout, generators, checks or remote writes."""
    name = repo["name"]
    actor = selected_app(manager.cfg, repo, "GitHubManager")["slug"] + "[bot]"
    try:
        with tempfile.TemporaryDirectory(prefix="galere-merge-") as root:
            env = workspace.git_environment(manager.store, Path(root))
            env.update(GIT_COMMITTER_NAME=actor, GIT_COMMITTER_EMAIL=actor + "@users.noreply.github.com")
            git = Candidate(root, env, analyze=manager.cfg.get("mergeability_analysis"))
            git.git("init", "--quiet")
            with git_auth(manager.gh.grants.get(name), actor) as auth:
                git.git("fetch", "--no-tags", workspace.repository(name), base, head, extra=auth)
            git.inspect(base, head)
    except Rework as exc:
        return exc
    except (Error, OSError) as exc:
        raise RetryLater("github_verify", "Could not check the delivery against its destination.") from exc


def check(manager, card, url, pull, *, remember=True, fresh=None):
    """A GitHub hint can avoid work, but only Git can establish a source conflict."""
    repo = reference(manager.cfg, url, "pull")[0]
    branch = repo["branch"]
    parent = pull["base"]
    head = pull["head"]["sha"]
    if pull["state"] != "open" or pull.get("merged") or pull.get("draft"):
        return
    stacked = parent["ref"] != branch
    if not stacked and pull.get("mergeable") is True and pull.get("mergeable_state") != "dirty":
        return
    # GitHub's PR base SHA can lag the branch or catch up during inspection.
    # Use the live destination for both the trial merge and its cache key.
    base = manager.gh.target(repo)
    if stacked:
        # A stack may still depend on a separate delivery. Once that parent
        # lands, GitHub's mergeability against the parent says nothing about the target.
        if not parent.get("sha") or (
            parent["sha"] != base and not manager.gh.advanced(repo["name"], parent["sha"], base)
        ):
            return
    if not all(re.fullmatch("[a-f0-9]{40}", sha or "") for sha in (head, base)):
        raise Unavailable("Waiting for the current PR head and destination.")
    # A generated-only conflict can remain dirty across many Manager scans.
    key = "checked-merge-" + card
    pair = [branch, base, head]
    with manager.store.transaction(read=True) as tx:
        if tx.option(key, {}).get(url) == pair:
            return
    conflict = _inspect(manager, repo, base, head)
    # A collector may share reads before inspection. Recheck against GitHub afterwards.
    fresh = fresh or manager.gh
    current = fresh.pull_record(url)
    if (
        current["state"] != "open"
        or current.get("merged")
        or current.get("draft")
        or current.get("body") != pull.get("body")
        or current["head"]["sha"] != head
        or current["base"]["ref"] != parent["ref"]
        or (stacked and current["base"].get("sha") != parent["sha"])
        or fresh.target(repo) != base
    ):
        raise RetryLater("github_verify", "Delivery or destination changed during the conflict check.")
    if conflict:
        details = conflict.details(manager.gh.grants.values())
        if "structural_conflicts" in details:
            problem = "Structural conflicts in " + details["structural_conflicts"]
        elif "source_conflicts" in details:
            problem = "Source conflicts in " + details["source_conflicts"]
        else:
            problem = "Merge conflict"
        return dict(
            reason=f"{url} at {head} against {repo['name']} {branch} {base}. {problem}.",
            rework=dict(
                url=url,
                head=head,
                repository=repo["name"],
                branch=branch,
                base=base,
                **details,
            ),
        )
    if remember:
        with manager.store.transaction("supervisor") as tx:
            tx.set_option(key, {**tx.option(key, {}), url: pair})


def revise(manager, row, conflict):
    """Commit a verified conflict only if the same decision is still pending."""
    with manager.store.transaction("GitHubManager") as tx:
        project = tx.project(manager.project)
        current = tx.card(row["id"], manager.project)
        manager.check_settings(tx, current)
        if (
            project["paused"]
            or current["hold"]
            or current["phase"] != "approval"
            or cards.current(current).get("wait") != "delivery"
            or any(current[k] != row[k] for k in ("generation", "snapshot", "selection", "links", "source"))
            or tx.one("SELECT 1 FROM runs WHERE card=? AND handled=0", row["id"])
        ):
            raise Error("Delivery decision changed during verification.")
        cards.return_delivery(tx, current, conflict)


def find(manager, card, source, links):
    """Check all current deliveries, independently of the step that led to the decision."""
    for url in deliveries(manager.cfg, links):
        try:
            pull = manager.gh.pull_record(url)
            if not linked(pull.get("body"), source):
                continue
            if conflict := check(manager, card, url, pull):
                return conflict
        except Error:
            # One inaccessible PR must not hide a conflict on another delivery.
            # Confirmation still verifies the complete set.
            continue


def reconcile(manager, table):
    for row in table.values():
        if (
            row["phase"] != "approval"
            or not row["source"]
            or row["hold"]
            or row["run"]
            or cards.current(row).get("wait") != "delivery"
        ):
            continue
        try:
            if conflict := find(manager, row["id"], row["source"], row["links"]):
                revise(manager, row, conflict)
        except Error:
            # An incomplete scan cannot invalidate the decision. Retry next time.
            continue
