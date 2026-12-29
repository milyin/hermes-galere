"""Resolve explicit waits in one complete source discussion and its current deliveries."""

import re

from . import publications
from .github import URLS, Unavailable, actor, canonical, reference, signed_by
from .store import Error

# The two plain forms documented in Cards. No inference from mentions or checkboxes.
_BLOCK = re.compile(
    r"(?:- )?Blocked by (\S+?)(?:\.? (?:— )?(Wait for merge|After review)"
    r"(?: (?:so |because |for |— ).+)?)?\.?",
    re.I,
)
_MERGE = re.compile(r"(?:- )?Wait for merge of (\S+?)\.?", re.I)
_UNCLEAR = re.compile(
    r"\b(?:blocked by|wait for merge|depends on|dependent on|cannot stack|"
    r"must (?:land|merge)|after (?:it |this |the PR )?(?:lands|merges)|"
    r"wait until|wait for .* to (?:merge|land)|no longer (?:blocked|need)|unblocked|prerequisites?\b\s*:)",
    re.I,
)


def authors(tx, project):
    """Use actual Worker identities, including planning jobs and workers creating sibling tasks."""
    rows = tx.all(
        """SELECT DISTINCT json_extract(r.config,'$.identity') AS settings,
                  json_extract(r.config,'$.signature') AS signature
           FROM runs r LEFT JOIN cards c ON c.id=r.card
           WHERE r.project=? AND r.kind='worker' AND r.state='finished' AND r.purpose!='dialogue'
             AND (r.job IS NOT NULL OR r.generation=c.generation)
             AND json_type(r.config,'$.identity')='object' AND json_type(r.config,'$.signature')='text'""",
        project,
    )

    return [dict(identity=row["settings"], signature=row["signature"]) for row in rows]


def _target(cfg, link, owners):
    if len(link) > 2048:
        raise Error("Invalid prerequisite link")
    _, kind, _ = reference(cfg, link)
    url = canonical(cfg, link, kind)
    if link.casefold() != url.casefold():
        raise Error("Expected an exact prerequisite link")
    if kind == "issues":
        return url
    matches = owners.get(url, set())
    if len(matches) != 1:
        raise Error("Check the task for the referenced PR")
    return next(iter(matches))


def _edge(cfg, line, owners):
    if match := _MERGE.fullmatch(line):
        return _target(cfg, match[1], owners), True
    if match := _BLOCK.fullmatch(line):
        if len(URLS.findall(line)) == 1:
            return _target(cfg, match[1], owners), (match[2] or "").lower() == "wait for merge"
    raise Error("Check the prerequisite wording and release condition")


def _legacy(manager, item, authorized, owners, requirements):
    lines = publications._lines(item)
    if lines is None:
        if _UNCLEAR.search(item.get("body") or "") or publications.INITIAL in (item.get("body") or ""):
            raise Error("Check the scope of the prerequisite text")
        return
    for line in lines:
        if not _UNCLEAR.search(line):
            continue
        if actor(item) != manager.operator:
            repo = reference(manager.cfg, item["html_url"].split("#")[0])[0]["name"]
            if not any(signed_by(item, cfg, repo) for cfg in authorized):
                raise Error("Check who requested this prerequisite")
        url, merge = _edge(manager.cfg, line, owners)
        if url in requirements and requirements[url] != merge:
            raise Error("Conflicting release conditions for " + url)
        requirements[url] = merge


def read(manager, case, authors, owners):
    issue = case["issue"]
    for note in issue["comments_log"]:
        if note["html_url"].partition("#")[0].casefold() != case["source"].casefold() or not comment_id(
            note["html_url"]
        ):
            raise Unavailable("Check the issue comment permalinks")
    facts = publications.prerequisites(manager.cfg, issue, authors)
    if facts["status"] == "conflict":
        raise Error("Check the prerequisite declaration at " + facts["source"])
    requirements = {url: edge["merge"] for url, edge in facts.get("requirements", {}).items()}
    if facts["status"] == "legacy":
        for item in [issue, *issue["comments_log"]]:
            _legacy(manager, item, authors, owners, requirements)
    else:
        # A newer free-form instruction cannot silently disappear behind a signed list.
        for note in issue["comments_log"]:
            if comment_id(note["html_url"]) > comment_id(facts["source"]):
                _legacy(manager, note, authors, owners, requirements)
    for pull in case.get("pulls", {}).values():
        for item in [pull, *pull["comments_log"], *pull["reviews"]]:
            if item.get("state") not in {"DISMISSED", "PENDING"}:
                _legacy(manager, item, authors, owners, requirements)
    return requirements, facts["source"] if facts["status"] == "explicit" else None


def comment_id(url):
    suffix = url.partition("#issuecomment-")[2]
    return int(suffix) if suffix.isdecimal() and len(suffix) <= 20 else 0


def worker_block(cfg, reason, requirements):
    """A URL somewhere in a question or an operational error cannot authorize a retry."""
    try:
        lines = [line.strip() for line in reason.splitlines() if line.strip()]
        return bool(lines) and all(
            requirements.get(url) == merge for url, merge in (_edge(cfg, line, {}) for line in lines)
        )
    except Error:
        return False


def deliveries(manager, url):
    """Only an explicit operator list can identify a complete set without a local receipt."""
    issue = manager.gh.issue(url)
    if issue["state"] != "closed" or issue.get("state_reason") != "completed":
        raise Error("Check completion of " + url)
    if "comments" in issue and issue["comments"] != len(issue["comments_log"]):
        raise Unavailable("The prerequisite discussion changed")
    links, mentions = [], set()
    for item in [issue, *issue["comments_log"]]:
        if item is not issue and (
            not isinstance(item.get("html_url"), str)
            or not comment_id(item["html_url"])
            or item["html_url"].partition("#")[0].casefold() != url.casefold()
        ):
            raise Unavailable("Check the prerequisite comment permalinks")
        if (
            not isinstance(item.get("body") or "", str)
            or not isinstance(item.get("user"), dict)
            or not isinstance(item["user"].get("login"), str)
        ):
            raise Unavailable("Check the prerequisite discussion")
        lines = publications._lines(item)
        if lines is None:
            raise Error("Check the delivery discussion for " + url)
        for line in lines:
            mentions.update(link for link in URLS.findall(line) if "/pull/" in link)
            if actor(item) == manager.operator and (
                match := re.fullmatch(r"Deliver(?:y|ies): (.+)", line, re.I)
            ):
                if links:
                    raise Error("Check conflicting delivery lists for " + url)
                links = [publications._url(manager.cfg, link, "pull") for link in match[1].split(", ")]
    if not links or set(links) != mentions:
        raise Error("Identify every delivery for " + url)
    return links
