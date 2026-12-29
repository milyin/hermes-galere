"""Local Repair Service notebook. Prepare separate checkouts and record tested patches."""

from __future__ import annotations

import re
import shutil
import subprocess
from contextlib import ExitStack, contextmanager
from pathlib import Path

from . import VERSION, activation, forum, host
from .prompt_templates import FollowUp, installed
from .safe_text import public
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
    "AGENTS.md",
    "README.md",
    "README.ru.md",
    "README.fr.md",
    "DESIGN.md",
    ".gitignore",
    "requirements-dev.txt",
    "LICENSE",
)


def _git(folder, *args, raw=False, patch=None, index=None):
    env = host.environment(None, worker=True)
    env.update(
        HOME="/dev/null",
        GIT_CEILING_DIRECTORIES=str(Path(folder).absolute().parent),
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_TERMINAL_PROMPT="0",
    )
    if index is not None:
        env["GIT_INDEX_FILE"] = str(index)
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
        stdin=subprocess.DEVNULL if patch is None else None,
        input=patch,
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
        raise FollowUp("repair_refresh", "The repair source differs from the running Galère build.")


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


def saved_patch(store, record):
    """Reconstruct exactly the recorded text, ignoring later candidate edits."""
    path = store.root / "repairs" / record["id"] / "candidate"
    patch = path.parent / "repair.patch"
    if (
        path.resolve() != path.absolute()
        or not (path / ".git").is_dir()
        or (path / ".git").is_symlink()
        or patch.is_symlink()
    ):
        raise Error("Repair directory changed")
    details = record["details"]
    base, revision = details["baseline"], details["revision"]
    if not all(isinstance(v, str) and re.fullmatch("[0-9a-f]{40}", v) for v in (base, revision)):
        raise Error("Invalid repair revision")
    diff = _git(
        path, "--no-replace-objects", "diff", "--no-ext-diff", "--no-textconv", base, revision, raw=True
    )
    if not diff or not patch.is_file() or diff != patch.read_bytes():
        raise FollowUp("repair_private")
    public(diff.decode())
    return path, diff


def transition(tx, record, status, assessment=None, *, build=None, **fields):
    """Keep the original patch, evidence and publication links through every decision."""
    key, details = record["id"], record["details"]
    details.update(fields)
    if assessment:
        details["assessment"] = assessment
    record["status"] = status
    entry = dict(
        at=tx.at,
        version=VERSION,
        build=build or activation.LOADED_BUILD,
        revision=details.get("review_revision") or details.get("base_revision"),
        status=status,
        assessment=assessment,
    )
    record["history"].append(entry)
    tx.execute(
        "UPDATE repairs SET status=?,details=?,history=? WHERE id=?",
        status,
        encode(details),
        encode(record["history"]),
        key,
    )
    if status != "proposed":
        forum.resolved(tx, "proposal-" + key, assessment)
    tx.event("repair." + status, record["project"], repair=key, build=entry["build"], version=VERSION)
    if status in ("closed", "postponed", "superseded"):
        for draft in tx.all(
            """SELECT * FROM repairs WHERE status='investigating'
            AND json_extract(details,'$.replaces')=? AND id<>?""",
            key,
            fields.get("replaced_by", ""),
        ):
            transition(tx, draft, "retained", "Test checkout for " + key + ". " + assessment)


def predecessor(tx, key, topic=None):
    row = tx.one("SELECT * FROM repairs WHERE id=?", key)
    if not row or row["details"].get("repository"):
        raise FollowUp("repair_notebook")
    if row["status"] == "reassessing":
        return row
    if (
        row["status"] == "postponed"
        and topic
        and tx.one(
            """SELECT 1 FROM forum_posts p JOIN forum_topics t ON t.id=p.topic
        JOIN forum_deliveries d ON d.post=p.seq WHERE t.id=? AND t.closed IS NULL
        AND d.member='RepairService' AND p.author<>'RepairService' AND p.at>?
        AND (t.project='' OR ?='' OR t.project=?)""",
            topic,
            row["history"][-1]["at"],
            row["project"],
            row["project"],
        )
    ):
        return row
    raise FollowUp("repair_incident")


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
            from .patches import head

            details["base_revision"] = head()
            details["baseline"] = _installed(candidate)
        else:
            raise Error("Choose galere or hermes-agent as the repair source")
        with _record(store) as tx:
            if "replaces" in data:
                if source != "galere":
                    raise Error("Only Galère repairs can replace an earlier local patch.")
                old = predecessor(tx, data["replaces"], data.get("topic"))
                if project and old["project"] and project != old["project"]:
                    raise FollowUp("repair_original")
                project = project or old["project"]
                details["replaces"] = old["id"]
                if old["status"] == "postponed":
                    details["incident"] = data["topic"]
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


class RetainedRepair(FollowUp):
    """A failed automatic installation consumes the candidate, not its predecessor."""

    def __init__(self, record, cause):
        self.replaces = record["details"].get("replaces")
        self.cause = cause
        fact = cause.fact if isinstance(cause, FollowUp) else str(cause)
        super().__init__(
            "repair_retry_replacement" if self.replaces else "repair_retry_install",
            f"{fact} Candidate {record['id']} was retained for reference.",
        )

    def installation_instruction(self, texts):
        values = {"replaces": self.replaces} if self.replaces else {}
        retry = installed(texts, self.key, **values)
        if isinstance(self.cause, FollowUp):
            return self.cause.installation_instruction(texts) + " " + retry
        return retry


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
        if action == "propose":
            from . import patches

            if record["status"] != "investigating":
                raise FollowUp("repair_adapt")
            if (
                details.get("build") != activation.LOADED_BUILD
                or record["version"] != VERSION
                or (not details.get("repository") and details["base_revision"] != patches.head())
            ):
                raise FollowUp("repair_candidate", "Galère changed since this investigation.")
            if type(data.get("install", False)) is not bool:
                raise Error("Use true or false for install.")
            automatic = bool(details.get("replaces") or data.get("install"))
            if automatic and details.get("repository"):
                raise Error("A Hermes Agent patch cannot be installed by Galère.")
            if details.get("replaces"):
                with store.transaction(read=True) as tx:
                    predecessor(tx, details["replaces"], details.get("incident"))
            path = store.root / "repairs" / key / "candidate"
            if (
                path.resolve() != path.absolute()
                or not (path / ".git").is_dir()
                or (path / ".git").is_symlink()
            ):
                raise Error("Repair directory changed")
            details.update({k: _field(data, k) for k in ("diagnosis", "test", "before", "after", "rollback")})
            if details["before"] == details["after"]:
                raise FollowUp("repair_evidence")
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
        elif action == "assess":
            from . import patches

            decision = data.get("decision")
            if (
                record["status"] != "reassessing"
                or details.get("repository")
                or details.get("review_revision") != patches.head()
                or decision not in ("closed", "postponed")
            ):
                raise FollowUp("repair_decision")
            with _record(store) as tx:
                transition(tx, record, decision, _field(data, "assessment"))
            return details
        elif action == "retain":
            if record["status"] not in ("investigating", "proposed", "retained") or details.get(
                "applied_build"
            ):
                raise FollowUp("repair_assess")
            details["assessment"] = _field(data, "assessment")
            status = "retained"
        else:
            raise Error("Unknown repair action")
        with _record(store, publication) as tx:
            transition(tx, record, status, details.get("assessment"))
            if status == "proposed" and not automatic:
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
            elif status == "retained":
                forum.resolved(tx, "upstream-" + key, "The patch was retained. Publication cancelled.")
        if status == "proposed" and automatic:
            from .plugin_repair import apply_local

            try:
                apply_local(store, record, automatic=True)
            except (Error, OSError, subprocess.SubprocessError) as exc:
                with store.transaction("RepairService") as tx:
                    saved = tx.one("SELECT * FROM repairs WHERE id=? AND status='proposed'", key)
                    if saved:
                        transition(
                            tx, saved, "retained", "Automatic installation failed. Saved for reference."
                        )
                if saved:
                    # OS and subprocess exceptions can contain private paths or command arguments.
                    cause = exc if isinstance(exc, Error) else Error("Automatic installation failed.")
                    raise RetainedRepair(saved, cause) from exc
                raise
        return details
