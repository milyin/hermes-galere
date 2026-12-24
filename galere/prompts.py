"""Versioned instructions with separate role, project and invocation inputs."""

from pathlib import Path
from urllib.parse import quote

from . import VERSION, pipelines, protocol, steps
from .roadmap import marker
from .store import encode

DIRECTORY = Path(__file__).with_name("prompts")


def base(role):
    return (DIRECTORY / (role + ".md")).read_text(encoding="utf-8").strip()


def instructions(cfg, names):
    project = cfg.get("base_prompts", {})
    return {key: project.get(key) or base(key) for key in sorted(names)}


def card_bases(snap, cfg):
    """Dialogue turns also need the captured Worker’s role instructions."""
    names = {"common", "github", "plan_format"}
    names.update(w["role"] for w in snap["workers"].values())
    if "steps" not in snap:
        names.update(
            {
                "Developer",
                "Reviewer",
                "Architect",
                "Merger",
                "Custom",
                "report_apply",
                "report_review",
                "assessment",
                "verification",
            }
        )
    return instructions(cfg, names)


def signature(run):
    cfg = run["config"]
    rev = cfg.get("prompt_version", VERSION) + "+" + cfg["version"][:8]
    return f"{run['worker']} {rev}, {cfg['harness']}, {cfg['model'] or 'default'}, {cfg['effort']}"


def worker(run, memory, directories):
    cfg, ctx = run["config"], run["context"]
    p = ctx["project"]
    stage = cfg.get("report_stage")
    template = ctx.get("step_prompt")
    role = pipelines.ASSIGNMENT_ROLES.get(cfg.get("assignment"), cfg["role"])

    def instruction(key):
        return ctx.get("base_prompts", {}).get(key) or base(key)

    blocks = [
        instruction("common"),
        "" if template or stage or "assessment" in ctx or "verification" in ctx else instruction(role),
        instruction("github"),
        "Use only the supplied GitHub App bot access for all GitHub writes. Never use personal "
        "accounts, connectors, SSH or alternate credentials. Stop if the App grant is unavailable.",
        "Git and gh use the listed App configurations. For a numbered config_variable, prefix commands "
        'with GH_CONFIG_DIR="$GH_CONFIG_DIR_2" using the listed number. No token variables are needed.\n'
        + encode(directories),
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
    blocks += [p["instructions"], "Role prompt\n" + steps.role_prompt(cfg), cfg["cron_prompt"]]
    if "planning" in ctx:
        blocks.extend([instruction("planning"), "Planning context\n" + encode(ctx["planning"])])
    if stage:
        blocks += [
            "" if template else instruction("report_" + stage),
            "Leave these held issues unchanged\n" + encode(ctx["leave_unchanged"]),
            "Reason to revisit\n" + ctx["report_reason"] if ctx.get("report_reason") else "",
        ]
    if template:
        blocks.append("Operation prompt\n" + steps.render(template, ctx["contract"]))
    elif ctx.get("assignment_prompt"):
        blocks.append("Instructions for this step\n" + ctx["assignment_prompt"])
    if ctx.get("reason") and not stage:
        blocks.append("Prior findings or operator feedback\n" + ctx["reason"])
    if "assessment" in ctx:
        blocks.extend(
            ["" if template else instruction("assessment"), "Task outcomes\n" + encode(ctx["assessment"])]
        )
    if "planning" in ctx or "assessment" in ctx or stage == "apply":
        blocks.extend(
            [
                instruction("plan_format"),
                "First line for synchronizing a checklist and priority\n" + marker(p["label"]),
            ]
        )
    if "verification" in ctx:
        blocks.extend(
            [
                "" if template else instruction("verification"),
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
            "cannot tell whether a write succeeded, verify it before retrying or explain the obstacle in your reply."
        )
    allowed = ctx.get("contract", protocol.schedule())
    preferred = next(
        (k for k in ("ready", "accept") if k in allowed),
        next((k for k in allowed if k != "blocked"), next(iter(allowed))),
    )
    example = {"request": run["request"], "status": preferred}
    if run["card"]:
        example["links"] = dict(ctx["links"])
    for field in allowed[preferred].get("require", []):
        if field.startswith("links."):
            example["links"].setdefault(field[6:], "<full publication URL>")
        else:
            example[field] = "<explanation>"
    if run["card"] and cfg.get("pipeline"):
        blocks.append(
            f"Current step · {cfg['pipeline']} / {cfg['step']} · "
            + (cfg["definition"] if template else pipelines.ASSIGNMENTS[cfg["assignment"]])
        )
    blocks.append(
        "Return a single JSON object without Markdown. Copy request exactly. Valid statuses are "
        + ", ".join(allowed)
        + ". Choose the result that describes the outcome, never the next Worker or destination. "
        + "Only the listed results are valid for this step, even when broader instructions mention others.\n"
        + ("" if template else encode(allowed))
        + "\n"
        + (
            "Omit links to preserve them or supply the complete updated map including task. "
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


def staff(run, *, github_commands=None):
    cfg, ctx = run["config"], run["context"]
    if "merge" in ctx:
        from .merge_help import prompt

        return prompt(ctx["merge"]["case"])
    project = ctx.get("project")
    role = cfg["role"]
    texts = instructions(ctx, (role, "forum"))
    blocks = [texts[role], cfg["prompt"], cfg["cron_prompt"], texts["forum"]]
    if github_commands:
        blocks.append(
            "Use these command prefixes for GitHub reads in this turn. They select each repository’s App. "
            "Never use a personal login or read the credential files.\n"
            + "\n".join(f"{repo}  {command}" for repo, command in github_commands.items())
        )
        if "forum" not in ctx:
            label = quote(project["label"], safe="")
            blocks.append(
                "List eligible issues with each repository’s prefix followed by\n"
                f"api --paginate 'repos/{{owner}}/{{repo}}/issues?state=open&labels={label}&per_page=100' "
                "--jq '.[] | select(.pull_request == null) | .html_url'"
            )
    if case := ctx.get("forum"):
        blocks.append(
            f"You were mentioned on Forum topic {case['topic']}. "
            "This turn is for this discussion only. After help, call forum.read with this topic ID. "
            "If already closed, stop. Check relevant evidence and answer in this same topic with "
            "forum.reply or forum.close. A chat summary alone does not reach the participants. "
            "If a decision is needed, explain the options and mention the responsible participant."
        )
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
