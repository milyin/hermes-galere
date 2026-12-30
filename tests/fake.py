"""Controlled process and GitHub boundaries. No fallback to a real service."""

import copy
import itertools
from pathlib import Path
from unittest.mock import patch

import httpx

from galere import cards, prompts, protocol, reports, roadmap, runs, runtime, steps, workspace
from galere.manager import InvalidAgreement, Manager
from galere.projects import History
from galere.scheduler import Scheduler, complete
from galere.service import Service
from galere.store import Error, Store, encode

ISSUE = "https://github.com/demo/project/issues/1"
PR = "https://github.com/demo/project/pull/2"
HEAD = "1" * 40


def resolve_reasoning(config, model):
    """Exact-match Hermes fixture. tests.staff_reasoning exercises the real resolver."""
    agent = config.get("agent", {})
    value = (agent.get("reasoning_overrides") or {}).get(model, agent.get("reasoning_effort"))
    if value is False or value == "disabled":
        return {"enabled": False}
    if isinstance(value, str):
        return {"enabled": True, "effort": value}
    return value


async def webapp_request(application, route, *, json=None):
    """Call the installed router in process. There is no network transport."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="http://test"
    ) as client:
        if route == "/status":
            return await client.get(route)
        return await client.post(route, json=json)


def project(**overrides):
    cfg = dict(
        name="Test",
        operator="operator",
        label="build",
        schedules={},
        resources=[dict(type="github_repository", name="demo/project", branch="main")],
        apps=dict(default=dict(id=1, installation=1, slug="example")),
    )
    return {**cfg, **overrides}


def item(user, url, body="", **attrs):
    return {"user": {"login": user}, "html_url": url, "body": body, **attrs}


def begin_turn(store, run, gh):
    """Run supervisor preflight before opening a simulated Architect session."""
    if (
        run["context"].get("source")
        and run["purpose"] != "dialogue"
        and steps.has(run["config"], "delivery", "review")
    ):
        manager = Manager(store, run["project"], gh, run["context"]["project"])
        manager.before_delivery(run, lambda: None)
        if steps.has(run["config"], "review"):
            run["original"] = manager.before_review(run)
    report = run["config"].get("report_stage")
    assess = "assessment" in run["context"] and "publications" in run["config"]
    if run["purpose"] == "dialogue" or not (report or assess):
        return True
    manager = Manager(store, run["project"], gh, run["context"]["project"])
    try:
        run["original"] = (reports.before_turn if report else roadmap.before_assessment)(manager, run)
        return True
    except Error as exc:
        # A supervisor failure is collected on the next pulse. Throwing here
        # would instead simulate a launcher failure and retry in a tight loop.
        metrics = {"approval_invalidated": True} if isinstance(exc, InvalidAgreement) else {}
        complete(store, run["request"], error=str(exc), metrics=metrics)
        return False


def reply_evidence(store, run, gh, raw):
    """Run the same publication checks as the supervisor against the local forge."""
    if run["kind"] != "worker" or run["purpose"] == "dialogue":
        return "", {}
    manager = Manager(store, run["project"], gh, run["context"]["project"])
    try:
        if steps.has(run["config"], "review", "findings"):
            # Synthetic turns have no checkout preparation. Provide the empty card directory.
            workspace.directory(store, run).parent.mkdir(parents=True, exist_ok=True)
        return "", runtime.verify_worker(manager, run, raw, original=run.get("original"))
    except InvalidAgreement as exc:
        return str(exc), {"approval_invalidated": True}
    except roadmap.Reassess as exc:
        return str(exc), {"reassess": True}
    except Error as exc:
        return str(exc), {"validation": protocol.failure_facts(exc)}


class Forge:
    def __init__(self, trace):
        self.trace = trace
        self.issues = {}
        self.pulls = {}
        self.grants = {}
        self.targets = {"demo/project": HEAD}
        self.advances = set()
        self.comparisons = {}
        self.lose_close = False

    def target(self, repo):
        return self.targets[repo["name"]]

    def heads(self):
        return dict(self.targets)

    def comparison(self, repo, base, head):
        return self.comparisons.get((repo, base, head), {})

    def advanced(self, repo, base, head, *, require_comparison=False):
        return (repo, base, head) in self.advances

    def open(self, url=ISSUE, author="operator", label="build"):
        assert url not in self.issues
        self.issues[url] = item(
            author, url, title="Example", state="open", labels=[dict(name=label)], comments_log=[]
        )

    def issue(self, url, *, verify_counts=False):
        return copy.deepcopy(self.issues[url])

    def issue_record(self, url):
        if url not in self.issues:
            from galere.github import GitHubResponseError

            raise GitHubResponseError(404, "GET", "/issues/unknown")
        return self.issue(url)

    def pull(self, url, *, verify_counts=False):
        if url not in self.pulls:
            from galere.github import GitHubResponseError

            raise GitHubResponseError(404, "GET", "/pulls/unknown")
        return copy.deepcopy(self.pulls[url])

    def pages(self, repo, path, *, key=None):
        return []

    def set_draft(self, url, pull, *, draft):
        self.pulls[url]["draft"] = draft
        return self.pull_record(url)

    def pull_record(self, url):
        return self.pull(url)

    def head_pushed_at(self, pull):
        return pull["head"].get("pushed_at")

    def label(self, url, label):
        labels = self.issues[url]["labels"]
        if {"name": label} not in labels:
            labels.append({"name": label})

    def write(self, action, actor, **details):
        self.trace("github.writes", action=action, actor=actor, **details)

    def publish(self, run, url=PR, issue=ISSUE, head=HEAD, base="main"):
        assert run["config"]["role"] == "Developer" and issue in run["context"]["links"].values()
        actor = run["config"]["identity"][url.split("github.com/")[1].split("/pull")[0]]
        self.write("publish", actor, url=url, head=head)
        assert issue in self.issues and url not in self.pulls
        self.pulls[url] = item(
            actor,
            url,
            "Refs " + issue + "\n" + prompts.signature(run),
            state="open",
            title="Example delivery",
            merged=False,
            mergeable=True,
            head=dict(sha=head, pushed_at="2026-03-01T09:00:00Z"),
            base=dict(ref=base),
            reviews=[],
            comments_log=[],
        )

    def report(self, run, url=PR, head=HEAD):
        ctx = run["context"]
        assert run["config"]["role"] == "Reviewer"
        assert url in ctx["links"].values() or url in ctx.get("restart_review", {}).values()
        actor = run["config"]["identity"][url.split("github.com/")[1].split("/pull")[0]]
        self.write("report", actor, url=url, head=head)
        assert head == self.pulls[url]["head"]["sha"]
        notes = self.pulls[url]["comments_log"]
        notes.append(
            item(actor, url + f"#issuecomment-{len(notes) + 1}", head + "\n" + prompts.signature(run))
        )

    def approve(self, actor="operator", url=PR, head=HEAD):
        reviews = self.pulls[url]["reviews"]
        reviews.append(
            item(
                actor,
                url + "#pullrequestreview-" + str(len(reviews) + 1),
                state="APPROVED",
                commit_id=head,
                submitted_at="2026-03-01T12:00:00Z",
            )
        )

    def merge(self, run, url=PR, head=HEAD):
        assert run["kind"] == "merge" and url in run["context"]["links"].values()
        actor = run["config"]["identity"][url.split("github.com/")[1].split("/pull")[0]]
        self.write("merge", actor, url=url, head=head)
        assert head == self.pulls[url]["head"]["sha"]
        assert run["context"]["evidence"]["pulls"][url]["head"] == head
        assert not self.pulls[url]["merged"]
        repo = url.removeprefix("https://github.com/").split("/pull/")[0]
        self.pulls[url].update(
            state="closed", merged=True, merge_commit_sha=self.targets.setdefault(repo, HEAD)
        )

    def close(self, url, *, before_write=None):
        if self.issues[url]["state"] != "closed":
            if before_write:
                before_write(self.issue(url))
            self.write("close", "example[bot]", url=url)
            self.issues[url].update(state="closed", state_reason="completed")
            if self.lose_close:
                self.lose_close = False
                raise Error("lost acknowledgement")
        return self.issue(url)


class Lab:
    """Time, IDs, harness state, external publications and observer survive reboot."""

    epoch = 1767571200

    def __init__(self, path, **config):
        self.path = Path(path)
        self.t = 0
        self.ids = itertools.count()
        self.trace = []
        self.pending = {}
        self.completed = {}
        self.forge = Forge(self.record)
        self.metrics = dict(available_mib=8192, disk_mib=32768, cpu_percent=1)
        self.boot()
        self.project = self.service.projects.create(project(**config), paused=False)
        self.profile = dict(role="GitHubManager", name="galere-gm", project=self.project, managed=1)
        with self.store.transaction() as tx:
            tx.execute("INSERT INTO profiles VALUES(?,?,?,1)", "galere-gm", "GitHubManager", self.project)

    def now(self):
        return self.epoch + self.t

    def boot(self):
        self.seen = set()
        self.store = Store(self.path, now=self.now, new_id=lambda: f"id{next(self.ids):05d}")
        self.engine = Scheduler(self.store, self, probe=lambda: dict(self.metrics), github=self.forge)
        self.service = Service(self.store, github=self.forge, scheduler=self.engine)
        self.engine.memory = self.service.projects.remember

    def record(self, operation, **row):
        self.trace.append({"operation": operation, "at": self.t, **row})
        assert len(self.trace) < 10000, "trace budget exhausted"

    def start(self, r):
        run = runs.claim(self.store, r["id"], 42, self.now())
        assert run and r["request"] not in self.pending
        self.seen.add(run["id"])
        if not begin_turn(self.store, run, self.forge):
            return
        if run["worker"] == "GitHubManager" and "forum" not in run["context"]:
            self.reconcile_sources()
        self.pending[run["request"]] = run
        if run["kind"] == "merge":
            self.record("merge.start", run=run["id"], card=run["card"], request=run["request"])
            return
        if run["kind"] == "worker":
            runs.identify(
                self.store, run, run["config"]["model"] or "test", thread="thread-" + run["session"]
            )
            history = History(self.store, run["project"])
            text = prompts.worker(run, history.memory(run["worker"]), [])
            assert run["request"] in text or run["purpose"] == "dialogue"
        else:
            text = prompts.staff(run)
        self.record(
            run["kind"] + ".request",
            request=run["request"],
            worker=run["worker"],
            run=run["id"],
            session=run["session"],
            purpose=run["purpose"],
            links=list(run["context"]["links"].values()),
            harness=run["config"]["harness"],
            model=run["config"]["model"],
            effort=run["config"]["effort"],
            choices=sorted(run["context"].get("contract", {})),
            prompt=text,
        )

    def observe(self, run):
        if run["request"] not in self.pending:
            return "lost"
        if run["id"] not in self.seen:
            self.record("worker.attach", run=run["id"], session=run["session"])
            self.seen.add(run["id"])
        return "active"

    def stop(self, run):
        self.pending.pop(run["request"], None)

    def reply(self, request, status="ready", raw=None, **data):
        run = self.pending.pop(request)
        if run["kind"] == "merge":
            complete(self.store, request, metrics=dict(merge_result=status, detail=data.get("reason", "")))
            return run
        if status == "blocked":
            data.setdefault("reason", "Missing prerequisite")
        if raw is None:
            raw = encode(dict(status=status, request=request, **data))
        self.completed[request] = raw
        error, metrics = reply_evidence(self.store, run, self.forge, raw)
        complete(self.store, request, raw, error=error, metrics=metrics)
        return run

    def active(self, worker):
        matches = [r for r in self.pending.values() if r["worker"] == worker]
        assert len(matches) == 1, (worker, self.pending.keys())
        return matches[0]

    def act(self, worker, status="ready", **data):
        r = self.reply(self.active(worker)["request"], status, **data)
        self.engine.tick(timers=False)
        return r

    def operator(self, action, **data):
        request = dict(project=self.project, **data)
        if action == "configure":
            # Simulated Workers use invented models. Never probe the host CLIs.
            with patch("galere.prerequisites.require_tools", return_value={}):
                return self.service.operator(action, request)
        return self.service.operator(action, request)

    def create(self, **data):
        return self.operator("card.create", **{"title": "Task", "links": {"task": "work:X"}, **data})

    def board(self):
        with self.store.transaction(read=True) as tx:
            return cards.board(tx, self.project)

    def reconcile_sources(self):
        Manager(self.store, self.project, self.service.github).reconcile()

    def tool(self, action, **data):
        return self.service.staff(self.profile, action, data)


def reuse_develop_key(cfg):
    """Turn the queued Worker step into the approval gate without changing the entry key."""
    states = cfg["pipelines"]["develop"]["states"]
    states["implement"] = states.pop("develop")
    states["develop"] = states.pop("decision")
    for node in states.values():
        for route in node["on"].values():
            if route.get("to") in {"develop", "decision"}:
                route["to"] = "implement" if route["to"] == "develop" else "develop"


def queued_delivery(tx, project, number, urls, **options):
    """Seed verified decisions for scheduling tests, independent of forge latency."""
    source = next(iter(urls)).split("/pull/")[0] + "/issues/" + str(number)
    links = {"task": source, **{f"delivery-{n}": u for n, u in enumerate(urls, 1)}}
    card = cards.create(
        tx,
        tx.ident,
        project,
        dict(title=options.pop("title", f"Task {number}"), links=links, **options),
        source=source,
    )
    row = tx.card(card)
    proj = tx.project(project)
    cards.bind(tx, row, proj)
    cards.enter(tx, row, dict(row["snapshot"], state="decision"))
    evidence = {
        url: dict(head=f"{number * 197 + i:04x}" * 10, target=branch)
        for i, (url, branch) in enumerate(urls.items())
    }
    cards.command(tx, project, card, "accept", dict(delivery=True, evidence={"pulls": evidence}))
    return card
