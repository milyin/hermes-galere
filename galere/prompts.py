"""Versioned instructions with separate role, project and invocation inputs."""

from pathlib import Path
from urllib.parse import quote

from . import VERSION, prompt_templates, protocol, steps, workspace
from .roadmap import marker
from .store import encode


def instructions(cfg, names):
    return {key: cfg["base_prompts"][key] for key in sorted(names)}


def installation_instructions(role):
    # These profiles serve the installation and have no project workflow.
    path = Path(__file__).with_name("prompts") / (role + ".md")
    return {
        role: path.read_text(encoding="utf-8").strip(),
        "forum": prompt_templates.render(
            prompt_templates.installation(), "forum", schema=prompt_templates.INSTALLATION
        ),
    }


def signature(run):
    cfg = run["config"]
    rev = cfg.get("prompt_version", VERSION) + "+" + cfg["version"][:8]
    return f"{run['worker']} {rev}, {cfg['harness']}, {cfg['model'] or 'default'}, {cfg['effort']}"


def worker(run, memory, directories, *, git_history=None):
    cfg, ctx = run["config"], run["context"]
    p = ctx["project"]
    stage = cfg.get("report_stage")
    template = ctx.get("step_prompt")
    role = "Architect" if "planning" in ctx else cfg["role"]
    texts = ctx["base_prompts"]
    fragments = ctx.get("prompt_templates")
    if fragments is None:
        fragments = prompt_templates.legacy(prompt_templates.has_legacy_advice(ctx))
    fragments = prompt_templates.worker(fragments)

    def render(name, **values):
        return prompt_templates.render(fragments, name, values)

    history = render("git_history", history=git_history) if git_history else ""
    blocks = [
        texts["common"],
        "" if template else texts[role],
        texts["github"],
        render("app_access"),
        render("checkouts", resources=directories),
        render("operator", operator=p["operator"], label=p["label"]),
        render("attribution", signature=signature(run)),
    ]
    if run["purpose"] == "dialogue":
        if history:
            blocks.append(history)
        blocks += [render("dialogue"), ctx["input"]]
        return "\n\n".join(blocks)
    routine = cfg.get("harness") == "ollama" and not run["card"] and "planning" not in ctx
    blocks += [p["instructions"], render("role_prompt", goal=steps.role_prompt(cfg, fragments))]
    if not routine:
        blocks.append(cfg["cron_prompt"])
    if "planning" in ctx:
        blocks.extend([texts["planning"], render("planning_context", planning=ctx["planning"])])
    if stage:
        blocks.append(render("held_issues", issues=ctx["leave_unchanged"]))
        if ctx.get("report_reason"):
            blocks.append(render("report_reason", reason=ctx["report_reason"]))
    if template:
        blocks.append(
            render("operation_prompt", operation=steps.render(template, ctx["contract"], fragments))
        )
    positive = [key for key, output in steps.publications(cfg).items() if output in {"review", "findings"}]
    if positive and run["card"]:
        blocks.append(
            render("private_evidence", choices=", ".join(positive), folder=workspace.evidence_name(run))
        )
    if "restart_review" in ctx:
        blocks.append(render("restart_review", links=ctx["restart_review"]))
    elif conflict := ctx.get("conflict"):
        pulls = conflict["evidence"]["pulls"]
        comparison = dict(
            url=conflict["url"],
            base=conflict["base"],
            preceding_heads=conflict.get("preceding_heads", []),
            approved={url: r.get("approved_head", r["head"]) for url, r in pulls.items()},
            previous={url: r["head"] for url, r in pulls.items()},
            corrected=conflict["heads"],
        )
        blocks.append(render("conflict_review", choices=", ".join(positive), comparison=comparison))
    elif ctx.get("fresh_review") and "delivery" in ctx["links"]:
        blocks.append(render("fresh_review"))
    if ctx.get("quiet_host"):
        blocks.append(render("quiet_resume", limits=ctx["quiet_host"]))
    if ctx.get("reason") and not stage:
        blocks.append(render("feedback", reason=ctx["reason"]))
    if "assessment" in ctx:
        blocks.append(render("assessment", outcomes=ctx["assessment"]))
        blocks.append(render("assessment_exceptions"))
    if "planning" in ctx or "assessment" in ctx or stage == "apply":
        blocks.extend([texts["plan_format"], render("plan_header", marker=marker(p["label"]))])
    if "verification" in ctx:
        blocks.append(render("verification", targets=ctx["verification"]))
        if ctx["verification"].get("unrelated"):
            blocks.append(render("verify_exceptions"))
    if memory:
        blocks.append(render("memory", memory=memory[-12000:]))
    blocks.append(render("named_links", links=ctx["links"]))
    if ctx.get("dependencies"):
        blocks.append(render("dependencies", sources=ctx["dependencies"]))
    if ctx.get("evidence"):
        blocks.append(render("agreement", evidence=ctx["evidence"]))
    if run["purpose"] == "resend":
        if ctx.get("previous_error"):
            blocks.append("Reason the previous reply could not be accepted\n" + ctx["previous_error"])
        blocks.append(
            "The previous turn may have failed before any work began, stopped partway through, or "
            "lost its reply. Check this session, the local checkouts and existing publications first. "
            "If this step is complete, resend its latest result with the new request ID. Otherwise "
            "perform the missing work now, starting the assigned step if it never ran. Preserve prior "
            "work and never duplicate comments, reviews, commits, pull requests or merges. If you "
            "cannot tell whether a write succeeded, verify it before retrying or explain the obstacle in your reply."
        )
    if history:
        blocks.append(history)
    if routine:
        # A small local model may copy an example as its answer. Keep the actual assignment
        # last, and keep the final reply contract out of the tool selection turn.
        blocks.append("Your task\n" + cfg["cron_prompt"])
        if cfg.get("ollama_shell"):
            blocks.append(
                "You are authorized to use the shell to read the listed checkouts and work on this task. "
                "Start in the directory containing the listed checkouts. "
                f"If you cannot proceed, return request {run['request']}, status blocked, and reason. "
                "Otherwise plan one POSIX shell script to perform the task and print the evidence. "
                'Return the tool call as JSON with name "shell" and arguments containing the command string.'
            )
        else:
            blocks.append(routine_reply(run))
        return "\n\n".join(b for b in blocks if b)
    allowed = ctx.get("contract") or protocol.schedule(fragments)
    preferred = next(
        (k for k in ("ready", "accept") if k in allowed),
        next((k for k in allowed if k != "blocked"), next(iter(allowed))),
    )
    required = allowed[preferred].get("require", [])
    example = {"request": run["request"], "status": preferred}
    if run["card"]:
        sample = render("example_link")
        example["links"] = protocol.example_links(run, preferred, sample)
        for field in required:
            if field.startswith("links."):
                example["links"].setdefault(field[6:], sample)
    if "reason" in required:
        example["reason"] = render("example_reason")
    if run["card"] and cfg.get("pipeline"):
        blocks.append(
            render("current_step", pipeline=cfg["pipeline"], step=cfg["step"], definition=cfg["definition"])
        )
    blocks.append(
        render(
            "reply",
            statuses=", ".join(allowed),
            contract="" if template else allowed,
            links=render("card_links" if run["card"] else "scheduled_links"),
            memory=render("discussion_memory" if stage else "optional_memory"),
            example=example,
        )
    )
    return "\n\n".join(b for b in blocks if b)


def routine_reply(run):
    return (
        "Return a single JSON object with three fields. "
        f"Set request to {run['request']}. Set status to ready or blocked. "
        "Put the actual answer or an explanation of the obstacle in reason. Omit links and memory."
    )


def staff_header(run_id):
    """Identify the composed message independently of editable instructions."""
    return f"[galere:staff:{run_id}]\n\n"


def staff(run, *, github_commands=None):
    cfg, ctx = run["config"], run["context"]
    if "merge" in ctx:
        from .merge_help import prompt

        return staff_header(run["id"]) + prompt(ctx["merge"]["case"])
    project = ctx.get("project")
    role = cfg["role"]
    texts = (
        ctx["base_prompts"]
        if project or "base_prompts" in ctx
        else prompt_templates.legacy_installation(role)
    )
    blocks = [texts[role], cfg["prompt"], cfg["cron_prompt"]]
    if not cfg.get("review"):
        blocks.append(texts["forum"])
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
        if role == "RepairService":
            blocks.append("For a new fault, check postponed repairs for this symptom before preparing a fix.")
        blocks.append(
            f"You were mentioned on Forum topic {case['topic']}. "
            "This turn is for this discussion only. After help, call forum.read with this topic ID. "
            "If already closed, stop. Check relevant evidence and answer in this same topic with "
            "forum.reply or forum.close. A chat summary alone does not reach the participants. "
            "If a decision is needed, explain the options and mention the responsible participant."
        )
    if project:
        blocks.append(
            "Project\n" + encode({k: project[k] for k in ("name", "operator", "label", "resources")})
        )
    blocks.append(
        "Use galere_staff with action help first. Discover galere_staff with tool_search if deferred. "
        "End this pass with a short summary of actions and unresolved items."
    )
    return staff_header(run["id"]) + "\n\n".join(b for b in blocks if b)
