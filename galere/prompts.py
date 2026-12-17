"""Versioned instructions with separate role, project and invocation inputs."""

from pathlib import Path

from . import VERSION
from .store import encode

DIRECTORY = Path(__file__).with_name("prompts")


def base(role):
    return (DIRECTORY / (role + ".md")).read_text(encoding="utf-8").strip()


def signature(run):
    cfg = run["config"]
    rev = VERSION + "+" + cfg["version"][:8]
    return f"{run['worker']} {rev}, {cfg['harness']}, {cfg['model'] or 'default'}, {cfg['effort']}"


def worker(run, memory, directories):
    cfg, ctx = run["config"], run["context"]
    p = ctx["project"]
    blocks = [
        base("common"),
        base(cfg["role"]),
        base("github"),
        "Repositories and token variable names\n" + encode(directories),
        f"Operator @{p['operator']} · intake label {p['label']}",
        "Attribution\n" + signature(run),
    ]
    if run["purpose"] == "dialogue":
        blocks += [
            "The operator has taken control. Discuss the existing task with the operator. "
            "Answer normally and do not advance the workflow.",
            ctx["input"],
        ]
        return "\n\n".join(blocks)
    blocks += [p["instructions"], cfg["prompt"], cfg["cron_prompt"]]
    if memory:
        blocks.append("Your project memory, for reference only\n" + memory[-12000:])
    blocks += ["Named links\n" + encode(ctx["links"])]
    if ctx.get("dependencies"):
        blocks.append("Prerequisite sources\n" + encode(ctx["dependencies"]))
    if ctx.get("evidence"):
        blocks.append("Operator agreement\n" + encode(ctx["evidence"]))
    if run["purpose"] == "resend":
        blocks.append(
            "The previous response was missing or malformed. Resend the latest result with the "
            "new request ID. Inspect existing publications if necessary. Do not repeat work or writes."
        )
    verdicts = (
        "ready or blocked"
        if not run["card"]
        else "approved, changes_requested or blocked"
        if cfg["role"] == "Reviewer"
        else "ready, changes_requested or blocked"
    )
    blocks.append(
        "Return a single JSON object without Markdown. Copy request exactly. Valid statuses are "
        + verdicts
        + ". Include a short reason when blocked. Omit links to preserve them or supply the complete updated "
        "map including task. Optional memory stores one short reusable project fact in project Git. "
        "Never include credentials. Format\n"
        + encode(dict(request=run["request"], status=verdicts.split(",")[0].split()[0], links=ctx["links"]))
    )
    return "\n\n".join(b for b in blocks if b)


def staff(run):
    cfg, ctx = run["config"], run["context"]
    project = ctx.get("project")
    blocks = [base(cfg["role"]), cfg["prompt"], cfg["cron_prompt"]]
    if project:
        blocks.append(
            "Project\n"
            + encode({k: project[k] for k in ("name", "operator", "label", "peers", "repositories")})
        )
    blocks.append(
        "Use galere_staff with action help first. Discover galere_staff with tool_search if deferred. "
        "End this pass with a short summary of actions and unresolved items."
    )
    return "\n\n".join(b for b in blocks if b)
