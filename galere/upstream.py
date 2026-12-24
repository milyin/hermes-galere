"""Operator-reviewed publication of Hermes repairs through the owner profile."""

import hashlib
import re
import subprocess
from urllib.parse import quote

from . import activation, forum, github, host, logs
from .repairs import _field, _git, _record, _require_current
from .store import Error, encode

REPOSITORY = "NousResearch/hermes-agent"
REMOTE = f"https://github.com/{REPOSITORY}.git"


def _target(tx, project):
    row = tx.project(project)
    if row["paused"]:
        raise Error("This project is paused")
    cfg = row["config"]
    for repo in cfg["repositories"]:
        if repo["name"].casefold() == REPOSITORY.casefold():
            return repo["branch"], cfg["apps"][repo["app"]]
    raise Error(f"Choose a project configured for {REPOSITORY}")


def checkout(store, project, path):
    with store.transaction(read=True) as tx:
        branch, _ = _target(tx, project)
    try:
        _git(path, "init", "-q", "-b", "repair")
        _git(path, "fetch", "--depth=1", "--no-tags", REMOTE, "refs/heads/" + branch)
        _git(path, "reset", "--hard", "FETCH_HEAD")
        return dict(repository=REPOSITORY, branch=branch, baseline=_git(path, "rev-parse", "HEAD"))
    except (OSError, subprocess.SubprocessError, Error) as exc:
        raise Error(
            "Could not fetch the configured public Hermes branch. Check connectivity and retry."
        ) from exc


def _private(text):
    return logs.redact(text) != text or re.search(r"(?:/home/|/Users/|[A-Za-z]:[\\/]Users[\\/])", text)


def _patch(store, record, *, repository=REPOSITORY):
    details = record["details"]
    if record["status"] != "proposed" or details.get("repository") != repository:
        raise Error(
            "Propose a tested hermes-agent candidate first"
            if repository
            else "Choose a proposed Galère repair"
        )
    if details["build"] != activation.LOADED_BUILD:
        raise Error("Prepare a new repair on this build")
    path = store.root / "repairs" / record["id"] / "candidate"
    patch = path.parent / "repair.patch"
    if path.resolve() != path.absolute() or (path / ".git").is_symlink() or patch.is_symlink():
        raise Error("Repair directory changed")
    base, revision = details["baseline"], details["revision"]
    diff = _git(path, "diff", "--no-ext-diff", "--no-textconv", base, revision, raw=True)
    if not diff or not patch.is_file() or diff != patch.read_bytes() or _private(diff.decode()):
        raise Error("Review the patch for changed or private content")
    return path, diff


def review(store, record, data):
    key, project, details = record["id"], record["project"], record["details"]
    if details.get("pull_request"):
        raise Error("Already published at " + details["pull_request"])
    path, diff = _patch(store, record)
    digest = hashlib.sha256(diff).hexdigest()
    _tree(path, details)  # Reject unsupported changes before requesting approval.
    title = _field(data, "title", 160)
    body = "\n\n".join(f"## {k.title()}\n\n{_field(data, k, 2000)}" for k in ("problem", "fix", "tests"))
    body += "\n\nGalère Repair Service"
    if "\n" in title or "\r" in title or "\0" in title + body or _private(title + body):
        raise Error("Provide a single-line title and remove private data")
    with _record(store) as tx:
        branch, app = _target(tx, project)
        if branch != details["branch"]:
            raise Error("The configured branch changed. Prepare a new repair.")
        proposal = dict(
            app=app,
            base=branch,
            baseline=details["baseline"],
            revision=details["revision"],
            head="galere-repair-" + details["revision"],
            patch=digest,
            title=title,
            body=body,
        )
        origin = "upstream-" + key
        old = tx.one("SELECT id FROM forum_topics WHERE origin=? AND closed IS NULL", origin)
        if old:
            if _request(tx, old["id"])["proposal"] == proposal:
                return old["id"]
            raise Error("Close the previous upstream review before changing the proposal")
        text = (
            f"Review the complete repair.patch and every regression case for private data. "
            f"To publish this branch and PR as {app['slug']}[bot] reply exactly @RepairService publish. "
            "Close to decline. This neither installs nor merges the patch.\n\n"
            f"{REPOSITORY} · {proposal['head']} → {branch}\n"
            f"Base {details['baseline']} · local revision {details['revision']}\n"
            f"Patch SHA-256 {digest}\n\n{title}\n\n{body}"
        )
        if forum._clean(text) != text or len(text) > 8000:
            raise Error("Shorten the proposal and remove private data")
        topic = forum.automatic(
            tx,
            origin,
            "Publish a Hermes repair upstream?",
            text,
            forum.OPERATOR,
            author="RepairService",
            project=project,
            repair=key,
        )
        tx.event("repair.upstream_requested", project, topic=topic, repair=key, proposal=proposal)
        return topic


def _request(tx, topic):
    row = tx.one(
        """SELECT details FROM events WHERE actor='RepairService'
                    AND kind='repair.upstream_requested' AND json_extract(details,'$.topic')=?""",
        topic,
    )
    if not row:
        raise Error("Choose an upstream review topic")
    return row["details"]


def _authorize(tx, topic, record, proposal):
    post = tx.one(
        """SELECT p.* FROM forum_topics t JOIN forum_posts p ON p.seq=t.latest
                     WHERE t.id=? AND t.closed IS NULL AND t.repair=?""",
        topic,
        record["id"],
    )
    if not post or post["author"] != forum.OPERATOR or post["body"] != "@RepairService publish":
        raise Error("Await explicit operator authorization in the open upstream review topic")
    if _target(tx, record["project"]) != (proposal["base"], proposal["app"]):
        raise Error("The upstream target or App changed. Request a fresh review.")
    return post["seq"]


def _tree(path, proposal):
    # Read only committed text blobs. Never push the candidate's history,
    # local commit message, Git configuration or untracked test artifacts.
    base, revision = proposal["baseline"], proposal["revision"]
    raw = _git(path, "diff", "--raw", "--no-renames", "--no-abbrev", "-z", base, revision, raw=True)
    fields = raw.decode().split("\0")
    entries = []
    size = 0
    for header, name in zip(fields[:-1:2], fields[1::2], strict=True):
        old, mode, _, blob, status = header[1:].split()
        if {old, mode} - {"000000", "100644", "100755"} or name.startswith(".github/workflows/"):
            raise Error("Only ordinary text files outside workflows can be published")
        entry = dict(path=name, type="blob", mode=old if status == "D" else mode)
        if status == "D":
            entry["sha"] = None
        else:
            size += int(_git(path, "cat-file", "-s", blob))
            if size > 2000000:
                raise Error("Keep the changed files under 2 MB for publication")
            entry["content"] = _git(path, "cat-file", "blob", blob, raw=True).decode()
            if "\0" in entry["content"]:
                raise Error("Publish only UTF-8 text files")
        entries.append(entry)
    return dict(base_tree=_git(path, "rev-parse", base + "^{tree}"), tree=entries)


def _deliver(call, path, proposal, *, repository=REPOSITORY):
    head, base = proposal["head"], proposal["base"]
    revision = proposal["revision"]
    tree = _git(path, "rev-parse", revision + "^{tree}")
    baseline = proposal["baseline"]
    title, body = proposal["title"], proposal["body"]
    owner = repository.split("/")[0]
    pulls = call("GET", f"/pulls?state=all&head={owner}%3A{head}")
    if not isinstance(pulls, list) or len(pulls) > 1:
        raise Error("Check existing upstream pull requests before retrying")
    if pulls:
        number = pulls[0]["number"]
    else:
        if call("GET", "/git/ref/heads/" + quote(base, safe=""))["object"]["sha"] != baseline:
            raise Error("The upstream base moved. Reproduce the fix on a fresh checkout.")
        try:
            commit = call("GET", "/git/ref/heads/" + head)["object"]["sha"]
        except github.GitHubResponseError as exc:
            if exc.status != 404:
                raise
            if call("POST", "/git/trees", _tree(path, proposal))["sha"] != tree:
                raise Error("GitHub did not reproduce the approved tree")
            commit = call("POST", "/git/commits", dict(message=title, tree=tree, parents=[baseline]))["sha"]
            call("POST", "/git/refs", dict(ref="refs/heads/" + head, sha=commit))
        _verify_commit(call, commit, tree, baseline, title)
        if call("GET", "/git/ref/heads/" + head)["object"]["sha"] != commit:
            raise Error("The upstream branch moved. Check the repair before retrying.")
        number = call("POST", "/pulls", dict(head=head, base=base, title=title, body=body))["number"]
    pull = call("GET", f"/pulls/{number}")
    url = f"https://github.com/{repository}/pull/{number}"
    if (
        pull["html_url"] != url
        or pull["head"]["ref"] != head
        or pull["base"]["ref"] != base
        or pull["head"]["repo"]["full_name"] != repository
        or pull["title"] != title
        or pull["body"] != body
        or github.actor(pull) != proposal["app"]["slug"].casefold() + "[bot]"
    ):
        raise Error(
            "The upstream pull request differs from the approved proposal. Inspect it before retrying."
        )
    sha = pull["head"]["sha"]
    if not pulls and sha != commit:
        raise Error("The new pull request head changed. Check the repair before retrying.")
    _verify_commit(call, sha, tree, baseline, title)
    return dict(url=url, head=sha)


def _verify_commit(call, sha, tree, baseline, title):
    commit = call("GET", "/git/commits/" + sha)
    if (
        commit["tree"]["sha"] != tree
        or [p["sha"] for p in commit["parents"]] != [baseline]
        or commit["message"] != title
    ):
        raise Error("The upstream branch differs from the approved repair")


def publish(store, topic, apps):
    with host.lock(store.root / "repairs.lock"):
        _require_current(host.PACKAGE)
        with store.transaction(read=True) as tx:
            request = _request(tx, topic)
            proposal = request["proposal"]
            record = tx.one("SELECT * FROM repairs WHERE id=?", request["repair"])
            details = record["details"]
            if details.get("pull_request"):
                return dict(url=details["pull_request"], head=details["upstream_head"])
            authorization = _authorize(tx, topic, record, proposal)
        path, diff = _patch(store, record)
        if (
            hashlib.sha256(diff).hexdigest() != proposal["patch"]
            or details["revision"] != proposal["revision"]
            or details["baseline"] != proposal["baseline"]
        ):
            raise Error("The reviewed patch changed")
        token, permissions = apps._grant(proposal["app"], [REPOSITORY], fresh=True)
        if any(permissions.get(k) not in {"write", "admin"} for k in ("contents", "pull_requests")):
            raise Error("Hermes publication requires Contents and Pull requests write permission")
        key, project = record["id"], record["project"]

        def call(method, endpoint, payload=None):
            if method == "POST":
                with _record(store) as tx:
                    if _authorize(tx, topic, record, proposal) != authorization:
                        raise Error("Authorization changed. Review the latest reply.")
                    tx.event(
                        "repair.upstream_write",
                        project,
                        repair=key,
                        topic=topic,
                        authorization=authorization,
                        endpoint=endpoint,
                    )
            return github.request(apps.client, method, "/repos/" + REPOSITORY + endpoint, token, payload)

        try:
            result = _deliver(call, path, proposal)
        except (KeyError, TypeError, IndexError) as exc:
            raise Error("Could not verify GitHub's response. Inspect the repair branch and PR.") from exc
        details.update(pull_request=result["url"], upstream_head=result["head"])
        with _record(store) as tx:
            tx.execute("UPDATE repairs SET details=? WHERE id=?", encode(details), key)
            tx.event(
                "repair.published", project, repair=key, topic=topic, authorization=authorization, **result
            )
            forum.resolved(
                tx, "upstream-" + key, "Verified upstream PR " + result["url"] + " at " + result["head"]
            )
        return result
