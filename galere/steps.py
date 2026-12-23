"""Reusable Worker definitions. Only the pipeline owns destinations."""

from __future__ import annotations

import re

from . import documents
from .step_templates import SLOT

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
    return {**placement, **definitions[placement["step"]]}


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
    "integration": _output("Integration", "Land the approved changes on their targets.", "task", "Merger"),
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


# Earlier project configurations and captured cards can still contain these
# explicit operations. New workflows never create them.
PUBLICATIONS = {
    "check_delivery": (
        "Check delivery links",
        "Publishing Worker",
        "For GitHub tasks, check links.delivery and related PR links. Local tasks can continue without a PR.",
    ),
    "check_review": (
        "Check delivery review",
        "Reviewing Worker",
        "Check the independent signature on every reviewed revision or a review citing the original report. Local tasks require no GitHub publication.",
    ),
    "check_report": (
        "Check investigation report",
        "Reporting Worker",
        "Check links.report on the original issue, its signature and the absence of pull request deliveries.",
    ),
    "check_proposal": (
        "Check proposal",
        "Proposing Worker",
        "Check the latest signed proposal and original report. The proposal must postdate the discussion.",
    ),
    "check_tasks": (
        "Check remaining tasks",
        "Assessing Worker",
        "Read the signed plan in links.plan and update the required task list.",
    ),
    "check_goal": (
        "Check whole goal review",
        "Reviewing Worker",
        "Verify the independent signed acceptance in links.report against the assessment and every integrated revision.",
    ),
    "check_findings": (
        "Check goal findings",
        "Reviewing Worker",
        "Verify the independent signed findings in links.report against the current assessment and targets.",
    ),
}
STALE = {"check_proposal", "check_goal", "check_findings"}
REPLY_CHECKS = {*PUBLICATIONS, "targets", "verify_plans"}
PRIOR_OUTPUT = {
    "check_delivery": "delivery",
    "check_review": "review",
    "check_report": "report",
    "check_proposal": "proposal",
    "targets": "assessment",
    "check_tasks": "assessment",
    "check_goal": "findings",
    "check_findings": "findings",
    "verify_delivery": "integration",
    "verify_plans": "plan",
}
REQUIRED = {k: OUTPUTS[o]["require"] for k, o in PRIOR_OUTPUT.items() if OUTPUTS[o]["require"]}
EXTERNAL = {k: OUTPUTS[o]["external"] for k, o in PRIOR_OUTPUT.items() if OUTPUTS[o]["external"]}
KINDS = {k: OUTPUTS[o]["input"] for k, o in PRIOR_OUTPUT.items()}
# Only v1/v2 conversion and historical runs use these names.
LEGACY = {
    "develop": {"ready": "check_delivery", "report": "check_report"},
    "review": {"accept": "check_review"},
    "merge": {"ready": "verify_delivery"},
    "propose": {"ready": "check_proposal"},
    "apply": {"ready": "verify_plans"},
    "assess": {"ready": "targets", "more_work": "check_tasks"},
    "verify_goal": {"accept": "check_goal", "decline": "check_findings"},
}


def outputs(definition):
    return {k: v["publish"] for k, v in definition["choices"].items() if "publish" in v}


def structured(node):
    return "publications" in node or "checks" in node


def publications(node):
    if "publications" in node:
        return node["publications"]
    if "choices" in node and "checks" not in node:
        return outputs(node)
    old = node.get("checks", LEGACY.get(node.get("assignment"), {}))
    return {key: PRIOR_OUTPUT[value] for key, value in old.items()}


def duty(output):
    """Related publications share Worker context but provide different evidence."""
    return {"worklist": "assessment", "gaps": "findings"}.get(output, output)


def has(node, *kinds):
    return any(duty(output) in kinds for output in publications(node).values())


def publication(node, result):
    if result in node.get("report_results", []):
        return "report"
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
    if "checks" in step and step.get("on", {}).get(key, {}).get("wait") == "resolution":
        fields.append("reason")
    return sorted(set(fields))


def linked_checks(pipes, name, state):
    """Compatibility for cards that already had explicit publication checks."""
    found = {}
    if "step" not in state:
        return found
    for status, route in state["on"].items():
        if "to" in route:
            target = pipes[name]["states"][route["to"]]
        elif "pipeline" in route:
            pipe = pipes[route["pipeline"]]
            target = pipe["states"][pipe["entry"]]
        else:
            continue
        op = target.get("operation")
        if op in REPLY_CHECKS | {"verify_delivery"}:
            found[status] = op
    return found


def placement(pipes, name, state, registry):
    if "step" not in state:
        return state
    node = bind(state, registry)
    if legacy := linked_checks(pipes, name, state):
        return {**node, "checks": legacy}
    return {**node, "publications": outputs(node)}


def role_for(output):
    return OUTPUTS.get(output, {}).get("role")


def protections(node):
    """Preserve the approval and context requirements when repairing a step."""
    return {"integration", "proposal", "plan", "assessment", "findings"}.intersection(
        duty(output) for output in publications(node).values()
    )
