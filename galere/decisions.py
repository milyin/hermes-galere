"""Conservative decisions for GitHub intake. Scheduling and prose interpretation belong to Staff."""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import cards, intake, roadmap
from .github import Unavailable, actor, digest, edited, reference
from .store import Error


def _proposal(proof):
    proposal = proof["proposal"]
    return f"proposal {proposal['url']} {proposal['digest']}"


def _objective(plan, report):
    revision = roadmap.fingerprint(plan["candidate"], plan["targets"], report["digest"])
    return f"goal {report['url']} {revision}"


def _pr(url, head):
    return f"PR {url} {head}"


def _approve(subject):
    return "Galère approve " + subject


def suggestions(tx, row, wait, operator):
    """Render from persisted receipts only. A copy operation carries no authority."""
    key = row["id"]
    refs = row["links"]
    if wait == "delivery":
        receipt = cards.latest_publication(tx, key, row["generation"])
        return {
            url: _approve(_pr(url, proof["head"]))
            for url, proof in receipt.get("review_evidence", {}).items()
            if proof["published"] and proof["author"] == operator.casefold() and url in refs.values()
        }
    if wait == "proposal":
        proof = tx.option("proposal-" + key, {})
        if "proposal" in proof and proof["proposal"]["url"] == refs.get("proposal"):
            return {row["source"]: _approve(_proposal(proof))}
    if wait == "objective":
        review = tx.option("review-" + key, {})
        plan = row["plan"]
        if (
            review.get("url") == refs.get("report")
            and plan.get("candidate") == review.get("candidate")
            and review.get("digest")
        ):
            return {row["source"]: _approve(_objective(plan, review))}
    return {}


def _reply(note, url, subject, after):
    """Only a new, whole conversation comment. Never strip quotation or other Markdown."""
    link = note["html_url"]
    if (
        not re.fullmatch(re.escape(url) + r"#issuecomment-[1-9][0-9]*", link, re.I)
        or not after
        or (note.get("created_at") or "") <= after
        or edited(note) != note.get("created_at")
    ):
        return "judgment", None
    if note["body"] == _approve(subject):
        return "confirm", link
    if note["body"] == "Galère revise " + subject:
        return "feedback", link
    return "judgment", None


def _issue(case, operator):
    closure = None
    if case["wait"] == "proposal":
        if case["issue"]["state"] != "open":
            return "judgment", None
        proof = case["proposal"]
        subject, after = _proposal(proof), proof["proposal"]["at"]
    else:
        objective = case["objective"]
        report = objective["report"]
        closure = objective["closure"]
        if closure and not closure.get("reason"):
            return "confirm", None
        subject = _objective(objective["plan"], dict(url=report["html_url"], digest=report["digest"]))
        after = edited(report)
    replies = [
        note
        for note in case["issue"]["comments_log"]
        if actor(note) == operator and (not edited(note) or edited(note) >= after)
    ]
    if not replies:
        return "wait", None
    if closure:
        # A later edit to an old message might be a withdrawal.
        if any(not note.get("created_at") or edited(note) != note["created_at"] for note in replies):
            return "judgment", None
        replies = [note for note in replies if roadmap.after_closure(case["issue"], note)]
    if len(replies) != 1:
        return "judgment", None
    return _reply(replies[0], case["source"], subject, after)


def _pull(url, pull, receipt, operator):
    head = pull["head"]["sha"]
    notes = pull["comments_log"] + pull["reviews"]
    review = next((n for n in notes if n["html_url"] == receipt["review"]), None)
    if (
        not receipt.get("developer")
        or not receipt["published"]
        or "prior_decisions" not in receipt
        or not review
        or not pull.get("title")
        or receipt["description"] != roadmap.scope_revision(pull)
        or actor(review) == operator
        or digest(review) != receipt["review_digest"]
        or review.get("state") in {"DISMISSED", "PENDING", "CHANGES_REQUESTED"}
        or head != receipt["head"]
        or actor(pull) != receipt["author"]
        or pull["target"] != receipt["target"]
        or pull["base"]["ref"] != receipt["base"]
        or pull["base"]["ref"] != pull["target"]
        or pull["state"] != "open"
        or pull["draft"]
        or pull["merged"]
    ):
        return "judgment", None
    comments = [n for n in pull["comments_log"] if actor(n) == operator]
    reviews = [n for n in pull["reviews"] if actor(n) == operator]
    if (comments or reviews) and not (
        pull["head"]["repository"] and pull["head"]["ref"] and pull["pushed_at"]
    ):
        return "judgment", None
    if actor(pull) == operator and comments and not reviews:
        if (
            len(comments) != 1
            or "pull_request_review_id" in comments[0]
            or comments[0]["html_url"] in receipt["prior_decisions"]
        ):
            return "judgment", None
        return _reply(comments[0], url, _pr(url, head), pull["pushed_at"])
    if comments or any(r["state"] not in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"} for r in reviews):
        return "judgment", None
    if not reviews:
        return "wait", None
    last = reviews[-1]
    if (
        actor(pull) == operator
        or last["html_url"] in receipt["prior_decisions"]
        or not re.fullmatch(re.escape(url) + r"#pullrequestreview-[1-9][0-9]*", last["html_url"], re.I)
        or last.get("commit_id") != head
        or (last.get("updated_at") and last["updated_at"] != last.get("submitted_at"))
        or (last.get("submitted_at") or "") <= pull["pushed_at"]
        # A later formal state cannot resolve instructions in an earlier review.
        or any(n["body"] or edited(n) > edited(last) for n in reviews[:-1])
    ):
        return "judgment", None
    if last["state"] == "CHANGES_REQUESTED":
        if last["body"] and last["body"] != "Galère revise " + _pr(url, head):
            return "judgment", None
        return "feedback", last["html_url"]
    if last["body"]:
        return "judgment", None
    if last["state"] == "DISMISSED":
        return "wait", None
    return "confirm", None


def _deliveries(case, operator):
    pulls = case["pulls"]
    if (
        not pulls
        or case["review"].keys() != pulls.keys()
        or case.get("blocking_findings")
        or case["issue"]["state"] != "open"
        or any(
            proof["task_revision"] != roadmap.scope_revision(case["issue"])
            for proof in case["review"].values()
        )
        or any(actor(n) == operator for n in case["issue"]["comments_log"])
    ):
        return "judgment", None
    comments, requests = [], []
    waiting = False
    for url, pull in pulls.items():
        action, link = _pull(url, pull, case["review"][url], operator)
        if action == "judgment":
            return action, None
        if action == "feedback":
            requests.append(link)
        elif action == "wait":
            waiting = True
        elif link:
            comments.append(link)
    if requests:
        if len(requests) != 1:
            return "judgment", None
        return "feedback", requests[0]
    return ("wait", None) if waiting else ("confirm", comments or None)


def propose(scan, source):
    """Return the existing Manager action and any required operator permalinks."""
    case = scan["cases"].get(source)
    if not case or not case.get("wait"):
        return "skip", None
    action = case["action"]
    if action not in {"inspect", "conflict"}:
        return ("judgment" if action in {"inconsistent", "manual_conversion"} else action), None
    if case["wait"] == "delivery":
        action, link = _deliveries(case, scan["operator"])
    elif case["wait"] in {"objective", "proposal"} and not case["pulls"]:
        action, link = _issue(case, scan["operator"])
    else:
        return "judgment", None
    if action == "confirm" and case["action"] == "conflict":
        return "conflict", link
    if action == "feedback" and any(marker.partition("@")[0] == link for marker in case["feedback"]):
        return "wait", None
    return action, link


def preview(scan):
    return {url: propose(scan, url)[0] for url in scan["cases"] if scan["cases"][url].get("wait")}


@dataclass
class _Decision:
    scan: dict
    case: dict

    def guard(self, tx, row):
        """Check the same decision inside the transaction that consumes it."""
        project = tx.project(row["project"])
        if (
            project["paused"]
            or project["revision"] != self.scan["revision"]
            or intake.pause_marker(tx, row["project"]) != self.scan["pause"]
            or row["hold"]
            or row["id"] != self.case["card"]
            or any(row[k] != self.case[k] for k in ("source", "generation", "links", "phase"))
            or cards.current(row).get("wait") != self.case["wait"]
            or roadmap.fingerprint(row["snapshot"], row["selection"]) != self.case["position"]
            or tx.one("SELECT 1 FROM runs WHERE card=? AND handled=0", row["id"])
        ):
            raise Unavailable("The pending decision changed. Refresh the scan.")

    def recheck(self, manager, row):
        """Read only this case again after any Git inspection, outside the write transaction."""
        with manager.store.transaction(read=True) as tx:
            current = cards.board(tx, manager.project)[row["id"]]
            self.guard(tx, current)
        intake.recheck(manager, current, self.scan)
        for url, proof in self.case.get("review", {}).items():
            repo = reference(manager.cfg, url)[0]["name"]
            pull = self.case["pulls"][url]
            notes = pull["comments_log"] + pull["reviews"]
            manager._verify_signed_review(manager._authors(row, "Reviewer"), repo, notes, proof)
            if not manager._prior_delivery(
                row, url, pull, row["links"], manager._excluded_publications(row["id"], row["generation"])
            ):
                manager._signed(row, "Developer", repo, [pull, *notes])


def apply(manager, scan, source):
    """Consume one observation. The caller handles retry, unavailable and judgment outcomes."""
    action, link = propose(scan, source)
    if action not in {"confirm", "feedback", "conflict"}:
        return action
    decision = _Decision(scan, scan["cases"][source])
    if (
        scan["project"] != manager.project
        or scan["operator"] != manager.operator
        or scan["branches"] != roadmap.branches(manager.cfg)
    ):
        return "stale"
    data = {"card": decision.case["card"]}
    try:
        with manager.store.transaction(read=True) as tx:
            decision.guard(tx, tx.card(data["card"], manager.project))
        if action == "feedback":
            result = manager.feedback(dict(data, evidence=link), automatic=decision)
            return "feedback" if result == "routed" else "wait"
        accepted = manager.confirm(dict(data, comment=link), automatic=decision)
        return "confirm" if accepted else "conflict"
    except (KeyError, TypeError):
        return "retry"
    except Error as exc:
        status = intake._problem(exc)["status"]
        return "judgment" if status == "inconsistent" else status
