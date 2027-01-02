"""Application services shared by Hermes Staff, WebApp handlers and tests."""

from __future__ import annotations

import shutil

from . import (
    app_settings,
    cards,
    channel,
    ci,
    diagnostics,
    documents,
    forum,
    host,
    keys,
    merge_help,
    prerequisites,
    prompt_templates,
    staff,
    staff_models,
    terminal,
    updates,
    views,
    workspace,
)
from .config import STAFF, InvalidFields, Project, Settings, Worker, schedule_preview, settings
from .github import LINK, Apps, GitHub, access_scope, canonical, deliveries, reference, require_access
from .manager import Manager
from .projects import History, Projects, document_text
from .scheduler import check_scratch, pause_invalid_scratch, set_jobs
from .store import Error


def check_technician(tx, cfg):
    if cfg["technician"]["enabled"] and not tx.one(
        "SELECT 1 FROM profiles WHERE role='Technician' AND project='' AND managed=1"
    ):
        raise Error("Create the Technician profile in Settings → Services before scheduling checks.")


def decision_card(tx, project, data):
    row = tx.card(data["card"], project)
    if row["generation"] != data.get("generation"):
        raise Error("This card restarted. Refresh it before changing the decision.")
    revision = data.get("decision_revision")
    if type(revision) is not int or revision != tx.option("decision-revision-" + row["id"], 0):
        raise Error("This decision changed. Refresh the card before trying again.")
    return row


class Service:
    def __init__(self, store, *, apps=None, github=None, scheduler=None):
        self.store = store
        self.apps = apps or Apps()
        self.projects = Projects(store, self.apps.backup, verify=self.verify_changes)
        self.github = github
        self.scheduler = scheduler

    def manager(self, project, action, data):
        if self.github:
            return channel.perform(Manager(self.store, project, self.github, apps=self.apps), action, data)
        return channel.call(self.store, project, action, data)

    def staff(self, profile, action, data):
        with self.store.transaction(read=True) as tx:
            actual = tx.one("SELECT * FROM profiles WHERE name=? AND managed=1", profile["name"])
            if not actual or profile["role"] != actual["role"] or profile["project"] != actual["project"]:
                raise Error("This profile is no longer registered")
        return staff.execute(self, actual, action, data)

    def dormant_suite(self, project, data):
        url, head, suite = data.get("url"), data.get("head"), data.get("suite")
        branch, dormant = data.get("branch"), data.get("dormant")
        if (
            not isinstance(url, str)
            or not isinstance(head, str)
            or not ci.HEAD_SHA.fullmatch(head)
            or not isinstance(branch, str)
            or not isinstance(suite, dict)
            or type(suite.get("id")) is not int
            or suite["id"] <= 0
            or type(suite.get("app")) is not int
            or suite["app"] <= 0
            or not isinstance(suite.get("updated_at"), str)
            or not ci.SUITE_UPDATED.fullmatch(suite["updated_at"])
            or type(dormant) is not bool
        ):
            raise Error("Choose an empty third-party check suite on the current delivery.")
        mark = dict(
            url=url,
            head=head,
            id=suite["id"],
            app=suite["app"],
            updated_at=suite["updated_at"],
            branch=branch,
        )
        if dormant:
            with self.store.transaction(read=True) as tx:
                row = decision_card(tx, project, data)
                if not cards.ci_choice(row):
                    raise Error("Choose a GitHub delivery awaiting approval or queued to merge.")
                saved = tx.project(row["project"])
                cfg = saved["config"]
                if url not in deliveries(cfg, row["links"]):
                    raise Error("Choose a suite on the current delivery.")
                resource, _, _ = reference(cfg, url, "pull")
                if branch != resource["branch"]:
                    raise Error("The destination branch changed. Refresh CI before changing the decision.")
                approved = (row["acceptance"] or {}).get("pulls", {}).get(url)
                if approved and approved["head"] != head:
                    raise Error("The current revision differs from the approved delivery.")
            # Keep GitHub I/O outside SQLite's write lock. Recheck the decision before saving.
            try:
                gh = self.github or GitHub(cfg, self.apps.grants(cfg, "GitHubManager"), self.apps.client)
                pull = gh.pull_record(url)
                fresh = gh.api(resource["name"], f"check-suites/{mark['id']}")
            except Error as exc:
                raise Error(
                    "Could not verify the current check suite. Refresh CI before confirming."
                ) from exc
            if (
                pull.get("state") != "open"
                or pull.get("head", {}).get("sha") != head
                or not isinstance(fresh, dict)
                or ci.suite_version(fresh, head) != {k: mark[k] for k in ("id", "app", "updated_at")}
            ):
                raise Error("The revision or check suite changed. Refresh CI before confirming.")

        with self.store.transaction("operator") as tx:
            row = decision_card(tx, project, data)
            card = row["id"]
            if not (cards.ci_choice(row) or (not dormant and cards.blocked_merge(row))):
                raise Error("This card cannot change a dormant suite designation.")
            if tx.one("SELECT 1 FROM runs WHERE card=? AND handled=0 AND kind='merge'", card):
                raise Error("Wait for the current merge attempt to finish.")
            key = "dormant-suites-" + card
            marks = tx.option(key, [])
            if dormant:
                if tx.project(row["project"])["revision"] != saved["revision"]:
                    raise Error("Project settings changed. Refresh CI before confirming.")
                previous = [m for m in marks if (m["url"], m["id"]) == (url, mark["id"])]
                if any(m["updated_at"] > mark["updated_at"] for m in previous):
                    raise Error("The check suite changed. Refresh CI before confirming.")
                if mark in previous:
                    return card
                updated = [m for m in marks if m not in previous] + [mark]
            else:
                updated = [m for m in marks if m != mark]
            if updated != marks:
                tx.set_option(key, updated)
                tx.set_option("decision-revision-" + card, data["decision_revision"] + 1)
                tx.execute("DELETE FROM options WHERE name=?", "ci-after-" + card)
                tx.event("card.dormant_suite", row["project"], card=card, dormant=dormant, **mark)
            return card

    def update_profiles(self, project, before, after):
        # A save for one role must not undo someone else's terminal setup.
        changed = {
            role
            for role, agent in after.items()
            if any(agent[key] != before[role][key] for key in ("provider", "model", "effort"))
        }
        if not changed:
            return
        with self.store.transaction(read=True) as tx:
            profiles = tx.all("SELECT name,role FROM profiles WHERE project=? AND managed=1", project)
        for profile in profiles:
            if profile["role"] not in changed:
                continue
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

    def captured(self, project):
        if project:
            with self.store.transaction(read=True) as tx:
                snapshots = [
                    row["snapshot"]
                    for row in tx.all(
                        """SELECT snapshot FROM cards WHERE project=? AND deleted IS NULL
                             AND phase!='closed' AND snapshot IS NOT NULL
                             GROUP BY json_extract(snapshot,'$.revision')""",
                        project,
                    )
                ]
            return snapshots
        return []

    def verify_project(self, project, cfg):
        if snapshots := self.captured(project):
            return self.apps.verify(cfg, captured=snapshots)
        return self.apps.verify(cfg)

    def verify_changes(self, project, old, cfg, actor):
        if actor != "operator" and cfg.get("ignore_failed_ci", False) != old.get("ignore_failed_ci", False):
            raise Error("Only the operator can change the project CI override.")
        if actor not in {"operator", "RepairService"}:

            def commands(config):
                return [(r["name"], r["branch"], r["merge"]) for r in config["resources"] if r.get("merge")]

            if commands(cfg) != commands(old):
                raise Error("Only the operator and Repair Service can change merge checks and generators.")
        staff_models.validate_efforts(self.store, project, cfg["staff"])
        check_scratch(cfg.get("project_scratch_directory", ""))

        # A running project can dispatch immediately after this commit, without
        # another start check. Only probe newly selected tools/model settings.
        def selection(worker):
            return worker["harness"], worker["model"], worker["effort"]

        known = {selection(worker) for worker in old["workers"].values()}
        changed = {k: w for k, w in cfg["workers"].items() if selection(w) not in known}
        if changed:
            with self.store.transaction(read=True) as tx:
                active = not tx.project(project)["paused"]
            if active:
                prerequisites.require_tools(self.store, {"workers": changed})
        if access_scope(old) == access_scope(cfg):
            return
        if actor in {"ProjectManager", "RepairService"}:
            from . import owner

            report = owner.request(self.store, "verify", {"project": project, "config": cfg})
        else:
            report = self.verify_project(project, cfg)
        require_access(cfg, report, staff=actor in {"ProjectManager", "RepairService"})

    def configure(self, project, data, actor="operator"):
        with self.store.transaction(read=True) as tx:
            previous = tx.project(project)["config"]["staff"]
        rev = self.projects.save(
            project,
            data.get("config"),
            data["revision"],
            actor,
            rename_pipeline=data.get("rename_pipeline"),
            rename_pipelines=data.get("rename_pipelines"),
            files=data.get("files"),
            merged=data.get("merged"),
        )
        with self.store.transaction(read=True) as tx:
            updated = tx.project(project)["config"]["staff"]
        self.update_profiles(project, previous, updated)
        return rev

    def sync(self, project):
        with self.store.transaction(read=True) as tx:
            before = tx.project(project)["config"]["staff"]
        message = self.projects.sync(project)
        with self.store.transaction(read=True) as tx:
            after = tx.project(project)["config"]["staff"]
        self.update_profiles(project, before, after)
        return message

    def engine(self):
        if self.scheduler is None:
            from .runtime import engine

            self.scheduler = engine(self.store)
        return self.scheduler

    def read(self, action, data, profile=None):
        from . import history

        if action == "staff_reasoning":
            return staff_models.supports_persistent(self.store, data.get("project", ""), data["role"], data)
        if action == "staff_models":
            return staff_models.inspect(self.store, data.get("project", ""))
        if action == "github_apps":
            if profile:
                raise Error("Open the default Hermes profile to manage GitHub Apps.")
            ids = keys.app_ids(self.apps.credentials())
            with self.store.transaction(read=True) as tx:
                return app_settings.catalog(tx, ids)
        if action == "worker_models":
            return prerequisites.cached_models(self.store, data.get("harness"))
        if action == "check_scratch":
            try:
                check_scratch(data.get("project_scratch_directory"))
            except InvalidFields as exc:
                return {"error": str(exc)}
            return {"ok": True}
        if action == "delivery_ci":
            with self.store.transaction(read=True) as tx:
                row = tx.card(data["card"])
                cfg = tx.project(row["project"])["config"]
                marked = tx.option("dormant-suites-" + row["id"], [])
            try:
                urls = deliveries(cfg, row["links"])
                gh = self.github or GitHub(cfg, self.apps.grants(cfg, "GitHubManager"), self.apps.client)
            except Error:
                return {"unavailable": True}
            pulls = {}
            for url in urls:
                try:
                    pulls[url] = gh.pull_record(url)
                except Error:
                    pulls[url] = None
            return ci.inspect(gh, cfg, pulls, marked=marked)
        if action == "workspace_usage":
            return workspace.usage(self.store, data.get("project", ""), data.get("card", ""))
        if action == "documents":
            return documents.edit(self.store, data)
        if action == "installation_instructions":
            from . import installation_prompts

            if profile:
                raise Error("Open the default Hermes profile to review installation instructions.")
            return installation_prompts.read(self.store, data.get("kind"))
        with self.store.transaction(read=True) as tx:
            if action == "instructions":
                from . import instruction_preview

                return instruction_preview.read(tx, self.store, data, profile)
            if action in forum.READS:
                return forum.read(tx, action, data)
            if action == "merge.queues":
                from . import queues

                return queues.view(tx)
            if action == "merge_proposal":
                return merge_help.result(tx, data)
            if action == "overview":
                return {
                    **views.summary(
                        tx,
                        data.get("project", ""),
                        profile,
                        compact=data.get("compact") is True,
                        installation=data.get("installation") is True,
                    ),
                    "hermes_paused": host.paused(self.store),
                }
            if action == "diagnostics":
                return diagnostics.recent(tx)
            if action == "schedule_preview":
                return schedule_preview(data.get("cron"), tx.at)
            if action == "stats":
                if "span" in data:
                    span = int(data["span"])
                    step = int(data.get("step", 0))
                    start = tx.at - (step + 1) * span
                    end = tx.at - step * span
                    return views.stats(tx, data.get("project", ""), start, end)
                return views.stats(tx, data.get("project", ""), data.get("start"), data.get("end"))
            if action == "detail":
                return views.detail(tx, data["card"])
            if action == "runs":
                return history.search(tx, data)
            if action == "activity":
                return views.activity(
                    tx, data.get("project", ""), data.get("card"), data.get("limit", 120), data.get("before")
                )
            if action == "session":
                from .logs import transcript

                run = tx.one(f"SELECT {views.RUN_FIELDS} FROM runs WHERE id=?", data["run"])
                if not run:
                    raise Error("Run not found")
                events = tx.all(
                    f"SELECT {views.EVENT_FIELDS} FROM events e WHERE run=? ORDER BY seq DESC LIMIT 100",
                    run["id"],
                )
                return {
                    **transcript(self.store, run, data.get("offset", 0)),
                    "run": views.run_view(run),
                    "events": views.event_views(events),
                }
            if action == "memory":
                tx.project(data["project"])
                return History(self.store, data["project"]).memory(data["worker"])
            if action == "preview":
                from .protocol import preview

                if "definition" in data:
                    cfg = tx.project(data["project"])["config"]
                    if "prompt_templates" in data and data["prompt_templates"] is None:
                        cfg.pop("prompt_templates", None)
                    elif "prompt_templates" in data:
                        cfg["prompt_templates"] = prompt_templates.validate(data["prompt_templates"])
                    if "worker_config" in data and isinstance(data["definition"], dict):
                        name = data["definition"].get("worker")
                        if isinstance(name, str):
                            cfg["workers"][name] = Worker.parse(data["worker_config"])
                    return preview(cfg, data)
                return preview(Project.parse(data["config"]), data)
            if action == "template":
                return documents.initial(data["config"], data.get("workflow"))[0]
        raise Error(
            "Unknown view. Try overview, detail, check_scratch, workspace_usage, session, forum.list, activity, runs, diagnostics, stats, memory, documents, template, preview or schedule_preview."
        )

    def check_project(self, project, cfg):
        check_scratch(cfg.get("project_scratch_directory", ""))
        prerequisites.require_tools(self.store, cfg, captured=self.captured(project))
        require_access(cfg, self.verify_project(project, cfg))

    def check_system(self):
        if host.paused(self.store):
            raise Error("Resume Hermes before starting Galère.")
        pause_invalid_scratch(self.store)
        with self.store.transaction(read=True) as tx:
            shared = Settings.parse(settings(tx))
            check_technician(tx, shared)
            active = tx.all("SELECT id,config,revision FROM projects WHERE removed IS NULL AND paused=0")
            repair_app = tx.option("repair_app")
        if repair_app:
            from .plugin_repair import grant

            grant(self.apps, repair_app)
        if not active and not prerequisites.inspect(self.store, self.apps)["ready"]:
            raise Error("Complete the prerequisites in Settings → System before starting Galère.")
        for row in active:
            try:
                self.check_project(row["id"], row["config"])
            except Error as exc:
                raise Error(
                    f"Check {row['config']['name']} or pause it before starting Galère. {exc}"
                ) from exc
        with self.store.transaction(read=True) as tx:
            if (
                {r["id"]: r["revision"] for r in active}
                != {
                    r["id"]: r["revision"]
                    for r in tx.all("SELECT id,revision FROM projects WHERE removed IS NULL AND paused=0")
                }
                or repair_app != tx.option("repair_app")
                or shared != Settings.parse(settings(tx))
            ):
                raise Error("Settings changed during startup. Review and try again.")

    def operator(self, action, data):
        p = data.get("project", "")
        if action == "installation_instructions":
            from . import installation_prompts

            return installation_prompts.save(self.store, data)
        if action == "remove_app":
            return app_settings.remove(self.store, data["app_id"])
        if action == "assign_app":
            return app_settings.assign(self, data)
        if action in ("repair_access", "repair_apply", "repair_publish"):
            from . import plugin_repair

            return plugin_repair.operator(self.store, self.apps, action, data)
        if action == "check_update":
            return updates.check(self.store)
        if action == "update_plugin":
            return updates.install(self.store, data)
        if action in forum.WRITES:
            with self.store.transaction("operator") as tx:
                return forum.write(tx, action, data)
        if action == "merge.pause":
            from . import queues

            with self.store.transaction("operator") as tx:
                return queues.toggle(tx, data)
        if action == "request_merge":
            return merge_help.request(self, data)
        if action == "create":
            cfg, files = documents.initial(data["config"], data.get("workflow"))
            document_text(cfg)
            check_scratch(cfg.get("project_scratch_directory", ""))
            starter = data.get("workflow") is None and "workers" not in data["config"]
            available = prerequisites.require_tools(self.store, None if starter else cfg)
            if starter:
                for worker in cfg["workers"].values():
                    worker["harness"] = next(iter(available))
                    if worker["harness"] == "ollama":
                        worker["effort"] = "none"
            # A fresh, repository-scoped grant is stronger than an earlier App readiness result.
            require_access(cfg, self.apps.verify(cfg))
            diagnostics.step("Save a paused project in local Git")
            return self.projects.create(cfg, files=files)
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
            return self.verify_project(p, Project.parse(cfg))
        if action == "check_prerequisites":
            return prerequisites.inspect(self.store, self.apps, data.get("app_id"))
        if action == "check_tools":
            cfg = None
            if p and "harness" not in data:
                with self.store.transaction(read=True) as tx:
                    cfg = tx.project(p)["config"]
            access = prerequisites.require_tools(
                self.store, cfg, captured=self.captured(p) if cfg else (), selected=data.get("harness")
            )
            if cfg and len(access) != 1:
                return {"harnesses": access}
            return next(iter(access.values()))
        if action == "check_start":
            # Profile creation can take minutes. Recheck what the operator agreed
            # to before enabling a scheduler shared with other active projects.
            diagnostics.step("Compare project revision and shared scheduler settings")
            with self.store.transaction(read=True) as tx:
                project = tx.project(p)
                enabled = bool(tx.option("cron", {}).get("enabled"))
                active = tx.all("SELECT id FROM projects WHERE removed IS NULL AND paused=0")
            check_scratch(project["config"].get("project_scratch_directory", ""))
            affected = data.get("affected", [])
            if (
                not project["paused"]
                or project["revision"] != data.get("revision")
                or host.paused(self.store)
                or enabled is not data.get("enabled")
                or not isinstance(affected, list)
                or (not enabled and any(item["id"] not in affected for item in active))
            ):
                raise Error(
                    "Settings changed during setup. Review the project and scheduler before starting."
                )
            return True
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
            diagnostics.step("Prepare the managed Hermes profile")
            return host.provision(self.store, role, p)
        if action == "scheduler":
            if data["enabled"] is True:
                self.check_system()
            diagnostics.step("Register the scheduler change with Hermes")
            return host.scheduler(self.store, data["enabled"], data.get("minutes", 1))
        if action == "settings":
            cfg = Settings.parse(data["settings"])
            staff_models.validate_efforts(self.store, "", cfg["staff"])
            with self.store.transaction("operator") as tx:
                previous = settings(tx)
                if "expected" in data and previous != data["expected"]:
                    raise Error(
                        "Installation settings changed while you were editing. Review your draft and reload current settings before saving."
                    )
                if tx.option("cron", {}).get("enabled"):
                    check_technician(tx, cfg)
                tx.set_option("settings", cfg)
                set_jobs(tx, "", {"technician": cfg["technician"]})
                tx.event("settings.updated")
            self.update_profiles("", previous["staff"], cfg["staff"])
            return True
        if action == "resume":
            with self.store.transaction(read=True) as tx:
                saved = tx.project(p)
            revision = data.get("revision", saved["revision"])
            if revision != saved["revision"]:
                raise Error("Project settings changed. Review them before starting.")
            self.check_project(p, saved["config"])
            if host.paused(self.store):
                raise Error("Hermes is paused. Resume it before starting new work.")
            diagnostics.step("Activate the verified revision and its schedules")
            self.projects.pause(p, False, revision=revision, require_scheduler=data.get("require_scheduler"))
            return True
        if action == "pause":
            self.projects.pause(p, True)
            return True
        if action == "remove":
            return self.remove(p)
        if action == "run":
            with self.store.transaction(read=True) as tx:
                if tx.option("cron", {}).get("enabled") is False:
                    raise Error("Start Galère in Settings → System before running a job.")
            if host.paused(self.store):
                raise Error("Hermes is paused. Resume it before starting new work.")
            return self.engine().now(p, data["job"])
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
                session = tx.one(
                    "SELECT * FROM sessions WHERE id=? AND card=? AND generation=?",
                    data["session"],
                    row["id"],
                    row["generation"],
                )
                if not session or row["hold"] != "controlled":
                    raise Error("Take control before sending a message")
                if terminal.attached(tx, row):
                    raise Error(terminal.BUSY)
                team = (row["snapshot"] or {}).get("workers", tx.project(p)["config"]["workers"])
                if team.get(session["worker"], {}).get("harness") != session["harness"]:
                    raise Error("This session’s Worker is unavailable in the card’s current workflow.")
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
        if action == "card.dormant_suite":
            return self.dormant_suite(p, data)
        if action in {"card.read", "card.ci"}:
            with self.store.transaction("operator") as tx:
                row = decision_card(tx, p, data)
                card = row["id"]
                if action == "card.read":
                    if not cards.attention(row) or type(data.get("read")) is not bool:
                        raise Error("Only cards waiting for your decision can be marked read or unread.")
                    tx.set_option("read-" + card, data["read"])
                    return card
                if not cards.ci_choice(row):
                    raise Error("Choose a GitHub delivery awaiting approval or queued to merge.")
                if tx.one("SELECT 1 FROM runs WHERE card=? AND handled=0 AND kind='merge'", card):
                    raise Error("Wait for the current merge attempt to finish.")
                value = data.get("ignore_failed_ci", ...)
                if value is not None and type(value) is not bool:
                    raise Error("Choose whether to ignore failed CI or use the project default.")
                if value is None:
                    tx.execute("DELETE FROM options WHERE name=?", "ignore-ci-" + card)
                else:
                    tx.set_option("ignore-ci-" + card, value)
                tx.event("card.ci", p, card=card, ignore_failed_ci=value)
                return card
        if action == "card.track":
            with self.store.transaction(read=True) as tx:
                cfg = tx.project(p)["config"]
            diagnostics.step("Check the open issue and its umbrella label")
            gh = self.github or GitHub(cfg, self.apps.grants(cfg, "GitHubManager"), self.apps.client)
            return Manager(self.store, p, gh, cfg).track(data["card"])
        if action in {"card.create", "card.edit"}:
            with self.store.transaction("operator") as tx:
                task = data.get("links", {}).get("task")
                match = LINK.fullmatch(task) if isinstance(task, str) else None
                source = None
                pipeline = tx.project(p)["config"]["pipelines"].get(data.get("pipeline"))
                if (
                    pipeline
                    and pipeline.get("input") == "objective"
                    and (action == "card.create" or not cards.tracking(tx.card(data["card"], p)))
                ):
                    raise Error(
                        "Use both issue labels for intake or choose Track as umbrella on the existing card."
                    )
                if match and match[2] == "issues":
                    source = canonical(tx.project(p)["config"], task, "issues")
                    data = {**data, "links": {**data["links"], "task": source}}
                if action == "card.edit":
                    row = tx.card(data["card"], p)
                    if source and not row["source"]:
                        if cards.source_card(tx, p, source):
                            raise Error("Another card already tracks this issue")
                        cards.change(tx, row, source=source)
                    return cards.command(tx, p, row["id"], "edit", data)
                return cards.create(tx, self.store.ident, p, data, source=source)
        if action.startswith("card."):
            name = action[5:]
            with self.store.transaction("operator") as tx:
                row = tx.card(data["card"], p)
                if name == "route" and (
                    "step" in data
                    or "worker" in data
                    or not (cards.tracking(row) or "wait" in cards.current(row))
                ):
                    raise Error("Use Restart card to choose a starting step in the latest pipeline.")
                if name in {"accept", "close"} and row["source"]:
                    raise Error("Confirm this decision on GitHub.")
                if name == "accept":
                    if data.get("delivery"):
                        raise Error(
                            "Remote delivery needs a GitHub task and verified pull request approvals."
                        )
                    data = {**data, "evidence": {"operator": "WebApp", "at": tx.at}}
                return cards.command(tx, p, row["id"], name, data)
        raise Error("Unknown operator command. Use /view for reads. See docs/API.md for supported actions.")

    def remove(self, project):
        with terminal.project_lease(self.store, project, removing=True):
            return self._remove(project)

    def _remove(self, project):
        diagnostics.step("Pause the project and stop outstanding runs")
        self.projects.pause(project, True, removing=True)
        self.engine().reconcile()
        with self.store.transaction(read=True) as tx:
            if tx.one("SELECT id FROM runs WHERE project=? AND handled=0", project):
                raise Error("Stopping the project's outstanding runs. Retry removal once they have exited.")
        host.unregister(self.store, project)
        diagnostics.step("Retire the project’s cards and schedules")
        with self.store.transaction("operator") as tx:
            for row in tx.all("SELECT id FROM cards WHERE project=? AND deleted IS NULL", project):
                cards.command(tx, project, row["id"], "delete")
            tx.execute("DELETE FROM schedules WHERE project=?", project)
            tx.execute("DELETE FROM notices WHERE project=?", project)
            forum.retire(tx, project)
            tx.execute("UPDATE projects SET removed=? WHERE id=?", tx.at, project)
            tx.event("project.removed", project)
        folder = History(self.store, project).path.parent
        diagnostics.step("Remove local settings and Worker notes")
        if folder.is_dir():
            shutil.rmtree(folder)
        return True
