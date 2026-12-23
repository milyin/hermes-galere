"""Local Staff conversations. A role on a topic always means that project's profile.

Only the operator can browse without an invitation. Membership grants access to
the whole thread, including earlier posts. It grants no additional card rights.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from . import logs
from .safe_text import public
from .store import Error, encode

OPERATOR = "Operator"
SYSTEM = "Galère"
PROJECT = ("GitHubManager", "ProjectManager")
SHARED = ("Technician", "RepairService")
READS = {"forum.list", "forum.read", "forum.members"}
WRITES = {"forum.create", "forum.reply", "forum.close", "forum.seen", "forum.join"}
# Match only local handles at a word boundary. External logins, URLs, etc.
# never add arbitrary recipients or become part of a prompt.
HANDLE = re.compile(
    r"(?<![\w@/])@(Operator|Technician|RepairService|GitHubManager|ProjectManager)(?![\w-])", re.I
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS forum_topics(
    id TEXT PRIMARY KEY, project TEXT NOT NULL, title TEXT NOT NULL,
    card TEXT, run TEXT, repair TEXT, url TEXT, origin TEXT,
    created REAL NOT NULL, closed REAL, latest INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS forum_origin ON forum_topics(origin) WHERE closed IS NULL;
CREATE INDEX IF NOT EXISTS forum_latest ON forum_topics(latest DESC);
CREATE INDEX IF NOT EXISTS forum_card ON forum_topics(card);
CREATE TABLE IF NOT EXISTS forum_posts(
    seq INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT NOT NULL REFERENCES forum_topics,
    author TEXT NOT NULL, at REAL NOT NULL, body TEXT NOT NULL, mentions TEXT NOT NULL,
    closing INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS forum_thread ON forum_posts(topic,seq);
CREATE TABLE IF NOT EXISTS forum_members(
    topic TEXT NOT NULL REFERENCES forum_topics, member TEXT NOT NULL,
    seen INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(topic,member)
);
CREATE TABLE IF NOT EXISTS forum_reads(
    post INTEGER NOT NULL REFERENCES forum_posts, member TEXT NOT NULL, at REAL NOT NULL,
    PRIMARY KEY(post,member)
);
CREATE TABLE IF NOT EXISTS forum_deliveries(
    post INTEGER NOT NULL REFERENCES forum_posts, member TEXT NOT NULL, run TEXT REFERENCES runs,
    PRIMARY KEY(post,member)
);
CREATE INDEX IF NOT EXISTS forum_pending ON forum_deliveries(post,member) WHERE run IS NULL;
CREATE INDEX IF NOT EXISTS forum_turn ON forum_deliveries(run);
"""


def _text(value, label, limit):
    if not isinstance(value, str) or not (1 <= len(value.strip()) <= limit) or "\0" in value:
        raise Error(f"Supply {label} of 1 to {limit:,} characters.")
    return public(value.strip())


def _url(value):
    if not value:
        return None
    text = _text(value, "a link", 2048)
    try:
        parts = urlsplit(text)
        if parts.scheme in {"http", "https"} and parts.hostname and parts.username is None:
            return text
    except ValueError:
        pass
    raise Error("Supply an HTTP or HTTPS link without credentials.")


def _clean(value):
    """Automatic reports must not interrupt card processing over an unsafe string."""
    try:
        return public(logs.redact(value))
    except Error:
        return "Details omitted. Check the linked record for sensitive information."


def _handles(actor, project, data, body):
    extra = data.get("mentions", [])
    if not isinstance(extra, list) or not all(isinstance(item, str) for item in extra):
        raise Error("Supply mentions as an array of names from forum.members.")
    names = {m.casefold(): m for m in (OPERATOR, *SHARED, *PROJECT)}
    targets = []
    for value in [*extra, *HANDLE.findall(body)]:
        role = names.get(value.strip().removeprefix("@").casefold())
        if not role:
            raise Error("Choose a Forum member from forum.members.")
        if role in PROJECT and not project:
            raise Error("Select a project to address its GitHub Manager or Project Manager.")
        if role != actor and role not in targets:
            targets.append(role)
    return targets


def _join(tx, topic, member):
    tx.execute("INSERT OR IGNORE INTO forum_members(topic,member) VALUES(?,?)", topic, member)


def _post(tx, topic, author, body, mentions=(), *, closing=False, at=None):
    stamp = tx.at if at is None else at
    seq = tx.execute(
        "INSERT INTO forum_posts(topic,author,at,body,mentions,closing) VALUES(?,?,?,?,?,?)",
        topic,
        author,
        stamp,
        body,
        encode(mentions),
        closing,
    ).lastrowid
    tx.execute("UPDATE forum_topics SET latest=?,closed=? WHERE id=?", seq, stamp if closing else None, topic)
    # A reply may satisfy other pending mentions the author has actually
    # read. Preserve any that arrived while they were composing the answer.
    tx.execute(
        """DELETE FROM forum_deliveries WHERE run IS NULL
           AND post IN (SELECT seq FROM forum_posts WHERE topic=?)
           AND (? OR (member=? AND post<=(SELECT seen FROM forum_members WHERE topic=? AND member=?)))""",
        topic,
        closing,
        author,
        topic,
        author,
    )
    if author != SYSTEM:
        _join(tx, topic, author)
        tx.execute("UPDATE forum_members SET seen=? WHERE topic=? AND member=?", seq, topic, author)
    for member in mentions:
        _join(tx, topic, member)
        if member != OPERATOR and not closing:
            tx.execute("INSERT INTO forum_deliveries(post,member) VALUES(?,?)", seq, member)
    return seq


def _open(
    tx,
    author,
    title,
    body,
    mentions,
    *,
    project="",
    card=None,
    run=None,
    repair=None,
    url=None,
    origin=None,
    at=None,
):
    topic = tx.ident()
    tx.execute(
        """INSERT INTO forum_topics(id,project,title,card,run,repair,url,origin,created)
           VALUES(?,?,?,?,?,?,?,?,?)""",
        topic,
        project,
        title,
        card,
        run,
        repair,
        url,
        origin,
        tx.at if at is None else at,
    )
    _post(tx, topic, author, body, mentions, at=at)
    return topic


def automatic(tx, origin, title, body, target, *, author=SYSTEM, include=(), url=None, **links):
    """Signal a distinct, unresolved condition once. Never parse outside text for mentions."""
    old = tx.one("SELECT id FROM forum_topics WHERE origin=? AND closed IS NULL", origin)
    if old:
        return old["id"]
    try:
        url = _url(url)
    except Error:
        url = None
    topic = _open(
        tx, author, _clean(title)[:180], _clean(body)[:8000], [target], origin=origin, url=url, **links
    )
    for member in include:
        _join(tx, topic, member)
    return topic


def resolved(tx, origin, note):
    row = tx.one("SELECT id FROM forum_topics WHERE origin=? AND closed IS NULL", origin)
    if row:
        _post(tx, row["id"], SYSTEM, note, closing=True)


def retire(tx, project):
    for row in tx.all("SELECT id FROM forum_topics WHERE project=? AND closed IS NULL", project):
        _post(tx, row["id"], SYSTEM, "The project was removed.", closing=True)


def migrate(tx, version):
    """Move the last state retained by each legacy channel, under the schema lock."""
    for stmt in SCHEMA.split(";"):
        if stmt.strip():
            tx.execute(stmt)
    if version >= 4:
        return
    for row in tx.all("SELECT * FROM notices WHERE kind IN ('question','repair') ORDER BY created,id"):
        key, card, project = row["id"], row["card"], row["project"]
        member = "GitHubManager" if row["kind"] == "question" and project else "RepairService"
        proposal = key.removeprefix("proposal-") if key.startswith("proposal-") else None
        # The old Manager and Worker shared a notice key. Only the
        # question supplied by a blocked Worker follows its block lifecycle.
        if (
            card
            and key == "question-" + card
            and row["url"]
            and tx.one(
                """SELECT 1 FROM cards WHERE id=? AND phase='blocked'
               AND json_extract(links,'$.question')=?""",
                card,
                row["url"],
            )
        ):
            key = "worker-question-" + card
        topic = automatic(
            tx,
            key,
            row["title"],
            row["title"],
            OPERATOR,
            include=[member],
            card=card,
            project=project,
            repair=proposal,
            url=row["url"],
            at=row["created"],
        )
        if row["resolved"] is not None:
            _post(
                tx,
                topic,
                SYSTEM,
                "Marked as handled before the Forum upgrade.",
                closing=True,
                at=row["resolved"],
            )
            tx.execute(
                "UPDATE forum_members SET seen=(SELECT latest FROM forum_topics WHERE id=?) WHERE topic=?",
                topic,
                topic,
            )
    tx.execute("DELETE FROM notices WHERE kind IN ('question','repair')")
    for key, target in (("triage-technician", "Technician"), ("triage-repair", "RepairService")):
        case = tx.option(key)
        if case:
            run = tx.one("SELECT id,project,card FROM runs WHERE id=?", case.get("run")) or {}
            reason = case.get("reason") or "Pending incident before the Forum upgrade."
            automatic(
                tx,
                key,
                reason,
                reason,
                target,
                at=case.get("at"),
                project=run.get("project", ""),
                run=run.get("id"),
                card=run.get("card"),
            )
        tx.execute("DELETE FROM options WHERE name=?", key)


def _access(tx, ident, actor, scope):
    if isinstance(ident, str):
        row = tx.one(
            """SELECT t.*,m.seen FROM forum_topics t
               LEFT JOIN forum_members m ON m.topic=t.id AND m.member=?
               WHERE t.id=? AND (?='' OR t.project=?) AND (? OR m.member IS NOT NULL)""",
            actor,
            ident,
            scope,
            scope,
            actor == OPERATOR,
        )
        if row:
            return row
    # Deliberately identical for a missing ID, another project and an uninvited profile.
    raise Error("Forum topic not found.")


def _members(tx, project):
    if project:
        tx.project(project)
    managed = {
        r["role"] for r in tx.all("SELECT role FROM profiles WHERE managed=1 AND project IN ('',?)", project)
    }
    people = [OPERATOR, *SHARED, *(PROJECT if project else ())]
    return [{"name": name, "ready": name == OPERATOR or name in managed} for name in people]


def _validate(data):
    # Both the WebApp and galere_staff accept JSON. Refuse ambiguous values
    # before they can select a project, filter another member's posts or bind SQL.
    for field in ("project", "invite_project", "card", "repair", "run", "topic", "query", "url"):
        if field in data and not isinstance(data[field], str):
            raise Error(f"Supply {field} as text.")
    for field in ("mine", "unread"):
        if field in data and type(data[field]) is not bool:
            raise Error(f"Use true or false for {field}.")


def _limit(data, default):
    limit = data.get("limit", default)
    before = data.get("before")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise Error("Choose between 1 and 100 entries per page.")
    if before is not None and (type(before) is not int or not 0 < before <= 2**63 - 1):
        raise Error("Supply the before cursor returned by the previous page.")
    return limit, before


def listing(tx, data, actor=OPERATOR, scope="", *, attention=False):
    limit, before = _limit(data, 40)
    clauses, params = [], [actor]
    status = data.get("status", "open")
    if status not in ("open", "closed", "all"):
        raise Error("Choose open, closed or all topics.")
    if attention:
        clauses.append("(t.closed IS NULL OR t.latest>m.seen)")
    elif status != "all":
        clauses.append("t.closed IS " + ("NULL" if status == "open" else "NOT NULL"))
    if actor != OPERATOR or data.get("mine"):
        clauses.append("m.member IS NOT NULL")
    if data.get("unread"):
        clauses.append("m.seen<t.latest")
    if scope or "project" in data:
        clauses.append("t.project=?")
        params.append(scope or data["project"])
    for key in ("card", "repair", "run"):
        if key in data:
            clauses.append("t." + key + "=?")
            params.append(data[key])
    if before:
        clauses.append("t.latest<?")
        params.append(before)
    query = data.get("query", "")
    if query:
        query = _text(query, "a search term", 200).lower()
        clauses.append("""(instr(lower(t.title),?) OR EXISTS (
                        SELECT 1 FROM forum_posts s WHERE s.topic=t.id AND instr(lower(s.body),?)))""")
        params.extend([query, query])
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = tx.all(
        """SELECT t.id,t.title,t.project,t.card,t.run,t.repair,t.created,t.closed,t.latest,
                  p.author,p.at,m.member IS NOT NULL AS mine,coalesce(m.seen<t.latest,0) AS unread,
                  EXISTS(SELECT 1 FROM cards c WHERE c.id=t.card AND c.deleted IS NULL) AS has_card,
                  (SELECT count(*) FROM forum_posts s WHERE s.topic=t.id) AS posts,
                  (SELECT group_concat(member) FROM forum_members a WHERE a.topic=t.id) AS participants
           FROM forum_topics t JOIN forum_posts p ON p.seq=t.latest
           LEFT JOIN forum_members m ON t.id=m.topic AND m.member=?"""
        + where
        + " ORDER BY t.latest DESC LIMIT ?",
        *params,
        limit + 1,
    )
    for row in rows:
        row["participants"] = (row["participants"] or "").split(",")
    return {"rows": rows[:limit], "before": rows[limit - 1]["latest"] if len(rows) > limit else None}


def summary(tx):
    counts = tx.one(
        """SELECT count(CASE WHEN t.closed IS NULL THEN 1 END) AS open,
                  count(CASE WHEN t.latest>m.seen THEN 1 END) AS unread,
                  count(CASE WHEN t.latest>m.seen AND t.closed IS NOT NULL THEN 1 END) AS closed_unread
           FROM forum_topics t JOIN forum_members m ON t.id=m.topic
           WHERE m.member=?""",
        OPERATOR,
    )
    return {**counts, **listing(tx, {"mine": True, "limit": 5}, attention=True)}


def _receipts(tx, posts, member):
    # The topic cursor also advances on replies. Only a Staff fetch proves
    # which posts were returned, including pages of earlier messages.
    page = (posts[0]["topic"], posts[0]["seq"], posts[-1]["seq"])
    if member != OPERATOR:
        tx.execute(
            """INSERT INTO forum_reads(post,member,at)
               SELECT seq,?,? FROM forum_posts WHERE topic=? AND seq BETWEEN ? AND ?
               ON CONFLICT(post,member) DO NOTHING""",
            member,
            tx.at,
            *page,
        )
    by_post = {post["seq"]: [] for post in posts}
    for receipt in tx.all(
        """SELECT r.post,r.member,r.at FROM forum_posts p JOIN forum_reads r ON r.post=p.seq
           WHERE p.topic=? AND p.seq BETWEEN ? AND ? ORDER BY r.at,r.member""",
        *page,
    ):
        by_post[receipt.pop("post")].append(receipt)
    for post in posts:
        post["reads"] = by_post[post["seq"]]


def read(tx, action, data, profile=None):
    _validate(data)
    actor, scope = (profile["role"], profile["project"]) if profile else (OPERATOR, "")
    if action == "forum.members":
        return {
            "you": actor,
            "members": _members(tx, scope or data.get("project", "")),
            "projects": tx.all(
                """SELECT id,json_extract(config,'$.name') AS name FROM projects
                                    WHERE removed IS NULL AND (?='' OR id=?) ORDER BY name,id""",
                scope,
                scope,
            ),
        }
    if action == "forum.list":
        return listing(tx, data, actor, scope)
    if action != "forum.read":
        raise Error("Unknown Forum view.")
    row = _access(tx, data.get("topic"), actor, scope)
    limit, before = _limit(data, 30)
    posts = tx.all(
        """SELECT * FROM forum_posts WHERE topic=? AND (? IS NULL OR seq<?)
           ORDER BY seq DESC LIMIT ?""",
        row["id"],
        before,
        before,
        limit + 1,
    )
    more = posts[limit - 1]["seq"] if len(posts) > limit else None
    posts = posts[:limit][::-1]
    if posts:
        _receipts(tx, posts, actor)
        deliveries = tx.all(
            """SELECT d.post,d.member,d.run,coalesce(r.state,'queued') AS state
               FROM forum_deliveries d JOIN forum_posts p ON p.seq=d.post LEFT JOIN runs r ON r.id=d.run
               WHERE p.topic=? AND p.seq BETWEEN ? AND ? ORDER BY d.post,d.member""",
            row["id"],
            posts[0]["seq"],
            posts[-1]["seq"],
        )
        for post in posts:
            post["deliveries"] = [d for d in deliveries if d["post"] == post["seq"]]
        if profile and before is None:
            _seen(tx, row, actor, row["latest"])
    row.pop("origin")
    row["participants"] = [
        a["member"]
        for a in tx.all("SELECT member FROM forum_members WHERE topic=? ORDER BY member", row["id"])
    ]
    row["posts"], row["before"] = posts, more
    if row["card"]:
        row["linked_card"] = tx.one("SELECT id,title FROM cards WHERE id=? AND deleted IS NULL", row["card"])
    return row


def _seen(tx, row, actor, through):
    if (
        type(through) is not int
        or not (0 < through <= row["latest"])
        or not tx.one("SELECT 1 FROM forum_posts WHERE topic=? AND seq=?", row["id"], through)
    ):
        raise Error("Choose a message from this topic.")
    tx.execute(
        "UPDATE forum_members SET seen=max(seen,?) WHERE topic=? AND member=?", through, row["id"], actor
    )
    return True


def _title(value, body):
    if not isinstance(value, str) or value.strip():
        return _text(value, "a topic title", 180)
    # Derive a stable subject before the duplicate check, without a model call
    # inside the write transaction. Skip addressing at the start of the post.
    text = body
    while match := HANDLE.match(text):
        text = text[match.end() :].lstrip(",:;!.").lstrip()
    line = " ".join((text or body).splitlines()[0].split())
    return public(line if len(line) <= 100 else line[:99].rstrip() + "…")


def _create(tx, data, actor, scope):
    project = scope or data.get("project", "")
    body = _text(data.get("body"), "a message", 8000)
    title = _title(data.get("title", ""), body)
    if project:
        tx.project(project)
    card, run, repair = (data.get(key) or None for key in ("card", "run", "repair"))
    if card:
        tx.card(card, project)
    if run:
        ref = tx.run(run)
        if ref["project"] != project or (card and ref["card"] != card):
            raise Error("Choose a run for this project and card.")
    if repair and not tx.one("SELECT 1 FROM repairs WHERE id=? AND project=?", repair, project):
        raise Error("Choose a repair for this project.")
    mentions = _handles(actor, project, data, body)
    if not mentions:
        raise Error("Address at least one other participant with @ or select a recipient.")
    url = _url(data.get("url"))
    # Scheduled passes can discover the same unanswered question repeatedly.
    # An identical request is idempotent. Distinct messages are never overwritten.
    existing = tx.one(
        """SELECT t.id FROM forum_topics t JOIN forum_posts p ON p.seq=(
               SELECT min(seq) FROM forum_posts WHERE topic=t.id)
           WHERE t.closed IS NULL AND t.project=? AND t.title=? AND t.card IS ? AND t.run IS ?
           AND t.repair IS ? AND t.url IS ? AND p.author=? AND p.body=? AND p.mentions=?""",
        project,
        title,
        card,
        run,
        repair,
        url,
        actor,
        body,
        encode(mentions),
    )
    if existing:
        return existing["id"]
    return _open(
        tx, actor, title, body, mentions, project=project, card=card, run=run, repair=repair, url=url
    )


def write(tx, action, data, profile=None):
    _validate(data)
    actor, scope = (profile["role"], profile["project"]) if profile else (OPERATOR, "")
    if action == "forum.create":
        return _create(tx, data, actor, scope)
    row = _access(tx, data.get("topic"), actor, scope)
    topic = row["id"]
    if action == "forum.join" and actor == OPERATOR and row["closed"] is None:
        _join(tx, topic, actor)
        return topic
    if row["seen"] is None:
        raise Error("Join the topic to participate.")
    if action == "forum.seen":
        return _seen(tx, row, actor, data.get("through"))
    if row["closed"] is not None:
        raise Error("This topic is closed. Start a new topic to continue.")
    if action == "forum.close":
        expected = row["seen"] if profile and row["seen"] else row["latest"]
        through = data.get("through", expected)
        if type(through) is not int or through != row["latest"]:
            raise Error("A new reply arrived. Read it before closing this topic.")
        note = _text(data["body"], "a closing note", 8000) if data.get("body", "") != "" else ""
        _post(tx, topic, actor, note, closing=True)
    elif action == "forum.reply":
        body = _text(data.get("body"), "a message", 8000)
        invite = data.get("invite_project")
        mentions = _handles(actor, row["project"] or invite, data, body)
        if invite:
            if row["project"] or not any(name in PROJECT for name in mentions):
                raise Error("Choose a project only when first inviting a manager to an installation topic.")
            tx.project(invite)
            tx.execute("UPDATE forum_topics SET project=? WHERE id=?", invite, topic)
        _post(tx, topic, actor, body, mentions)
    else:
        raise Error("Unknown Forum action.")
    return topic


def incident(tx, run, title, *, repair=False, scheduled=False):
    """Report one machine condition. Preserve simultaneous, unrelated incidents."""
    row = run or {}
    target = "RepairService" if repair else "Technician"
    reason = _clean(title)
    # A failed job can repeat every few minutes. Keep the first run as
    # evidence, but still identify live problems (e.g. timeouts) by run.
    source = [row["worker"], row["job"]] if scheduled else row.get("id")
    key = encode(["health", target, row.get("project"), row.get("card"), source, reason])
    if tx.one("SELECT 1 FROM forum_topics WHERE origin=? AND closed IS NULL", key):
        return
    # Earlier releases keyed even scheduled failures by run ID. Match only
    # automatic reports, never a participant's message with the same title.
    # Start with open topics so this never scans the project's run history.
    if scheduled and tx.one(
        """SELECT 1 FROM forum_topics t CROSS JOIN runs r ON r.id=t.run
           WHERE t.closed IS NULL AND t.origin IS NOT NULL
             AND r.project=? AND r.card IS ? AND r.worker=? AND r.job IS ?
             AND t.origin=json_array('health',?,r.project,r.card,r.id,?)""",
        row["project"],
        row["card"],
        row["worker"],
        row["job"],
        target,
        reason,
    ):
        return
    automatic(
        tx,
        key,
        reason,
        reason,
        target,
        project=row.get("project", ""),
        run=row.get("id"),
        card=row.get("card"),
    )
    tx.event("health.escalated", row.get("project", ""), run=row.get("id"), target=target, reason=reason)


def pending(tx, topic=None):
    """Resolve the actual profile, including project scope, before claiming messages."""
    return tx.all(
        """SELECT p.topic,d.member,f.project,min(p.seq) AS first,max(p.seq) AS last
           FROM forum_deliveries d JOIN forum_posts p ON p.seq=d.post JOIN forum_topics t ON t.id=p.topic
           JOIN profiles f ON f.role=d.member AND f.managed=1
             AND f.project=CASE WHEN d.member IN ('Technician','RepairService') THEN '' ELSE t.project END
           WHERE d.run IS NULL AND t.closed IS NULL AND (? IS NULL OR t.id=?)
             AND (f.project='' OR EXISTS (SELECT 1 FROM projects s WHERE s.id=f.project AND s.paused=0
                  AND s.removed IS NULL AND json_extract(s.config,'$.version')=3))
             AND NOT EXISTS (SELECT 1 FROM runs r WHERE r.worker=f.role AND r.project=f.project AND r.handled=0)
           GROUP BY p.topic,d.member,f.project ORDER BY first""",
        topic,
        topic,
    )


def can_start(tx, case):
    # A discussion among agents must not turn into an endless chain of paid turns.
    topic = case["topic"]
    count = tx.one(
        """SELECT count(DISTINCT d.run) AS n FROM forum_deliveries d JOIN forum_posts p ON p.seq=d.post
           WHERE p.topic=? AND p.seq>=coalesce((
               SELECT max(seq) FROM forum_posts WHERE topic=? AND author=?),0)""",
        topic,
        topic,
        OPERATOR,
    )["n"]
    if count < 8:
        return True
    tx.execute(
        """DELETE FROM forum_deliveries WHERE run IS NULL
                  AND post IN (SELECT seq FROM forum_posts WHERE topic=?)""",
        topic,
    )
    _post(
        tx,
        topic,
        SYSTEM,
        "Eight Staff turns have run without a new operator message. Automatic replies have paused. "
        "Mention the person who should continue, or close the topic.",
        [OPERATOR],
    )
    return False


def claim(tx, case, run):
    tx.execute(
        """UPDATE forum_deliveries SET run=? WHERE member=? AND run IS NULL
           AND post IN (SELECT seq FROM forum_posts WHERE topic=? AND seq<=?)""",
        run["id"],
        case["member"],
        case["topic"],
        case["last"],
    )


def finish_turn(tx, run, error):
    """Hermes' final response is a log, not a Forum post. Detect a missed handoff."""
    case = run["context"]["forum"]
    topic, role = case["topic"], run["worker"]
    if not tx.one("SELECT 1 FROM forum_topics WHERE id=? AND closed IS NULL", topic):
        return error
    if not error and not tx.one(
        "SELECT 1 FROM forum_posts WHERE topic=? AND author=? AND seq>?", topic, role, case["last"]
    ):
        error = "Staff turn ended without a Forum reply or closure."
    if error:
        next_member = {"Technician": "RepairService", "RepairService": OPERATOR}.get(role, "Technician")
        _post(
            tx,
            topic,
            SYSTEM,
            f"{role} could not finish this request. Check the linked run log.",
            [next_member],
        )
    return error
