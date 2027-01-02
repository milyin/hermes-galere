"""Named instruction fragments. Callers select conditions and supply only declared facts."""

import re
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

from ruamel.yaml import YAML

from .staff_actions import COMMANDS, COMMON, help_key
from .store import Error, ValidationFailure, encode

ROOT = Path(__file__).with_name("prompts")
_rendered = ContextVar("galere_rendered_templates", default=None)


@contextmanager
def rendered_templates():
    """Collect template names for source navigation. Never collect text or slot values."""
    names = {}
    token = _rendered.set(names)
    try:
        yield names
    finally:
        _rendered.reset(token)


# This is a schema, independent of the installed wording. Each slot occurs once.
STAFF = {"staff_chat": (), "staff_summary": (), "staff_mention": ("topic",)}


def _help(*roles):
    return {help_key(action, role): () for role in roles for action in COMMANDS[role]}


SCOPED_FOLLOW_UPS = (
    "project_merge_again",
    "github_check_missing",
    "github_permission_gap",
    "github_branch",
    "github_login",
    "github_label",
    "github_umbrella_label",
    "github_repository",
    "github_grant",
    "github_verify_access",
    "github_lookup",
    "project_reload",
    "github_import",
    "github_registration",
    "github_slug",
    "github_scope",
    "github_access",
    "github_key",
    "github_permissions",
    "github_rate_limit",
    "github_installation",
    "github_throttled",
    "github_connection",
    "github_timeout",
)
APPROVAL_FOLLOW_UPS = (
    "github_formal",
    "github_fresh_review",
    "github_after_closure",
    "github_scope_reply",
    "github_fresh_approval",
    "github_separate_review",
    "github_missing_scope",
    "github_renew_review",
)
MANAGER_FOLLOW_UPS = (
    *APPROVAL_FOLLOW_UPS,
    "github_targets",
    "github_child",
    "github_assessment",
    "github_merge_history",
    "github_discussion",
    "github_reopen",
    "github_umbrella_decision",
    "github_merge_evidence",
    "github_pr_list",
    *SCOPED_FOLLOW_UPS,
    "github_verify",
    "github_conflict",
    "github_latest_approval",
    "github_decision_link",
    "github_approval_links",
    "github_report_link",
    "github_history",
    "github_page_limit",
    "github_narrow",
    "github_schedule",
    "github_interrupted",
    "github_source",
    "project_label",
    "github_settings",
    "github_intake_changed",
    "github_proposal",
    "github_pipeline",
    "github_review",
    "github_plan",
    "github_pipeline_first",
    "github_close",
    "github_outstanding",
    "github_republish",
    "github_every_pr",
    "github_review_again",
    "github_rework",
    "github_restart",
    "github_after_push",
    "github_latest",
    "github_independent",
    "github_agreement",
    "github_read",
    "github_track",
    "github_approval_comment",
    "github_after_report",
    "github_decide_again",
    "github_reply",
    "github_check_comment",
)
MANAGERS = {
    **dict.fromkeys(MANAGER_FOLLOW_UPS, ()),
    **STAFF,
    "staff_assignment": ("name", "operator"),
    "staff_project": ("project",),
    "github_commands": ("commands",),
    "github_query": ("label",),
    **_help("GitHubManager", "ProjectManager"),
}
CORRECTIONS = {
    "resend": ("request",),
    "feedback": ("reason",),
    "report_reason": ("reason",),
    "reassess": (),
    "approval_changed": (),
    "delivery_rework": ("data",),
    "correction": ("field", "guidance"),
    "reply_missing": (),
    "reply_json": (),
    "reply_request": (),
    "reply_status": ("choices",),
    "reply_reason": (),
    "reply_unknown": (),
    "reply_updates": (),
    "reply_objective": (),
    "reply_update": (),
    "reply_link_name": (),
    "reply_report_only": (),
    "reply_task": (),
    "reply_external": (),
    "reply_report": (),
    "reply_delivery": (),
    "reply_proposal": (),
    "reply_plan": (),
    "reply_findings": (),
    "reply_original": (),
    "reply_required": (),
    "reply_format": (),
    "reply_quiet": (),
    "reply_evidence": (),
    "reply_receipt": (),
    "reply_signed_delivery": (),
    "reply_signed_report": (),
    "reply_signed_review": (),
    "reply_signed_proposal": (),
    "reply_signed_plan": (),
    "reply_signed_assessment": (),
    "reply_signed_findings": (),
    "reply_workspace": (),
    "reply_checkout": (),
    "reply_scratch": (),
    "reply_selection": (),
    "reply_interrupted": (),
    "reply_lost": (),
}
WORKER = {
    "app_access": (),
    "checkouts": ("resources",),
    "operator": ("operator", "label"),
    "attribution": ("signature",),
    "git_history": ("history",),
    "dialogue": (),
    "role_prompt": ("goal",),
    "operation_prompt": ("operation",),
    "private_evidence": ("choices", "folder"),
    "restart_review": ("links",),
    "conflict_review": ("choices", "comparison"),
    "fresh_review": (),
    "quiet_resume": ("limits",),
    "planning_context": ("planning",),
    "held_issues": ("issues",),
    "assessment": ("outcomes",),
    "assessment_exceptions": (),
    "plan_header": ("marker",),
    "verification": ("targets",),
    "verify_exceptions": (),
    "memory": ("memory",),
    "named_links": ("links",),
    "dependencies": ("sources",),
    "agreement": ("evidence",),
    "current_step": ("pipeline", "step", "definition"),
    "choices": ("choices",),
    "choice": ("name", "description"),
    "required_fields": ("fields",),
    "scheduled_ready": (),
    "scheduled_blocked": (),
    "reply": ("statuses", "contract", "links", "memory", "example"),
    "card_links": (),
    "scheduled_links": (),
    "discussion_memory": (),
    "optional_memory": (),
    "example_link": (),
    "example_reason": (),
    "role_developer": (),
    "role_reviewer": (),
    "role_architect": (),
    "role_custom": (),
    "new_operation": ("choices",),
    "new_ready": (),
    "new_blocked": (),
}
OLLAMA = {
    "ollama_system": (),
    "ollama_shell": (),
    "ollama_read_only": (),
    "ollama_shell_reply": (),
    "ollama_read_only_reply": (),
    "ollama_dialogue": (),
    "ollama_history": ("history", "current"),
    "ollama_task": ("task",),
    "ollama_plan": ("request",),
    "ollama_reply": ("request",),
    "ollama_after_tool": ("reply", "task"),
    "ollama_tool": (),
    "ollama_cpu_tools": ("tools",),
    "ollama_limit": (),
}
WORKFLOWS = {
    1: {},
    2: {"quiet_host": ("example",)},
    3: {"quiet_host": ("example",), **CORRECTIONS},
    4: {"quiet_host": ("example",), **CORRECTIONS, **WORKER},
    5: {"quiet_host": ("example",), **CORRECTIONS, **WORKER, **OLLAMA},
    6: {"quiet_host": ("example",), **CORRECTIONS, **WORKER, **OLLAMA, "reply_draft_delivery": ()},
    7: {
        "quiet_host": ("example",),
        **CORRECTIONS,
        **WORKER,
        **OLLAMA,
        "reply_draft_delivery": (),
        "delivery_recovery": ("observations",),
    },
}
# The pre-merge Staff draft also used 7. Keep both sets readable by their exact keys.
STAFF_DRAFT_7 = {**WORKFLOWS[6], **{k: v for k, v in MANAGERS.items() if k not in APPROVAL_FOLLOW_UPS}}
WORKFLOWS[8] = {**WORKFLOWS[6], **MANAGERS}
WORKFLOWS[9] = {**WORKFLOWS[7], **MANAGERS}
WORKFLOWS[10] = {**WORKFLOWS[9], "recovery_example_head": ()}
PROJECT = WORKFLOWS[10]
LIMITS = {"new_ready": 4096, "new_blocked": 4096, "example_reason": 4096, "example_link": 2048}
OLLAMA_FILE = "ollama-v1.md"
SHARED_FOLLOW_UPS = (
    "repair_files",
    "repair_version",
    "repair_templates",
    "repair_conflicts",
    "repair_setting",
    "repair_yaml",
    "project_save_input",
    "project_save_template",
    "project_rename_pipeline",
    "project_rename_pipelines",
    "project_waiting_pipeline",
    "project_waiting_decision",
    "project_waiting_step",
    "project_waiting_input",
    "forum_text",
    "forum_type",
    "forum_address",
    "forum_run",
    "forum_repair",
    "forum_message",
    "forum_url",
    "forum_limit",
    "forum_filter",
    "tool_require_closed",
    "tool_priority",
    "tool_pipeline",
    "tool_report",
    "tool_step",
    "forum_closed",
    "forum_stale",
    "forum_members",
    "forum_project",
    "forum_mentions",
    "forum_invite",
    "forum_cursor",
    "tool_wait_turn",
    "tool_check_external",
    "tool_tracked",
)
SHARED = {
    **dict.fromkeys(SHARED_FOLLOW_UPS, ()),
    "tool_description": (),
    "tool_action": (),
    "tool_data": (),
    "tool_blocked": (),
    "tool_profile": (),
    "tool_action_required": (),
    "tool_object": (),
    "tool_fields": (),
    "tool_scope": ("role",),
    **{help_key(action): () for action in COMMON},
}
REPAIR_FOLLOW_UPS = (
    "repair_file",
    "repair_operation",
    "repair_git",
    "repair_merge_failed",
    "repair_markers",
    "repair_format",
    "repair_field",
    "repair_project",
    "repair_state_key",
    "repair_state_value",
    "repair_state_participant",
    "repair_state_small",
    "repair_state_paused",
    "repair_source",
    "repair_install",
    "repair_patch",
    "repair_title",
    "repair_shorten",
    "repair_size",
    "repair_encoding",
    "repair_reload",
    "repair_rebuild",
    "repair_release",
    "repair_changed",
    "repair_update",
    "repair_retry_install",
    "repair_state_object",
    "repair_state_fields",
    "repair_state_wait",
    "repair_state_card",
    "repair_state_prerequisites",
    "repair_state_changed",
    "repair_state_reason",
    "repair_state_select",
    "repair_state_authorization",
    "repair_state_stale",
    "repair_state_topic",
    "repair_refresh",
    "repair_private",
    "repair_notebook",
    "repair_incident",
    "repair_original",
    "repair_adapt",
    "repair_candidate",
    "repair_evidence",
    "repair_decision",
    "repair_assess",
    "repair_fetch",
    "repair_build",
    "repair_branch",
    "repair_review_open",
    "repair_upstream_topic",
    "repair_upstream_authorization",
    "repair_target",
    "repair_pulls",
    "repair_base",
    "repair_check_branch",
    "repair_proposal",
    "repair_latest",
    "repair_verify",
    "repair_propose_first",
    "repair_proposed",
)
INSTALLATION = {
    **dict.fromkeys(REPAIR_FOLLOW_UPS, ()),
    **dict.fromkeys(SCOPED_FOLLOW_UPS, ()),
    "repair_retry_replacement": ("replaces",),
    **SHARED,
    **STAFF,
    "forum": (),
    "Technician": (),
    "RepairService": (),
    "repair_postponed": (),
    "repair_merge": ("case",),
    "repair_merge_only": (),
    "repair_review": ("repair", "read_id", "replaces"),
    "repair_assigned": ("repair",),
    "repair_read": ("repair",),
    "repair_wait": (),
    "repair_configure": (),
    "repair_changes": (),
    "repair_publish": (),
    "technician_terminate": (),
    "technician_block": (),
    "technician_dependencies": (),
    "technician_wait": (),
    **_help("Technician", "RepairService"),
}
STAFF_FILE = "staff-v1.yaml"
TOKEN = re.compile(r"\\\{\{|\{\{([a-z][a-z0-9_]*)\}\}|\{\{")


class TemplateFailure(ValidationFailure):
    def __init__(self, name, fact, explanation=None):
        self.name = name
        super().__init__(fact, f"{name} · {explanation or fact}")


def render(texts, name, values=None, *, schema=PROJECT):
    """Expand once, without interpreting braces or escapes in runtime data."""
    text = texts.get(name)
    if name not in schema:
        raise Error("Unknown template name.")
    if not isinstance(text, str) or not text.strip() or len(text) > 32000:
        raise TemplateFailure(
            name, "Template requires 1–32,000 characters.", "Supply a named template of 1–32,000 characters."
        )
    slots = set(schema[name])
    required = slots.copy()
    if values is None:
        values = {}
    if not isinstance(values, dict) or values.keys() != required:
        raise Error(f"{name} · Check runtime values. Expected {', '.join(sorted(required)) or 'no slots'}.")

    def expand(match):
        if match[0].startswith("\\"):
            return "{{"
        key = match[1]
        if not key:
            fact = f"Invalid slot at character {match.start() + 1}."
            raise TemplateFailure(name, fact, fact + " Use {{name}} or escape the opening braces.")
        if key not in required:
            fact = f"Repeated slot {key}." if key in slots else "Unknown slot."
            raise TemplateFailure(name, fact, f"Unknown or repeated slot {key}.")
        required.remove(key)
        value = values[key]
        return value if isinstance(value, str) else encode(value)

    result = TOKEN.sub(expand, text)
    if required:
        raise TemplateFailure(name, "Missing slot " + ", ".join(sorted(required)) + ".")
    if (names := _rendered.get()) is not None:
        names[name] = "installation" if schema is INSTALLATION or name == "ollama" else "project"
    return result


def matching_workflow(texts):
    """Only an exact, unambiguous key set identifies a version."""
    if not isinstance(texts, dict):
        return None
    if texts.keys() == STAFF_DRAFT_7.keys():
        return 7
    matches = [v for v, schema in WORKFLOWS.items() if schema and texts.keys() == schema.keys()]
    return matches[0] if len(matches) == 1 else None


def workflow_version(texts):
    """The runtime stores the named set, while YAML also declares its format."""
    if version := matching_workflow(texts):
        return version
    raise Error("Supply exactly these prompt templates · " + ", ".join(PROJECT))


def validate(texts, schema=None):
    if schema is None:
        schema = (
            STAFF_DRAFT_7
            if isinstance(texts, dict) and texts.keys() == STAFF_DRAFT_7.keys()
            else WORKFLOWS[workflow_version(texts)]
        )
    elif not isinstance(texts, dict) or texts.keys() != schema.keys():
        raise Error("Supply exactly these prompt templates · " + ", ".join(schema))
    for name, slots in schema.items():
        value = render(texts, name, dict.fromkeys(slots, ""), schema=schema)
        if name == "example_link" and any(ord(c) < 32 for c in value):
            raise TemplateFailure(
                name, "Control characters in the template.", "Use a single line without control characters."
            )
        limit = LIMITS.get(name, 32000)
        if len(value) > limit:
            raise TemplateFailure(
                name, f"Template exceeds {limit:,} characters.", f"Limit the text to {limit:,} characters."
            )
    return texts


@lru_cache
def _old_ollama():
    texts = YAML(typ="safe", pure=True).load(ROOT / "0.9/ollama.yaml")
    return validate(texts, OLLAMA)


def ollama_text(context, name, **values):
    texts = context.get("prompt_templates", {})
    if "ollama_system" not in texts:
        texts = _old_ollama()
    return render(texts, name, values)


def recovery_example_head(texts):
    if "recovery_example_head" not in texts:
        text = (ROOT / "recovery-example-v1.md").read_text(encoding="utf-8").strip()
        texts = {"recovery_example_head": text}
    return render(texts, "recovery_example_head")


def recovery(texts, observations):
    """Older workflows also need the new handoff contract when a provider rejects a turn."""
    if "delivery_recovery" not in texts:
        texts = {"delivery_recovery": (ROOT / "recovery-v1.md").read_text(encoding="utf-8").strip()}
    return render(texts, "delivery_recovery", {"observations": observations})


def _resource(path):
    from .documents import prompt_resource

    return prompt_resource(path)


@lru_cache
def _packaged(root, version):
    return validate(
        {
            **_resource(root / version),
            **{
                name: (root / file).read_text(encoding="utf-8").strip()
                for name, file in (
                    ("forum", "forum-v1.md"),
                    ("Technician", "Technician.md"),
                    ("RepairService", "RepairService.md"),
                )
            },
        },
        INSTALLATION,
    )


class InvalidOverride(Error):
    """A local Staff resource failed before the reservation wrote anything."""


def installation(root=None):
    """The owner may replace individual entries outside the verified plugin tree."""
    texts = _packaged(ROOT, STAFF_FILE).copy()
    if root is None:
        return texts
    try:
        edits = _resource(root / STAFF_FILE)
    except FileNotFoundError:
        return texts
    except (OSError, Error):
        raise InvalidOverride(f"{STAFF_FILE} · Invalid or unreadable Staff configuration.") from None
    return {**texts, **staff_overrides(edits)}


def staff_overrides(edits):
    for name in edits:
        if name not in INSTALLATION:
            raise InvalidOverride(f"{STAFF_FILE} · Unknown Staff template.")
        slots = INSTALLATION[name]
        try:
            render(edits, name, dict.fromkeys(slots, ""), schema=INSTALLATION)
        except Error:
            # Only known schema names may appear in notices or chat, never file contents.
            expected = ", ".join(slots) or "none"
            raise InvalidOverride(
                f"{STAFF_FILE} · Invalid {name} template. Expected slots · {expected}."
            ) from None
    return edits


def interactive(root):
    """Keep the entire packaged policy when an interactive profile has a bad override."""
    try:
        return installation(root), ""
    except InvalidOverride as exc:
        return installation(), f"{exc} Using packaged Staff defaults."


def installed(texts, name, **values):
    return render(texts, name, values, schema=INSTALLATION)


@lru_cache
def _old_managers(root):
    return validate(_resource(root / "0.9/managers.yaml"), MANAGERS)


def managers(context):
    texts = context.get("prompt_templates", {})
    return texts if "staff_chat" in texts else _old_managers(ROOT)


def reserved_installation(context):
    if "installation_templates" in context:
        return context["installation_templates"]
    # Old turns ran with the original code-supplied tool and composition text.
    return _resource(ROOT / "staff-v1.yaml")


def local_instructions(root):
    """Select the installation override at reservation. Never consult a project."""
    try:
        text = (root / OLLAMA_FILE).read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        text = (ROOT / OLLAMA_FILE).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        raise Error(f"Cannot read {OLLAMA_FILE}. Check permissions and UTF-8 encoding.") from None
    return {"ollama": standalone_text(text)}


def standalone_text(text):
    from .logs import redact
    from .safe_text import public

    validate({"ollama": public(text)}, {"ollama": ()})
    return redact(text)


def local_system(context):
    texts = context.get("installation_templates")
    if texts is None:
        # Standalone reservations before capture used the fixed 0.9 wording.
        texts = {"ollama": (ROOT / "ollama-v1.md").read_text(encoding="utf-8").strip()}
    return render(texts, "ollama", schema={"ollama": ()})


def legacy_installation(role):
    """Reservations made before base_prompts stored neither installation resource."""
    return {
        role: (ROOT / "0.9" / (role + ".md")).read_text(encoding="utf-8").strip(),
        "forum": (ROOT / "forum-v1.md").read_text(encoding="utf-8").strip(),
    }


def has_legacy_advice(context):
    return "prompt_templates" not in context and any(
        choice.get("quiet_host") for choice in context.get("contract", {}).values()
    )


def legacy(quiet_host):
    """Only a stored pre-template contract can establish that CPU advice was already present."""
    if quiet_host:
        return {"quiet_host": (ROOT / "quiet-host-0.9.md").read_text(encoding="utf-8").strip()}
    return {}


class FollowUp(Error):
    """Keep the original diagnostic and an instruction key until the caller knows the profile."""

    def __init__(self, key, fact=""):
        super().__init__(fact)
        self.key = key
        self.fact = fact
        self.instruction = None

    def installation_instruction(self, texts):
        return installed(texts, self.key)

    def __str__(self):
        # Non-Staff clients, including the operator UI, retain the original wording.
        instruction = self.instruction
        if instruction is None:
            if self.key in MANAGER_FOLLOW_UPS:
                instruction = render(_old_managers(ROOT), self.key)
            else:
                instruction = self.installation_instruction(installation())
        return " ".join(filter(None, (self.fact, instruction)))


def diagnostic(exc):
    """Persist the observation without binding it to one caller's instructions."""
    return exc.fact if isinstance(exc, (FollowUp, ValidationFailure)) else str(exc)


def failure(exc):
    """Carry typed refusals across Manager and owner RPC. Keep error for older clients."""
    response = {"error": str(exc)[:500]}
    if isinstance(exc, FollowUp):
        response.update(follow_up=exc.key, fact=exc.fact)
    elif isinstance(exc, ValidationFailure):
        response.update(validation=exc.fact)
    return response


def refusal(response):
    if "validation" in response:
        return ValidationFailure(response["validation"], response["error"])
    key = response.get("follow_up")
    if key in MANAGER_FOLLOW_UPS + SHARED_FOLLOW_UPS + REPAIR_FOLLOW_UPS:
        return FollowUp(key, response["fact"])
    return Error(response["error"])


@lru_cache(maxsize=1)
def _archived_worker():
    """Fixed wording supplied by code in workflow formats 1–3."""
    archive = ROOT / "0.9" / "worker.yaml"
    return validate(YAML(typ="safe", pure=True).load(archive), WORKER)


def worker(texts):
    """Keep earlier project edits and never fill historical gaps from the live workflow."""
    if not texts or texts.keys() <= WORKFLOWS[3].keys():
        return {**_archived_worker(), **(texts or {})}
    return texts


@lru_cache(maxsize=1)
def _legacy_corrections():
    archive = ROOT / "0.9" / "corrections.yaml"
    return validate(YAML(typ="safe", pure=True).load(archive), CORRECTIONS)


def corrections(texts):
    """Formats 1 and 2 predate editable corrections, including on already reserved turns."""
    if not texts or "resend" not in texts:
        return _legacy_corrections()
    return texts
