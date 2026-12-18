"""All routes run under Hermes' authenticated, profile-aware plugin mount."""

import json

from fastapi import APIRouter, Body, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from . import VERSION, host
from .config import InvalidFields
from .keys import MAX_PEM, import_key
from .store import Error

router = APIRouter()


@router.post("/github-key")
async def github_key(request: Request):
    """Keep the secret out of project actions, validation echoes, events and owner requests."""
    try:
        if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            raise Error("Choose a GitHub App .pem file.")
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > MAX_PEM * 2:
                raise Error("Choose a GitHub App .pem file up to 64 KiB.")
            raw.extend(chunk)
        data = json.loads(raw)
        if not isinstance(data, dict) or set(data) != {"app_id", "pem", "replace"}:
            raise Error("Supply an App ID and the contents of a .pem file.")
        saved = await run_in_threadpool(
            import_key, data["app_id"], data["pem"].encode("ascii"), replace=data["replace"]
        )
        return {"ok": True, "saved": saved}
    except Error as exc:
        return {"ok": False, "error": str(exc)}
    except Exception:
        return {"ok": False, "error": "Could not import the key. Check the file and default profile."}


@router.get("/status")
def status():
    try:
        store, staff = host.installation()
        with store.transaction(read=True) as tx:
            return dict(
                version=VERSION,
                staff=staff,
                cron=tx.option("cron", {}),
                projects=tx.all("SELECT id,paused FROM projects WHERE removed IS NULL"),
            )
    except Error as exc:
        raise HTTPException(400, str(exc)) from exc


def _check_data(action, data):
    # Reject misshapen fields before a lookup, GitHub call or state change. In
    # particular, a nonempty string such as "false" must never authorize delivery.
    for name in ("project", "card", "run", "id", "message", "session", "worker", "revision", "job", "role"):
        if name in data and not isinstance(data[name], str):
            if name == "card" and data[name] is None and action in ("activity", "card.create"):
                continue
            raise InvalidFields({name: f"Supply {name} as text. Use full IDs from overview or detail."})
    for name in ("delivery", "enabled", "check_label"):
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
    try:
        _check_data(action, data)
        store, staff = host.installation()
        app = Service(store)
        if write:
            if staff and action in owner.OPERATOR:
                result = owner.request(store, action, data)
            else:
                result = app.operator(action, data)
            if action.startswith("card.") or action in ("say", "resume", "remove"):
                _wake(app)
        else:
            result = app.read(action, data, staff)
        return {"ok": True, "value": result}
    except InvalidFields as exc:
        return {"ok": False, "error": str(exc)[:600], "fields": exc.fields}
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


@router.post("/view", summary="Read Galère data, including overview, cards, activity and statistics")
def view(envelope: object = Body(...)):
    return _call(envelope, write=False)


@router.post("/action", summary="Perform an operator action in the current Hermes installation")
def action(envelope: object = Body(...)):
    return _call(envelope, write=True)
