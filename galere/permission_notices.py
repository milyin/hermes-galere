"""Check effective App permissions for projects already running across an update."""

import time

from . import diagnostics
from .github import assignments, permission_gaps
from .projects import captured
from .store import Error

OPTION = "github-permission-audit"
KIND = "GitHub permissions"
RETRY_SECONDS = 300
CHECK_SECONDS = 8


def _targets(tx):
    targets = {}
    for row in tx.all("SELECT id,config FROM projects WHERE removed IS NULL AND paused=0 ORDER BY id"):
        project, cfg = row["id"], row["config"]
        snapshots = captured(tx, project)
        for repo in cfg["resources"]:
            name = repo["name"]
            for app, roles in assignments(cfg, repo, captured=snapshots):
                key = f"github-permissions-{project}:{app['id']}:{app['installation']}:{name}"
                targets[key] = (project, name, app, roles)
    return targets


def _scope(build, target):
    _, _, app, roles = target
    return [build, app["slug"], sorted(permission_gaps(roles, {}))]


def check(store, apps, build):
    with store.transaction(read=True) as tx:
        targets = _targets(tx)
        previous = tx.option(OPTION, {})
        now = tx.at

    # Check new scopes before retrying previously observed gaps. Share the
    # repository grant across projects even when their assigned roles differ.
    due = []
    for key, target in targets.items():
        record = previous.get(key, {})
        if record.get("scope") != _scope(build, target):
            due.append((0, key))
        elif record["retry"] is not None and record["retry"] <= now:
            due.append((record["retry"], key))

    results = {}
    grants = {}
    deadline = time.monotonic() + CHECK_SECONDS
    for _, key in sorted(due):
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
        results[key] = None if permissions is None else permission_gaps(roles, permissions)

    if not results and previous.keys() == targets.keys():
        return
    with store.transaction() as tx:
        current = _targets(tx)
        state = {key: value for key, value in previous.items() if key in current}
        for key in previous.keys() - current.keys():
            tx.clear(key)
        for key, missing in results.items():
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
            state[key] = dict(scope=scope, retry=tx.at + RETRY_SECONDS if missing != [] else None)
        if state != previous:
            tx.set_option(OPTION, state)
