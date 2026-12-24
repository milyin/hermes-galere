"""Public GitHub App choices for shared services and project profiles."""

from . import host, keys
from .store import Error

SERVICES = ("RepairService", "Technician")


def service_apps(tx):
    # Before assignments were separate, enabled publication was the only binding.
    assigned = tx.option("service_apps")
    if assigned is not None:
        return assigned
    verified = tx.option("repair_app")
    return {"RepairService": verified["id"]} if verified else {}


def catalog(tx, ids):
    """Show local IDs even when GitHub is offline. Only live assignments block removal."""
    apps = {number: dict(id=number, used_by=[]) for number in ids}
    for role, number in service_apps(tx).items():
        if number in apps:
            apps[number]["used_by"].append("Repair Service" if role == "RepairService" else role)
    verified = tx.option("repair_app")
    if verified and verified["id"] in apps:
        apps[verified["id"]]["slug"] = verified["slug"]
    for row in tx.all("SELECT config FROM projects WHERE removed IS NULL ORDER BY created,id"):
        cfg = row["config"]
        used = {w.get("app") for w in cfg["workers"].values()}
        for repo in cfg["repositories"]:
            used.add(repo["app"])
            used.update(repo["identities"].values())
        if cfg.get("backup"):
            used.add(cfg["backup"]["app"])
        for alias, app in cfg["apps"].items():
            if item := apps.get(app["id"]):
                item["slug"] = app["slug"]
                if alias in used and cfg["name"] not in item["used_by"]:
                    item["used_by"].append(cfg["name"])
    return list(apps.values())


def remove(store, number):
    if type(number) is not int:
        raise Error("Choose a saved GitHub App.")
    with host.lock(store.root / "github-keys.lock"), store.transaction("operator") as tx:
        item = catalog(tx, [number])[0]
        if item["used_by"]:
            raise Error("Reassign this App first in " + ", ".join(item["used_by"]) + ".")
        keys.remove_key(number)
        tx.event("github.removed", app_id=number)


def assign(service, data):
    role, number = data["role"], data["app_id"]

    def require_saved():
        if number is not None and (
            type(number) is not int or number not in keys.app_ids(service.apps.credentials())
        ):
            raise Error("Choose a saved GitHub App.")

    if role in SERVICES:
        with host.lock(service.store.root / "github-keys.lock"), service.store.transaction("operator") as tx:
            require_saved()
            current = service_apps(tx)
            if current.get(role) != data["expected"]:
                raise Error("Profile assignment changed. Refresh and review the App.")
            if number == current.get(role):
                return
            if number is None:
                current.pop(role, None)
            else:
                current[role] = number
            tx.set_option("service_apps", current)
            if role == "RepairService":
                tx.set_option("repair_app", None)
            tx.event("github.assigned", role=role, app_id=number)
        return

    # Keep one source of truth for manager grants, including multi-owner projects.
    project = data["project"]
    with service.store.transaction(read=True) as tx:
        saved = tx.project(project)
        if saved["revision"] != data["revision"]:
            raise Error("Project settings changed. Refresh and review the App.")
        cfg = saved["config"]
    repo = next((r for r in cfg["repositories"] if r["name"] == data["repository"]), None)
    if not repo or role not in cfg["staff"]:
        raise Error("Choose a project manager and repository.")
    if number is None:
        repo["identities"].pop(role, None)
    else:
        require_saved()
        app = service.apps.discover(number, repo["name"])
        alias = next((name for name, existing in cfg["apps"].items() if existing == app), None)
        if not alias:
            alias = f"app-{number}"
            suffix = 2
            while alias in cfg["apps"]:
                alias = f"app-{number}-{suffix}"
                suffix += 1
            cfg["apps"][alias] = app
        repo["identities"][role] = alias
    return service.configure(project, dict(config=cfg, revision=data["revision"]))
