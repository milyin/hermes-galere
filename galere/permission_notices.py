"""Check effective App permissions for projects already running across an update."""

import time

from . import diagnostics
from .config import selected_app
from .github import LINK, assignments, ci_permission_gaps, permission_gaps
from .store import Error

OPTION = "github-permission-audit"
KIND = "GitHub permissions"
RETRY_SECONDS = 300
CHECK_SECONDS = 8


def _key(project, name, app):
    return f"github-permissions-{project}:{app['id']}:{app['installation']}:{name}"


def _repositories(acceptance):
    return {match[1].casefold() for url in acceptance.get("pulls", {}) if (match := LINK.fullmatch(url))}


def _targets(tx):
    from .projects import captured

    targets = {}
    for row in tx.all("SELECT id,config FROM projects WHERE removed IS NULL AND paused=0 ORDER BY id"):
        project, cfg = row["id"], row["config"]
        snapshots = captured(tx, project)
        for repo in cfg["resources"]:
            name = repo["name"]
            for app, roles in assignments(cfg, repo, captured=snapshots):
                targets[_key(project, name, app)] = (project, name, app, roles)
    return targets


def _scope(build, target):
    _, _, app, roles = target
    return [build, app["slug"], sorted(permission_gaps(roles, {}))]


def merge_waits(project, config, acceptance, build, scopes):
    repositories = _repositories(acceptance)
    for repo in config["resources"]:
        name = repo["name"]
        if name.casefold() not in repositories:
            continue
        app = selected_app(config, repo, "MergeQueue")
        record = scopes.get(_key(project, name, app), {})
        if record.get("scope", [])[:2] != [build, app["slug"]] or record.get("ci_ready") is None:
            yield f"Waiting to verify CI permissions for {app['slug']} on {name}"
        elif record["ci_ready"] is False:
            yield f"{app['slug']} needs CI permissions on {name} · GitHub access → Verify access"


def check(store, apps, build):
    with store.transaction(read=True) as tx:
        targets = _targets(tx)
        saved = tx.option(OPTION, {})
        previous = saved.get("scopes", saved)
        now = tx.at
        queued = {
            (row["project"], repo)
            for row in tx.all(
                """SELECT project,acceptance FROM cards WHERE phase='delivery'
                   AND acceptance IS NOT NULL AND deleted IS NULL AND hold=''"""
            )
            for repo in _repositories(row["acceptance"])
        }

    # Give queued deliveries first use of the network budget. Within each
    # group, check new scopes before retrying previous attempts.
    due = []
    for key, target in targets.items():
        project, name, _, roles = target
        priority = not ("MergeQueue" in roles and (project, name.casefold()) in queued)
        record = previous.get(key, {})
        if record.get("scope") != _scope(build, target):
            due.append((priority, 0, key))
        elif record["retry"] is not None and record["retry"] <= now:
            due.append((priority, record["retry"], key))

    results = {}
    grants = {}
    deadline = time.monotonic() + CHECK_SECONDS
    for _, _, key in sorted(due):
        _, name, app, roles = targets[key]
        identity = (name.casefold(), app["id"], app["installation"], app["slug"])
        if identity not in grants:
            if time.monotonic() >= deadline:
                break
            diagnostics.step(f"Check {app['slug']} permissions on {name}")
            try:
                grants[identity] = apps.repository_permissions(app, name, deadline=deadline)
            except Error:
                # Missing or temporarily unavailable repository access is no
                # evidence of a particular permission gap.
                grants[identity] = None
        permissions = grants[identity]
        results[key] = (
            (None, None)
            if permissions is None
            else (permission_gaps(roles, permissions), not ci_permission_gaps(permissions))
        )

    if not results and previous.keys() == targets.keys():
        return
    with store.transaction() as tx:
        current = _targets(tx)
        state = {key: value for key, value in previous.items() if key in current}
        for key in previous.keys() - current.keys():
            tx.clear(key)
        for key, (missing, ci_ready) in results.items():
            if key not in current or current[key] != targets[key]:
                continue
            project, name, app, _ = current[key]
            scope = _scope(build, current[key])
            old_scope = state.get(key, {}).get("scope", scope)
            if missing is None:
                if old_scope[1:] != scope[1:]:
                    tx.clear(key)
            elif missing:
                tx.notice(key, KIND, f"{app['slug']} needs {', '.join(missing)} on {name}.", project=project)
            else:
                tx.clear(key)
            state[key] = dict(
                scope=scope, retry=tx.at + RETRY_SECONDS if missing != [] else None, ci_ready=ci_ready
            )
        updated = dict(build=build, scopes=state)
        if updated != saved:
            tx.set_option(OPTION, updated)
