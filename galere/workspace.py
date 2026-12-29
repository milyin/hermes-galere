"""Disposable scheduled directories and each Worker’s checkouts in the card scratch directory."""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
from functools import lru_cache
from pathlib import Path

from . import host, ollama_shell
from .config import selected_app
from .github import cli_environment
from .store import Error


def card_root(tx, card):
    # Cards use the default Hermes location unless bound to a custom directory.
    return tx.option("workspace-" + card, {}).get("root", "")


def custom_root(value):
    root = Path(value)
    try:
        if root.resolve(strict=True) != root or not root.is_dir() or (root / "cards").is_symlink():
            raise Error("Choose a project scratch directory without symbolic links.")
    except (OSError, RuntimeError) as exc:
        raise Error("Check that the project scratch directory is mounted and accessible.") from exc
    return root


def directory(store, run):
    root = store.root / "work"
    if not run["card"]:
        return root / "jobs" / run["id"]
    with store.transaction(read=True) as tx:
        value = card_root(tx, run["card"])
    if value:
        root = custom_root(value)
    folder = root / "cards" / run["card"] / run["worker"]
    if folder.is_symlink() or folder.parent.is_symlink() or folder.parent.parent.is_symlink():
        raise Error("The Worker directory cannot be a symbolic link.")
    return folder


def _git(cwd, env, *args, strict=False):
    try:
        result = subprocess.run(
            ["git", *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=300
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Error("Checkout Git process failed. Check Git availability and connectivity.") from exc
    if strict and (result.returncode or result.stderr):
        raise Error("Git could not inspect the entire checkout. Check its files, metadata and permissions.")
    if result.returncode:
        raise Error(
            "Checkout Git " + args[0] + " failed. Check the target branch and GitHub App permissions."
        )
    return result.stdout.decode(errors="replace").strip()


def repository(name):
    return "https://github.com/" + name + ".git"


def git_environment(store, folder):
    env = host.environment(host.home(store), worker=True)
    env.update(
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CEILING_DIRECTORIES=str(folder.parent),
    )
    return env


def prepare(store, run, access, *, remote=repository, refresh=True):
    folder = directory(store, run)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    env = git_environment(store, folder)
    if run["card"]:
        scratch = folder.absolute() / ".tmp"
        if scratch.is_symlink():
            raise Error("The Worker temporary directory cannot be a symbolic link.")
        scratch.mkdir(mode=0o700, exist_ok=True)
        if not os.access(scratch, os.W_OK | os.X_OK):
            raise Error("Check write access to the Worker temporary directory.")
        env.update(TMPDIR=str(scratch), TMP=str(scratch), TEMP=str(scratch))
    auth, names = access
    env.update(auth)
    directories = []
    for repo in run["context"]["project"]["resources"]:
        name = repo["name"]
        identity = run["config"]["identity"][name]
        dest = folder / name.replace("/", "--")
        auth_env = {**env, "GH_CONFIG_DIR": env[names[name]]}
        url = remote(name)
        if dest.is_symlink():
            raise Error("The checkout path is a symbolic link")
        new = not dest.exists()
        if new:
            with tempfile.TemporaryDirectory(dir=folder) as temp:
                _git(folder, auth_env, "clone", "--quiet", "--branch", repo["branch"], "--", url, temp)
                shutil.move(temp, dest)
        elif _git(dest, auth_env, "remote", "get-url", "origin") != url:
            raise Error("Checkout origin changed. Park and unpark to rebuild it.")
        elif refresh:
            _git(dest, auth_env, "fetch", "--prune", "origin")
        # A terminal resume leaves the existing worktree, remote refs and Git settings alone.
        if new or refresh:
            _git(dest, auth_env, "config", "--local", "user.name", identity)
            _git(dest, auth_env, "config", "--local", "user.email", identity + "@users.noreply.github.com")
        directories.append(
            dict(
                type=repo["type"],
                name=name,
                branch=repo["branch"],
                directory=dest.name,
                config_variable=names[name],
                actor=identity,
            )
        )
    return folder, env, directories


def _check_checkout(path, env, url, refs):
    metadata = path / ".git"
    if metadata.is_symlink() or not metadata.is_dir():
        raise Error("Expected a regular checkout with its own Git metadata.")
    env = dict(env, GIT_DIR=str(metadata), GIT_WORK_TREE=str(path))
    if _git(path, env, "remote", "get-url", "--all", "origin") != url:
        raise Error("Checkout origin does not match the project repository.")

    # Status can omit files marked assume-unchanged or skip-worktree. A populated
    # submodule has its own index and can hide ignored files from the parent.
    entries = _git(path, env, "ls-files", "-v", "--stage", "-z", strict=True)
    for entry in entries.split("\0"):
        if not entry:
            continue
        if not entry.startswith("H "):
            raise Error("Git index flags prevent checking every tracked file.")
        if entry.startswith("H 160000 "):
            submodule = path / entry.partition("\t")[2]
            if submodule.is_symlink() or (submodule.is_dir() and any(submodule.iterdir())):
                raise Error("Cannot verify files inside a populated submodule.")
    if _git(
        path,
        env,
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.untrackedCache=false",
        "-c",
        "core.filemode=true",
        "-c",
        "core.ignoreCase=false",
        "status",
        "--porcelain=v1",
        "--untracked-files=normal",
        "--ignored=matching",
        "--ignore-submodules=none",
        strict=True,
    ):
        raise Error("Staged, unstaged, untracked or ignored files remain. Inspect git status --ignored.")

    _check_revisions(path, env, refs)


def _check_revisions(path, env, refs):
    head = _git(path, env, "rev-parse", "--verify", "HEAD")
    published = set(refs.values())
    if head not in published:
        raise Error("HEAD has no matching revision on origin. Check for unpushed commits.")
    lines = _git(
        path,
        env,
        "for-each-ref",
        "--format=%(objectname)%09%(upstream:remoteref)%09%(HEAD)%09%(refname)",
        "refs/heads",
        "refs/tags",
        "refs/stash",
        "refs/remotes/origin",
        strict=True,
    )
    local, known = set(), {head}
    for line in lines.split("\n"):
        if not line:
            continue
        commit, upstream, current, ref = line.split("\t")
        if current == "*" and refs.get(upstream or ref) != head:
            raise Error("The checked-out branch does not match its branch on origin.")
        if commit in published:
            known.add(commit)
        elif not ref.startswith("refs/remotes/"):
            local.add(commit)
    # Older local tips may be included in newer published revisions. Only use
    # cached refs as evidence when the live origin still advertises their IDs.
    if local and _git(path, env, "rev-list", "-1", *local, "--not", *known, strict=True):
        raise Error("A local branch, tag or stash has commits that cannot be verified on origin.")


class ReviewFailure(Error):
    """Distinguish failed workspace checks without exposing paths or Git output."""

    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def _checkouts(root, repos):
    for worker in root.iterdir():
        if worker.is_symlink() or not worker.is_dir():
            raise ReviewFailure(
                "scratch", "Extra file or symbolic link at the top of the card scratch directory."
            )
        for path in worker.iterdir():
            if path.is_symlink() or not path.is_dir():
                raise ReviewFailure("scratch", "Extra file or symbolic link outside the card checkouts.")
            if name := repos.get(path.name):
                yield path, name
            elif any(path.iterdir()):
                raise ReviewFailure(
                    "scratch", "Files remain outside the card checkouts. Check every Worker’s .tmp folder."
                )


def evidence_name(run):
    return ".review-evidence-" + run["request"]


def _evidence_inventory(fd):
    """Count the selected files without opening them or descending into directories."""
    files = size = 0
    with os.scandir(fd) as entries:
        for entry in entries:
            info = entry.stat(follow_symlinks=False)
            if entry.name.lower() == ".git" or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise Error("Select only individual regular evidence files without links or Git metadata.")
            files += 1
            size += info.st_size
    if not files:
        raise Error("Remove the empty review evidence folder or add the selected files.")
    return files, size


def _save_evidence(store, run, folder):
    """Move only this review's selection, before the ordinary whole-card inventory."""
    root = folder.parent
    staged = folder / evidence_name(run)
    saved = root.with_name(root.name + ".evidence-" + run["request"])
    try:
        # A collector may have stopped between the atomic rename and the event commit.
        source = staged if _directory_exists(staged) else saved
        if source == saved and not _directory_exists(saved):
            return
        fd = os.open(source, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            before = os.fstat(fd)
            files, size = _evidence_inventory(fd)

            # Serialize collectors only for the move and its receipt. A later Git
            # failure must not roll back the location of already preserved files.
            with store.transaction() as tx:
                if tx.run(run["id"])["handled"] or tx.one(
                    "SELECT 1 FROM events WHERE card=? AND run=? AND kind='workspace.evidence'",
                    run["card"],
                    run["id"],
                ):
                    return
                current = source.lstat()
                if not os.path.samestat(before, current) or current.st_ctime_ns != before.st_ctime_ns:
                    raise Error("The review evidence folder changed. Recheck the selection.")
                if source == staged:
                    if _directory_exists(saved):
                        raise Error("Review evidence destination already exists. Keep both copies.")
                    os.fchmod(fd, 0o700)
                    staged.rename(saved)
                tx.event(
                    "workspace.evidence",
                    run["project"],
                    card=run["card"],
                    run=run["id"],
                    worker=run["worker"],
                    folder="cards/" + saved.name,
                    files=files,
                    size=size,
                )
        finally:
            os.close(fd)
    except OSError as exc:
        raise Error(
            "Could not save review evidence. Check the selection and scratch directory access."
        ) from exc


def verify_review(store, run, cfg, apps):
    """Check the current card at handoff, outside the scheduler's write transaction."""
    folder = directory(store, run)
    root = folder.parent
    repos = {r["name"].replace("/", "--"): r["name"] for r in cfg["resources"]}
    env = git_environment(store, root)
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1")
    try:
        if root.parent.parent.is_symlink():
            raise Error("Cannot verify a symbolic link as the project scratch directory.")
        if not run["handled"]:
            try:
                _save_evidence(store, run, folder)
            except Error as exc:
                raise ReviewFailure("selection", str(exc)) from exc
        repositories = {name for _, name in _checkouts(root, repos)}
        if not repositories:
            return
        identities = {
            r["name"]: selected_app(cfg, r, run["worker"])["slug"] + "[bot]" for r in cfg["resources"]
        }
        # App access is confined to live origin queries outside Worker-controlled Git config.
        origins = {}
        with cli_environment(apps.grants(cfg, run["worker"]), identities) as (auth, names):
            for name in sorted(repositories):
                remote_env = {**env, **auth, "GH_CONFIG_DIR": auth[names[name]]}
                refs = _git(store.root, remote_env, "ls-remote", "--heads", "--tags", repository(name))
                origins[name] = {
                    ref: sha for sha, ref in (line.split("\t") for line in refs.split("\n") if line)
                }
        # Inventory again after the network calls, including any late temporary files.
        for path, name in _checkouts(root, repos):
            if name not in origins:
                raise Error("The set of checkouts changed during verification. Recheck all Workers.")
            try:
                _check_checkout(path, env, repository(name), origins[name])
            except Error as exc:
                worker = path.parent.name
                label = worker if worker in cfg["workers"] else "Unknown Worker"
                raise ReviewFailure("checkout", f"{label} · {name} · {exc}") from exc
    except OSError as exc:
        raise Error("Could not inspect the entire card scratch directory. Check access.") from exc


@lru_cache(maxsize=512)
def _allocated(path, identity, minute):
    # du counts allocated blocks, includes hidden files, counts hard links
    # once and does not follow symlinks. Never return a partial total.
    result = subprocess.run(
        ["du", "-sk", str(path)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=30
    )
    return int(result.stdout.split(maxsplit=1)[0]) * 1024


def _usage(store, card, root):
    try:
        work = custom_root(root) if root else store.root / "work"
        parent = work / "cards"
        if work.is_symlink() or parent.is_symlink() or Path(card).name != card or card in {"", ".", ".."}:
            return None
        path = parent / card
        try:
            info = path.lstat()
        except FileNotFoundError:
            return 0
        if not stat.S_ISDIR(info.st_mode):
            return None
        # Always check for removal or replacement, even within a cache interval.
        identity = (info.st_dev, info.st_ino, info.st_ctime_ns)
        return _allocated(path, identity, int(time.monotonic() // 60))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def usage(store, project="", card=""):
    """Read bindings once, then measure outside SQLite and the main WebApp poll."""
    with store.transaction(read=True) as tx:
        rows = tx.all(
            """SELECT c.id, json_extract(o.settings,'$.root') AS root
               FROM cards c LEFT JOIN options o ON o.name='workspace-' || c.id
               WHERE c.deleted IS NULL AND (?='' OR c.project=?) AND (?='' OR c.id=?)""",
            project,
            project,
            card,
            tx.card_id(card),
        )
    return {row["id"]: _usage(store, row["id"], row["root"]) for row in rows}


def reclaimable_device(tx, card):
    """Match the actual card directory to a disk reading, even after a project edit."""
    value = card_root(tx, card)
    try:
        work = custom_root(value) if value else tx.root / "work"
        path = work / "cards" / card
        if work.is_symlink() or path.parent.is_symlink() or path.is_symlink() or not any(path.iterdir()):
            return None
        return str(path.stat().st_dev)
    except (Error, OSError):
        return None


def _remove(path):
    try:
        shutil.rmtree(path)
    except PermissionError:
        # Benchmarks and other tools can leave read-only copies of fixtures.
        # Unlinking needs access to their directories. Never change a file
        # (it may be hard-linked elsewhere) or follow a directory symlink.
        changed = False
        needed = stat.S_IWUSR | stat.S_IXUSR
        for _, _, _, fd in os.fwalk(path, follow_symlinks=False):
            info = os.fstat(fd)
            mode = stat.S_IMODE(info.st_mode)
            if info.st_uid == os.geteuid() and mode & needed != needed:
                os.fchmod(fd, mode | needed)
                changed = True
        if not changed:
            raise
        shutil.rmtree(path)


def _directory_exists(path):
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISDIR(mode):
        raise Error("Expected a directory without symbolic links.")
    return True


def _preserve(path, restart):
    """Move the entire card scratch directory on the same filesystem, including local Git history."""
    saved = path.with_name(f"{path.name}.restart-{restart['generation']}")
    if _directory_exists(path):
        if not any(path.iterdir()):
            path.rmdir()
        else:
            if _directory_exists(saved):
                raise Error("Restart directory already exists")
            path.rename(saved)
    # A previous attempt may have completed the rename before SQLite committed.
    if not _directory_exists(saved):
        return None

    names = {name.replace("/", "--"): name for name in restart["repositories"]}
    workers = []
    for worker in sorted(saved.iterdir()):
        if (
            not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,47}", worker.name)
            or worker.is_symlink()
            or not worker.is_dir()
        ):
            continue
        repos = [
            names.get(entry.name, entry.name)
            for entry in sorted(worker.iterdir())
            if re.fullmatch(r"[A-Za-z0-9-]+--[A-Za-z0-9_.-]+", entry.name)
            and not entry.is_symlink()
            and entry.is_dir()
        ]
        workers.append(worker.name + (" (" + ", ".join(repos) + ")" if repos else ""))
    location = f"Review cards/{saved.name} in the previous project scratch directory."
    return location + " " + ", ".join(workers) if workers else location


def clean(store):
    """Keep failed cleanups pending without stopping unrelated projects."""
    from .scheduler import incident

    with host.lock(store.root / "clean.lock"):
        with store.transaction(read=True) as tx:
            pending = tx.all("""SELECT * FROM cleanup c WHERE c.card IS NULL OR NOT EXISTS
                (SELECT 1 FROM runs r WHERE r.card=c.card AND r.handled=0)""")
            for record in pending:
                record["root"] = card_root(tx, record["card"]) if record["card"] else ""
                record["restart"] = tx.option("restart-" + record["card"]) if record["card"] else None
        for record in pending:
            notice = "cleanup-" + record["id"]
            try:
                # Normal closure queues cleanup without cancelling the card.
                # A collected turn may still have writers in its shell group.
                if record["card"]:
                    with store.transaction() as tx:
                        ollama_shell.check_cleanup(tx, record["project"], record["card"])
                work = custom_root(record["root"]) if record["root"] else store.root / "work"
                path = work / record["path"]
                expected = ("cards/" if record["card"] else "jobs/") + record["id"]
                if (
                    record["path"] != expected
                    or (record["card"] and record["card"] != record["id"])
                    or path.parent.parent != work
                    or path.name in {"", ".", ".."}
                    or work.is_symlink()
                    or path.parent.is_symlink()
                ):
                    raise Error("Unexpected scratch directory")
                recovery = None
                if record["restart"]:
                    recovery = _preserve(path, record["restart"])
                else:
                    try:
                        if path.is_symlink():
                            path.unlink()
                        else:
                            _remove(path)
                    except FileNotFoundError:
                        pass
                # A child may have disappeared during removal, or a late
                # writer may have recreated the folder. Only confirm absence.
                try:
                    path.lstat()
                except FileNotFoundError:
                    pass
                else:
                    raise Error("Scratch directory still exists after cleanup")
            except ollama_shell.BackgroundCommand:
                continue  # Keep the queued cleanup for the next pulse.
            except (OSError, Error) as exc:
                with store.transaction() as tx:
                    if not tx.option(notice):
                        tx.set_option(notice, True)
                        tx.event(
                            "workspace.cleanup_failed",
                            record["project"],
                            card=record["card"],
                            workspace=record["id"],
                            reason=type(exc).__name__,
                        )
                        if record["card"]:
                            incident(
                                tx,
                                {"project": record["project"], "card": record["card"]},
                                "Could not release the card scratch directory",
                            )
                        else:
                            incident(tx, None, "Could not release scratch directory " + record["id"])
                continue
            with store.transaction() as tx:
                tx.execute("DELETE FROM cleanup WHERE id=?", record["id"])
                tx.execute("DELETE FROM options WHERE name=?", notice)
                # Parking preserves the session and its location. Restart,
                # deletion and closure release the binding after cleanup.
                if record["root"] and not tx.one(
                    "SELECT 1 FROM cards WHERE id=? AND snapshot IS NOT NULL AND phase!='closed' AND deleted IS NULL",
                    record["card"],
                ):
                    tx.execute("DELETE FROM options WHERE name=?", "workspace-" + record["card"])
                if record["restart"]:
                    tx.execute("DELETE FROM options WHERE name=?", "restart-" + record["card"])
                if recovery:
                    tx.event("workspace.saved", record["project"], card=record["card"], message=recovery)
                else:
                    tx.event("workspace.cleaned", record["project"], card=record["card"])
