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


def record(tx, metrics, quotas, started, limits):
    # No key on machine-only pulses. An empty mapping means Codex is no
    # longer configured and clears the previous schedule.
    metrics["quotas"] = quotas
    if "codex" not in quotas:
        return
    if started is not None:
        metrics["quota_started_at"] = started
        if not quotas["codex"] and (previous := latest(tx)):
            # A failed retry cannot disprove a still-valid denial. Refer back
            # to the observation without drawing a new point or extending it.
            pickup = previous.schedule(limits)["pickup_at"]
            if pickup and tx.at < pickup:
                metrics["quota_hold_at"] = previous.at
    tick = tx.option("cron", {}).get("minutes", 1)
    metrics["poll_seconds"] = math.ceil(limits["codex_recheck_minutes"] / tick) * tick * 60


def latest(tx):
    row = tx.one(
        """SELECT at,metrics FROM samples WHERE json_type(metrics,'$.quotas')='object'
           ORDER BY at DESC LIMIT 1"""
    )
    if not row or "codex" not in row["metrics"]["quotas"]:
        return None
    metrics = row["metrics"]
    started = metrics.get("quota_started_at")
    if "quota_hold_at" in metrics:
        # History can be pruned while the provider is unavailable.
        original = tx.one("SELECT metrics FROM samples WHERE at=?", metrics["quota_hold_at"])
        if original:
            return Poll(metrics["quota_hold_at"], started, original["metrics"]["quotas"]["codex"])
    return Poll(row["at"], started, metrics["quotas"]["codex"])


def deferred(tx, limits):
    """Keep waiting Workers out of dispatch between checks, including on a restart."""
    if not limits["codex_allowance_percent"]:
        return False
    poll = latest(tx)
    if not poll or poll.started is None or poll.at >= tx.option("pulse", 0):
        return False
    return poll.schedule(limits)["pickup_at"] is not None


def _selection(route, limits):
    # Hermes routinely rewrites auth.json. Keep a denial across refreshes,
    # but reconsider it if a login appears or disappears. Admission still
    # compares the entire route, including login revisions, before a start.
    logins = [stamp is not None for stamp in route.login_revision]
    return encode([route.provider, route.settings_revision, logins, limits["codex_allowance_percent"]])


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
    # CLI polling and profile checks can be out of phase and can refer to
    # different accounts. A new CLI poll cannot cancel a profile's own wait.
    return saved["at"] <= tx.at < min(saved["pickup"], regular_check(saved["at"], limits))
