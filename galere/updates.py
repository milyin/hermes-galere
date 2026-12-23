"""Operator-initiated installation updates through the default Hermes profile."""

import json
import re

from . import activation, diagnostics, host
from .store import Error

CHECK_ERROR = (
    "Hermes could not confirm a Galère update. Check the installation source and "
    "run hermes plugins check-updates in the default profile."
)


def check(store):
    diagnostics.step("Check installed plugins through Hermes")
    result = host.hermes(store, "plugins", "check-updates", "--json", allow_failure=True, timeout=40)
    try:
        rows = json.loads(result.stdout)
    except ValueError:
        raise Error(CHECK_ERROR) from None
    if result.returncode or not isinstance(rows, list):
        raise Error(CHECK_ERROR)
    # The report can contain other plugins, local paths and remote error text.
    matches = [row for row in rows if isinstance(row, dict) and row.get("name") == "galere"]
    if len(matches) != 1:
        raise Error(CHECK_ERROR)
    row = matches[0]
    current, latest = row.get("current"), row.get("latest")
    if row.get("needs_fixing") or row.get("class") not in ("git", "catalog"):
        raise Error(CHECK_ERROR)
    if str(row.get("reason")).startswith("pinned @"):
        return {"status": "pinned"}
    if not all(isinstance(v, str) and re.fullmatch("[0-9a-f]{40}", v) for v in (current, latest)):
        raise Error(CHECK_ERROR)
    if row.get("update_available") is not (current != latest):
        raise Error(CHECK_ERROR)
    return {
        "status": "available" if current != latest else "current",
        "current": current,
        "latest": latest,
    }


def _revision():
    try:
        return activation._commit()
    except SystemExit as exc:
        raise Error(str(exc)) from None


def install(store, data):
    try:
        with host.lock(store.root / "update.lock", wait=False):
            offer = check(store)
            if (
                offer["status"] != "available"
                or data != {"current": offer["current"], "latest": offer["latest"]}
                or activation.installed_build() != activation.LOADED_BUILD
                or _revision() != offer["current"]
            ):
                raise Error("The Galère update changed. Check for updates again before installing.")
            diagnostics.step("Ask Hermes to update only Galère from its recorded source")
            result = host.hermes(store, "plugins", "update", "galere", allow_failure=True, timeout=70)
            if result.returncode:
                raise Error(
                    "Hermes did not confirm the update. Check the installed version first. "
                    "Run hermes plugins update galere in the default profile to review any prompts."
                )
            # A moving branch may have advanced during the CLI call. A successful
            # exit alone doesn't confirm which revision Hermes actually installed.
            diagnostics.step("Verify the installed revision")
            revision = _revision()
            build = activation.installed_build()
            if not build or revision != offer["latest"]:
                raise Error(
                    "Could not verify the expected Galère revision. Reload the tab and run "
                    "hermes galere-check before retrying."
                )
            return {"revision": revision, "build": build}
    except BlockingIOError:
        raise Error("A Galère update is already in progress. Wait for it to finish.") from None
