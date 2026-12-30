"""One reply contract for execution, prompts, validation and the editor's preview."""

from __future__ import annotations

import json
import re

from pydantic.json_schema import GenerateJsonSchema
from pydantic_core import SchemaValidator, ValidationError
from pydantic_core import core_schema as c

from . import pipelines as flow
from . import prompt_templates, steps
from .store import Error

URL = c.str_schema(
    min_length=1, max_length=2048, pattern=r"^(?!.*[\x00-\x1f])(?=.*\S)", regex_engine="python-re"
)
LINK_NAME = r"^(?!.*[\x00-\x1f])[\w .:/-]{1,100}$"
NO_DELIVERY = r"^(?!delivery(?:-\d+)?$)" + LINK_NAME[1:]


class InvalidReply(Error):
    def __init__(self, path, message, category="schema", *, code="evidence"):
        self.code = code
        self.path = path
        self.category = category
        super().__init__(f"{path} · {message}")


def check_report_source(publication, source):
    if publication == "report" and not source:
        raise InvalidReply("/links/task", "A report discussion needs an external task.", code="external")


def failure_facts(exc):
    """The exception text is for operators. Only classified facts select model instructions."""
    if isinstance(exc, InvalidReply):
        return dict(category=exc.category, field=exc.path, code=exc.code)
    return dict(category="evidence", field="/", code="evidence")


def turn_feedback(context):
    """Old quiet waits explicitly retained the continuation separately from the launch error."""
    if "feedback" in context:
        return context["feedback"]
    if context.get("quiet_host") and context.get("reason"):
        return {"findings": context["reason"]}
    return {}


def _legacy_code(fault):
    # Older supervisors stored only a category and safe path. A link failure
    # could mean either a missing field or a changed original. Never guess which.
    if fault["category"] == "json":
        return "json"
    if fault["category"] == "schema":
        if fault["field"] in {"/status", "/request", "/reason"}:
            return fault["field"][1:]
        return "format"
    return "evidence"


def correction(texts, choices, fault):
    """Render the safe path and guidance using this reservation's result names."""
    texts = prompt_templates.corrections(texts)
    name = "reply_" + (fault.get("code") or _legacy_code(fault))
    values = {"choices": ", ".join(choices)} if name == "reply_status" else {}
    guidance = prompt_templates.render(texts, name, values)
    return prompt_templates.render(texts, "correction", dict(field=fault["field"], guidance=guidance))


def contract(snap, *, external=False):
    return step_contract(flow.step(snap), external=external)


def step_contract(state, *, external=False):
    choices = {}
    for key, choice in state["choices"].items():
        fields = steps.required(state, key, external=external)
        spec = {"description": choice["prompt"], "require": fields}
        # A standalone operation preview has no routes yet. At dispatch, only
        # a non-publishing resolution wait can resume at the same position.
        if (
            fields == ["reason"]
            and not steps.publication(state, key)
            and ("on" not in state or state["on"][key].get("wait") == "resolution")
        ):
            spec["quiet_host"] = True
        choices[key] = spec
    return choices


def schedule(templates=None):
    texts = prompt_templates.worker(templates)
    return {
        "ready": {"description": prompt_templates.render(texts, "scheduled_ready")},
        "blocked": {
            "description": prompt_templates.render(texts, "scheduled_blocked"),
            "require": ["reason"],
        },
    }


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


def example_links(run, status, sample):
    """Build the example from the selected publication without changing the turn's evidence."""
    existing = run["context"]["links"]
    output = steps.publication(run["config"], status)
    if output == "report":
        return {key: value for key, value in existing.items() if re.fullmatch(NO_DELIVERY, key)}
    if output == "proposal":
        if sample == existing.get("proposal"):
            # A project may use the previous comment itself as its example.
            sample = f"{existing['task']}#{run['request']}"
        return {**existing, "proposal": sample}
    return dict(existing)


def _links(run, status, fields):
    cfg = run["config"]
    existing = run["context"]["links"]
    report = steps.publication(cfg, status) == "report"
    keep = {"task"}
    if steps.has(cfg, "proposal", "plan"):
        keep.add("report")
        if steps.has(cfg, "plan"):
            keep.update(("proposal", "approval"))
    if steps.has(cfg, "findings"):
        keep.add("plan")
    if not report and steps.has(cfg, "review"):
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


def _quiet_host():
    per_cpu = c.typed_dict_schema(
        {
            "ids": c.typed_dict_field(
                c.list_schema(c.int_schema(ge=0, le=65535), min_length=1, max_length=64)
            ),
            "max_percent": c.typed_dict_field(c.float_schema(ge=0, lt=100, allow_inf_nan=False)),
        },
        extra_behavior="forbid",
    )
    return c.typed_dict_schema(
        {
            "max_busy_cpus": c.typed_dict_field(c.float_schema(gt=0, le=65536, allow_inf_nan=False)),
            "per_cpu": c.typed_dict_field(per_cpu, required=False),
        },
        extra_behavior="forbid",
    )


def quiet_host_schema():
    return ReplySchema().generate(_quiet_host())


def quiet_host_limits(value):
    """Apply the same strict limits to operator requests and Worker replies."""
    try:
        SchemaValidator(_quiet_host()).validate_python(value, strict=True)
        return value
    except ValidationError:
        raise Error("Check the quiet host limits and any selected CPU IDs.") from None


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
        if run["context"].get("conflict") and steps.publication(run["config"], status) == "review":
            props["keep_approval"] = c.typed_dict_field(c.bool_schema(), required=False)
        if run["card"]:
            if spec.get("quiet_host"):
                props["quiet_host"] = c.typed_dict_field(_quiet_host(), required=False)
            props["links"] = c.typed_dict_field(
                _links(run, status, fields), required=any(k.startswith("links.") for k in fields)
            )
            if "recovery" in run["context"] and steps.publication(run["config"], status) == "delivery":
                props["delivery_heads"] = c.typed_dict_field(
                    c.dict_schema(URL, c.str_schema(pattern=r"^[0-9a-f]{40}$"), min_length=1, max_length=64)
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


def parse_json(raw):
    """Parse bounded Worker JSON, rejecting duplicates and non-finite numbers."""
    if not isinstance(raw, (str, bytes)) or len(raw) > 64000:
        raise InvalidReply("/", "Missing or oversized response.", "json", code="missing")
    try:
        answer = json.loads(raw, object_pairs_hook=_unique)
        json.dumps(answer, allow_nan=False, ensure_ascii=False).encode()
        return answer
    except (ValueError, RecursionError, UnicodeError):
        raise InvalidReply(
            "/", "Invalid JSON response or duplicate properties.", "json", code="json"
        ) from None


def _violation(err, run, result):
    kind = err["type"]
    # Locations start with the matched branch name. Never copy unknown field
    # names, arbitrary model text or link values into the retained event.
    parts = err["loc"][1:]
    if "recovery" in run["context"] and parts and parts[0] == "delivery_heads":
        return InvalidReply(
            "/delivery_heads", "Map each recovered PR URL to its full tested 40-character commit SHA."
        )
    path = "/" + "/".join(map(str, parts))
    if kind in {"union_tag_invalid", "union_tag_not_found"}:
        path = "/status"
    if kind == "missing" and path == "/links":
        required = run["context"]["contract"][result["status"]]["require"]
        field = next(k for k in required if k.startswith("links."))
        path = "/" + field.replace(".", "/")
    if kind == "extra_forbidden":
        if parts and parts[0] == "updates":
            return InvalidReply("/updates", "Update contains unknown fields.", code="updates")
        return InvalidReply("/", "Reply contains unknown fields.", code="unknown")
    if parts and parts[-1] == "[key]":
        if len(parts) == 3 and re.fullmatch(r"delivery(?:-\d+)?", str(parts[1])):
            return InvalidReply("/links", "Report includes delivery links.", code="report_only")
        return InvalidReply("/links", "Invalid link name.", code="link_name")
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
    if path.startswith("/links/") and kind == "literal_error":
        return InvalidReply(path, "Original link changed.", code="original")
    special = {
        "/request": ("request", "Result does not identify this request."),
        "/status": (
            "status",
            "Unexpected verdict. Allowed results · " + ", ".join(run["context"]["contract"]),
        ),
        "/reason": ("reason", "Missing or invalid explanation."),
        "/links/task": ("task", "Original task link missing or invalid."),
        "/links/report": ("report", "Report permalink missing or invalid."),
        "/links/proposal": ("proposal", "Proposal permalink missing or invalid."),
        "/links/plan": ("plan", "Plan permalink missing or invalid."),
        "/links/delivery": ("delivery", "Delivery link missing or invalid."),
    }
    default = (
        ("required", "Missing required field.")
        if kind == "missing"
        else ("format", "Invalid type, length or format.")
    )
    code, message = special.get(path, default)
    return InvalidReply(path, message, code=code)


def decode(raw, run):
    result = parse_json(raw)
    try:
        SchemaValidator(_envelope(run)).validate_python(result, strict=True)
    except ValidationError as exc:
        error = exc.errors(include_url=False, include_context=False, include_input=False)[0]
        raise _violation(error, run, result if isinstance(result, dict) else {}) from None
    if run["card"]:
        previous = run["context"]["links"]
        refs = result.get("links", previous)
        if "quiet_host" in result and refs.get("question"):
            raise InvalidReply("/quiet_host", "A question is incompatible with quiet_host.", code="quiet")
        output = steps.publication(run["config"], result["status"])
        if output == "proposal" and (
            not refs.get("proposal") or refs["proposal"] == previous.get("proposal")
        ):
            raise InvalidReply("/links/proposal", "A new proposal comment is missing.", code="proposal")
        if steps.duty(output) == "findings" and refs.get("report") == refs.get("plan"):
            raise InvalidReply("/links/report", "Independent review of the goal missing.", code="findings")
    return result


def preview(cfg, data):
    if "definition" in data:
        state = data["definition"]
        try:
            steps.check_definition("preview", state, cfg["workers"])
        except ValueError as exc:
            raise Error(str(exc)) from None
        node = {**state, "publications": steps.outputs(state)}
        return _example(cfg, node, step_contract(node, external=True), data)
    name, key = data.get("pipeline"), data.get("state")
    if not isinstance(name, str) or name not in cfg["pipelines"] or not isinstance(key, str):
        raise Error("Choose a pipeline and a Worker step.")
    snap = flow.capture(cfg, name)
    snap["state"] = key
    state = flow.definition(snap)["states"].get(key)
    if not state or "worker" not in state:
        raise Error("Choose a Worker step.")
    return _example(cfg, state, contract(snap, external=True), data)


def _example(cfg, state, choices, data):
    existing = data.get("links", {"task": "work:example"})
    if "links" not in data:
        seeds = {
            "proposal": ["report"],
            "plan": ["report", "proposal", "approval"],
            "findings": ["plan"],
            "review": ["delivery"],
        }
        for check in steps.publications(state).values():
            for field in seeds.get(steps.duty(check), []):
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
        "config": state,
        "context": {
            "contract": choices,
            "links": existing,
        },
    }
    result = {"schema": schema(run), "contract": run["context"]["contract"], "links": existing}
    if "choices" in state:
        texts = prompt_templates.worker(cfg.get("prompt_templates"))
        result["role_prompt"] = steps.role_prompt(cfg["workers"][state["worker"]], texts)
        result["prompt"] = steps.render(state["prompt"], result["contract"], texts)
        result["instructions"] = operation_instructions(texts, result["role_prompt"], result["prompt"])
    if "reply" in data:
        try:
            reply = decode(data["reply"], run)
            result["valid"] = True
            if "on" in state:
                result["destination"] = state["on"][reply["status"]]
        except InvalidReply as exc:
            result.update(
                error=str(exc),
                field=exc.path,
                correction=correction(cfg.get("prompt_templates"), choices, failure_facts(exc)),
            )
    return result


def operation_instructions(texts, goal, operation):
    return "\n\n".join(
        (
            prompt_templates.render(texts, "role_prompt", {"goal": goal}),
            prompt_templates.render(texts, "operation_prompt", {"operation": operation}),
        )
    )
