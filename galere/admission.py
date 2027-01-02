"""Apply one project's intake observations. Scheduling and exception routing live outside this handler."""

from graphlib import CycleError, TopologicalSorter

from . import cards, intake, intake_requirements, issue_dependencies, roadmap
from .github import Unavailable, labels, pull_links, reference
from .manager import Manager, dependency_fields, needs_authorization
from .store import Error

_DEFER = {"retry", "unavailable", "inconsistent", "manual_conversion"}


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
    snapshot = intake._snapshot(tx, manager.project)
    return snapshot if intake.checkpoint(*snapshot) == scan["checkpoint"] else None


def _combine(current, prior, declared, publication, operator):
    """Subtract only our previous contribution. A stronger local requirement stays local."""
    previous = prior.get("declared", {})
    for url, merge in prior.get("operator", {}).items():
        if url not in operator or (merge and not operator[url]):
            raise Error("Check the change to the operator prerequisite for " + url)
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
    if operator:
        state["operator"] = operator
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
        # Compare the selection even when an earlier PR is still awaiting merge.
        if merge and (
            check.get("verified")
            or check.get("obstacle")
            or (not pulls and check.get("problem") == "inconsistent")
        ):
            selected = intake_requirements.deliveries(reader, url, pulls, automatic=automatic)
            automatic = automatic or not pulls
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
    if case and case.get("operator_stop"):
        raise Error("Resolve the prerequisite work stop at " + case["operator_stop"])
    if case and case["action"] in {"conflict", "manual_conversion", "inconsistent"}:
        raise Error("Check the prerequisite before stacking on it")
    if not case or case["problems"]:
        raise Unavailable("Refresh the prerequisite and all current deliveries")
    if case["issue"]["state"] != "open":
        raise Error("Resolve the closed prerequisite issue before stacking on its delivery")
    if parent.get("ci_block_run"):
        if parent["waiting"]:
            raise Error("Check the merge's other prerequisites before stacking on its delivery")
        reader.verify_ci_blocked_stack(parent, observed=case)
        return
    pulls = case["pulls"]
    with reader.store.transaction(read=True) as tx:
        receipt = cards.latest_publication(tx, parent["id"], parent["generation"])
        published = tx.one(
            """SELECT metrics, config FROM runs
               WHERE card=? AND generation=? AND state='finished' AND purpose!='dialogue'
                 AND json_extract(metrics, '$.published')='delivery' ORDER BY rowid DESC LIMIT 1""",
            parent["id"],
            parent["generation"],
        )
    evidence = receipt.get("review_evidence", {})
    heads = {url: pull["head"]["sha"] for url, pull in pulls.items()}
    if (
        not heads
        or (published and published["metrics"].get("delivery_heads") != heads)
        or {url: record["head"] for url, record in evidence.items()} != heads
        or any(p["draft"] or (p["state"] == "closed" and not p["merged"]) for p in pulls.values())
    ):
        raise Error("Check the reviewed prerequisite delivery set and heads")
    reviewers = reader._authors(parent, "Reviewer")
    excluded = reader._excluded_publications(parent["id"], parent["generation"])
    for url, pull in pulls.items():
        repo = reference(reader.cfg, url, "pull")[0]["name"]
        if published:
            reader._find_signed([published["config"]], "Developer", repo, [pull, *pull["comments_log"]])
            delivery = published["metrics"]
        else:
            delivery = reader._prior_delivery(parent, url, pull, parent["links"], excluded)
            if not delivery:
                raise Error("Check the retained Developer publication")
        accepted = (parent["acceptance"] or {}).get("pulls", {}).get(url, {})
        stack = accepted.get("stack_base") if accepted else delivery.get("stack_bases", {}).get(url)
        if pull["base"]["ref"] not in (pull["target"], stack):
            raise Error("Check the prerequisite delivery base")
        notes = pull["comments_log"] + pull["reviews"]
        reader._verify_signed_review(reviewers, url, pull, notes, evidence[url])


def _checks(reader, scan, case, desired, external, tracked, prior):
    checks, automatic = {}, []
    unresolved, reopening, changed_targets = [], [], []
    problem = None
    for url, merge in desired.items():
        if not url.startswith("https://"):
            continue
        if parent := tracked.get(url.casefold()):
            if parent["closed"]:
                # An absent listing cannot prove closure after a label change or
                # interrupted discovery. Share a single direct read per parent.
                source = parent["source"]
                issue = None if source in scan["cases"] else reader.gh.issue_record(source)
                if issue is None or issue["state"] == "open":
                    reopening.append(parent["id"])
                elif check := issue_dependencies.closure_problem(issue):
                    unresolved.append(parent["id"])
                    problem = dict(action=check["problem"], reason=check["status"])
                elif merge and not issue_dependencies.current_targets(reader.cfg, parent):
                    # Install the edge, but restoring a branch name cannot
                    # substitute for a fresh check of the actual landing.
                    changed_targets.append(parent["id"])
                    problem = dict(
                        action="inconsistent", reason="Check the closed prerequisite's delivery targets"
                    )
                else:
                    accepted = (parent["acceptance"] or {}).get("pulls", {})
                    try:
                        if merge:
                            intake_requirements.deliveries(reader, source, accepted, automatic=False)
                            check = issue_dependencies.observe_merges(reader, source, accepted, scan["heads"])
                            if not check.get("verified"):
                                unresolved.append(parent["id"])
                                problem = dict(
                                    action=check.get("problem", "inconsistent"), reason=check["status"]
                                )
                        else:
                            issue_dependencies.require_completed_discussions(
                                reader, source, accepted, include_listed=True
                            )
                    except (Error, KeyError, TypeError) as exc:
                        detail = intake._problem(exc)
                        unresolved.append(parent["id"])
                        problem = dict(action=detail["status"], reason=detail["reason"])
            elif not merge and cards.stackable(parent):
                try:
                    # A hold can end before the next scan. Keep checking the
                    # review so unpark cannot release a stale delivery.
                    _reviewed_parent(reader, scan, parent)
                except Error as exc:
                    detail = intake._problem(exc)
                    unresolved.append(parent["id"])
                    problem = dict(action=detail["status"], reason=detail["reason"])
            continue
        check, status, inferred = _external(
            reader, scan, case, url, merge, external.get(url, {}), url in prior.get("automatic", [])
        )
        if inferred:
            automatic.append(url)
        if status:
            problem = dict(action=status, reason=check["status"])
        checks[url] = check
    if unresolved:
        problem["pending"] = unresolved + [url for url, edge in checks.items() if not edge.get("verified")]
    return checks, automatic, problem, reopening, changed_targets


def _ready(cfg, row, desired, tracked, checks):
    """Evaluate the proposed edges before the board reflects this scan."""
    for url, merge in desired.items():
        if parent := tracked.get(url.casefold()):
            if cards.waits_for(row, parent, cfg, merge):
                return False
        elif url in checks:
            if not checks[url].get("verified"):
                return False
        elif url in row["waiting"]:  # A manual card without a GitHub source.
            return False
    return True


def _prepare(reader, scan, case, row, prior, tracked, authors, owners):
    issue, source = case["issue"], case["source"]
    incoming = not row or row["closed"]
    closed = issue["state"] == "closed"
    if closed and incoming:
        return dict(action="wait")
    if closed and row["phase"] != "verify":
        return dict(action="inconsistent", reason="Check the closed issue before continuing active work")
    if incoming:
        if reader.cfg["label"].casefold() not in labels(issue):
            return dict(action="stale")
        if needs_authorization(reader.cfg, issue):
            return dict(action="check_authorization", reason="Check operator authorization on the issue")
    if row and row["hold"]:
        return dict(action="wait")
    if stop := case.get("operator_stop"):
        return dict(action="inconsistent", reason="Resolve the operator work stop at " + stop, pending=[])
    if not incoming and case["umbrella"] and not cards.tracking(row):
        return dict(action="manual_conversion", reason="Ask the operator to use Track as umbrella")
    objective = case.get("objective", {})
    if objective.get("reason"):
        return dict(action="inconsistent", reason=objective["reason"])
    sources = {r["id"]: r["source"] for r in tracked.values()}
    current = (
        {sources.get(ref, ref): ref in row["require_closed"] for ref in row["dependencies"]} if row else {}
    )
    if closed:
        # A lost close acknowledgement leaves verification with the Manager. Recheck
        # only installed prerequisites and clear the transient wait on a complete read.
        desired, state = current, prior.copy()
        state.pop("pending_check", None)
    else:
        declared, receipt, operator = intake_requirements.read(
            reader, case, authors, owners, prior.get("receipt")
        )
        publication = receipt and receipt["source"]
        desired, state = _combine(current, prior, declared, publication, operator)
        if receipt:
            state["receipt"] = receipt
    if source in desired:
        raise Error("A dependency would create a cycle")
    external = row["issue_dependencies"] if row else {}
    checks, automatic, problem, reopening, changed_targets = _checks(
        reader, scan, case, desired, external, tracked, prior
    )
    if problem and "pending" in problem:
        return problem
    if row and row["run"]:
        # Do not change the active turn's inputs. A changed or uncertain
        # prerequisite needs a fresh scan before the following turn starts.
        if problem or reopening or current != desired or checks != external:
            return problem or dict(action="wait", pending=list(desired))
        return dict(action="wait")
    if closed:
        if problem or case["problems"]:
            return problem or dict(action="retry", reason="Recheck the outstanding prerequisites")
        return dict(
            action="refresh" if state != prior or checks != external else "wait",
            fields=dict(dependencies=list(current)),
            reopening=reopening,
            checks=checks,
            state=state,
            plan=None,
            retry=False,
        )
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
    elif checks != external or prior.get("pending_check"):
        action = "refresh"
    elif plan:
        action = "plan"
    else:
        action = "wait" if row["waiting"] or reopening else "unchanged"
    retry = None
    # Preserve consumed blockers through incomplete reads and changes of step.
    consumed = []
    if not incoming:
        history = prior.get("retried", {})
        if isinstance(history, str):
            # Earlier versions kept only the most recently consumed marker.
            history = dict(generation=row["generation"], markers=[history])
        if history.get("generation") == row["generation"]:
            consumed = history["markers"]
            state["retried"] = history
    if (
        row
        and row["phase"] == "blocked"
        and cards.current(row).get("worker")
        and not row["links"].get("question")
    ):
        # A later signed list may remove the very dependency named in this Worker reply.
        # Remember the matching block while it waits, never a general permission to retry.
        scope = (row["generation"], row["node"])
        raw = roadmap.fingerprint(*scope, row["reason"])
        edges = intake_requirements.worker_edges(reader.cfg, row["reason"])
        if prior.get("pending") == raw or intake_requirements.worker_block(edges, declared, issue):
            blockers = sorted({(url, merge) for _, url, merge in edges})
            markers = [roadmap.fingerprint(*scope, [blocker]) for blocker in blockers]
            remaining = [marker for marker in markers if marker not in consumed]
            # Older receipts can also hold the raw reason or a fingerprint of the whole group.
            if not remaining or raw in consumed or roadmap.fingerprint(*scope, blockers) in consumed:
                problem = problem or dict(
                    action="inconsistent", reason="The Worker repeated an already released blocker"
                )
            else:
                state["pending"] = raw
                if not problem and not reopening and _ready(reader.cfg, row, desired, tracked, checks):
                    retry = remaining
        elif any(url in row["reason"] for url in declared):
            problem = problem or dict(action="inconsistent", reason="Check the complete Worker block")
    return dict(
        action=action,
        fields=fields,
        checks=checks,
        state=state,
        plan=plan,
        retry=retry,
        problem=problem,
        reopening=reopening,
        changed_targets=changed_targets,
    )


def _reachable(graph, start):
    seen = set()
    todo = [start]
    while todo:
        node = todo.pop()
        if node not in seen:
            seen.add(node)
            todo.extend(graph.get(node, ()))
    return seen


def _cycles(plans, tracked, manual, order):
    """Reject the whole proposed loop, regardless of which endpoint sorts first."""
    sources = {r["id"]: r["source"] for r in tracked.values()}
    edges = {row["source"]: row["dependencies"] for row in tracked.values()}
    edges.update(manual)
    graph = {node: [sources.get(key, key) for key in targets] for node, targets in edges.items()}
    for url, plan in plans.items():
        if "fields" in plan:
            graph[url] = list(plan["fields"]["dependencies"])
    # The board also includes edges from each active umbrella to its members.
    # Installed plans carry card IDs, proposed ones use their source URLs.
    for member, entries in order.items():
        for _, _, parent in entries:
            graph[sources.get(parent, parent)].append(member)
    while True:
        try:
            TopologicalSorter(graph).prepare()
            return
        except CycleError as exc:
            # One reported loop can hide another through the same umbrella.
            # Reject the entire strongly connected component together.
            start = exc.args[1][0]
            reverse = {}
            for source, targets in graph.items():
                for target in targets:
                    reverse.setdefault(target, []).append(source)
            for url in _reachable(graph, start) & _reachable(reverse, start):
                if url in plans and "fields" in plans[url]:
                    plans[url] = dict(
                        action="inconsistent", reason="A dependency would create a cycle", pending=graph[url]
                    )
                del graph[url]


def _plans(manager, scan):
    with manager.store.transaction(read=True) as tx:
        snapshot = _current(tx, manager, scan)
        if snapshot is None:
            return None
        tracked, manual = snapshot
        authors = intake_requirements.authors(tx, manager.project)
        prior = {r["id"]: tx.option(intake_requirements.key(r["id"]), {}) for r in tracked.values()}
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
    _cycles(plans, tracked, manual, order)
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
    state = plan["state"]
    if targets := plan.get("changed_targets"):
        pending = dict(generation=tx.card(card, project)["generation"], targets=targets)
        state = {**state, "pending_check": pending}
    if tx.option(intake_requirements.key(card), {}) != state:
        tx.set_option(intake_requirements.key(card), state)
    return card


def _defer(tx, row, plan):
    """Keep a failed check across reboot and Manager refresh without changing the graph."""
    if not row or row["closed"]:
        return
    card = row["id"]
    key = intake_requirements.key(card)
    state = tx.option(key, {})
    targets = plan.get("pending", plan.get("fields", {}).get("dependencies", row["dependencies"]))
    pending = dict(generation=row["generation"], targets=targets)
    if row["hold"] or row["run"]:
        # Expose the check at the next transition without changing the
        # parked card or the running turn's view of its dependencies.
        if state.get("pending_check", {}).get("generation") == row["generation"]:
            return
        if row["hold"]:
            pending["on_resume"] = True
        if row["run"]:
            pending["after_run"] = row["run"]
    if state.get("pending_check") != pending:
        tx.set_option(key, {**state, "pending_check": pending})
    # Never leave positive proof behind when the rest of the discussion failed.
    if not row["hold"] and not row["run"]:
        issue_dependencies.invalidate(tx, card, targets)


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
    unresolved = dict(action="retry", reason="Resolve the reopened prerequisite")
    if preview:
        reopening = {scan["cases"][url]["card"] for url, plan in plans.items() if plan["action"] == "reopen"}
        for url, plan in plans.items():
            if any(ref not in reopening for ref in plan.get("reopening", [])):
                results[url] = unresolved
            elif plan.get("retry"):
                results[url] = dict(action="retry_worker")
        return results
    with manager.store.transaction("GitHubManager") as tx:
        snapshot = _current(tx, manager, scan)
        if snapshot is None:
            return stale
        tracked, _ = snapshot
        retries, reopening = {}, {}
        for url, plan in plans.items():
            if "fields" not in plan:
                row = tracked.get(url.casefold())
                if "pending" in plan or (row and row["hold"]) or plan["action"] in _DEFER:
                    _defer(tx, row, plan)
                continue
            tx.execute("SAVEPOINT admission")
            try:
                card = _commit(tx, manager, scan["cases"][url], plan)
                if plan.get("reopening"):
                    reopening[card] = url
                if plan["retry"]:
                    retries[card] = url
            except Error as exc:
                tx.execute("ROLLBACK TO admission")
                _defer(tx, tracked.get(url.casefold()), plan)
                results[url] = dict(action="inconsistent", reason=str(exc))
            finally:
                tx.execute("RELEASE admission")
        # Resolve all reopens before any retry, independent of checklist order.
        if retries or reopening:
            board = cards.board(tx, manager.project)
            for card, url in reopening.items():
                pending = [ref for ref in plans[url]["reopening"] if board[ref]["closed"]]
                if pending:
                    _defer(tx, board[card], dict(pending=pending))
                    results[url] = unresolved
                    retries.pop(card, None)
            for card, url in retries.items():
                if not board[card]["waiting"]:
                    cards.command(tx, manager.project, card, "retry")
                    state = plans[url]["state"].copy()
                    state.pop("pending")
                    consumed = state.get("retried", {}).get("markers", [])
                    state["retried"] = dict(
                        generation=board[card]["generation"], markers=[*consumed, *plans[url]["retry"]]
                    )
                    tx.set_option(intake_requirements.key(card), state)
                    results[url] = dict(action="retry_worker")
    return results
