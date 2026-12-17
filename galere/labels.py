"""An interactive PM can ask the owner to add a configured label without receiving a credential."""

from __future__ import annotations

from . import host
from .config import selected_app
from .github import Apps, GitHub, canonical, reference
from .store import Error


def fields(cfg, data):
    url = canonical(cfg, data.get("issue"), "issues")
    label = data.get("label")
    if label not in [cfg["label"], *cfg["routes"]]:
        raise Error("Choose this project's intake label or a configured routing label")
    return url, label


def request(service, project, data):
    store = service.store
    key = store.ident()
    option = "label-" + key
    with store.transaction("ProjectManager") as tx:
        url, label = fields(tx.project(project)["config"], data)
        tx.set_option(option, {"project": project, "issue": url, "label": label, "at": tx.at})
    try:
        if service.github:
            apply(store, key, service.github)
        else:
            host.hermes(store, host.PULSE, "--label", key, timeout=90)
        with store.transaction(read=True) as tx:
            reply = tx.option(option)
            if not reply.get("confirmed"):
                raise Error(
                    reply.get("error", "Could not verify the label. Inspect the issue before retrying.")
                )
        return {"issue": url, "label": label}
    finally:
        with store.transaction("ProjectManager") as tx:
            tx.execute("DELETE FROM options WHERE name=?", option)


def apply(store, key, github=None):
    option = "label-" + key
    with store.transaction("ProjectManager") as tx:
        data = tx.option(option)
        if not data or data.get("claimed") or tx.at - data["at"] > 90:
            raise Error("This label request is unavailable or expired")
        project = data["project"]
        cfg = tx.project(project)["config"]
        url, label = fields(cfg, data)
        data["claimed"] = True
        tx.set_option(option, data)
    try:
        if github is None:
            repo = reference(cfg, url)[0]
            app = selected_app(cfg, repo, "ProjectManager")
            token = Apps().token(app, [repo["name"]])
            github = GitHub(cfg, {repo["name"]: token})
        github.label(url, label)
        data["confirmed"] = True
    except Error as exc:
        data["error"] = str(exc)[:500]
    with store.transaction("ProjectManager") as tx:
        if tx.option(option):
            tx.set_option(option, data)
        tx.event("project.label", project, confirmed=data.get("confirmed", False))
