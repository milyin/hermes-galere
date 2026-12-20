"""Reusable Worker definitions. Only the pipeline owns destinations."""

from __future__ import annotations

import re

from . import documents
from .step_templates import SLOT
from .store import Error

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


def uses(cfg):
    names = {}
    for pipeline, spec in cfg["pipelines"].items():
        for key, placement in spec["states"].items():
            if "step" in placement:
                names.setdefault(placement["step"], []).append(f"{pipeline} / {key}")
    return names


def interface(step):
    """Wording can change without altering a step's outcomes."""
    return {key: sorted(v.get("require", [])) for key, v in step["choices"].items()}


def check_edit(previous, new):
    # The WebApp, YAML, Staff and upstream sync must agree. Checking
    # references in the new graph alone would allow an edit plus a mass
    # rewrite of routes to bypass the published choices.
    for name, paths in uses(previous).items():
        if name not in new["steps"]:
            raise Error(
                f"Operation {name} · In use by {', '.join(paths[:5])}. "
                "Save the pipelines without this operation before deleting it."
            )
        if interface(previous["steps"][name]) != interface(new["steps"][name]):
            raise Error(
                f"Operation {name} · Choices are in use by {', '.join(paths[:5])}. "
                "Clone this operation, edit its choices and select the copy in the affected pipelines."
            )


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


def check_choice(choice, path):
    if not isinstance(choice, dict) or set(choice) - {"prompt", "require"}:
        raise ValueError(f"{path} · Check the choice fields. Configure destinations in Pipelines.")
    prompt = choice.get("prompt")
    if not isinstance(prompt, str) or not 1 <= len(prompt) <= 4096 or not prompt.strip():
        raise ValueError(f"{path} · Write a choice prompt of up to 4,096 characters.")
    fields(choice.get("require", []), path)


# Checks immediately after a Worker consume that reply and its scoped App
# identity. They run in the supervisor, then advance as ordinary graph nodes.
# The same target can be used after different Workers or differently named choices.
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
        "Check the latest signed proposal, original report and named umbrellas. The proposal must postdate the discussion.",
    ),
    "check_tasks": (
        "Check remaining tasks",
        "Assessing Worker",
        "Read the signed tracking plan in links.plan. Confirm that at least one required issue is outstanding.",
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
# Evidence consumed on the selected branch. A Worker can offer several
# independent publications and the same choice need not always lead to a check.
REQUIRED = {
    "check_report": ["links.report"],
    "check_proposal": ["links.proposal"],
    "verify_plans": ["links.plan"],
    "targets": ["links.plan"],
    "check_tasks": ["links.plan"],
    "check_goal": ["links.report"],
    "check_findings": ["links.report"],
}
EXTERNAL = {"check_delivery": ["links.delivery"]}
KINDS = {
    "check_delivery": "task",
    "check_review": "task",
    "check_report": "task",
    "check_proposal": "report",
    "verify_plans": "report",
    "check_goal": "objective",
    "check_findings": "objective",
    "check_tasks": "objective",
    "targets": "objective",
}
# Only v1/v2 conversion and historical runs use these names. A v3 Worker
# has no assignment. The next step determines what, if anything, is checked.
LEGACY = {
    "develop": {"ready": "check_delivery", "report": "check_report"},
    "review": {"accept": "check_review"},
    "merge": {"ready": "verify_delivery"},
    "propose": {"ready": "check_proposal"},
    "apply": {"ready": "verify_plans"},
    "assess": {"ready": "targets", "more_work": "check_tasks"},
    "verify_goal": {"accept": "check_goal", "decline": "check_findings"},
}


def checks(node):
    if "checks" in node:
        return node["checks"]
    return LEGACY.get(node.get("assignment"), {})


def has(node, *operations):
    return not set(operations).isdisjoint(checks(node).values())


def check_for(node, result):
    if result in node.get("report_results", []):
        return "check_report"
    return checks(node).get(result)


def required(step, key, *, external=False):
    selected = check_for(step, key)
    fields = list(step["choices"][key].get("require", []))
    fields += REQUIRED.get(selected, [])
    if external:
        fields += EXTERNAL.get(selected, [])
    if step.get("on", {}).get(key, {}).get("wait") == "resolution":
        fields.append("reason")
    return sorted(set(fields))


def linked_checks(pipes, name, state):
    """Derive the evidence contract solely from visible outgoing edges."""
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
    return {**bind(state, registry), "checks": linked_checks(pipes, name, state)}


def role_for(check):
    if check in {"check_delivery", "check_report"}:
        return "Developer"
    if check in {"check_review", "check_goal", "check_findings"}:
        return "Reviewer"
    if check in {"check_proposal", "verify_plans", "targets", "check_tasks"}:
        return "Architect"
    if check == "verify_delivery":
        return "Merger"


def protections(node):
    """Context required before dispatch for checks which consume this publication."""
    return {
        label
        for label, operations in (
            ("integration", ("verify_delivery",)),
            ("proposal", ("check_proposal",)),
            ("plan_updates", ("verify_plans",)),
            ("goal_evidence", ("targets", "check_tasks")),
            ("independent_review", ("check_goal", "check_findings")),
        )
        if has(node, *operations)
    }
