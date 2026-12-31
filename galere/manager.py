"""GitHub Manager tools. Semantic judgments come from Staff, facts from GitHub."""

from __future__ import annotations

import copy
import hashlib
import re

from . import (
    cards,
    ci,
    conflicts,
    harness,
    issue_dependencies,
    mergeability,
    protocol,
    publications,
    reports,
    roadmap,
    scheduler,
    steps,
)
from . import pipelines as flow
from .config import UMBRELLA, selected_app
from .github import (
    Apps,
    GitHubResponseError,
    InvalidAgreement,
    Unavailable,
    actor,
    canonical,
    deliveries,
    digest,
    edited,
    grant_groups,
    integrated,
    labels,
    linked,
    pull_links,
    reference,
    signed_by,
)
from .store import Error, encode


class StaleVerification(Error):
    """The card or project changed while verification was in progress."""


def missing_scope(proof):
    pulls = proof.get("pulls")
    return pulls and (not proof.get("task_revision") or any(not p.get("description") for p in pulls.values()))


def evidence(items, url, operator):
    if not url:
        raise InvalidAgreement("Supply a GitHub permalink to the operator's decision")
    for item in items:
        if item.get("html_url") == url and actor(item) == operator.casefold():
            return item
    raise InvalidAgreement("The referenced decision did not come from the configured operator")


def new_publications(items, existing):
    if existing is None:
        return items
    return [item for item in items if item.get("html_url") and item["html_url"] not in existing]


def approval_links(urls, comment):
    """Separate an issue decision from the PR comments selected by the Manager."""
    pulls = {url.casefold(): url for url in urls}
    if isinstance(comment, str) and comment.partition("#")[0].casefold() in pulls:
        comment = [comment]
    if not isinstance(comment, list):
        return comment, {}

    selected = {}
    for link in comment:
        url = pulls.get(link.partition("#")[0].casefold()) if isinstance(link, str) else None
        if not url or url in selected:
            raise InvalidAgreement("Supply one approval permalink per operator-authored PR")
        selected[url] = link
    return None, selected


def needs_authorization(cfg, issue):
    bots = {a["slug"].casefold() + "[bot]" for a in cfg["apps"].values()}
    return (
        actor(issue) != cfg["operator"].casefold()
        and actor(issue) not in bots
        and cfg["external_issues"] != "allow"
    )


def dependency_fields(tx, project, data, *, external=False):
    """Resolve Staff-selected references against this project's current cards under the write lock."""
    fields = {}
    for key in ("dependencies", "require_closed"):
        if key in data:
            values = data[key]
            if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                raise Error(f"{key} must be an array of card names, IDs or GitHub URLs")
            fields[key] = [tx.card_id(v) for v in values]
    urls = {v for values in fields.values() for v in values if v.startswith("https://")}
    if external and "merge_evidence" in data:
        fields["merge_evidence"] = data["merge_evidence"]
    if not urls:
        return fields

    cfg = tx.project(project)["config"]
    owners = {}
    for row in tx.all(
        "SELECT id,source,links FROM cards WHERE project=? AND deleted IS NULL AND source IS NOT NULL",
        project,
    ):
        for link in (row["source"], *pull_links(row["links"])):
            owners.setdefault(link.split("#")[0].rstrip("/").casefold(), set()).add(row["id"])

    resolved = {}
    for url in urls:
        repo, kind, number = reference(cfg, url)
        key = f"https://github.com/{repo['name']}/{kind}/{number}".casefold()
        matches = owners.get(key, set())
        if not matches and external and kind == "issues":
            # The card transaction retains the issue URL until a card exists.
            continue
        if len(matches) != 1:
            raise Error(f"Expected one tracked card for {url}. Check cards and intake first.")
        resolved[url] = next(iter(matches))
    for key in ("dependencies", "require_closed"):
        if key in fields:
            fields[key] = [resolved.get(v, v) for v in fields[key]]
    return fields


class Manager:
    def __init__(self, store, project, github, config=None, *, apps=None):
        self.store = store
        self.project = project
        self.gh = github
        self.apps = apps or Apps()
        if config is None:
            with store.transaction(read=True) as tx:
                config = tx.project(project)["config"]
        self.cfg = config
        self.operator = self.cfg["operator"].casefold()

    def card(self, card):
        with self.store.transaction(read=True) as tx:
            return tx.card(card, self.project)

    def check_settings(self, tx, row):
        """A running Manager may still be reading a previous project configuration."""
        config = tx.project(self.project)["config"]
        if config["operator"].casefold() != self.operator or (
            (
                cards.tracking(row)
                or cards.current(row).get("wait") == "delivery"
                or row["phase"] == "verify"
                or self._awaiting_scope(row)
            )
            and roadmap.branches(config) != roadmap.branches(self.cfg)
        ):
            raise Error("Project settings changed during verification. Retry with the current settings.")

    @staticmethod
    def _awaiting_scope(row):
        return (
            row["phase"] == "blocked"
            and missing_scope(row["acceptance"] or {})
            and cards.current(row).get("operation") == "merge"
        )

    def pending_decision(self, tx, row, *, ci=False):
        """Revalidate a live delivery decision under the write lock before acting on GitHub evidence."""
        project = tx.project(self.project)
        current = tx.card(row["id"], self.project)
        self.check_settings(tx, current)
        pending = current["phase"] == "approval" and cards.current(current).get("wait") == "delivery"
        if ci and self._awaiting_scope(current) and current["acceptance"] == row["acceptance"]:
            # An upgrade review resumes the blocked queue, bypassing the normal
            # decision step. Restore readiness only for that exact renewed set.
            latest = cards.latest_publication(tx, current["id"], current["generation"])
            pending = latest.get("renewed_scope") and latest.get("reviewed_heads") == {
                url: proof["head"] for url, proof in current["acceptance"]["pulls"].items()
            }
        if (
            project["paused"]
            or (
                ci
                and grant_groups(project["config"], "GitHubManager")
                != grant_groups(self.cfg, "GitHubManager")
            )
            or current["hold"]
            or not pending
            or any(current[k] != row[k] for k in ("generation", "snapshot", "selection", "links", "source"))
            or tx.one("SELECT 1 FROM runs WHERE card=? AND handled=0", row["id"])
        ):
            raise Error("Delivery decision changed during verification.")
        return current

    def reconcile(self, check=lambda: None):
        """Refresh tracked evidence and retry eligible closes before the scheduled Manager turn."""
        from . import completion

        with self.store.transaction(read=True) as tx:
            if tx.project(self.project)["paused"]:
                raise Error("This project is paused")
        problems = issue_dependencies.refresh(self)
        with self.store.transaction(read=True) as tx:
            table = cards.board(tx, self.project)
        for row in table.values():
            if not row["source"] or row["hold"] or row["run"]:
                continue
            decision = row["phase"] == "approval" and cards.current(row).get("wait") == "delivery"
            if not decision and not self._awaiting_scope(row):
                continue
            check()
            try:
                conflict, pulls = conflicts.find(self, row["id"], row["source"], row["links"])
                if conflict:
                    if decision:
                        conflicts.revise(self, row, conflict)
                elif pulls:
                    self.refresh_pulls(row, pulls, check)
            except harness.Interrupted:
                raise
            except Error:
                # An incomplete scan cannot invalidate the decision. Retry next time.
                continue
        reports.reconcile(self, table)
        roadmap.reconcile(self, table)
        if self.cfg.get("mergeability_analysis"):
            mergeability.reconcile(self, check)
        if any(r["phase"] == "verify" for r in table.values()):
            return completion.reconcile(self, prerequisite_problems=problems)
        return {}

    @staticmethod
    def delivery_run(tx, card, generation):
        """Keep the original publishing identity with its verified delivery heads."""
        prior = tx.option("restart-review-" + card, {})
        previous = prior.get("run") if prior.get("generation") == generation else None
        delivery = tx.one(
            """SELECT config,metrics FROM runs WHERE card=? AND (generation=? OR id=?)
               AND state='finished' AND purpose!='dialogue' AND json_extract(metrics,'$.published')='delivery'
               ORDER BY rowid DESC LIMIT 1""",
            card,
            generation,
            previous,
        )
        return delivery or {}

    def published_by_bot(self, delivery, url, pull):
        repo = reference(self.cfg, url, "pull")[0]["name"]
        identity = delivery["config"].get("identity", {}).get(repo)
        return bool(identity) and actor(pull) == identity.casefold()

    def before_delivery(self, run, check, *, writer=None):
        """Restore the verified Developer's PRs to draft before development or review."""
        ctx = run["context"]
        with self.store.transaction(read=True) as tx:
            # Restart removes the public links. Only the last signed Developer
            # publication can identify earlier PRs, and a report supersedes it.
            prior = tx.one(
                """SELECT generation,config,metrics FROM runs
                WHERE card=? AND generation<=? AND state='finished' AND purpose!='dialogue'
                AND json_extract(metrics,'$.published') IN ('delivery','report')
                ORDER BY rowid DESC LIMIT 1""",
                run["card"],
                run["generation"],
            )
        if not prior or not (heads := prior["metrics"].get("delivery_heads")):
            return
        urls = deliveries(self.cfg, ctx.get("restart_review", ctx["links"]))
        if not urls and prior["generation"] < run["generation"]:
            urls = list(heads)
        gh = None
        for url in urls:
            if url not in heads:
                continue
            if gh is None:
                gh = writer() if writer else self.gh
            try:
                pull = gh.pull_record(url)
            except GitHubResponseError as exc:
                if exc.status != 404:
                    raise
                # A missing PR cannot be redrafted. Let the Worker correct the
                # delivery. Publication and approval still require a live PR.
                continue
            if (
                pull.get("draft") is False
                and pull["state"] == "open"
                and self.published_by_bot(prior, url, pull)
                and linked(pull.get("body"), ctx["source"])
                and pull["head"]["sha"] == heads[url]
            ):
                check()
                gh.set_draft(url, pull, draft=True)

    def refresh_pulls(self, row, pulls, check=lambda: None):
        """Only promote drafts the Developer published, after committing the decision."""
        if any(p and p.get("draft") for p in pulls.values()):
            with self.store.transaction(read=True) as tx:
                self.pending_decision(tx, row, ci=True)
                latest = cards.latest_publication(tx, row["id"], row["generation"])
                delivery = self.delivery_run(tx, row["id"], row["generation"])
                recovery = tx.option("delivery-recovery-" + row["id"])
            receipt = delivery.get("metrics", {})
            heads = receipt.get("delivery_heads", {})
            # Direct delivery normally permits promotion. Recovery always needs
            # independent review of the Developer's exact attested set first.
            expected = latest.get("reviewed_heads", latest.get("delivery_heads"))
            reviewed = not recovery or latest.get("reviewed_heads") == recovery.get("heads") == heads
            if reviewed and heads == expected and heads.keys() == pulls.keys():
                # Older receipts recorded heads but no draft list. Only a fresh
                # review of that exact set can restore their eligibility.
                candidates = receipt.get("drafts", heads if "reviewed_heads" in latest else ())
                for url in candidates:
                    pull = pulls.get(url)
                    if not (pull and pull.get("draft") and self.published_by_bot(delivery, url, pull)):
                        continue
                    check()
                    try:
                        # Recheck the whole set before each visible change, including peers.
                        fresh = {u: self.gh.pull_record(u) for u in pulls}
                        if any(
                            (p["state"] != "open" and not (self._awaiting_scope(row) and p.get("merged")))
                            or p["head"]["sha"] != heads[u]
                            or not linked(p.get("body"), row["source"])
                            for u, p in fresh.items()
                        ):
                            break
                        with self.store.transaction(read=True) as tx:
                            self.pending_decision(tx, row, ci=True)
                        pulls.update(fresh)
                        if (
                            fresh[url]["state"] == "open"
                            and fresh[url].get("draft")
                            and self.published_by_bot(delivery, url, fresh[url])
                        ):
                            pulls[url] = self.gh.set_draft(url, fresh[url], draft=False)
                    except Error:
                        # A draft remains visible and cannot be approved. A later scan
                        # reconciles a lost response by reading GitHub again.
                        break
        results = ci.inspect(self.gh, self.cfg, pulls)
        with self.store.transaction("GitHubManager") as tx:
            self.pending_decision(tx, row, ci=True)
            tx.set_option("ci-" + row["id"], results)

    def dependencies(self, data):
        with self.store.transaction("GitHubManager") as tx:
            fields = dependency_fields(tx, self.project, data, external=True)
            card = cards.command(tx, self.project, data["card"], "dependencies", fields)
        issue_dependencies.refresh(self, card)
        return card

    def intake(self, data):
        url = canonical(self.cfg, data["issue"], "issues")
        with self.store.transaction(read=True) as tx:
            prev = cards.source_card(tx, self.project, url)
            if prev and prev["phase"] != "closed":
                return prev["id"]
        issue = self.gh.issue(url)
        with self.store.transaction("GitHubManager") as tx:
            created = self.admit(tx, issue, prev, data)
        issue_dependencies.refresh(self, created)
        if not prev and UMBRELLA in labels(issue):
            roadmap._sync(self, self.card(created), issue, {})
        return created

    def admit(self, tx, issue, prev, data):
        """Admit an observed issue under the same authorization and routing rules for both callers."""
        url = canonical(self.cfg, data["issue"], "issues")
        if issue["html_url"].casefold() != url.casefold():
            raise Error("The observation does not match the intake source")
        tags = labels(issue)
        if issue["state"] != "open" or self.cfg["label"].casefold() not in tags:
            if prev:
                return prev["id"]
            raise Error("Only open issues with this installation's intake label are eligible")
        if needs_authorization(self.cfg, issue):
            evidence(issue["comments_log"], data.get("authorization"), self.operator)
        # A Manager turn can straddle a settings edit. Pick the route under
        # the same lock as creation, while respecting the original grants.
        cfg = tx.project(self.project)["config"]
        if any(self.cfg[k] != cfg[k] for k in ("operator", "label", "external_issues", "apps", "resources")):
            raise Error("Intake settings changed during this turn. Retry with a fresh Manager run.")
        prerequisites = dependency_fields(tx, self.project, data, external=True)
        kind = "objective" if UMBRELLA in tags else "task"
        if prev:
            # The issue was reopened and selected for intake again. Keep one
            # card, but never reuse a closed generation's sessions or approval.
            card = prev["id"]
            row = tx.card(card, self.project)
            if row["phase"] != "closed" or row["generation"] != prev["generation"]:
                return card
            cards.command(
                tx,
                self.project,
                card,
                "edit",
                {
                    "title": issue["title"][:250],
                    "pipeline": cards.default_pipeline(cfg, kind),
                    "priority": data.get("priority", row["priority"]),
                    **prerequisites,
                },
            )
            issue_dependencies.reopen(tx, card)
            created = cards.command(tx, self.project, card, "restart", reopened=True)
        else:
            created = cards.create(
                tx,
                self.store.ident,
                self.project,
                {
                    "title": issue["title"][:250],
                    "links": {"task": url},
                    **({"name": data["name"]} if "name" in data else {}),
                    "priority": data.get("priority", 0),
                    **prerequisites,
                },
                source=url,
                kind=kind,
            )
        return created

    def track(self, card):
        row = self.card(card)
        card = row["id"]
        issue = self.gh.issue(row["source"])
        if issue["state"] != "open" or UMBRELLA not in labels(issue):
            raise Error("Add the umbrella label to the open issue first.")
        with self.store.transaction("operator") as tx:
            current = tx.card(card, self.project)
            if current["generation"] != row["generation"] or current["source"] != row["source"]:
                raise Error("The card changed. Refresh and check it again.")
            return cards.track(tx, current, roadmap.pipeline(tx.project(self.project)["config"]))

    def feedback(self, data, *, automatic=None):
        row = self.card(data["card"])
        issue = self.gh.issue(row["source"])
        comments = list(issue["comments_log"])
        for url in deliveries(self.cfg, row["links"]):
            pull = self.gh.pull(url)
            comments += pull["reviews"] + pull["comments_log"]
        item = evidence(comments, data["evidence"], self.operator)
        if cards.reporting(row):
            if row["phase"] != "report_decision":
                raise Error("Wait for the Architect’s latest proposal on the issue.")
            reports.decision(self, row, issue, item["html_url"])
        if automatic:
            automatic.recheck(self, row)
        marker = item["html_url"] + "@" + str(item.get("updated_at", ""))
        with self.store.transaction("GitHubManager") as tx:
            key = "feedback-" + row["id"]
            seen = tx.option(key, [])
            if marker in seen:
                return "already routed"
            current = tx.card(row["id"], self.project)
            if (
                current["generation"] != row["generation"]
                or current["links"] != row["links"]
                or current["phase"] != row["phase"]
            ):
                raise Error("Card changed while reading feedback")
            if automatic:
                automatic.guard(tx, current)
            # Only this transaction routes the verified reply. An automatic
            # conflict scan can follow the same revision path without consent.
            tx.initiator = "operator"
            if cards.reporting(row):
                if current["hold"] or tx.one("SELECT 1 FROM runs WHERE card=? AND handled=0", row["id"]):
                    raise Error("The card is held or busy.")
                cards.discuss(tx, current, feedback=item["html_url"])
            elif cards.tracking(row) and row["phase"] == "approval":
                if current["hold"] or tx.one("SELECT 1 FROM runs WHERE card=? AND handled=0", row["id"]):
                    raise Error("The card is held or busy.")
                cards.advance(tx, current, "revise", links={**row["links"], "feedback": item["html_url"]})
            else:
                cards.command(tx, self.project, row["id"], "route", data)
                if automatic:
                    cards.fresh_publications(tx, current)
                refs = {**row["links"], "feedback": item["html_url"]}
                cards.command(tx, self.project, row["id"], "edit", {"links": refs})
            tx.set_option(key, seen + [marker])
        return "routed"

    def _authors(self, row, role):
        with self.store.transaction(read=True) as tx:
            runs = tx.all(
                """SELECT config,result FROM runs WHERE card=? AND generation=?
                         AND state='finished' AND purpose!='dialogue'
                         ORDER BY start DESC,rowid DESC""",
                row["id"],
                row["generation"],
            )
        authors = []
        for r in runs:
            cfg = r["config"]
            author = steps.role_for(steps.publication(cfg, r["result"]))
            if author == role:
                authors.append(cfg)
        return authors

    @staticmethod
    def _assigned(row, action):
        output = {"develop": "delivery", "review": "review"}[action]
        snap = row["snapshot"] or row.get("preview")
        if not snap:
            raise Error("The pipeline changed. Read the card again before verifying it.")
        return any(steps.has(s, output) for s in flow.definition(snap)["states"].values())

    def _signed(self, row, role, repo, items):
        return self._find_signed(self._authors(row, role), role, repo, items)

    @staticmethod
    def _find_signed(authors, role, repo, items, *, head=None):
        for item in sorted(items, key=edited, reverse=True):
            if item.get("state") in {"CHANGES_REQUESTED", "DISMISSED", "PENDING"}:
                continue
            commit = item.get("commit_id")
            if head and (commit != head if commit else head not in (item.get("body") or "")):
                continue
            if any(signed_by(item, cfg, repo) for cfg in authors):
                return item
        raise InvalidAgreement(f"A signed {role} publication for this deliverable is missing")

    def _signed_reviews(self, authors, url, pull, notes):
        """Read signed review publications newest first."""
        if (pull.get("html_url") or "").casefold() != url.casefold():
            raise InvalidAgreement("The reviewed delivery changed.")
        repo = reference(self.cfg, url, "pull")[0]["name"]
        for note in sorted(reversed(notes), key=edited, reverse=True):
            for author in authors:
                if signed_by(note, author, repo):
                    yield note, author
                    break

    def _find_review(self, authors, url, pull, notes):
        """Require the latest signed review publication to identify the current commit."""
        for note, author in self._signed_reviews(authors, url, pull, notes):
            try:
                return note, publications.review_reference(self.cfg, pull, note, author)
            except Error:
                break
        raise InvalidAgreement("A signed Reviewer publication for this deliverable is missing")

    def developer_reference(self, row, pull, expected=None):
        """Identify the signed declaration, including a follow-up on an operator PR."""
        developers = self._authors(row, "Developer")
        if not developers:
            with self.store.transaction(read=True) as tx:
                prior = tx.option("restart-review-" + row["id"], {})
                if prior.get("generation") == row["generation"] and prior.get("run"):
                    developers = [tx.run(prior["run"])["config"]]
        repo = reference(self.cfg, pull["html_url"], "pull")[0]["name"]
        items = pull["comments_log"] if actor(pull) == self.operator else [pull]
        for item in items:
            receipt = dict(url=item["html_url"], digest=digest(item), author=actor(item))
            if expected is not None and receipt != expected:
                continue
            if actor(pull) == self.operator and not re.fullmatch(
                re.escape(pull["html_url"]) + r"#issuecomment-[1-9][0-9]*", item["html_url"], re.I
            ):
                continue
            if developers and publications.signed_delivery(
                self.cfg, row["source"], item, repo, developers[0]
            ):
                return receipt
        raise InvalidAgreement("Missing signed Developer task reference.")

    def _publication_scope(self, pull):
        # A decision already visible here may predate the first verified scope.
        return dict(
            description=roadmap.scope_revision(pull),
            base=pull["base"]["ref"],
            prior_decisions=[
                n["html_url"] for n in pull["comments_log"] + pull["reviews"] if actor(n) == self.operator
            ],
        )

    def changed_heads(self, run, check):
        """Read-only hints for a stopped Developer. Never issue a delivery receipt here."""
        with self.store.transaction(read=True) as tx:
            prior = cards.latest_publication(tx, run["card"], run["generation"], include_review=False)
        recorded = prior.get("delivery_heads", {})
        changed = {}
        for url in deliveries(self.cfg, run["context"]["links"]):
            if url not in recorded:
                continue
            check()
            pull = self.gh.pull_record(url)
            head = pull["head"]["sha"]
            if (
                pull["state"] == "open"
                and linked(pull["body"], run["context"]["source"])
                and re.fullmatch("[0-9a-f]{40}", recorded[url])
                and re.fullmatch("[0-9a-f]{40}", head)
                and head != recorded[url]
            ):
                changed[url] = {"recorded": recorded[url], "observed": head}
        return changed

    def check_delivery(self, run, links, attested=None):
        """A saved recovery reply must never acquire a later push during verification."""
        urls = deliveries(self.cfg, links)
        if "recovery" in run["context"] and (not attested or attested.keys() != set(urls)):
            raise Error("Include the tested SHA of every delivered PR and only those PRs in delivery_heads.")
        task_revision = self._task_revision(run)
        heads = {}
        scopes = {}
        stack_bases = {}
        drafts = []
        ready = []
        notes = []
        for url in urls:
            pull = self.gh.pull(url, verify_counts=True)
            head = (pull.get("head") or {}).get("sha")
            if not head or (attested and attested[url] != head):
                raise Error(
                    "Recheck the current PR head and test it before returning a new Developer handoff."
                )
            heads[url] = head
            notes.extend(pull["comments_log"] + pull["reviews"])
            resource = reference(self.cfg, url, "pull")[0]
            repo = resource["name"]
            base = (pull.get("base") or {}).get("ref")
            if base and base != resource["branch"]:
                stack_bases[url] = base
            scopes[url] = self._publication_scope(pull)
            if not linked(pull["body"], run["context"]["source"]):
                raise Error("Link the original task from each pull request.")
            try:
                self._find_signed(
                    [run["config"]],
                    "Developer",
                    repo,
                    [pull, *pull["comments_log"]],
                    head=head if attested else None,
                )
            except InvalidAgreement as exc:
                raise Error(str(exc)) from exc
            if self.published_by_bot(run, url, pull):
                if pull.get("draft") is False:
                    ready.append(url)
                elif pull.get("draft"):
                    drafts.append(url)

        if ready:
            raise protocol.InvalidReply(
                steps.field_path("delivery"),
                "These bot-owned PRs must stay in draft through independent review. "
                "Use Convert to draft on GitHub for " + ", ".join(ready) + ".",
                "evidence",
                code="draft_delivery",
            )

        # A delivery without a review step has no before_review hook. Pin
        # the republished set and exclude consent already present at publication.
        receipt = dict(delivery_heads=heads, delivery_scopes=scopes, task_revision=task_revision)
        if stack_bases:
            receipt["stack_bases"] = stack_bases
        if drafts:
            receipt["drafts"] = drafts
        card = run["card"]
        if self._excluded_publications(card, run["generation"]) is not None and not self._assigned(
            self.card(card), "review"
        ):
            notes.extend(self.gh.issue(run["context"]["source"])["comments_log"])
            receipt["prior_consent"] = [
                n["html_url"] for n in notes if actor(n) == self.operator and n.get("html_url")
            ]
        return receipt

    def _task_revision(self, run):
        issue = self.gh.issue_record(run["context"]["source"])
        return roadmap.scope_revision(issue)

    def before_review(self, run):
        """Keep the original scope even if checking the reply has to be retried."""
        task_revision = self._task_revision(run)
        if run["context"].get("fresh_review"):
            self._before_fresh_review(run, task_revision)
        original = {"task_revision": task_revision}
        if heads := run["context"].get("scope_review"):
            original["existing"] = []
            for url, head in heads.items():
                pull = self.gh.pull(url, verify_counts=True)
                if pull["head"]["sha"] != head:
                    raise Error("The approved head changed. Request a fresh delivery.")
                original["existing"].extend(n["html_url"] for n in pull["comments_log"] + pull["reviews"])
        if conflict := run["context"].get("conflict"):
            original["pushes"] = {
                url: self.gh.head_pushed_at(self.gh.pull_record(url)) for url in conflict["heads"]
            }
        return original

    def _before_fresh_review(self, run, task_revision):
        """Identical signatures can recur. Exclude publications predating this review."""
        key = "restart-review-" + run["card"]
        publications = "restart-publications-" + run["card"]
        with self.store.transaction(read=True) as tx:
            prior = tx.option(key)
            baseline = tx.option(publications, {})
        ctx = run["context"]
        if prior and prior["generation"] != run["generation"]:
            raise Error("This review was superseded.")
        # A Developer may have published before the first review of this
        # generation. In that case the current links replace the old delivery.
        urls = deliveries(self.cfg, prior["links"] if prior else ctx["links"])
        seen = baseline.get("pulls", [])
        pending = [url for url in urls if url not in seen]
        if not pending:
            return
        existing = list(baseline.get("existing", []))
        if not seen:
            issue = self.gh.issue(ctx["source"])
            existing.extend(c["html_url"] for c in issue["comments_log"] if c.get("html_url"))
        heads = {}
        scopes = {}
        for url in pending:
            pull = self.gh.pull(url, verify_counts=True)
            heads[url] = pull["head"]["sha"]
            if prior:
                scopes[url] = self._publication_scope(pull)
            existing.extend(
                c["html_url"] for c in pull["comments_log"] + pull["reviews"] if c.get("html_url")
            )
        # Keep the first observation of each PR across retries and rework.
        with self.store.transaction("supervisor") as tx:
            if (
                tx.card(run["card"])["generation"] != run["generation"]
                or tx.run(run["id"])["cancel"]
                or tx.option(key) != prior
                or tx.option(publications, {}) != baseline
            ):
                raise Error("This review was superseded.")
            if prior:
                tx.set_option(
                    key, dict(prior, heads=heads, delivery_scopes=scopes, task_revision=task_revision)
                )
            tx.set_option(
                publications,
                dict(generation=run["generation"], existing=existing, pulls=seen + pending),
            )

    def _excluded_publications(self, card, generation):
        with self.store.transaction(read=True) as tx:
            baseline = tx.option("restart-publications-" + card)
        if baseline and baseline["generation"] == generation:
            return set(baseline["existing"])
        return None

    def _check_restart_scope(self, card, generation, urls, *, review=None):
        """Return the direct rework receipt and any heads pinned by a recovery handoff."""
        with self.store.transaction(read=True) as tx:
            baseline = tx.option("restart-publications-" + card, {})
            recovery = tx.option("delivery-recovery-" + card, {})
            recovered = recovery.get("heads")
            if recovery and (not recovered or recovered.keys() != set(urls)):
                raise InvalidAgreement("Request a new Developer handoff before review.")
            if generation == 1 and not baseline and not recovery:
                return None, None
            # A verified report supersedes a PR review. Editing links alone cannot do so.
            receipt = cards.latest_publication(tx, card, generation)
        if recovery and review is None and receipt.get("published") != "review":
            raise InvalidAgreement("Recovery requires a pipeline with independent review before approval.")
        if not urls and not receipt.get("reviewed_pulls") and "prior_consent" not in receipt:
            return None, None
        if review is not None:
            # A previous attempt may have seen more PRs than this Reviewer received.
            dispatched = deliveries(self.cfg, review.get("restart_review", review["links"]))
            expected = receipt.get("delivery_heads", receipt.get("reviewed_pulls", dispatched))
            if set(urls) != set(dispatched):
                raise Error("Return only the dispatched PRs or decline to request a new publication.")
        elif "prior_consent" in receipt and receipt.get("published") == "delivery":
            if set(urls) != set(receipt["delivery_heads"]):
                raise InvalidAgreement("The delivery set changed. Request a fresh Developer publication.")
            return receipt, None
        elif not baseline and receipt.get("published") != "review":
            # A custom pipeline may have no independent PR review.
            return None, None
        else:
            expected = receipt.get("reviewed_pulls", [])
        if (
            baseline.get("generation") != generation
            or not set(urls).issubset(baseline.get("pulls", []))
            or set(urls) != set(expected)
        ):
            raise InvalidAgreement(
                "The delivery set changed. Request a Developer publication and fresh review of every PR."
            )
        return None, recovered

    def _review_pull(self, url, recovered, *, observed=None):
        pull = self.gh.pull(url, verify_counts=True) if observed is None else observed[url]
        if recovered is not None and recovered[url] != (pull.get("head") or {}).get("sha"):
            raise InvalidAgreement("The recovered PR changed. Request a new Developer handoff and review.")
        return pull

    def _prior_delivery(self, row, url, pull, links, existing):
        """Return retained delivery metrics only after rechecking the signed PR for this task."""
        with self.store.transaction(read=True) as tx:
            prior = tx.option("restart-review-" + row["id"])
            if not prior or prior["generation"] != row["generation"]:
                return False
            if not prior["run"] and not self._assigned(row, "develop"):
                return False
            if not prior["run"] or existing is None:
                raise InvalidAgreement("Request a fresh Developer publication and review.")
            run = tx.run(prior["run"])
        heads = run["metrics"].get("delivery_heads")
        if (
            run["card"] != row["id"]
            or steps.publication(run["config"], run["result"]) != "delivery"
            or prior["source"] != row["source"]
            or not heads
            or heads != prior["heads"]
            or heads.keys() != set(deliveries(self.cfg, links))
            or heads.get(url) != pull["head"]["sha"]
        ):
            raise InvalidAgreement("The delivery changed. Request a fresh Developer publication.")
        repo = reference(self.cfg, url, "pull")[0]["name"]
        self._find_signed([run["config"]], "Developer", repo, [pull, *pull["comments_log"]])
        return run["metrics"]

    def check_review(self, run, links, *, original=None):
        """Check the current reviewer's own publication before asking for approval."""
        urls = deliveries(self.cfg, links)
        if not urls:
            # A custom research pipeline can have an independent review of a
            # report on the task itself. Check it now and again on agreement.
            url = run["context"]["links"].get("report")
            if not url or url != links.get("report"):
                raise Error("Include the delivery links for the reviewed pull requests.")
            issue = self.gh.issue(run["context"]["source"])
            comments = issue["comments_log"]
            report = next((i for i in comments if i["html_url"] == url), None)
            if not report:
                raise Error("The reviewed report is missing from this issue.")
            repo = reference(self.cfg, issue["html_url"])[0]["name"]
            try:
                self._report_review([run["config"]], repo, comments, report)
            except InvalidAgreement as exc:
                raise Error(str(exc)) from exc
            return
        recovered = None
        if run["context"].get("fresh_review"):
            try:
                _, recovered = self._check_restart_scope(
                    run["card"], run["generation"], urls, review=run["context"]
                )
            except InvalidAgreement as exc:
                raise Error(str(exc)) from exc
        existing = self._excluded_publications(run["card"], run["generation"])
        renewal = run["context"].get("scope_review")
        if renewal:
            if set(urls) != renewal.keys() or "existing" not in (original or {}):
                raise Error("Renew the review of the exact approved deliveries.")
            existing = (existing or set()).union(original["existing"])
        restarted = self.card(run["card"]) if "restart_review" in run["context"] else None
        with self.store.transaction(read=True) as tx:
            if restarted:
                delivery = tx.option("restart-review-" + run["card"], {})
                published = delivery.get("heads", {})
            else:
                delivery = cards.latest_publication(tx, run["card"], run["generation"], include_review=False)
                published = delivery.get("delivery_heads", {})
        task_revision = (original or {}).get("task_revision")
        if task_revision != self._task_revision(run) or task_revision != delivery.get("task_revision"):
            task_revision = None
        reviews = {}
        for url in urls:
            try:
                pull = self._review_pull(url, recovered)
                if renewal and renewal[url] != pull["head"]["sha"]:
                    raise Error("The approved delivery changed during review.")
                if not linked(pull["body"], run["context"]["source"]):
                    raise Error("The reviewed delivery must reference the original issue.")
                notes = pull["comments_log"] + pull["reviews"]
                if restarted:
                    self._prior_delivery(restarted, url, pull, links, existing)
                note, review = self._find_review(
                    [run["config"]], url, pull, new_publications(notes, existing)
                )
            except InvalidAgreement as exc:
                raise Error(str(exc)) from exc
            scope = delivery.get("delivery_scopes", {}).get(url, {})
            description = roadmap.scope_revision(pull)
            pushed = None
            reviews[url] = review
            if run["context"].get("conflict"):
                pushed = self.gh.head_pushed_at(pull)
                signed = note.get("submitted_at") or note.get("created_at")
                if pushed != (original or {}).get("pushes", {}).get(url) or (
                    pushed and signed and signed <= pushed
                ):
                    pushed = None
            repo = reference(self.cfg, url, "pull")[0]
            review.update(
                author=actor(pull),
                pushed_at=pushed,
                task_revision=task_revision,
                published=(
                    published.keys() == set(urls)
                    and published[url] == pull["head"]["sha"]
                    and description == scope.get("description")
                    and pull["base"]["ref"] == scope.get("base")
                ),
                prior_decisions=scope.get("prior_decisions", []),
                description=description,
                base=pull["base"]["ref"],
                target=repo["branch"],
            )
        return reviews

    def _operator_activity(self, discussion):
        """Detect changed instructions even when the original approval still exists."""
        messages = [
            (n.get("html_url"), edited(n), digest(n), n.get("state"), n.get("commit_id"))
            for n in discussion["comments_log"] + discussion.get("reviews", [])
            if actor(n) == self.operator
        ]
        return hashlib.sha256(encode(messages).encode()).hexdigest()

    def _delivery_evidence(self, row, url, pull, decision, comment, direct, pushed):
        repo = reference(self.cfg, url)[0]["name"]
        notes = pull["comments_log"] + pull["reviews"]
        existing = self._excluded_publications(row["id"], row["generation"])
        if direct and direct["delivery_heads"].get(url) != pull["head"]["sha"]:
            raise InvalidAgreement("The delivery changed. Request a fresh Developer publication.")
        prior = self._prior_delivery(row, url, pull, row["links"], existing)
        if not prior and (self._assigned(row, "develop") or self._authors(row, "Developer")):
            self._signed(row, "Developer", repo, [pull, *notes])
        head = pull["head"]["sha"]
        if comment:
            proof = self._self_approval(url, pull, comment, pushed)
        else:
            proof = {"approval": self._approval(pull, decision)}
            if not decision and not pull["merged"]:
                approval = evidence(pull["reviews"], proof["approval"], self.operator)
                if not pushed or (approval.get("submitted_at") or "") <= pushed:
                    raise InvalidAgreement("Obtain formal approval after the current branch push")

        # A later signed message cannot replace the publication the Reviewer accepted.
        if row["acceptance"]:
            record = row["acceptance"]["pulls"][url]
        else:
            with self.store.transaction(read=True) as tx:
                result = cards.latest_publication(tx, row["id"], row["generation"])
            record = result.get("review_evidence", {}).get(url, {})
        if "review" in record:
            if record["head"] != head:
                raise InvalidAgreement("The delivery changed. Request a fresh review.")
            self._verify_signed_review(
                self._authors(row, "Reviewer"), url, pull, new_publications(notes, existing), record
            )
            proof.update(review=record["review"], review_digest=record["review_digest"])
        elif (
            comment
            or (existing is not None and not direct)
            or self._assigned(row, "review")
            or self._authors(row, "Reviewer")
        ):
            raise InvalidAgreement("Missing signed Reviewer receipt. Request a fresh review.")
        if direct and proof["approval"] in direct["prior_consent"]:
            raise InvalidAgreement("Obtain fresh operator approval after rework.")
        if existing and proof["approval"] in existing:
            raise InvalidAgreement("Obtain a fresh review and operator approval after restart or rework.")
        return proof

    def _self_approval(self, url, pull, comment, pushed):
        """Bind the Operator's own PR to a conversation comment and a separate accepted review."""
        if actor(pull) != self.operator:
            raise InvalidAgreement("Only the operator's own PR can use a PR approval comment")
        comments = [c for c in pull["comments_log"] if actor(c) == self.operator]
        # GitHub returns conversation comments in creation order, then inline review comments.
        discussion = [c for c in comments if "pull_request_review_id" not in c]
        note = discussion[-1] if discussion else {}
        link = note.get("html_url") or ""
        if (
            link != comment
            or not re.fullmatch(re.escape(url) + r"#issuecomment-[1-9][0-9]*", link, re.IGNORECASE)
            or not (note.get("body") or "").strip()
        ):
            raise InvalidAgreement("Supply the latest operator approval comment on this PR")
        if not pull["merged"]:
            # Editing an older message cannot authorize a later revision. GitHub times have
            # second precision, so the order of a push and comment in the same second is unknown.
            if not pushed or (note.get("created_at") or "") <= pushed:
                raise InvalidAgreement("Verify the current branch push and obtain approval after it")
        # A later message might withdraw consent. Require a fresh approval even for ambiguous prose.
        if any(edited(c) > edited(note) for c in comments) or any(
            actor(r) == self.operator and (not edited(r) or edited(r) >= edited(note))
            for r in pull["reviews"]
        ):
            raise InvalidAgreement("Read the latest operator message and obtain fresh approval")
        return {"approval": link, "comment_digest": digest(note)}

    def _report_review(self, authors, repo, comments, report):
        url = report["html_url"]
        review = self._find_signed(
            authors,
            "Reviewer",
            repo,
            [
                i
                for i in comments
                if re.search(re.escape(url) + r"(?![0-9])", i.get("body") or "") and i["html_url"] != url
            ],
        )
        if edited(report) > edited(review):
            raise InvalidAgreement("The report changed after its review")

    def _report(self, row, issue, decision, *, automatic=False):
        repository = reference(self.cfg, issue["html_url"])[0]
        repo = repository["name"]
        comments = issue["comments_log"]
        url = row["links"].get("report")
        report = next((i for i in comments if url and i["html_url"] == url), None)
        if not report:
            raise InvalidAgreement("Supply the permalink to the report published on this issue")
        proof = {"url": url, "digest": digest(report)}
        if decision and edited(decision) and edited(report) > edited(decision):
            raise InvalidAgreement("The report changed after the operator's agreement")
        if cards.tracking(row):
            with self.store.transaction(read=True) as tx:
                expected = cards.plan(tx, row)
                actual = tx.option("review-" + row["id"], {})
            self._signed(row, "Reviewer", repo, [report])
            if not roadmap.matches_review(actual, report, expected):
                raise InvalidAgreement("The independent review changed. Request another review.")
            if decision:
                if edited(decision) < edited(report) or comments.index(decision) <= comments.index(report):
                    raise InvalidAgreement(
                        "Obtain a fresh independent review and explicit operator agreement."
                    )
                if any(
                    actor(c) == self.operator and edited(c) >= edited(decision)
                    for c in comments[comments.index(decision) + 1 :]
                ):
                    raise InvalidAgreement("Read the latest operator comment before closing.")
            closure = roadmap.closure(issue, report, self.operator)
            if decision and closure and closure.get("reason"):
                app = selected_app(self.cfg, repository, "GitHubManager")
                closer = (issue.get("closed_by") or {}).get("login") or ""
                recovering = (
                    row["acceptance"]
                    and issue.get("state_reason") == "completed"
                    and closer.casefold() == app["slug"].casefold() + "[bot]"
                )
                strict = automatic or "operator_activity" in (row["acceptance"] or {})
                if not recovering and not roadmap.after_closure(issue, decision, strict=strict):
                    raise InvalidAgreement("Obtain a fresh operator reply after the umbrella closure.")
            if not decision:
                if not closure:
                    raise InvalidAgreement(
                        "The operator must close the umbrella as completed or approve it in a comment."
                    )
                if closure.get("reason"):
                    raise InvalidAgreement(
                        closure["reason"] + " Obtain a fresh operator approval comment without reopening."
                    )
            completed = bool(closure and "reason" not in closure)
            plan = roadmap.check(self, row, issue, expected, completed=completed)
            proof["plan"] = plan["candidate"]
            if completed:
                proof["closure"] = closure
        if row["acceptance"]:
            previous = row["acceptance"].get("report")
            # A later closure can supplement a verified comment. All previously
            # accepted fields, including any earlier closure, must still match.
            if decision and "closure" in proof and previous and "closure" not in previous:
                previous = {**previous, "closure": proof["closure"]}
            if previous != proof:
                raise InvalidAgreement("The accepted report changed")
        if cards.tracking(row):
            return proof
        if self._assigned(row, "develop") or self._authors(row, "Developer"):
            self._signed(row, "Developer", repo, [report])
        if self._assigned(row, "review") or self._authors(row, "Reviewer"):
            self._report_review(self._authors(row, "Reviewer"), repo, comments, report)
        return proof

    def _decision(self, issue, comment):
        if not comment:
            return None
        return evidence(issue["comments_log"], comment, self.operator)

    def _approval(self, pull, decision, *, head=None):
        relevant = [
            r
            for r in pull["reviews"]
            if actor(r) == self.operator and r["state"] in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}
        ]
        if decision:
            if edited(decision) and (pull.get("created_at") or "") > edited(decision):
                raise InvalidAgreement("This delivery was created after the operator's agreement")
            if (
                relevant
                and relevant[-1]["state"] == "CHANGES_REQUESTED"
                and edited(relevant[-1]) >= edited(decision)
            ):
                raise InvalidAgreement("The operator requested changes after the issue comment")
            return decision["html_url"]
        if (
            not relevant
            or relevant[-1]["state"] != "APPROVED"
            or relevant[-1]["commit_id"] != (head or pull["head"]["sha"])
        ):
            raise InvalidAgreement("Each delivery needs the operator's approval on its current head")
        return relevant[-1]["html_url"]

    def _scope_guard(self, tx, row):
        current = tx.card(row["id"], self.project)
        self.check_settings(tx, current)
        project = tx.project(self.project)
        if (
            current != row
            or current["hold"]
            or project["paused"]
            or tx.one("SELECT 1 FROM runs WHERE card=? AND handled=0", row["id"])
            or roadmap.branches(project["config"]) != roadmap.branches(self.cfg)
        ):
            raise StaleVerification("Card changed during scope verification")
        return current

    def _scope_attempts(self, issue, source, note):
        """Only unedited, standalone scope replies can be superseded. Preserve every other instruction."""
        prefix = f"Galère approve scope {source} "
        attempts = []
        prior = []
        for message in issue["comments_log"]:
            if actor(message) == self.operator and (
                re.fullmatch(re.escape(source) + r"#issuecomment-[1-9][0-9]*", message["html_url"], re.I)
                and message.get("created_at")
                and edited(message) == message["created_at"]
                and re.fullmatch(re.escape(prefix) + r"[0-9a-f]{63,65}\.?", message.get("body") or "")
            ):
                attempts.append(message)
            else:
                prior.append(message)
        if note:
            if not attempts or attempts.pop() is not note:
                raise InvalidAgreement("Obtain a new operator reply for the current scope.")
        return dict(issue, comments_log=prior), attempts

    def _renew_scope(self, row, comment):
        """Supplement an older agreement only with an explicit, independently verified reply."""
        source = row["source"]
        issue = self.gh.issue(source, verify_counts=True)
        proof = copy.deepcopy(row["acceptance"])
        proof.setdefault("task_revision", roadmap.scope_revision(issue))
        candidate = dict(row, acceptance=proof)
        if row["links"].get("task") != source or not proof.get("operator_activity"):
            raise InvalidAgreement("Missing original task agreement. Request fresh approval.")
        note = self._decision(issue, comment)
        prior, attempts = self._scope_attempts(issue, source, note)
        self._approved_pulls(candidate, prior, renew=True)
        if attempts:
            proof["superseded"] = [[n["html_url"], digest(n), edited(n)] for n in attempts]
        fingerprint = roadmap.fingerprint(row["id"], row["generation"], source, proof)
        reply = f"Galère approve scope {source} {fingerprint}"
        if not note:
            return dict(reply=reply, pulls=proof["pulls"], superseded=[n["html_url"] for n in attempts])
        if note["body"] != reply:
            raise InvalidAgreement("Check the discussion and request the current scope reply again.")
        proof.update(scope_comment=comment, operator_activity=self._operator_activity(issue))
        with self.store.transaction("GitHubManager") as tx:
            current = self._scope_guard(tx, row)
            cards.change(tx, current, acceptance=proof)
            tx.event("approval.scope", self.project, card=row["id"], comment=comment, fingerprint=fingerprint)
        return proof

    def confirm(self, data, *, automatic=None):
        with self.store.transaction(read=True) as tx:
            row = tx.card(data["card"], self.project)
            if not row["snapshot"]:
                current = tx.project(self.project)
                revision = current["revision"]
                row["preview"] = cards.live_position(row, current["config"])
        if (
            automatic is None
            and missing_scope(row["acceptance"] or {})
            and row["phase"] in {"delivery", "blocked", "verify"}
            and cards.current(row).get("operation") in {"merge", "close"}
        ):
            if data.get("renew_review") is True:
                if data.get("comment"):
                    raise Error("Request the independent review separately from operator confirmation.")
                if (
                    row["links"].get("task") != row["source"]
                    or set(deliveries(self.cfg, row["links"])) != row["acceptance"]["pulls"].keys()
                ):
                    raise Error("The delivery set or task changed after approval.")
                with self.store.transaction("GitHubManager") as tx:
                    current = self._scope_guard(tx, row)
                    scheduler.request_scope_review(tx, current)
                return dict(status="review")
            return self._renew_scope(row, data.get("comment"))
        if data.get("renew_review"):
            raise Error("Only an older approval missing scope can request this review.")
        if row["phase"] not in {"approval", "report_decision"}:
            raise Error("Wait for the independent review")
        issue = self.gh.issue(row["source"], verify_counts=True)
        urls = deliveries(self.cfg, row["links"])
        self._scope(row, issue, urls)
        direct, recovered = self._check_restart_scope(row["id"], row["generation"], urls)
        comment, selected = approval_links(urls, data.get("comment"))
        decision = self._decision(issue, comment)
        accepted = {"comment": comment, "operator": self.operator, "pulls": {}}
        if decision:
            accepted["digest"] = digest(decision)
        if row["phase"] == "report_decision":
            accepted = reports.decision(self, row, issue, data.get("comment"))
        elif not urls:
            if not cards.tracking(row) and self._authors(row, "Developer"):
                raise Error("Wait for the Architect to propose a plan for this report.")
            if not decision and not cards.tracking(row):
                raise Error("A report needs the operator's agreement on the issue")
            accepted["report"] = self._report(row, issue, decision, automatic=bool(automatic))
        if row["phase"] == "approval" and issue.get("state_reason") == "reopened":
            accepted["reopened"] = True
        if urls:
            accepted["task_revision"] = roadmap.scope_revision(issue)
        if urls or (automatic and cards.tracking(row)):
            accepted["operator_activity"] = self._operator_activity(issue)
        for url in urls:
            repo, _, _ = reference(self.cfg, url)
            pull = self._review_pull(url, recovered)
            if not linked(pull["body"], row["source"]) or pull["state"] != "open" or pull.get("draft"):
                raise Error("Each delivery must be an open, ready PR referencing the same task URL")
            pushed = self.gh.head_pushed_at(pull)
            proof = self._delivery_evidence(row, url, pull, decision, selected.get(url), direct, pushed)
            proof.update(author=actor(pull), description=roadmap.scope_revision(pull))
            if pushed:
                proof["pushed_at"] = pushed
            if automatic:
                receipt = automatic.case["review"][url]
                if (
                    receipt["task_revision"] != accepted["task_revision"]
                    or receipt["head"] != pull["head"]["sha"]
                    or receipt["description"] != proof["description"]
                    or receipt["author"] != proof["author"]
                    or automatic.case["pulls"][url]["pushed_at"] != pushed
                    or receipt["base"] != pull["base"]["ref"]
                    or automatic.case["pulls"][url]["operator_activity"] != self._operator_activity(pull)
                ):
                    raise InvalidAgreement("The reviewed delivery changed.")
                proof.update(
                    review=receipt["review"],
                    review_digest=receipt["review_digest"],
                    developer=self.developer_reference(row, pull, receipt["developer"]),
                )
            if conflict := conflicts.check(self, row["id"], url, pull):
                if automatic:
                    automatic.recheck(self, row)
                conflicts.revise(self, row, conflict, automatic=automatic)
                if automatic:
                    return
                raise InvalidAgreement(conflict["reason"])
            accepted["pulls"][url] = {
                "head": pull["head"]["sha"],
                **proof,
                "operator_activity": self._operator_activity(pull),
                "target": repo["branch"],
                **({"stack_base": pull["base"]["ref"]} if pull["base"]["ref"] != repo["branch"] else {}),
            }
        if automatic:
            automatic.recheck(self, row)
        with self.store.transaction("GitHubManager") as tx:
            current = tx.card(row["id"], self.project)
            if automatic:
                automatic.guard(tx, current)
            self.check_settings(tx, row)
            if (
                current["generation"] != row["generation"]
                or current["links"] != row["links"]
                or current["snapshot"] != row["snapshot"]
                or (
                    not row["snapshot"]
                    and (
                        current["selection"] != row["selection"]
                        or tx.project(self.project)["revision"] != revision
                    )
                )
            ):
                raise Error("Card changed during verification")
            cards.command(
                tx, self.project, row["id"], "accept", {"evidence": accepted, "delivery": bool(urls)}
            )
        return accepted

    @staticmethod
    def _scope(row, issue, urls):
        if UMBRELLA in labels(issue) and not cards.tracking(row):
            raise InvalidAgreement("Track this umbrella as a plan before approving or closing it.")
        if cards.tracking(row) and urls:
            raise InvalidAgreement("An umbrella requires independent verification of the integrated project.")

    def _agreement(self, row, issue, *, renew=False):
        proof = row["acceptance"]
        if not renew and missing_scope(proof):
            raise Error("Missing approved scope. Use confirm to request a fresh operator scope reply.")
        if proof.get("operator") != self.operator:
            raise InvalidAgreement("The configured operator has changed")
        if "task_revision" in proof and proof["task_revision"] != roadmap.scope_revision(issue):
            raise InvalidAgreement("The approved task changed.")
        if ("operator_activity" in proof or "conflict_review" in proof) and proof.get(
            "operator_activity"
        ) != self._operator_activity(issue):
            raise InvalidAgreement("Operator input changed after the original approval.")
        decision = self._decision(issue, proof.get("comment"))
        if decision and digest(decision) != proof["digest"]:
            raise InvalidAgreement("The operator's agreement changed")
        return decision

    def _verify_retained(self, row, url, pull, record, decision, reviewer=None):
        """The operator covered the original head. A fresh review covers this exact correction."""
        if "comment_digest" in record:
            # The original push was checked at confirmation. Its comment must still be intact.
            note = evidence(pull["comments_log"], record["approval"], self.operator)
            if actor(pull) != self.operator or digest(note) != record["comment_digest"]:
                raise InvalidAgreement("The original operator approval comment changed.")
        elif self._approval(pull, decision, head=record["approved_head"]) != record["approval"]:
            raise InvalidAgreement("The original approval changed.")
        repo = reference(self.cfg, url)[0]["name"]
        notes = pull["comments_log"] + pull["reviews"]
        self._signed(row, "Developer", repo, [pull, *notes])
        existing = self._excluded_publications(row["id"], row["generation"])
        # Earlier resolutions predate this round's freshness boundary. Check
        # their pinned publications independently of the new signed assessment.
        authors = self._authors(row, "Reviewer")
        for prior in record.get("prior_reviews", []):
            previous = dict(pull, head=dict(sha=prior["head"]))
            self._verify_signed_review(authors, url, previous, notes, prior, historical=True)
        self._verify_signed_review(
            [reviewer["config"]] if reviewer else authors,
            url,
            pull,
            new_publications(notes, existing),
            record,
        )

    def _verify_signed_review(self, authors, url, pull, notes, record, *, historical=False):
        independent = [n for n in notes if actor(n) != self.operator]
        signed = [
            n
            for n in independent
            if n.get("html_url") == record["review"] and digest(n) == record["review_digest"]
        ]
        saved, proof = self._find_review(authors, url, pull, signed)
        if proof["head"] != record["head"]:
            raise InvalidAgreement("The independently reviewed revision changed.")
        if historical:
            return

        def formal_approval(note, reviewer):
            return note.get("state") == "APPROVED" and note["body"].strip() == reviewer["signature"]

        def order(entry):
            note, reviewer = entry
            accepts = note == saved or formal_approval(note, reviewer)
            if accepts:
                # A cosmetic edit cannot move an acceptance past later feedback.
                return (note.get("submitted_at") or note.get("created_at") or "", False)
            at = edited(note)
            # GitHub timestamps have second precision. Feedback takes precedence at a known tie.
            return (at, bool(at))

        reviews = self._signed_reviews(authors, url, pull, independent)
        for note, reviewer in sorted(reviews, key=order, reverse=True):
            if note == saved:
                return
            try:
                current = publications.review_reference(self.cfg, pull, note, reviewer)
            except Error:
                break
            if formal_approval(note, reviewer):
                return
            # Repeating the accepted text adds no decision. Keep looking for
            # intervening feedback that needs a fresh accepted review.
            if actor(note) != actor(saved) or current["review_digest"] != proof["review_digest"]:
                break
        raise InvalidAgreement("Check the newer signed Reviewer feedback before continuing.")

    def preflight(self, row, *, review=None, retained_drafts=False):
        """Return the exact live PRs covered by the current operator agreement."""
        issue = self.gh.issue(row["source"], verify_counts=True)
        return self._approved_pulls(row, issue, review=review, retained_drafts=retained_drafts)

    def verify_ci_blocked_stack(self, row, *, observed=None, child=None):
        """Recheck holds, review and scope without requiring a successful CI read."""
        approval = row["acceptance"]
        if (
            not approval.get("pulls")
            or "operator_activity" not in approval
            or any("review" not in p or "operator_activity" not in p for p in approval["pulls"].values())
        ):
            raise InvalidAgreement("Check the prerequisite's independent review and approved scope.")
        if child and child["source"]:
            discussions = [self.gh.issue(child["source"], verify_counts=True)]
            discussions.extend(
                self.gh.pull(url, verify_counts=True) for url in deliveries(self.cfg, child["links"])
            )
            for discussion in discussions:
                if stop := publications.operator_stop(discussion, self.operator):
                    raise InvalidAgreement("Resolve the operator work stop at " + stop)
        issue = (
            observed["issue"] if observed is not None else self.gh.issue(row["source"], verify_counts=True)
        )
        pulls = self._approved_pulls(row, issue, observed=observed["pulls"] if observed is not None else None)
        for discussion in (issue, *pulls.values()):
            if stop := publications.operator_stop(discussion, self.operator):
                raise InvalidAgreement("Resolve the prerequisite work stop at " + stop)

    def _approved_pulls(self, row, issue, *, review=None, renew=False, retained_drafts=False, observed=None):
        pulls = {}
        try:
            reference(self.cfg, row["source"], "issues")
            urls = deliveries(self.cfg, row["links"])
        except Error as exc:
            raise InvalidAgreement("A delivery repository is no longer configured.") from exc
        if set(urls) != row["acceptance"]["pulls"].keys():
            raise InvalidAgreement("The delivery set changed after approval.")
        if observed is not None and observed.keys() != set(urls):
            raise InvalidAgreement("Check all approved deliveries.")
        dispatched = review["context"] if review and not review["handled"] else None
        direct, recovered = self._check_restart_scope(row["id"], row["generation"], urls, review=dispatched)
        if issue["state"] != "open" and not (renew and row["phase"] == "verify"):
            raise InvalidAgreement("The approved task is no longer open.")
        self._scope(row, issue, urls)
        decision = self._agreement(row, issue, renew=renew)
        for url, record in row["acceptance"]["pulls"].items():
            repo, _, _ = reference(self.cfg, url)
            pull = pulls[url] = self._review_pull(url, recovered, observed=observed)
            if not linked(pull["body"], row["source"]) or record["target"] != repo["branch"]:
                raise InvalidAgreement("Delivery scope or target changed")
            if pull["base"]["ref"] not in {record["target"], record.get("stack_base")}:
                raise InvalidAgreement("The PR base changed after approval.")
            if pull["merged"]:
                if review:
                    raise InvalidAgreement("The delivery already landed during review.")
                # An interrupted publication may already have landed part of the change.
                if pull["head"]["sha"] != record["head"]:
                    raise InvalidAgreement("A different revision was merged.")
                if pull["base"]["ref"] != record["target"]:
                    raise InvalidAgreement("Partial delivery landed on the wrong branch")
            elif pull["head"]["sha"] != record["head"] or pull["state"] != "open":
                raise InvalidAgreement("Delivery changed while waiting for integration")
            elif pull.get("draft"):
                # A reviewed trivial resolution can retain approval and skip the
                # operator wait. Only the exact republished draft is eligible.
                with self.store.transaction(read=True) as tx:
                    receipt = self.delivery_run(tx, row["id"], row["generation"]).get("metrics", {})
                if (
                    not (review or retained_drafts)
                    or "approved_head" not in record
                    or url not in receipt.get("drafts", [])
                    or receipt.get("delivery_heads", {}).get(url) != record["head"]
                ):
                    raise InvalidAgreement("Delivery changed while waiting for integration")
            if renew:
                self._supplement_record(row, url, pull, record)
            self._verify_delivery(
                row, url, pull, record, decision, direct, reviewer=review, observed=observed is not None
            )
        return pulls

    def _supplement_record(self, row, url, pull, record):
        """Build a proposed scope without replacing any evidence the old version retained."""
        if not record.get("operator_activity"):
            raise InvalidAgreement("Missing original PR activity. Request fresh approval.")
        record.setdefault("description", roadmap.scope_revision(pull))
        record.setdefault("author", actor(pull))
        if not pull["merged"] and "pushed_at" not in record:
            record["pushed_at"] = self.gh.head_pushed_at(pull)
        if "review" not in record and (self._assigned(row, "review") or self._authors(row, "Reviewer")):
            with self.store.transaction(read=True) as tx:
                result = cards.latest_publication(tx, row["id"], row["generation"])
            receipt = result.get("review_evidence", {}).get(url)
            if not receipt or receipt["head"] != record["head"]:
                raise Error("Missing independent review evidence. Call confirm with renew_review=true.")
            record.update(review=receipt["review"], review_digest=receipt["review_digest"])

    def close(self, data):
        with self.store.transaction(read=True) as tx:
            card = tx.card_id(data["card"])
        heads = {}
        problems = issue_dependencies.refresh(self, card, heads=heads)
        with self.store.transaction(read=True) as tx:
            row = cards.board(tx, self.project).get(card)
            if row and row["waiting"]:
                failed = problems.get((card, row["generation"]), {})
                if any(failed.get(url) == "retry" for url in row["waiting"]):
                    raise Unavailable("GitHub could not confirm a prerequisite. Retry verification.")
            if (
                not row
                or row["phase"] != "verify"
                or row["run"]
                or row["hold"]
                or row["waiting"]
                or not row["acceptance"]
                or cards.reporting(row)
            ):
                raise Error("Finish the approved pipeline and its prerequisites first")
        operation = cards.current(row).get("operation")
        if operation != "close":
            raise Error("Wait for the configured close operation.")
        if row["unfinished"]:
            self._outcome(
                row,
                "stale",
                "A required task is still outstanding.",
            )
            raise Error("Wait for outstanding work before closing this objective.")
        try:
            issue, report = self._verify_landing(row, heads)
        except (InvalidAgreement, roadmap.Reassess) as exc:
            self._outcome(row, "stale", str(exc))
            raise
        if not issue:
            self._outcome(row, "pending", "Every accepted PR must land on its configured target.")
            raise Error("Every accepted PR must land on its configured target")
        return self._finish(row, issue, report, heads)

    def _finish(self, row, issue, report, heads):
        """Reserve one close request per generation. Recover by observing GitHub after interruption."""
        # A push during verification invalidates earlier ancestry checks, including
        # those for external prerequisites. Retry before reserving a close request.
        for repo in self.cfg["resources"]:
            name = repo["name"]
            if name in heads and self.gh.target(repo) != heads[name]:
                raise Unavailable("A target changed during verification. Check the merge history again.")
        key = "close-request-" + row["id"]

        def discussion(record):
            return [(c["html_url"], actor(c), edited(c), digest(c)) for c in record["comments_log"]]

        def check_source(current):
            if (
                current.get("html_url") != issue["html_url"]
                or discussion(current) != discussion(issue)
                or current.get("body") != issue.get("body")
                or current.get("title") != issue.get("title")
                or labels(current) != labels(issue)
            ):
                raise InvalidAgreement("The task changed during closure. Check the current discussion.")

        def reserve(current):
            check_source(current)
            if current["state"] != "open" or current.get("state_reason") != issue.get("state_reason"):
                raise InvalidAgreement("The task state changed before closure.")
            with self.store.transaction("GitHubManager") as tx:
                self._check_closing(tx, row)
                if tx.option(key) == row["generation"]:
                    raise InvalidAgreement(
                        "A close was already requested and the issue is open. Check for a reopen."
                    )
                tx.set_option(key, row["generation"])

        if issue["state"] == "closed":
            # A previous request may have landed. Never send a PATCH during recovery,
            # even if the issue was reopened while verifying the deliveries.
            closed = self.gh.issue(row["source"], verify_counts=True)
            if (
                closed["state"] != "closed"
                or closed.get("closed_at") != issue.get("closed_at")
                or closed.get("state_reason") != issue.get("state_reason")
                or (closed.get("closed_by") or {}).get("login") != (issue.get("closed_by") or {}).get("login")
            ):
                raise InvalidAgreement("The verified issue closure changed.")
        else:
            closed = self.gh.close(row["source"], before_write=reserve)
            if closed.get("state_reason") == "not_planned":
                raise InvalidAgreement("The issue was closed as not planned.")
        check_source(closed)
        with self.store.transaction("GitHubManager") as tx:
            latest = self._check_closing(tx, row)
            if report and report != row["acceptance"]["report"]:
                cards.change(tx, latest, acceptance={**row["acceptance"], "report": report})
            tx.execute("DELETE FROM options WHERE name=?", key)
            return cards.command(tx, self.project, row["id"], "close")

    def _verify_delivery(self, row, url, pull, record, decision, direct, *, reviewer=None, observed=False):
        """Use the same consent and publication checks at queue preflight and landing."""
        if "developer" in record:
            self.developer_reference(row, pull, record["developer"])
        pushed = None
        if not pull["merged"] and ("pushed_at" in record or "comment_digest" in record):
            pushed = pull["pushed_at"] if observed else self.gh.head_pushed_at(pull)
        if "approved_head" in record:
            self._verify_retained(row, url, pull, record, decision, reviewer)
        else:
            comment = record["approval"] if "comment_digest" in record else None
            proof = self._delivery_evidence(row, url, pull, decision, comment, direct, pushed)
            if not decision and "comment_digest" not in record:
                review = evidence(pull["reviews"], record["approval"], self.operator)
                if review["state"] != "APPROVED":
                    raise InvalidAgreement("Approval was withdrawn")
                if review["commit_id"] != record["head"]:
                    raise InvalidAgreement("The recorded approval refers to an unrelated revision")
            if not proof.items() <= record.items():
                raise InvalidAgreement("The recorded approval or independent review changed")
        if roadmap.scope_revision(pull) != record.get("description"):
            raise InvalidAgreement("The reviewed PR title or description changed.")
        if "author" in record and actor(pull) != record["author"]:
            raise InvalidAgreement("The PR author changed.")
        if not pull["merged"] and "pushed_at" in record and pushed != record["pushed_at"]:
            raise InvalidAgreement("The approved branch push changed.")
        # Legacy queue entries can predate activity receipts. Landing and conflict
        # retention have always required the original operator activity.
        if "operator_activity" in record or "approved_head" in record or row["phase"] == "verify":
            if record.get("operator_activity") != self._operator_activity(pull):
                raise InvalidAgreement("Operator input changed on the delivery after approval.")

    def _verify_landing(self, row, heads, case=None):
        issue = case["issue"] if case else self.gh.issue(row["source"], verify_counts=True)
        approval = row["acceptance"]
        self._scope(row, issue, approval["pulls"])
        if issue.get("state_reason") == "reopened" and not approval.get("reopened"):
            raise InvalidAgreement("The task was reopened after approval.")
        if issue.get("state_reason") == "not_planned" and not cards.tracking(row):
            raise InvalidAgreement("The issue was closed as not planned.")
        if issue["state"] == "open":
            with self.store.transaction(read=True) as tx:
                if tx.option("close-request-" + row["id"]) == row["generation"]:
                    raise InvalidAgreement("The task is open after a previous close request.")
        decision = self._agreement(row, issue)
        report = self._report(row, issue, decision) if "report" in approval else None
        if not approval["pulls"]:
            if not report:
                raise InvalidAgreement("Missing delivery or report evidence.")
            return issue, report
        urls = deliveries(self.cfg, row["links"])
        if set(urls) != approval["pulls"].keys() or row["links"].get("task") != row["source"]:
            raise InvalidAgreement("The delivery set or task changed after approval.")
        direct, _ = self._check_restart_scope(row["id"], row["generation"], urls)
        with self.store.transaction(read=True) as tx:
            receipts = tx.all(
                """SELECT e.details FROM events e JOIN runs r ON r.id=e.run
                   WHERE e.card=? AND r.generation=? AND e.kind='merge.landed' ORDER BY e.seq""",
                row["id"],
                row["generation"],
            )
        landed = {r["details"]["url"]: r["details"]["commit"] for r in receipts}
        pending = False
        for url, record in approval["pulls"].items():
            repo = reference(self.cfg, url, "pull")[0]
            pull = case["pulls"][url] if case else self.gh.pull(url, verify_counts=True)
            if record["target"] != repo["branch"] or not linked(pull["body"], row["source"]):
                raise InvalidAgreement("Delivery scope or target changed")
            if pull["head"]["sha"] != record["head"]:
                raise InvalidAgreement("The merged revision differs from the approved delivery.")
            self._verify_delivery(row, url, pull, record, decision, direct, observed=case is not None)
            base = pull["base"]["ref"]
            if not pull["merged"]:
                if (
                    pull["state"] != "open"
                    or pull.get("draft")
                    or base not in {record["target"], record.get("stack_base")}
                ):
                    raise InvalidAgreement("The pending delivery changed after approval.")
                pending = True
                continue
            if base != record["target"]:
                raise InvalidAgreement("Every accepted PR must land on its configured target")
            if pull["state"] != "closed" or not (commit := pull.get("merge_commit_sha")):
                raise Unavailable("Waiting for confirmation of the merge commit.")
            if url in landed and landed[url] != commit:
                raise InvalidAgreement("The merge commit differs from the queue receipt.")
            present = pull["integrated"] if case else integrated(self.gh, repo, commit, heads)
            if not present:
                raise InvalidAgreement("The approved merge is no longer on the configured target.")
        if approval.get("operator_activity") != self._operator_activity(issue):
            raise InvalidAgreement("Operator input changed on the task after approval.")
        return (None, None) if pending else (issue, report)

    def _outcome(self, row, result, reason=""):
        def apply(checked):
            with self.store.transaction("GitHubManager") as tx:
                latest = self._check_closing(tx, row)
                dest = flow.destination(latest["snapshot"], result)
                decision = scheduler.before_approval(tx, self.store, latest, dest, checked, reason)
                if decision is not True:
                    return decision
                cards.advance(tx, latest, result, reason=reason)
                return latest

        return scheduler.checked_transition(self.store, self.apps, apply, github=self.gh)

    def _check_closing(self, tx, row):
        self.check_settings(tx, row)
        latest = cards.board(tx, self.project).get(row["id"])
        project = tx.project(self.project)
        if "scan" in row:
            from . import host, intake

            revision, pause = row["scan"]
            if (
                project["revision"] != revision
                or intake.pause_marker(tx, self.project) != pause
                or tx.option("cron", {}).get("enabled") is False
                or host.paused(self.store)
            ):
                raise StaleVerification("Intake interrupted during verification")
        if (
            project["paused"]
            or not latest
            or latest["run"]
            or latest["unfinished"] != row["unfinished"]
            or latest.get("plan") != row.get("plan")
            or latest["issue_dependencies"] != row["issue_dependencies"]
            or latest["dependencies"] != row["dependencies"]
            or latest["require_closed"] != row["require_closed"]
            or latest["links"] != row["links"]
            or latest["source"] != row["source"]
            or latest["phase"] != "verify"
            or latest["hold"]
            or latest["waiting"]
            or latest["generation"] != row["generation"]
            or latest["snapshot"] != row["snapshot"]
            or latest["acceptance"] != row["acceptance"]
        ):
            raise StaleVerification("Card changed during verification")
        return latest
