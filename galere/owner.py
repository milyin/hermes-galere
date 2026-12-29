"""Short owner-side commands for requests from a different Hermes profile.

Only a one-use request ID crosses the CLI. Keep App secrets in Hermes' owner
scope, even when the WebApp is focused on one of the managed profiles.
"""

from __future__ import annotations

from . import host
from .config import InvalidFields, selected_app
from .github import Apps, GitHub, canonical, reference
from .projects import public
from .prompt_templates import FollowUp, failure, refusal
from .store import Error, encode

OPERATOR = {
    "check_prerequisites",
    "check_tools",
    "scheduler",
    "create",
    "resume",
    "configure",
    "request_merge",
    "verify",
    "discover_app",
    "sync",
    "restore",
    "card.track",
}


def label(store, data, github=None):
    project = data["project"]
    with store.transaction(read=True) as tx:
        cfg = tx.project(project)["config"]
    url = canonical(cfg, data.get("issue"), "issues")
    name = data.get("label")
    if name != cfg["label"]:
        raise FollowUp("project_label")
    if github is None:
        repo = reference(cfg, url)[0]
        app = selected_app(cfg, repo, "ProjectManager")
        token = Apps().token(app, [repo["name"]])
        github = GitHub(cfg, {repo["name"]: token})
    github.label(url, name)
    with store.transaction("ProjectManager") as tx:
        tx.event("project.label", project, confirmed=True)
    return {"issue": url, "label": name}


def request(store, action, data):
    if action not in OPERATOR | {"label", "upstream.publish"}:
        raise Error("Unsupported owner action")
    public(encode(data))
    key = store.ident()
    option = "owner-" + key
    with store.transaction("operator") as tx:
        tx.set_option(option, {"action": action, "data": data, "at": tx.at})
    try:
        host.hermes(store, host.PULSE, "--owner", key, timeout=110)
        with store.transaction(read=True) as tx:
            reply = tx.option(option, {})
            if reply.get("fields"):
                raise InvalidFields(reply["fields"], checks=reply.get("checks"))
            if "result" not in reply:
                if "error" in reply:
                    raise refusal(reply)
                raise FollowUp("tool_check_external")
            return reply["result"]
    finally:
        with store.transaction("operator") as tx:
            tx.execute("DELETE FROM options WHERE name=?", option)


def apply(store, key):
    from .service import Service

    option = "owner-" + key
    with store.transaction("operator") as tx:
        request = tx.option(option)
        if not request or "action" not in request or tx.at - request["at"] > 90:
            raise Error("This owner request is unavailable or expired")
        tx.set_option(option, {"claimed": True, "at": tx.at})
    action, data = request["action"], request["data"]
    try:
        if action in OPERATOR:
            value = Service(store).operator(action, data)
        elif action == "upstream.publish":
            from . import upstream

            value = upstream.publish(store, data["topic"], Apps())
        elif action == "label":
            value = label(store, data)
        else:
            raise Error("Unsupported owner action")
        response = {"result": value}
    except InvalidFields as exc:
        response = {"error": str(exc)[:500], "fields": exc.fields, "checks": exc.checks}
    except Error as exc:
        response = failure(exc)
    with store.transaction("operator") as tx:
        if tx.option(option):
            tx.set_option(option, {**response, "at": tx.at})
