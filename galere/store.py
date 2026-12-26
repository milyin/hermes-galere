"""SQLite is the point of serialization across profiles and the per-run processes.

Keep transactions short. Network calls, Git and harness processes all run outside
write transactions. Each operation opens its own connection.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from .resources import project_fields

_LOCK_TIMEOUT = 15

# Link events to a short-lived diagnostic record without storing log content
# in permanent history. Nested operations restore the enclosing log on exit.
event_log = ContextVar("galere_event_log", default=None)

# Also the exact response of older HTTP mounts when the current gateway
# has upgraded this profile. Keep it recognizable by the activation probe.
NEWER_DATABASE = "This data needs a newer Galère. Restore the matching plugin version."


class Error(ValueError):
    """User-facing refusal. No mutation was committed."""


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


# The prefix is internal to the DB. Clients receive ordinary JSON objects.
_STRUCTURED = {
    "config",
    "snapshot",
    "selection",
    "links",
    "context",
    "details",
    "metrics",
    "mentions",
    "acceptance",
    "payload",
    "history",
    "settings",
}


def _row(cursor, values):
    row = {
        col[0]: (json.loads(value) if col[0] in _STRUCTURED and value is not None else value)
        for col, value in zip(cursor.description, values)
    }
    # Read older projects and already-reserved turns without rewriting stored history.
    if isinstance(row.get("config"), dict) and "repositories" in row["config"]:
        row["config"] = project_fields(row["config"])
    context = row.get("context")
    if isinstance(context, dict) and isinstance(context.get("project"), dict):
        context["project"] = project_fields(context["project"])
    return row


SCHEMA = """
CREATE TABLE IF NOT EXISTS options (name TEXT PRIMARY KEY, settings TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY, config TEXT NOT NULL, revision TEXT NOT NULL,
    paused INTEGER NOT NULL, created REAL NOT NULL, sync_message TEXT DEFAULT '',
    last_sync REAL, removed REAL
);
CREATE TABLE IF NOT EXISTS profiles (
    name TEXT PRIMARY KEY, role TEXT NOT NULL, project TEXT NOT NULL,
    managed INTEGER NOT NULL DEFAULT 0, UNIQUE(role, project)
);
CREATE TABLE IF NOT EXISTS cards (
    id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES projects,
    name TEXT COLLATE NOCASE NOT NULL, title TEXT NOT NULL, source TEXT, links TEXT NOT NULL,
    priority INTEGER NOT NULL, pipeline TEXT NOT NULL, snapshot TEXT, selection TEXT,
    step INTEGER DEFAULT 0, generation INTEGER NOT NULL DEFAULT 1,
    phase TEXT NOT NULL, hold TEXT NOT NULL DEFAULT '', reason TEXT DEFAULT '',
    acceptance TEXT, failures INTEGER NOT NULL DEFAULT 0, purpose TEXT NOT NULL DEFAULT 'task',
    created REAL NOT NULL, changed REAL NOT NULL, deleted REAL,
    UNIQUE(project, source)
);
CREATE INDEX IF NOT EXISTS card_list ON cards(project,deleted,phase);
CREATE TABLE IF NOT EXISTS dependencies (
    card TEXT NOT NULL REFERENCES cards ON DELETE CASCADE,
    prerequisite TEXT NOT NULL REFERENCES cards, PRIMARY KEY(card,prerequisite)
);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY, project TEXT NOT NULL,
    card TEXT, generation INTEGER, worker TEXT NOT NULL, harness TEXT NOT NULL,
    thread TEXT, created REAL NOT NULL,
    UNIQUE(card,generation,worker,harness)
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, request TEXT NOT NULL UNIQUE, project TEXT NOT NULL,
    card TEXT, generation INTEGER, job TEXT, due REAL,
    worker TEXT NOT NULL, kind TEXT NOT NULL, purpose TEXT NOT NULL, session TEXT,
    turn TEXT, state TEXT NOT NULL, config TEXT NOT NULL, context TEXT NOT NULL,
    start REAL NOT NULL, finish REAL, heartbeat REAL, owner INTEGER, started_pid REAL, owner_key TEXT,
    result TEXT, message TEXT DEFAULT '', metrics TEXT DEFAULT '{}',
    cancel TEXT DEFAULT '', handled INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS single_owner ON runs(card) WHERE handled = 0 AND card IS NOT NULL;
CREATE INDEX IF NOT EXISTS active_runs ON runs(handled,project);
CREATE INDEX IF NOT EXISTS run_history ON runs(project,start);
CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY, card TEXT NOT NULL, session TEXT NOT NULL, at REAL NOT NULL, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS completions (
    request TEXT PRIMARY KEY, finish REAL NOT NULL, raw TEXT, error TEXT, metrics TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS schedules (
    project TEXT, job TEXT, expression TEXT NOT NULL, due REAL NOT NULL,
    PRIMARY KEY(project,job)
);
CREATE TABLE IF NOT EXISTS occurrences (
    project TEXT, job TEXT, at REAL, outcome TEXT NOT NULL, reason TEXT, run TEXT,
    PRIMARY KEY(project,job,at)
);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, project TEXT NOT NULL,
    card TEXT, run TEXT, actor TEXT, kind TEXT NOT NULL, details TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS event_list ON events(project,at);
CREATE INDEX IF NOT EXISTS card_history ON events(card,seq);
CREATE TABLE IF NOT EXISTS notices (
    id TEXT PRIMARY KEY, project TEXT NOT NULL, card TEXT, kind TEXT NOT NULL,
    title TEXT NOT NULL, url TEXT, created REAL NOT NULL, resolved REAL
);
CREATE TABLE IF NOT EXISTS samples (
    at REAL PRIMARY KEY, metrics TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS repairs (
    id TEXT PRIMARY KEY, project TEXT NOT NULL, created REAL NOT NULL,
    title TEXT NOT NULL, status TEXT NOT NULL, version TEXT NOT NULL,
    details TEXT NOT NULL, history TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cleanup (
    id TEXT PRIMARY KEY, path TEXT NOT NULL, project TEXT NOT NULL, card TEXT
);
"""


WORKFLOWS = """CREATE TABLE IF NOT EXISTS workflows (
    project TEXT NOT NULL REFERENCES projects,
    revision TEXT NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY(project,revision)
)"""


class Tx:
    def __init__(self, conn, at, actor, ident=None, *, root):
        self.root = root
        self.ident = ident or (lambda: secrets.token_hex(10))
        self.conn = conn
        self.at = at
        self.actor = actor
        self.workflows = {}

    def execute(self, query, *params):
        return self.conn.execute(query, params)

    def _expand(self, row):
        # A card owns its cursor. All cards on the same prepared definition
        # share immutable instructions, including across pipeline handoffs.
        snap = row and row.get("snapshot")
        if snap and "prepared" in snap and "pipelines" not in snap:
            key = (snap["prepared"], snap["revision"])
            if key not in self.workflows:
                saved = self.execute(
                    "SELECT payload FROM workflows WHERE project=? AND revision=?", *key
                ).fetchone()
                if not saved:
                    raise Error("Missing prepared workflow. Restore the Galère database backup.")
                self.workflows[key] = saved["payload"]
            snap.pop("input", None)  # SQL projection for the planning query
            row["snapshot"] = {**self.workflows[key], **snap}
        return row

    @staticmethod
    def position(snapshot):
        return {k: snapshot[k] for k in ("prepared", "revision", "version", "origin", "active", "state")}

    def cursor(self, snapshot):
        """Store only the mutable position and version reference on each card."""
        if not snapshot or "prepared" not in snapshot:
            return snapshot
        key = (snapshot["prepared"], snapshot["revision"])
        cursor = self.position(snapshot)
        if key not in self.workflows:
            body = {k: v for k, v in snapshot.items() if k not in cursor}
            self.execute("INSERT OR IGNORE INTO workflows VALUES (?,?,?)", *key, encode(body))
            self.workflows[key] = body
        cursor["input"] = snapshot["pipelines"][snapshot["active"]].get("input", "task")
        return cursor

    def release(self, previous, current):
        """Forget a definition when deletion, restart or repair drops the last reference."""
        if (
            not previous
            or "prepared" not in previous
            or previous["revision"] == (current or {}).get("revision")
        ):
            return
        key = (previous["prepared"], previous["revision"])
        removed = self.execute(
            """DELETE FROM workflows WHERE project=? AND revision=?
               AND NOT EXISTS (SELECT 1 FROM cards WHERE project=? AND
                   json_extract(snapshot, '$.revision')=?)""",
            *key,
            *key,
        )
        if removed.rowcount:
            self.workflows.pop(key, None)

    def one(self, query, *params):
        return self._expand(self.execute(query, *params).fetchone())

    def all(self, query, *params):
        return [self._expand(row) for row in self.execute(query, *params)]

    def option(self, name, default=None):
        row = self.one("SELECT settings FROM options WHERE name=?", name)
        return row["settings"] if row else default

    def set_option(self, name, value):
        self.execute("INSERT OR REPLACE INTO options VALUES(?,?)", name, encode(value))

    def event(self, kind, project="", *, card=None, run=None, **data):
        if not run and (key := event_log.get()):
            data["_log"] = key
        self.execute(
            "INSERT INTO events(at,project,card,run,actor,kind,details) VALUES(?,?,?,?,?,?,?)",
            self.at,
            project,
            card,
            run,
            self.actor,
            kind,
            encode(data),
        )

    def notice(self, key, kind, title, *, project="", card=None, url=None):
        self.execute(
            """INSERT INTO notices VALUES(?,?,?,?,?,?,?,NULL)
            ON CONFLICT(id) DO UPDATE SET kind=excluded.kind,title=excluded.title,url=excluded.url,
            created=CASE WHEN resolved IS NULL THEN created ELSE excluded.created END,resolved=NULL""",
            key,
            project,
            card,
            kind,
            title,
            url,
            self.at,
        )

    def clear(self, key):
        self.execute("UPDATE notices SET resolved=? WHERE id=? AND resolved IS NULL", self.at, key)

    def project(self, project):
        row = self.one("SELECT * FROM projects WHERE id=? AND removed IS NULL", project)
        if not row:
            raise Error("Project not found")
        return row

    def card_id(self, ref):
        """Resolve a name for a filter, including historical records of deleted cards."""
        if isinstance(ref, str) and "-" in ref:
            row = self.one("SELECT id FROM cards WHERE name=?", ref)
            if row:
                return row["id"]
        return ref

    def card(self, card, project=None):
        row = self.one("SELECT * FROM cards WHERE id=? AND deleted IS NULL", self.card_id(card))
        if not row or (project is not None and row["project"] != project):
            raise Error("Card not found in this project")
        return row

    def run(self, run):
        row = self.one("SELECT * FROM runs WHERE id=?", run)
        if not row:
            raise Error("Run not found")
        return row


def _begin_write(conn, check_wait):
    # A single long SQLite busy wait can delay Python's SIGTERM handler past
    # the scheduler's grace period. Retry only acquisition, never the body.
    deadline = time.monotonic() + _LOCK_TIMEOUT
    conn.execute("PRAGMA busy_timeout=100")
    while True:
        try:
            conn.execute("BEGIN IMMEDIATE")
            break
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY or time.monotonic() >= deadline:
                raise
            check_wait()
    conn.execute(f"PRAGMA busy_timeout={_LOCK_TIMEOUT * 1000}")


class Store:
    def __init__(self, root, *, now=time.time, new_id=None):
        self.root = Path(root)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = self.root / "galere.sqlite3"
        self.now = now
        self.ident = new_id or (lambda: secrets.token_hex(10))
        conn = self.connect()
        try:
            if conn.execute("PRAGMA user_version").fetchone()["user_version"] != 6:
                # First launch can race another profile or the cron dispatcher.
                # Re-read under the same lock as schema creation.
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    version = conn.execute("PRAGMA user_version").fetchone()["user_version"]
                    if version > 6:
                        raise Error(NEWER_DATABASE)
                    if version not in (0, 5, 6):
                        raise Error("Unsupported Galère database format. Open it with its original version.")
                    if version == 0:
                        from . import forum

                        for schema in (SCHEMA, WORKFLOWS, forum.SCHEMA):
                            for statement in schema.split(";"):
                                if statement.strip():
                                    conn.execute(statement)
                        conn.execute(
                            "CREATE INDEX card_workflow ON cards(project,json_extract(snapshot, '$.revision'))"
                        )
                    if version == 5:
                        conn.execute("ALTER TABLE cards ADD COLUMN name TEXT COLLATE NOCASE")
                    if version < 6:
                        conn.execute("CREATE UNIQUE INDEX card_name ON cards(name)")
                        if version == 5:
                            from . import card_names

                            card_names.backfill(conn)
                        conn.execute("PRAGMA user_version=6")
                self.path.chmod(0o600)
        finally:
            conn.close()

    def connect(self):
        conn = sqlite3.connect(self.path, isolation_level=None, timeout=_LOCK_TIMEOUT)
        conn.row_factory = _row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @contextmanager
    def transaction(self, actor="scheduler", *, read=False, at=None, check_wait=None):
        conn = self.connect()
        try:
            with conn:
                if check_wait is not None and not read:
                    _begin_write(conn, check_wait)
                else:
                    conn.execute("BEGIN" if read else "BEGIN IMMEDIATE")
                yield Tx(conn, self.now() if at is None else at, actor, self.ident, root=self.root)
        finally:
            conn.close()
