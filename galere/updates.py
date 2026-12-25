"""One installer for both entry points. Never persist output from another plugin or Git."""

import json
import re
import subprocess

from . import activation, diagnostics, host, patches
from .store import Error

CHECK_ERROR = (
    "Hermes returned an incomplete Galère update report. "
    "Check the installation source with hermes plugins doctor galere."
)
DIRTY = (
    "The installed files differ from Git and do not match a recorded repair. "
    "No edits were discarded. Inspect git status in the Galère plugin directory."
)


def _problem(message):
    # Only fixed, local text belongs in the durable log. In particular, never
    # pass a Hermes exception, another plugin's report or CLI output here.
    diagnostics.update_failure(message)
    return Error(message)


def _hermes(store, *args, timeout):
    try:
        return host.hermes(store, "plugins", *args, allow_failure=True, timeout=timeout)
    except Error as exc:
        if isinstance(exc.__cause__, subprocess.TimeoutExpired):
            if args[0] == "update":
                raise _problem(
                    "The Hermes installer timed out. Run hermes galere-check to see which release is active."
                ) from None
            raise _problem(
                "The Hermes update check timed out. Check connectivity to the plugin source."
            ) from None
        raise _problem("Could not start the Hermes CLI. Check the gateway PATH.") from None


def check(store):
    diagnostics.step("Check installed plugins through Hermes")
    result = _hermes(store, "check-updates", "--json", timeout=40)
    if result.returncode:
        raise _problem("Hermes could not check for updates. Run hermes plugins check-updates in Default.")
    try:
        rows = json.loads(result.stdout)
    except ValueError:
        raise _problem(CHECK_ERROR) from None
    if not isinstance(rows, list):
        raise _problem(CHECK_ERROR)
    matches = [row for row in rows if isinstance(row, dict) and row.get("name") == "galere"]
    if len(matches) != 1:
        raise _problem("Hermes could not identify a single Galère installation in the default profile.")
    row = matches[0]
    current, latest = row.get("current"), row.get("latest")
    if row.get("needs_fixing") or row.get("class") not in ("git", "catalog"):
        raise _problem("Hermes cannot verify the recorded Galère source. Run hermes plugins doctor galere.")
    if str(row.get("reason")).startswith("pinned @"):
        return {"status": "pinned"}
    if str(row.get("reason")).startswith(("ls-remote failed", "feed fetch failed")):
        raise _problem("Hermes could not reach the Galère source. Check network and repository access.")
    if not all(isinstance(v, str) and re.fullmatch("[0-9a-f]{40}", v) for v in (current, latest)):
        raise _problem(CHECK_ERROR)
    if row.get("update_available") is not (current != latest):
        raise _problem(CHECK_ERROR)
    return {
        "status": "available" if current != latest else "current",
        "current": current,
        "latest": latest,
    }


def _revision(store, *, migrate=False):
    if migrate:
        with store.transaction(read=True) as tx:
            interrupted = tx.option("patch-switch")
        if interrupted:
            diagnostics.step("Restore the last confirmed build after an interrupted repair")
            try:
                with host.lock(store.root / "repairs.lock", wait=False), patches.installer_lock(store):
                    patches.recover(store)
            except BlockingIOError:
                raise _problem("A Galère repair or update is already in progress.") from None
            except (Error, OSError, subprocess.SubprocessError):
                raise _problem(DIRTY) from None
    try:
        return activation._commit()
    except SystemExit:
        if migrate:
            diagnostics.step("Compare local changes with the saved Galère repairs")
            try:
                with host.lock(store.root / "repairs.lock", wait=False), patches.installer_lock(store):
                    if patches.adopt_legacy(store):
                        return activation._commit()
            except BlockingIOError:
                raise _problem("A Galère repair or update is already in progress.") from None
            except (Error, OSError, subprocess.SubprocessError, SystemExit):
                pass
        raise _problem(DIRTY) from None


def _refusal(result):
    # Classify known refusals without echoing remote text, paths or credentials.
    text = (result.stdout + (getattr(result, "stderr", "") or "")).lower()
    if "already being updated" in text:
        return "Another Hermes update is running. Wait for it to finish."
    if "scan" in text or "consent" in text or "review" in text:
        return "Hermes requires review. Run hermes plugins update galere in a terminal to see the findings."
    if "fast-forward" in text or "diverg" in text:
        return "The installed branch has diverged from its source. Hermes refused a non-fast-forward update."
    if "local changes" in text or "stash" in text:
        return DIRTY
    if "requires hermes" in text or "needs hermes" in text:
        return "The new Galère release requires a newer Hermes version."
    if any(word in text for word in ("timed out", "could not resolve", "unable to access", "connection")):
        return "Hermes could not fetch Galère. Check network and repository access."
    return "Hermes declined the installation. Run hermes plugins update galere in a terminal for details."


def install(store, data):
    try:
        with host.lock(store.root / "update.lock", wait=False):
            offer = check(store)
            if offer["status"] != "available" or data != {
                "current": offer["current"],
                "latest": offer["latest"],
            }:
                raise _problem("The Galère update offer changed. Check for updates again before installing.")
            diagnostics.step("Verify the running build and the upstream Git revision")
            if activation.installed_build() != activation.LOADED_BUILD:
                raise _problem("A different Galère build is already installed. Reload the tab.")
            if _revision(store, migrate=True) != offer["current"]:
                raise _problem(
                    "Git HEAD differs from the Hermes install record. Run hermes plugins doctor galere."
                )
            diagnostics.step("Ask Hermes to update only Galère from its recorded source")
            result = _hermes(store, "update", "galere", timeout=180)
            if result.returncode:
                raise _problem(_refusal(result))
            diagnostics.step("Verify the new Git revision, Python files and browser bundle")
            revision = _revision(store)
            build = activation.installed_build()
            if revision != offer["latest"]:
                raise _problem(
                    "Hermes returned a different revision than the one offered. "
                    "Run hermes galere-check before retrying."
                )
            if not build or not activation.verified_version(build):
                raise _problem("The new Galère files failed verification. Run hermes plugins doctor galere.")
            diagnostics.step(
                "Release verified. Repair Service will check earlier fixes on the next scheduler pass."
            )
            return {"revision": revision, "build": build}
    except BlockingIOError:
        raise _problem("A Galère update is already in progress. Wait for it to finish.") from None
    except OSError:
        raise _problem("Cannot access the local update files. Check disk space and permissions.") from None
