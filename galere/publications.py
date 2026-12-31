"""Read explicit GitHub facts from complete observations. No I/O or workflow decisions.

Callers supply the authorized run configs for this project and generation, never
identities inferred from the text. Keep the original discussions for judgment.
"""

import re
from collections import defaultdict
from datetime import datetime
from html.parser import HTMLParser

from markdown_it import MarkdownIt

from . import steps
from .config import selected_app
from .github import actor, canonical, digest, edited, reference, signed_by
from .store import Error

INITIAL = "## Prerequisites"
UPDATE = "## Prerequisites update"
EDGE = re.compile(r"- Blocked by (\S+) — (After review|Wait for merge) — (\S.*)")
MARKER = re.compile(r"\b(?:Blocked by|Wait for merge)\b", re.I)
HTML = re.compile(r"<!--|<(?:pre|code|blockquote|script|style|textarea)\b", re.I)
INLINE_CODE = re.compile(r"<code>[^<>]*</code>", re.I)
BLOCKS = MarkdownIt("commonmark").disable("inline")
SHA = re.compile("[0-9a-f]{40}")
FINDING = re.compile(r"Blocking finding (\S+) ([0-9a-f]{40})", re.I)
DISPOSITION = "Finding addressed {} — "
DISPOSITION_LINE = re.compile(DISPOSITION.format(r"(\S+)") + r"(\S.*)")
FINDING_SIGNATURE = re.compile(r"(\S+) \S+\+\w+, [^,]+, [^,]+, [^,]+")


class _Details(HTMLParser):
    """Track collapsible logs even when Markdown splits them into several blocks."""

    depth = 0

    def handle_starttag(self, tag, attrs):
        if tag == "details":
            self.depth += 1

    def handle_endtag(self, tag):
        if tag == "details" and self.depth:
            self.depth -= 1


def _lines(item, *, skip_html=False):
    """Keep exact source text for signatures and links, using CommonMark for block boundaries."""
    body = (item.get("body") or "").replace("\r\n", "\n").replace("\r", "\n")
    examples = set()
    details = _Details() if skip_html else None
    log_start = None
    for token in BLOCKS.parse(body):
        if token.level >= BLOCKS.options["maxNesting"] - 1:
            # Beyond the parser's nesting limit we cannot establish visibility.
            return None
        if token.type in {"blockquote_open", "fence", "code_block"}:
            examples.update(range(*token.map))
        elif token.type == "html_block" and token.map[0] not in examples:
            if details is None:
                # Raw HTML has its own visibility rules, even for apparent fences.
                return None
            start, end = token.map
            examples.update(range(start, end))
            details.feed(token.content)
            if details.depth and log_start is None:
                log_start = start
            elif not details.depth and log_start is not None:
                examples.update(range(log_start, end))
                log_start = None

    lines = []
    for index, line in enumerate(body.split("\n")):
        line = line.rstrip()
        if index in examples or (log_start is not None and index >= log_start):
            # A hidden block must not join two fragments of a declaration.
            lines.append("#")
        elif HTML.search(INLINE_CODE.sub("", line)):
            if not skip_html:
                return None
            lines.append("#")
        elif line:
            lines.append(line)
    return lines


def _signed(item, lines, repo, authors):
    return bool(lines) and any(
        lines[-1] == author.get("signature") and signed_by(item, author, repo) for author in authors
    )


def _url(cfg, value, kind):
    try:
        url = canonical(cfg, value, kind)
    except Error:
        raise
    except ValueError as exc:
        raise Error("Invalid GitHub number") from exc
    if value.casefold() != url.casefold():
        raise Error("Expected an exact GitHub URL without a fragment or suffix")
    return url


def _requirements(cfg, source, rows):
    if rows == ["- None"]:
        return {}
    if not rows:
        raise Error("Empty declaration")
    requirements = {}
    for row in rows:
        match = EDGE.fullmatch(row)
        if not match or MARKER.search(match[3]) or re.search(r"\bAfter review\b", match[3], re.I):
            raise Error("Expected one prerequisite, release condition and reason per line")
        url = _url(cfg, match[1], "issues")
        if url == source or url in requirements:
            raise Error("Repeated or self-referencing prerequisite")
        requirements[url] = dict(merge=match[2] == "Wait for merge", reason=match[3])
    return requirements


def prerequisites(cfg, issue, authors):
    """Read the newest full declaration on this issue, independent of page order.

    Only a new comment replaces earlier declarations. Editing an older comment
    cannot bring it back. A missing section is distinct from an explicit empty set.
    """
    source = _url(cfg, issue["html_url"], "issues")
    repo = reference(cfg, source)[0]["name"]
    comment = re.compile(re.escape(source) + r"#issuecomment-([1-9][0-9]{0,19})", re.I)
    # GitHub assigns positive comment IDs. The issue precedes all its comments.
    notes = {0: issue}
    for note in issue["comments_log"]:
        if match := comment.fullmatch(note["html_url"]):
            number = int(match[1])
            if number in notes and note != notes[number]:
                return dict(status="conflict", source=note["html_url"])
            notes[number] = note

    # A later unstructured blocker cannot silently disappear behind an older list.
    ambiguous = None
    for number in sorted(notes, reverse=True):
        item = notes[number]
        lines = _lines(item)
        url = item["html_url"]
        if lines is None:
            body = item.get("body") or ""
            if item is not issue and (INITIAL in body or MARKER.search(body)):
                return dict(status="conflict", source=url)
            continue
        headings = [i for i, line in enumerate(lines) if line.lstrip().startswith(INITIAL)]
        if not headings:
            if any(MARKER.search(line) for line in lines):
                ambiguous = ambiguous or url
            continue
        if ambiguous:
            return dict(status="conflict", source=ambiguous)
        expected = INITIAL if item is issue else UPDATE
        if (
            len(headings) != 1
            or lines[headings[0]] != expected
            or any(MARKER.search(line) for line in lines[: headings[0]])
            or not _signed(item, lines, repo, authors)
        ):
            return dict(status="conflict", source=url)
        try:
            requirements = _requirements(cfg, source, lines[headings[0] + 1 : -1])
        except Error as exc:
            return dict(status="conflict", source=url, reason=str(exc))
        return dict(status="explicit", source=url, digest=digest(item), requirements=requirements)
    return dict(status="legacy", source=source)


def signed_delivery(cfg, source, item, repo, developer):
    """Recognize the same declaration on a PR or a Developer follow-up on an operator PR."""
    lines = _lines(item) or []
    refs = [line for line in lines if line.startswith("Refs ")]
    return (
        len(refs) == 1
        and _url(cfg, refs[0][5:], "issues") == source
        and _signed(item, lines, repo, [developer])
        and lines[-2] == refs[0]
    )


def delivery_references(cfg, source, links, pulls, developer, heads, *, stack_bases=None):
    """Match the current named links to the Developer's delivery_heads receipt.

    Reject the entire set on a mismatch. A recognized stack base never changes
    the final target. Earlier PRs in feedback, questions or the scan are inert.
    """
    source = _url(cfg, source, "issues")
    if not steps.has(developer, "delivery"):
        raise Error("Expected a delivery run")
    names = {name for name in links if re.fullmatch(r"delivery(?:-\d+)?", name)}
    expected = {"delivery", *(f"delivery-{i}" for i in range(2, len(names) + 1))}
    if _url(cfg, links.get("task"), "issues") != source or names != expected:
        raise Error("Inconsistent task or delivery names")
    urls = {_url(cfg, links[name], "pull") for name in names}
    if len(urls) != len(names) or urls != heads.keys():
        raise Error("The published delivery set changed")
    result = {}
    for url in sorted(urls):
        repo = reference(cfg, url)[0]
        pull = pulls.get(url)
        if not pull or _url(cfg, pull.get("html_url"), "pull") != url:
            raise Error("Missing delivery observation")
        head = (pull.get("head") or {}).get("sha")
        destination = pull.get("base") or {}
        base = destination.get("ref")
        if (
            "repo" in destination
            and (destination.get("repo") or {}).get("full_name", "").casefold() != repo["name"].casefold()
        ):
            raise Error("Unknown delivery repository")
        if not SHA.fullmatch(head or "") or head != heads[url]:
            raise Error("The published head changed")
        if not repo.get("branch") or not base or base not in (repo["branch"], (stack_bases or {}).get(url)):
            raise Error("Unknown delivery base")
        if not signed_delivery(cfg, source, pull, repo["name"], developer):
            raise Error("Missing signed task reference")
        result[url] = dict(head=head, base=base, target=repo["branch"])
    return result


def review_revision(note, head):
    """Capture the timestamp of the authenticated review body."""
    return dict(head=head, review=note["html_url"], review_digest=digest(note), review_at=edited(note))


def review_reference(cfg, pull, note, reviewer):
    """Identify a signed review of this head. Its meaning and freshness are separate checks."""
    url = _url(cfg, pull["html_url"], "pull")
    repo = reference(cfg, url)[0]["name"]
    head = (pull.get("head") or {}).get("sha")
    lines = _lines(note)
    link = note.get("html_url") or ""
    if (
        not steps.has(reviewer, "review")
        or not SHA.fullmatch(head or "")
        or not _signed(note, lines, repo, [reviewer])
    ):
        raise Error("Missing signed review")
    if note in pull["reviews"]:
        matches = (
            re.fullmatch(re.escape(url) + r"#pullrequestreview-[0-9]+", link, re.I)
            and note.get("state") in {"APPROVED", "COMMENTED"}
            and note.get("commit_id") == head
        )
    else:
        matches = (
            note in pull["comments_log"]
            and re.fullmatch(re.escape(url) + r"#issuecomment-[0-9]+", link, re.I)
            and len(lines) >= 2
            and lines[-2] == head
            and not any(SHA.fullmatch(line) for line in lines[:-2])
        )
    if not matches:
        raise Error("Expected a review on this PR and head")
    return review_revision(note, head)


def _published_by(note, repo, signature, runs):
    """Honor the publishing turn's App after rotation. A later post needs its own authority."""
    try:
        created = datetime.fromisoformat(note.get("created_at") or "")
    except ValueError:
        return False
    if created.tzinfo is None:
        return False
    posted = created.timestamp()
    return any(
        run["config"]["signature"] == signature
        and signed_by(note, run["config"], repo)
        and int(run["start"]) <= posted
        and (run["finish"] is None or posted <= run["finish"])
        for run in runs
    )


def review_publication(record):
    """Keep the authenticated time with the permalink and digest when copying review evidence."""
    return {key: record[key] for key in ("review", "review_digest", "review_at") if key in record}


def _review_dispositions(cfg, pulls, receipts, review_runs, excluded):
    """Read dispositions from intact receipts for each current delivery revision."""
    dispositions = {}
    for url, receipt in receipts.items():
        head = receipt["head"]
        if (pull := pulls.get(url)) is None or pull["head"]["sha"] != head:
            continue
        pinned = defaultdict(list)
        pinned[receipt["review"]].append((receipt, None))
        for run in review_runs:
            prior = run["metrics"].get("review_evidence", {}).get(url)
            if prior and prior["head"] == head and prior["review"] not in excluded:
                pinned[prior["review"]].append((prior, run["config"]))
        repo = reference(cfg, url, "pull")[0]["name"]
        for note in pull["comments_log"] + pull["reviews"]:
            if (
                not (candidates := pinned.get(note["html_url"]))
                or note.get("state") in {"CHANGES_REQUESTED", "DISMISSED", "PENDING"}
                or actor(note) == cfg["operator"].casefold()
                or note.get("commit_id") not in (None, head)
            ):
                continue
            observed = digest(note)
            # Legacy receipts have no saved timestamp. Creation or submission is
            # the conservative bound. A live edit cannot renew the same bytes.
            original = note.get("submitted_at") or note.get("created_at") or ""
            times = [
                record.get("review_at", original)
                for record, signer in candidates
                if observed == record["review_digest"] and (signer is None or signed_by(note, signer, repo))
            ]
            if not times:
                continue
            authenticated = min(times)
            for line in _lines(note, skip_html=True) or []:
                if match := DISPOSITION_LINE.fullmatch(line):
                    key = (url, match[1].casefold())
                    dispositions[key] = max(dispositions.get(key, ""), authenticated)
    return dispositions


def open_review_findings(cfg, issue, pulls, receipts, publishing_runs, review_runs, excluded):
    """Find explicit blockers for reviewed deliveries whose pinned receipts lack a disposition."""
    heads = {
        (url.casefold(), pull["head"]["sha"].lower()): url for url, pull in pulls.items() if url in receipts
    }
    if not heads:
        return []
    dispositions = _review_dispositions(cfg, pulls, receipts, review_runs, excluded)
    pending = set()
    operator = cfg["operator"].casefold()
    planners = {name for name, worker in cfg.get("workers", {}).items() if worker.get("role") == "Architect"}
    planners.update(job["agent"] for job in cfg.get("schedules", {}).values() if job["assignment"] == "plan")
    for discussion in (issue, *pulls.values()):
        source = discussion["html_url"]
        repo = reference(cfg, source)[0]
        authors = {name: selected_app(cfg, repo, name)["slug"].casefold() + "[bot]" for name in planners}
        conversation = re.compile(re.escape(source) + r"#issuecomment-[1-9][0-9]*", re.I)
        for note in discussion["comments_log"]:
            link = note["html_url"]
            author = actor(note)
            if not conversation.fullmatch(link):
                continue
            lines = _lines(note, skip_html=True)
            if not lines:
                continue
            signature = FINDING_SIGNATURE.fullmatch(lines[-1])
            observed = edited(note)
            for line in lines:
                match = FINDING.fullmatch(line)
                url = heads.get((match[1].casefold(), match[2].lower())) if match else None
                if not url or (observed and dispositions.get((url, link.casefold()), "") > observed):
                    continue
                if author != operator and (
                    not signature
                    or (
                        authors.get(signature[1]) != author
                        and not _published_by(note, repo["name"], lines[-1], publishing_runs)
                    )
                ):
                    break
                pending.add((url, link))
    return sorted(pending)
