"""One reply contract for execution, prompts, validation and the editor's preview."""

from __future__ import annotations

import json
import re

from pydantic.json_schema import GenerateJsonSchema
from pydantic_core import SchemaValidator, ValidationError
from pydantic_core import core_schema as c

from . import pipelines as flow
from . import steps
from .store import Error

URL = c.str_schema(
    min_length=1, max_length=2048, pattern=r"^(?!.*[\x00-\x1f])(?=.*\S)", regex_engine="python-re"
)
LINK_NAME = r"^(?!.*[\x00-\x1f])[\w .:/-]{1,100}$"
NO_DELIVERY = r"^(?!delivery(?:-\d+)?$)" + LINK_NAME[1:]


class InvalidReply(Error):
    def __init__(self, path, message, category="schema"):
        self.path = path
        self.category = category
        super().__init__(f"{path} · {message}")


def contract(snap, *, external=False):
    state = flow.step(snap)
    if "choices" in state:
        return step_contract(state, external=external)
    # Keep the original reply language for already-started cards.
    result = {}
    for name, route in state["on"].items():
        signal = snap["signals"][name]
        required = [*signal.get("require", []), *route.get("require", [])]
        assignment = state.get("assignment")
        required.extend(flow.REQUIRED.get(assignment, {}).get(name, []))
        if external:
            required.extend(flow.EXTERNAL.get(assignment, {}).get(name, []))
        if route.get("wait") == "resolution":
            required.append("reason")
        result[name] = {"description": signal["description"], "require": sorted(set(required))}
    return result


def step_contract(state, *, external=False):
    return {
        key: {"description": v["prompt"], "require": steps.required(state, key, external=external)}
        for key, v in state["choices"].items()
    }


def schedule():
    signals = flow.vocabulary()
    return {k: signals[k] for k in ("ready", "blocked")}


class ReplySchema(GenerateJsonSchema):
    """Emit the same constraints as the strict, non-coercing runtime checks."""

    def dict_schema(self, schema):
        # A regex on a dict key becomes patternProperties. JSON Schema allows
        # unmatched keys by default. The runtime forbids them.
        shape = super().dict_schema(schema)
        if "patternProperties" in shape:
            shape["additionalProperties"] = False
        return shape

    def chain_schema(self, schema):
        # Both validators constrain the same value without transforming it.
        return {"allOf": [self.generate_inner(step) for step in schema["steps"]]}


def _links(run, status, fields):
    cfg = run["config"]
    existing = run["context"]["links"]
    report = steps.check_for(cfg, status) == "check_report" or ("checks" not in cfg and status == "report")
    keep = {"task"}
    if steps.has(cfg, "check_proposal", "verify_plans"):
        keep.add("report")
        if steps.has(cfg, "verify_plans"):
            keep.update(("proposal", "approval"))
    if steps.has(cfg, "check_goal", "check_findings"):
        keep.add("plan")
    if not report and steps.has(cfg, "check_review", "verify_delivery"):
        keep.update(k for k in existing if re.fullmatch(r"delivery(?:-\d+)?", k))
    required = {k[6:]: c.typed_dict_field(URL) for k in fields if k.startswith("links.")}
    for k in sorted(keep & existing.keys()):
        required[k] = c.typed_dict_field(c.literal_schema([existing[k]]))
    pattern = NO_DELIVERY if report else LINK_NAME
    return c.chain_schema(
        [
            c.dict_schema(
                c.str_schema(pattern=pattern, regex_engine="python-re"), URL, min_length=1, max_length=64
            ),
            c.typed_dict_schema(required, extra_behavior="allow"),
        ]
    )


def _envelope(run):
    """Generate a discriminated union for this exact request and its possible results."""
    forms = {}
    for status, spec in run["context"]["contract"].items():
        fields = spec.get("require", [])
        reason = "reason" in fields
        props = {
            "request": c.typed_dict_field(c.literal_schema([run["request"]])),
            "status": c.typed_dict_field(c.literal_schema([status])),
            "reason": c.typed_dict_field(
                c.str_schema(pattern=r"\S" if reason else None, max_length=4096), required=reason
            ),
            "memory": c.typed_dict_field(c.str_schema(max_length=4096), required=False),
        }
        if run["card"]:
            props["links"] = c.typed_dict_field(
                _links(run, status, fields), required=any(k.startswith("links.") for k in fields)
            )
        elif "planning" in run["context"]:
            update = c.typed_dict_schema(
                {k: c.typed_dict_field(URL) for k in ("source", "plan")}, extra_behavior="forbid"
            )
            props["updates"] = c.typed_dict_field(c.list_schema(update, max_length=100), required=False)
        forms[status] = c.typed_dict_schema(props, extra_behavior="forbid")
    return c.tagged_union_schema(forms, discriminator="status")


def schema(run):
    doc = ReplySchema().generate(_envelope(run))
    # The OpenAPI routing hint duplicates the bodies of all inline branches.
    doc.pop("discriminator", None)
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", **doc}


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate property")
    return result


def _parse(raw):
    if not isinstance(raw, (str, bytes)) or len(raw) > 64000:
        raise InvalidReply("/", "Missing or oversized response.", "json")
    try:
        answer = json.loads(raw, object_pairs_hook=_unique)
        json.dumps(answer, allow_nan=False, ensure_ascii=False).encode()
        return answer
    except (ValueError, RecursionError, UnicodeError):
        raise InvalidReply(
            "/", "Invalid JSON response. Return one object with unique fields.", "json"
        ) from None


def _violation(err, run, result):
    kind = err["type"]
    # Locations start with the matched branch name. Never copy unknown field
    # names, arbitrary model text or link values into the retained event.
    parts = err["loc"][1:]
    path = "/" + "/".join(map(str, parts))
    if kind in {"union_tag_invalid", "union_tag_not_found"}:
        path = "/status"
    if kind == "missing" and path == "/links":
        required = run["context"]["contract"][result["status"]]["require"]
        field = next(k for k in required if k.startswith("links."))
        path = "/" + field.replace(".", "/")
    if kind == "extra_forbidden":
        if parts and parts[0] == "updates":
            return InvalidReply("/updates", "Remove unknown fields. Each update needs source and plan.")
        return InvalidReply(
            "/", "Remove unknown fields. Return only the fields listed in the reply contract."
        )
    if parts and parts[-1] == "[key]":
        if len(parts) == 3 and re.fullmatch(r"delivery(?:-\d+)?", str(parts[1])):
            return InvalidReply("/links", "Keep deliveries separate from a report-only result.")
        return InvalidReply(
            "/links", "Give each link a short name using letters, numbers, spaces or .:/_- characters."
        )
    special = {
        "/request": "Result does not identify this request. Copy the current request ID exactly.",
        "/status": "Unexpected verdict. Choose " + ", ".join(run["context"]["contract"]) + ".",
        "/links/task": "Keep the original task link.",
        "/links/report": "Include the report permalink. Reuse an existing signed publication. Do not post it again.",
        "/links/proposal": "Provide a new proposal comment for the operator.",
        "/links/plan": "Include the updated plan comment link.",
        "/links/delivery": "Return the published delivery link.",
    }
    if path.startswith("/links/") and kind == "literal_error":
        msg = "Keep the original link. Omit links if the whole map is unchanged."
    elif path == "/reason":
        msg = "Explain the reason for this choice."
    else:
        msg = special.get(
            path,
            "Include this required field."
            if kind == "missing"
            else "Keep the original link."
            if kind == "literal_error"
            else "Check the type, length and format of this field.",
        )
    if (
        len(path) > 100
        or not re.fullmatch(r"/(?:[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+){0,3})?", path)
        or (
            path.startswith("/links/")
            and path[7:] not in run["context"]["links"]
            and "links." + path[7:]
            not in {f for spec in run["context"]["contract"].values() for f in spec.get("require", [])}
        )
    ):
        path = "/links"
    return InvalidReply(path, msg)


def decode(raw, run):
    result = _parse(raw)
    try:
        SchemaValidator(_envelope(run)).validate_python(result, strict=True)
    except ValidationError as exc:
        error = exc.errors(include_url=False, include_context=False, include_input=False)[0]
        raise _violation(error, run, result if isinstance(result, dict) else {}) from None
    if run["card"]:
        previous = run["context"]["links"]
        refs = result.get("links", previous)
        if steps.check_for(run["config"], result["status"]) == "check_proposal" and (
            not refs.get("proposal") or refs["proposal"] == previous.get("proposal")
        ):
            raise InvalidReply("/links/proposal", "Provide a new proposal comment for the operator.")
        if steps.check_for(run["config"], result["status"]) in {"check_goal", "check_findings"} and refs.get(
            "report"
        ) == refs.get("plan"):
            raise InvalidReply("/links/report", "Include an independent review of the goal.")
    return result


def preview(cfg, data):
    if "definition" in data:
        state = data["definition"]
        try:
            steps.check_definition("preview", state, cfg["workers"])
        except ValueError as exc:
            raise Error(str(exc)) from None
        return _example(cfg, {**state, "checks": {}}, step_contract(state), [], data)
    name, key = data.get("pipeline"), data.get("state")
    if not isinstance(name, str) or name not in cfg["pipelines"] or not isinstance(key, str):
        raise Error("Choose a pipeline and a Worker step.")
    snap = flow.capture(cfg, name)
    snap["state"] = key
    state = flow.definition(snap)["states"].get(key)
    if not state or "worker" not in state:
        raise Error("Choose a Worker step.")
    return _example(cfg, state, contract(snap, external=True), flow.report_results(snap), data)


def _example(cfg, state, choices, reports, data):
    existing = data.get("links", {"task": "work:example"})
    if "links" not in data:
        seeds = {
            "check_proposal": ["report"],
            "verify_plans": ["report", "proposal", "approval"],
            "check_goal": ["plan"],
            "check_findings": ["plan"],
            "check_review": ["delivery"],
            "verify_delivery": ["delivery"],
        }
        for check in steps.checks(state).values():
            for field in seeds.get(check, []):
                existing[field] = "work:" + field
    if (
        not isinstance(existing, dict)
        or not existing.get("task")
        or len(existing) > 64
        or any(
            not isinstance(k, str)
            or not re.fullmatch(LINK_NAME, k)
            or not isinstance(v, str)
            or not v.strip()
            or len(v) > 2048
            for k, v in existing.items()
        )
    ):
        raise Error("Supply a sample task and named links.")
    run = {
        "request": "preview",
        "card": "preview",
        "config": {**state, "report_results": reports},
        "context": {
            "contract": choices,
            "links": existing,
        },
    }
    result = {"schema": schema(run), "contract": run["context"]["contract"], "links": existing}
    if "choices" in state:
        result["role_prompt"] = steps.role_prompt(cfg["workers"][state["worker"]])
        result["prompt"] = steps.render(state["prompt"], result["contract"])
    if "reply" in data:
        try:
            reply = decode(data["reply"], run)
            result["valid"] = True
            if "on" in state:
                result["destination"] = state["on"][reply["status"]]
        except InvalidReply as exc:
            result.update(error=str(exc), field=exc.path)
    return result
