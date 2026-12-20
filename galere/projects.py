"""A separate Git history for each project's settings and Worker notes."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

from . import diagnostics, host, migration, pipelines, steps
from .config import App, BackupSource, Project
from .logs import ENCODED_KEY
from .scheduler import set_jobs
from .store import Error, encode

DOCUMENT_LIMIT = 2_000_000
MEMORY_LIMIT = 256_000
_SECRET = re.compile(
    r"-----BEGIN [\w ]*PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|(?<![a-z0-9])sk-)[A-Za-z0-9_-]{18,}"
    r"|https?://[^/\s]+:[^/\s]+@",
    re.I,
)


def public(text):
    if _SECRET.search(text) or ENCODED_KEY.search(text):
        raise Error(
            "This looks like a credential. Remove it before saving. For GitHub keys use Import .pem in GitHub access."
        )
    return text


def document_text(cfg):
    text = json.dumps(cfg, indent=2, ensure_ascii=False) + "\n"
    if len(text.encode()) > DOCUMENT_LIMIT:
        raise Error("Reduce project settings below 2 MB to keep backups restorable")
    return public(text)


def _write(path, text):
    public(text)
    if path.is_symlink() or path.parent.is_symlink():
        raise Error("Refusing to follow a link in the configuration tree")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    if tmp.is_symlink():
        raise Error("Unexpected link in project Git")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


class History:
    def __init__(self, store, project):
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", project):
            raise Error("Invalid project identifier")
        self.store = store
        self.id = project
        self.path = store.root / "projects" / project / "configuration"
        self.mutex = self.path.parent / "edit.lock"

    def git(self, *args, env=None, check=True):
        base = host.environment(host.home(self.store), worker=True)
        stamp = f"@{int(self.store.now())} +0000"
        base.update(
            GIT_TERMINAL_PROMPT="0",
            GIT_CONFIG_GLOBAL="/dev/null",
            GIT_CONFIG_NOSYSTEM="1",
            GIT_AUTHOR_DATE=stamp,
            GIT_COMMITTER_DATE=stamp,
        )
        base.update(env or {})
        try:
            proc = subprocess.run(
                [
                    "git",
                    "-c",
                    "user.name=Galère",
                    "-c",
                    "user.email=galere@localhost",
                    "-c",
                    "core.hooksPath=/dev/null",
                    *args,
                ],
                env=base,
                cwd=self.path,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                text=True,
                errors="replace",
                timeout=45,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Error("Check Git and access to the configuration repository") from exc
        if proc.returncode:
            if check:
                raise Error(
                    "Configuration Git " + args[0] + " failed. Check access, branch and working tree."
                )
            return None
        return proc.stdout.strip()

    def init(self):
        self.path.mkdir(mode=0o700, parents=True, exist_ok=False)
        self.git("init", "--quiet", "-b", "galere-active")

    def commit(self, file, text, summary):
        _write(self.path / file, text)
        self.git("add", "--", file)
        if self.git("diff", "--cached", "--quiet", "--", file, check=False) is None:
            self.git("commit", "-q", "-m", summary, "--", file)
        return self.git("rev-parse", "HEAD")

    def config(self, cfg):
        return self.commit("project.json", document_text(cfg), "Update project settings")

    def document(self):
        path = self.path / "project.json"
        if path.is_symlink() or not path.is_file() or path.stat().st_size > DOCUMENT_LIMIT:
            raise Error("Missing or invalid project.json")
        try:
            return Project.parse(json.loads(public(path.read_text(encoding="utf-8"))))
        except (ValueError, UnicodeError) as exc:
            raise Error("Invalid project.json. Check the project document before syncing.") from exc

    def normalized_revision(self, cfg):
        raw = json.loads((self.path / "project.json").read_text(encoding="utf-8"))
        return self.config(cfg) if raw.get("version", 1) in (1, 2) else self.git("rev-parse", "HEAD")

    def memory(self, worker):
        if not re.fullmatch("[a-zA-Z][a-zA-Z0-9_-]{0,47}", worker):
            raise Error("Invalid Worker name")
        file = self.path / "memory" / (worker + ".md")
        if file.parent.is_symlink() or file.is_symlink():
            raise Error("Unexpected link in project memory")
        return file.read_text(encoding="utf-8") if file.is_file() else ""

    def validate_tree(self, ref):
        files = self.git("ls-tree", "-rl", ref).splitlines()
        if len(files) > 500:
            raise Error("Configuration repository contains too many files")
        for line in files:
            fields, _, filename = line.partition("\t")
            mode, _, _, size = fields.split()
            if (
                mode != "100644"
                or int(size) > DOCUMENT_LIMIT
                or not re.fullmatch(
                    r"project.json|memory/[a-zA-Z][a-zA-Z0-9_-]{0,47}\.md|README(?:\.md)?|LICENSE(?:\.md)?",
                    filename,
                )
            ):
                raise Error(
                    "Use a dedicated configuration repository with only project.json, memory, README and LICENSE"
                )
            if filename.startswith("memory/"):
                if int(size) > MEMORY_LIMIT:
                    raise Error("Reduce this Worker's memory below 256 KB")
                public(self.git("show", ref + ":" + filename))


class Projects:
    def __init__(self, store, remote=None, *, verify=None):
        self.store = store
        self.remote = remote
        self.verify = verify
        self._upgrade()

    def _upgrade(self):
        with self.store.transaction(read=True) as tx:
            pending = tx.all("""SELECT id FROM projects WHERE removed IS NULL
                             AND coalesce(json_extract(config,'$.version'),1) IN (1,2)""")
        for record in pending:
            project = record["id"]
            try:
                self._migrate(project)
            except (Error, OSError, ValueError, KeyError, TypeError, IndexError) as exc:
                # A damaged configuration must not block other projects or lose
                # a supervisor's completion. Retry from Git on the next startup.
                problem = (
                    str(exc)[:500]
                    if isinstance(exc, Error)
                    else "Check the saved configuration and local Git permissions."
                )
                with self.store.transaction("upgrade") as tx:
                    current = tx.one("SELECT * FROM projects WHERE id=? AND removed IS NULL", project)
                    if not current or current["config"].get("version") == 3:
                        continue
                    key = "migration-" + project
                    if not tx.one("SELECT 1 FROM notices WHERE id=? AND resolved IS NULL", key):
                        tx.event("config.migration_failed", project, reason=problem)
                    tx.execute("UPDATE projects SET paused=1 WHERE id=?", project)
                    set_jobs(tx, project, {})
                    tx.notice(key, "configuration", "Pipeline upgrade paused. " + problem, project=project)

    def _migrate(self, project):
        history = History(self.store, project)
        with host.lock(history.mutex):
            with self.store.transaction(read=True) as tx:
                previous = tx.project(project)
            old = previous["config"]
            if old.get("version") == 3:
                return
            cfg = Project.parse(old)
            if history.document() != cfg:
                raise Error(
                    "Project settings differ from local Git. Reconcile project.json before migration."
                )
            revision = history.commit(
                "project.json", document_text(cfg), "Store reusable Worker steps and their choices"
            )
            with self.store.transaction("upgrade") as tx:
                if tx.project(project)["revision"] != previous["revision"]:
                    raise Error("Settings changed during upgrade. Retry the upgrade.")
                # V2 cards already carry a complete captured graph and their
                # runs have a concrete reply contract. Preserve both verbatim.
                if old.get("version", 1) == 1:
                    migration.migrate_cards(tx, project, old, cfg)
                # Change the next starting point, never the active cursor or historical graph.
                for source, target in pipelines.default_renames(pipelines.legacy(old)["pipelines"]).items():
                    tx.execute(
                        "UPDATE cards SET pipeline=? WHERE project=? AND pipeline=? AND deleted IS NULL",
                        target,
                        project,
                        source,
                    )
                tx.execute(
                    "UPDATE projects SET config=?,revision=? WHERE id=?", encode(cfg), revision, project
                )
                set_jobs(tx, project, cfg["schedules"])
                tx.clear("migration-" + project)
                tx.event("config.migrated", project, revision=revision, previous=previous["revision"])

    @staticmethod
    def _require_migrated(saved):
        if saved["config"].get("version") != 3:
            raise Error(
                "The project is paused during its pipeline upgrade. Review the upgrade notice in Galère."
            )

    def create(self, raw, *, paused=True):
        cfg = Project.parse(raw)
        public(encode(cfg))
        history = History(self.store, self.store.ident())
        history.path.parent.mkdir(parents=True, mode=0o700, exist_ok=False)
        try:
            with host.lock(history.mutex):
                history.init()
                rev = history.config(cfg)
                self._insert(history.id, cfg, rev, paused)
        except Exception:
            shutil.rmtree(history.path.parent, ignore_errors=True)
            raise
        return history.id

    def _insert(self, project, cfg, rev, paused):
        with self.store.transaction("operator") as tx:
            tx.execute(
                "INSERT INTO projects(id,config,revision,paused,created) VALUES(?,?,?,?,?)",
                project,
                encode(cfg),
                rev,
                int(paused),
                tx.at,
            )
            set_jobs(tx, project, cfg["schedules"])
            tx.event("project.created", project, revision=rev)

    def _activate(self, project, cfg, rev, actor, renames=None):
        with self.store.transaction(actor) as tx:
            previous = tx.project(project)["config"]["pipelines"]
            # A card may have arrived after Git validation. Check its next
            # start in the same transaction that activates the config. Only
            # an explicit local rename can move it to a different pipeline.
            affected = {
                name
                for name, old in previous.items()
                if name not in (renames or {})
                and (
                    name not in cfg["pipelines"]
                    or old.get("input", "task") != cfg["pipelines"][name].get("input", "task")
                )
            }
            if affected:
                for row in tx.all(
                    """SELECT DISTINCT pipeline FROM cards WHERE project=?
                         AND deleted IS NULL AND phase!='closed'""",
                    project,
                ):
                    if row["pipeline"] in affected:
                        raise Error(
                            f"Pipeline {row['pipeline']} still has open cards. "
                            "Keep its input type and rename it in Pipelines, or reassign those cards first."
                        )
            # Sources and destinations are disjoint, so no card can move twice.
            for previous, name in (renames or {}).items():
                # This column chooses the next start. Captured state, events
                # and the names of previously executed steps remain immutable.
                changed = tx.execute(
                    "UPDATE cards SET pipeline=? WHERE project=? AND pipeline=? AND deleted IS NULL",
                    name,
                    project,
                    previous,
                ).rowcount
                tx.event(
                    "pipeline.renamed",
                    project,
                    previous=previous,
                    pipeline=name,
                    cards=changed,
                )
            tx.execute("UPDATE projects SET config=?,revision=? WHERE id=?", encode(cfg), rev, project)
            set_jobs(tx, project, cfg["schedules"])
            tx.event("config.updated", project, revision=rev)

    def save(self, project, raw, revision, actor="operator", *, rename_pipeline=None, rename_pipelines=None):
        cfg = Project.parse(raw)
        history = History(self.store, project)
        with host.lock(history.mutex):
            with self.store.transaction(read=True) as tx:
                saved = tx.project(project)
                self._require_migrated(saved)
                if saved["revision"] != revision:
                    raise Error("Settings changed while you were editing. Reload before saving.")
                steps.check_edit(saved["config"], cfg)
                old = saved["config"]["pipelines"]
                new = cfg["pipelines"]
                if rename_pipeline is not None:
                    if (
                        rename_pipelines is not None
                        or not isinstance(rename_pipeline, dict)
                        or set(rename_pipeline) != {"from", "to"}
                        or not all(isinstance(k, str) for k in rename_pipeline.values())
                        or old.keys() - new.keys() != {rename_pipeline["from"]}
                        or new.keys() - old.keys() != {rename_pipeline["to"]}
                    ):
                        raise Error("Rename one pipeline at a time or supply rename_pipelines.")
                    rename_pipelines = {rename_pipeline["from"]: rename_pipeline["to"]}
                # A diagram save can also add copies or remove unused pipelines.
                # Only explicitly renamed entries change the next start of a card.
                if rename_pipelines is not None and (
                    not isinstance(rename_pipelines, dict)
                    or not all(
                        isinstance(target, str)
                        and source in old
                        and source not in new
                        and target in new
                        and target not in old
                        and old[source].get("input", "task") == new[target].get("input", "task")
                        for source, target in rename_pipelines.items()
                    )
                    or len(set(rename_pipelines.values())) != len(rename_pipelines)
                ):
                    raise Error("Rename each removed pipeline to a distinct new name and preserve its input.")
            if self.verify:
                document_text(cfg)
                self.verify(project, saved["config"], cfg, actor)
            diagnostics.step("Save settings to local Git")
            before = history.git("rev-parse", "HEAD")
            try:
                rev = history.config(cfg)
                self._activate(project, cfg, rev, actor, rename_pipelines)
            except Exception:
                # A subsequent sync must never push a rejected diagram. HEAD
                # can include Worker notes newer than the active config revision.
                # Roll back only our document, preserving unrelated staged work.
                if history.git("rev-parse", "HEAD") != before:
                    history.git("reset", "--soft", before)
                history.git("restore", "--source", before, "--staged", "--worktree", "--", "project.json")
                raise
        return rev

    def remember(self, project, worker, note, *, replace=False, expected=None):
        history = History(self.store, project)
        with host.lock(history.mutex):
            with self.store.transaction(read=True) as tx:
                tx.project(project)
            existing = history.memory(worker)
            if expected is not None and existing != expected:
                raise Error(
                    "This Worker’s notes changed while you were editing. Copy your changes, then reopen memory to review the latest notes."
                )
            if note.strip() in existing and not replace:
                return
            value = note if replace else existing.rstrip() + "\n\n" + note.strip() + "\n"
            if len(value.encode()) > MEMORY_LIMIT:
                raise Error("Reduce this Worker's memory below 256 KB")
            rev = history.commit(
                "memory/" + worker + ".md", value.lstrip(), f"Record {worker} project memory"
            )
            with self.store.transaction("operator" if replace else worker) as tx:
                tx.event("memory.updated", project, worker=worker, revision=rev, length=len(value))

    def pause(self, project, paused, *, revision=None, require_scheduler=False):
        with self.store.transaction("operator") as tx:
            saved = tx.project(project)
            self._require_migrated(saved)
            if revision is not None and (saved["revision"] != revision or not saved["paused"]):
                raise Error("Project settings or status changed. Review them before starting.")
            if require_scheduler and not tx.option("cron", {}).get("enabled"):
                raise Error("The shared scheduler was disabled during startup. Review it before starting.")
            cfg = saved["config"]
            tx.execute("UPDATE projects SET paused=? WHERE id=?", int(paused), project)
            if not paused:
                # Do not charge a paused project with missed runs or catch it up.
                tx.execute("DELETE FROM schedules WHERE project=?", project)
                set_jobs(tx, project, cfg["schedules"])
            tx.event("project.paused" if paused else "project.resumed", project)

    def restore(self, raw):
        if not raw.get("backup"):
            raise Error("Specify the configuration repository and backup branch")
        backup = BackupSource.parse(raw["backup"])
        alias = backup["app"]
        app = App.parse(raw.get("apps", {}).get(alias))
        cfg = {"apps": {alias: app}}
        diagnostics.step("Check backup repository access")
        url, env = self.remote(cfg, backup)
        history = History(self.store, self.store.ident())
        history.path.parent.mkdir(parents=True, mode=0o700, exist_ok=False)
        try:
            with host.lock(history.mutex):
                history.init()
                diagnostics.step("Fetch the backup branch")
                history.git("fetch", "--no-tags", url, "refs/heads/" + backup["backup"], env=env)
                diagnostics.step("Validate and restore the paused project")
                history.validate_tree("FETCH_HEAD")
                history.git("reset", "--hard", "FETCH_HEAD")
                saved = history.document()
                expected = saved["backup"]
                if (
                    not expected
                    or expected["name"].casefold() != backup["name"].casefold()
                    or expected["backup"] != backup["backup"]
                ):
                    raise Error("The backup belongs to a different configuration source")
                self._insert(history.id, saved, history.normalized_revision(saved), True)
        except Exception:
            shutil.rmtree(history.path.parent, ignore_errors=True)
            raise
        return history.id

    def sync(self, project):
        history = History(self.store, project)
        message = ""
        with host.lock(history.mutex):
            with self.store.transaction(read=True) as tx:
                current = tx.project(project)
                self._require_migrated(current)
            cfg = current["config"]
            backup = cfg["backup"]
            if not backup:
                raise Error("Configure a remote first")
            try:
                url, env = self.remote(cfg, backup)
                backup_ref = "HEAD:refs/heads/" + backup["backup"]
                diagnostics.step("Push the local backup branch")
                # Never pull from or force-push over a backup branch.
                history.git("push", url, backup_ref, env=env)
                diagnostics.step("Fetch and validate the upstream base")
                history.git("fetch", "--no-tags", url, "refs/heads/" + backup["branch"], env=env)
                history.validate_tree("FETCH_HEAD")
                diagnostics.step("Merge compatible settings")
                before = history.git("rev-parse", "HEAD")
                try:
                    if (
                        history.git(
                            "merge", "--allow-unrelated-histories", "--no-edit", "FETCH_HEAD", check=False
                        )
                        is None
                    ):
                        raise Error(
                            "Merge conflict on " + backup["branch"] + ". Local settings remain active."
                        )
                    merged = history.document()
                    if merged["backup"] != backup or merged["apps"] != cfg["apps"]:
                        raise Error("Change App or backup settings locally before merging")
                    steps.check_edit(cfg, merged)
                    rev = history.normalized_revision(merged)
                    if rev != before:
                        if self.verify:
                            self.verify(project, cfg, merged, "Git")
                        self._activate(project, merged, rev, "Git")
                except Exception:
                    history.git("reset", "--hard", before)
                    raise
                if rev != before:
                    history.git("push", url, backup_ref, env=env)
            except (OSError, Error) as exc:
                message = str(exc)[:500]
            with self.store.transaction("Git") as tx:
                tx.execute(
                    "UPDATE projects SET last_sync=?,sync_message=? WHERE id=?", tx.at, message, project
                )
                key = "sync-" + project
                if message:
                    tx.notice(
                        key,
                        "configuration",
                        message,
                        project=project,
                        url="https://github.com/" + backup["name"],
                    )
                else:
                    tx.clear(key)
                if message != current["sync_message"] or not message:
                    tx.event("sync.failed" if message else "sync.completed", project, message=message)
        return message
