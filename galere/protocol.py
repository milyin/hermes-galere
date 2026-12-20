"""One reply contract for execution, prompts, validation and the editor's preview."""

from __future__ import annotations

import json
import re

from jsonschema import Draft202012Validator

from . import pipelines as flow
from .store import Error

TEXT = {"type": "string", "maxLength": 4096}
URL = {"type": "string", "minLength": 1, "maxLength": 2048, "pattern": r"^(?!.*[\x00-\x1f])(?=.*\S)"}
LINK_NAME = r"^[\w .:/-]{1,100}$"


class InvalidReply(Error):
    def __init__(self, path, message, category="schema"):
        self.path = path
        self.category = category
        super().__init__(f"{path} · {message}")


def contract(snap, *, external=False):
    state = flow.step(snap)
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


def schedule():
    signals = flow.vocabulary()
    return {k: signals[k] for k in ("ready", "blocked")}


def schema(run):
    context = run["context"]
    allowed = context["contract"]
    props = {
        "request": {"const": run["request"]},
        "status": {"type": "string", "enum": list(allowed)},
        "reason": TEXT,
        "memory": TEXT,
    }
    rules = []
    if run["card"]:
        assignment = run["config"].get("assignment")
        frozen = {"task"}
        if assignment in {"propose", "apply"}:
            frozen.add("report")
            if assignment == "apply":
                frozen.update(("proposal", "approval"))
        if assignment == "verify_goal":
            frozen.add("plan")
        existing = context["links"]
        required = sorted(frozen & existing.keys())
        props["links"] = {
            "type": "object",
            "minProperties": 1,
            "maxProperties": 64,
            "propertyNames": {"pattern": LINK_NAME},
            "required": required,
            "properties": {k: {"const": existing[k]} for k in required},
            "additionalProperties": URL,
        }
    elif "planning" in context:
        props["updates"] = {
            "type": "array",
            "maxItems": 100,
            "items": {
                "type": "object",
                "required": ["source", "plan"],
                "additionalProperties": False,
                "properties": {"source": URL, "plan": URL},
            },
        }
    for status, spec in allowed.items():
        fields = spec.get("require", [])
        links = [f[6:] for f in fields if f.startswith("links.")]
        check = {"required": [], "properties": {}}
        if "reason" in fields:
            check["required"].append("reason")
            check["properties"]["reason"] = {"pattern": r"\S"}
        if links:
            check["required"].append("links")
            check["properties"]["links"] = {"required": links}
        if status == "report" or status in run["config"].get("report_results", []):
            check["properties"].setdefault("links", {})["propertyNames"] = {
                "not": {"pattern": r"^delivery(?:-\d+)?$"}
            }
        if check["required"] or check["properties"]:
            rules.append({"if": {"properties": {"status": {"const": status}}}, "then": check})
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "required": ["request", "status"],
        "additionalProperties": False,
        "properties": props,
        **({"allOf": rules} if rules else {}),
    }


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
    path = "/" + "/".join(str(p) for p in err.absolute_path)
    if err.validator == "required":
        field = next(k for k in err.validator_value if k not in err.instance)
        path = path.rstrip("/") + "/" + field
        if field == "links":
            missing = next(
                (
                    k
                    for k in run["context"]["contract"].get(result.get("status"), {}).get("require", [])
                    if k.startswith("links.")
                ),
                None,
            )
            if missing:
                path = "/" + missing.replace(".", "/")
    special = {
        "/request": "Result does not identify this request. Copy the current request ID exactly.",
        "/status": "Unexpected verdict. Choose " + ", ".join(run["context"]["contract"]) + ".",
        "/links/task": "Keep the original task link.",
        "/links/report": "Include the report permalink. Reuse an existing signed publication. Do not post it again.",
        "/links/proposal": "Provide a new proposal comment for the operator.",
        "/links/plan": "Include the updated plan comment link.",
        "/links/delivery": "Return the published delivery link, or choose report for findings without a delivery.",
    }
    if err.validator == "additionalProperties":
        msg = "Remove unknown fields. Allowed fields are " + ", ".join(err.schema["properties"]) + "."
    elif err.validator == "not":
        msg = "Keep deliveries separate from a report-only result."
    elif path == "/reason" and result.get("status") == "blocked":
        msg = "Blocked result needs a reason."
    else:
        msg = special.get(
            path,
            "Include this required field."
            if err.validator == "required"
            else "Keep the original link."
            if err.validator == "const"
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
    error = next(Draft202012Validator(schema(run)).iter_errors(result), None)
    if error:
        raise _violation(error, run, result if isinstance(result, dict) else {})
    if run["card"]:
        previous = run["context"]["links"]
        refs = result.get("links", previous)
        if (
            run["config"].get("assignment") == "propose"
            and result["status"] == "ready"
            and (not refs.get("proposal") or refs["proposal"] == previous.get("proposal"))
        ):
            raise InvalidReply("/links/proposal", "Provide a new proposal comment for the operator.")
        if (
            run["config"].get("assignment") == "verify_goal"
            and result["status"] != "blocked"
            and refs.get("report") == refs.get("plan")
        ):
            raise InvalidReply("/links/report", "Include an independent review of the goal.")
    return result


def preview(cfg, data):
    name, key = data.get("pipeline"), data.get("state")
    if not isinstance(name, str) or name not in cfg["pipelines"] or not isinstance(key, str):
        raise Error("Choose a pipeline and a Worker step.")
    snap = flow.capture(cfg, name)
    snap["state"] = key
    state = flow.definition(snap)["states"].get(key)
    if not state or "worker" not in state:
        raise Error("Choose a Worker step.")
    existing = data.get("links", {"task": "work:example"})
    if "links" not in data:
        for field in {
            "propose": ["report"],
            "apply": ["report", "proposal", "approval"],
            "verify_goal": ["plan"],
            "review": ["delivery"],
            "merge": ["delivery"],
        }.get(state.get("assignment"), []):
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
        "config": {**state, "report_results": flow.report_results(snap)},
        "context": {
            "contract": contract(snap, external=True),
            "links": existing,
        },
    }
    result = {"schema": schema(run), "contract": run["context"]["contract"], "links": existing}
    if "reply" in data:
        try:
            reply = decode(data["reply"], run)
            result["destination"] = state["on"][reply["status"]]
        except InvalidReply as exc:
            result.update(error=str(exc), field=exc.path)
    return result
