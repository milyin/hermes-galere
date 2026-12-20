"""Pipeline documents and captured graphs. No workspace I/O or role-based routing."""

from __future__ import annotations

import hashlib
import re
from copy import deepcopy

from . import documents, step_templates, steps
from .steps import NAME
from .store import Error, encode

# Public contracts for the built-in adapters. Their names describe the job to do.
OPERATIONS = {
    **{k: ["verified", "invalid", *(["stale"] if k in steps.STALE else [])] for k in steps.PUBLICATIONS},
    "subtasks": ["done", "pending"],
    "prerequisites": ["satisfied", "pending"],
    "targets": ["verified", "incomplete", "stale", "invalid"],
    "verify_delivery": ["verified", "pending", "stale"],
    "verify_plans": ["verified", "incomplete", "stale"],
    "verify_objective": ["verified", "incomplete", "stale"],
    "close": ["closed", "pending", "stale"],
}
WAITS = {
    "delivery": ["approve", "revise", "approve_local"],
    "proposal": ["approve", "revise", "stale"],
    "objective": ["approve", "revise", "stale"],
}
ASSIGNMENTS = {
    "task": "Follow this step’s instructions",
    "develop": "Publish a delivery or findings",
    "review": "Check a proposed delivery",
    "merge": "Integrate approved deliveries",
    "propose": "Discuss a report",
    "apply": "Apply an agreed proposal",
    "assess": "Assess an objective",
    "verify_goal": "Independently review an objective",
}
ASSIGNMENT_ROLES = {
    "develop": "Developer",
    "review": "Reviewer",
    "verify_goal": "Reviewer",
    "merge": "Merger",
    "propose": "Architect",
    "apply": "Architect",
    "assess": "Architect",
    "plan": "Architect",
}
INPUTS = {
    "task": "Work on a task or delivery",
    "report": "Discuss a published report on the original task",
    "objective": "Check the goal of an umbrella",
}
# The UI and the validator use the same operation contracts. The actor denotes
# whose credentials, if any, can authorize the workspace checks or writes.
CHECKS = {
    **steps.PUBLICATIONS,
    "subtasks": (
        "Wait for subtasks",
        "Card engine",
        "Required links and their outcomes. An empty list passes immediately.",
    ),
    "prerequisites": (
        "Check prerequisites",
        "Card engine",
        "All implementation prerequisites must be closed.",
    ),
    "targets": (
        "Check integrated targets",
        "Assessing Worker",
        "The assessment, required tasks and current target revisions.",
    ),
    "verify_delivery": (
        "Verify delivery",
        "GitHub Manager",
        "Approved heads, integration targets and current consent.",
    ),
    "verify_plans": (
        "Verify plan updates",
        "Applying Worker",
        "Check the signed plan updates and current operator agreement.",
    ),
    "verify_objective": (
        "Verify the whole goal",
        "GitHub Manager",
        "The current goal, reviewed targets, independent findings and operator agreement.",
    ),
    "close": (
        "Close the source and card",
        "Applying Worker for reports, otherwise GitHub Manager",
        "Verified evidence and current agreement. Also wait for participating installations.",
    ),
    "delivery": (
        "Delivery decision",
        "GitHub Manager",
        "A human decision on the reviewed revisions. Use approve_local for work without a delivery.",
    ),
    "proposal": (
        "Proposal decision",
        "GitHub Manager",
        "A human reply to the latest signed proposal on the original issue.",
    ),
    "objective": (
        "Whole goal decision",
        "GitHub Manager",
        "A human decision after an independent review of every acceptance criterion.",
    ),
}
KINDS = {
    **steps.KINDS,
    "propose": "report",
    "proposal": "report",
    "apply": "report",
    "verify_plans": "report",
    "assess": "objective",
    "verify_goal": "objective",
    "targets": "objective",
    "objective": "objective",
    "verify_objective": "objective",
    "merge": "task",
    "delivery": "task",
    "verify_delivery": "task",
}
REQUIRED = {
    "propose": {"ready": ["links.proposal"]},
    "apply": {"ready": ["links.plan"]},
    "assess": {"ready": ["links.plan"], "more_work": ["links.plan"]},
    "verify_goal": {"accept": ["links.report"], "decline": ["links.report"]},
}
EXTERNAL = {"develop": {"ready": ["links.delivery"]}}


def catalog():
    return {
        "role_prompts": steps.ROLE_PROMPTS,
        "inputs": INPUTS,
        "publications": steps.OUTPUTS,
        "builtins": ["subtasks", "close"],
        "publication_checks": sorted(steps.REPLY_CHECKS),
        "inputs_required": steps.REQUIRED,
        "external_inputs": steps.EXTERNAL,
        "waits": WAITS,
        "operations": OPERATIONS,
        "checks": {k: {"title": t, "actor": a, "inputs": i} for k, (t, a, i) in CHECKS.items()},
        "kinds": KINDS,
        "required": REQUIRED,  # Historical card graphs
        "external": EXTERNAL,
    }


def vocabulary():
    return {
        "ready": {"description": "The assignment is complete."},
        "report": {
            "description": "Finished without a mergeable delivery. Provide the published report.",
            "require": ["links.report"],
        },
        "accept": {"description": "Independent review passed."},
        "decline": {"description": "Return the work with findings."},
        "blocked": {"description": "Cannot proceed. Explain what is missing.", "require": ["reason"]},
        "more_work": {"description": "The goal needs more work. Publish the revised list of tasks."},
        "stale": {"description": "The evidence or agreement is no longer current."},
    }


def to(state, *require):
    return {"to": state, **({"require": list(require)} if require else {})}


def node(selector, **on):
    return {**selector, "on": {k: to(v) if isinstance(v, str) else v for k, v in on.items()}}


def operation(name, **on):
    if "pending" in OPERATIONS[name]:
        on["pending"] = {"wait": "event"}
    return node({"operation": name}, **on)


def close(reassess):
    return operation("close", closed={"complete": True}, stale=reassess)


# The following constructors are only for old project documents and cards.
def worker(name, assignment="task", **on):
    return node({"worker": name, "assignment": assignment}, **on, blocked={"wait": "resolution"})


def delivery(steps, merger, roles, report):
    """Translate a linear route once. After conversion all destinations are explicit."""
    ids = []
    actions = []
    for name in steps:
        action = {"Developer": "develop", "Reviewer": "review"}.get(roles.get(name), "task")
        ids.append(action if action not in ids else f"{action}-{len(ids) + 1}")
        actions.append(action)
    start = next((key for key, a in zip(ids, actions) if a == "develop"), ids[0])
    states = {}
    for key, action, name, following in zip(ids, actions, steps, [*ids[1:], "decision"]):
        if action == "review":
            states[key] = worker(name, action, accept=following, decline=start)
        elif action == "develop":
            states[key] = worker(name, action, ready=following, report={"pipeline": report})
        else:
            states[key] = worker(name, ready=following)
    states.update(
        decision={
            **node({"wait": "delivery"}, approve="check", revise=start, approve_local="verify"),
            "stackable": True,
        },
        check={**operation("prerequisites", satisfied="merge"), "stackable": True},
        merge={
            **worker(merger, "merge", ready="verify", decline=start, stale="decision"),
            "stackable": True,
            "requires_closed": True,
        },
        verify={**operation("verify_delivery", verified="close", stale="decision"), "stackable": True},
        close=close("decision"),
    )
    return {"entry": ids[0], "states": states}


def discussion(architect):
    return {
        "input": "report",
        "entry": "propose",
        "states": {
            "propose": worker(architect, "propose", ready=to("decision", "links.proposal")),
            "decision": node({"wait": "proposal"}, approve="apply", revise="propose", stale="propose"),
            "apply": worker(architect, "apply", ready=to("verify", "links.plan"), stale="propose"),
            "verify": operation("verify_plans", verified="close", incomplete="apply", stale="propose"),
            "close": close("propose"),
        },
    }


def umbrella(architect, reviewer):
    return {
        "input": "objective",
        "entry": "tasks",
        "states": {
            "tasks": operation("subtasks", done="assess"),
            "assess": worker(
                architect, "assess", ready=to("targets", "links.plan"), more_work=to("tasks", "links.plan")
            ),
            "targets": operation("targets", verified="review", incomplete="tasks", stale="assess"),
            "review": worker(
                reviewer,
                "verify_goal",
                accept=to("decision", "links.report"),
                decline=to("assess", "links.report"),
            ),
            "decision": node({"wait": "objective"}, approve="verify", revise="assess", stale="assess"),
            "verify": operation("verify_objective", verified="close", incomplete="tasks", stale="assess"),
            "close": close("assess"),
        },
    }


def default_pipelines():
    return {
        "standard": delivery(
            ["Developer", "Reviewer"], "Merger", {"Developer": "Developer", "Reviewer": "Reviewer"}, "Report"
        ),
        "Report": discussion("Architect"),
        "umbrella": umbrella("Architect", "Reviewer"),
    }


def available(names, preferred):
    if preferred not in names:
        return preferred
    return next(f"{preferred}{i}" for i in range(2, len(names) + 2) if f"{preferred}{i}" not in names)


def upgrade(raw):
    """Convert v1 documents without assuming the built-in names are unused."""
    if not isinstance(raw, dict) or raw.get("version", 1) != 1:
        return raw
    cfg = deepcopy(raw)
    cfg["version"] = 2
    workers = cfg.get("workers")
    roles = {n: n for n in ("Developer", "Reviewer", "Merger", "Architect")}
    if isinstance(workers, dict):
        roles = {n: w.get("role", "Custom") for n, w in workers.items() if isinstance(w, dict)}
    reviewer = next((n for n, r in roles.items() if r == "Reviewer"), None)
    architect = next((n for n, r in roles.items() if r == "Architect"), "Architect")
    old = cfg.pop("pipelines", {"standard": {}})
    if not isinstance(old, dict) or not old or not all(isinstance(p, dict) for p in old.values()):
        raise ValueError("Provide at least one pipeline.")
    if any("states" in p for p in old.values()):
        if not all("states" in p for p in old.values()):
            raise ValueError("Use one pipeline format throughout the project.")
        return {**cfg, "pipelines": old}
    plans = [n for n, spec in old.items() if spec.get("tracking")]
    if len(plans) > 1:
        raise ValueError("Choose one existing tracking pipeline to migrate.")
    prior = plans[0] if plans else None
    target = prior if prior and prior != "planning" else available(old, "umbrella")
    if prior and isinstance(old[prior].get("steps"), list) and old[prior]["steps"]:
        architect = old[prior]["steps"][0]
    report = available(set(old) | {target}, "Report")
    retired = {n for n, role in roles.items() if role == "QA"}
    # A default v1 Worker could also have been referenced from a custom pipeline.
    if "workers" not in cfg:
        retired.add("QA")
    replacement = None
    if not reviewer and retired and isinstance(workers, dict):
        # A v1 team was allowed to omit the delivery Reviewer. Preserve the
        # independent verification model and App, excluding its obsolete prompt.
        original = old.get(prior, {}).get("steps")
        replacement = (
            next((n for n in original if isinstance(n, str) and n in retired), None)
            if isinstance(original, list)
            else None
        )
        replacement = replacement or sorted(retired)[0]
        reviewer = available(workers, "Reviewer")
        workers[reviewer] = {**workers[replacement], "role": "Reviewer", "prompt": ""}
        roles[reviewer] = "Reviewer"
    reviewer = reviewer or "Reviewer"
    if isinstance(workers, dict):
        for name in retired:
            workers.pop(name, None)
    if isinstance(cfg.get("schedules"), dict):
        for key, job in list(cfg["schedules"].items()):
            if isinstance(job, dict) and isinstance(job.get("agent"), str) and job["agent"] in retired:
                del cfg["schedules"][key]
    repos = cfg.get("repositories")
    for repo in [*(repos if isinstance(repos, list) else []), cfg.get("backup")]:
        if isinstance(repo, dict) and isinstance(repo.get("identities"), dict):
            if replacement and replacement in repo["identities"]:
                repo["identities"][reviewer] = repo["identities"][replacement]
            for name in retired:
                repo["identities"].pop(name, None)
    pipes = {}
    for name, spec in old.items():
        steps = spec.get("steps", ["Developer", "Reviewer"])
        if (
            set(spec) - {"steps", "delivery", "tracking"}
            or not isinstance(steps, list)
            or not 1 <= len(steps) <= 32
            or not all(isinstance(s, str) for s in steps)
            or not isinstance(spec.get("delivery", "Merger"), str)
        ):
            raise ValueError("Check the existing pipeline steps and delivery Worker.")
        if name != prior:
            pipes[name] = delivery(
                [reviewer if n in retired else n for n in steps],
                spec.get("delivery", "Merger"),
                roles,
                report,
            )
    pipes[report] = discussion(architect)
    pipes[target] = umbrella(architect, reviewer)
    cfg["pipelines"] = pipes
    cfg["umbrella_pipeline"] = target
    return cfg


def legacy(raw):
    """Expand v1 and v2 into the old inline format for one-time conversion."""
    cfg = upgrade(raw)
    if not isinstance(cfg, dict):
        raise ValueError("Check the project document.")
    definitions = cfg.get("signals", {})
    if not isinstance(definitions, dict):
        raise ValueError("Check the old result definitions.")
    return {
        **cfg,
        "signals": {**vocabulary(), **definitions},
        "pipelines": cfg.get("pipelines", default_pipelines()),
    }


def _definition(node, signals, defaults, workers, path, used):
    assignment = node.get("assignment", "task")
    if not isinstance(assignment, str) or assignment not in ASSIGNMENTS:
        raise ValueError(f"{path} · Check the original assignment.")
    worker = node["worker"]
    if not isinstance(worker, str) or not NAME.fullmatch(worker):
        raise ValueError(f"{path} references an unknown Worker.")
    # Let project validation locate missing Workers and malformed map keys.
    spec = workers.get(worker)
    role = spec.get("role", "Custom") if isinstance(spec, dict) else "Custom"
    extra = node.get("prompt", "")
    if not isinstance(extra, str) or len(extra) > 32000:
        raise ValueError(f"{path} · Check the original instructions.")
    choices = {}
    for key, route in node["on"].items():
        if key not in signals or not isinstance(route, dict):
            raise ValueError(f"{path} · Choose defined Worker results for each route.")
        spec = signals[key]
        steps.fields(route.get("require", []), path)
        fields = list(dict.fromkeys([*spec.get("require", []), *route.get("require", [])]))
        local = step_templates.CHOICES.get(assignment, {}).get(key)
        wording = spec["description"]
        if local:
            wording = local if wording == defaults.get(key, {}).get("description") else local + "\n" + wording
        choices[key] = {"prompt": wording}
        if fields:
            choices[key]["require"] = fields
        used.add(key)
    return {
        "worker": worker,
        "prompt": step_templates.template(assignment, role, extra),
        "choices": choices,
    }


def _publication_steps(pipes):
    """Make the old supervisor checks explicit without shadowing a user's step."""
    for name, p in pipes.items():
        states = p["states"]
        names = set(states)
        expanded = {}
        for pos, node in states.items():
            if not isinstance(pos, str) or not NAME.fullmatch(pos) or not isinstance(node, dict):
                raise ValueError("Check each original step and its name.")
            expanded[pos] = node
            if "worker" not in node:
                continue
            if not isinstance(node.get("on"), dict) or not isinstance(node.get("assignment", "task"), str):
                raise ValueError(f"{name} / {pos} · Check the original step fields.")
            for key, route in list(node["on"].items()):
                if not isinstance(route, dict):
                    raise ValueError(f"{name} / {pos} · Check the original destinations.")
                operation = steps.LEGACY.get(node.get("assignment"), {}).get(key)
                transfer = route.get("pipeline")
                if (
                    isinstance(transfer, str)
                    and p.get("input", "task") == "task"
                    and pipes.get(transfer, {}).get("input") == "report"
                ):
                    operation = "check_report"
                if operation not in steps.PUBLICATIONS or "wait" in route:
                    continue
                op_id = available(names, operation)
                names.add(op_id)
                opts = {"verified": {k: v for k, v in route.items() if k != "require"}, "invalid": to(pos)}
                if operation in steps.STALE:
                    fallback = pos
                    if operation in {"check_goal", "check_findings"} and "decline" in node["on"]:
                        prior = node["on"]["decline"]
                        if (
                            isinstance(prior, dict)
                            and isinstance(prior.get("to"), str)
                            and prior["to"] in states
                        ):
                            fallback = prior["to"]
                    opts["stale"] = to(fallback)
                expanded[op_id] = {"operation": operation, "on": opts}
                node["on"][key] = {
                    **to(op_id),
                    **({"require": route["require"]} if "require" in route else {}),
                }
        for point in expanded.values():
            if point.get("operation") == "targets" and isinstance(point.get("on"), dict):
                # Correct a malformed assessment in the same session by default.
                point["on"].setdefault("invalid", deepcopy(point["on"].get("stale", {})))
        p["states"] = expanded


def default_renames(pipes):
    """Preserve any custom names already in use, including case-sensitive pairs."""
    return {
        old: new
        for old, new, kind in (("standard", "develop", "task"), ("Report", "report", "report"))
        if old in pipes and new not in pipes and pipes[old].get("input", "task") == kind
    }


def rename_defaults(cfg):
    pipes = cfg["pipelines"]
    remap = default_renames(pipes)

    def name(key):
        return remap.get(key, key) if isinstance(key, str) else key

    cfg["pipelines"] = {name(k): v for k, v in pipes.items()}
    for p in pipes.values():
        for node in p["states"].values():
            if isinstance(node.get("on"), dict):
                for route in node["on"].values():
                    if isinstance(route, dict) and "pipeline" in route:
                        route["pipeline"] = name(route["pipeline"])
    cfg["default_pipeline"] = name(cfg.get("default_pipeline", "standard"))
    if isinstance(cfg.get("routes"), dict):
        cfg["routes"] = {k: name(v) for k, v in cfg["routes"].items()}


def project_graph(raw):
    """Convert each placement without changing its name or any destination."""
    if not isinstance(raw, dict):
        return raw
    if "version" not in raw and not {"pipelines", "signals", "steps"}.intersection(raw):
        names = raw.get("workers")
        if names is None or (
            isinstance(names, dict)
            and names.keys() >= {"Developer", "Reviewer", "Architect", "Merger"}
            and "QA" not in names
        ):
            cfg = {**documents.seed(), **raw}
            if cfg.get("default_pipeline") == "standard":
                cfg["default_pipeline"] = "develop"
            if isinstance(cfg.get("routes"), dict):
                cfg["routes"] = {
                    label: "develop" if name == "standard" else name for label, name in cfg["routes"].items()
                }
            return cfg
    if raw.get("version") == 3 or ("steps" in raw and "version" not in raw):
        if "steps" not in raw and "pipelines" not in raw:
            return {**documents.seed(), **raw}
        return raw
    if raw.get("version", 1) not in (1, 2):
        return raw
    if "steps" in raw or "choice_presets" in raw:
        raise ValueError("Use version 3 for reusable steps.")
    cfg = legacy(deepcopy(raw))
    workers = cfg.get("workers", {k: {"role": k} for k in ("Developer", "Reviewer", "Architect", "Merger")})
    if not isinstance(workers, dict) or not isinstance(cfg["pipelines"], dict):
        raise ValueError("Check the original Workers and pipelines.")
    registry, used, defaults = {}, set(), vocabulary()
    signals = cfg.pop("signals")
    for key, value in signals.items():
        if (
            not isinstance(key, str)
            or not NAME.fullmatch(key)
            or not isinstance(value, dict)
            or set(value) - {"require", "description"}
            or not isinstance(value.get("description"), str)
            or not 1 <= len(value["description"].strip()) <= 1000
        ):
            raise ValueError("Check the old result names and descriptions.")
        steps.fields(value.get("require", []), key)
        if not set(defaults.get(key, {}).get("require", [])).issubset(value.get("require", [])):
            raise ValueError(f"Result {key} · Keep the required fields.")
    for name, p in cfg["pipelines"].items():
        if (
            not isinstance(name, str)
            or not NAME.fullmatch(name)
            or not isinstance(p, dict)
            or not isinstance(p.get("states"), dict)
        ):
            raise ValueError("Check each pipeline and its steps.")
    _publication_steps(cfg["pipelines"])
    for name, p in cfg["pipelines"].items():
        for pos, node in p["states"].items():
            if "worker" not in node:
                continue
            path = f"{name} / {pos}"
            if set(node) - {
                "worker",
                "prompt",
                "assignment",
                "on",
                "stackable",
                "requires_closed",
            } or not isinstance(node.get("on"), dict):
                raise ValueError(f"{path} · Check the original step fields.")
            definition = _definition(node, signals, defaults, workers, path, used)
            label = "verify_goal" if node.get("assignment") == "verify_goal" and pos == "review" else pos
            if not isinstance(label, str) or not NAME.fullmatch(label):
                raise ValueError("Check the original step names.")
            candidate = label
            for index in range(2, len(registry) + 3):
                if candidate not in registry or registry[candidate] == definition:
                    break
                candidate = label[: 48 - len(str(index))] + str(index)
            registry[candidate] = definition
            for route in node["on"].values():
                route.pop("require", None)
            p["states"][pos] = {
                "step": candidate,
                **{k: v for k, v in node.items() if k in {"stackable", "requires_closed", "on"}},
            }
    # Keep even unused project-specific vocabulary as editable starting points
    # for the next new choice, without silently attaching it to any Worker.
    presets = {
        k: {"prompt": v["description"], **({"require": v["require"]} if v.get("require") else {})}
        for k, v in signals.items()
        if k not in used and defaults.get(k) != v
    }
    rename_defaults(cfg)
    return {**cfg, "version": 3, "steps": registry, "choice_presets": presets}


def _node(key, state, registry, kind):
    if not isinstance(state, dict) or set(state) - {
        "step",
        "operation",
        "wait",
        "on",
        "stackable",
        "requires_closed",
    }:
        raise ValueError(
            f"{key} · Choose an operation and configure its destinations here. Edit instructions in Operations."
        )
    selectors = state.keys() & {"step", "operation", "wait"}
    if len(selectors) != 1 or not isinstance(state[next(iter(selectors))], str):
        raise ValueError(f"{key} · Choose one predefined step, event or operation.")
    if any(type(state.get(k, False)) is not bool for k in ("stackable", "requires_closed")):
        raise ValueError(f"{key} · Choose whether stacking is allowed.")
    routes = state.get("on")
    if not isinstance(routes, dict) or not routes or len(routes) > 64:
        raise ValueError(f"{key} · Add a destination for each choice.")
    if "step" in state:
        if state["step"] not in registry:
            raise ValueError(f"{key} · Select an operation that exists in Operations.")
        step = registry[state["step"]]
        missing = step["choices"].keys() - routes.keys()
        if missing:
            raise ValueError(f"{key} · Add a destination for {sorted(missing)[0]}.")
        if routes.keys() - step["choices"].keys():
            raise ValueError(f"{key} · Route only choices defined by this Worker step.")
        for result, publication in steps.outputs(step).items():
            if steps.OUTPUTS[publication]["input"] != kind:
                raise ValueError(
                    f"{key} / {result} · This publication is incompatible with the pipeline input."
                )
            if isinstance(routes[result], dict) and "wait" in routes[result]:
                raise ValueError(
                    f"{key} / {result} · Give this publication a destination or remove it to wait."
                )
            if publication == "report" and any(
                re.fullmatch(r"links\.delivery(?:-\d+)?", field)
                for field in step["choices"][result].get("require", [])
            ):
                raise ValueError(f"{key} / {result} · A report cannot require a delivery.")
        return
    action = state.get("operation", state.get("wait"))
    if KINDS.get(action, kind) != kind:
        raise ValueError(f"{key} · This step is incompatible with the pipeline input.")
    outcomes = OPERATIONS.get(action) if "operation" in state else WAITS.get(action)
    if not outcomes or routes.keys() != set(outcomes):
        raise ValueError(f"{key} · Supply every declared outcome of the selected operation or wait.")


def validate(pipes, registry, workers):
    for name in pipes:
        if not isinstance(pipes[name].get("entry"), str):
            raise ValueError(f"{name} · Choose an entry step.")
    edges = {}
    for name, pipe in pipes.items():
        states = pipe.get("states")
        kind = pipe.get("input", "task")
        if (
            set(pipe) - {"entry", "states", "input"}
            or kind not in ("task", "report", "objective")
            or not isinstance(states, dict)
            or not 1 <= len(states) <= 64
            or pipe["entry"] not in states
        ):
            raise ValueError(f"{name} · Choose an entry step and 1–64 states.")
        for id, state in states.items():
            key = f"{name} / {id}"
            if not isinstance(id, str) or not NAME.fullmatch(id):
                raise ValueError(f"{name} · Use a short name starting with a letter for each step.")
            _node(key, state, registry, kind)
            edges[name, id] = {}
            for signal, route in state["on"].items():
                where = f"{key} / {signal}"
                if not isinstance(route, dict):
                    raise ValueError(f"{where} · Choose a destination.")
                if len(route) != 1 or not route.keys() <= {"to", "pipeline", "wait", "complete"}:
                    raise ValueError(
                        f"{where} · Choose exactly one destination. Set required fields in Operations."
                    )
                if "to" in route:
                    if not isinstance(route["to"], str) or route["to"] not in states:
                        raise ValueError(f"{where} · Unknown destination step.")
                    edges[name, id][signal] = (name, route["to"])
                elif "pipeline" in route:
                    target = route["pipeline"]
                    if not isinstance(target, str) or target not in pipes:
                        raise ValueError(f"{where} · Unknown destination pipeline.")
                    accepts = pipes[target].get("input", "task")
                    if accepts != kind:
                        if not (
                            accepts == "report"
                            and kind == "task"
                            and (
                                state.get("operation") == "check_report"
                                and signal == "verified"
                                or "step" in state
                                and registry[state["step"]]["choices"][signal].get("publish") == "report"
                            )
                        ):
                            raise ValueError(
                                f"{where} · Choose an investigation report publication to start a discussion."
                            )
                    edges[name, id][signal] = (target, pipes[target]["entry"])
                elif "wait" in route:
                    if not (
                        "step" in state
                        and route["wait"] == "resolution"
                        or "operation" in state
                        and signal == "pending"
                        and route["wait"] == "event"
                    ):
                        raise ValueError(f"{where} · Choose a valid wait condition.")
                elif route["complete"] is not True or state.get("operation") != "close" or signal != "closed":
                    raise ValueError(f"{where} · Complete the card only after verified closure.")
                if state.get("operation") == "close" and signal == "closed" and "complete" not in route:
                    raise ValueError(f"{where} · A successful close completes the card.")
                if "operation" in state and signal == "pending" and "wait" not in route:
                    raise ValueError(f"{where} · Wait for new evidence before checking again.")
    # Every state must be reachable within its own definition. All handoffs use the entry.
    for name, pipe in pipes.items():
        unseen = set(pipe["states"])
        todo = [pipe["entry"]]
        while todo:
            step = todo.pop()
            if step in unseen:
                unseen.remove(step)
                todo.extend(s for p, s in edges[name, step].values() if p == name)
        if unseen:
            raise ValueError(
                f"{name} / {sorted(unseen)[0]} · Unreachable step. Add an incoming route or remove it."
            )
    _automatic_cycles(pipes, edges)
    _evidence_paths(pipes, edges, registry, workers)


def _automatic_cycles(pipes, edges):
    auto = {k for k in edges if "operation" in pipes[k[0]]["states"][k[1]]}
    degrees = {key: 0 for key in auto}
    for key in auto:
        for target in edges[key].values():
            if target in auto:
                degrees[target] += 1
    stack = [k for k, d in degrees.items() if not d]
    while stack:
        key = stack.pop()
        auto.remove(key)
        for target in edges[key].values():
            if target in auto:
                degrees[target] -= 1
                if not degrees[target]:
                    stack.append(target)
    if auto:
        raise ValueError(" / ".join(sorted(auto)[0]) + " · An automatic loop needs a Worker or event.")


def _evidence_paths(pipes, edges, registry, workers):
    # Validate authority across all routes, including handoffs and retries.
    states = {
        (key, pos): steps.placement(pipes, key, node, registry)
        for key, p in pipes.items()
        for pos, node in p["states"].items()
    }
    for key, s in states.items():
        name, state = key
        if s.get("operation") in steps.REPLY_CHECKS and pipes[name]["entry"] == state:
            raise ValueError(f"{name} / {state} · Put this check directly after a Worker.")
        if "worker" in s:
            if "checks" in s and steps.outputs(s):
                raise ValueError(f"{name} / {state} · Remove the old publication check before using publish.")
            if steps.protections(s) and len(set(steps.publications(s).values())) > 1:
                raise ValueError(f"{name} / {state} · Use separate operations for these publications.")
            if steps.has(s, "integration") != (workers[s["worker"]].role == "Merger"):
                raise ValueError(
                    f"{name} / {state} · Reserve the Merger for approved delivery and declare an integration result."
                )
            if steps.has(s, "integration") and not s.get("requires_closed"):
                raise ValueError(f"{name} / {state} · Wait for all prerequisites before integration.")
        for choice, target in edges[key].items():
            op = states[target].get("operation")
            output = s.get("publications", {}).get(choice)
            if output in {"plan", "integration"} and op != "close":
                raise ValueError(f"{name} / {state} · Send the approved work directly to closure.")
            if output == "report" and pipes[target[0]].get("input") != "report":
                raise ValueError(f"{name} / {state} · Send the investigation to a report pipeline.")
            if op in steps.REPLY_CHECKS:
                if "worker" not in s:
                    raise ValueError(f"{name} / {state} · Put {op} directly after a Worker.")
                if op == "check_report" and any(
                    re.fullmatch(r"links\.delivery(?:-\d+)?", field)
                    for field in steps.required(s, choice, external=True)
                ):
                    raise ValueError(f"{name} / {state} / {choice} · A report cannot require a delivery.")
    # Track evidence and the author through checks, intervening Workers and
    # handoffs. Only a verified decision unlocks the corresponding write.
    todo = [((name, p["entry"]), "", None) for name, p in pipes.items()]
    seen = set()
    while todo:
        key, proof, author = todo.pop()
        if (key, proof, author) in seen:
            continue
        seen.add((key, proof, author))
        name, state = key
        s = states[key]
        op, wait = s.get("operation"), s.get("wait")
        needs = {
            "verify_delivery": "local" if proof == "local" else "delivery",
            "verify_plans": "proposal",
            "verify_objective": "objective",
            "close": proof if proof in {"local", "objective"} else "verified",
        }.get(op) or {"objective": "reviewed", "proposal": "proposed"}.get(wait)
        if steps.has(s, "integration"):
            needs = "delivery"
        elif steps.has(s, "plan"):
            needs = "proposal"
        elif steps.has(s, "findings"):
            needs = "targets"
        if needs and proof != needs:
            raise ValueError(f"{name} / {state} · A path reaches this step without {needs} evidence.")
        if steps.has(s, "review", "proposal", "findings") and s["worker"] == author:
            raise ValueError(f"{name} / {state} · Choose a different Worker for independent review.")
        if wait == "delivery" and proof == "declined":
            raise ValueError(f"{name} / {state} · A declined review needs rework before operator approval.")
        if op == "verify_plans" and states[edges[key]["verified"]].get("operation") != "close":
            raise ValueError(
                f"{name} / {state} · Finish verified plans with a close under the applying Worker's identity."
            )
        for signal, target in edges[key].items():
            next_proof = proof
            owner = author
            if wait:
                next_proof = wait if signal == "approve" else "local" if signal == "approve_local" else ""
            elif op in ("verify_delivery", "verify_plans", "verify_objective"):
                next_proof = (
                    "verified"
                    if signal == "verified"
                    else "proposal"
                    if op == "verify_plans" and signal == "incomplete"
                    else ""
                    if signal == "stale"
                    else proof
                )
            elif op == "close":
                next_proof = ""
            elif op in steps.REPLY_CHECKS:
                next_proof = (
                    {
                        "targets": "targets",
                        "check_goal": "reviewed",
                        "check_proposal": "proposed",
                    }.get(op, "")
                    if signal == "verified"
                    else "declined"
                    if op in {"check_review", "check_delivery"}
                    else proof
                    if signal == "invalid" and op in {"check_goal", "check_findings"}
                    else ""
                )
            elif "worker" in s:
                if steps.has(s, "delivery", "report", "assessment"):
                    owner = s["worker"]
                    next_proof = ""
                if steps.has(s, "review"):
                    next_proof = "declined"
                if steps.has(s, "proposal"):
                    next_proof = ""
                if steps.has(s, "plan", "integration") and steps.publication(s, signal) not in {
                    "plan",
                    "integration",
                }:
                    next_proof = ""
                if "publications" in s:
                    publication = s["publications"].get(signal)
                    next_proof = {
                        "review": "reviewed",
                        "proposal": "proposed",
                        "assessment": "targets",
                        "findings": "reviewed",
                        "plan": "verified",
                        "integration": "verified",
                    }.get(publication, next_proof)
            todo.append((target, next_proof, owner))


def capture(cfg, name):
    """Pin each reachable definition once, including steps shared by several routes."""
    pipes = {}
    registry = {}
    signals = {}
    todo = [name]
    while todo:
        key = todo.pop()
        if key in pipes:
            continue
        spec = cfg["pipelines"][key]
        pipes[key] = spec
        for state in spec["states"].values():
            if "step" in state:
                registry[state["step"]] = cfg["steps"][state["step"]]
            for result, route in state["on"].items():
                if "worker" in state:  # V1 cursor migration to a pinned inline graph
                    signals[result] = cfg["signals"][result]
                if "pipeline" in route:
                    todo.append(route["pipeline"])
    limit = cfg.get("loop_limit", 3)
    rev = hashlib.sha256(encode([name, pipes, signals or registry, limit]).encode()).hexdigest()[:16]
    return {
        "origin": name,
        "active": name,
        "state": pipes[name]["entry"],
        "revision": rev,
        "loop_limit": limit,
        "pipelines": pipes,
        **({"signals": signals} if signals else {"steps": registry}),
    }


def prepare(cfg, snap, project, version):
    """Freeze the reachable graph and its Worker instructions, never access grants."""
    from . import prompts

    names = {worker for key in snap["pipelines"] for worker in workers(definition(snap, key))}
    team = {}
    for name in sorted(names):
        worker = cfg["workers"].get(name)
        if worker:  # Older interrupted cards can reference an already missing Worker.
            team[name] = {key: worker[key] for key in ("role", "model", "effort", "harness")}
            team[name]["prompt"] = steps.role_prompt(worker)
    body = {
        **snap,
        "workers": team,
        "instructions": cfg["instructions"],
        "base_prompts": prompts.card_bases(snap),
        "prompt_version": prompts.VERSION,
    }
    # The cursor and Git revision are individual to each card. Identical
    # instructions can be shared across edits to schedules or project settings.
    content = {k: v for k, v in body.items() if k not in {"active", "state", "revision"}}
    rev = hashlib.sha256(encode(content).encode()).hexdigest()[:24]
    return {**body, "prepared": project, "version": version, "revision": rev}


def definition(snap, name=None):
    raw = snap["pipelines"][name or snap["active"]]
    if "steps" not in snap:
        return raw
    return {
        **raw,
        "states": {
            k: steps.placement(snap["pipelines"], name or snap["active"], s, snap["steps"])
            for k, s in raw["states"].items()
        },
    }


def step(snap):
    placement = snap["pipelines"][snap["active"]]["states"][snap["state"]]
    return steps.placement(snap["pipelines"], snap["active"], placement, snap.get("steps", {}))


def report_results(snap):
    """Which results start a report discussion at the current step?"""
    node = step(snap)
    if "step" in node:
        return [key for key, op in steps.publications(node).items() if op == "report"]
    if definition(snap).get("input", "task") != "task":
        return []
    return [
        signal
        for signal, route in step(snap)["on"].items()
        if "pipeline" in route and snap["pipelines"][route["pipeline"]].get("input") == "report"
    ]


def workers(pipe):
    return [s["worker"] for s in pipe["states"].values() if "worker" in s]


def state_for(pipe, **selector):
    return next((k for k, s in pipe["states"].items() if selector.items() <= s.items()), None)


def destination(snap, result):
    route = step(snap)["on"].get(result)
    if not route:
        raise Error(f"No route for {result} at {snap['active']} / {snap['state']}.")
    if "pipeline" in route:
        name = route["pipeline"]
        return {**snap, "active": name, "state": snap["pipelines"][name]["entry"]}
    return {**snap, "state": route.get("to", snap["state"])}


def phase(snap):
    """Compatibility projections for the board and Staff. They never select a transition."""
    state = step(snap)
    if "operation" in state:
        return {"subtasks": "tracking", "prerequisites": "prerequisites", "targets": "targets"}.get(
            state["operation"], "verify"
        )
    if "wait" in state:
        return "report_decision" if state["wait"] == "proposal" else "approval"
    if steps.has(state, "integration"):
        return "delivery"
    if steps.has(state, "proposal"):
        return "report_review"
    if steps.has(state, "plan"):
        return "report_apply"
    return "work"


def number(snap):
    states = definition(snap)["states"]
    return sum(1 for k in list(states)[: list(states).index(snap["state"])] if "worker" in states[k])
