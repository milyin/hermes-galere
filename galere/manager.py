"""GitHub Manager tools. Semantic judgments come from Staff, facts from GitHub."""

from __future__ import annotations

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
from .config import UMBRELLA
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
            (cards.tracking(row) or cards.current(row).get("wait") == "delivery" or row["phase"] == "verify")
            and roadmap.branches(config) != roadmap.branches(self.cfg)
        ):
            raise Error("Project settings changed during verification. Retry with the current settings.")

    def pending_decision(self, tx, row, *, ci=False):
        """Revalidate a live delivery decision under the write lock before acting on GitHub evidence."""
        project = tx.project(self.project)
        current = tx.card(row["id"], self.project)
        self.check_settings(tx, current)
        if (
            project["paused"]
            or (
                ci
                and grant_groups(project["config"], "GitHubManager")
                != grant_groups(self.cfg, "GitHubManager")
            )
            or current["hold"]
            or current["phase"] != "approval"
            or cards.current(current).get("wait") != "delivery"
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
            if (
                row["phase"] != "approval"
                or not row["source"]
                or row["hold"]
                or row["run"]
                or cards.current(row).get("wait") != "delivery"
            ):
                continue
            check()
            try:
                conflict, pulls = conflicts.find(self, row["id"], row["source"], row["links"])
                if conflict:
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
            receipt = delivery.get("metrics", {})
            heads = receipt.get("delivery_heads", {})
            expected = latest.get("reviewed_heads", latest.get("delivery_heads"))
            if heads == expected and heads.keys() == pulls.keys():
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
                            p["state"] != "open"
                            or p["head"]["sha"] != heads[u]
                            or not linked(p.get("body"), row["source"])
                            for u, p in fresh.items()
                        ):
                            break
                        with self.store.transaction(read=True) as tx:
                            self.pending_decision(tx, row, ci=True)
                        pulls.update(fresh)
                        if fresh[url].get("draft") and self.published_by_bot(delivery, url, fresh[url]):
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

    def feedback(self, data):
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
    def _find_signed(authors, role, repo, items):
        for item in sorted(items, key=edited, reverse=True):
            if item.get("state") in {"CHANGES_REQUESTED", "DISMISSED", "PENDING"}:
                continue
            if any(signed_by(item, cfg, repo) for cfg in authors):
                return item
        raise InvalidAgreement(f"A signed {role} publication for this deliverable is missing")

    def _find_review(self, authors, url, pull, notes):
        """Use GitHub's review commit or the signed comment's designated head line."""
        if (pull.get("html_url") or "").casefold() != url.casefold():
            raise InvalidAgreement("The reviewed delivery changed.")
        repo = reference(self.cfg, url, "pull")[0]["name"]
        # Do not fall back to an older matching review when the latest signed
        # publication identifies a different revision. GitHub lists oldest first.
        for note in sorted(reversed(notes), key=edited, reverse=True):
            author = next((cfg for cfg in authors if signed_by(note, cfg, repo)), None)
            if author:
                try:
                    return publications.review_reference(self.cfg, pull, note, author)
                except Error:
                    break
        raise InvalidAgreement("A signed Reviewer publication for this deliverable is missing")

    def check_delivery(self, run, links):
        """Record the signed heads and any consent that predates an unreviewed correction."""
        heads, stack_bases = {}, {}
        drafts = []
        ready = []
        notes = []
        for url in deliveries(self.cfg, links):
            pull = self.gh.pull(url)
            heads[url] = pull["head"]["sha"]
            notes.extend(pull["comments_log"] + pull["reviews"])
            resource = reference(self.cfg, url, "pull")[0]
            repo = resource["name"]
            base = (pull.get("base") or {}).get("ref")
            if base and base != resource["branch"]:
                stack_bases[url] = base
            if not linked(pull["body"], run["context"]["source"]):
                raise Error("Link the original task from each pull request.")
            try:
                self._find_signed([run["config"]], "Developer", repo, [pull, *pull["comments_log"]])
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
        receipt = {"delivery_heads": heads}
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

    def before_review(self, run):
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
        for url in pending:
            pull = self.gh.pull(url)
            heads[url] = pull["head"]["sha"]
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
                tx.set_option(key, {**prior, "heads": heads})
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
        """Check the exact PR set and return the publication receipt for direct rework."""
        with self.store.transaction(read=True) as tx:
            baseline = tx.option("restart-publications-" + card, {})
            if generation == 1 and not baseline:
                return
            # A verified report supersedes a PR review. Editing links alone cannot do so.
            receipt = cards.latest_publication(tx, card, generation)
        if not urls and not receipt.get("reviewed_pulls") and "prior_consent" not in receipt:
            return
        if review is not None:
            # A previous attempt may have seen more PRs than this Reviewer received.
            dispatched = deliveries(self.cfg, review.get("restart_review", review["links"]))
            expected = receipt.get("delivery_heads", receipt.get("reviewed_pulls", dispatched))
            if set(urls) != set(dispatched):
                raise Error("Return only the dispatched PRs or decline to request a new publication.")
        elif "prior_consent" in receipt and receipt.get("published") == "delivery":
            if set(urls) != set(receipt["delivery_heads"]):
                raise InvalidAgreement("The delivery set changed. Request a fresh Developer publication.")
            return receipt
        elif not baseline and receipt.get("published") != "review":
            # A custom pipeline may have no independent PR review.
            return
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

    def check_review(self, run, links):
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
        if run["context"].get("fresh_review"):
            try:
                self._check_restart_scope(run["card"], run["generation"], urls, review=run["context"])
            except InvalidAgreement as exc:
                raise Error(str(exc)) from exc
        existing = self._excluded_publications(run["card"], run["generation"])
        restarted = self.card(run["card"]) if "restart_review" in run["context"] else None
        reviews = {}
        for url in urls:
            pull = self.gh.pull(url)
            if not linked(pull["body"], run["context"]["source"]):
                raise Error("The reviewed delivery must reference the original issue.")
            try:
                notes = pull["comments_log"] + pull["reviews"]
                if restarted:
                    self._prior_delivery(restarted, url, pull, links, existing)
                reviews[url] = self._find_review(
                    [run["config"]], url, pull, new_publications(notes, existing)
                )
            except InvalidAgreement as exc:
                raise Error(str(exc)) from exc
        return reviews

    def _operator_activity(self, discussion):
        """Detect changed instructions even when the original approval still exists."""
        messages = [
            (n.get("html_url"), edited(n), digest(n), n.get("state"), n.get("commit_id"))
            for n in discussion["comments_log"] + discussion.get("reviews", [])
            if actor(n) == self.operator
        ]
        return hashlib.sha256(encode(messages).encode()).hexdigest()

    def _delivery_evidence(self, row, url, pull, decision, comment, direct=None, *, observed=False):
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
            proof = self._self_approval(row, url, pull, head, comment, existing, observed=observed)
        else:
            if (
                (existing is not None and not direct)
                or self._assigned(row, "review")
                or self._authors(row, "Reviewer")
            ):
                self._find_review(
                    self._authors(row, "Reviewer"), url, pull, new_publications(notes, existing)
                )
            proof = {"approval": self._approval(pull, decision)}
        if direct and proof["approval"] in direct["prior_consent"]:
            raise InvalidAgreement("Obtain fresh operator approval after rework.")
        if existing and proof["approval"] in existing:
            raise InvalidAgreement("Obtain a fresh review and operator approval after restart or rework.")
        return proof

    def _self_approval(self, row, url, pull, head, comment, existing, *, observed=False):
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
            pushed = pull["pushed_at"] if observed else self.gh.head_pushed_at(pull)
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
        independent = [n for n in pull["comments_log"] + pull["reviews"] if actor(n) != self.operator]
        review = self._find_review(
            self._authors(row, "Reviewer"), url, pull, new_publications(independent, existing)
        )
        if review["head"] != head:
            raise InvalidAgreement("The independently reviewed revision changed.")
        return dict(
            approval=link,
            comment_digest=digest(note),
            review=review["review"],
            review_digest=review["review_digest"],
        )

    def _verify_self_approval(self, row, url, pull, record):
        existing = self._excluded_publications(row["id"], row["generation"])
        current = self._self_approval(row, url, pull, record["head"], record["approval"], existing)
        if not current.items() <= record.items():
            raise InvalidAgreement("The recorded PR approval or independent review changed")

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

    def _report(self, row, issue, decision):
        repo = reference(self.cfg, issue["html_url"])[0]["name"]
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

    def confirm(self, data):
        with self.store.transaction(read=True) as tx:
            row = tx.card(data["card"], self.project)
            if not row["snapshot"]:
                current = tx.project(self.project)
                revision = current["revision"]
                row["preview"] = cards.live_position(row, current["config"])
        if row["phase"] not in {"approval", "report_decision"}:
            raise Error("Wait for the independent review")
        issue = self.gh.issue(row["source"])
        urls = deliveries(self.cfg, row["links"])
        self._scope(row, issue, urls)
        direct = self._check_restart_scope(row["id"], row["generation"], urls)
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
            accepted["report"] = self._report(row, issue, decision)
        if row["phase"] == "approval" and issue.get("state_reason") == "reopened":
            accepted["reopened"] = True
        if urls:
            accepted["operator_activity"] = self._operator_activity(issue)
        for url in urls:
            repo, _, _ = reference(self.cfg, url)
            pull = self.gh.pull(url)
            if not linked(pull["body"], row["source"]) or pull["state"] != "open" or pull.get("draft"):
                raise Error("Each delivery must be an open, ready PR referencing the same task URL")
            proof = self._delivery_evidence(row, url, pull, decision, selected.get(url), direct)
            if conflict := conflicts.check(self, row["id"], url, pull):
                conflicts.revise(self, row, conflict)
                raise InvalidAgreement(conflict["reason"])
            accepted["pulls"][url] = {
                "head": pull["head"]["sha"],
                **proof,
                "operator_activity": self._operator_activity(pull),
                "target": repo["branch"],
                **({"stack_base": pull["base"]["ref"]} if pull["base"]["ref"] != repo["branch"] else {}),
            }
        with self.store.transaction("GitHubManager") as tx:
            current = tx.card(row["id"], self.project)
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

    def _agreement(self, row, issue):
        proof = row["acceptance"]
        if proof.get("operator") != self.operator:
            raise InvalidAgreement("The configured operator has changed")
        if "conflict_review" in proof and proof.get("operator_activity") != self._operator_activity(issue):
            raise InvalidAgreement("Operator input changed after the original approval.")
        decision = self._decision(issue, proof.get("comment"))
        if decision and digest(decision) != proof["digest"]:
            raise InvalidAgreement("The operator's agreement changed")
        return decision

    def _verify_retained(self, row, url, pull, record, decision, reviewer=None):
        """The operator covered the original head. A fresh review covers this exact correction."""
        if record.get("operator_activity") != self._operator_activity(pull):
            raise InvalidAgreement("Operator input changed after the original approval.")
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
            self._verify_signed_review(authors, url, previous, notes, prior)
        self._verify_signed_review(
            [reviewer["config"]] if reviewer else authors,
            url,
            pull,
            new_publications(notes, existing),
            record,
        )

    def _verify_signed_review(self, authors, url, pull, notes, record):
        signed = [
            n
            for n in notes
            if n.get("html_url") == record["review"]
            and digest(n) == record["review_digest"]
            and actor(n) != self.operator
        ]
        if self._find_review(authors, url, pull, signed)["head"] != record["head"]:
            raise InvalidAgreement("The independently reviewed revision changed.")

    def preflight(self, row, *, review=None, retained_drafts=False):
        """Return the exact live PRs covered by the current operator agreement."""
        pulls = {}
        try:
            reference(self.cfg, row["source"], "issues")
            urls = deliveries(self.cfg, row["links"])
        except Error as exc:
            raise InvalidAgreement("A delivery repository is no longer configured.") from exc
        if set(urls) != row["acceptance"]["pulls"].keys():
            raise InvalidAgreement("The delivery set changed after approval.")
        dispatched = review["context"] if review and not review["handled"] else None
        direct = self._check_restart_scope(row["id"], row["generation"], urls, review=dispatched)
        issue = self.gh.issue(row["source"])
        self._scope(row, issue, urls)
        decision = self._agreement(row, issue)
        for url, record in row["acceptance"]["pulls"].items():
            repo, _, _ = reference(self.cfg, url)
            pull = pulls[url] = self.gh.pull(url)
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
                if "approved_head" in record:
                    self._verify_retained(row, url, pull, record, decision)
                elif "comment_digest" in record:
                    self._verify_self_approval(row, url, pull, record)
                elif self._approval(pull, decision) != record["approval"]:
                    raise InvalidAgreement("The original approval changed after partial delivery.")
                continue
            if pull["head"]["sha"] != record["head"] or pull["state"] != "open":
                raise InvalidAgreement("Delivery changed while waiting for integration")
            if pull.get("draft"):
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
            if "approved_head" in record:
                self._verify_retained(row, url, pull, record, decision, review)
                continue
            comment = record["approval"] if "comment_digest" in record else None
            proof = self._delivery_evidence(row, url, pull, decision, comment, direct)
            if not proof.items() <= record.items():
                raise InvalidAgreement("Approval changed while waiting for integration")
        return pulls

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

    def _landing_approval(self, row, url, pull, record, decision, direct, *, observed):
        """Check the original consent and signed publications, even after the PR has merged."""
        if "approved_head" in record:
            self._verify_retained(row, url, pull, record, decision)
        else:
            comment = record["approval"] if "comment_digest" in record else None
            proof = self._delivery_evidence(row, url, pull, decision, comment, direct, observed=observed)
            if not decision and "comment_digest" not in record:
                review = evidence(pull["reviews"], record["approval"], self.operator)
                if review["state"] != "APPROVED":
                    raise InvalidAgreement("Approval was withdrawn")
                if review["commit_id"] != record["head"]:
                    raise InvalidAgreement("The recorded approval refers to an unrelated revision")
            if not proof.items() <= record.items():
                raise InvalidAgreement("The recorded approval or independent review changed")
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
        direct = self._check_restart_scope(row["id"], row["generation"], urls)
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
            self._landing_approval(row, url, pull, record, decision, direct, observed=case is not None)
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
