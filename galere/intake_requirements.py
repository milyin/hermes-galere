"""Resolve explicit waits in one complete source discussion and its current deliveries."""

import re

from . import publications
from .github import URLS, Unavailable, actor, canonical, reference, signed_by
from .store import Error

# The two plain forms documented in Cards. No inference from mentions or checkboxes.
_BLOCK = re.compile(
    r"(?:- )?Blocked by (\S+?)(?:\.? (?:— )?(Wait for merge|After review)"
    r"(?: (?:so |because |for |— )(.+))?)?\.?",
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
        """SELECT DISTINCT CASE WHEN r.job IS NULL THEN r.card END AS card,
                  json_extract(r.config,'$.identity') AS settings,
                  json_extract(r.config,'$.signature') AS signature
           FROM runs r LEFT JOIN cards c ON c.id=r.card
           WHERE r.project=? AND r.kind='worker' AND r.state='finished' AND r.purpose!='dialogue'
             AND (r.job IS NOT NULL OR r.generation=c.generation)
             AND json_type(r.config,'$.identity')='object' AND json_type(r.config,'$.signature')='text'""",
        project,
    )

    return [dict(card=row["card"], identity=row["settings"], signature=row["signature"]) for row in rows]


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
        explanation = match[3] or ""
        merge = (match[2] or "").lower() == "wait for merge"
        if (
            publications.MARKER.search(explanation)
            or re.search(r"\bAfter review\b", explanation, re.I)
            or (not merge and _UNCLEAR.search(explanation))
        ):
            raise Error("Check conflicting prerequisite instructions")
        if len(URLS.findall(line)) == 1:
            return _target(cfg, match[1], owners), merge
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


def read(manager, case, authors, owners, receipt):
    issue = case["issue"]
    for note in issue["comments_log"]:
        if note["html_url"].partition("#")[0].casefold() != case["source"].casefold() or not comment_id(
            note["html_url"]
        ):
            raise Unavailable("Check the issue comment permalinks")
    # A sibling Worker may have created the issue. Updates to a tracked
    # issue need its own Worker or a project planning job.
    updates = (a for a in authors if not case["card"] or a["card"] in (None, case["card"]))
    facts = publications.prerequisites(manager.cfg, issue, authors, updates=updates, verified=receipt)
    if facts["status"] == "conflict":
        raise Error("Check the prerequisite declaration at " + facts["source"])
    requirements = {}
    for url, edge in facts.get("requirements", {}).items():
        if not edge["merge"] and _UNCLEAR.search(edge["reason"]):
            raise Error("Check conflicting prerequisite instructions")
        requirements[url] = edge["merge"]
    publication = facts["source"] if facts["status"] == "explicit" else None
    operator = {}
    for item in [issue, *issue["comments_log"]]:
        # Only agent instructions can be superseded by a signed list.
        if actor(item) == manager.operator:
            _legacy(manager, item, authors, owners, operator)
        elif not publication or comment_id(item["html_url"]) > comment_id(publication):
            _legacy(manager, item, authors, owners, requirements)
    for pull in case.get("pulls", {}).values():
        for item in [pull, *pull["comments_log"], *pull["reviews"]]:
            if item.get("state") not in {"DISMISSED", "PENDING"}:
                target = operator if actor(item) == manager.operator else requirements
                _legacy(manager, item, authors, owners, target)
    for url, merge in operator.items():
        if url in requirements and requirements[url] != merge:
            raise Error("Conflicting operator and agent release conditions for " + url)
        requirements[url] = merge
    return requirements, facts.get("receipt"), operator


def comment_id(url):
    suffix = url.partition("#issuecomment-")[2]
    return int(suffix) if suffix.isdecimal() and len(suffix) <= 20 else 0


def worker_edges(cfg, reason):
    """Parse each line of a Worker block with its release condition."""
    edges = []
    for line in reason.splitlines():
        if line := line.strip():
            try:
                url, merge = _edge(cfg, line, {})
            except Error:
                return []
            edges.append((line, url, merge))
    return edges


def worker_block(edges, requirements, issue):
    """Match the entire Worker reason, including any explanation after the release condition."""
    for line, url, merge in edges:
        if requirements.get(url) != merge:
            return False
        # The short form states only a dependency. Never consume a free-form suffix
        # just because it starts with "so" or "because".
        suffix = line.split(URLS.search(line)[0], 1)[1]
        if re.fullmatch(r"(?:\.? (?:— )?(?:Wait for merge|After review))?\.?", suffix, re.I):
            continue
        if not any(
            line.removeprefix("- ") == published.removeprefix("- ")
            for item in [issue, *issue["comments_log"]]
            for published in publications._lines(item) or []
        ) or re.search(r"[.!?;]\s|\b(?:also|and|plus)\b", suffix.lstrip(". "), re.I):
            return False
    return bool(edges)


def key(card):
    return "intake-requirements-" + card


def restart(tx, row):
    """The new generation inherits unresolved checks, independent of the old run or hold."""
    name = key(row["id"])
    state = tx.option(name, {})
    check = state.get("pending_check")
    if check and check["generation"] == row["generation"]:
        state["pending_check"] = dict(generation=row["generation"] + 1, targets=check["targets"])
        tx.set_option(name, state)


def _delivery_list(manager, issue, *, optional):
    """Read explicit operator lists and collect incidental mentions only for merge checks."""
    url = issue["html_url"]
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
        operator = actor(item) == manager.operator
        if optional:
            if not operator:
                continue
            lines = (
                line
                for block in publications.visible_text_blocks(item.get("body") or "", link_destinations=True)
                for line in block.splitlines()
            )
        else:
            lines = publications._lines(item)
            if lines is None:
                raise Error("Check the delivery discussion for " + url)
        for line in lines:
            if not optional:
                mentions.update(link for link in URLS.findall(line) if "/pull/" in link)
            if operator and (match := re.fullmatch(r"Deliver(?:y|ies): (.+)", line, re.I)):
                if links:
                    raise Error("Check conflicting delivery lists for " + url)
                links = [publications._url(manager.cfg, link, "pull") for link in match[1].split(", ")]
    return links, mentions


def listed_deliveries(manager, issue):
    """Use a declared delivery list for discussion checks without requiring one."""
    links, _ = _delivery_list(manager, issue, optional=True)
    return links


def deliveries(manager, url, pulls, *, automatic):
    """A Manager selection can stand alone, but cannot contradict a current operator list."""
    issue = manager.gh.issue(url)
    if issue["state"] != "closed" or issue.get("state_reason") != "completed":
        raise Error("Check completion of " + url)
    if "comments" in issue and issue["comments"] != len(issue["comments_log"]):
        raise Unavailable("The prerequisite discussion changed")
    links, mentions = _delivery_list(manager, issue, optional=False)
    if not links and pulls and not automatic:
        # Free-form lists and instructions cannot prove completeness, but
        # an additional PR makes a previously selected subset uncertain.
        if mentions.difference(pulls):
            raise Error("Check the changed delivery set for " + url)
        return None
    if not links or set(links) != mentions:
        raise Error("Identify every delivery for " + url)
    if pulls and set(links) != set(pulls):
        raise Error("Check the changed delivery set for " + url)
    return links
