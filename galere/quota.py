"""Shared Codex pacing. Only real provider polls contribute quota samples."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .store import encode


def regular_check(started, limits):
    # Anchor to scheduler minutes so startup jitter cannot add a full extra
    # minute to every interval.
    return (started // 60 + limits["codex_recheck_minutes"]) * 60


@dataclass(frozen=True)
class Window:
    key: str
    used: float
    threshold: float
    reset: int
    duration: int

    @property
    def blocked(self):
        return self.used >= self.threshold or self.used >= 100

    def pickup(self, allowance):
        # Admission is strictly below the line. At equality the first eligible
        # whole second is the next one. An exhausted bucket needs a real reset.
        if self.used >= min(100, allowance):
            return self.reset
        return self.reset - self.duration + math.floor(self.used * self.duration / allowance) + 1


def windows(raw, allowance, sampled_at, now):
    """Apply the same validity and timing rules to admission, forecasts and Stats."""
    for key, reading in raw.items():
        duration = reading.get("minutes", 0) * 60
        reset = reading.get("resets_at")
        if allowance and reset and reset - duration <= sampled_at <= now < reset:
            threshold = allowance * (now - (reset - duration)) / duration
            yield Window(key, 100 - reading["remaining"], threshold, reset, duration)


def limiting_window(measured, allowance):
    """All windows must pass. Report the one that determines pickup."""
    return max((w for w in measured if w.blocked), key=lambda w: w.pickup(allowance), default=None)


@dataclass(frozen=True)
class Poll:
    at: float
    started: float | None
    readings: dict

    @property
    def since(self):
        return self.at if self.started is None else self.started

    def schedule(self, limits):
        """Recompute from the original sample, including after a settings edit."""
        allowance = limits["codex_allowance_percent"]
        measured = list(windows(self.readings, allowance, self.at, self.at))
        blocker = limiting_window(measured, allowance)
        pickup = blocker.pickup(allowance) if blocker else None
        regular = regular_check(self.since, limits)
        next_check = min(regular, pickup or min((w.reset for w in measured), default=regular))
        return dict(
            sampled_at=self.at,
            next_check_at=next_check,
            pickup_at=pickup,
            quota_window=blocker.key if blocker else None,
        )


def latest(tx):
    # A machine sample between polls has no quotas key. An attempted but failed
    # poll has an explicit empty bucket and supersedes the earlier reading.
    row = tx.one(
        """SELECT at,metrics FROM samples WHERE json_type(metrics,'$.quotas.codex')='object'
           ORDER BY at DESC LIMIT 1"""
    )
    if row:
        metrics = row["metrics"]
        return Poll(row["at"], metrics.get("quota_started_at"), metrics["quotas"]["codex"])


def deferred(tx, limits):
    """Keep waiting Workers out of dispatch between checks, including on a restart."""
    if not limits["codex_allowance_percent"]:
        return False
    poll = latest(tx)
    if not poll or poll.started is None or poll.at >= tx.option("pulse", 0):
        return False
    return poll.schedule(limits)["pickup_at"] is not None


def _selection(route, limits):
    # Retain only file metadata and the provider setting. Never persist an
    # account ID or assume two profiles use the same subscription.
    return encode([route.provider, route.revision, limits["codex_allowance_percent"]])


def defer_profile(tx, project, route, limits, pickup):
    # There is one scheduled Staff role per project (Manager) and one at
    # installation scope (Technician). Remember denials only, never permission.
    tx.set_option(
        "codex-wait-" + project,
        dict(at=tx.at, pickup=pickup, selection=_selection(route, limits)),
    )


def profile_deferred(tx, project, route, limits):
    saved = tx.option("codex-wait-" + project)
    if not saved or saved["selection"] != _selection(route, limits):
        return False
    if not saved["at"] <= tx.at < min(saved["pickup"], regular_check(saved["at"], limits)):
        return False
    # A new shared reading may have moved the forecast in either direction.
    poll = latest(tx)
    return not poll or poll.at <= saved["at"]
