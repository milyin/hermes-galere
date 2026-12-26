"""Keep the Hermes gateways for Galère's managed profiles on the installed build."""

from __future__ import annotations

import json
import re
import time

from . import activation, diagnostics, host
from .config import STAFF
from .store import Error


def is_managed(tx, directory, row):
    role, project = row["role"], row["project"]
    return (
        role in STAFF
        and (not project or re.fullmatch("[a-f0-9]{20}", project))
        and host.owns_profile_name(tx, row)
        and not directory.is_symlink()
        and (directory / "plugins/galere").resolve() == host.PACKAGE
    )


def _reload(home, directory, deadline):
    # Use the same control verb as Hermes' plugin installer. A secondary
    # profile can have its own socket or be served by the default gateway.
    from gateway.control_socket import reload_gateway_plugins

    reply = reload_gateway_plugins(directory, timeout=4)
    if reply is None and (left := deadline - time.monotonic()) > 0:
        reply = reload_gateway_plugins(home, profile_home=directory, timeout=min(6, left))
    return bool(reply and reply.get("reloaded") and "galere" in reply.get("plugins", ()))


def reload_owner(store, build):
    """Local repairs have no installer to nudge the default gateway."""
    try:
        from gateway.control_socket import reload_gateway_plugins

        reply = reload_gateway_plugins(host.home(store), timeout=6)
        if reply and reply.get("reloaded") and "galere" in reply.get("plugins", ()):
            with store.transaction() as tx:
                if tx.option("reload-owner") == build:
                    tx.execute("DELETE FROM options WHERE name='reload-owner'")
                    tx.event("plugin.reloaded", build=build)
    except Exception:
        # A committed repair is still installed. A later pulse can retry.
        diagnostics.step("Default gateway reload pending until the next scheduler check")


def _refresh(store, row, deadline, *, force=False, launching=""):
    """Never rewire a profile mid-turn or label an unconfirmed reload as successful."""
    name, project, role = row["name"], row["project"], row["role"]
    key = "profile-build-" + name
    home = host.home(store)
    directory = home / "profiles" / name
    build = activation.LOADED_BUILD
    with host.lock(store.root / "host.lock", wait=bool(launching)):
        with store.transaction(read=True) as tx:
            if row != tx.one("SELECT * FROM profiles WHERE name=? AND managed=1", name):
                return False
            if build and not force and tx.option(key) == build:
                return True
            managed = is_managed(tx, directory, row)
            busy = tx.one(
                """SELECT 1 FROM runs WHERE kind='staff' AND worker=? AND project=?
                AND handled=0 AND id<>?""",
                role,
                project,
                launching,
            )
        if busy:
            diagnostics.step("Wait for the active Staff turn before reloading its profile")
            return False
        with diagnostics.operation(store, "refresh_staff", row) as op:
            diagnostics.step("Check the managed profile and installed build")
            if build and build == activation.installed_build() and managed:
                diagnostics.step("Request a plugin reload for this profile from Hermes")
                try:
                    ok = _reload(home, directory, deadline)
                except Exception:
                    # An unsupported gateway or transport failure is retryable.
                    ok = False
                if ok and build == activation.installed_build():
                    with store.transaction() as tx:
                        tx.set_option(key, build)
                        tx.event("profile.refreshed", project, role=role, build=build)
                    return True
            diagnostics.step("Retry at the next scheduler check or run hermes galere-check --refresh-staff")
            op.item["state"] = "attention"
            return False


def refresh_idle(store):
    """Run after collecting replies and before scheduling new Staff turns."""
    with store.transaction(read=True) as tx:
        owner = tx.option("reload-owner")
        pending = [
            row
            for row in tx.all("SELECT * FROM profiles WHERE managed=1")
            if tx.option("profile-build-" + row["name"]) != activation.LOADED_BUILD
        ]
    if owner == activation.LOADED_BUILD and owner:
        reload_owner(store, owner)
    if not pending:
        return
    deadline = time.monotonic() + 15
    diagnostics.step("Refresh idle Staff profiles for the installed build")
    for row in pending:
        if time.monotonic() >= deadline:
            return
        try:
            _refresh(store, row, deadline)
        except BlockingIOError:
            # Provisioning or removal owns the lock. Retry on the next pulse.
            return


def _current(store, row, disk):
    try:
        with store.transaction(read=True) as tx:
            if not is_managed(tx, host.home(store) / "profiles" / row["name"], row):
                return False
        proc = host.hermes(store, "gateway", "attach", "--json", profile=row["name"], timeout=20)
        return activation.matches(activation._plugin_status(json.loads(proc.stdout)), disk)
    except (Exception, SystemExit):
        # Never pass a one-use ticket or private endpoint to logs or the terminal.
        return False


def before_turn(store, row, run, log):
    """A manual run can start between the installation and the first pulse."""
    with store.transaction(read=True) as tx:
        if tx.option("profile-build-" + row["name"]) == activation.LOADED_BUILD:
            return
    log.write("progress", "Checking the managed profile after an update")
    if not _refresh(store, row, time.monotonic() + 10, launching=run["id"]):
        if not _current(store, row, activation.LOADED_BUILD):
            raise Error("Could not verify the Staff profile. Run hermes galere-check --refresh-staff.")


def check(disk, *, refresh):
    store, staff = host.installation()
    if staff:
        raise SystemExit("Run hermes galere-check in the default Hermes profile.")
    with store.transaction(read=True) as tx:
        rows = tx.all("SELECT * FROM profiles WHERE managed=1 ORDER BY name")
    failed = []
    for row in rows:
        if _current(store, row, disk):
            continue
        if refresh:
            try:
                if _refresh(store, row, time.monotonic() + 10, force=True) and _current(store, row, disk):
                    continue
            except BlockingIOError:
                pass
        failed.append(row["name"])
    if failed:
        raise SystemExit(
            "Could not confirm the installed build in " + ", ".join(failed) + ". "
            "Allow active turns to finish. Wait for the next scheduler check or run "
            "hermes galere-check --refresh-staff in the default profile."
        )
    if rows:
        print(f"Verified the installed build in {len(rows)} managed Staff profiles.")
