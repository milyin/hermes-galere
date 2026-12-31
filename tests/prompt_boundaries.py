"""Review executable changes at the points where Galère supplies text to models."""

import ast
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REVIEWED = Path(__file__).with_name("prompt_boundaries.json")
# These definitions select, compose or carry model text. Keep checks narrow so
# unrelated UI messages, diagnostics and enforcement do not need prompt review.
PYTHON = {
    "__init__.py": ("register",),
    "contrib/ollama-cpu/runner.py": ("chatml", "infer"),
    "galere/cards.py": ("quiet_host_feedback", "_resolution_wait"),
    "galere/codex.py": ("Client.thread", "Client.send", "execute", "TURN_ACCESS"),
    "galere/copilot.py": ("execute", "_process"),
    "galere/harness.py": ("prompt",),
    "galere/local.py": ("run_task",),
    "galere/ollama.py": ("_turn", "_history", "_execute", "_request", "_schema", "_cpu_message"),
    "galere/ollama_prompts.py": ("components",),
    "galere/ollama_shell.py": ("tool", "PARAMETERS", "apply", "routine_schema"),
    "galere/pipelines.py": ("catalog",),
    "galere/prompt_templates.py": (
        "render",
        "_resource",
        "_packaged",
        "_archived_worker",
        "_legacy_corrections",
        "_old_managers",
        "_old_ollama",
        "staff_overrides",
        "worker",
        "corrections",
        "recovery",
        "recovery_example_head",
        "ollama_text",
        "local_system",
        "local_instructions",
        "legacy",
        "legacy_installation",
        "managers",
        "installation",
        "interactive",
        "reserved_installation",
        "installed",
        "FollowUp.__init__",
        "FollowUp.installation_instruction",
        "FollowUp.__str__",
        "failure",
        "refusal",
    ),
    "galere/prompts.py": (
        "instructions",
        "installation_instructions",
        "signature",
        "worker",
        "staff",
        "staff_chat",
        "staff_header",
        "repair_review",
    ),
    "galere/protocol.py": (
        "turn_feedback",
        "failure_facts",
        "correction",
        "step_contract",
        "schedule",
        "example_links",
        "operation_instructions",
        "_envelope",
        "schema",
    ),
    "galere/reassessment.py": ("schedule", "scope", "_postponed", "finish"),
    "galere/merge_help.py": ("request",),
    "galere/runs.py": ("previous_attempt", "claim"),
    "galere/runtime.py": ("worker_turn", "_staff", "_staff_output", "_publication", "verify_worker"),
    "galere/scheduler.py": ("_retry", "_restore_quiet_wait", "_last_review", "Scheduler._reserve"),
    "galere/staff.py": (
        "context",
        "tool_schema",
        "register_tool",
        "restrict_tools",
        "handle",
        "_help",
        "action_help",
        "execute",
    ),
    "galere/steps.py": ("role_prompt", "render"),
}

# At these composition points, literal text can be a machine identifier or a
# separator. Whole statements are also checked, so splitting a directive into
# individually valid tokens still changes the reviewed route.
COMPOSERS = {
    "galere/ollama_prompts.py": ("components",),
    "galere/ollama_shell.py": ("tool",),
    "galere/prompt_templates.py": ("FollowUp.installation_instruction",),
    "galere/prompts.py": ("worker", "staff", "staff_chat"),
    "galere/protocol.py": ("schedule", "correction", "operation_instructions"),
    "galere/staff.py": ("tool_schema", "action_help"),
    "galere/steps.py": ("render", "role_prompt"),
}
STRUCTURE = re.compile(r"[A-Za-z0-9_.]+|[\s,.:|/\\]*")


# Only the editor expressions that synthesize saved instructions are checked.
EDITOR = {
    "ui/configuration.jsx": {
        "role default": ("const defaultGoal =", "function AgentForm("),
        "role change": ("onChange={(role) => {", "\n            options="),
    },
    "ui/pipeline-library.jsx": {
        "new operation": ("  const create = (source) => {", "    action("),
    },
}


def _tree(value):
    """Keep executable structure stable across comments, formatting and Python AST versions."""
    if isinstance(value, ast.AST):
        fields = {}
        for key, child in ast.iter_fields(value):
            if child is None or child == []:
                continue
            if (
                key == "body"
                and isinstance(value, (ast.FunctionDef, ast.AsyncFunctionDef))
                and ast.get_docstring(value, clean=False)
            ):
                child = child[1:]
            fields[key] = _tree(child)
        return [type(value).__name__, fields]
    if isinstance(value, list):
        return [_tree(child) for child in value]
    if isinstance(value, bytes):
        return {"bytes": value.hex()}
    return value


def _definitions(body, prefix=""):
    for node in body:
        if isinstance(node, ast.ClassDef):
            yield from _definitions(node.body, prefix + node.name + ".")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield prefix + node.name, node
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    yield prefix + target.id, node


def _feedback(node):
    # Guard the data channel as well as the renderer. A scheduler change can
    # feed error prose into a perfectly valid template without changing it.
    if isinstance(node, ast.keyword):
        return node.arg in {"feedback", "findings"}
    fields = node.targets if isinstance(node, ast.Assign) else [node.target]
    return any(
        isinstance(field, ast.Subscript)
        and isinstance(field.slice, ast.Constant)
        and field.slice.value in ("feedback", "findings")
        for field in fields
    )


def _feedback_edges(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.keyword, ast.Assign, ast.AnnAssign, ast.AugAssign)) and _feedback(node):
            yield node
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if isinstance(key, ast.Constant) and key.value in ("feedback", "findings"):
                    yield value


def _model_entries(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            fields = {key.value for key in node.keys if isinstance(key, ast.Constant)}
            if {"role", "content"} <= fields or {"role", "tool_calls"} <= fields:
                yield node
        elif isinstance(node, ast.Call):
            fields = {arg.arg for arg in node.keywords}
            if {"role", "content"} <= fields or {"role", "tool_calls"} <= fields:
                yield node
            elif isinstance(node.func, ast.Attribute):
                if node.func.attr == "register_tool":
                    yield node
                elif (
                    node.func.attr in {"register_hook", "rpc"}
                    and node.args
                    and isinstance(name := node.args[0], ast.Constant)
                    and name.value in ("pre_llm_call", "pre_tool_call", "turn/start")
                ):
                    yield node


def _staff_follow_ups(tree):
    # These typed refusals present their fact to Staff alongside scoped guidance.
    # Include calls with no fact so adding one later also requires review.
    names = {"FollowUp", "AgreementFollowUp"}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        target = node.func
        if isinstance(target, ast.Name) and target.id in names:
            yield node
        elif isinstance(target, ast.Attribute) and target.attr in names:
            yield node


def _executable_strings(definition):
    for statement in definition.body:
        if (
            statement is definition.body[0]
            and isinstance(statement, ast.Expr)
            and isinstance(statement.value, ast.Constant)
            and isinstance(statement.value.value, str)
        ):
            continue
        for node in ast.walk(statement):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                yield node


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def surfaces(root=ROOT, *, overrides=None):
    """Return locations and executable shapes without importing a plugin or opening a store."""
    overrides = overrides or {}
    result = {}
    paths = sorted(
        set(PYTHON) | {path.relative_to(root).as_posix() for path in (root / "galere").rglob("*.py")}
    )
    for path in paths:
        source = overrides.get(path) if path in overrides else (root / path).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=path)
        definitions = dict(_definitions(tree.body))
        for name in PYTHON.get(path, ()):
            if name in definitions:
                node = definitions[name]
                result[path, name] = (node.lineno, _tree(node))
        for name, scan in (
            ("classified feedback", _feedback_edges),
            ("model entry", _model_entries),
            ("Staff follow-up", _staff_follow_ups),
        ):
            edges = list(scan(tree))
            if edges:
                # The order of independent routes in a file is immaterial.
                result[path, name] = (
                    min(edge.lineno for edge in edges),
                    sorted((_tree(edge) for edge in edges), key=repr),
                )
    for path, boundaries in EDITOR.items():
        source = overrides.get(path) if path in overrides else (root / path).read_text(encoding="utf-8")
        for name, (start, end) in boundaries.items():
            first = source.find(start)
            last = source.find(end, first + len(start))
            if first >= 0 and last >= 0:
                lines = [line.strip() for line in source[first:last].splitlines()]
                result[path, name] = (
                    source.count("\n", 0, first) + 1,
                    [line for line in lines if line and not line.startswith("//")],
                )
    return result


def reviewed(root=ROOT, *, overrides=None):
    return {
        f"{path} · {name}": _digest(shape)
        for (path, name), (_, shape) in surfaces(root, overrides=overrides).items()
    }


def prose(root=ROOT, *, overrides=None):
    overrides = overrides or {}
    for path, names in COMPOSERS.items():
        source = overrides.get(path) if path in overrides else (root / path).read_text(encoding="utf-8")
        definitions = dict(_definitions(ast.parse(source, filename=path).body))
        for name in names:
            if name in definitions:
                for literal in _executable_strings(definitions[name]):
                    if not STRUCTURE.fullmatch(literal.value):
                        yield f"{path}:{literal.lineno} · literal in {name}"


def problems(root=ROOT, *, overrides=None):
    expected = json.loads(REVIEWED.read_text(encoding="utf-8"))
    actual = surfaces(root, overrides=overrides)
    for (path, name), (line, shape) in actual.items():
        if expected.pop(f"{path} · {name}", None) != _digest(shape):
            yield f"{path}:{line} · {name}"
    for name in expected:
        yield f"{name} · missing"
    yield from prose(root, overrides=overrides)


if __name__ == "__main__":
    changed = list(problems())
    if changed:
        raise SystemExit(
            "Model instruction routes changed. Put authored text in galere/templates/workflow.yaml "
            "or a versioned resource in galere/prompts/. See docs/TESTING.md.\n" + "\n".join(changed)
        )
    print("Model instruction routes match the reviewed source.")
