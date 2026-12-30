"""Named instruction fragments. Callers select conditions and supply only declared facts."""

import re
from functools import lru_cache
from pathlib import Path

from ruamel.yaml import YAML

from .store import Error, encode

ROOT = Path(__file__).with_name("prompts")
# This is a schema, independent of the installed wording. Each slot occurs once.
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
PROJECT = WORKFLOWS[max(WORKFLOWS)]
LIMITS = {"new_ready": 4096, "new_blocked": 4096, "example_reason": 4096, "example_link": 2048}
INSTALLATION = {"forum": (), "ollama": ()}
OLLAMA_FILE = "ollama-v1.md"
TOKEN = re.compile(r"\\\{\{|\{\{([a-z][a-z0-9_]*)\}\}|\{\{")


def render(texts, name, values=None, *, schema=PROJECT):
    """Expand once, without interpreting braces or escapes in runtime data."""
    text = texts.get(name)
    if name not in schema or not isinstance(text, str) or not text.strip() or len(text) > 32000:
        raise Error(f"{name} · Supply a named template of 1–32,000 characters.")
    required = set(schema[name])
    if values is None:
        values = {}
    if not isinstance(values, dict) or values.keys() != required:
        raise Error(f"{name} · Check runtime values. Expected {', '.join(sorted(required)) or 'no slots'}.")

    def expand(match):
        if match[0].startswith("\\"):
            return "{{"
        key = match[1]
        if not key:
            raise Error(
                f"{name} · Invalid slot at character {match.start() + 1}. Use {{{{name}}}} or escape the opening braces."
            )
        if key not in required:
            raise Error(f"{name} · Unknown or repeated slot {key}.")
        required.remove(key)
        value = values[key]
        return value if isinstance(value, str) else encode(value)

    result = TOKEN.sub(expand, text)
    if required:
        raise Error(f"{name} · Missing slot " + ", ".join(sorted(required)) + ".")
    return result


def workflow_version(texts):
    """The runtime stores the named set, while YAML also declares its format."""
    for version, schema in WORKFLOWS.items():
        if schema and isinstance(texts, dict) and texts.keys() == schema.keys():
            return version
    raise Error("Supply exactly these prompt templates · " + ", ".join(PROJECT))


def validate(texts, schema=None):
    if schema is None:
        schema = WORKFLOWS[workflow_version(texts)]
    elif not isinstance(texts, dict) or texts.keys() != schema.keys():
        raise Error("Supply exactly these prompt templates · " + ", ".join(schema))
    for name, slots in schema.items():
        value = render(texts, name, dict.fromkeys(slots, ""), schema=schema)
        if name == "example_link" and any(ord(c) < 32 for c in value):
            raise Error(f"{name} · Use a single line without control characters.")
        limit = LIMITS.get(name, 32000)
        if len(value) > limit:
            raise Error(f"{name} · Limit the text to {limit:,} characters.")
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


def recovery(texts, observations):
    """Older workflows also need the new handoff contract when a provider rejects a turn."""
    if "delivery_recovery" not in texts:
        texts = {"delivery_recovery": (ROOT / "recovery-v1.md").read_text(encoding="utf-8").strip()}
    return render(texts, "delivery_recovery", {"observations": observations})


def installation():
    return validate(
        {
            "forum": (ROOT / "forum-v1.md").read_text(encoding="utf-8").strip(),
            "ollama": (ROOT / OLLAMA_FILE).read_text(encoding="utf-8").strip(),
        },
        INSTALLATION,
    )


def local_instructions(root):
    """Select the installation override at reservation. Never consult a project."""
    from .logs import redact
    from .safe_text import public

    try:
        text = (root / OLLAMA_FILE).read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        text = installation()["ollama"]
    except (OSError, UnicodeError):
        raise Error(f"Cannot read {OLLAMA_FILE}. Check permissions and UTF-8 encoding.") from None
    validate({"ollama": public(text)}, {"ollama": INSTALLATION["ollama"]})
    return {"ollama": redact(text)}


def local_system(context):
    texts = context.get("installation_templates")
    if texts is None:
        # Standalone reservations before capture used the fixed 0.9 wording.
        texts = {"ollama": (ROOT / "ollama-v1.md").read_text(encoding="utf-8").strip()}
    return render(texts, "ollama", schema=INSTALLATION)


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
    if not texts or texts.keys() == WORKFLOWS[2].keys():
        return _legacy_corrections()
    return texts
