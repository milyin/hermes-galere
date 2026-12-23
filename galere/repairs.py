"""Local Repair Service notebook. Keep candidate execution isolated from the host."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from contextlib import ExitStack, contextmanager
from pathlib import Path

from . import VERSION, activation, forum, host
from .projects import public
from .store import Error, encode

INCLUDE = (
    "__init__.py",
    "plugin.yaml",
    "galere",
    "desktop",
    "dashboard",
    "ui",
    "tests",
    "docs",
    "scripts",
    "ruff.toml",
    "README.md",
    "README.ru.md",
    "README.fr.md",
    "DESIGN.md",
    ".gitignore",
    "requirements-dev.txt",
    "LICENSE",
)


def _git(folder, *args, raw=False):
    env = host.environment(None, worker=True)
    env.update(
        HOME="/dev/null", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0"
    )
    result = subprocess.run(
        [
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "user.name=Galère Repair",
            "-c",
            "user.email=repair@localhost",
            *args,
        ],
        cwd=folder,
        env=env,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=90 if args[0] == "fetch" else 30,
    )
    if result.returncode:
        raise Error("Could not " + args[0] + " the repair candidate")
    # Keep trailing whitespace from the final context line in a patch.
    if raw:
        return result.stdout
    return result.stdout.decode(errors="replace").removesuffix("\n")


def _field(data, key, limit=4000):
    text = data.get(key)
    if not isinstance(text, str) or not text.strip() or len(text) > limit:
        raise Error("Supply a concise " + key)
    return public(text.strip())


def _commit(path, message):
    _git(path, "add", "-A")
    _git(path, "commit", "-m", message)
    return _git(path, "rev-parse", "HEAD")


def _require_current(package):
    # A running Staff turn can still have the previous module in memory while
    # the installed files already belong to a newer build of the same version.
    if not activation.LOADED_BUILD or not activation._verify_files(activation.LOADED_BUILD, package):
        raise Error(
            "The repair source differs from the running Galère build. Wait for the next scheduler "
            "check and run hermes galere-check --refresh-staff before retrying."
        )


@contextmanager
def _record(store, patch=None):
    """Keep a new patch only when the matching notebook entry commits."""
    with ExitStack() as abort:
        if patch:
            path, text = patch
            with path.open("x", encoding="utf-8") as out:
                abort.callback(path.unlink, missing_ok=True)
                out.write(text)
        with store.transaction("RepairService") as tx:
            yield tx
            # The installer can replace the source while Git is running or
            # while we are waiting for the database. Check again at commit.
            _require_current(host.PACKAGE)
        abort.pop_all()


def _installed(candidate):
    def ignored(path, names):
        return {
            name
            for name in names
            if name in {"__pycache__", "node_modules", ".git", ".pytest_cache"}
            or (Path(path) / name).is_symlink()
        }

    for name in INCLUDE:
        source = host.PACKAGE / name
        if source.is_symlink() or not source.exists():
            continue
        if source.is_dir():
            shutil.copytree(source, candidate / name, ignore=ignored)
        else:
            shutil.copy2(source, candidate / name)
    _require_current(candidate)
    _git(candidate, "init", "-q", "-b", "repair")
    return _commit(candidate, "Installed Galère " + VERSION)


def prepare(store, data):
    _require_current(host.PACKAGE)
    key, title = store.ident(), _field(data, "title", 200)
    project = data.get("project", "")
    directory = store.root / "repairs" / key
    candidate = directory / "candidate"
    candidate.mkdir(parents=True, mode=0o700)
    try:
        details = {"path": str(candidate), "build": activation.LOADED_BUILD}
        source = data.get("source", "galere")
        if source == "hermes-agent":
            from . import upstream

            details.update(upstream.checkout(store, project, candidate))
        elif source == "galere":
            details["baseline"] = _installed(candidate)
        else:
            raise Error("Choose galere or hermes-agent as the repair source")
        with _record(store) as tx:
            if project:
                tx.project(project)
            tx.execute(
                "INSERT INTO repairs VALUES(?,?,?,?,?,?,?,?)",
                key,
                project,
                tx.at,
                title,
                "investigating",
                VERSION,
                encode(details),
                "[]",
            )
            tx.event("repair.prepared", project, repair=key, version=VERSION)
        return {"id": key, **details}
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def repair(store, action, data):
    if action == "prepare":
        return prepare(store, data)
    with host.lock(store.root / "repairs.lock"):
        _require_current(host.PACKAGE)
        with store.transaction(read=True) as tx:
            record = tx.one("SELECT * FROM repairs WHERE id=?", data["id"])
        if not record:
            raise Error("Unknown repair")
        key, details = record["id"], record["details"]
        publication = None
        if action == "upstream.review":
            from . import upstream

            return upstream.review(store, record, data)
        if action in ("propose", "candidate"):
            if record["status"] != "investigating":
                raise Error("Prepare a new candidate for an adaptation")
            if details.get("build") != activation.LOADED_BUILD or record["version"] != VERSION:
                raise Error("Galère changed since this investigation. Prepare a new candidate on this build.")
            path = store.root / "repairs" / key / "candidate"
            if (
                path.resolve() != path.absolute()
                or not (path / ".git").is_dir()
                or (path / ".git").is_symlink()
            ):
                raise Error("Repair directory changed")
            if action == "candidate":
                from . import candidate

                command = _field(data, "command", 32000)
                with _record(store) as tx:
                    digest = hashlib.sha256(command.encode()).hexdigest()
                    tx.event(
                        "repair.command",
                        record["project"],
                        repair=key,
                        command=digest,
                        build=activation.LOADED_BUILD,
                    )
                result = candidate.run(path, command)
                with _record(store) as tx:
                    tx.event(
                        "repair.command_finished",
                        record["project"],
                        repair=key,
                        command=digest,
                        exit=result["exit"],
                    )
                return result
            details.update({k: _field(data, k) for k in ("diagnosis", "test", "before", "after", "rollback")})
            if details["before"] == details["after"]:
                raise Error("Record distinct failing and passing observations")
            _git(path, "add", "-A")
            patch = _git(path, "diff", "--cached", "--no-ext-diff", "--no-textconv", details["baseline"])
            if not patch or len(patch) > 2000000 or "Binary files " in patch or "mode 120000" in patch:
                raise Error("Provide a non-empty, reviewable text patch")
            public(patch)
            if _git(path, "diff", "--cached", "--name-only"):
                _commit(path, record["title"])
            details["revision"] = _git(path, "rev-parse", "HEAD")
            proposal = path.parent / "repair.patch"
            publication = (proposal, patch + "\n")
            details["patch"] = str(proposal)
            status = "proposed"
        elif action == "retain":
            details["assessment"] = _field(data, "assessment")
            status = "retained"
        else:
            raise Error("Unknown repair action")
        with _record(store, publication) as tx:
            history = record["history"] + [
                dict(
                    at=tx.at,
                    version=VERSION,
                    build=activation.LOADED_BUILD,
                    status=status,
                    assessment=details.get("assessment"),
                )
            ]
            tx.execute(
                "UPDATE repairs SET status=?,details=?,history=? WHERE id=?",
                status,
                encode(details),
                encode(history),
                key,
            )
            if status == "proposed":
                forum.automatic(
                    tx,
                    "proposal-" + key,
                    "Review local patch · " + record["title"],
                    "I've prepared a local patch for review. Open the repair record for the test results "
                    "and rollback instructions. The installed code is unchanged.\n\n" + details["diagnosis"],
                    forum.OPERATOR,
                    author="RepairService",
                    project=record["project"],
                    repair=key,
                )
            else:
                forum.resolved(tx, "upstream-" + key, "The patch was retained. Publication cancelled.")
                forum.resolved(
                    tx, "proposal-" + key, "The patch was retained for reference. See the repair record."
                )
            tx.event("repair." + status, record["project"], repair=key, version=VERSION)
        return details
