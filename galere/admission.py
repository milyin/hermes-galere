"""Apply one project's intake observations. Scheduling and exception routing live outside this handler."""

from . import cards, intake, intake_requirements, issue_dependencies, roadmap
from .github import Unavailable, labels, pull_links
from .manager import Manager, dependency_fields, needs_authorization
from .store import Error


def _key(card):
    return "intake-requirements-" + card


def _current(tx, manager, scan):
    project = tx.project(manager.project)
    if (
        scan["project"] != manager.project
        or scan["status"] == "stale"
        or project["paused"]
        or project["revision"] != scan["revision"]
        or intake.pause_marker(tx, manager.project) != scan["pause"]
        or not intake.same_settings(manager, project)
    ):
        return None
    tracked = intake._tracked(tx, manager.project)
    return tracked if intake.checkpoint(tracked) == scan["checkpoint"] else None


def _combine(current, prior, declared, publication):
    """Subtract only our previous contribution. A stronger local requirement stays local."""
    previous = prior.get("declared", {})
    old = prior.get("publication")
    if old and (
        not publication or intake_requirements.comment_id(publication) < intake_requirements.comment_id(old)
    ):
        raise Error("The current prerequisite declaration disappeared")
    if not publication or publication == old:
        if any(url not in declared or (merge and not declared[url]) for url, merge in previous.items()):
            raise Error("Check the removal or weakening of a prerequisite")
    base = current.copy()
    for url, merge in previous.items():
        local = prior["base"].get(url)
        if url not in base or (merge and not base[url]):
            raise Error("A local change conflicts with the published prerequisites")
        if base[url] == merge:
            if local is None:
                del base[url]
            else:
                base[url] = local
    desired = base.copy()
    for url, merge in declared.items():
        desired[url] = base.get(url, False) or merge
    state = dict(publication=publication, declared=declared, base={k: base[k] for k in declared if k in base})
    return desired, state


def _external(reader, scan, case, url, merge, previous, automatic):
    """Use observations for unchanged edges. New edges share the same per-pass GET cache."""
    pulls = previous.get("pulls", []) if merge else []
    check = case.get("prerequisites", {}).get(url)
    try:
        if url in case["problems"] and not check:
            problem = case["problems"][url]
            check = dict(status=problem["reason"], problem=problem["status"])
        elif check is None or check["merge"] != merge:
            check = issue_dependencies.observe(reader, url, merge, pulls, scan["heads"].copy())
        if merge and (automatic or (not pulls and check.get("problem") == "inconsistent")):
            selected = intake_requirements.deliveries(reader, url)
            if pulls and set(selected) != set(pulls):
                raise Error("Check the changed delivery set for " + url)
            automatic = True
            if not pulls:
                pulls = selected
                check = issue_dependencies.observe(reader, url, True, pulls, scan["heads"].copy())
    except (Error, KeyError, TypeError) as exc:
        detail = intake._problem(exc)
        check = dict(status=detail["reason"], problem=detail["status"])
    edge = {**check, "merge": merge, "pulls": pulls}
    problem = edge.pop("problem", None)
    return edge, problem, automatic and merge


def _reviewed_parent(reader, scan, parent):
    """Do not start a new stack on a changed or partially observed delivery."""
    case = scan["cases"].get(parent["source"])
    if not case or case["problems"]:
        raise Unavailable("Refresh the prerequisite and all current deliveries")
    if case["action"] in {"conflict", "manual_conversion", "inconsistent"}:
        raise Error("Check the prerequisite before stacking on it")
    pulls = case["pulls"]
    if not pulls:
        return
    with reader.store.transaction(read=True) as tx:
        receipt = cards.latest_publication(tx, parent["id"], parent["generation"])
        published = tx.one(
            """SELECT json_extract(metrics, '$.delivery_heads') AS settings FROM runs
               WHERE card=? AND generation=? AND state='finished' AND purpose!='dialogue'
                 AND json_extract(metrics, '$.published')='delivery' ORDER BY rowid DESC LIMIT 1""",
            parent["id"],
            parent["generation"],
        )
    heads = {url: pull["head"]["sha"] for url, pull in pulls.items()}
    if (
        not published
        or published["settings"] != heads
        or set(receipt.get("reviewed_pulls", heads)) != set(heads)
        or any(p["draft"] or (p["state"] == "closed" and not p["merged"]) for p in pulls.values())
    ):
        raise Error("Check the reviewed prerequisite delivery set and heads")


def _checks(reader, scan, case, desired, external, tracked, prior):
    checks, automatic = {}, []
    problem = None
    for url, merge in desired.items():
        if not url.startswith("https://"):
            continue
        if parent := tracked.get(url.casefold()):
            if (
                not merge
                and not parent["closed"]
                and not parent["hold"]
                and cards.current(parent).get("stackable")
                and parent["phase"] not in cards.STOPS
            ):
                _reviewed_parent(reader, scan, parent)
            continue
        check, status, inferred = _external(
            reader, scan, case, url, merge, external.get(url, {}), url in prior.get("automatic", [])
        )
        if inferred:
            automatic.append(url)
        if status:
            problem = dict(action=status, reason=check["status"])
        checks[url] = check
    return checks, automatic, problem


def _prepare(reader, scan, case, row, prior, tracked, authors, owners):
    issue, source = case["issue"], case["source"]
    if issue["state"] != "open":
        return dict(action="wait")
    incoming = not row or row["closed"]
    if incoming:
        if reader.cfg["label"].casefold() not in labels(issue):
            return dict(action="stale")
        if needs_authorization(reader.cfg, issue):
            return dict(action="check_authorization", reason="Check operator authorization on the issue")
    if row and (row["run"] or row["hold"]):
        return dict(action="wait")
    if not incoming and case["umbrella"] and not cards.tracking(row):
        return dict(action="manual_conversion", reason="Ask the operator to use Track as umbrella")
    objective = case.get("objective", {})
    if objective.get("reason"):
        return dict(action="inconsistent", reason=objective["reason"])
    declared, publication = intake_requirements.read(reader, case, authors, owners)
    sources = {r["id"]: r["source"] for r in tracked.values()}
    current = (
        {sources.get(ref, ref): ref in row["require_closed"] for ref in row["dependencies"]} if row else {}
    )
    desired, state = _combine(current, prior, declared, publication)
    if source in desired:
        raise Error("A dependency would create a cycle")
    external = row["issue_dependencies"] if row else {}
    checks, automatic, problem = _checks(reader, scan, case, desired, external, tracked, prior)
    if not publication and not declared:
        state = {}
    if automatic:
        state["automatic"] = automatic
    weakening = any(url not in desired or (merge and not desired[url]) for url, merge in current.items())
    if weakening and (problem or case["problems"]):
        return problem or dict(action="retry", reason="Recheck the previous wait before removing it")
    fields = dict(dependencies=list(desired), require_closed=[url for url, merge in desired.items() if merge])
    plan = objective.get("plan")
    if (
        row
        and not incoming
        and (
            row["phase"] != "tracking"
            or cards.current(row).get("operation") != "subtasks"
            or plan == row.get("plan")
        )
    ):
        plan = None
    if incoming:
        action = "reopen" if row else "intake"
    elif current != desired:
        action = "dependencies"
    elif checks != external:
        action = "refresh"
    elif plan:
        action = "plan"
    else:
        action = "wait" if row["waiting"] else "unchanged"
    retry = False
    if not incoming and prior.get("retried") and not row["waiting"]:
        state["retried"] = prior["retried"]
    if (
        row
        and row["phase"] == "blocked"
        and cards.current(row).get("worker")
        and not row["links"].get("question")
    ):
        # A later signed list may remove the very dependency named in this Worker reply.
        # Remember the matching block while it waits, never a general permission to retry.
        marker = roadmap.fingerprint(row["generation"], row["node"], row["reason"])
        if marker == state.get("retried"):
            problem = problem or dict(
                action="inconsistent", reason="The Worker repeated an already released blocker"
            )
        elif prior.get("pending") == marker or intake_requirements.worker_block(
            reader.cfg, row["reason"], declared
        ):
            state["pending"] = marker
            if not problem:
                retry = True
    return dict(
        action=action, fields=fields, checks=checks, state=state, plan=plan, retry=retry, problem=problem
    )


def _plans(manager, scan):
    with manager.store.transaction(read=True) as tx:
        tracked = _current(tx, manager, scan)
        if tracked is None:
            return None
        authors = intake_requirements.authors(tx, manager.project)
        prior = {r["id"]: tx.option(_key(r["id"]), {}) for r in tracked.values()}
    reader = Manager(manager.store, manager.project, intake._Reads(manager), manager.cfg)
    owners = {}
    for row in tracked.values():
        for link in pull_links(row["links"]):
            owners.setdefault(link, set()).add(row["source"])
    plans = {}
    for url, case in scan["cases"].items():
        row = tracked.get(url.casefold())
        problems = case["problems"]
        # Failed prerequisite reads must invalidate cached completion even on an otherwise clean scan.
        fatal = [p for key, p in problems.items() if not row or key not in row["issue_dependencies"]]
        if fatal:
            plans[url] = dict(action=fatal[0]["status"], reason=fatal[0]["reason"])
            continue
        try:
            plans[url] = _prepare(
                reader, scan, case, row, prior.get(case["card"], {}), tracked, authors, owners
            )
        except (Error, KeyError, TypeError) as exc:
            problem = intake._problem(exc)
            plans[url] = dict(action=problem["status"], reason=problem["reason"])
    # Use both existing plans and the incoming signed checklists before creating any children.
    objectives = {r["source"]: r for r in tracked.values() if cards.tracking(r)}
    for url, plan in plans.items():
        if plan.get("plan"):
            objectives[url] = dict(id=url, closed=False, hold="", plan=plan["plan"])
    order = cards.planned_order(objectives.values())
    return dict(sorted(plans.items(), key=lambda pair: order.get(pair[0], [(0, 0, "")])))


def _commit(tx, manager, case, plan):
    project, source = manager.project, case["source"]
    action = plan["action"]
    card = case["card"]
    if action in {"intake", "reopen"}:
        prev = tx.card(card, project) if card else None
        card = manager.admit(tx, case["issue"], prev, dict(issue=source, **plan["fields"]))
    elif action == "dependencies":
        fields = dependency_fields(tx, project, plan["fields"], external=True)
        cards.command(tx, project, card, "dependencies", fields)
    if plan["plan"]:
        row = tx.card(card, project)
        if not cards.record_plan(tx, row, plan["plan"], cards.plan(tx, row)):
            raise Error("The proposed checklist would create a cycle")
    # Earlier admissions in the same transaction may already have bound some URLs.
    saved = tx.option(issue_dependencies.key(card), {})
    checks = {url: plan["checks"][url] for url in saved}
    if saved != checks:
        issue_dependencies.save(tx, card, checks)
    if tx.option(_key(card), {}) != plan["state"]:
        tx.set_option(_key(card), plan["state"])
    return card


def reconcile(manager, scan, *, preview=False):
    """Return one decision per source. Preview performs only reads. Never dispatch or call a model."""
    plans = _plans(manager, scan)
    stale = {manager.project: dict(action="stale")}
    if plans is None:
        return stale
    results = {
        url: plan.get("problem") or {k: plan[k] for k in ("action", "reason") if k in plan}
        for url, plan in plans.items()
    }
    if preview:
        for url, plan in plans.items():
            case = scan["cases"][url]
            if (
                plan.get("retry")
                and not set(case["board_waiting"]).difference(case["prerequisites"])
                and all(edge.get("verified") for edge in plan["checks"].values())
                and set(plan["fields"]["dependencies"]) == plan["checks"].keys()
            ):
                results[url] = dict(action="retry_worker")
        return results
    with manager.store.transaction("GitHubManager") as tx:
        if _current(tx, manager, scan) is None:
            return stale
        retries = {}
        for url, plan in plans.items():
            if "fields" not in plan:
                continue
            tx.execute("SAVEPOINT admission")
            try:
                card = _commit(tx, manager, scan["cases"][url], plan)
                if plan["retry"]:
                    retries[card] = url
            except Error as exc:
                tx.execute("ROLLBACK TO admission")
                results[url] = dict(action="inconsistent", reason=str(exc))
            finally:
                tx.execute("RELEASE admission")
        # A newly admitted or reopened parent can invalidate an earlier observation of completion.
        if retries:
            board = cards.board(tx, manager.project)
            for card, url in retries.items():
                if not board[card]["waiting"]:
                    cards.command(tx, manager.project, card, "retry")
                    state = plans[url]["state"].copy()
                    state["retried"] = state.pop("pending")
                    tx.set_option(_key(card), state)
                    results[url] = dict(action="retry_worker")
    return results
