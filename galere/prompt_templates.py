"""Named instruction fragments. Callers select conditions and supply only declared facts."""

import re
from functools import lru_cache
from pathlib import Path

from .staff_actions import COMMANDS, COMMON, help_key
from .store import Error, encode

ROOT = Path(__file__).with_name("prompts")
# This is a schema, independent of the installed wording. Each slot occurs once.
STAFF = {"staff_chat": (), "staff_summary": (), "staff_mention": ("topic",)}


def _help(*roles):
    return {help_key(action, role): () for role in roles for action in COMMANDS[role]}


MANAGERS = {
    **STAFF,
    "staff_assignment": ("name", "operator"),
    "staff_project": ("project",),
    "github_commands": ("commands",),
    "github_query": ("label",),
    **_help("GitHubManager", "ProjectManager"),
}
WORKFLOWS = {
    1: {},
    2: {"quiet_host": ("example",)},
    3: {"quiet_host": ("example",), **MANAGERS},
}
PROJECT = WORKFLOWS[max(WORKFLOWS)]
SHARED = {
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
INSTALLATION = {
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


def installation(root=None):
    """The owner may replace individual entries outside the verified plugin tree."""
    texts = _packaged(ROOT, STAFF_FILE).copy()
    if root is not None:
        try:
            edits = _resource(root / STAFF_FILE)
        except FileNotFoundError:
            return texts
        texts.update(edits)
        validate(texts, INSTALLATION)
    return texts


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
