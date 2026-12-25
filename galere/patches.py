"""Install a local repair for exactly one upstream Git commit.

The branch and its tracking remote belong to Hermes. A Git replacement has
the same parents as the original commit and a clearly labelled local tree.
A fast-forward therefore checks out the next release in full, even for
overlapping edits and deletions. The durable copy is the repair notebook,
never a stash, Git hook or a branch that Hermes would have to merge.
"""

from __future__ import annotations

import json
import tempfile
from contextlib import contextmanager
from pathlib import Path

from . import VERSION, activation, host
from .repairs import _git, _require_current
from .store import Error

ZERO = "0" * 40


def head():
    root = host.PACKAGE
    if not (root / ".git").exists():
        return ""
    return _git(root, "--no-replace-objects", "rev-parse", "--verify", "HEAD")


def _checkout():
    root = host.PACKAGE
    if (
        not (root / ".git").is_dir()
        or (root / ".git").is_symlink()
        or Path(_git(root, "rev-parse", "--show-toplevel")).resolve() != root
    ):
        raise Error("Installing a local repair requires a Hermes Git checkout of Galère.")
    return head()


def replacement(base):
    if not base or not (host.PACKAGE / ".git").exists():
        return ""
    return _git(host.PACKAGE, "for-each-ref", "--format=%(objectname)", "refs/replace/" + base)


def managed(store, base):
    """Distinguish a recorded repair from an unrelated Git replacement."""
    local = replacement(base)
    if not local:
        return {}
    with store.transaction(read=True) as tx:
        active = tx.option("local-patch", {})
    if active.get("base") != base or active.get("revision") != local:
        raise Error("The checkout has a Git replacement outside the Galère repair notebook.")
    return active


def installer_lock(store):
    # This is the owner profile's Hermes plugin_update_lock, including when
    # called from the Repair Service profile. Never hold it around the CLI.
    return host.lock(host.home(store) / "cache/plugin-update-locks/galere.lock", wait=False)


def _tree(revision):
    return _git(host.PACKAGE, "--no-replace-objects", "rev-parse", revision + "^{tree}")


def _stage(base, current, patch, key):
    """Build and check the exact proposed tree without editing a live file."""
    root = host.PACKAGE
    with tempfile.TemporaryDirectory() as temp:
        index = Path(temp) / "index"
        staged = Path(temp) / "snapshot"
        _git(root, "read-tree", current, index=index)
        _git(root, "apply", "--cached", patch=patch, index=index)
        diff = _git(
            root, "diff", "--cached", "--no-ext-diff", "--no-textconv", current, raw=True, index=index
        )
        if diff != patch:
            raise Error("The installed files differ from the tested baseline.")
        _git(root, "checkout-index", "--all", "--prefix=" + str(staged) + "/", index=index)
        build = activation.file_build(staged)[1]
        if activation.verified_version(build, staged) != VERSION:
            raise Error("Rebuild the candidate with npm run build --prefix ui and propose it again.")
        for path in [
            staged / "__init__.py",
            staged / "dashboard/plugin_api.py",
            *(staged / "galere").rglob("*.py"),
        ]:
            try:
                compile(path.read_bytes(), str(path), "exec")
            except (ValueError, SyntaxError):
                raise Error("The proposed Galère Python files do not compile.") from None
        tree = _git(root, "write-tree", index=index)
    # Do not make the repair a child of the commit it replaces. That would
    # create a cycle. rev-list also respects a shallow installation boundary.
    parents = _git(root, "--no-replace-objects", "rev-list", "--parents", "-1", base).split()[1:]
    args = [arg for parent in parents for arg in ("-p", parent)]
    revision = _git(root, "commit-tree", tree, *args, "-m", f"Local Galère repair {key} on {base}")
    return build, revision


def recover(store):
    """Undo an interrupted tree switch under the repair and installer locks.

    Git and SQLite cannot share a transaction. The journal and the final
    notebook entry are mutually exclusive. Only reverse our own exact index
    and ref, never a new installation or a subsequent edit.
    """
    with store.transaction(read=True) as tx:
        pending = tx.option("patch-switch")
    if not pending:
        return
    root = host.PACKAGE
    base, before, after = pending["base"], pending["before"], pending["after"]
    if head() == base:
        ref = replacement(base)
        old, new = _tree(before or base), _tree(after)
        index = _git(root, "write-tree")
        if ref not in (before, after) or index not in (old, new):
            raise Error("The checkout changed during repair recovery. All edits were preserved.")
        if index == new:
            if pending["legacy"]:
                _git(root, "read-tree", old)
            else:
                _git(root, "read-tree", "-m", "-u", new, old)
        if ref == after:
            _git(root, "update-ref", "refs/replace/" + base, before or ZERO, after)
    else:
        retire(dict(base=base, revision=after))
    with store.transaction("RepairService") as tx:
        tx.execute("DELETE FROM options WHERE name='patch-switch'")
        tx.event("repair.restored", repair=pending["key"], base=base)


@contextmanager
def _activate(store, key, active, before, actor, *, legacy=False):
    root, base, after = host.PACKAGE, active["base"], active["revision"]
    with store.transaction(actor) as tx:
        if tx.option("patch-switch"):
            raise Error("An earlier repair is still being recovered.")
        tx.set_option("patch-switch", dict(key=key, base=base, before=before, after=after, legacy=legacy))
    try:
        # A two-tree checkout refuses to overwrite edits. A legacy repair
        # already has the desired files and needs only the matching index.
        if legacy:
            _git(root, "read-tree", after)
        else:
            _git(root, "read-tree", "-m", "-u", _tree(before or base), _tree(after))
        _git(root, "update-ref", "refs/replace/" + base, after, before or ZERO)
        if not activation._verify_files(active["build"], root) or _git(root, "status", "--porcelain"):
            raise Error("The installed repair failed verification. Restored the previous build.")
        with store.transaction(actor) as tx:
            tx.execute("DELETE FROM options WHERE name='patch-switch'")
            tx.set_option("local-patch", active)
            yield tx
    except BaseException:
        recover(store)
        raise


@contextmanager
def install(store, key, patch, actor):
    """Keep the original tree if verification or the notebook write fails."""
    root = host.PACKAGE
    recover(store)
    base = _checkout()
    active = managed(store, base)
    previous = active.get("revision", "")
    with store.transaction(read=True) as tx:
        if tx.option("local-patch", {}) != active:
            raise Error("A new release is being checked. Prepare a fresh repair after the check.")
    if _git(root, "status", "--porcelain"):
        raise Error("Unrecorded edits in the Galère checkout are preventing local patch installation.")
    build, revision = _stage(base, previous or base, patch, key)
    _require_current(root)
    if head() != base or replacement(base) != previous:
        raise Error("The plugin changed while checking the repair. Prepare a fresh candidate.")
    updated = dict(base=base, revision=revision, build=build, repairs=[*active.get("repairs", []), key])
    with _activate(store, key, updated, previous, actor) as tx:
        yield tx, updated


def retire(active):
    """Only remove our own obsolete ref, even if a different updater won."""
    base, revision = active["base"], active["revision"]
    if head() != base and replacement(base) == revision:
        _git(host.PACKAGE, "update-ref", "-d", "refs/replace/" + base, revision)


def adopt_legacy(store):
    """Recognize the exact old in-place patch, including newly created files.

    Leave every working file alone. Only the index and a local ref change,
    and only after comparing the *whole* checkout with the recorded result.
    The caller holds repairs.lock and the native installer lock.
    """
    from . import repairs

    root = host.PACKAGE
    base = _checkout()
    if replacement(base) or _git(root, "diff", "--cached", "--name-only"):
        return False
    with store.transaction(read=True) as tx:
        rows = tx.all(
            """SELECT * FROM repairs r WHERE status IN ('proposed','retained') AND version=?
            AND json_extract(details,'$.repository') IS NULL
            AND json_extract(details,'$.applied_build') IS NOT NULL
            ORDER BY coalesce((SELECT max(e.at) FROM events e WHERE e.kind='repair.installed'
                                AND json_extract(e.details,'$.repair')=r.id),created),r.rowid""",
            VERSION,
        )
    if not rows:
        return False
    # A previous installation could have applied several patches in sequence.
    # Reconstruct the recorded build chain on a temporary index only.
    try:
        manifest = _git(root, "--no-replace-objects", "show", base + ":dashboard/manifest.json")
        build = json.loads(manifest)["build"]
    except (ValueError, KeyError, TypeError):
        return False
    revision = base
    chain = []
    for row in rows:
        if row["details"].get("build") != build:
            continue
        try:
            _, patch = repairs.saved_patch(store, row)
            updated, commit = _stage(base, revision, patch, row["id"])
        except (Error, OSError, KeyError):
            continue
        if updated != row["details"]["applied_build"]:
            continue
        build, revision = updated, commit
        chain.append(row)
    if not chain or build != activation.LOADED_BUILD:
        return False
    with tempfile.TemporaryDirectory() as temp:
        index = Path(temp) / "index"
        _git(root, "read-tree", revision, index=index)
        if _git(root, "diff", "--name-only", index=index) or _git(
            root, "ls-files", "--others", "--exclude-standard", index=index
        ):
            return False
    _require_current(root)
    if head() != base or _git(root, "diff", "--cached", "--name-only"):
        return False
    active = dict(base=base, revision=revision, build=build, repairs=[r["id"] for r in chain])
    with _activate(store, chain[-1]["id"], active, "", "RepairService", legacy=True) as tx:
        for row in chain:
            repairs.transition(
                tx,
                row,
                "applied",
                "Migrated the exact previously installed patch.",
                base_revision=base,
                local_revision=revision,
                build=row["details"]["applied_build"],
            )
    return True
