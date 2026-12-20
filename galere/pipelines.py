"""Pipeline documents and captured graphs. No workspace I/O or role-based routing."""

from __future__ import annotations

import hashlib
import re
from copy import deepcopy

from .store import Error, encode

NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,47}")
FIELD = re.compile(r"reason|links\.[A-Za-z][A-Za-z0-9_-]{0,63}")
# Public contracts for the built-in adapters. Their names describe the job to do.
OPERATIONS = {
    "subtasks": ["done", "pending"],
    "prerequisites": ["satisfied", "pending"],
    "targets": ["verified", "incomplete", "stale"],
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
        "Each approved plan must cite the report and the exact operator reply.",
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
        "inputs": INPUTS,
        "assignments": ASSIGNMENTS,
        "waits": WAITS,
        "operations": OPERATIONS,
        "checks": {k: {"title": t, "actor": a, "inputs": i} for k, (t, a, i) in CHECKS.items()},
        "kinds": KINDS,
        "required": REQUIRED,
        "external": EXTERNAL,
        "signals": vocabulary(),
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


def worker(name, assignment="task", **on):
    return node({"worker": name, "assignment": assignment}, **on, blocked={"wait": "resolution"})


def operation(name, **on):
    if "pending" in OPERATIONS[name]:
        on["pending"] = {"wait": "event"}
    return node({"operation": name}, **on)


def close(reassess):
    return operation("close", closed={"complete": True}, stale=reassess)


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


def _fields(required, path):
    if (
        not isinstance(required, list)
        or len(required) > 64
        or any(not isinstance(x, str) or not FIELD.fullmatch(x) for x in required)
        or len(required) != len(set(required))
    ):
        raise ValueError(f"{path} · Require reason or unique named links such as links.report.")


def _node(key, state, workers, signals, kind):
    if not isinstance(state, dict) or set(state) - {
        "worker",
        "operation",
        "wait",
        "assignment",
        "prompt",
        "on",
        "stackable",
        "requires_closed",
    }:
        raise ValueError(f"{key} · Check the step fields.")
    selectors = state.keys() & {"worker", "operation", "wait"}
    if len(selectors) != 1 or not isinstance(state[next(iter(selectors))], str):
        raise ValueError(f"{key} · Choose one Worker, event or operation.")
    action = state.get("operation") or state.get("wait") or state.get("assignment", "task")
    if not isinstance(action, str) or KINDS.get(action, kind) != kind:
        raise ValueError(f"{key} · This step is incompatible with the pipeline input.")
    if any(type(state.get(k, False)) is not bool for k in ("stackable", "requires_closed")):
        raise ValueError(f"{key} · Choose whether stacking is allowed.")
    routes = state.get("on")
    if not isinstance(routes, dict) or not routes or len(routes) > 64:
        raise ValueError(f"{key} · Add a destination for each result.")
    if "worker" in state:
        if state["worker"] not in workers:
            raise ValueError(f"{key} references an unknown Worker.")
        assignment = state.get("assignment", "task")
        if not isinstance(assignment, str) or assignment not in ASSIGNMENTS:
            raise ValueError(f"{key} · Choose an assignment.")
        if not isinstance(state.get("prompt", ""), str) or len(state.get("prompt", "")) > 32000:
            raise ValueError(f"{key} · Limit the instructions to 32,000 characters.")
        if set(routes) - signals.keys() or not all(NAME.fullmatch(k) for k in routes):
            raise ValueError(f"{key} · Choose defined Worker results for each route.")
        if "blocked" not in routes:
            raise ValueError(f"{key} · Choose a destination for blocked so unfinished work can be reported.")
        if assignment == "merge" and not state.get("requires_closed"):
            raise ValueError(f"{key} · Wait for all prerequisites before integration.")
        if assignment in {"merge", "apply"} and "stale" not in routes:
            raise ValueError(f"{key} · Choose where to go if operator agreement is stale.")
        if assignment == "verify_goal" and "decline" not in routes:
            raise ValueError(f"{key} · The independent reviewer must be able to decline.")
        return
    if "assignment" in state or "prompt" in state:
        raise ValueError(f"{key} · Assign instructions only to a Worker step.")
    outcomes = OPERATIONS.get(state["operation"]) if "operation" in state else WAITS.get(state["wait"])
    if not outcomes or set(routes) != set(outcomes):
        raise ValueError(f"{key} · Supply every declared outcome of the selected operation or wait.")


def validate(pipes, signals, workers):
    builtins = vocabulary()
    for name in pipes:
        if not isinstance(pipes[name].get("entry"), str):
            raise ValueError(f"{name} · Choose an entry step.")
    for name, spec in signals.items():
        if (
            set(spec) - {"description", "require"}
            or not isinstance(spec.get("description"), str)
            or not 1 <= len(spec["description"].strip()) <= 1000
        ):
            raise ValueError(f"Result {name} · Enter a description of up to 1,000 characters.")
        _fields(spec.get("require", []), name)
        for field in builtins.get(name, {}).get("require", []):
            if field not in spec.get("require", []):
                raise ValueError(f"Result {name} · Keep {field} in the required fields.")
        if name == "report" and _delivery_field(spec):
            raise ValueError("Result report · A report cannot require a delivery.")
    edges = {}
    for name, pipe in pipes.items():
        states = pipe.get("states")
        if (
            set(pipe) - {"entry", "states", "input"}
            or pipe.get("input", "task") not in ("task", "report", "objective")
            or not isinstance(states, dict)
            or not 1 <= len(states) <= 64
            or not isinstance(pipe.get("entry"), str)
            or pipe["entry"] not in states
        ):
            raise ValueError(f"{name} · Choose an entry step and 1–64 states.")
        for id, state in states.items():
            key = f"{name} / {id}"
            if not isinstance(id, str) or not NAME.fullmatch(id):
                raise ValueError(f"{name} · Use a short name starting with a letter for each step.")
            _node(key, state, workers, signals, pipe.get("input", "task"))
            edges[name, id] = {}
            for signal, route in state["on"].items():
                where = f"{key} / {signal}"
                if not isinstance(route, dict):
                    raise ValueError(f"{where} · Choose a destination.")
                choices = set(route) - {"require"}
                if len(choices) != 1 or not choices <= {"to", "pipeline", "wait", "complete"}:
                    raise ValueError(f"{where} · Choose exactly one destination.")
                if "require" in route and "worker" not in state:
                    raise ValueError(f"{where} · Only Worker results can require fields.")
                _fields(route.get("require", []), where)
                if signal == "report" and _delivery_field(route):
                    raise ValueError(f"{where} · A report cannot require a delivery.")
                if "to" in route:
                    if not isinstance(route["to"], str) or route["to"] not in states:
                        raise ValueError(f"{where} · Unknown destination step.")
                    edges[name, id][signal] = (name, route["to"])
                elif "pipeline" in route:
                    target = route["pipeline"]
                    if not isinstance(target, str) or target not in pipes:
                        raise ValueError(f"{where} · Unknown destination pipeline.")
                    accepts = pipes[target].get("input", "task")
                    fields = signals.get(signal, {}).get("require", []) + route.get("require", [])
                    if accepts != pipe.get("input", "task") and not (
                        accepts == "report"
                        and pipe.get("input", "task") == "task"
                        and "worker" in state
                        and "links.report" in fields
                    ):
                        raise ValueError(f"{where} · Missing input for the destination pipeline.")
                    if (
                        accepts == "report"
                        and pipe.get("input", "task") == "task"
                        and (
                            _delivery_field(route)
                            or _delivery_field(signals[signal])
                            or "links.delivery" in EXTERNAL.get(state.get("assignment"), {}).get(signal, [])
                        )
                    ):
                        raise ValueError(f"{where} · A report cannot require a delivery.")
                    edges[name, id][signal] = (target, pipes[target].get("entry"))
                elif "wait" in route:
                    if not (
                        "worker" in state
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
    _evidence_paths(pipes, edges)


def _delivery_field(spec):
    return any(re.fullmatch(r"links\.delivery(?:-\d+)?", field) for field in spec.get("require", []))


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


def _evidence_paths(pipes, edges):
    # Model the evidence that must exist on *every* path to a privileged step.
    # An external adapter rechecks the actual publications and agreement at execution.
    # Track who supplied the work across intervening steps and handoffs.
    # Objective paths use the same slot for the author of the assessment.
    todo = [((name, p["entry"]), "", None) for name, p in pipes.items()]
    seen = set()
    while todo:
        key, proof, author = todo.pop()
        if (key, proof, author) in seen:
            continue
        seen.add((key, proof, author))
        name, state = key
        s = pipes[name]["states"][state]
        action = s.get("assignment")
        operation = s.get("operation")
        wait = s.get("wait")
        needs = {"merge": "delivery", "apply": "proposal", "verify_goal": "targets"}.get(action)
        needs = needs or {
            "targets": "assessment",
            "verify_delivery": "local" if proof == "local" else "delivery",
            "verify_plans": "applied",
            "verify_objective": "objective",
            "close": "verified",
        }.get(operation)
        needs = needs or {"objective": "reviewed", "proposal": "proposed"}.get(wait)
        if needs and proof != needs:
            raise ValueError(f"{name} / {state} · A path reaches this step without {needs} evidence.")
        if action in ("review", "propose", "verify_goal") and s["worker"] == author:
            raise ValueError(f"{name} / {state} · Choose a different Worker for independent review.")
        if wait == "delivery" and proof == "declined":
            raise ValueError(f"{name} / {state} · A declined review needs rework before operator approval.")
        if operation == "verify_plans":
            target, step = edges[key]["verified"]
            if pipes[target]["states"][step].get("operation") != "close":
                raise ValueError(
                    f"{name} / {state} · Finish verified plans with a close under the applying Worker's identity."
                )
        for signal, target in edges[key].items():
            next_proof = proof
            owner = author
            if action == "develop" or (
                "worker" in s
                and pipes[name].get("input", "task") == "task"
                and pipes[target[0]].get("input") == "report"
            ):
                owner = s["worker"]
            if wait:
                next_proof = wait if signal == "approve" else "local" if signal == "approve_local" else ""
            elif operation and operation.startswith("verify_"):
                next_proof = (
                    "verified"
                    if signal == "verified"
                    else "proposal"
                    if operation == "verify_plans" and signal == "incomplete"
                    else ""
                    if signal == "stale"
                    else proof
                )
            elif operation == "close":
                next_proof = ""
            elif operation == "targets":
                next_proof = "targets" if signal == "verified" else ""
            elif action in ("propose", "assess", "verify_goal", "apply"):
                next_proof = {
                    ("propose", "ready"): "proposed",
                    ("assess", "ready"): "assessment",
                    ("verify_goal", "accept"): "reviewed",
                    ("apply", "ready"): "applied",
                }.get((action, signal), "")
                if next_proof == "assessment":
                    owner = s["worker"]
                if next_proof in {"assessment", "applied"}:
                    check = "targets" if next_proof == "assessment" else "verify_plans"
                    if pipes[target[0]]["states"][target[1]].get("operation") != check:
                        raise ValueError(
                            f"{name} / {state} · Send this publication to {check} for verification."
                        )
            elif action == "review":
                next_proof = "declined" if signal in ("decline", "blocked", "stale") else ""
            elif action == "develop" or (action == "merge" and signal != "ready"):
                next_proof = ""
            todo.append((target, next_proof, owner))


def capture(cfg, name):
    """Pin only the graph and vocabulary reachable from this card's entry."""
    pipes = {}
    signals = {}
    todo = [name]
    while todo:
        key = todo.pop()
        if key in pipes:
            continue
        spec = cfg["pipelines"][key]
        pipes[key] = spec
        for state in spec["states"].values():
            for result, route in state["on"].items():
                if "worker" in state:
                    signals[result] = cfg["signals"][result]
                if "pipeline" in route:
                    todo.append(route["pipeline"])
    rev = hashlib.sha256(encode([name, pipes, signals]).encode()).hexdigest()[:16]
    return {
        "origin": name,
        "active": name,
        "state": pipes[name]["entry"],
        "revision": rev,
        "pipelines": pipes,
        "signals": signals,
    }


def definition(snap):
    return snap["pipelines"][snap["active"]]


def step(snap):
    return definition(snap)["states"][snap["state"]]


def report_results(snap):
    """Which results start a report discussion at the current step?"""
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
    return {"merge": "delivery", "propose": "report_review", "apply": "report_apply"}.get(
        state.get("assignment"), "work"
    )


def number(snap):
    states = definition(snap)["states"]
    return sum(1 for k in list(states)[: list(states).index(snap["state"])] if "worker" in states[k])
