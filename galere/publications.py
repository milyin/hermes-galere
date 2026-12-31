"""Read explicit GitHub facts from complete observations. No I/O or workflow decisions.

Callers supply the authorized run configs for this project and generation, never
identities inferred from the text. Keep the original discussions for judgment.
"""

import re

from markdown_it import MarkdownIt

from . import steps
from .github import actor, canonical, digest, reference, signed_by
from .store import Error

INITIAL = "## Prerequisites"
UPDATE = "## Prerequisites update"
EDGE = re.compile(r"- Blocked by (\S+) — (After review|Wait for merge) — (\S.*)")
MARKER = re.compile(r"\b(?:Blocked by|Wait for merge)\b", re.I)
HTML = re.compile(r"<!--|<(?:pre|code|blockquote|script|style|textarea)\b", re.I)
INLINE_CODE = re.compile(r"<code>[^<>]*</code>", re.I)
MARKDOWN = MarkdownIt("commonmark")
BLOCKS = MarkdownIt("commonmark").disable("inline")
SHA = re.compile("[0-9a-f]{40}")

_HOLD_TITLE = re.compile(r"^\[hold\](?:\s|$)", re.I)
_STOP_TITLE = re.compile(r"(?:please )?(?:hold|stop|pause) all work[.!]?", re.I)
_WORK_STOP = re.compile(
    r"^[ \t]*(?:please[ \t]+)?(?:\[hold\](?:\s|$)|hold[ \t]+until\b|"
    r"(?:(?:hold|stop|pause)[ \t]+|(?:do not|don['’]t)[ \t]+(?:start|continue|resume|dispatch)[ \t]+)"
    r"(?:(?:all|the|this|any|further|new|dependent)[ \t]+)*(?:work|tasks?|cards?|workers?|development|dependents?)"
    r"(?=[ \t]*(?:$|[.!?])|[ \t]+(?:until|now|for now|yet)\b))",
    re.I | re.M,
)

_INLINE_TAG = re.compile(r"<(/?)([a-z][a-z0-9-]*)\b", re.I)
_INLINE_FORMAT = re.compile(r"</?(?:b|del|em|i|kbd|mark|s|small|span|strong|sub|sup)\s*>", re.I)
_INLINE_BREAK = re.compile(r"<br\s*/?>", re.I)
_VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


def _lines(item):
    """Keep exact source text for signatures and links, using CommonMark for block boundaries."""
    body = (item.get("body") or "").replace("\r\n", "\n").replace("\r", "\n")
    examples = set()
    for token in BLOCKS.parse(body):
        if token.level >= BLOCKS.options["maxNesting"] - 1:
            # Beyond the parser's nesting limit we cannot establish visibility.
            return None
        if token.type in {"blockquote_open", "fence", "code_block"}:
            examples.update(range(*token.map))
        elif token.type == "html_block" and token.map[0] not in examples:
            # Raw HTML has its own visibility rules, even for apparent fences.
            return None

    lines = []
    for index, line in enumerate(body.split("\n")):
        line = line.rstrip()
        if index in examples:
            # A hidden block must not join two fragments of a declaration.
            lines.append("#")
        elif HTML.search(INLINE_CODE.sub("", line)):
            return None
        elif line:
            lines.append(line)
    return lines


def _inline_text(children, *, link_destinations):
    parts = []
    hidden_tag, depth = "", 0
    in_link = False
    for child in children:
        if in_link:
            if child.type == "link_close":
                in_link = False
            continue
        if child.type == "html_inline":
            content = child.content
            tag = _INLINE_TAG.match(content)
            if depth:
                if tag and tag[2].casefold() == hidden_tag:
                    depth += -1 if tag[1] else 1
            elif _INLINE_BREAK.fullmatch(content):
                parts.append("\n")
            elif not (content.startswith("<!--") or _INLINE_FORMAT.fullmatch(content)):
                # Opaque tags must not hide surrounding prose or expose their own contents.
                parts.append("\ufffc")
                if tag and not tag[1] and tag[2].casefold() not in _VOID_TAGS:
                    hidden_tag, depth = tag[2].casefold(), 1
        elif not depth:
            if link_destinations and child.type == "link_open":
                # A declaration names the linked publication even if its label looks like a URL.
                parts.append(child.attrGet("href") or "\ufffc")
                in_link = True
            elif child.type == "text":
                parts.append(child.content)
            elif child.type in {"softbreak", "hardbreak"}:
                parts.append("\n")
            elif child.type in {"code_inline", "image"}:
                parts.append("\ufffc")
    return "".join(parts)


def visible_text_blocks(body, *, link_destinations=False):
    """Read ordinary Markdown text without interpreting quoted or opaque content."""
    quoted = 0
    for block in MARKDOWN.parse(body):
        if block.type == "blockquote_open":
            quoted += 1
        elif block.type == "blockquote_close":
            quoted -= 1
        elif not quoted and block.type == "inline":
            yield _inline_text(block.children, link_destinations=link_destinations)


def operator_stop(record, operator):
    """Locate a direct work stop in the current GitHub discussion."""
    title = (record.get("title") or "").strip()
    # GitHub reports the opener, not who last edited the title. An explicit
    # marker can defer this source without authorizing any other action.
    if _HOLD_TITLE.match(title) or (actor(record) == operator and _STOP_TITLE.fullmatch(title)):
        return record["html_url"]
    for item in [record, *record.get("comments_log", ()), *record.get("reviews", ())]:
        if actor(item) == operator and item.get("state") != "PENDING":
            if any(_WORK_STOP.search(block) for block in visible_text_blocks(item.get("body") or "")):
                return item["html_url"]
    return None


def visible_reference(item, url):
    """Accept legacy plain and Markdown task links outside quotations and code examples."""
    body = item.get("body") or ""
    if not isinstance(body, str):
        return False
    plain = re.compile(r"(?:^|[\s(\[])" + re.escape(url) + r"/?(?=$|\s|[.,:;!?)\]]+(?:\s|$))", re.I)
    quoted = 0
    for token in MARKDOWN.parse(body):
        if token.level >= MARKDOWN.options["maxNesting"] - 1:
            return False
        if token.type == "blockquote_open":
            quoted += 1
        elif token.type == "blockquote_close":
            quoted -= 1
        if quoted:
            continue
        if token.type == "html_block":
            # A raw container left open could hide later paragraphs.
            raw = token.content.lstrip()
            if raw.startswith("<!--") or not HTML.search(raw):
                continue
            if re.fullmatch(r"<(pre|code)\b[^>]*>.*</\1>\s*", raw, re.I | re.S):
                continue
            return False
        if not token.children:
            continue
        if any(t.type == "html_inline" for t in token.children):
            visible = re.sub(r"<!--.*?-->", "", token.content, flags=re.S)
            if HTML.search(INLINE_CODE.sub("", visible)):
                return False
            continue
        in_link = False
        for child in token.children:
            if child.type == "link_open":
                if child.attrGet("href").removesuffix("/").casefold() == url.casefold():
                    return True
                in_link = True
            elif child.type == "link_close":
                in_link = False
            elif child.type == "text" and not in_link and plain.search(child.content):
                return True
    return False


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


def prerequisites(cfg, issue, authors, *, updates=None, verified=None):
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
        eligible = authors if item is issue or updates is None else updates
        # A new generation can reuse proof of this exact declaration, never
        # the previous run's authority to sign edits or later comments.
        receipt = dict(source=url, author=actor(item), digest=digest(item))
        if (
            len(headings) != 1
            or lines[headings[0]] != expected
            or any(MARKER.search(line) for line in lines[: headings[0]])
            or (receipt != verified and not _signed(item, lines, repo, eligible))
        ):
            return dict(status="conflict", source=url)
        try:
            requirements = _requirements(cfg, source, lines[headings[0] + 1 : -1])
        except Error as exc:
            return dict(status="conflict", source=url, reason=str(exc))
        return dict(
            status="explicit",
            source=url,
            digest=receipt["digest"],
            receipt=receipt,
            requirements=requirements,
        )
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
            and note.get("state") not in {"CHANGES_REQUESTED", "DISMISSED", "PENDING"}
            and (not note.get("commit_id") or note["commit_id"] == head)
            and re.fullmatch(re.escape(url) + r"#issuecomment-[0-9]+", link, re.I)
            and len(lines) >= 2
            and lines[-2] == head
            and not any(SHA.fullmatch(line) for line in lines[:-2])
        )
    if not matches:
        raise Error("Expected a review on this PR and head")
    return dict(head=head, review=link, review_digest=digest(note))
