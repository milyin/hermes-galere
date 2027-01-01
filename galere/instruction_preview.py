"""Render instructions from configuration with wholly synthetic invocation data."""

from . import logs, ollama, ollama_prompts, ollama_shell, prompts, protocol, staff, steps
from . import prompt_templates as templates
from .config import Project, Worker, settings
from .reassessment import REVIEW_ACTIONS
from .staff_actions import COMMANDS, COMMON
from .store import Error

REPO = "example/widget"
ISSUE = f"https://github.com/{REPO}/issues/10"
PULL = f"https://github.com/{REPO}/pull/11"
LINKS = {"task": ISSUE}
REQUEST = "sample-request"
REPAIR = "sample-repair"
REPOSITORY = {"type": "github_repository", "name": REPO, "branch": "main"}
PROJECT = {
    "name": "Sample project",
    "operator": "example-operator",
    "label": "galere-example",
    "resources": [REPOSITORY],
}
CHECKOUTS = [
    dict(REPOSITORY, directory="<sample checkout>", config_variable="GH_CONFIG_DIR", actor="example[bot]")
]
PLANNING = {
    "trigger": "schedule",
    "objectives": [{"links": LINKS, "priority": 50, "reason": "<sample finding>", "checking": False}],
    "priority_ties": [],
    "recent_results": [],
    "leave_unchanged": [],
    "pending_reports": [],
}
ASSESSMENT = {"plan": ["<sample criterion>"], "subtasks": {ISSUE: "open"}}
PROJECT_STAFF = ("GitHubManager", "ProjectManager")
INSTALLATION_STAFF = ("Technician", "RepairService")


CARD_MODES = {
    "step",
    "retry",
    "conflict",
    "fresh_review",
    "restart_review",
    "recovery",
    "quiet_resume",
    "rework",
    "approval_changed",
    "reassess",
    "dialogue",
}

# These reply errors can occur on any card position. Other examples depend on
# the task kind, publications, or fields declared by the selected position.
_RETRY_FIELDS = {
    **dict.fromkeys(("missing", "json", "unknown", "evidence", "interrupted", "lost"), "/"),
    **{name: f"/{name}" for name in ("request", "status", "reason")},
    "link_name": "/links",
    "task": "/links/task",
    "original": "/links/task",
    "format": "/memory",
}

# The validator gives these link fields a specific correction when missing.
_NAMED_LINK_FIELDS = ("task", "report", "delivery", "proposal", "plan")


def _retry_fields(node, ctx, contract, *, external, allow_local):
    fields = dict(_RETRY_FIELDS)
    if allow_local and steps.has(node, "report"):
        fields["external"] = "/links/task"
    if steps.has(node, "report"):
        fields["report_only"] = "/links"
    if steps.has(node, "findings"):
        fields["findings"] = "/links/report"
    if any(choice.get("quiet_host") for choice in contract.values()):
        fields["quiet"] = "/quiet_host"

    for output in dict.fromkeys(steps.publications(node).values()):
        if output not in ("delivery", "report", "review") or external:
            fields["signed_" + steps.duty(output)] = steps.field_path(output)
        if output not in ("delivery", "report") or external:
            fields["receipt"] = "/"
    if external and steps.has(node, "delivery"):
        fields["draft_delivery"] = steps.field_path("delivery")
    if steps.has(node, "review", "findings"):
        fields.update(dict.fromkeys(("workspace", "checkout", "scratch", "selection"), "/status"))

    # Dispatch keeps these original links when the reply supplies a links map.
    retained = set(ctx["links"])
    required = {
        field.removeprefix("links.")
        for choice in contract.values()
        for field in choice.get("require", [])
        if field.startswith("links.")
    }
    for name in _NAMED_LINK_FIELDS:
        if name in required or name in retained:
            fields[name] = f"/links/{name}"
    if named := sorted(required.difference(_NAMED_LINK_FIELDS)):
        fields["required"] = "/links/" + named[0]

    available = templates.corrections(ctx["prompt_templates"])
    return {code: field for code, field in sorted(fields.items()) if "reply_" + code in available}


def _new_run(agent, name, ctx, *, project=True, card=False, purpose="schedule"):
    return {
        "id": "sample-run",
        "request": REQUEST,
        "worker": name,
        "project": "sample-project" if project else "",
        "card": "sample-card" if card else None,
        "purpose": purpose,
        "config": agent,
        "context": ctx,
    }


def _project_context(cfg):
    return {
        "project": {**PROJECT, "instructions": cfg["instructions"]},
        "prompt_templates": cfg.get("prompt_templates", {}),
        "links": {},
    }


def _node(cfg, snap, data):
    if "operation" in data and not snap:
        name = data["operation"]
        definition = cfg["steps"].get(name)
        if definition:
            return {**definition, "step": name, "publications": steps.outputs(definition)}, None, None
        raise Error("Choose an operation from this workflow.")
    source = snap or cfg
    pipe = data.get("pipeline") or (snap["active"] if snap else cfg["default_pipeline"])
    graph = source["pipelines"].get(pipe)
    if not graph:
        raise Error("Choose a pipeline from this workflow.")
    position = data.get("position") or (snap["state"] if snap and snap["active"] == pipe else graph["entry"])
    node = graph["states"].get(position)
    if not node or "step" not in node:
        raise Error("Choose a Worker position from this pipeline.")
    return steps.bind(node, source["steps"]), pipe, position


def _worker(cfg, snap, revision, external, data):
    mode = data["mode"]
    ctx = _project_context(cfg)
    from_card = mode in CARD_MODES
    retry_fields = None
    if from_card:
        node, pipe, position = _node(cfg, snap, data)
        source = snap or cfg
        name = node["worker"]
        agent = dict(source["workers"][name])
        ctx["base_prompts"] = (
            snap["base_prompts"]
            if snap
            else prompts.instructions(cfg, ("common", "github", agent["role"], "plan_format"))
        )
        if snap:
            ctx["project"]["instructions"] = snap["instructions"]
            ctx["prompt_templates"] = snap.get("prompt_templates", {})
            agent["prompt_version"] = snap.get("prompt_version", prompts.VERSION)
        ctx["links"] = dict(LINKS if external else {"task": "work:sample"})
        if mode == "dialogue":
            ctx["input"] = "<sample operator message>"
        else:
            agent.update(
                pipeline=pipe, step=position, definition=node["step"], publications=node["publications"]
            )
            ctx.update(step_prompt=node["prompt"], contract=protocol.step_contract(node, external=external))
            _card_example(node, agent, ctx, mode, external)
            if mode == "retry":
                retry_fields = _retry_fields(
                    node, ctx, ctx["contract"], external=external, allow_local=not snap or not external
                )
                correction = data.get("correction", "status")
                if not isinstance(correction, str) or correction not in retry_fields:
                    raise Error("Choose a reply correction applicable to this example.")
                if correction == "external" and external:
                    # Only saved and draft previews can choose a local sample.
                    ctx["links"]["task"] = "work:sample"
                    ctx["contract"] = protocol.step_contract(node, external=False)
                ctx["feedback"] = {
                    "fault": {"code": correction, "field": retry_fields[correction]},
                    "findings": "<sample prior findings>",
                }
    else:
        job = cfg["schedules"].get(data.get("job"))
        if not job or job["agent"] not in cfg["workers"]:
            raise Error("Choose a Worker schedule from this workflow.")
        name = job["agent"]
        agent = {**cfg["workers"][name], "cron_prompt": job["prompt"]}
        role = "Architect" if job.get("assignment") == "plan" else agent["role"]
        ctx["base_prompts"] = prompts.instructions(cfg, ("common", "github", role, "plan_format", "planning"))
        ctx["contract"] = protocol.schedule(ctx["prompt_templates"])
        if job.get("assignment") == "plan":
            ctx["planning"] = PLANNING
    agent.update(version=revision, cron_prompt=agent.get("cron_prompt", ""))
    purpose = {"dialogue": "dialogue", "retry": "resend"}.get(mode, "step" if from_card else "schedule")
    run = _new_run(agent, name, ctx, card=from_card, purpose=purpose)
    inputs = ["Sample checkout, identity, request, operator and project labels"]
    memory = ""
    if from_card and mode != "dialogue":
        inputs.append("Sample task links, dependency sources, acceptance evidence and prior Worker memory")
        memory = "<sample Worker memory>"
        ctx["dependencies"] = [{"task": f"https://github.com/{REPO}/issues/9"}]
        ctx["evidence"] = "<sample acceptance evidence>"
    if mode == "dialogue":
        inputs.append("Sample operator message. The active conversation is supplied by the harness.")
    if mode == "schedule" and "planning" in ctx:
        inputs.append("Sample objectives, recent results, pending reports and held issues")
    if from_card and mode not in {"step", "dialogue"}:
        inputs.append("Sample facts for the selected condition")
    git_history = None
    if agent["harness"] == "ollama" and not agent.get("ollama_shell"):
        git_history = "<sample Git history>"
        inputs.append("Sample Git history")
    user = prompts.worker(run, memory, CHECKOUTS, git_history=git_history)
    base_keys = [
        key
        for key in ("common", "github", "planning", "plan_format")
        if (
            key in {"common", "github"}
            or (key == "planning" and "planning" in ctx)
            or (
                key == "plan_format"
                and ("planning" in ctx or "assessment" in ctx or agent.get("report_stage") == "apply")
            )
        )
    ]
    if "step_prompt" not in ctx:
        base_keys.append("Architect" if "planning" in ctx else agent["role"])
    sources = {"Project base prompts": base_keys}
    if mode != "dialogue":
        sources["Workers"] = [name]
        sources["Project settings"] = ["Project instructions"]
    if from_card and mode != "dialogue":
        sources["Operations"] = [node["step"]]
    elif not from_card:
        sources["Schedules"] = [data["job"]]
    result = {"messages": [{"role": "user", "content": user}], "runtime": inputs, "sources": sources}
    if retry_fields is not None:
        result["corrections"] = list(retry_fields)
    if agent["harness"] == "ollama":
        on = node.get("on", {}) if from_card else {}
        if ollama.only_blocked_without_publication(run) and (
            not on or on["blocked"].get("wait") == "resolution"
        ):
            result.update(messages=[], notice=ollama.PUBLICATION_REQUIRED)
            return result, ctx["prompt_templates"]
        earlier = (
            [{"role": "user", "content": "<sample prior turn>"}] if mode in {"dialogue", "retry"} else []
        )
        result = _local(run, user, data, result, earlier=earlier)
    return result, ctx["prompt_templates"]


def _card_example(node, agent, ctx, mode, external):
    links = ctx["links"]
    for output, fields in {
        "review": {"delivery": PULL},
        "proposal": {"report": ISSUE + "#issuecomment-1"},
        "plan": {
            "report": ISSUE + "#issuecomment-1",
            "proposal": ISSUE + "#issuecomment-2",
            "approval": ISSUE + "#issuecomment-3",
        },
        "findings": {"plan": ISSUE + "#issuecomment-4"},
    }.items():
        if steps.has(node, output) and (output != "review" or external):
            links.update(fields)
    if steps.has(node, "proposal", "plan"):
        agent["report_stage"] = "apply" if steps.has(node, "plan") else "review"
        ctx["leave_unchanged"] = [f"https://github.com/{REPO}/issues/12"]
    if steps.has(node, "assessment"):
        ctx["assessment"] = ASSESSMENT
    if steps.has(node, "findings"):
        ctx["verification"] = {"unrelated": [f"https://github.com/{REPO}/issues/13"]}
    if mode in {"conflict", "fresh_review", "restart_review"} and not (
        external and steps.has(node, "review")
    ):
        raise Error("Choose an external delivery review position for this condition.")
    if mode == "conflict":
        ctx["conflict"] = {
            "url": PULL,
            "base": "5" * 40,
            "preceding_heads": ["4" * 40],
            "evidence": {"pulls": {PULL: {"head": "2" * 40, "approved_head": "1" * 40}}},
            "heads": {PULL: "3" * 40},
        }
    elif mode == "fresh_review":
        ctx["fresh_review"] = True
    elif mode == "restart_review":
        ctx["restart_review"] = {"task": ISSUE, "delivery": PULL}
    elif mode in {"recovery", "rework"}:
        if not external or not steps.has(node, "delivery"):
            raise Error("Choose an external delivery position for this condition.")
        if mode == "recovery":
            ctx["recovery"] = {PULL: {"recorded": "1" * 40, "observed": "2" * 40}}
        else:
            ctx["feedback"] = {
                "rework": {
                    "url": PULL,
                    "head": "2" * 40,
                    "repository": REPO,
                    "branch": "main",
                    "base": "1" * 40,
                    "ci": {
                        "name": "Tests",
                        "state": "failed",
                        "url": f"https://github.com/{REPO}/actions/runs/50",
                    },
                    "landed": [],
                }
            }
    elif mode == "quiet_resume":
        if not any(choice.get("quiet_host") for choice in ctx["contract"].values()):
            raise Error("Choose a position with an eligible wait-for-resolution choice.")
        ctx["quiet_host"] = {"max_busy_cpus": 1}
        ctx["feedback"] = {"findings": "<sample continuation after a quiet host wait>"}
    elif mode == "approval_changed":
        if not steps.has(node, "proposal", "plan"):
            raise Error("Choose a report proposal or plan position for this condition.")
        ctx["feedback"] = {"approval_changed": True}
    elif mode == "reassess":
        if not steps.has(node, "assessment"):
            raise Error("Choose an umbrella assessment position for this condition.")
        ctx["feedback"] = {"reassess": True}


def _local(run, user, data, result, *, earlier=()):
    backend = data.get("backend", "http")
    if backend not in ("http", "cpu"):
        raise Error("Choose the HTTP or CPU backend.")
    turn = ollama_prompts.components(run, user, earlier=earlier, backend=backend)
    result.update(messages=turn.messages, tools=turn.tools if backend == "http" else [])
    if run["purpose"] != "dialogue" and (not run["config"].get("ollama_shell") or not turn.tools):
        schema = ollama._schema(run)
        if run["config"].get("ollama_shell"):
            result["reply_schema"] = ollama_shell.routine_schema(schema)
            result["followup_schema"] = schema
        else:
            result["reply_schema"] = schema
    if earlier:
        result["runtime"].append("Sample prior turns. Live conversation history is private.")
    if turn.followup:
        result["followup"] = turn.followup
        result["final_system"] = turn.final_system
        result["runtime"].append("Shell calls and their results are supplied between requests.")
        result["followup_when"] = (
            "When the command limit is reached" if turn.tools else "After the routine shell command"
        )
    return result


def _staff(store, cfg, data, *, project):
    mode = data["mode"]
    schedules = cfg["schedules"] if project else {"technician": cfg["technician"]}
    job = schedules.get(data.get("job")) if mode == "staff_schedule" else None
    role = job["agent"] if job else data.get("role")
    roles = PROJECT_STAFF if project else INSTALLATION_STAFF
    if role not in roles or (mode == "staff_schedule" and not job):
        raise Error("Choose a Staff role or schedule in this scope.")
    if mode in {"repair", "proposal"} and role != "RepairService":
        raise Error("Choose Repair Service for this example.")
    texts, warning = templates.interactive(store.root)
    if warning and mode != "chat":
        raise Error(warning.partition(" Using packaged Staff defaults.")[0])
    ctx = _project_context(cfg) if project else {}
    ctx["installation_templates"] = texts
    agent = dict(cfg["staff"][role], role=role, cron_prompt=job["prompt"] if job else "")
    source = {"Project Staff" if project else "Services": [role]}
    if job:
        source.setdefault("Schedules" if project else "Services", []).append(data["job"])
    runtime = ["Sample run and project details"] if project else ["Sample run identifier"]
    if mode == "chat":
        content = prompts.staff_chat(role, {**cfg, **PROJECT}, installation=None if project else texts)
        content = "\n\n".join(filter(None, (content, warning)))
        channel = "context"
        runtime.append("The chat message and conversation are supplied by Hermes.")
    else:
        channel = "user"
        ctx["base_prompts"] = (
            prompts.instructions(cfg, (role, "forum"))
            if project
            else prompts.installation_instructions(role, texts)
        )
        if mode == "mention":
            ctx["forum"] = {"topic": "sample-topic"}
            runtime.append("Sample Forum topic ID. The actual thread is available through the tool.")
        elif mode == "proposal":
            ctx["merge"] = {
                "case": {
                    "file": "workflow.yaml",
                    "base": "prompt: A",
                    "ours": "prompt: B",
                    "installed": "prompt: C",
                    "merged": "<<<<<<< draft\nprompt: B\n=======\nprompt: C\n>>>>>>> installed",
                }
            }
            runtime.append("Sample YAML merge case. Real proposals are excluded from prompt logs.")
        elif mode == "repair":
            agent["review"] = REPAIR
            agent["cron_prompt"] = prompts.repair_review(texts, REPAIR)
            runtime.append("Sample repair ID. The actual repair evidence is available through the tool.")
        commands = None
        if role == "GitHubManager":
            commands = {REPO: "gh issue list --repo " + REPO}
            runtime.append("Sample repository and GitHub command")
        content = prompts.staff(_new_run(agent, role, ctx, project=project), github_commands=commands)
    result = {"messages": [{"role": channel, "content": content}], "sources": source, "runtime": runtime}
    if project:
        source["Project base prompts"] = [role, "forum"]
    if mode == "proposal":
        result["restrictions"] = templates.installed(texts, "repair_merge_only")
    else:
        result["tools"] = [staff.tool_schema(texts)]
        actions = COMMON + COMMANDS[role]
        repair = REPAIR if mode == "repair" else None
        if repair:
            actions = [key for key in actions if key in REVIEW_ACTIONS]
        result["help"] = staff.action_help(
            role, actions, texts, managers=templates.managers(cfg) if project else None, repair=repair
        )
        topic = {"topic": "sample-topic"} if mode == "mention" else None
        result["first_read"] = staff.first_read(role, repair=repair, topic=topic)

    return result, cfg.get("prompt_templates", {})


def read(tx, store, data, profile=None):
    scope = data.get("scope")
    mode = data.get("mode")
    if not isinstance(mode, str):
        raise Error("Choose an instruction example.")
    snap, external = None, True
    project = data.get("project")
    if scope == "installation" and not profile:
        cfg, revision, project = settings(tx), None, None
    elif scope in ("draft", "saved", "captured") and project:
        if profile and profile["project"] != project:
            raise Error("Open this project in the default Hermes profile to review its instructions.")
        current = tx.project(project)
        cfg, revision = current["config"], current["revision"]
        if scope == "draft":
            if revision != data.get("revision"):
                raise Error("The project changed. Reload or review the saved instructions.")
            draft = data["config"]
            if "operation" in data:
                name = data["operation"]
                definition = draft["steps"].get(name)
                if not definition:
                    raise Error("Choose an operation from this workflow.")
                fields = {
                    "base_prompts": draft["base_prompts"],
                    "instructions": draft["instructions"],
                }
                if "prompt_templates" in draft:
                    fields["prompt_templates"] = draft["prompt_templates"]
                cfg = Project.parse({**cfg, **fields})
                worker = definition["worker"]
                cfg["workers"][worker] = Worker.parse(draft["workers"][worker])
                try:
                    steps.check_definition(name, definition, cfg["workers"])
                except ValueError as exc:
                    raise Error(str(exc)) from None
                cfg["steps"][name] = definition
            else:
                cfg = Project.parse(draft)
        elif scope == "captured":
            card = tx.card(data["card"])
            snap = card["snapshot"]
            if card["project"] != project or not snap or "workers" not in snap:
                raise Error("Choose a started card with captured instructions from this project.")
            revision, external = snap["version"], bool(card["source"])
            if "prompt_templates" not in snap and tx.one(
                """SELECT 1 FROM runs WHERE card=? AND generation=?
                    AND json_extract(config,'$.legacy_quiet_host')=1 LIMIT 1""",
                card["id"],
                card["generation"],
            ):
                snap = {**snap, "prompt_templates": templates.legacy(True)}
            if data.get("capture") != snap["revision"]:
                raise Error("The captured workflow changed. Refresh the card.")
    else:
        raise Error("Choose a project workflow or open Settings in the default Hermes profile.")

    with templates.rendered_templates() as names:
        if scope == "installation" and mode == "standalone":
            text = templates.local_instructions(store.root)
            run = _new_run(
                {}, "Ollama", {"installation_templates": text, "contract": protocol.schedule()}, project=False
            )
            result = _local(
                run,
                "<sample local task>",
                data,
                {
                    "runtime": ["Sample task text. Standalone tasks have no project context."],
                    "sources": {},
                },
            )
            project_templates = {}
        elif scope == "installation" or mode in {"chat", "mention", "staff_schedule"}:
            if snap or mode not in {"chat", "mention", "staff_schedule", "repair", "proposal"}:
                raise Error("Choose a Staff example in this scope.")
            result, project_templates = _staff(store, cfg, data, project=bool(project))
        elif mode in CARD_MODES or (mode == "schedule" and not snap):
            result, project_templates = _worker(cfg, snap, revision, external, data)
        else:
            raise Error("Choose a Worker example in this scope.")

    result.update(
        scope=scope,
        revision=revision,
        templates={
            name: source if source == "installation" or name in project_templates else "packaged fallback"
            for name, source in names.items()
        },
    )
    # Interpolated values are synthetic. Apply the same redaction used for previews
    # of execution detail to administrator-authored text as well.
    return _redact(result)


def _redact(value):
    if isinstance(value, str):
        return logs.redact(value)
    if isinstance(value, list):
        return [_redact(v) for v in value]
    if isinstance(value, dict):
        return {key: _redact(v) for key, v in value.items()}
    return value
