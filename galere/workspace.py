"""A disposable scheduled workspace or one persistent workspace per card and Worker."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile

from . import host
from .github import git_auth, worker_environment
from .store import Error


def directory(store, run):
    root = store.root / "work"
    if run["card"]:
        return root / "cards" / run["card"] / run["worker"]
    return root / "jobs" / run["id"]


def _git(cwd, env, *args):
    try:
        result = subprocess.run(
            ["git", *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=300
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Error("Workspace Git process failed. Check Git availability and connectivity.") from exc
    if result.returncode:
        raise Error(
            "Workspace Git " + args[0] + " failed. Check the target branch and GitHub App permissions."
        )
    return result.stdout.decode(errors="replace").strip()


def repository(name):
    return "https://github.com/" + name + ".git"


def prepare(store, run, grants, *, remote=repository, refresh=True):
    folder = directory(store, run)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    env = host.environment(host.home(store), worker=True)
    env.update(
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CEILING_DIRECTORIES=str(folder.parent),
        GH_CONFIG_DIR=str(folder / ".gh"),
    )
    auth, names = worker_environment(grants)
    env.update(auth)
    directories = []
    for repo in run["context"]["project"]["repositories"]:
        name = repo["name"]
        identity = run["config"]["identity"][name]
        dest = folder / name.replace("/", "--")
        auth_env = {**env, **git_auth(grants[name])}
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
                name=name,
                branch=repo["branch"],
                directory=dest.name,
                token_variable=names[name],
                actor=identity,
            )
        )
    return folder, env, directories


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


def clean(store):
    """Keep failed cleanups pending without stopping unrelated projects."""
    from .scheduler import incident

    with host.lock(store.root / "clean.lock"):
        with store.transaction(read=True) as tx:
            pending = tx.all("""SELECT * FROM cleanup c WHERE c.card IS NULL OR NOT EXISTS
                (SELECT 1 FROM runs r WHERE r.card=c.card AND r.handled=0)""")
        for record in pending:
            work = store.root / "work"
            path = work / record["path"]
            notice = "cleanup-" + record["id"]
            try:
                expected = ("cards/" if record["card"] else "jobs/") + record["id"]
                if (
                    record["path"] != expected
                    or path.parent.parent != work
                    or path.name in {"", ".", ".."}
                    or work.is_symlink()
                    or path.parent.is_symlink()
                ):
                    raise Error("Unexpected workspace path")
                if path.is_symlink():
                    path.unlink()
                else:
                    try:
                        _remove(path)
                    except FileNotFoundError:
                        if path.exists():
                            raise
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
                        incident(tx, None, "Could not release workspace " + record["id"])
                continue
            with store.transaction() as tx:
                tx.execute("DELETE FROM cleanup WHERE id=?", record["id"])
                tx.execute("DELETE FROM options WHERE name=?", notice)
                tx.event("workspace.cleaned", record["project"], card=record["card"])
