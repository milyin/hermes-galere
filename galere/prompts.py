"""Versioned instructions with separate role, project and invocation inputs."""

from urllib.parse import quote

from . import VERSION, prompt_templates, protocol, steps, workspace
from .roadmap import marker
from .store import encode


def instructions(cfg, names):
    return {key: cfg["base_prompts"][key] for key in sorted(names)}


def installation_instructions(role, texts):
    return {key: prompt_templates.installed(texts, key) for key in (role, "forum")}


def staff_chat(role, config, *, installation=None):
    if installation is None:
        base = instructions(config, (role, "forum"))
        texts = prompt_templates.managers(config)
        extra = [
            prompt_templates.render(texts, "staff_chat"),
            prompt_templates.render(texts, "staff_assignment", {k: config[k] for k in ("name", "operator")}),
        ]
    else:
        base = installation_instructions(role, installation)
        extra = [prompt_templates.installed(installation, "staff_chat")]
    parts = [base[role], config["staff"][role]["prompt"], base["forum"], *extra]
    return "\n\n".join(filter(None, parts))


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
    feedback = protocol.turn_feedback(ctx)
    corrections = prompt_templates.corrections(ctx.get("prompt_templates"))
    if stage:
        blocks.append(render("held_issues", issues=ctx["leave_unchanged"]))
    if template:
        blocks.append(
            render("operation_prompt", operation=steps.render(template, ctx["contract"], fragments))
        )
    if "recovery" in ctx:
        blocks.append(prompt_templates.recovery(fragments, ctx["recovery"]))
    positive = [key for key, output in steps.publications(cfg).items() if output in {"review", "findings"}]
    if positive and run["card"]:
        blocks.append(
            render("private_evidence", choices=", ".join(positive), folder=workspace.evidence_name(run))
        )
    if ctx.get("scope_review"):
        blocks.append(render("fresh_review"))
    elif "restart_review" in ctx:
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
    if findings := feedback.get("findings"):
        name = "report_reason" if stage else "feedback"
        blocks.append(prompt_templates.render(corrections, name, {"reason": encode(findings)}))
    if findings := feedback.get("blocking_findings"):
        blocks.append(prompt_templates.render(corrections, "feedback", {"reason": encode(findings)}))
    if feedback.get("rework"):
        blocks.append(prompt_templates.render(corrections, "delivery_rework", {"data": feedback["rework"]}))
    for name in ("approval_changed", "reassess"):
        if feedback.get(name):
            blocks.append(prompt_templates.render(corrections, name))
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
    allowed = ctx.get("contract") or protocol.schedule(fragments)
    if run["purpose"] == "resend":
        if fault := feedback.get("fault"):
            blocks.append(protocol.correction(corrections, allowed, fault))
        blocks.append(prompt_templates.render(corrections, "resend", {"request": run["request"]}))
    if history:
        blocks.append(history)
    if routine:
        # A small local model may copy an example as its answer. Keep the actual assignment
        # last, and keep the final reply contract out of the tool selection turn.
        blocks.append(prompt_templates.ollama_text(ctx, "ollama_task", task=cfg["cron_prompt"]))
        name = "ollama_plan" if cfg.get("ollama_shell") else "ollama_reply"
        blocks.append(prompt_templates.ollama_text(ctx, name, request=run["request"]))
        return "\n\n".join(b for b in blocks if b)
    preferred = next(
        (k for k in ("ready", "accept") if k in allowed),
        next((k for k in allowed if k != "blocked"), next(iter(allowed))),
    )
    required = allowed[preferred].get("require", [])
    example = {"request": run["request"], "status": preferred}
    if run["card"]:
        sample = render("example_link")
        example["links"] = protocol.example_links(run, preferred, sample)
        if "recovery" in ctx and steps.publication(cfg, preferred) == "delivery":
            example["delivery_heads"] = {example["links"].get("delivery", sample): "<tested commit SHA>"}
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


def staff_header(run_id):
    """Identify the composed message independently of editable instructions."""
    return f"[galere:staff:{run_id}]\n\n"


def repair_review(texts, repair):
    return prompt_templates.installed(texts, "repair_review", repair=repair, read_id=repair, replaces=repair)


def staff(run, *, github_commands=None):
    cfg, ctx = run["config"], run["context"]
    header = staff_header(run["id"])
    if "merge" in ctx:
        return header + prompt_templates.installed(
            prompt_templates.reserved_installation(ctx), "repair_merge", case=ctx["merge"]["case"]
        )
    project = ctx.get("project")
    role = cfg["role"]
    if project:
        texts = prompt_templates.managers(ctx)
        schema = prompt_templates.MANAGERS
    else:
        texts = prompt_templates.reserved_installation(ctx)
        schema = prompt_templates.INSTALLATION

    def fragment(name, **values):
        return prompt_templates.render(texts, name, values, schema=schema)

    base = ctx.get("base_prompts") or prompt_templates.legacy_installation(role)
    blocks = [base[role], cfg["prompt"], cfg["cron_prompt"]]
    if not cfg.get("review"):
        blocks.append(base["forum"])
    if github_commands:
        commands = "\n".join(f"{repo}  {command}" for repo, command in github_commands.items())
        blocks.append(fragment("github_commands", commands=commands))
        if "forum" not in ctx:
            blocks.append(fragment("github_query", label=quote(project["label"], safe="")))
    if case := ctx.get("forum"):
        if role == "RepairService":
            blocks.append(fragment("repair_postponed"))
        blocks.append(fragment("staff_mention", topic=case["topic"]))
    if project:
        facts = {k: project[k] for k in ("name", "operator", "label", "resources")}
        blocks.append(fragment("staff_project", project=facts))
    blocks.append(fragment("staff_summary"))
    return header + "\n\n".join(filter(None, blocks))
