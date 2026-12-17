"""All routes run under Hermes' authenticated, profile-aware plugin mount."""

from fastapi import APIRouter, HTTPException

from . import VERSION, host
from .store import Error

router = APIRouter()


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


def _call(envelope, *, write):
    from . import owner
    from .service import Service

    action = envelope.get("action")
    data = envelope.get("data") or {}
    if not isinstance(action, str) or not isinstance(data, dict):
        raise HTTPException(422, "Supply an action and its parameters")
    try:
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
    except Error as exc:
        return {"ok": False, "error": str(exc)[:600]}
    except (ValueError, KeyError, TypeError, AttributeError):
        return {"ok": False, "error": "Check the supplied fields and refresh the view."}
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


@router.post("/view")
def view(envelope: dict):
    return _call(envelope, write=False)


@router.post("/action")
def action(envelope: dict):
    return _call(envelope, write=True)
