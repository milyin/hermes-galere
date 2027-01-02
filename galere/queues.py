"""One ordered set of approved cards, projected onto their actual destinations.

The card is the durable queue entry. The existing supervisor reservation is
the lease on *all* of its destinations, including after a scheduler restart.
"""

from __future__ import annotations

from collections import defaultdict

from . import cards, forum, permission_notices
from .config import selected_app
from .github import LINK
from .store import Error, encode

NAME = "Merge queue"


def destination(name, branch):
    return "github.com/" + name.casefold() + ":" + branch


def targets(row):
    # Read the approved scope even if a subsequent project edit removed a
    # repository. Preflight must still be able to return that card to decision.
    return {
        url: destination(match[1], record["target"])
        for url, record in (row["acceptance"] or {}).get("pulls", {}).items()
        if (match := LINK.fullmatch(url)) and match[2] == "pull"
    }


def paused(tx, key):
    return tx.option("merge-paused-" + key, False)


def toggle(tx, data):
    key, value = data.get("destination"), data.get("paused")
    if type(value) is not bool or not any(
        destination(repo["name"], repo["branch"]) == key
        for p in tx.all("SELECT config FROM projects WHERE removed IS NULL")
        for repo in p["config"]["resources"]
    ):
        raise Error("Choose a configured merge destination and whether to pause it.")
    tx.set_option("merge-paused-" + key, value)
    tx.event("merge.paused" if value else "merge.resumed", destination=key)
    return True


def _generators_ready(tx, row, destinations):
    """Only a recorded configuration fault on this approved delivery can clear itself."""
    metrics = row["metrics"] or {}
    missing = metrics.get("missing_generators")
    url = metrics.get("url")
    if not missing or url not in destinations or destinations[url] != metrics.get("destination"):
        return False
    if row["acceptance"]["pulls"][url]["head"] != metrics.get("head"):
        return False
    return any(
        destination(repo["name"], repo["branch"]) == destinations[url]
        and set(missing) <= repo.get("merge", {}).get("generators", {}).keys()
        for repo in tx.project(row["project"])["config"]["resources"]
    )


def check_blocked(tx):
    """Recover or report each current queue stop, even without a scheduled Technician pass."""
    # Start with the card_list index, then look up just the run that caused the
    # latest transition. Scanning every finished run would slow each pulse.
    for row in tx.all(
        """SELECT c.*,r.id AS blocked_run,r.metrics,e.seq AS transition FROM cards c
           JOIN events e ON e.seq=(
               SELECT max(seq) FROM events WHERE card=c.id AND kind='pipeline.transition')
           JOIN runs r ON r.id=e.run AND r.card=e.card AND r.generation=c.generation
           WHERE c.phase='blocked' AND c.acceptance IS NOT NULL AND c.deleted IS NULL AND c.hold=''
             AND c.project IN (SELECT id FROM projects WHERE paused=0 AND removed IS NULL)
             AND r.kind='merge' AND r.result='blocked' AND r.handled=1
             AND NOT EXISTS (SELECT 1 FROM runs WHERE card=c.id AND handled=0)"""
    ):
        project, card, run = row["project"], row["id"], row["blocked_run"]
        if cards.current(row).get("operation") != "merge" or row["links"].get("question"):
            continue
        destinations = targets(row)
        if any(paused(tx, d) for d in destinations.values()):
            continue
        if _generators_ready(tx, row, destinations):
            # Normal queue admission and preflight recheck dependencies and approvals.
            cards.command(tx, project, card, "retry")
            continue
        # A previous timeout on the same run is a separate incident. Closing the
        # block discussion must not start another paid turn on the next pulse.
        if not tx.one(
            "SELECT 1 FROM events WHERE card=? AND run=? AND seq>? AND kind='health.escalated'",
            card,
            run,
            row["transition"],
        ):
            forum.incident(
                tx,
                dict(project=project, card=card, id=run),
                f"Merge blocked · {row['name']} · {row['reason']}",
            )


def _entries(tx, *, permission_build=None):
    # Sort within each project by the same inherited priority used by Cards.
    # Among projects sharing a branch, compare admission times, never priorities.
    heads = defaultdict(list)
    audit = tx.option(permission_notices.OPTION, {})
    build = permission_build or audit.get("build")
    for project in tx.all(
        """SELECT id,paused,config FROM projects WHERE removed IS NULL AND id IN (
            SELECT project FROM cards WHERE acceptance IS NOT NULL AND deleted IS NULL
            AND phase IN ('delivery','blocked','stalled','invalid'))"""
    ):
        rows = cards.board(tx, project["id"])
        for row in rows.values():
            if row["closed"] or not row["acceptance"] or cards.current(row).get("operation") != "merge":
                continue
            mapping = targets(row)
            if not mapping:
                continue
            reasons = []
            if project["paused"]:
                reasons.append("Project paused")
            if row["hold"]:
                reasons.append("Card " + row["hold"])
            if row["waiting"]:
                reasons.append(
                    "Waiting for "
                    + ", ".join(
                        rows[c]["name"] if c in rows else c + " · " + row["issue_dependencies"][c]["status"]
                        for c in row["waiting"]
                    )
                )
            if row["stop"]:
                reasons.append(row["reason"] or row["stop"])
            if tx.one("SELECT 1 FROM cleanup WHERE card=?", row["id"]):
                reasons.append("Waiting for scratch directory cleanup")
            for key in dict.fromkeys(mapping.values()):
                if paused(tx, key):
                    reasons.append("Paused · " + key)
            if tx.option("ci-after-" + row["id"], 0) > tx.at:
                reasons.append(row["reason"])
            if row["failures"] and not row["stop"] and row["changed"] + 30 > tx.at:
                reasons.append(row["reason"] + " · Retry after 30 seconds")
            if build and not reasons and not row["run"]:
                reasons.extend(
                    permission_notices.merge_waits(
                        project["id"], project["config"], row["acceptance"], build, audit.get("scopes", {})
                    )
                )
            admitted = tx.one(
                """SELECT at, seq FROM events WHERE card=? AND kind='card.accept'
                   ORDER BY seq DESC LIMIT 1""",
                row["id"],
            )
            row.update(
                targets=mapping,
                reasons=reasons,
                since=admitted["at"] if admitted else row["changed"],
                order=admitted["seq"] if admitted else 0,
            )
            heads[row["project"]].append(row)
    for rows in heads.values():
        rows.sort(
            key=lambda r: (
                not r["run"],
                bool(r["reasons"]),
                -r["effective"],
                r["position"],
                r["order"],
                r["id"],
            ),
            reverse=True,
        )
    while heads:
        project = min(
            heads,
            key=lambda p: (not heads[p][-1]["run"], bool(heads[p][-1]["reasons"]), heads[p][-1]["order"], p),
        )
        yield heads[project].pop()
        if not heads[project]:
            del heads[project]


def next_card(tx, project, *, permission_build=None):
    """Called under BEGIN IMMEDIATE, in the same transaction as reservation."""
    if not tx.one(
        """SELECT 1 FROM cards WHERE project=? AND phase='delivery'
           AND acceptance IS NOT NULL AND deleted IS NULL LIMIT 1""",
        project,
    ):
        return None
    occupied = set()
    for run in tx.all("SELECT context FROM runs WHERE handled=0 AND kind='merge'"):
        occupied.update(run["context"]["destinations"])
    for row in _entries(tx, permission_build=permission_build):
        if row["reasons"] and not row["run"]:
            continue
        keys = set(row["targets"].values())
        if row["project"] == project and not row["run"] and keys.isdisjoint(occupied):
            return row
        occupied.update(keys)
    return None


def reserve(tx, proj, card):
    cfg, snap = proj["config"], card["snapshot"]
    project = {k: cfg[k] for k in ("name", "resources", "apps", "operator", "label")}
    project["mergeability_analysis"] = cfg.get("mergeability_analysis", False)
    config = dict(
        pipeline=snap["active"],
        step=snap["state"],
        definition="merge",
        graph_revision=snap["revision"],
        version=proj["revision"],
        identity={r["name"]: selected_app(cfg, r, "MergeQueue")["slug"] + "[bot]" for r in cfg["resources"]},
    )
    context = dict(
        project=project,
        ignore_failed_ci=tx.option("ignore-ci-" + card["id"], cfg.get("ignore_failed_ci", False)),
        dormant_suites=tx.option("dormant-suites-" + card["id"], []),
        evidence=card["acceptance"],
        links=card["links"],
        destinations=sorted(set(card["targets"].values())),
    )
    run, request = tx.ident(), tx.ident()
    tx.execute(
        """INSERT INTO runs(id,request,project,card,generation,worker,kind,purpose,state,config,context,start)
           VALUES(?,?,?,?,?,?,'merge','merge','reserved',?,?,?)""",
        run,
        request,
        proj["id"],
        card["id"],
        card["generation"],
        NAME,
        encode(config),
        encode(context),
        tx.at,
    )
    tx.event(
        "run.reserved",
        proj["id"],
        card=card["id"],
        run=run,
        worker=NAME,
        request=request,
        purpose="merge",
        destinations=context["destinations"],
    )
    return tx.run(run)


def view(tx):
    groups = {}
    for p in tx.all("SELECT id,config FROM projects WHERE removed IS NULL ORDER BY created,id"):
        for repo in p["config"]["resources"]:
            name, branch = repo["name"], repo["branch"]
            key = destination(name, branch)
            group = groups.setdefault(
                key,
                dict(
                    id=key, name=name, branch=branch, projects=[], paused=paused(tx, key), items=[], recent=[]
                ),
            )
            group["projects"].append(p["id"])
    active = {
        r["id"]: r for r in tx.all("SELECT id,state,metrics FROM runs WHERE handled=0 AND kind='merge'")
    }
    previous = {}
    counts = defaultdict(int)
    for row in _entries(tx):
        run = active.get(row["run"])
        destinations = list(dict.fromkeys(row["targets"].values()))
        after = []
        if row["run"] or not row["reasons"]:
            for key in destinations:
                if key in previous:
                    after.append({"name": previous[key], "destination": key})
                previous[key] = row["name"]
                counts[key] += 1
        for url, key in row["targets"].items():
            if key not in groups:
                continue
            record = row["acceptance"]["pulls"][url]
            groups[key]["items"].append(
                dict(
                    card=row["id"],
                    name=row["name"],
                    title=row["title"],
                    project=row["project"],
                    url=url,
                    head=record["head"],
                    since=row["since"],
                    reasons=row["reasons"],
                    run=run,
                    position=counts[key] if row["run"] or not row["reasons"] else None,
                    after=after,
                    destinations=destinations,
                )
            )
    for event in tx.all(
        """SELECT e.at,e.details,e.card,e.project,e.run,c.name FROM events e JOIN cards c ON c.id=e.card
           WHERE e.kind IN ('merge.landed','merge.returned') AND c.deleted IS NULL
           ORDER BY e.seq DESC LIMIT 100"""
    ):
        group = groups.get(event["details"]["destination"])
        if group and len(group["recent"]) < 3 and event["project"] in group["projects"]:
            group["recent"].append(event)
    return {
        "now": tx.at,
        "queues": sorted(
            groups.values(),
            key=lambda g: (not any(item["run"] for item in g["items"]), not g["items"], g["id"]),
        ),
    }
