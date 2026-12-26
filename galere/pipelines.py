"""Pipeline documents and captured graphs. No workspace I/O or role-based routing."""

from __future__ import annotations

import hashlib

from . import steps
from .steps import NAME
from .store import Error, encode

# Public contracts for the built-in adapters. Their names describe the job to do.
OPERATIONS = {
    "subtasks": ["done", "pending"],
    "prerequisites": ["satisfied", "pending"],
    "merge": ["ready", "decline", "stale", "blocked"],
    "close": ["closed", "pending", "stale"],
}
WAITS = {
    "delivery": ["approve", "revise", "approve_local"],
    "proposal": ["approve", "revise", "stale"],
    "objective": ["approve", "revise", "stale"],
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
    "merge": (
        "Merge approved deliveries",
        "Merge queue",
        "Exact approved pull requests, closed prerequisites and an available destination queue.",
    ),
    "close": (
        "Close the source and card",
        "Applying Worker for reports, otherwise GitHub Manager",
        "Verified evidence and current agreement.",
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
KINDS = {"merge": "task", "proposal": "report", "objective": "objective", "delivery": "task"}


def catalog():
    return {
        "role_prompts": steps.ROLE_PROMPTS,
        "inputs": INPUTS,
        "publications": steps.OUTPUTS,
        "builtins": ["subtasks", "merge", "close"],
        "waits": WAITS,
        "operations": OPERATIONS,
        "checks": {k: {"title": t, "actor": a, "inputs": i} for k, (t, a, i) in CHECKS.items()},
        "kinds": KINDS,
    }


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
        return
    action = state.get("operation", state.get("wait"))
    if state.get("operation") == "merge":
        if not state.get("requires_closed"):
            raise ValueError(f"{key} · Wait for all prerequisites before integration.")
        if routes.get("blocked") != {"wait": "resolution"}:
            raise ValueError(f"{key} · Wait for resolution when a merge is blocked.")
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
                            and "step" in state
                            and registry[state["step"]]["choices"][signal].get("publish") == "report"
                        ):
                            raise ValueError(
                                f"{where} · Choose an investigation report publication to start a discussion."
                            )
                    edges[name, id][signal] = (target, pipes[target]["entry"])
                elif "wait" in route:
                    if not (
                        ("step" in state or state.get("operation") == "merge" and signal == "blocked")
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


def is_merge(state):
    """Existing projects can still have a captured integration publication."""
    return state.get("operation") == "merge" or steps.has(state, "integration")


def _required_evidence(state, proof=""):
    if state.get("operation") == "close":
        return proof if proof in {"local", "objective"} else "verified"
    if is_merge(state):
        return "delivery"
    if steps.has(state, "plan"):
        return "proposal"
    if steps.has(state, "findings"):
        return "targets"
    return {"objective": "reviewed", "proposal": "proposed"}.get(state.get("wait"))


def starting_steps(cfg, name):
    """Offer only positions that can start a new generation without prior evidence."""
    pipe = cfg["pipelines"].get(name)
    if not pipe or pipe.get("input") == "report":
        return {}
    states = {key: steps.bind(node, cfg["steps"]) for key, node in pipe["states"].items()}
    # A custom step or automatic check can sit between approval and integration.
    # Trace the requirement back to the decision or publication that supplies it.
    previous = {key: [] for key in states}
    for key, state in states.items():
        for signal, route in state["on"].items():
            if "to" in route and "wait" not in state and not steps.publication(state, signal):
                previous[route["to"]].append(key)
    blocked = set()
    todo = [key for key, state in states.items() if _required_evidence(state)]
    while todo:
        key = todo.pop()
        if key not in blocked:
            blocked.add(key)
            todo.extend(previous[key])
    return {
        key: state.get("worker") or CHECKS[state.get("operation") or state["wait"]][0]
        for key, state in states.items()
        if key not in blocked
    }


def _evidence_paths(pipes, edges, registry, workers):
    # Validate authority across all routes, including handoffs and retries.
    states = {
        (key, pos): steps.bind(node, registry)
        for key, p in pipes.items()
        for pos, node in p["states"].items()
    }
    for key, s in states.items():
        name, state = key
        if "worker" in s:
            if steps.has(s, "integration") != (workers[s["worker"]].role == "Merger"):
                raise ValueError(
                    f"{name} / {state} · Reserve the Merger for approved delivery and declare an integration result."
                )
            if steps.has(s, "integration") and not s.get("requires_closed"):
                raise ValueError(f"{name} / {state} · Wait for all prerequisites before integration.")
        for choice, target in edges[key].items():
            op = states[target].get("operation")
            output = s.get("publications", {}).get(choice)
            if s.get("operation") == "merge" and choice == "ready":
                output = "integration"
            if output in {"plan", "integration"} and op != "close":
                raise ValueError(f"{name} / {state} · Send the approved work directly to closure.")
            if output == "report" and pipes[target[0]].get("input") != "report":
                raise ValueError(f"{name} / {state} · Send the investigation to a report pipeline.")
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
        needs = _required_evidence(s, proof)
        if needs and proof != needs:
            raise ValueError(f"{name} / {state} · A path reaches this step without {needs} evidence.")
        if steps.has(s, "review", "proposal", "findings") and s["worker"] == author:
            raise ValueError(f"{name} / {state} · Choose a different Worker for independent review.")
        if wait == "delivery" and proof == "declined":
            raise ValueError(f"{name} / {state} · A declined review needs rework before operator approval.")
        for signal, target in edges[key].items():
            next_proof = proof
            owner = author
            if wait:
                next_proof = wait if signal == "approve" else "local" if signal == "approve_local" else ""
            elif op == "merge":
                next_proof = "verified" if signal == "ready" else ""
            elif op == "close":
                next_proof = ""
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
                        "gaps": "",
                        "plan": "verified",
                        "integration": "verified",
                    }.get(publication, next_proof)
            todo.append((target, next_proof, owner))


def capture(cfg, name):
    """Pin each reachable definition once, including steps shared by several routes."""
    pipes = {}
    registry = {}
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
            for route in state["on"].values():
                if "pipeline" in route:
                    todo.append(route["pipeline"])
    limit = cfg.get("loop_limit", 3)
    rev = hashlib.sha256(encode([name, pipes, registry, limit]).encode()).hexdigest()[:16]
    return {
        "origin": name,
        "active": name,
        "state": pipes[name]["entry"],
        "revision": rev,
        "loop_limit": limit,
        "pipelines": pipes,
        "steps": registry,
    }


def prepare(cfg, snap, project, version):
    """Freeze the reachable graph and its Worker instructions, never access grants."""
    from . import prompts
    from .config import Worker

    names = {worker for key in snap["pipelines"] for worker in workers(definition(snap, key))}
    team = {}
    for name in sorted(names):
        worker = cfg["workers"][name]
        team[name] = Worker.workflow_settings(worker)
        team[name]["prompt"] = steps.role_prompt(worker)
    body = {
        **snap,
        "workers": team,
        "instructions": cfg["instructions"],
        "base_prompts": prompts.instructions(
            cfg, {"common", "github", "plan_format", *(w["role"] for w in team.values())}
        ),
        "prompt_version": prompts.VERSION,
    }
    # The cursor and Git revision are individual to each card. Identical
    # instructions can be shared across edits to schedules or project settings.
    content = {k: v for k, v in body.items() if k not in {"active", "state", "revision"}}
    rev = hashlib.sha256(encode(content).encode()).hexdigest()[:24]
    return {**body, "prepared": project, "version": version, "revision": rev}


def definition(snap, name=None):
    raw = snap["pipelines"][name or snap["active"]]
    return {
        **raw,
        "states": {k: steps.bind(s, snap["steps"]) for k, s in raw["states"].items()},
    }


def step(snap):
    placement = snap["pipelines"][snap["active"]]["states"][snap["state"]]
    return steps.bind(placement, snap["steps"])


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
    """Internal scheduling and command guards. Display the graph position directly."""
    state = step(snap)
    if is_merge(state):
        return "delivery"
    if "operation" in state:
        return {"subtasks": "tracking", "prerequisites": "prerequisites"}.get(state["operation"], "verify")
    if "wait" in state:
        return "report_decision" if state["wait"] == "proposal" else "approval"
    if steps.has(state, "proposal"):
        return "report_review"
    if steps.has(state, "plan"):
        return "report_apply"
    return "work"


def number(snap):
    states = definition(snap)["states"]
    return sum(1 for k in list(states)[: list(states).index(snap["state"])] if "worker" in states[k])
