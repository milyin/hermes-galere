"""Optional, evidence-based issue suggestions from actual delivery returns."""

from __future__ import annotations

import hashlib
import re
import subprocess
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from . import VERSION, host, logs
from .config import selected_app
from .github import LINK, actor
from .store import Error, encode

WINDOW = 90 * 86400
GENERATED = re.compile(
    rb"(?i)(?://|/\*+(?:\s+\*)?|#|<!--|--|;)[ \t]*(?:this file (?:is |was )?)?"
    rb"(?:auto(?:matically)?[- ]?generated|(?:code )?generated (?:by|from)|@generated)\b"
)
ADVICE = {
    "sentences": (
        "In each replay, Git merged this file cleanly after splitting sentences onto separate lines.",
        "Try one sentence per line in the affected prose. Check that rendering stays identical.",
    ),
    "lines": (
        "In each replay, Git merged this file cleanly after inserting a blank line between neighboring lines.",
        "Try separating adjacent entries into sections or individual files. Check that ordering and "
        "behavior stay unchanged. The blank lines were a diagnostic experiment only.",
    ),
    "generated": (
        "The ancestor, target and delivery each have a generated-file header.",
        "Find the inputs and generator. Rebuild twice in clean trees and compare bytes with the tracked "
        "output. Only if reproducible and free of manual edits, propose destination attributes "
        "(`linguist-generated` and a named `galere-generator`) and a reviewed queue command and checks.",
    ),
}


def _merge(env, versions):
    with tempfile.TemporaryDirectory(prefix="galere-merge-") as folder:
        for name, data in zip(("ancestor", "target", "delivery"), versions):
            (Path(folder) / name).write_bytes(data)
        return subprocess.run(
            ["git", "merge-file", "-p", "target", "ancestor", "delivery"],
            cwd=folder,
            env={k: env[k] for k in ("PATH", "HOME", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM") if k in env},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        ).returncode


def inspect(git, sources):
    """Probe the exact unmerged stages. Never run project commands or export file contents."""
    if len(sources) != 1 or not re.fullmatch(r"[a-zA-Z0-9_./-]{1,200}", sources[0]):
        return ""
    path = sources[0]
    try:
        refs = [f":{stage}:{path}" for stage in (1, 2, 3)]
        # A rename can put all three stages under one path even though it
        # only exists on one side. Both report links must resolve to the blobs
        # we actually replay, including when a former name has been reused.
        queries = refs + [f"HEAD:{path}", f"MERGE_HEAD:{path}"]
        objects = git.git("cat-file", "--batch-check", data=("\n".join(queries) + "\n").encode()).splitlines()
        if len(objects) != 5 or objects[1:3] != objects[3:]:
            return ""
        if any(int(obj.split()[-1]) > 2_000_000 for obj in objects[:3]):
            return ""
        versions = [git.git("cat-file", "blob", ref) for ref in refs]
        if any(b"\0" in data for data in versions):
            return ""
        # Only the opening comment can identify the file. Handwritten guides
        # may quote an entire generated file inside a fenced example.
        headers = [GENERATED.match(data[:512].removeprefix(b"\xef\xbb\xbf").lstrip()) for data in versions]
        if any(headers):
            return "generated" if all(headers) else ""
        if any(len(data) > 256_000 for data in versions) or not 1 <= _merge(git.env, versions) <= 127:
            return ""
        if path.lower().endswith((".md", ".rst", ".txt")):
            split = [re.sub(rb"(?<=[.!?]) (?=\S)", b"\n", data) for data in versions]
            if split != versions and _merge(git.env, split) == 0:
                return "sentences"
        if _merge(git.env, [v.replace(b"\n", b"\n\n") for v in versions]) == 0:
            return "lines"
    except (OSError, ValueError, subprocess.TimeoutExpired):
        # A failed experiment cannot change a queue result or a delivery decision.
        pass
    return ""


def record(tx, project, rework):
    """Called under the transition lock, only when routing work back for a delivery."""
    # Keep internal probe results out of the next Worker's feedback.
    kind = rework.pop("analysis", None)
    if kind is None or not rework.get("source_conflicts") or rework.get("preceding_heads"):
        return
    if not tx.project(project)["config"].get("mergeability_analysis"):
        return
    key = "source-returns-" + project
    rows = tx.option(key, [])
    facts = {k: rework[k] for k in ("repository", "branch", "url", "head", "base")}
    if any(all(r[k] == v for k, v in facts.items()) for r in rows):
        return
    row = dict(facts, at=tx.at)
    if kind in ADVICE and "[redacted]" not in rework["source_conflicts"]:
        row.update(path=rework["source_conflicts"], kind=kind)
    tx.set_option(key, [*rows[-99:], row])


@dataclass
class Finding:
    repo: str
    branch: str
    path: str
    kind: str
    rows: list
    total: int

    @property
    def key(self):
        # Shared by projects targeting the same file. New PRs do not change the marker.
        target = encode([self.repo.lower(), self.branch, self.path])
        return "mergeability-" + hashlib.sha256(target.encode()).hexdigest()


def _candidate(tx, manager):
    targets = {(r["name"], r["branch"]) for r in manager.cfg["resources"]}
    groups, totals = defaultdict(list), defaultdict(int)
    for row in tx.option("source-returns-" + manager.project, []):
        target = row["repository"], row["branch"]
        if target not in targets or row["at"] < tx.at - WINDOW:
            continue
        totals[target] += 1
        if "kind" in row:
            groups[(*target, row["path"], row["kind"])].append(row)
    for (repo, branch, path, kind), rows in sorted(groups.items(), key=lambda pair: -len(pair[1])):
        if len({r["url"] for r in rows}) < 2 or len({r["head"] for r in rows}) < 2:
            continue
        finding = Finding(repo, branch, path, kind, rows, totals[repo, branch])
        previous = tx.option(finding.key, {})
        if not previous.get("url") and tx.at >= previous.get("retry", 0):
            return finding


def _publication(finding):
    finding_text, advice = ADVICE[finding.kind]
    # Show several distinct deliveries even when one has many revisions.
    examples = {r["url"]: r for r in finding.rows}
    title = f"Reduce recurring merge conflicts in {finding.path}"
    body = (
        f"Developers had to revise {len(examples)} PRs targeting `{finding.branch}`. "
        f"In {len(finding.rows)} of {finding.total} recorded source-conflict returns, `{finding.path}` "
        f"was the only source conflict and showed the same pattern. {finding_text}\n\n"
        f"{advice} Replay the examples below, verify both edits survive and keep disagreements in "
        "handwritten content subject to review. Submit any changes through normal review.\n\n"
        "The sample covers up to 100 project source-conflict returns in the past 90 days. "
        "Repeated checks of the same PR head and target pair count once. The count excludes generated "
        "outputs already marked on the destination and intermediate merges in a stack.\n\n"
        "| Delivery | PR head | Target |\n| --- | --- | --- |\n"
    )

    def link(sha):
        return f"[`{sha}`](https://github.com/{finding.repo}/blob/{sha}/{finding.path})"

    for row in list(examples.values())[-5:]:
        body += f"| {row['url']} | {link(row['head'])} | {link(row['base'])} |\n"
    return dict(
        title=title,
        body=body
        + f"\n<!-- galere-{finding.key} -->\n\nGitHubManager {VERSION}, automatic mergeability analysis",
    )


def _existing(issues, finding):
    marker = f"galere-{finding.key}"
    # A trailing sentence period is punctuation, but an extension is part of the path.
    path = re.compile(rf"(?<![\w./-])(?:\./)?{re.escape(finding.path)}(?![\w/-]|\.[\w.-])")
    for issue in issues:
        if "pull_request" in issue:
            continue
        text = issue["title"] + "\n" + (issue.get("body") or "")
        if marker in text or (
            path.search(text) and re.search(r"\b(?:mergeability|conflicts?)\b", text, re.I)
        ):
            return issue["html_url"]


def _active(tx, manager):
    project = tx.project(manager.project)
    cfg = project["config"]
    return (
        cfg.get("mergeability_analysis")
        and not project["paused"]
        and not host.paused(manager.store)
        and tx.option("cron", {}).get("enabled") is not False
        and all(cfg[k] == manager.cfg[k] for k in ("resources", "apps", "operator"))
    )


def reconcile(manager, check):
    """At most one issue per scheduled turn. Keep tracker outages out of normal intake."""
    with manager.store.transaction(read=True) as tx:
        finding = _candidate(tx, manager)
        if not finding or not _active(tx, manager):
            return
    repo = finding.repo
    payload = _publication(finding)
    if logs.redact(encode(payload), manager.gh.grants.values()) != encode(payload):
        return
    check()
    with manager.store.transaction("GitHubManager") as tx:
        if not _active(tx, manager) or _candidate(tx, manager) != finding:
            return
        # Reserve across projects sharing a destination. Even after an interrupted
        # request, wait before another attempt and always re-read the tracker first.
        retry = tx.at + 3600
        tx.set_option(finding.key, dict(retry=retry))
    try:
        existing = _existing(manager.gh.pages(repo, "issues?state=all"), finding)
    except Error:
        return
    check()
    if existing:
        url = existing
    else:
        with manager.store.transaction(read=True) as tx:
            if not _active(tx, manager) or tx.at >= retry or tx.option(finding.key) != dict(retry=retry):
                return
        try:
            created = manager.gh.api(repo, "issues", "POST", payload)
            url = created.get("html_url", "")
            match = LINK.fullmatch(url)
            if not match or match[1].lower() != repo.lower() or match[2] != "issues":
                return
            saved = manager.gh.issue_record(url)
            resource = next(r for r in manager.cfg["resources"] if r["name"] == repo)
            app = selected_app(manager.cfg, resource, "GitHubManager")
            if actor(saved) != app["slug"].lower() + "[bot]" or any(
                saved.get(k) != v for k, v in payload.items()
            ):
                return
        except Error:
            return
    with manager.store.transaction("GitHubManager") as tx:
        tx.set_option(finding.key, dict(url=url))
