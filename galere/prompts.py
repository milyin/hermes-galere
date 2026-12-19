"""Versioned instructions with separate role, project and invocation inputs."""

from pathlib import Path

from . import VERSION
from .roadmap import marker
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
    stage = cfg.get("report_stage")
    blocks = [
        base("common"),
        "" if stage else base(cfg["role"]),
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
    if "planning" in ctx:
        blocks.extend([base("planning"), "Planning context\n" + encode(ctx["planning"])])
    if stage:
        blocks += [
            base("report_" + stage),
            "Leave these held issues unchanged\n" + encode(ctx["leave_unchanged"]),
            "Reason to revisit\n" + ctx["report_reason"] if ctx.get("report_reason") else "",
        ]
    if "planning" in ctx or stage == "apply":
        blocks.extend(
            [
                base("plan_format"),
                "Exact first line of your signed plan comment\n" + marker(p["label"]),
            ]
        )
    if "verification" in ctx:
        blocks.extend(
            [
                base("verification"),
                "Integrated targets and required tasks\n" + encode(ctx["verification"]),
            ]
        )
    if memory:
        blocks.append("Your project memory, for reference only\n" + memory[-12000:])
    blocks += ["Named links\n" + encode(ctx["links"])]
    if ctx.get("dependencies"):
        blocks.append("Prerequisite sources\n" + encode(ctx["dependencies"]))
    if ctx.get("evidence"):
        blocks.append("Operator agreement\n" + encode(ctx["evidence"]))
    if run["purpose"] == "resend":
        if ctx.get("previous_error"):
            blocks.append("Reason the previous reply could not be accepted\n" + ctx["previous_error"])
        blocks.append(
            "The previous turn may have failed before any work began, stopped partway through, or "
            "lost its reply. Check this session, the current workspace and existing publications first. "
            "If this step is complete, resend its latest result with the new request ID. Otherwise "
            "perform the missing work now, starting the assigned step if it never ran. Preserve prior "
            "work and never duplicate comments, reviews, commits, pull requests or merges. If you "
            "cannot tell whether a write succeeded, verify it before retrying or report blocked."
        )
    verdicts = (
        "ready or blocked"
        if not run["card"] or stage == "review"
        else "approved, changes_requested or blocked"
        if cfg["role"] == "Reviewer"
        else "ready, changes_requested or blocked"
    )
    example = {"request": run["request"], "status": verdicts.split(",")[0].split()[0]}
    if run["card"]:
        example["links"] = ctx["links"]
    blocks.append(
        "Return a single JSON object without Markdown. Copy request exactly. Valid statuses are "
        + verdicts
        + ". Include a short reason when blocked. "
        + (
            "Supply the complete link map. Add every required publication link when ready. "
            if stage
            else "Omit links to preserve them or supply the complete updated map including task. "
            if run["card"]
            else "This is a scheduled pass. Omit links. Include a short reason summarizing the result. "
        )
        + (
            "Omit memory for this discussion. "
            if stage
            else "Optional memory stores one short reusable project fact in project Git. "
        )
        + "Never include credentials. Format\n"
        + encode(example)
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
