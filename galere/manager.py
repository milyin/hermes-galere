"""GitHub Manager tools. Semantic judgments come from Staff, facts from GitHub."""

from __future__ import annotations

import re

from . import cards, reports, roadmap, steps
from . import pipelines as flow
from .config import UMBRELLA
from .github import (
    InvalidAgreement,
    actor,
    canonical,
    deliveries,
    digest,
    edited,
    labels,
    pull_links,
    reference,
    signed_by,
)
from .store import Error

URLS = re.compile(r"https://github\.com/[\w-]+/[\w.-]+/(?:issues|pull)/[1-9]\d*")


def message(item):
    return dict(
        author=actor(item),
        url=item.get("html_url"),
        text=(item.get("body") or "")[:6000],
        at=item.get("submitted_at") or item.get("created_at"),
        updated=edited(item),
        state=item.get("state"),
        head=item.get("commit_id"),
    )


def evidence(items, url, operator):
    if not url:
        raise InvalidAgreement("Supply a GitHub permalink to the operator's decision")
    for item in items:
        if item.get("html_url") == url and actor(item) == operator.casefold():
            return item
    raise InvalidAgreement("The referenced decision did not come from the configured operator")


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


def linked(body, url):
    return url.casefold() in {s.casefold() for s in URLS.findall(body or "")}


def dependency_fields(tx, project, data):
    """Resolve Staff-selected references against this project's current cards under the write lock."""
    fields = {}
    for key in ("dependencies", "require_closed"):
        if key in data:
            values = data[key]
            if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                raise Error(f"{key} must be an array of card IDs or GitHub URLs")
            fields[key] = values
    urls = {v for values in fields.values() for v in values if v.startswith("https://")}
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
        if len(matches) != 1:
            raise Error(f"Expected one tracked card for {url}. Check cards and intake first.")
        resolved[url] = next(iter(matches))
    return {key: [resolved.get(v, v) for v in values] for key, values in fields.items()}


class Manager:
    def __init__(self, store, project, github, config=None):
        self.store = store
        self.project = project
        self.gh = github
        if config is None:
            with store.transaction(read=True) as tx:
                config = tx.project(project)["config"]
        self.cfg = config
        self.operator = self.cfg["operator"].casefold()

    def card(self, card):
        with self.store.transaction(read=True) as tx:
            return tx.card(card, self.project)

    def scan(self):
        issues = [
            {
                "url": i["html_url"],
                "author": actor(i),
                "labels": sorted(labels(i)),
                "title": i["title"],
                "updated": i.get("updated_at"),
            }
            for i in self.gh.scan()
        ]
        with self.store.transaction(read=True) as tx:
            table = cards.board(tx, self.project)
        reports.reconcile(self, table)
        if any(cards.tracking(row) for row in table.values()):
            roadmap.reconcile(self, table)
        with self.store.transaction(read=True) as tx:
            table = cards.board(tx, self.project)
            order = cards.planned_order(table.values())
            # Point the Manager back to its own conversation on a later pass.
            # Do not expose other participants' threads or copy local messages to GitHub.
            topics = {}
            for item in tx.all(
                """SELECT t.id,t.card FROM forum_topics t JOIN forum_members m ON m.topic=t.id
                   WHERE m.member='GitHubManager' AND t.project=? AND t.closed IS NULL
                     AND t.card IS NOT NULL ORDER BY t.latest DESC""",
                self.project,
            ):
                topics.setdefault(item["card"], []).append(item["id"])
            for item in issues:
                if entries := order.get(canonical(self.cfg, item["url"], "issues")):
                    rank, position, _ = entries[0]
                    item.update(plan_priority=-rank, position=position)
            issues.sort(key=lambda i: (-i.get("plan_priority", 0), i.get("position", 0)))
            live = [
                dict(
                    id=i,
                    url=r["source"],
                    state=r["state"],
                    links=r["links"],
                    phase=r["phase"],
                    pipeline=r["active_pipeline"],
                    step=r["node"],
                    event=cards.current(r).get("wait"),
                    operation=cards.current(r).get("operation"),
                    dependencies=r["dependencies"],
                    require_closed=r["require_closed"],
                    waiting=r["waiting"],
                    priority=r["effective"],
                    tracking=cards.tracking(r),
                    discussion=cards.reporting(r),
                    topics=topics.get(i, []),
                    parents=r["parents"],
                )
                for i, r in table.items()
                if r["source"] and not r["closed"]
            ]
        return dict(issues=issues, cards=live)

    def inspect(self, data):
        row = self.card(data["card"]) if data.get("card") else None
        url = row["source"] if row else canonical(self.cfg, data["issue"], "issues")
        issue = self.gh.issue(url)
        result = dict(
            issue=message(issue),
            labels=sorted(labels(issue)),
            comments=[message(i) for i in issue["comments_log"]],
            pulls=[],
        )
        refs = deliveries(self.cfg, row["links"]) if row else []
        if self.cfg["peers"] and any(label.casefold() in labels(issue) for label in self.cfg["peers"]):
            refs.extend(link for link in self.gh.references(url) if link not in refs)
        if row:
            result["phase"] = row["phase"]
            result["reason"] = row["reason"]
            result["agreement"] = row["acceptance"]
        for ref in refs:
            pr = self.gh.pull(ref)
            result["pulls"].append(
                dict(
                    url=ref,
                    head=pr["head"]["sha"],
                    base=pr["base"]["ref"],
                    merged=pr["merged"],
                    body=message(pr),
                    reviews=[message(i) for i in pr["reviews"]],
                    comments=[message(i) for i in pr["comments_log"]],
                )
            )
        return result

    def intake(self, data):
        url = canonical(self.cfg, data["issue"], "issues")
        with self.store.transaction(read=True) as tx:
            prev = tx.one(
                "SELECT id,phase,generation FROM cards WHERE project=? AND source=?", self.project, url
            )
            if prev and prev["phase"] != "closed":
                return prev["id"]
        issue = self.gh.issue(url)
        tags = labels(issue)
        if issue["state"] != "open" or self.cfg["label"].casefold() not in tags:
            if prev:
                return prev["id"]
            raise Error("Only open issues with this installation's intake label are eligible")
        bots = {a["slug"].casefold() + "[bot]" for a in self.cfg["apps"].values()}
        if (
            actor(issue) != self.operator
            and actor(issue) not in bots
            and self.cfg["external_issues"] != "allow"
        ):
            evidence(issue["comments_log"], data.get("authorization"), self.operator)
        with self.store.transaction("GitHubManager") as tx:
            # A Manager scan can straddle a settings edit. Pick the route under
            # the same lock as creation, while respecting the original grants.
            cfg = tx.project(self.project)["config"]
            if any(
                self.cfg[k] != cfg[k]
                for k in ("operator", "label", "external_issues", "apps", "repositories")
            ):
                raise Error("Intake settings changed during this scan. Retry with a fresh Manager run.")
            prerequisites = dependency_fields(tx, self.project, data)
            pipeline = cards.route(cfg, tags, "objective" if UMBRELLA in tags else "task")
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
                        "pipeline": pipeline,
                        "priority": data.get("priority", row["priority"]),
                        **prerequisites,
                    },
                )
                return cards.command(tx, self.project, card, "restart", intake_labels=tags)
            created = cards.create(
                tx,
                self.store.ident,
                self.project,
                {
                    "title": issue["title"][:250],
                    "links": {"task": url},
                    "pipeline": pipeline,
                    "priority": data.get("priority", 0),
                    **prerequisites,
                },
                source=url,
                labels=tags,
            )
        if UMBRELLA in tags:
            roadmap._sync(self, self.card(created), issue, {})
        return created

    def track(self, card):
        row = self.card(card)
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
                """SELECT config,result,json_extract(metrics,'$.published_delivery') AS published_delivery
                         FROM runs WHERE card=? AND generation=? AND
                         state='finished' AND purpose!='dialogue' AND
                         coalesce(json_extract(metrics,'$.checked.outcome'),'verified')='verified'
                         AND (json_type(config,'$.checks')='object' OR json_type(config,'$.publications')='object' OR result NOT IN
                         ('decline','changes_requested','blocked','stale','held','reassess','approval_invalidated'))
                         ORDER BY start DESC,rowid DESC""",
                row["id"],
                row["generation"],
            )
        authors = []
        for r in runs:
            cfg = r["config"]
            if steps.structured(cfg):
                author = steps.role_for(steps.publication(cfg, r["result"]))
                if not author and r["published_delivery"]:
                    # Another choice may send a published delivery through a
                    # Tester before the review. Retain the actual producer.
                    author = "Developer"
            elif r["result"] in cfg.get("report_results", []):
                author = "Developer"
            elif "assignment" in cfg:
                author = flow.ASSIGNMENT_ROLES.get(cfg["assignment"])
            else:
                author = "Reviewer" if cfg["role"] == "QA" else cfg["role"]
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

    def _signed(self, row, role, repo, items, *, head=None):
        return self._find_signed(self._authors(row, role), role, repo, items, head=head)

    @staticmethod
    def _find_signed(authors, role, repo, items, *, head=None):
        for item in sorted(items, key=edited, reverse=True):
            body = item.get("body") or ""
            if item.get("state") in {"CHANGES_REQUESTED", "DISMISSED", "PENDING"}:
                continue
            for cfg in authors:
                if signed_by(item, cfg, repo) and (
                    not head or (head == item["commit_id"] if item.get("commit_id") else head in body)
                ):
                    return item
        raise InvalidAgreement(f"A signed {role} publication for this deliverable is missing")

    def check_delivery(self, run, links):
        """A PR link must identify a publication by this Worker for this card."""
        for url in deliveries(self.cfg, links):
            repo = reference(self.cfg, url, "pull")[0]["name"]
            pull = self.gh.pull(url)
            if not linked(pull["body"], run["context"]["source"]):
                raise Error("Link the original task from each pull request.")
            try:
                self._find_signed([run["config"]], "Developer", repo, [pull, *pull["comments_log"]])
            except InvalidAgreement as exc:
                raise Error(str(exc)) from exc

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
        for url in urls:
            repo, _, _ = reference(self.cfg, url)
            pull = self.gh.pull(url)
            if not linked(pull["body"], run["context"]["source"]):
                raise Error("The reviewed delivery must reference the original issue.")
            try:
                self._find_signed(
                    [run["config"]],
                    "Reviewer",
                    repo["name"],
                    pull["comments_log"] + pull["reviews"],
                    head=pull["head"]["sha"],
                )
            except InvalidAgreement as exc:
                raise Error(str(exc)) from exc

    def _delivery_evidence(self, row, url, pull, decision, comment):
        repo = reference(self.cfg, url)[0]["name"]
        notes = pull["comments_log"] + pull["reviews"]
        if self._assigned(row, "develop") or self._authors(row, "Developer"):
            self._signed(row, "Developer", repo, [pull, *notes])
        head = pull["head"]["sha"]
        if comment:
            return self._self_approval(row, url, pull, head, comment)
        if self._assigned(row, "review") or self._authors(row, "Reviewer"):
            self._signed(row, "Reviewer", repo, notes, head=head)
        return {"approval": self._approval(pull, decision)}

    def _self_approval(self, row, url, pull, head, comment):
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
            pushed = self.gh.head_pushed_at(pull)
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
        repo = reference(self.cfg, url)[0]["name"]
        independent = [n for n in pull["comments_log"] + pull["reviews"] if actor(n) != self.operator]
        review = self._signed(row, "Reviewer", repo, independent, head=head)
        return {
            "approval": link,
            "comment_digest": digest(note),
            "review": review["html_url"],
            "review_digest": digest(review),
        }

    def _verify_self_approval(self, row, url, pull, record):
        current = self._self_approval(row, url, pull, record["head"], record["approval"])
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
        if edited(decision) and edited(report) > edited(decision):
            raise InvalidAgreement("The report changed after the operator's agreement")
        if cards.tracking(row):
            with self.store.transaction(read=True) as tx:
                expected = cards.plan(tx, row)
            plan = roadmap.check(self, row, issue, expected)
            self._signed(row, "Reviewer", repo, [report])
            if (
                edited(report) < plan["assessed_at"]
                or not decision
                or edited(decision) < edited(report)
                or (comments.index(decision) <= comments.index(report))
            ):
                raise InvalidAgreement("Obtain a fresh independent review and explicit operator agreement.")
            with self.store.transaction(read=True) as tx:
                actual = tx.option("review-" + row["id"])
            if actual not in (
                {**proof, "candidate": plan["candidate"]},
                {"legacy": True, "url": url, "candidate": plan["candidate"]},
            ):
                raise InvalidAgreement("The independent review changed. Request another review.")
            if any(
                actor(c) == self.operator and edited(c) >= edited(decision)
                for c in comments[comments.index(decision) + 1 :]
            ):
                raise InvalidAgreement("Read the latest operator comment before closing.")
            proof["plan"] = plan["candidate"]
        if row["acceptance"] and row["acceptance"].get("report") != proof:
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

    def _approval(self, pull, decision, *, approved_head=None):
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
        allowed = {pull["head"]["sha"]}
        if approved_head:
            allowed.add(approved_head)
        if not relevant or relevant[-1]["state"] != "APPROVED" or relevant[-1]["commit_id"] not in allowed:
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
            if not decision:
                raise Error("A report needs the operator's agreement on the issue")
            accepted["report"] = self._report(row, issue, decision)
        for url in urls:
            repo, _, _ = reference(self.cfg, url)
            pull = self.gh.pull(url)
            if not linked(pull["body"], row["source"]) or pull["state"] != "open" or pull.get("draft"):
                raise Error("Each delivery must be an open, ready PR referencing the same task URL")
            proof = self._delivery_evidence(row, url, pull, decision, selected.get(url))
            accepted["pulls"][url] = {
                "head": pull["head"]["sha"],
                **proof,
                "target": repo["branch"],
            }
        with self.store.transaction("GitHubManager") as tx:
            current = tx.card(row["id"], self.project)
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
        decision = self._decision(issue, proof.get("comment"))
        if decision and digest(decision) != proof["digest"]:
            raise InvalidAgreement("The operator's agreement changed")
        return decision

    def preflight(self, row):
        """Re-check after waiting on prerequisites, before the Merger receives any work."""
        issue = self.gh.issue(row["source"])
        decision = self._agreement(row, issue)
        for url, record in row["acceptance"]["pulls"].items():
            repo, _, _ = reference(self.cfg, url)
            pull = self.gh.pull(url)
            if not linked(pull["body"], row["source"]) or record["target"] != repo["branch"]:
                raise InvalidAgreement("Delivery scope or target changed")
            if pull["merged"]:
                # An interrupted Merger can already have landed part of a coordinated change.
                if pull["base"]["ref"] != record["target"]:
                    raise InvalidAgreement("Partial delivery landed on the wrong branch")
                if "comment_digest" in record:
                    self._verify_self_approval(row, url, pull, record)
                continue
            if pull["head"]["sha"] != record["head"] or pull["state"] != "open" or pull.get("draft"):
                raise InvalidAgreement("Delivery changed while waiting for integration")
            comment = record["approval"] if "comment_digest" in record else None
            proof = self._delivery_evidence(row, url, pull, decision, comment)
            if not proof.items() <= record.items():
                raise InvalidAgreement("Approval changed while waiting for integration")

    def _peers_landed(self, issue, peer_links):
        needed = {branch for label, branch in self.cfg["peers"].items() if label.casefold() in labels(issue)}
        if not needed:
            return True
        landed = set()
        for url in dict.fromkeys([*self.gh.references(issue["html_url"]), *peer_links]):
            pr = self.gh.pull(url)
            base = pr["base"]["ref"]
            if not linked(pr["body"], issue["html_url"]):
                if url in peer_links:
                    raise Error("Only PRs referencing the same issue count")
                continue
            if base in needed and not pr["merged"] and pr["state"] == "open":
                return False
            if pr["merged"]:
                landed.add(base)
        return needed <= landed

    def close(self, data):
        card = data["card"]
        with self.store.transaction(read=True) as tx:
            row = cards.board(tx, self.project).get(card)
            if (
                not row
                or row["phase"] != "verify"
                or row["hold"]
                or row["waiting"]
                or not row["acceptance"]
                or cards.reporting(row)
            ):
                raise Error("Finish the approved pipeline and its prerequisites first")
        operation = cards.current(row).get("operation")
        if operation not in {"verify_delivery", "verify_objective", "close"}:
            raise Error("Wait for the configured close operation.")
        if row["unfinished"]:
            self._outcome(
                row,
                "incomplete" if operation == "verify_objective" else "stale",
                "A required task is still outstanding.",
            )
            raise Error("Wait for outstanding work before closing this objective.")
        try:
            issue = self._verify_landing(row)
        except (InvalidAgreement, roadmap.Reassess) as exc:
            self._outcome(row, "stale", str(exc))
            raise
        if not issue:
            self._outcome(row, "pending", "Every accepted PR must land on its configured target.")
            raise Error("Every accepted PR must land on its configured target")
        if operation != "close":
            row = self._outcome(row, "verified")
            if cards.current(row).get("operation") != "close":
                return card
        if not self._peers_landed(issue, data.get("peers", [])):
            self._outcome(row, "pending", "Waiting for other participating installations to land.")
            raise Error("Waiting for other participating installations to land")
        # No network access under a SQLite write lock. Check the same cursor
        # on both sides of the idempotent close.
        with self.store.transaction(read=True) as tx:
            self._check_closing(tx, row)
        self.gh.close(row["source"])
        with self.store.transaction("GitHubManager") as tx:
            self._check_closing(tx, row)
            return cards.command(tx, self.project, card, "close")

    def _verify_landing(self, row):
        issue = self.gh.issue(row["source"])
        approval = row["acceptance"]
        self._scope(row, issue, approval["pulls"])
        decision = self._agreement(row, issue)
        if "report" in approval:
            self._report(row, issue, decision)
        for url, record in approval["pulls"].items():
            pull = self.gh.pull(url)
            if (
                not pull["merged"]
                or pull["base"]["ref"] != record["target"]
                or not linked(pull["body"], row["source"])
            ):
                return None
            landed_head = pull["head"]["sha"]
            if landed_head != record["head"]:
                # Accept only a Merger's explicit record of mechanical integration.
                repo = reference(self.cfg, url)[0]["name"]
                notes = [c for c in pull["comments_log"] if record["head"] in (c.get("body") or "")]
                try:
                    self._signed(row, "Merger", repo, notes, head=landed_head)
                except InvalidAgreement as exc:
                    self._outcome(row, "pending", str(exc))
                    raise Error(str(exc)) from exc
            if "comment_digest" in record:
                self._verify_self_approval(row, url, pull, record)
                continue
            self._approval(pull, decision, approved_head=record["head"])
            if not approval.get("comment"):
                review = evidence(pull["reviews"], record["approval"], self.operator)
                if review["state"] != "APPROVED":
                    raise InvalidAgreement("Approval was withdrawn")
                # GitHub can update the same review's commit_id to the adjusted
                # head. A different head is allowed only after the mapping above.
                if review["commit_id"] not in {record["head"], landed_head}:
                    raise InvalidAgreement("The recorded approval refers to an unrelated revision")
        return issue

    def _outcome(self, row, result, reason=""):
        with self.store.transaction("GitHubManager") as tx:
            latest = self._check_closing(tx, row)
            cards.advance(tx, latest, result, reason=reason)
            return latest

    def _check_closing(self, tx, row):
        latest = cards.board(tx, self.project).get(row["id"])
        if (
            not latest
            or latest["phase"] != "verify"
            or latest["hold"]
            or latest["waiting"]
            or latest["generation"] != row["generation"]
            or latest["snapshot"] != row["snapshot"]
            or latest["acceptance"] != row["acceptance"]
        ):
            raise Error("Card changed during verification")
        return latest
