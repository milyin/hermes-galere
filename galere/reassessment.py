"""Reconcile local repairs with the files Hermes actually installed.

The notebook is the work queue. Neither a lost WebApp connection nor the
choice of Hermes update client can lose a review. Only the scheduler starts
model turns, one at a time, after collecting work from the previous build.
"""

from __future__ import annotations

import subprocess

from . import VERSION, activation, diagnostics, host, patches, prompt_templates, repairs
from .store import Error, encode

ROLE = "RepairService"
JOB = "Review local repair"
REVIEW_ACTIONS = {"help", "repairs", "health", "history", "prepare", "propose", "assess"}
_observed = None


def _covered(store, row):
    """Check for the actual source fix. A closed PR alone proves nothing."""
    path, _ = repairs.saved_patch(store, row)
    details = row["details"]
    # Test files can gain more cases and the generated identifiers always
    # change. Check every source hunk of the fix, independent of either.
    change = repairs._git(
        path,
        "--no-replace-objects",
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        details["baseline"],
        details["revision"],
        "--",
        "plugin.yaml",
        "__init__.py",
        "galere",
        "ui",
        "dashboard",
        "desktop",
        ":!desktop/plugin.js",
        ":!dashboard/manifest.json",
        raw=True,
    )
    if not change:
        return False
    try:
        repairs._git(host.PACKAGE, "apply", "--reverse", "--check", patch=change)
        return True
    except Error:
        return False


def _postponed(store, reason):
    try:
        texts = prompt_templates.installation(store.root)
    except (OSError, Error):
        # A bad local override must not prevent recording an observed update.
        return "postponed", reason
    return "postponed", reason + " " + prompt_templates.installed(texts, "repair_wait")


def _decision(store, row):
    try:
        if _covered(store, row):
            return "closed", "The installed release contains the recorded source changes."
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return _postponed(store, "Could not verify the saved patch.")
    if not row["details"].get("applied_build"):
        return _postponed(store, "This proposal was never installed.")
    return "reassessing", "Repair Service will retest the original failure on the new release."


def on_open(store):
    """Also reconcile a newly loaded WebApp when the scheduler is stopped."""
    global _observed
    identity = (store.root, activation.LOADED_BUILD)
    if _observed != identity and host.PACKAGE == host.home(store) / "plugins/galere":
        if observe(store):
            _observed = identity


def observe(store):
    """Idempotent even for a same-version update, reinstall or interrupted review."""
    if not activation.LOADED_BUILD or activation.installed_build() != activation.LOADED_BUILD:
        return False
    try:
        with host.lock(store.root / "repairs.lock", wait=False), patches.installer_lock(store):
            patches.recover(store)
            if activation.installed_build() != activation.LOADED_BUILD:
                return False
            _observe(store)
            return True
    except BlockingIOError:
        # A concurrent installer or another process owns the snapshot.
        return False
    except (OSError, Error, subprocess.SubprocessError):
        diagnostics.step("Repair checks deferred until the next scheduler check")


def _observe(store):
    base = patches.head()
    build = activation.LOADED_BUILD
    release = dict(version=VERSION, revision=base, build=build)
    with store.transaction(read=True) as tx:
        previous = tx.option("release")
        local = tx.option("local-patch")
        if previous == release and not local:
            return
        rows = tx.all("""SELECT * FROM repairs WHERE (status IN ('applied','proposed','reassessing')
                        OR (status='retained' AND json_extract(details,'$.applied_build') IS NOT NULL))
                        AND json_extract(details,'$.repository') IS NULL ORDER BY created""")
    if local and base == local["base"] and patches.managed(store, base):
        # A new local build is not an upstream update. In particular do not
        # requeue the earlier repairs in a stack after applying the next one.
        if build != local["build"]:
            raise Error("The active repair does not match the installed build.")
        return
    repairs._require_current(host.PACKAGE)
    if base and (patches.replacement(base) or repairs._git(host.PACKAGE, "status", "--porcelain")):
        raise Error("The checkout contains unrecorded edits.")
    decisions = []
    for row in rows:
        details = row["details"]
        if (
            row["status"] == "proposed"
            and not details.get("applied_build")
            and (details.get("build") == build and details["base_revision"] == base)
        ):
            continue
        decisions.append((row, *_decision(store, row)))
    if local:
        patches.retire(local)
    if base != patches.head() or activation.installed_build() != build:
        return
    with store.transaction("RepairService") as tx:
        if local:
            tx.execute("DELETE FROM options WHERE name IN ('local-patch','reload-owner')")
        if previous or decisions or tx.option("version", VERSION) != VERSION:
            tx.event("plugin.changed", **release, repairs=len(decisions))
        tx.set_option("version", VERSION)
        tx.set_option("release", release)
        for row, status, reason in decisions:
            repairs.transition(
                tx,
                row,
                status,
                reason,
                review_revision=base,
                review_build=build,
                review_attempts=0,
                review_run=None,
                review_after=0,
            )


def schedule(scheduler):
    """Reserve just one pending review, respecting pauses, limits and other Staff turns."""
    store = scheduler.store
    with store.transaction(read=True) as tx:
        if not tx.one("SELECT 1 FROM repairs WHERE status='reassessing'"):
            return
    metrics = scheduler.probe()
    with store.transaction() as tx:
        if not tx.option("cron", {}).get("enabled") or host.paused(store):
            return
        if not tx.one("SELECT 1 FROM profiles WHERE role=? AND project='' AND managed=1", ROLE):
            return
        if tx.one("SELECT 1 FROM runs WHERE worker=? AND handled=0", ROLE):
            return
        row = tx.one(
            """SELECT * FROM repairs WHERE status='reassessing'
            AND json_extract(details,'$.review_after')<=? ORDER BY created,rowid LIMIT 1""",
            tx.at,
        )
        if not row or scheduler._admit(tx, None, metrics, job=JOB, staff=True):
            return
        key = row["id"]
        run = scheduler._automatic(
            tx,
            "",
            ROLE,
            job=JOB,
            due=tx.at,
            trigger="repair",
            review=key,
        )
        if run is None:
            return
        details = row["details"]
        details.update(review_run=run["id"], review_attempts=details["review_attempts"] + 1)
        tx.execute("UPDATE repairs SET details=? WHERE id=?", encode(details), key)
        tx.event("repair.review_started", row["project"], repair=key, run=run["id"])
    scheduler.launch(run)


def scope(tx, action, data):
    """Keep automatic turns on one repair, away from state changes and publication."""
    run = tx.one("""SELECT id,context,json_extract(config,'$.review') AS repair FROM runs
                 WHERE worker='RepairService' AND handled=0 AND json_extract(config,'$.review') IS NOT NULL""")
    if not run:
        return None
    key = run["repair"]
    if action not in REVIEW_ACTIONS:
        raise Error("This turn is only for automatic reassessment of repair " + key)
    if action == "repairs" and data.get("id") != key:
        raise Error(
            prompt_templates.installed(
                prompt_templates.reserved_installation(run["context"]), "repair_read", repair=key
            )
        )
    if action in ("prepare", "propose", "assess"):
        target = data.get("id")
        if action == "prepare":
            target = data.get("replaces") if data.get("source", "galere") == "galere" else None
        elif action == "propose":
            candidate = tx.one("SELECT details FROM repairs WHERE id=?", target)
            target = candidate and candidate["details"].get("replaces")
        if target != key or not tx.one(
            """SELECT 1 FROM repairs WHERE id=? AND status='reassessing'
            AND json_extract(details,'$.review_run')=?""",
            key,
            run["id"],
        ):
            raise Error(
                prompt_templates.installed(
                    prompt_templates.reserved_installation(run["context"]), "repair_assigned", repair=key
                )
            )
    return run


def finish(tx, run, error):
    """A model summary, failed turn or crash cannot silently acknowledge a review."""
    row = tx.one("SELECT * FROM repairs WHERE id=?", run["config"]["review"])
    if not row or row["status"] != "reassessing" or row["details"]["review_run"] != run["id"]:
        return error
    details = row["details"]
    if details["review_attempts"] >= 3:
        wait = prompt_templates.installed(
            prompt_templates.reserved_installation(run["context"]), "repair_wait"
        )
        repairs.transition(tx, row, "postponed", "Three reviews ended without a decision. " + wait)
    else:
        details["review_after"] = tx.at + 60 * details["review_attempts"]
        tx.execute("UPDATE repairs SET details=? WHERE id=?", encode(details), row["id"])
        tx.event("repair.review_retry", row["project"], repair=row["id"], run=run["id"])
    return error or "No repair decision was recorded."
