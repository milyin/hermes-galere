"""Two editable YAML files. Keep the existing validated runtime and Staff API shape."""

from __future__ import annotations

import hashlib
import io
import re
import subprocess
import tempfile
from copy import deepcopy
from difflib import unified_diff
from functools import lru_cache
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.composer import Composer
from ruamel.yaml.error import YAMLError
from ruamel.yaml.scalarstring import LiteralScalarString

from . import prompt_templates
from .store import Error, ValidationFailure

FILES = ("project", "workflow")
ROOT = Path(__file__).with_name("templates")
LIMIT = 2_000_000
MARKER = re.compile(r"^(?:<{7,}|={7,}|>{7,}|\|{7,})(?:[ \t].*)?\r?$", re.M)
PROJECT = (
    "name",
    "operator",
    "label",
    "card_prefix",
    "github_card_name",
    "slots",
    "priority",
    "project_scratch_directory",
    "external_issues",
    "mergeability_analysis",
    "ignore_failed_ci",
    "instructions",
    "resources",
    "apps",
    "worker_apps",
    "backup",
)
WORKFLOW = (
    "workers",
    "staff",
    "operations",
    "choice_presets",
    "pipelines",
    "default_pipeline",
    "umbrella_pipeline",
    "loop_limit",
    "schedules",
    "base_prompts",
    "prompt_templates",
)
GROUPS = {"project": PROJECT, "workflow": WORKFLOW}


def file_name(name):
    if name not in FILES:
        raise prompt_templates.FollowUp("repair_file", "Invalid file selector.")
    return name + ".yaml"


def checked(text):
    from .safe_text import public

    if not isinstance(text, str) or "\0" in text:
        raise ValidationFailure(
            "YAML requires text without null characters.", "Supply a YAML document as text."
        )
    try:
        if len(text.encode()) > LIMIT:
            raise ValidationFailure("YAML exceeds the 2 MB limit.", "Keep each YAML file below 2 MB.")
    except UnicodeError:
        raise ValidationFailure("Invalid UTF-8.", "Use UTF-8 text in the YAML file.") from None
    return public(text)


class _Composer(Composer):
    """These documents are trees of simple values, without aliases, tags or includes."""

    depth = 0
    count = 0

    def compose_node(self, parent, index):
        event = self.parser.peek_event()
        self.depth += 1
        self.count += 1
        if self.depth > 40 or self.count > 150000:
            limit = "40 levels of nesting" if self.depth > 40 else "150,000 YAML nodes"
            raise ValidationFailure(
                f"Line {event.start_mark.line + 1} · Exceeded {limit}.",
                "Reduce YAML nesting or the number of fields.",
            )
        if getattr(event, "anchor", None) is not None or getattr(event, "tag", None) is not None:
            line = f"Line {event.start_mark.line + 1} · "
            raise ValidationFailure(
                line + "YAML anchors, aliases or tags are unsupported.",
                line + "Use plain values without anchors, aliases or tags.",
            )
        result = super().compose_node(parent, index)
        self.depth -= 1
        return result


def _yaml():
    yaml = YAML(typ="rt")
    yaml.Composer = _Composer
    yaml.preserve_quotes = True
    yaml.indent(mapping=2, sequence=4, offset=2)
    yaml.width = 4096
    return yaml


def _tree(value):
    if isinstance(value, dict):
        if not all(isinstance(k, str) for k in value):
            raise ValidationFailure(
                "YAML mapping keys must be text.", "Use text keys. Put numeric or boolean names in quotes."
            )
        return {str(k): _tree(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_tree(v) for v in value]
    if isinstance(value, str):
        return str(value)
    if value is None or type(value) is bool:
        return value
    if isinstance(value, int):
        return int(value)
    raise ValidationFailure(
        "Unsupported YAML value type.",
        "Use text, integers, true, false or null. Quote dates and decimal values used as text.",
    )


def prompt_resource(path):
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeError:
        raise Error(f"{path.name} · Invalid Staff prompt YAML.") from None
    return parse_prompt_resource(text, path.name)


def parse_prompt_resource(text, name):
    """Apply the workflow size, secret, duplicate, anchor and tag checks to Staff resources."""
    try:
        text = checked(text)
        result = _yaml().load(text)
        if not isinstance(result, dict):
            raise Error("Supply a mapping of named Staff prompts.")
        values = _tree(result)
        # Quoted YAML strings can encode characters as escapes.
        for value in values.values():
            checked(value)
        return values
    except Error as exc:
        raise Error(f"{name} · {exc}") from None
    except (
        YAMLError,
        ValueError,
        RecursionError,
        TypeError,
        IndexError,
        KeyError,
        OverflowError,
        AssertionError,
    ):
        raise Error(f"{name} · Invalid Staff prompt YAML.") from None


def _check_version(name, obj):
    # A missing declaration is not consent to adopt the installed template.
    label = file_name(name)
    expected = 1
    if name == "workflow" and "prompt_templates" in obj:
        expected = prompt_templates.matching_workflow(obj["prompt_templates"])
    declared = obj.get("version")
    if expected is not None and type(declared) is int and declared == expected:
        return
    if "version" not in obj:
        problem = "Missing version declaration."
    elif type(declared) is not int:
        problem = "Invalid version declaration."
    elif expected is None:
        problem = "Unverified version declaration."
    else:
        problem = "Inconsistent version declaration."
    if expected is None:
        raise prompt_templates.FollowUp(
            "repair_templates",
            f"{label} · {problem} The prompt_templates keys do not identify a unique format.",
        )
    raise prompt_templates.FollowUp(
        "repair_version", f"{label} · {problem} Matching declaration · `version: {expected}`."
    )


def _load(name, text):
    label = file_name(name)
    checked(text)
    if marker := MARKER.search(text):
        line = text.count("\n", 0, marker.start()) + 1
        raise prompt_templates.FollowUp(
            "repair_conflicts", f"{label} · Line {line} · Unresolved merge conflict."
        )
    try:
        yaml = _yaml()
        obj = yaml.load(text)
        if yaml.version and tuple(yaml.version) != (1, 2):
            raise ValidationFailure("Expected YAML 1.2.", "Use YAML 1.2.")
        if not isinstance(obj, dict):
            raise ValidationFailure(
                "Expected a mapping at the document root.", "Start with a mapping of settings."
            )
        _check_version(name, obj)
        for key in obj:
            if key != "version" and key not in GROUPS[name]:
                line = obj.lc.key(key)[0] + 1
                raise prompt_templates.FollowUp("repair_setting", f"{label} · Line {line} · Unknown setting.")
        return obj, _tree(obj)
    except prompt_templates.FollowUp:
        raise
    except ValidationFailure as exc:
        raise ValidationFailure(f"{label} · {exc.fact}", f"{label} · {exc}") from None
    except Error as exc:
        raise ValidationFailure(f"{label} · Invalid YAML structure.", f"{label} · {exc}") from None
    except (
        YAMLError,
        ValueError,
        UnicodeError,
        IndexError,
        TypeError,
        KeyError,
        OverflowError,
        RecursionError,
        AssertionError,
    ) as exc:
        mark = getattr(exc, "problem_mark", None)
        here = f"Line {mark.line + 1}, column {mark.column + 1} · " if mark else ""
        kind = "Duplicate key" if "duplicate" in type(exc).__name__.lower() else "Invalid YAML"
        raise prompt_templates.FollowUp("repair_yaml", f"{label} · {here}{kind}.") from None


def installed(name):
    return (ROOT / file_name(name)).read_text(encoding="utf-8")


@lru_cache(maxsize=6)
def _values(name, text):
    return _load(name, text)[1]


def defaults(name):
    return deepcopy(_values(name, installed(name)))


def _structure(file, field, fact, explanation):
    return ValidationFailure(f"{file}.yaml · {field} · {fact}", f"{file}.yaml · {explanation}")


def _positions(pipelines, keys):
    if not isinstance(pipelines, dict):
        raise _structure("workflow", "pipelines", "Expected a mapping.", "Supply named pipelines.")
    internal_keys = set(keys.values()) - keys.keys()
    for name, spec in pipelines.items():
        if not isinstance(spec, dict) or not isinstance(spec.get("states"), dict):
            raise _structure(
                "workflow",
                "pipelines",
                "Expected pipeline definitions with a states mapping.",
                f"Supply positions under pipelines.{name}.states.",
            )
        for key, node in spec["states"].items():
            if isinstance(node, dict) and internal_keys.isdisjoint(node):
                spec["states"][key] = {keys.get(k, k): v for k, v in node.items()}
                continue
            explanation = f"Check {name} / {key}. Use operation, check or wait."
            fact = (
                "Unsupported position key."
                if isinstance(node, dict)
                else "Expected a mapping for each position."
            )
            raise _structure("workflow", "pipelines.*.states", fact, explanation)


def runtime(project, workflow):
    """One explicit boundary between the public YAML and the in-memory card protocol."""
    p, w = dict(project), deepcopy(workflow)
    p.pop("version", None)
    w.pop("version", None)
    for k in ("workers", "staff", "operations", "pipelines", "schedules"):
        if not isinstance(w.get(k), dict):
            raise _structure("workflow", k, "Expected a mapping.", f"Define {k} as a mapping.")
    apps = p.pop("worker_apps", {})
    app_help = "Assign App aliases to existing Workers in worker_apps."
    if not isinstance(apps, dict):
        raise _structure("project", "worker_apps", "Expected a mapping.", app_help)
    if apps.keys() - w["workers"].keys():
        raise _structure("project", "worker_apps", "An entry refers to an undefined Worker.", app_help)
    worker_help = "Give each Worker a definition. Set App aliases in project.yaml."
    for name, worker in w["workers"].items():
        if not isinstance(worker, dict):
            raise _structure("workflow", "workers", "Expected a mapping for each Worker.", worker_help)
        if "app" in worker:
            raise _structure(
                "workflow", "workers.*.app", "App assignments belong in project.yaml.", worker_help
            )
        if name in apps:
            worker["app"] = apps[name]
    w["steps"] = w.pop("operations")
    _positions(w["pipelines"], {"operation": "step", "check": "operation"})
    return {**p, **w, "version": 3}


def seed():
    project = defaults("project")
    for k in ("name", "operator", "apps", "resources"):
        project.pop(k, None)
    return runtime(project, defaults("workflow"))


def separate(cfg):
    from .config import Worker

    cfg = {"mergeability_analysis": False, "ignore_failed_ci": False, **cfg}
    project = {"version": 1, **{k: cfg[k] for k in PROJECT if k != "worker_apps"}}
    workflow = {"version": 1, **{k: cfg[k] for k in WORKFLOW if k not in {"operations", "prompt_templates"}}}
    if "prompt_templates" in cfg:
        workflow["version"] = prompt_templates.workflow_version(cfg["prompt_templates"])
        workflow["prompt_templates"] = cfg["prompt_templates"]
    project["worker_apps"] = {name: w["app"] for name, w in cfg["workers"].items() if w.get("app")}
    workflow["workers"] = {name: Worker.workflow_settings(w) for name, w in cfg["workers"].items()}
    workflow["operations"] = cfg["steps"]
    workflow["pipelines"] = deepcopy(workflow["pipelines"])
    _positions(workflow["pipelines"], {"step": "operation", "operation": "check"})
    return {"project": project, "workflow": workflow}


def _field_path(roots, path, message=""):
    keys = path.split(".")
    # Cross-field graph validation has no Pydantic path. Locate the operation
    # or the named position in the actual YAML instead of pointing to line 1.
    if path == "config":
        match = re.match(r"Operation ([\w-]+)(?: / ([\w-]+))?", message)
        if match:
            keys = ["operations", match[1]]
            if match[2]:
                keys += ["choices", match[2]]
        else:
            pipelines = roots["workflow"].get("pipelines")
            if not isinstance(pipelines, dict):
                return ""
            for name in pipelines:
                if isinstance(name, str) and message.startswith(name + " / "):
                    keys = ["pipelines", name, "states", message.split(" / ", 1)[1].split()[0]]
                    break
    if keys[0] == "steps":
        keys[0] = "operations"
    if keys[0] == "workers" and keys[-1] == "app":
        keys = ["worker_apps", keys[1]]
    name = next((k for k in FILES if keys[0] in GROUPS[k]), None)
    if not name:
        return ""
    node = roots[name]
    line = None
    for key in keys:
        if isinstance(node, dict) and key in node:
            line = node.lc.key(key)[0] + 1
            node = node[key]
        elif isinstance(node, list) and key.isdigit() and int(key) < len(node):
            line = node.lc.item(int(key))[0] + 1
            node = node[int(key)]
        else:
            break
    number = f"Line {line} · " if line else ""
    return f"{file_name(name)} · {number}{'.'.join(keys)}"


def _location(roots, path, message):
    location = _field_path(roots, path, message)
    return f"{location} · {message}" if location else message


def _pair(files):
    if not isinstance(files, dict) or set(files) != set(FILES):
        raise prompt_templates.FollowUp("repair_files", "Invalid files mapping.")
    roots, values = {}, {}
    for key in FILES:
        roots[key], values[key] = _load(key, files[key])
    return roots, values


def parse(files):
    return _validate(*_pair(files))


def _validate(roots, values):
    from .config import InvalidFields, Project

    try:
        return Project.parse(runtime(**values))
    except InvalidFields as exc:
        raise InvalidFields(
            {k: _location(roots, k, v) for k, v in exc.fields.items()},
            facts={_field_path(roots, k) or k: v for k, v in exc.facts.items()},
        ) from None
    except ValidationFailure:
        raise
    except Error as exc:
        raise ValidationFailure(
            "Invalid project or workflow structure.", _location(roots, "config", str(exc))
        ) from None


def _update(node, value, previous=None):
    """Patch the round-trip tree. Avoid re-serializing an untouched file."""
    if isinstance(value, dict):
        if not isinstance(node, CommentedMap):
            node = CommentedMap()
        for key in list(node):
            if key not in value:
                del node[key]
        for key, v in value.items():
            known = isinstance(previous, dict) and key in previous
            # A hand-written file may omit defaults. Keep them omitted on
            # unrelated edits, including fields nested in Worker definitions.
            if key not in node and known and previous[key] == v:
                continue
            node[key] = _update(node.get(key), v, previous[key] if known and key in node else None)
        return node
    if isinstance(value, list):
        if not isinstance(node, CommentedSeq):
            node = CommentedSeq()
        del node[len(value) :]
        for i, v in enumerate(value):
            if i >= len(node):
                node.append(_update(None, v))
            else:
                prior = previous[i] if isinstance(previous, list) and i < len(previous) else None
                node[i] = _update(node[i], v, prior)
        return node
    if (
        node == value
        and (isinstance(node, str) == isinstance(value, str))
        and (type(node) is bool) == (type(value) is bool)
    ):
        return node
    if isinstance(value, str) and "\n" in value:
        return LiteralScalarString(value)
    return value


def _dump(tree):
    out = io.StringIO()
    _yaml().dump(tree, out)
    return checked(out.getvalue())


def render(cfg, files=None):
    values = separate(cfg)
    if files:
        roots, source = _pair(files)
        previous = separate(_validate(roots, source))
    else:
        files = {name: installed(name) for name in FILES}
        previous = {name: _values(name, text) for name, text in files.items()}
        roots = {}
    result = {}
    for name in FILES:
        text = files[name]
        wanted, old = values[name], previous[name]
        if old == wanted:
            result[name] = text
            continue
        tree = roots[name] if roots else _load(name, text)[0]
        result[name] = _dump(_update(tree, wanted, old))
    return result


def initial(config, workflow=None):
    """Use a portable workflow before any operation has been published to a pipeline."""
    from .config import Project

    cfg = Project.parse(config)
    if workflow is None:
        return cfg, None
    files = render(cfg)
    files["workflow"] = checked(workflow)
    return parse(files), files


def validate_base(name, text):
    """The project template is intentionally unconfigured and cannot run as a project."""
    try:
        _, values = _load(name, text)
        required = set(GROUPS[name])
        if name == "project":
            # Saved project bases predating this opt-in still accompany format 4 workflows.
            required.difference_update({"mergeability_analysis", "ignore_failed_ci"})
        if name == "workflow":
            if values["version"] == 1:
                required.remove("prompt_templates")
            else:
                prompt_templates.validate(values["prompt_templates"])
        if missing := required - values.keys():
            raise Error("Missing template field " + sorted(missing)[0])
    except Error as exc:
        raise Error(f"Invalid template base in .galere/templates/{file_name(name)}. {exc}") from None


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def diff(left, right, a, b):
    return "".join(
        unified_diff(left.splitlines(keepends=True), right.splitlines(keepends=True), fromfile=a, tofile=b)
    )


def _items(workflow):
    """Compare prompts and named definitions independently of models, timers and App settings."""
    for group in (
        "base_prompts",
        "prompt_templates",
        "operations",
        "choice_presets",
        "pipelines",
        "workers",
        "staff",
        "schedules",
    ):
        entries = workflow.get(group)
        if not isinstance(entries, dict):
            continue
        for key, value in entries.items():
            if group in ("workers", "staff", "schedules"):
                if isinstance(value, dict) and "prompt" in value:
                    yield (group, key, "prompt"), value["prompt"]
            else:
                yield (group, key), value


def workflow_updates(ours, base, template):
    local, old, new = (dict(_items(_values("workflow", text))) for text in (ours, base, template))
    return {
        path: local.get(path) != old.get(path) and local.get(path) != new.get(path)
        for path in sorted(old.keys() | new.keys())
        if old.get(path) != new.get(path)
    }


def _block(root, lines, path):
    """Locate a whole block entry. Leave flow-style or missing entries to Git."""
    for key in path[:-1]:
        root = root.get(key) if isinstance(root, dict) else None
    if not isinstance(root, CommentedMap) or path[-1] not in root or root.fa.flow_style():
        return None
    start, indent = root.lc.key(path[-1])
    if lines[start][:indent].strip():
        return None
    end = start + 1
    while end < len(lines):
        line = lines[end]
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        end += 1
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    return start, end, indent


def _review_edits(ours, result, paths):
    """Even disjoint line edits can change the meaning of the same prompt or pipeline."""
    if not paths:
        return result
    original = _load("workflow", ours)[0]
    try:
        combined = _load("workflow", result)[0]
    except Error:
        return result  # The editor will show the validation error on the draft.
    before, after = ours.splitlines(keepends=True), result.splitlines(keepends=True)
    changes = []
    for path in paths:
        a, b = _block(original, before, path), _block(combined, after, path)
        if not a or not b or a[2] != b[2]:
            continue
        left = "".join(before[a[0] : a[1]])
        right = "".join(after[b[0] : b[1]])
        if left != right:
            changes.append((b[0], b[1], left, right))
    for start, end, left, right in sorted(changes, reverse=True):
        after[start:end] = [
            "<<<<<<< Project\n",
            left if left.endswith("\n") else left + "\n",
            "=======\n",
            right if right.endswith("\n") else right + "\n",
            ">>>>>>> Installed Galère\n",
        ]
    return checked("".join(after))


def merge(name, ours, base, template):
    """Git's three-way file merge prints conflicts without touching the live checkout."""
    file_name(name)
    with tempfile.TemporaryDirectory(prefix="galere-merge-") as folder:
        paths = []
        for i, body in enumerate((ours, base, template)):
            path = Path(folder) / str(i)
            path.write_bytes(checked(body).encode())
            paths.append(path)
        try:
            proc = subprocess.run(
                [
                    "git",
                    "-c",
                    "merge.conflictStyle=merge",
                    "merge-file",
                    "-p",
                    "-L",
                    "Project",
                    "-L",
                    "Previous template",
                    "-L",
                    "Installed Galère",
                    *paths,
                ],
                cwd=folder,
                capture_output=True,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise prompt_templates.FollowUp("repair_git", "Could not run git merge-file.") from None
    # merge-file reports the conflict count (capped at 127), or a negative
    # error status converted by the shell to 255.
    if not 0 <= proc.returncode <= 127:
        raise prompt_templates.FollowUp("repair_merge_failed", "Git could not merge the template.")
    result = checked(proc.stdout.decode())
    if bool(proc.returncode) != bool(MARKER.search(result)):
        raise prompt_templates.FollowUp("repair_markers", "Unexpected Git conflict markers.")
    if name == "workflow" and not proc.returncode and result != ours:
        changes = workflow_updates(ours, base, template)
        return _review_edits(ours, result, [path for path, edited in changes.items() if edited])
    return result


def snapshot(store, data):
    from . import host
    from .projects import History

    history = History(store, data["project"])
    with host.lock(history.mutex):
        with store.transaction(read=True) as tx:
            current = tx.project(data["project"])
            if data.get("revision", current["revision"]) != current["revision"]:
                raise prompt_templates.FollowUp(
                    "repair_reload", "Configuration changed while you were editing."
                )
        return current, history.files(), history.files(templates=True)


def edit(store, data):
    """Preview only. No draft or conflict marker ever enters the Git worktree."""
    from .config import Project

    current, saved, bases = snapshot(store, data)
    templates = {name: installed(name) for name in FILES}
    op = data.get("op", "open")
    if op == "status":
        local, incoming = (dict(_items(_values("workflow", pair["workflow"]))) for pair in (saved, templates))
        return {
            "pending": [name for name in FILES if bases[name] != templates[name]],
            "different": [
                ".".join(key)
                for key in sorted(local.keys() | incoming.keys())
                if local.get(key) != incoming.get(key)
            ],
        }
    if op == "updates":
        previous, latest = bases["workflow"], templates["workflow"]
        if previous == latest:
            return None
        changes = workflow_updates(saved["workflow"], previous, latest)
        return {
            "changed": [".".join(key) for key in changes],
            "edited": [".".join(key) for key, edited in changes.items() if edited],
        }
    if op == "open":
        return {
            "files": saved,
            "revision": current["revision"],
            "templates": {k: {"base": digest(bases[k]), "installed": digest(templates[k])} for k in FILES},
        }
    files = data.get("files", saved)
    if not isinstance(files, dict) or set(files) != set(FILES):
        raise prompt_templates.FollowUp("repair_files", "Invalid files mapping.")
    if op == "format":
        cfg = Project.parse(data["config"])
        files = render(cfg, files)
        actual = parse(files)
        if actual != cfg:
            raise prompt_templates.FollowUp("repair_format", "Could not display this configuration as YAML.")
        return {"files": files}
    if op == "validate":
        return {"config": parse(files)}
    if op not in ("compare", "merge"):
        raise prompt_templates.FollowUp("repair_operation", "Unknown document operation.")
    name = data.get("file")
    label = file_name(name)
    text = checked(files[name])
    template = templates[name]
    if op == "compare":
        return {
            "changes": diff(saved[name], text, "Saved " + label, "Draft " + label),
            "template": diff(bases[name], template, "Previous template", "Installed template"),
            "local": diff(template, text, "Installed template", "Draft " + label),
        }
    parse(files)
    merged = merge(name, text, bases[name], template)
    return {"text": merged, "template": digest(template), "conflicts": len(CONFLICT.findall(merged))}


CONFLICT = re.compile(
    r"^<<<<<<< Project\r?\n(.*?)^=======\r?\n(.*?)^>>>>>>> Installed Galère(?:\r?\n|\Z)", re.M | re.S
)
