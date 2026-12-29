"""Named instruction fragments. Callers select conditions and supply only declared facts."""

import re
from functools import lru_cache
from pathlib import Path

from ruamel.yaml import YAML

from .store import Error, encode

ROOT = Path(__file__).with_name("prompts")
# This is a schema, independent of the installed wording. Each slot occurs once.
WORKFLOWS = {
    1: {},
    2: {"quiet_host": ("example",)},
    3: {
        "quiet_host": ("example",),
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
        "feedback": ("reason",),
        "planning_context": ("planning",),
        "held_issues": ("issues",),
        "report_reason": ("reason",),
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
    },
}
PROJECT = WORKFLOWS[max(WORKFLOWS)]
LIMITS = {"new_ready": 4096, "new_blocked": 4096, "example_reason": 4096, "example_link": 2048}
INSTALLATION = {"forum": ()}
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


def installation():
    return validate({"forum": (ROOT / "forum-v1.md").read_text(encoding="utf-8").strip()}, INSTALLATION)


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
    """Fixed wording supplied by code in workflow formats 1 and 2."""
    schema = {k: v for k, v in WORKFLOWS[3].items() if k not in WORKFLOWS[2]}
    return validate(YAML(typ="safe").load(ROOT / "0.9" / "worker.yaml"), schema)


def worker(texts):
    """Keep earlier project edits and never fill historical gaps from the live workflow."""
    if not texts or texts.keys() == WORKFLOWS[2].keys():
        return {**_archived_worker(), **(texts or {})}
    return texts
