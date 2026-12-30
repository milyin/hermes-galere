"""Bounded logs shared by the gateway and the scheduler.

Record step names, timings and outcomes. Keep request bodies, credentials,
exception text and remote responses out of this history.
"""

from __future__ import annotations

import re
import secrets
import sqlite3
from contextlib import contextmanager, suppress
from contextvars import ContextVar

from . import harness
from .activation import LOADED_BUILD
from .config import STAFF, InvalidFields
from .store import event_log

_current = ContextVar("galere_operation", default=None)
ACTIONS = {
    "check_update",
    "update_plugin",
    "assign_app",
    "remove_app",
    "repair_access",
    "repair_apply",
    "repair_publish",
    "check_prerequisites",
    "check_start",
    "check_tools",
    "discover_app",
    "verify",
    "create",
    "restore",
    "profile",
    "refresh_staff",
    "refresh_http",
    "scheduler",
    "resume",
    "pause",
    "sync",
    "configure",
    "request_merge",
    "settings",
    "run",
    "memory",
    "remove",
    "say",
    "discard",
    "forum.create",
    "forum.reply",
    "forum.join",
    "forum.close",
    "pulse",
    "card.create",
    "card.edit",
    "card.track",
    "card.delete",
    "card.park",
    "card.unpark",
    "card.restart",
    "card.take",
    "card.release",
    "card.retry",
    "card.quiet_host",
    "card.route",
    "card.repair",
    "card.accept",
    "card.close",
    "card.terminate",
    "card.dependencies",
}


def recent(tx):
    rows = tx.all("SELECT settings FROM options WHERE name GLOB 'diagnostic-*' ORDER BY rowid DESC")
    for row in rows:
        item = row["settings"]
        timeout = 240 if item["action"] == "update_plugin" else 180
        if item["state"] == "running" and tx.at - item["updated"] > timeout:
            item["state"] = "unconfirmed"
    return [row["settings"] for row in rows]


def active(tx):
    rows = tx.all(
        """SELECT settings FROM options WHERE name GLOB 'diagnostic-*'
        AND json_extract(settings,'$.state')='running' AND json_extract(settings,'$.updated')>=?
            - CASE json_extract(settings,'$.action') WHEN 'update_plugin' THEN 240 ELSE 180 END
        ORDER BY rowid DESC""",
        tx.at,
    )
    return [row["settings"] for row in rows]


class Operation:
    def __init__(self, store, action, data, trace):
        self.store = store
        self.bucket = "diagnostic-clock-" if action == "pulse" else "diagnostic-action-"
        self.key = self.bucket + secrets.token_hex(10)
        project = data.get("project")
        role = data.get("role")
        self.item = dict(
            id=self.key.rsplit("-", 1)[1],
            action=action,
            state="running",
            start=store.now(),
            steps=[],
            build=LOADED_BUILD,
            project=project if isinstance(project, str) and re.fullmatch("[a-f0-9]{20}", project) else "",
            role=role if isinstance(role, str) and role in STAFF else "",
        )
        # A browser can group several commands into a single startup attempt.
        # Never use its value as a log key or as authorization to run anything.
        if isinstance(trace, str) and re.fullmatch("[a-f0-9]{20}", trace):
            self.item["trace"] = trace

    def save(self):
        # A diagnostic write must never make the operator repeat a completed action.
        with suppress(sqlite3.Error, OSError):
            with self.store.transaction("diagnostics") as tx:
                self.item["updated"] = tx.at
                tx.set_option(self.key, self.item)
                tx.execute(
                    """DELETE FROM options WHERE rowid IN (SELECT rowid FROM options
                    WHERE name GLOB ? ORDER BY rowid DESC LIMIT -1 OFFSET ?)""",
                    self.bucket + "*",
                    8 if self.item["action"] == "pulse" else 100,
                )

    def outcome(self, value):
        action = self.item["action"]
        if action == "verify" and isinstance(value, list):
            self.checks(value)
        if action == "check_prerequisites" and isinstance(value, dict) and value.get("ready") is False:
            checks = value.get("checks", {})
            names = ["git", "gh", "github"]
            if not any(checks.get(name, {}).get("configured") for name in harness.NAMES):
                names.extend(harness.NAMES)
            self.item["issues"] = [name for name in names if not checks.get(name, {}).get("configured")]
        if (action == "sync" and value) or self.item.get("issues"):
            self.item["state"] = "attention"
        if action in ("run", "request_merge"):
            if value:
                self.item["run"] = value
            else:
                self.item["state"] = "skipped"
        if action in ("create", "restore") and isinstance(value, str) and re.fullmatch("[a-f0-9]{20}", value):
            self.item["project"] = value

    def checks(self, groups):
        issues = set()
        for group in groups:
            if not isinstance(group, dict):
                continue
            for key, row in group.get("checks", {}).items():
                if row["status"] in ("missing", "unknown"):
                    issues.add(key + " " + row["status"])
        if issues:
            self.item["issues"] = sorted(issues)


def step(name):
    """Call outside transactions with a fixed description, never user input."""
    op = _current.get()
    if op and len(op.item["steps"]) < 24:
        op.item["steps"].append(dict(name=name, at=op.store.now()))
        op.save()


def update_failure(reason):
    """Only for fixed, locally defined update messages. Never record CLI output."""
    op = _current.get()
    if op and op.item["action"] in ("check_update", "update_plugin"):
        op.item["reason"] = reason


@contextmanager
def operation(store, action, data, *, trace=None):
    if action not in ACTIONS:
        yield None
        return
    op = Operation(store, action, data, trace)
    token = _current.set(op)
    log = event_log.set(op.key)
    try:
        op.save()
        yield op
        if op.item["state"] == "running":
            op.item["state"] = "done"
    except (Exception, SystemExit) as exc:
        op.item["state"] = "failed"
        op.item["error"] = type(exc).__name__
        if action == "update_plugin" and "reason" not in op.item:
            op.item["reason"] = (
                "Galère could not confirm installation. Run hermes galere-check to verify the installed "
                "revision before retrying."
            )
        if isinstance(exc, InvalidFields) and exc.checks:
            op.checks(exc.checks)
        raise
    finally:
        event_log.reset(log)
        _current.reset(token)
        op.item["finish"] = store.now()
        op.save()
