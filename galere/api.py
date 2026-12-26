"""One implementation shared by Hermes' profile-aware dashboard and plugin RPC."""

import json
import sqlite3

from fastapi import APIRouter, Body, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from . import VERSION, diagnostics, host
from .activation import LOADED_BUILD, RESTART, installed_build
from .config import InvalidFields
from .keys import MAX_PEM, import_key
from .store import Error

router = APIRouter()


def _update_required(client):
    """Block writes during a replacement, including between two overview polls."""
    installed = installed_build()
    if not installed:
        return dict(ok=False, recovery="incomplete", error="Finish installing Galère and reload the tab.")
    if installed != LOADED_BUILD:
        return dict(ok=False, recovery="restart", error="Galère has been updated. " + RESTART)
    if client is not None and client != LOADED_BUILD:
        return dict(ok=False, recovery="reload", error="Reload this tab to use the updated Galère.")
    return None


def _save_key(data):
    """Keep the secret out of project actions, validation echoes, events and owner requests."""
    try:
        if not isinstance(data, dict) or set(data) - {"build"} != {"app_id", "pem", "replace"}:
            raise Error("Supply an App ID and the contents of a .pem file.")
        if problem := _update_required(data.get("build")):
            return problem
        if not isinstance(data["pem"], str) or len(data["pem"]) > MAX_PEM:
            raise Error("Choose a GitHub App .pem file up to 64 KiB.")
        saved = import_key(data["app_id"], data["pem"].encode("ascii"), replace=data["replace"])
        return {"ok": True, "saved": saved}
    except Error as exc:
        return {"ok": False, "error": str(exc)}
    except Exception:
        return {"ok": False, "error": "Could not import the key. Check the file and default profile."}


@router.post("/github-key")
async def github_key(request: Request):
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        return dict(ok=False, error="Choose a GitHub App .pem file.")
    try:
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > MAX_PEM * 2:
                return dict(ok=False, error="Choose a GitHub App .pem file up to 64 KiB.")
            raw.extend(chunk)
        return await run_in_threadpool(_save_key, json.loads(raw))
    except Exception:
        return dict(ok=False, error="Could not import the key. Check the file and default profile.")


def webapp_rpc(params):
    """Only the public WebApp routes. Never let a transport echo inputs on error."""
    if not isinstance(params, dict):
        return dict(ok=False, error="Supply a Galère WebApp request.")
    route = params.get("route")
    if route == "status":
        return dict(version=VERSION, build=LOADED_BUILD, installed_build=installed_build())
    body = params.get("body")
    if not isinstance(body, dict) or not body.get("build"):
        return dict(ok=False, error="Reload Galère before continuing.", recovery="reload")
    if route == "github-key":
        return _save_key(body)
    if route not in ("view", "action"):
        return dict(ok=False, error="Unknown Galère WebApp request.")
    try:
        return _call(body, write=route == "action")
    except HTTPException as exc:
        return dict(ok=False, error=exc.detail)
    except Exception:
        return dict(ok=False, error="Galère could not finish this request. Check the gateway status.")


@router.get("/status")
def status():
    try:
        store, staff = host.installation()
        with store.transaction(read=True) as tx:
            return dict(
                version=VERSION,
                build=LOADED_BUILD,
                installed_build=installed_build(),
                staff=staff,
                cron=tx.option("cron", {}),
                projects=tx.all("SELECT id,paused FROM projects WHERE removed IS NULL"),
            )
    except Error as exc:
        raise HTTPException(400, str(exc)) from exc


def _check_data(action, data):
    # Reject misshapen fields before a lookup, GitHub call or state change. In
    # particular, a nonempty string such as "false" must never authorize delivery.
    for name in (
        "project",
        "card",
        "run",
        "id",
        "message",
        "session",
        "worker",
        "revision",
        "job",
        "role",
        "topic",
        "invite_project",
    ):
        if name in data and not isinstance(data[name], str):
            if name == "card" and data[name] is None and action in ("activity", "card.create"):
                continue
            raise InvalidFields(
                {name: f"Supply {name} as text. Use card names or full IDs from overview or detail."}
            )
    for name in ("delivery", "enabled", "require_scheduler"):
        if name in data and type(data[name]) is not bool:
            raise InvalidFields({name: f"Use true or false without quotes for {name}."})
    if action == "stats":
        if "span" in data and (type(data["span"]) is not int or data["span"] <= 0):
            raise InvalidFields({"span": "Use a positive number of seconds for span."})
        if "step" in data and (type(data["step"]) is not int or data["step"] < 0):
            raise InvalidFields({"step": "Use 0 for the latest window or a positive integer to look back."})
    if action == "activity" and data.get("before") is not None and type(data["before"]) is not int:
        raise InvalidFields({"before": "Use the sequence number of the oldest event in the previous page."})
    if action == "memory" and "expected" in data and not isinstance(data["expected"], str):
        raise InvalidFields(
            {"expected": "Pass the previous note as text, including an empty string for a new note."}
        )


def _call(envelope, *, write):
    from . import owner
    from .service import Service

    if (
        not isinstance(envelope, dict)
        or not isinstance(envelope.get("action"), str)
        or not envelope["action"]
    ):
        raise HTTPException(422, 'Supply an action name, for example {"action":"overview"} on /view.')
    action = envelope["action"]
    data = envelope.get("data", {})
    if not isinstance(data, dict):
        raise HTTPException(422, "Supply data as an object, or omit it when there are no parameters.")
    if write and (problem := _update_required(envelope.get("build"))):
        return problem
    try:
        _check_data(action, data)
        store, staff = host.installation()
        app = Service(store)
        if write:
            if action in ("assign_app", "remove_app") and (staff or not envelope.get("build")):
                raise Error(
                    "Open the current Galère tab in the default Hermes profile to manage GitHub Apps."
                )
            if action in ("repair_access", "repair_apply", "repair_publish") and (
                staff or not envelope.get("build")
            ):
                raise Error("Open the current Galère tab in the default Hermes profile to manage repairs.")
            if action in ("check_update", "update_plugin"):
                if staff:
                    raise Error("Open Galère in the default Hermes profile to manage updates.")
                if not envelope.get("build"):
                    raise Error("Supply the current Galère build to manage updates.")
            with diagnostics.operation(store, action, data, trace=envelope.get("trace")) as operation:
                if staff and action in owner.OPERATOR:
                    diagnostics.step("Run checks in the default Hermes profile")
                    result = owner.request(store, action, data)
                else:
                    result = app.operator(action, data)
                if operation:
                    operation.outcome(result)
                if action in ("forum.create", "forum.reply"):
                    diagnostics.step("Notify available Forum participants")
                    try:
                        _deliver(app, result)
                    except (Error, OSError, sqlite3.Error):
                        # A delivery attempt is best effort. Never ask the
                        # operator to send a message which is already saved.
                        if operation:
                            operation.item["state"] = "attention"
                        diagnostics.step("Message saved. Check delivery on the next scheduler pass.")
                if action.startswith("card.") or action in ("say", "resume", "remove", "merge.pause"):
                    diagnostics.step("Reconcile runs and dispatch eligible work")
                    _wake(app)
        else:
            if action == "overview" and not staff:
                from . import reassessment

                reassessment.on_open(store)
            result = app.read(action, data, staff)
            if action == "overview":
                result.update(build=LOADED_BUILD, installed_build=installed_build())
        return {"ok": True, "value": result}
    except InvalidFields as exc:
        reply = {"ok": False, "error": str(exc)[:600], "fields": exc.fields}
        if exc.checks is not None:
            reply["checks"] = exc.checks
        return reply
    except Error as exc:
        return {"ok": False, "error": str(exc)[:600]}
    except KeyError as exc:
        if exc.args and exc.args[0] in (
            "config",
            "revision",
            "project",
            "card",
            "run",
            "settings",
            "role",
            "enabled",
            "job",
            "worker",
            "session",
            "message",
            "id",
            "text",
            "app_id",
            "repository",
        ):
            name = exc.args[0]
            hint = f"Supply {name} in the data object. See docs/API.md."
            return {"ok": False, "error": hint, "fields": {name: hint}}
        return {"ok": False, "error": "A required value is missing. Check the request in docs/API.md."}
    except (ValueError, TypeError, AttributeError, OverflowError):
        return {"ok": False, "error": "Check the field types and required values in docs/API.md."}
    except OSError:
        return {"ok": False, "error": "Check the installation's local files and available storage."}


def _deliver(app, topic):
    # A committed message survives a busy profile or a disabled scheduler.
    with app.store.transaction(read=True) as tx:
        enabled = tx.option("cron", {}).get("enabled")
    if enabled and not host.paused(app.store):
        app.engine().deliver_forum(topic)


def _wake(app):
    """Apply lifecycle changes immediately. Only an enabled owner starts new work."""
    from .workspace import clean

    with app.store.transaction(read=True) as tx:
        enabled = tx.option("cron", {}).get("enabled")
    scheduler = app.engine()
    scheduler.reconcile()
    clean(app.store)
    if enabled and not host.paused(app.store):
        scheduler.dispatch()


@router.post("/view", summary="Read Galère data, including overview, cards, Forum, runs and statistics")
def view(envelope: object = Body(...)):
    return _call(envelope, write=False)


@router.post("/action", summary="Perform an operator action in the current Hermes installation")
def action(envelope: object = Body(...)):
    return _call(envelope, write=True)
