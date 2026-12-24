"""Operator actions on tested Galère patches. No Staff action grants these rights."""

from __future__ import annotations

import tempfile
from pathlib import Path
from urllib.parse import quote

from . import activation, diagnostics, github, host, upstream
from .app_settings import service_apps
from .repairs import INCLUDE, _git, _installed, _require_current
from .store import Error, encode

REPOSITORY = "milyin/hermes-galere"
REMOTE = f"https://github.com/{REPOSITORY}.git"


def grant(apps, app):
    token, permissions = apps._grant(app, [REPOSITORY], fresh=True)
    if any(permissions.get(k) not in {"write", "admin"} for k in ("issues", "contents", "pull_requests")):
        raise Error(f"Grant Issues, Contents and Pull requests write access on {REPOSITORY}.")
    return token


def access(store, apps, data):
    if type(data.get("enabled")) is not bool:
        raise Error("Choose whether to allow repair publication.")
    app = None
    if data["enabled"]:
        with store.transaction(read=True) as tx:
            number = service_apps(tx).get("RepairService")
        if type(data.get("app_id")) is not int or number != data["app_id"]:
            raise Error("Assign the Repair Service App in Settings → GitHub first.")
        app = apps.discover(number, REPOSITORY)
        grant(apps, app)
    with store.transaction("operator") as tx:
        assigned = service_apps(tx)
        if data.get("expected") != tx.option("repair_app") or (
            app and assigned.get("RepairService") != app["id"]
        ):
            raise Error("Repair settings changed. Refresh and review the App.")
        tx.set_option("service_apps", assigned)
        tx.set_option("repair_app", app)
        tx.event("repair.access", app=app)
    return app


def operator(store, apps, action, data):
    if action == "repair_access":
        return access(store, apps, data)
    with host.lock(store.root / "repairs.lock"):
        _require_current(host.PACKAGE)
        with store.transaction(read=True) as tx:
            record = tx.one("SELECT * FROM repairs WHERE id=?", data["id"])
            app = tx.option("repair_app")
        if not record or not data.get("revision") or record["details"].get("revision") != data["revision"]:
            raise Error("Review the current repair revision before continuing.")
        details = record["details"]
        path, patch = upstream._patch(store, record, repository=None)
        changes = upstream._tree(path, details)["tree"]
        if any(Path(change["path"]).parts[0] not in INCLUDE for change in changes):
            raise Error("Only Galère plugin files can be changed.")
        if action == "repair_apply":
            return apply_local(store, record, patch)
        if action != "repair_publish" or not app or app != data.get("app"):
            raise Error("Enable publication and confirm the current Repair Service App.")
        if details.get("pull_request"):
            return details["pull_request"]
        try:
            return publish(store, apps, app, record, patch)
        except (KeyError, TypeError, IndexError) as exc:
            raise Error(
                "Could not verify the GitHub response. Inspect the issue and branch before retrying."
            ) from exc


def _save(tx, record, event, **values):
    record["details"].update(values)
    tx.execute("UPDATE repairs SET details=? WHERE id=?", encode(record["details"]), record["id"])
    tx.event("repair." + event, record["project"], repair=record["id"], **values)


def _idle(tx):
    if tx.option("cron", {}).get("enabled") or tx.one("SELECT 1 FROM runs WHERE handled=0"):
        raise Error("Let outstanding runs finish and stop Galère before applying the patch.")


def apply_local(store, record, patch):
    if record["details"].get("applied_build"):
        raise Error("This repair has already been applied.")
    diagnostics.step("Check the patch on a copy of the installed plugin")
    try:
        with host.lock(store.root / "update.lock", wait=False), tempfile.TemporaryDirectory() as folder:
            with store.transaction(read=True) as tx:
                _idle(tx)
            staged = Path(folder)
            _installed(staged)
            _git(staged, "apply", "--index", patch=patch)
            if _git(staged, "diff", "--cached", "--no-ext-diff", "--no-textconv", raw=True) != patch:
                raise Error("The installed files differ from the tested baseline.")
            build = activation.file_build(staged)[1]
            if not activation._verify_files(build, staged):
                raise Error("Rebuild the candidate with npm run build --prefix ui and propose it again.")
            diagnostics.step("Apply and verify the installed files")
            with store.transaction("operator") as tx:
                _idle(tx)
                _require_current(host.PACKAGE)
                _git(host.PACKAGE, "apply", "--check", patch=patch)
                _git(host.PACKAGE, "apply", patch=patch)
                if not activation._verify_files(build, host.PACKAGE):
                    _git(host.PACKAGE, "apply", "--reverse", patch=patch)
                    raise Error("The installed build did not verify. Reversed the patch.")
                _save(tx, record, "installed", applied_build=build)
            return build
    except BlockingIOError:
        raise Error("Wait for the current plugin update to finish.") from None


def _issue_number(call, actor, title, body, marker):
    # A previous POST can have succeeded even if its response was lost.
    page = 1
    while True:
        rows = call("GET", f"/issues?state=all&creator={quote(actor)}&per_page=100&page={page}")
        if not isinstance(rows, list):
            raise Error("Could not check earlier repair issues.")
        match = next((r for r in rows if "pull_request" not in r and marker in (r.get("body") or "")), None)
        if match:
            return match["number"]
        if len(rows) < 100:
            return call("POST", "/issues", dict(title=title, body=body))["number"]
        page += 1


def _issue(call, actor, title, body, marker, saved):
    number = int(saved.rsplit("/", 1)[1]) if saved else _issue_number(call, actor, title, body, marker)
    issue = call("GET", f"/issues/{number}")
    url = f"https://github.com/{REPOSITORY}/issues/{number}"
    if (
        issue["html_url"] != url
        or issue["title"] != title
        or issue["body"] != body
        or github.actor(issue) != actor.casefold()
        or "pull_request" in issue
    ):
        raise Error("The repair issue differs from the proposal. Inspect it before retrying.")
    return url


def publish(store, apps, app, record, patch):
    diagnostics.step("Verify the Repair Service grant and prepare a clean upstream tree")
    token = grant(apps, app)
    details = record["details"]
    title = record["title"]
    marker = "<!-- galere-repair-" + details["revision"] + " -->"
    body = "\n\n".join(
        f"## {key.title()}\n\n{details[key]}" for key in ("diagnosis", "test", "before", "after")
    )
    body += "\n\n" + marker + "\n\nGalère Repair Service"
    if "\n" in title or "\r" in title or "\0" in title + body or upstream._private(title + body):
        raise Error("Use a single-line title and remove private information from repair evidence.")

    def call(method, endpoint, payload=None):
        if method == "POST":
            _require_current(host.PACKAGE)
            with store.transaction("operator") as tx:
                if app != tx.option("repair_app"):
                    raise Error("Repair publication access changed. Review the current settings.")
                tx.event("repair.github_write", record["project"], repair=record["id"], endpoint=endpoint)
        return github.request(apps.client, method, "/repos/" + REPOSITORY + endpoint, token, payload)

    # The notebook baseline is a local snapshot, not an upstream Git commit.
    # Replay only the reviewed text on the public base, never push local history.
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)
        _git(path, "init", "-q", "-b", "repair")
        _git(
            path,
            "fetch",
            "--depth=1",
            "--no-tags",
            REMOTE,
            details.get("publication_base", "refs/heads/main"),
        )
        base = _git(path, "rev-parse", "FETCH_HEAD")
        _git(path, "reset", "--hard", base)
        _git(path, "apply", "--index", patch=patch)
        if _git(path, "diff", "--cached", "--no-ext-diff", "--no-textconv", raw=True) != patch:
            raise Error("The upstream files differ from the tested baseline. Prepare a fresh repair.")
        proposal = dict(
            app=app,
            base="main",
            baseline=base,
            revision=_git(path, "write-tree"),
            head="galere-repair-" + details["revision"],
            title=title,
        )
        upstream._tree(path, proposal)
        if "publication_base" not in details:
            with store.transaction("operator") as tx:
                _save(tx, record, "publication_started", publication_base=base, publication_bot=app["slug"])
        elif details["publication_bot"] != app["slug"]:
            raise Error("Use the original Repair Service App to retry publication.")
        diagnostics.step("Find or create the repair issue and verify its author and contents")
        issue = _issue(call, app["slug"] + "[bot]", title, body, marker, details.get("issue"))
        with store.transaction("operator") as tx:
            _save(tx, record, "issue_verified", issue=issue)
        diagnostics.step("Publish the reviewed patch and verify the pull request head")
        proposal["body"] = f"Related to {issue}\n\nGalère Repair Service"
        result = upstream._deliver(call, path, proposal, repository=REPOSITORY)
        with store.transaction("operator") as tx:
            _save(tx, record, "published", pull_request=result["url"], upstream_head=result["head"])
        return result["url"]
