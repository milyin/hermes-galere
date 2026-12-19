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

# Link events to a short-lived diagnostic record without storing log content
# in permanent history. Nested operations restore the enclosing log on exit.
event_log = ContextVar("galere_event_log", default=None)


class Error(ValueError):
    """User-facing refusal. No mutation was committed."""


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


# The prefix is internal to the DB. Clients receive ordinary JSON objects.
_STRUCTURED = {
    "config",
    "snapshot",
    "links",
    "context",
    "details",
    "metrics",
    "acceptance",
    "payload",
    "history",
    "settings",
}


def _row(cursor, values):
    return {
        col[0]: (json.loads(value) if col[0] in _STRUCTURED and value is not None else value)
        for col, value in zip(cursor.description, values)
    }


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
    title TEXT NOT NULL, source TEXT, links TEXT NOT NULL,
    priority INTEGER NOT NULL, pipeline TEXT NOT NULL, snapshot TEXT,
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


class Tx:
    def __init__(self, conn, at, actor):
        self.conn = conn
        self.at = at
        self.actor = actor

    def execute(self, query, *params):
        return self.conn.execute(query, params)

    def one(self, query, *params):
        return self.execute(query, *params).fetchone()

    def all(self, query, *params):
        return self.execute(query, *params).fetchall()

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

    def card(self, card, project=None):
        row = self.one("SELECT * FROM cards WHERE id=? AND deleted IS NULL", card)
        if not row or (project is not None and row["project"] != project):
            raise Error("Card not found in this project")
        return row

    def run(self, run):
        row = self.one("SELECT * FROM runs WHERE id=?", run)
        if not row:
            raise Error("Run not found")
        return row


class Store:
    def __init__(self, root, *, now=time.time, new_id=None):
        self.root = Path(root)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = self.root / "galere.sqlite3"
        self.now = now
        self.ident = new_id or (lambda: secrets.token_hex(10))
        conn = self.connect()
        try:
            if conn.execute("PRAGMA user_version").fetchone()["user_version"] != 2:
                # First launch can race another profile or the cron dispatcher.
                # Re-read under the same lock as the migration.
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    version = conn.execute("PRAGMA user_version").fetchone()["user_version"]
                    if version > 2:
                        raise Error("This data needs a newer Galère. Restore the matching plugin version.")
                    if version == 0:
                        for statement in SCHEMA.split(";"):
                            if statement.strip():
                                conn.execute(statement)
                    if version == 1:
                        conn.execute("ALTER TABLE runs ADD COLUMN owner_key TEXT")
                    conn.execute("PRAGMA user_version=2")
                self.path.chmod(0o600)
        finally:
            conn.close()

    def connect(self):
        conn = sqlite3.connect(self.path, isolation_level=None, timeout=15)
        conn.row_factory = _row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @contextmanager
    def transaction(self, actor="scheduler", *, read=False, at=None):
        conn = self.connect()
        try:
            with conn:
                conn.execute("BEGIN" if read else "BEGIN IMMEDIATE")
                yield Tx(conn, self.now() if at is None else at, actor)
        finally:
            conn.close()
