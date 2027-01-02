"""Versioned, non-secret project documents. Defaults are the new-project template."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, ClassVar, Literal

from croniter import croniter
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_serializer,
    model_validator,
)

from . import documents
from . import pipelines as flow
from . import prompt_templates as templates
from . import steps as library
from .store import ValidationFailure

Name = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,47}$")]
RepoName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$", max_length=160)]
Account = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9-]{0,38}$")]
Label = Annotated[str, StringConstraints(min_length=1, max_length=50, pattern=r"^[^\r\n,]+$")]
Prompt = Annotated[str, StringConstraints(max_length=32000)]
MODEL_ID = r"[a-zA-Z0-9][a-zA-Z0-9._:/@+-]{0,150}"
Model = Annotated[str, StringConstraints(pattern=rf"^({MODEL_ID})?$")]
Effort = Literal["none", "minimal", "low", "medium", "high", "xhigh"]
STAFF = {"GitHubManager", "ProjectManager", "Technician", "RepairService"}
UMBRELLA = "umbrella"


class InvalidFields(ValidationFailure):
    """Keep the useful location, without sending supplied values or regular expressions."""

    def __init__(self, fields, *, checks=None, facts=None):
        self.fields = fields
        self.checks = checks
        # A new validator's operator prose is never a default Staff response.
        self.facts = facts or dict.fromkeys(fields, "Invalid value.")
        message = " ".join(f"{key} · {value}" for key, value in self.facts.items())
        super().__init__(message, " · ".join(dict.fromkeys(fields.values())))


def _fact(item):
    cause = item.get("ctx", {}).get("error")
    if isinstance(cause, ValidationFailure):
        return cause.fact
    return {
        "missing": "Required field missing.",
        "extra_forbidden": "Unrecognized field.",
        "string_pattern_mismatch": "Invalid format.",
        "string_too_long": "Text exceeds the length limit.",
        "string_too_short": "Text is too short.",
    }.get(item["type"], "Invalid value.")


def _explain(item):
    loc = item["loc"]
    field = loc[-1] if loc else ""
    kind = item["type"]
    group = loc[0] if loc else ""
    if kind == "value_error":
        return item["msg"].removeprefix("Value error, ")
    if kind == "extra_forbidden":
        return "Remove the unrecognized field. Check the project document format."
    if field == "name" and (group in ("resources", "backup") or kind == "string_pattern_mismatch"):
        return "Use owner/repository, for example octocat/widgets. Omit the URL and .git suffix."
    if group == "resources" and field == "type":
        return "Choose the GitHub repository resource type (github_repository)."
    specific = {
        "name": "Enter a project name of up to 100 characters.",
        "card_prefix": "Use up to eight letters or digits for the card prefix.",
        "operator": "Use the human operator’s GitHub login, for example octocat.",
        "label": "Enter a GitHub intake label of 1–50 characters without a comma or line break.",
        "id": "Enter the numeric App ID from the GitHub App registration.",
        "installation": "Use the positive number at the end of the installation’s Configure URL.",
        "slug": "Enter the App slug after github.com/apps/ without [bot].",
        "model": "Use the model identifier without spaces or leave it empty for the default.",
        "provider": "Use the Hermes provider identifier without spaces or leave it empty for the default.",
        "slots": "Choose 1–128 simultaneous Workers.",
        "priority": "Choose a project priority from 1 to 9999 using whole numbers.",
        "loop_limit": "Allow 1–100 visits to a Worker step before pausing a loop.",
        "steps": "Use up to 4,096 named Worker steps.",
        "cron": "Use five numeric UTC cron fields, for example 0 8 * * 1-5.",
        "instructions": "Limit project instructions to 32,000 characters.",
        "prompt": "Limit the prompt to 32,000 characters.",
    }
    if field in specific:
        return specific[field]
    if field == "[key]" or kind == "string_pattern_mismatch":
        return "Start the name with a letter. Use up to 48 letters, digits, underscores or hyphens."
    name = str(field or "Configuration").replace("_", " ").capitalize()
    return f"{name} · {item['msg']}"


def _location(item, *, staff=False):
    loc = item["loc"]
    # Extra names and invalid dictionary keys are user input too.
    if item["type"] == "extra_forbidden":
        loc = loc[:-1]
    elif loc and loc[-1] == "[key]":
        loc = (*loc[:-2], "[key]")
    if staff:
        cause = item.get("ctx", {}).get("error")
        if isinstance(cause, templates.TemplateFailure):
            loc = (*loc, cause.name)
        loc = [k if re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", str(k)) else "[key]" for k in loc]
    return ".".join(map(str, loc)) or "config"


class Document(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, validate_default=True)

    @classmethod
    def parse(cls, raw):
        try:
            return cls.model_validate(raw).model_dump()
        except ValidationError as exc:
            problems = exc.errors(include_input=False, include_url=False)[:8]
            fields = {_location(item): _explain(item) for item in problems}
            facts = {_location(item, staff=True): _fact(item) for item in problems}
            raise InvalidFields(fields, facts=facts) from None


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


# Only saved project settings authorize local commands. Attributes select a
# configured generator by name and are never interpreted as shell commands.
Command = Annotated[
    list[Annotated[str, StringConstraints(min_length=1, max_length=4096, pattern=r"^[^\x00]+$")]],
    Field(min_length=1, max_length=64),
]


class MergePolicy(Document):
    generators: dict[Name, Command] = Field(default_factory=dict, max_length=32)
    checks: list[Command] = Field(default_factory=list, max_length=32)


class GitHubRepository(Repository):
    type: Literal["github_repository"]
    merge: MergePolicy | None = None

    @model_serializer(mode="wrap")
    def serialize(self, handler):
        value = handler(self)
        if self.merge is None:
            value.pop("merge", None)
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
    effort: Effort | Literal["max", "ultra", "persistent"] = "high"


class Worker(Agent):
    harness: Literal["codex", "copilot", "ollama"] = "codex"
    ollama_shell: bool = False
    effort: Effort | Literal["max"] = "high"
    role: Literal["Developer", "Reviewer", "Architect", "Custom"] = "Custom"
    app: Name | None = None

    # Keep snapshot order stable because it contributes to the workflow revision.
    field_sources: ClassVar[dict[str, Literal["workflow", "project"]]] = {
        "role": "workflow",
        "model": "workflow",
        "effort": "workflow",
        "harness": "workflow",
        "ollama_shell": "workflow",
        "prompt": "workflow",
        "app": "project",
    }

    @classmethod
    def workflow_settings(cls, worker):
        """Share only workflow settings between portable YAML and captured cards."""
        return {
            key: worker[key]
            for key, source in cls.field_sources.items()
            if source == "workflow" and key in worker and (key != "ollama_shell" or worker[key] is True)
        }

    @model_validator(mode="after")
    def valid_effort(self):
        if self.harness == "ollama":
            from .ollama import local_tag

            if self.model and not local_tag(self.model):
                raise ValueError("Choose a local Ollama tag such as qwen2.5-coder:7b.")
            self.effort = "none"
        elif self.ollama_shell:
            raise ValueError("Enable Ollama shell access only for an Ollama Worker.")
        if self.effort == "max" and self.harness != "copilot":
            raise ValueError("Choose max only for a Copilot model that supports it.")
        return self

    @field_validator("model")
    @classmethod
    def valid_model(cls, value):
        if re.search(r"\d\.{2,}\d", value):
            fact = "The model version has consecutive dots."
            raise ValidationFailure(
                fact, fact + " Check the exact identifier or leave it empty for the default."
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


# Existing projects own this exact set. Add conditional prose to prompt_templates.
BASE_KEYS = (
    "common",
    "github",
    "Developer",
    "Reviewer",
    "Architect",
    "Custom",
    "planning",
    "plan_format",
    "GitHubManager",
    "ProjectManager",
    "forum",
)


class Project(Document):
    version: Literal[3] = 3
    name: str = Field(min_length=1, max_length=100)
    operator: Account
    label: Label = "galere"
    card_prefix: str = Field(default="", pattern=r"^[A-Za-z0-9]{0,8}$")
    github_card_name: Literal["issue", "repository-issue"] = "issue"
    slots: int = Field(default=1, ge=1, le=128)
    priority: int = Field(default=1, ge=1, le=9999)
    project_scratch_directory: str = Field(default="", max_length=4096)
    loop_limit: int = Field(default=3, ge=1, le=100)
    resources: list[GitHubRepository] = Field(min_length=1, max_length=50)
    apps: dict[Name, App] = Field(min_length=1, max_length=100)
    workers: dict[Name, Worker] = Field(min_length=1, max_length=100)
    staff: dict[Name, Staff]
    steps: dict[Name, dict] = Field(max_length=4096)
    choice_presets: dict[Name, dict] = Field(default_factory=dict, max_length=128)
    pipelines: dict[Name, dict] = Field(min_length=1, max_length=64)
    umbrella_pipeline: Name = "umbrella"
    default_pipeline: Name = "develop"
    schedules: dict[Name, Job]
    base_prompts: dict[Name, Prompt]
    # Absence denotes a version 1 workflow. An explicit empty group is invalid.
    prompt_templates: dict[Name, Prompt] = Field(default_factory=dict, validate_default=False)
    instructions: Prompt = ""
    mergeability_analysis: bool = False
    ignore_failed_ci: bool = False
    external_issues: Literal["authorize", "allow"] = "authorize"
    backup: Backup | None = None

    @field_validator("project_scratch_directory")
    @classmethod
    def validate_project_scratch_directory(cls, value):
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
            raise ValueError("Enter an absolute project scratch directory without .. or leave it empty.")
        return str(path)

    @model_serializer(mode="wrap")
    def serialize(self, handler):
        value = handler(self)
        if not self.prompt_templates:
            value.pop("prompt_templates", None)
        return value

    @field_validator("prompt_templates")
    @classmethod
    def validate_templates(cls, value):
        return templates.validate(value)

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
    def seed_workflow(cls, value):
        if not isinstance(value, dict):
            return value
        if not {"pipelines", "steps"}.intersection(value):
            return {**documents.seed(), **value}
        return value

    @model_validator(mode="after")
    def cross_check(self):
        if set(self.staff) != {"GitHubManager", "ProjectManager"} or set(self.workers) & (
            STAFF | {"MergeQueue"}
        ):
            raise ValueError("Reserve Staff names and configure both project profiles")
        if len({r.name.lower() for r in self.resources}) != len(self.resources):
            raise ValueError("Repository names must be distinct")
        if len({r.name.lower().replace("/", "--") for r in self.resources}) != len(self.resources):
            raise ValueError("Repository names map to the same checkout directory")
        for r in self.resources + ([self.backup] if self.backup else []):
            if r.app not in self.apps or set(r.identities.values()) - self.apps.keys():
                raise ValueError(f"{r.name} references an unknown App")
            if r.identities.keys() - self.workers.keys() - self.staff.keys() - {"MergeQueue"}:
                raise ValueError(f"{r.name} references an unknown identity")
        for worker in self.workers.values():
            if worker.app and worker.app not in self.apps:
                raise ValueError("Worker references an unknown App")
        if self.label.strip().casefold() == UMBRELLA:
            raise ValueError("Reserve umbrella for project plans. Use a separate intake label.")
        if self.default_pipeline not in self.pipelines:
            raise ValueError("Check the default pipeline")
        if self.pipelines.get(self.umbrella_pipeline, {}).get("input") != "objective":
            raise ValueError("Choose an objective pipeline for the umbrella label.")
        if self.pipelines[self.default_pipeline].get("input", "task") != "task":
            raise ValueError("Choose task pipelines for ordinary intake.")
        for name, preset in self.choice_presets.items():
            library.check_choice(preset, "Preset " + name)
        for name, step in self.steps.items():
            library.check_definition(name, step, self.workers)
        flow.validate(self.pipelines, self.steps)
        for job in self.schedules.values():
            if job.agent != "GitHubManager" and job.agent not in self.workers:
                raise ValueError("Schedules can run project Workers and the GitHub Manager")
            if job.assignment == "plan" and job.agent not in self.workers:
                raise ValueError("Choose a Worker to assess project plans.")
        return self


class Settings(Document):
    global_slots: int = Field(default=0, ge=0)
    memory_mib: int = Field(default=1024, ge=0)
    disk_mib: int = Field(default=2048, ge=0)
    cpu_percent: int = Field(default=95, ge=0, le=100)
    cpu_temperature_c: int = Field(default=0, ge=0)
    codex_allowance_percent: int = Field(default=0, ge=0)
    codex_recheck_minutes: int = Field(default=15, ge=1)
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
    return Settings.parse(tx.option("settings", {}))


def selected_app(cfg, repo, agent):
    worker_app = cfg.get("workers", {}).get(agent, {}).get("app")
    alias = repo["identities"].get(agent) or worker_app or repo["app"]
    return cfg["apps"][alias]
