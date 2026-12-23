"""Versioned, non-secret project documents. Defaults are the new-project template."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from croniter import croniter
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

from . import documents
from . import pipelines as flow
from . import steps as library
from .store import Error

Name = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,47}$")]
RepoName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$", max_length=160)]
Account = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9-]{0,38}$")]
Label = Annotated[str, StringConstraints(min_length=1, max_length=50, pattern=r"^[^\r\n,]+$")]
Prompt = Annotated[str, StringConstraints(max_length=32000)]
Model = Annotated[str, StringConstraints(pattern=r"^([a-zA-Z0-9][a-zA-Z0-9._:/@+-]{0,150})?$")]
Effort = Literal["none", "minimal", "low", "medium", "high", "xhigh"]
STAFF = {"GitHubManager", "ProjectManager", "Technician", "RepairService"}
UMBRELLA = "umbrella"


class InvalidFields(Error):
    """Keep the useful location, without sending supplied values or regular expressions."""

    def __init__(self, fields, *, checks=None):
        self.fields = fields
        self.checks = checks
        super().__init__(" · ".join(dict.fromkeys(fields.values())))


def _explain(item):
    loc = item["loc"]
    field = loc[-1] if loc else ""
    kind = item["type"]
    group = loc[0] if loc else ""
    if kind == "value_error":
        return item["msg"].removeprefix("Value error, ")
    if kind == "extra_forbidden":
        return "Remove the unrecognized field. Check the project document format."
    if field == "name" and (group in ("repositories", "backup") or kind == "string_pattern_mismatch"):
        return "Use owner/repository, for example octocat/widgets. Omit the URL and .git suffix."
    specific = {
        "name": "Enter a project name of up to 100 characters.",
        "operator": "Use the human operator’s GitHub login, for example octocat.",
        "label": "Enter a GitHub intake label of 1–50 characters without a comma or line break.",
        "id": "Enter the numeric App ID from the GitHub App registration.",
        "installation": "Use the positive number at the end of the installation’s Configure URL.",
        "slug": "Enter the App slug after github.com/apps/ without [bot].",
        "model": "Use the model identifier without spaces or leave it empty for the default.",
        "provider": "Use the Hermes provider identifier without spaces or leave it empty for the default.",
        "slots": "Choose 1–128 simultaneous Workers.",
        "loop_limit": "Allow 1–100 visits to a Worker step before pausing a loop.",
        "steps": "Use up to 4,096 named Worker steps.",
        "cron": "Use five numeric UTC cron fields, for example 0 8 * * 1-5.",
        "instructions": "Limit project instructions to 32,000 characters.",
        "prompt": "Limit the prompt to 32,000 characters.",
    }
    if field in specific:
        return specific[field]
    if field == "[key]" or kind == "string_pattern_mismatch":
        if group in {"routes", "peers"}:
            return "Use a label of 1–50 characters without a comma or line break."
        return "Start the name with a letter. Use up to 48 letters, digits, underscores or hyphens."
    name = str(field or "Configuration").replace("_", " ").capitalize()
    return f"{name} · {item['msg']}"


def _location(item):
    loc = item["loc"]
    # Extra names and invalid dictionary keys are user input too.
    if item["type"] == "extra_forbidden":
        loc = loc[:-1]
    elif loc and loc[-1] == "[key]":
        loc = (*loc[:-2], "[key]")
    return ".".join(map(str, loc)) or "config"


class Document(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, validate_default=True)

    @classmethod
    def parse(cls, raw):
        try:
            return cls.model_validate(raw).model_dump()
        except ValidationError as exc:
            fields = {
                _location(item): _explain(item)
                for item in exc.errors(include_input=False, include_url=False)[:8]
            }
            raise InvalidFields(fields) from None


class App(Document):
    id: int = Field(ge=1)
    installation: int = Field(ge=1)
    slug: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}$")]


class Repository(Document):
    name: RepoName
    branch: str = "main"
    app: Name = "default"
    identities: dict[Name, Name] = Field(default_factory=dict)

    @field_validator("branch")
    @classmethod
    def valid_branch(cls, value):
        if (
            not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._/-]{0,199}", value)
            or ".." in value
            or "//" in value
            or value.endswith((".", "/"))
            or any(p.startswith(".") or p.endswith(".lock") for p in value.split("/"))
            or value == "HEAD"
        ):
            raise ValueError("Choose a valid Git branch")
        return value

    @field_validator("name")
    @classmethod
    def valid_repo(cls, value):
        if value.split("/")[1] in (".", "..") or value.lower().endswith(".git"):
            raise ValueError("Use owner/repository without a .git suffix")
        return value


class BackupSource(Repository):
    """Restoring reads just one branch. The backup supplies its own base branch."""

    backup: str = "galere/active"

    @field_validator("backup")
    @classmethod
    def valid_backup(cls, value):
        return cls.valid_branch(value)


class Backup(BackupSource):
    @model_validator(mode="after")
    def branches(self):
        if self.branch == self.backup:
            raise ValueError("The live backup and base branches must differ")
        return self


class Agent(Document):
    model: Model = ""
    effort: Effort = "high"
    prompt: Prompt = ""


class Staff(Agent):
    provider: Model = ""


class Worker(Agent):
    harness: Literal["codex", "copilot"] = "codex"
    effort: Effort | Literal["max"] = "high"
    role: Literal["Developer", "Reviewer", "Merger", "Architect", "Custom"] = "Custom"
    app: Name | None = None

    @model_validator(mode="after")
    def valid_effort(self):
        if self.effort == "max" and self.harness != "copilot":
            raise ValueError("Choose max only for a Copilot model that supports it.")
        return self

    @field_validator("model")
    @classmethod
    def valid_model(cls, value):
        if re.search(r"\d\.{2,}\d", value):
            raise ValueError(
                "The model version has consecutive dots. "
                "Check the exact identifier or leave it empty for the default."
            )
        return value


class Job(Document):
    agent: Name
    cron: str
    assignment: Literal["routine", "plan"] = "routine"
    prompt: Prompt = ""
    enabled: bool = True
    on_evidence: bool = True
    on_idle: bool = True

    @field_validator("cron")
    @classmethod
    def validate_cron(cls, value):
        if (
            len(value) > 160
            or len(value.split()) != 5
            or not re.fullmatch("[0-9 ,*/?-]+", value)
            or not croniter.is_valid(value)
        ):
            raise ValueError("Use a five-field numeric UTC cron expression")
        # A syntactically valid expression such as 31 February can still
        # fail while installing timers, after a settings commit was made.
        try:
            croniter(value, datetime(2000, 1, 1, tzinfo=timezone.utc)).get_next(float)
        except (OverflowError, ValueError):
            raise ValueError("Choose a schedule with a reachable date") from None
        return value


def schedule_preview(expression, now):
    job = Job.parse({"agent": "Preview", "cron": expression})
    timer = croniter(job["cron"], datetime.fromtimestamp(now, timezone.utc))
    return [timer.get_next(float) for _ in range(3)]


def default_workers():
    return {name: Worker(role=name) for name in ("Developer", "Reviewer", "Merger", "Architect")}


def default_jobs():
    return {
        "intake": Job(agent="GitHubManager", cron="*/10 * * * *"),
        "plan": Job(agent="Architect", cron="0 8 * * *", assignment="plan"),
    }


def legacy_prompts():
    """Pre-project prompt files remain the fallback for older YAML and saved runs."""
    from .prompts import base

    return {key: base(key) for key in BASE_KEYS}


BASE_KEYS = tuple(documents.defaults("workflow")["base_prompts"])


class Project(Document):
    version: Literal[3] = 3
    name: str = Field(min_length=1, max_length=100)
    operator: Account
    label: Label = "galere"
    slots: int = Field(default=1, ge=1, le=128)
    workspace_root: str = Field(default="", max_length=4096)
    loop_limit: int = Field(default=3, ge=1, le=100)
    repositories: list[Repository] = Field(min_length=1, max_length=50)
    apps: dict[Name, App] = Field(min_length=1, max_length=100)
    workers: dict[Name, Worker] = Field(default_factory=default_workers, min_length=1, max_length=100)
    staff: dict[Name, Staff] = Field(
        default_factory=lambda: {"GitHubManager": Staff(), "ProjectManager": Staff()}
    )
    steps: dict[Name, dict] = Field(max_length=4096)
    choice_presets: dict[Name, dict] = Field(default_factory=dict, max_length=128)
    pipelines: dict[Name, dict] = Field(min_length=1, max_length=64)
    umbrella_pipeline: Name = "umbrella"
    default_pipeline: Name = "develop"
    routes: dict[Label, Name] = Field(default_factory=dict)
    schedules: dict[Name, Job] = Field(default_factory=default_jobs)
    peers: dict[Label, str] = Field(default_factory=dict)
    base_prompts: dict[Name, Prompt] = Field(default_factory=legacy_prompts)
    instructions: Prompt = ""
    external_issues: Literal["authorize", "allow"] = "authorize"
    backup: Backup | None = None

    @field_validator("workspace_root")
    @classmethod
    def validate_workspace_root(cls, value):
        if not value:
            return ""
        path = Path(value)
        if (
            not path.is_absolute()
            or not path.name
            or ".." in path.parts
            or value.startswith("//")
            or any(ord(char) < 32 for char in value)
        ):
            raise ValueError("Enter an absolute workspace folder without .. or leave it empty.")
        return str(path)

    @field_validator("base_prompts")
    @classmethod
    def validate_prompts(cls, prompts):
        if prompts.keys() != set(BASE_KEYS):
            raise ValueError("Supply the project base prompts for " + ", ".join(BASE_KEYS))
        for name, text in prompts.items():
            if not text.strip():
                raise ValueError(f"Write a base prompt for {name}.")
        return prompts

    @model_validator(mode="before")
    @classmethod
    def migrate(cls, value):
        return flow.project_graph(value)

    @model_validator(mode="after")
    def cross_check(self):
        if set(self.staff) != {"GitHubManager", "ProjectManager"} or set(self.workers) & STAFF:
            raise ValueError("Reserve Staff names and configure both project profiles")
        if len({r.name.lower() for r in self.repositories}) != len(self.repositories):
            raise ValueError("Repository names must be distinct")
        if len({r.name.lower().replace("/", "--") for r in self.repositories}) != len(self.repositories):
            raise ValueError("Repository names map to the same checkout directory")
        for r in self.repositories + ([self.backup] if self.backup else []):
            if r.app not in self.apps or set(r.identities.values()) - self.apps.keys():
                raise ValueError(f"{r.name} references an unknown App")
            if r.identities.keys() - self.workers.keys() - self.staff.keys():
                raise ValueError(f"{r.name} references an unknown identity")
        for worker in self.workers.values():
            if worker.app and worker.app not in self.apps:
                raise ValueError("Worker references an unknown App")
        if self.label.strip().casefold() == UMBRELLA or any(
            tag.strip().casefold() == UMBRELLA for tag in (*self.routes, *self.peers)
        ):
            raise ValueError(
                "Reserve umbrella for project plans. Use a separate intake label and route labels."
            )
        if self.default_pipeline not in self.pipelines or set(self.routes.values()) - self.pipelines.keys():
            raise ValueError("Check the default pipeline and label routes")
        if self.pipelines.get(self.umbrella_pipeline, {}).get("input") != "objective":
            raise ValueError("Choose an objective pipeline for the umbrella label.")
        if any(
            self.pipelines[key].get("input", "task") != "task"
            for key in (self.default_pipeline, *self.routes.values())
        ):
            raise ValueError("Choose task pipelines for ordinary intake.")
        for name, preset in self.choice_presets.items():
            library.check_choice(preset, "Preset " + name)
        for name, step in self.steps.items():
            library.check_definition(name, step, self.workers)
        flow.validate(self.pipelines, self.steps, self.workers)
        for job in self.schedules.values():
            if job.agent != "GitHubManager" and job.agent not in self.workers:
                raise ValueError("Schedules can run project Workers and the GitHub Manager")
            if (
                "assignment" not in job.model_fields_set
                and job.agent in self.workers
                and self.workers[job.agent].role == "Architect"
            ):
                # Projects saved before the schedule had a distinct assignment.
                job.assignment = "plan"
            if job.assignment == "plan" and job.agent not in self.workers:
                raise ValueError("Choose a Worker to assess project plans.")
            if job.agent in self.workers and self.workers[job.agent].role == "Merger":
                raise ValueError("A Merger needs an approved card")
        for label, branch in self.peers.items():
            Repository.valid_branch(branch)
            if label.casefold() == self.label.casefold():
                raise ValueError("Each participating installation needs a distinct label")
        return self


def can_assign(worker, step):
    """Keep the integration capability exclusive to approved delivery."""
    return bool(worker) and ((worker.get("role") == "Merger") == library.has(step, "integration"))


class Settings(Document):
    memory_mib: int = Field(default=1024, ge=0)
    disk_mib: int = Field(default=2048, ge=0)
    cpu_percent: int = Field(default=95, ge=0, le=100)
    retries: int = Field(default=2, ge=0, le=10)
    detail_days: int = Field(default=30, ge=1, le=3650)
    detail_mib: int = Field(default=512, ge=1)
    miss_limit: int = Field(default=6, ge=2)
    miss_minutes: int = Field(default=60, ge=1)
    run_minutes: int = Field(default=50, ge=1, le=1440)
    staff: dict[Name, Staff] = Field(
        default_factory=lambda: {"Technician": Staff(), "RepairService": Staff(effort="xhigh")}
    )
    technician: Job = Field(
        default_factory=lambda: Job(agent="Technician", cron="*/15 * * * *", enabled=False)
    )

    @model_validator(mode="after")
    def valid_profiles(self):
        if set(self.staff) != {"Technician", "RepairService"} or self.technician.agent != "Technician":
            raise ValueError("Configure the installation Technician and Repair Service")
        return self


def settings(tx):
    return tx.option("settings") or Settings().model_dump()


def selected_app(cfg, repo, agent):
    worker_app = cfg["workers"].get(agent, {}).get("app")
    alias = repo["identities"].get(agent) or worker_app or repo["app"]
    return cfg["apps"][alias]
