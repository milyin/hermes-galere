"""GitHub Manager tools. Semantic judgments come from Staff, facts from GitHub."""

from __future__ import annotations

import re

from . import cards
from .github import LINK, canonical, reference
from .store import Error

URLS = re.compile(r"https://github\.com/[\w-]+/[\w.-]+/(?:issues|pull)/[1-9]\d*")


def actor(item):
    return (item.get("user") or {}).get("login", "").casefold()


def labels(issue):
    return {i["name"].casefold() for i in issue["labels"]}


def message(item):
    return dict(author=actor(item), url=item.get("html_url"), text=(item.get("body") or "")[:6000],
                at=item.get("submitted_at") or item.get("created_at"), state=item.get("state"),
                head=item.get("commit_id"))


def evidence(items, url, operator):
    if not url:
        raise Error("Supply a GitHub permalink to the operator's decision")
    for item in items:
        if item.get("html_url") == url and actor(item) == operator.casefold():
            return item
    raise Error("The referenced decision did not come from the configured operator")


def linked(body, url):
    return url.casefold() in {s.casefold() for s in URLS.findall(body or "")}


def deliveries(cfg, refs):
    result = []
    for value in refs.values():
        match = LINK.fullmatch(value)
        if match and match[2] == "pull":
            url = canonical(cfg, value, "pull")
            if url not in result:
                result.append(url)
    return result


class Manager:
    def __init__(self, store, project, github):
        self.store = store
        self.project = project
        self.gh = github
        with store.transaction(read=True) as tx:
            self.cfg = tx.project(project)["config"]
        self.operator = self.cfg["operator"].casefold()

    def card(self, card):
        with self.store.transaction(read=True) as tx:
            return tx.card(card, self.project)

    def scan(self):
        issues = [{"url": i["html_url"], "author": actor(i), "labels": sorted(labels(i)),
                   "title": i["title"], "updated": i.get("updated_at")} for i in self.gh.scan()]
        with self.store.transaction(read=True) as tx:
            table = cards.board(tx, self.project)
            live = [dict(id=i, url=r["source"], state=r["state"], links=r["links"],
                         phase=r["phase"], dependencies=r["dependencies"], priority=r["priority"])
                    for i, r in table.items() if r["source"] and not r["closed"]]
        return dict(issues=issues, cards=live)

    def inspect(self, data):
        row = self.card(data["card"]) if data.get("card") else None
        url = row["source"] if row else canonical(self.cfg, data["issue"], "issues")
        issue = self.gh.issue(url)
        result = dict(issue=message(issue), labels=sorted(labels(issue)),
                      comments=[message(i) for i in issue["comments_log"]], pulls=[])
        if row:
            result["phase"] = row["phase"]
            result["reason"] = row["reason"]
            for ref in deliveries(self.cfg, row["links"]):
                pr = self.gh.pull(ref)
                result["pulls"].append(dict(url=ref, head=pr["head"]["sha"], base=pr["base"]["ref"],
                                             merged=pr["merged"], body=message(pr),
                                             reviews=[message(i) for i in pr["reviews"]],
                                             comments=[message(i) for i in pr["comments_log"]]))
        return result

    def intake(self, data):
        url = canonical(self.cfg, data["issue"], "issues")
        with self.store.transaction(read=True) as tx:
            prev = tx.one("SELECT id FROM cards WHERE project=? AND source=?", self.project, url)
            if prev:
                return prev["id"]
        issue = self.gh.issue(url)
        tags = labels(issue)
        if issue["state"] != "open" or self.cfg["label"].casefold() not in tags:
            raise Error("Only open issues with this installation's intake label are eligible")
        bots = {a["slug"].casefold() + "[bot]" for a in self.cfg["apps"].values()}
        if (actor(issue) != self.operator and actor(issue) not in bots
                and self.cfg["external_issues"] != "allow"):
            evidence(issue["comments_log"], data.get("authorization"), self.operator)
        pipeline = next((name for label, name in self.cfg["routes"].items() if label.casefold() in tags),
                        self.cfg["default_pipeline"])
        with self.store.transaction("GitHubManager") as tx:
            return cards.create(tx, self.store.ident, self.project, {
                "title": issue["title"][:250], "links": {"task": url}, "pipeline": pipeline,
                "priority": data.get("priority", 0)}, source=url)

    def feedback(self, data):
        row = self.card(data["card"])
        issue = self.gh.issue(row["source"])
        comments = list(issue["comments_log"])
        for url in deliveries(self.cfg, row["links"]):
            pull = self.gh.pull(url)
            comments += pull["reviews"] + pull["comments_log"]
        item = evidence(comments, data["evidence"], self.operator)
        marker = item["html_url"] + "@" + str(item.get("updated_at", ""))
        with self.store.transaction("GitHubManager") as tx:
            key = "feedback-" + row["id"]
            seen = tx.option(key, [])
            if marker in seen:
                return "already routed"
            cards.command(tx, self.project, row["id"], "route", data)
            tx.set_option(key, seen + [marker])
        return "routed"

    def _authors(self, row, role):
        with self.store.transaction(read=True) as tx:
            runs = tx.all("""SELECT config FROM runs WHERE card=? AND generation=? AND
                         state='finished' AND result IN ('ready','approved') ORDER BY start DESC""",
                          row["id"], row["generation"])
        return [r["config"] for r in runs if r["config"]["role"] == role]

    def _reviewed(self, row, repo, pull):
        reports = pull["comments_log"] + pull["reviews"]
        for cfg in self._authors(row, "Reviewer"):
            signature = cfg.get("signature")
            for item in reports:
                body = item.get("body") or ""
                if (signature and signature in body and actor(item) == cfg["identity"].get(repo, "").lower()
                        and (pull["head"]["sha"] in body or item.get("commit_id") == pull["head"]["sha"])):
                    return
        raise Error("A signed Reviewer report for this exact revision is missing")

    def confirm(self, data):
        row = self.card(data["card"])
        if row["phase"] != "approval":
            raise Error("Wait for the independent review")
        issue = self.gh.issue(row["source"])
        urls = deliveries(self.cfg, row["links"])
        decision = data.get("comment")
        if decision:
            evidence(issue["comments_log"], decision, self.operator)
        if not urls and not decision:
            raise Error("A report needs the operator's agreement on the issue")
        accepted = {"comment": decision, "pulls": {}}
        reviewer = bool(self._authors(row, "Reviewer"))
        for url in urls:
            repo, _, _ = reference(self.cfg, url)
            pull = self.gh.pull(url)
            head = pull["head"]["sha"]
            if not linked(pull["body"], row["source"]) or pull["state"] != "open" or pull.get("draft"):
                raise Error("Each delivery must be an open, ready PR referencing the same task URL")
            if reviewer:
                self._reviewed(row, repo["name"], pull)
            if not decision:
                relevant = [r for r in pull["reviews"] if actor(r) == self.operator
                            and r["state"] in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}]
                if not relevant or relevant[-1]["state"] != "APPROVED" or relevant[-1]["commit_id"] != head:
                    raise Error("Each delivery needs the operator's approval on its current head")
                source = relevant[-1]["html_url"]
            else:
                source = decision
            accepted["pulls"][url] = {"head": head, "approval": source, "target": repo["branch"]}
        with self.store.transaction("GitHubManager") as tx:
            current = tx.card(row["id"], self.project)
            if current["generation"] != row["generation"] or current["links"] != row["links"]:
                raise Error("Card changed during verification")
            cards.command(tx, self.project, row["id"], "accept", {"evidence": accepted, "delivery": bool(urls)})
        return accepted

    def _peers_landed(self, issue, peer_links):
        needed = {branch for label, branch in self.cfg["peers"].items() if label.casefold() in labels(issue)}
        if not needed:
            return True
        landed = set()
        for url in peer_links:
            pr = self.gh.pull(url)
            base = pr["base"]["ref"]
            if not linked(pr["body"], issue["html_url"]):
                raise Error("Only PRs referencing the same issue count")
            if base in needed and not pr["merged"]:
                return False
            if pr["merged"]:
                landed.add(base)
        return needed <= landed

    def close(self, data):
        card = data["card"]
        with self.store.transaction(read=True) as tx:
            row = cards.board(tx, self.project).get(card)
            if not row or row["phase"] != "verify" or row["hold"] or row["waiting"] or not row["acceptance"]:
                raise Error("Finish the approved pipeline and its prerequisites first")
        issue = self.gh.issue(row["source"])
        approval = row["acceptance"]
        if approval.get("comment"):
            evidence(issue["comments_log"], approval["comment"], self.operator)
        for url, record in approval["pulls"].items():
            pull = self.gh.pull(url)
            if (not pull["merged"] or pull["base"]["ref"] != record["target"]
                    or not linked(pull["body"], row["source"])):
                raise Error("Every accepted PR must land on its configured target")
            if not approval.get("comment"):
                review = evidence(pull["reviews"], record["approval"], self.operator)
                if review["commit_id"] != record["head"] or review["state"] != "APPROVED":
                    raise Error("Approval was withdrawn")
        if not self._peers_landed(issue, data.get("peers", [])):
            raise Error("Waiting for other participating installations to land")
        self.gh.close(row["source"])
        with self.store.transaction("GitHubManager") as tx:
            if tx.card(card)["generation"] != row["generation"]:
                raise Error("Card restarted while closing. Reconcile external state.")
            return cards.command(tx, self.project, card, "close")
