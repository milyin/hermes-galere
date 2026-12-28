"""Reusable Worker definitions. Only the pipeline owns destinations."""

from __future__ import annotations

import re

from . import documents

SLOT = "{{choices}}"

NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,47}")
FIELD = re.compile(r"reason|links\.[A-Za-z][A-Za-z0-9_-]{0,63}")
PLACEHOLDER = re.compile(r"(?<!\\)" + re.escape(SLOT))


ROLE_PROMPTS = {
    **{w["role"]: w["prompt"] for w in documents.defaults("workflow")["workers"].values()},
    "Custom": "Contribute your specialist expertise to the project and make your findings reproducible.",
}


def role_prompt(worker):
    """The operator can replace the shared goal independently of any card's steps."""
    prompt = worker.get("prompt", "")
    return prompt if prompt.strip() else ROLE_PROMPTS.get(worker.get("role"), ROLE_PROMPTS["Custom"])


def render(template, contract):
    """Literal expansion only. Choice text, including braces, is never interpreted."""
    parts = []
    for key, choice in contract.items():
        required = choice.get("require", [])
        fields = "\n  Required fields · " + ", ".join(required) if required else ""
        parts.append(f"- {key} — {choice['description']}{fields}")
        if choice.get("quiet_host"):
            parts.append(
                "  Only if CPU contention is the sole obstacle, save partial work, include its links and "
                "explain how to continue. Add optional top-level quiet_host for automatic resumption "
                'after a quiet two-second sample, e.g. "quiet_host":{"max_busy_cpus":1,'
                '"per_cpu":{"ids":[1,5],"max_percent":10}}. Use the actual host limit in busy CPU '
                "equivalents and logical CPU IDs. Omit per_cpu if unpinned. Never weaken the test criteria."
            )
    before, after = PLACEHOLDER.split(template, maxsplit=1)
    choices = "Choose one result\n" + "\n".join(parts)
    return before.replace("\\" + SLOT, SLOT) + choices + after.replace("\\" + SLOT, SLOT)


def fields(required, path):
    if (
        not isinstance(required, list)
        or len(required) > 64 + ("reason" in required)
        or any(not isinstance(x, str) or not FIELD.fullmatch(x) for x in required)
        or len(required) != len(set(required))
    ):
        raise ValueError(f"{path} · Require reason or up to 64 unique named links such as links.report.")


def bind(placement, definitions):
    if "step" not in placement:
        return placement
    definition = definitions[placement["step"]]
    return {**placement, **definition, "publications": outputs(definition)}


def check_definition(name, definition, workers):
    path = f"Operation {name}"
    if not isinstance(definition, dict) or set(definition) != {"worker", "prompt", "choices"}:
        raise ValueError(f"{path} · Supply a Worker, a prompt and its choices.")
    worker = definition["worker"]
    if not isinstance(worker, str) or worker not in workers:
        raise ValueError(f"{path} references an unknown Worker.")
    prompt = definition["prompt"]
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 65536:
        raise ValueError(f"{path} · Write an operation prompt of up to 65,536 characters.")
    if len(PLACEHOLDER.findall(prompt)) != 1:
        raise ValueError(f"{path} · Include {SLOT} exactly once in the prompt.")
    choices = definition["choices"]
    if not isinstance(choices, dict) or not 1 <= len(choices) <= 64:
        raise ValueError(f"{path} · Define between 1 and 64 choices.")
    for key, choice in choices.items():
        if not isinstance(key, str) or not NAME.fullmatch(key):
            raise ValueError(f"{path} · Start each choice name with a letter and use up to 48 characters.")
        check_choice(choice, f"{path} / {key}")
    kinds = {duty(output) for output in outputs(definition).values()}
    if len(kinds) > 1 and not kinds <= {"delivery", "report"}:
        raise ValueError(f"{path} · Use separate operations for these publications.")


def check_choice(choice, path):
    if not isinstance(choice, dict) or set(choice) - {"prompt", "require", "publish"}:
        raise ValueError(f"{path} · Check the choice fields. Configure destinations in Pipelines.")
    prompt = choice.get("prompt")
    if not isinstance(prompt, str) or not 1 <= len(prompt) <= 4096 or not prompt.strip():
        raise ValueError(f"{path} · Write a choice prompt of up to 4,096 characters.")
    fields(choice.get("require", []), path)
    if "publish" in choice and (not isinstance(choice["publish"], str) or choice["publish"] not in OUTPUTS):
        raise ValueError(f"{path} · Choose a known publication or omit publish.")
    if choice.get("publish") == "report" and any(
        re.fullmatch(r"links\.delivery(?:-\d+)?", field) for field in choice.get("require", [])
    ):
        raise ValueError(f"{path} · A report cannot require a delivery.")


# A publication adds one administrative contract to a choice. The names of
# Workers, operations, results and destinations are all project configuration.
def _output(title, description, kind, role, link=None, *, external=False):
    return {
        "title": title,
        "description": description,
        "input": kind,
        "role": role,
        "require": ["links." + link] if link and not external else [],
        "external": ["links." + link] if link and external else [],
    }


OUTPUTS = {
    "delivery": _output(
        "Pull requests",
        "Publish signed pull requests linked to this task.",
        "task",
        "Developer",
        "delivery",
        external=True,
    ),
    "review": _output("Delivery review", "Sign a review on the current revisions.", "task", "Reviewer"),
    "report": _output(
        "Investigation report",
        "Sign a comment on the original issue without a delivery.",
        "task",
        "Developer",
        "report",
    ),
    "proposal": _output(
        "Proposal",
        "Sign a new comment on the original issue for the operator.",
        "report",
        "Architect",
        "proposal",
    ),
    "plan": _output(
        "Plan updates",
        "Sign each updated plan after approval. Use plan, plan-2 and so on.",
        "report",
        "Architect",
        "plan",
    ),
    "assessment": _output(
        "Goal assessment", "Sign the assessment on this umbrella.", "objective", "Architect", "plan"
    ),
    "worklist": _output(
        "Outstanding subtasks",
        "Sign a checklist on this umbrella with at least one outstanding task.",
        "objective",
        "Architect",
        "plan",
    ),
    "gaps": _output(
        "Review requesting changes",
        "Sign the independent findings on this umbrella. Require a fresh assessment before approval.",
        "objective",
        "Reviewer",
        "report",
    ),
    "findings": _output(
        "Independent findings",
        "Sign an independent review on this umbrella.",
        "objective",
        "Reviewer",
        "report",
    ),
}


def outputs(definition):
    return {k: v["publish"] for k, v in definition["choices"].items() if "publish" in v}


def publications(node):
    return node.get("publications", {})


def duty(output):
    """Related publications share Worker context but provide different evidence."""
    return {"worklist": "assessment", "gaps": "findings"}.get(output, output)


def has(node, *kinds):
    return any(duty(output) in kinds for output in publications(node).values())


def publication(node, result):
    return publications(node).get(result)


def field_path(output):
    spec = OUTPUTS[output]
    fields = spec["require"] or spec["external"] or ["links.delivery"]
    return "/" + fields[0].replace(".", "/")


def required(step, key, *, external=False):
    spec = OUTPUTS.get(publication(step, key), {})
    fields = list(step["choices"][key].get("require", []))
    fields += spec.get("require", [])
    if external:
        fields += spec.get("external", [])
    return sorted(set(fields))


def role_for(output):
    return OUTPUTS.get(output, {}).get("role")


def protections(node):
    """Preserve the approval and context requirements when repairing a step."""
    return {"proposal", "plan", "assessment", "findings"}.intersection(
        duty(output) for output in publications(node).values()
    )
