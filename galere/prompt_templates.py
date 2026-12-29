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
OLLAMA = {
    "ollama_system": (),
    "ollama_shell": (),
    "ollama_read_only": (),
    "ollama_shell_reply": (),
    "ollama_read_only_reply": (),
    "ollama_dialogue": (),
    "dialogue": (),
    "git_history": ("history",),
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
    4: {"quiet_host": ("example",), **CORRECTIONS, **OLLAMA},
}
PROJECT = WORKFLOWS[max(WORKFLOWS)]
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
        render(texts, name, dict.fromkeys(slots, ""), schema=schema)
    return texts


@lru_cache
def _old_ollama():
    texts = YAML(typ="safe", pure=True).load(ROOT / "0.9/ollama.yaml")
    return validate(texts, OLLAMA)


def project_text(context, name, **values):
    texts = context.get("prompt_templates", {})
    if "ollama_system" not in texts and name in OLLAMA:
        texts = _old_ollama()
    return render(texts, name, values)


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
def _legacy_corrections():
    archive = ROOT / "0.9" / "corrections.yaml"
    return validate(YAML(typ="safe", pure=True).load(archive), CORRECTIONS)


def corrections(texts):
    """Formats 1 and 2 predate editable corrections, including on already reserved turns."""
    if not texts or texts.keys() == WORKFLOWS[2].keys():
        return _legacy_corrections()
    return texts
