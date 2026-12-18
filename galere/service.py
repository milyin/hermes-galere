"""Application services shared by Hermes Staff, WebApp handlers and tests."""

from __future__ import annotations

import shutil

from . import cards, channel, host, prerequisites, staff, views
from .config import STAFF, InvalidFields, Project, Settings, schedule_preview, settings
from .github import LINK, Apps, canonical
from .manager import Manager
from .projects import History, Projects, document_text
from .scheduler import set_jobs
from .store import Error


class Service:
    def __init__(self, store, *, apps=None, github=None, scheduler=None):
        self.store = store
        self.apps = apps or Apps()
        self.projects = Projects(store, self.apps.backup)
        self.github = github
        self.scheduler = scheduler

    def manager(self, project, action, data):
        if self.github:
            return channel.perform(Manager(self.store, project, self.github), action, data)
        return channel.call(self.store, project, action, data)

    def staff(self, profile, action, data):
        with self.store.transaction(read=True) as tx:
            actual = tx.one("SELECT * FROM profiles WHERE name=? AND managed=1", profile["name"])
            if not actual or profile["role"] != actual["role"] or profile["project"] != actual["project"]:
                raise Error("This profile is no longer registered")
        return staff.execute(self, actual, action, data)

    def update_profiles(self, project):
        with self.store.transaction(read=True) as tx:
            profiles = tx.all("SELECT name FROM profiles WHERE project=? AND managed=1", project)
        for profile in profiles:
            try:
                host.configure_profile(self.store, profile["name"])
            except (OSError, Error, RuntimeError):
                with self.store.transaction() as tx:
                    tx.notice(
                        "model-" + profile["name"],
                        "configuration",
                        "Could not apply chat model settings to " + profile["name"],
                        project=project,
                    )
            else:
                with self.store.transaction() as tx:
                    tx.clear("model-" + profile["name"])

    def configure(self, project, data, actor="operator"):
        with self.store.transaction(read=True) as tx:
            previous = tx.project(project)["config"]["staff"]
        rev = self.projects.save(project, data["config"], data["revision"], actor)
        if data["config"].get("staff") != previous:
            self.update_profiles(project)
        return rev

    def sync(self, project):
        with self.store.transaction(read=True) as tx:
            before = tx.project(project)["config"]["staff"]
        message = self.projects.sync(project)
        with self.store.transaction(read=True) as tx:
            after = tx.project(project)["config"]["staff"]
        if before != after:
            self.update_profiles(project)
        return message

    def engine(self):
        if self.scheduler is None:
            from .runtime import engine

            self.scheduler = engine(self.store)
        return self.scheduler

    def read(self, action, data, profile=None):
        with self.store.transaction(read=True) as tx:
            if action == "overview":
                return {
                    **views.summary(tx, data.get("project", ""), profile),
                    "hermes_paused": host.paused(self.store),
                }
            if action == "schedule_preview":
                return schedule_preview(data.get("cron"), tx.at)
            if action == "stats":
                if "span" in data:
                    span = int(data["span"])
                    end = tx.at - int(data.get("step", 0)) * span
                    return views.stats(tx, data.get("project", ""), end - span, end)
                return views.stats(tx, data.get("project", ""), data.get("start"), data.get("end"))
            if action == "detail":
                return views.detail(tx, data["card"])
            if action == "activity":
                return views.activity(
                    tx, data.get("project", ""), data.get("card"), data.get("limit", 120), data.get("before")
                )
            if action == "session":
                from .logs import transcript

                run = tx.one(f"SELECT {views.RUN_FIELDS} FROM runs WHERE id=?", data["run"])
                if not run:
                    raise Error("Run not found")
                return {**transcript(self.store, run, data.get("offset", 0)), "run": views.run_view(run)}
            if action == "memory":
                tx.project(data["project"])
                return History(self.store, data["project"]).memory(data["worker"])
            if action == "template":
                return Project.parse(data["config"])
        raise Error(
            "Unknown view. Try overview, detail, session, activity, stats, memory, template or schedule_preview."
        )

    def operator(self, action, data):
        p = data.get("project", "")
        if action == "create":
            cfg = Project.parse(data["config"])
            document_text(cfg)
            prerequisites.require_tools(self.store)
            # A fresh, repository-scoped grant is stronger than an earlier App readiness result.
            self.apps.verify(cfg, connecting=True)
            return self.projects.create(cfg)
        if action == "restore":
            prerequisites.require_tools(self.store)
            # Restoration obtains its own scoped grant before fetching the backup.
            return self.projects.restore(data["config"])
        if action == "configure":
            return self.configure(p, data)
        if action == "memory":
            self.projects.remember(
                p, data["worker"], data["text"], replace=True, expected=data.get("expected")
            )
            return True
        if action == "discover_app":
            return self.apps.discover(data["app_id"], data["repository"])
        if action == "verify":
            cfg = data.get("config")
            if cfg is None:
                with self.store.transaction(read=True) as tx:
                    cfg = tx.project(p)["config"]
            parsed = Project.parse(cfg)
            if data.get("check_label") is True:
                return self.apps.verify(parsed, check_label=True)
            return self.apps.verify(parsed)
        if action == "check_prerequisites":
            return prerequisites.inspect(self.store, self.apps, data.get("app_id"))
        if action == "check_tools":
            return prerequisites.require_tools(self.store)
        if action == "sync":
            return self.sync(p)
        if action == "profile":
            role = data["role"]
            if role not in STAFF:
                raise InvalidFields(
                    {"role": "Choose GitHubManager, ProjectManager, Technician or RepairService."}
                )
            if role in ("GitHubManager", "ProjectManager"):
                with self.store.transaction(read=True) as tx:
                    tx.project(p)
            else:
                p = ""
            return host.provision(self.store, role, p)
        if action == "scheduler":
            return host.scheduler(self.store, data["enabled"], data.get("minutes", 1))
        if action == "settings":
            cfg = Settings.parse(data["settings"])
            with self.store.transaction("operator") as tx:
                if "expected" in data and settings(tx) != data["expected"]:
                    raise Error(
                        "Installation settings changed while you were editing. Review your draft and reload current settings before saving."
                    )
                tx.set_option("settings", cfg)
                set_jobs(tx, "", {"technician": cfg["technician"]})
                tx.event("settings.updated")
            self.update_profiles("")
            return True
        if action in ("pause", "resume"):
            self.projects.pause(p, action == "pause")
            return True
        if action == "remove":
            return self.remove(p)
        if action == "run":
            if host.paused(self.store):
                raise Error("Hermes is paused. Resume it before starting new work.")
            return self.engine().now(p, data["job"])
        if action == "resolve":
            with self.store.transaction("operator") as tx:
                note = tx.one("SELECT * FROM notices WHERE id=?", data["id"])
                if not note or note["kind"] not in ("repair", "question"):
                    raise Error("Resolve this decision at its source")
                tx.clear(note["id"])
                tx.event("notice.resolved", note["project"], card=note["card"], notice=note["id"])
            return True
        if action == "discard":
            with self.store.transaction("operator") as tx:
                row = tx.card(data["card"], p)
                if row["hold"] != "controlled":
                    raise Error("This card is no longer under operator control")
                if not tx.execute(
                    "DELETE FROM messages WHERE card=? AND id=?", row["id"], data["message"]
                ).rowcount:
                    raise Error("The message has already started or was removed")
                tx.event("session.discard", p, card=row["id"])
            return True
        if action == "say":
            with self.store.transaction("operator") as tx:
                row = tx.card(data["card"], p)
                session = tx.one("SELECT * FROM sessions WHERE id=? AND card=?", data["session"], row["id"])
                if not session or row["hold"] != "controlled":
                    raise Error("Take control before sending a message")
                if session["worker"] not in tx.project(p)["config"]["workers"]:
                    raise Error("This Worker is no longer configured")
                text = data["text"].strip()
                if not 1 <= len(text) <= 32000:
                    raise Error("Supply a message of at most 32,000 characters")
                tx.execute(
                    "INSERT INTO messages VALUES(?,?,?,?,?)",
                    self.store.ident(),
                    row["id"],
                    session["id"],
                    tx.at,
                    text,
                )
                tx.event("session.input", p, card=row["id"], session=session["id"])
            return row["id"]
        if action in {"card.create", "card.edit"}:
            with self.store.transaction("operator") as tx:
                task = data.get("links", {}).get("task")
                match = LINK.fullmatch(task) if isinstance(task, str) else None
                source = None
                if match and match[2] == "issues":
                    source = canonical(tx.project(p)["config"], task, "issues")
                    data = {**data, "links": {**data["links"], "task": source}}
                if action == "card.edit":
                    row = tx.card(data["card"], p)
                    if source and not row["source"]:
                        if tx.one("SELECT 1 FROM cards WHERE project=? AND source=?", p, source):
                            raise Error("Another card already tracks this issue")
                        cards.change(tx, row, source=source)
                    return cards.command(tx, p, row["id"], "edit", data)
                return cards.create(tx, self.store.ident, p, data, source=source)
        if action.startswith("card."):
            name = action[5:]
            with self.store.transaction("operator") as tx:
                row = tx.card(data["card"], p)
                if name in {"accept", "close"} and row["source"]:
                    raise Error("Confirm this decision in the external workspace")
                if name == "accept":
                    data = {**data, "evidence": {"operator": "WebApp", "at": tx.at}}
                return cards.command(tx, p, row["id"], name, data)
        raise Error("Unknown operator command. Use /view for reads. See docs/API.md for supported actions.")

    def remove(self, project):
        self.projects.pause(project, True)
        with self.store.transaction("operator") as tx:
            tx.execute("UPDATE runs SET cancel='remove' WHERE project=? AND handled=0", project)
        self.engine().reconcile()
        with self.store.transaction(read=True) as tx:
            if tx.one("SELECT id FROM runs WHERE project=? AND handled=0", project):
                raise Error("Stopping the project's outstanding runs. Retry removal once they have exited.")
        host.unregister(self.store, project)
        with self.store.transaction("operator") as tx:
            for row in tx.all("SELECT id FROM cards WHERE project=? AND deleted IS NULL", project):
                cards.command(tx, project, row["id"], "delete")
            tx.execute("DELETE FROM schedules WHERE project=?", project)
            tx.execute("DELETE FROM notices WHERE project=?", project)
            tx.execute("UPDATE projects SET removed=? WHERE id=?", tx.at, project)
            tx.event("project.removed", project)
        folder = History(self.store, project).path.parent
        if folder.is_dir():
            shutil.rmtree(folder)
        return True
