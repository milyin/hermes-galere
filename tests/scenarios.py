"""Version 1 scenario runner. No executable expressions or dynamic operation lookup."""

import hashlib
import json
import re
from pathlib import Path

import jsonschema
import yaml

from galere import documents, prompts, staff, views
from galere.config import Project
from galere.scheduler import complete, slots

from .fake import HEAD, ISSUE, PR, Lab, item, project

DIRECTORY = Path(__file__).resolve().parents[1] / "docs" / "scenarios"
SCHEMA = json.loads((DIRECTORY / "scenario.schema.json").read_text())
INPUTS = {
    "operator.create": "",
    "operator.reply": "topic body",
    "staff.post": "request body title? card? close?",
    "operator.workflow": " ".join(field + "?" for field in documents.WORKFLOW),
    "operator.track": "card",
    "host.memory": "available_mib",
    "health.sample": "",
    "scheduler.wake": "",
    "gateway.crash": "",
    "gateway.start": "",
    "worker.reply": "request result? raw? links? reason?",
    "worker.redeliver": "request",
    "github.open": "issue author label",
    "github.label": "issue label",
    "github.comment": "issue number text request? actor?",
    "github.plan": "request issue priority children",
    "github.approve": "actor pr head",
    "github.publish": "request pr issue head",
    "github.report": "request pr head",
    "github.merge": "request pr head",
    "merge.finish": "request",
    "staff.reply": "request script",
}
FIELDS = {
    "merge.start": "at request run card",
    "worker.request": "at request worker run session purpose links harness model effort choices",
    "staff.request": "at request worker run",
    "worker.attach": "at run session",
    "github.writes": "at actor action url head",
    "admission.refused": "at reason available_mib floor_mib disk_mib cpu_percent",
    "result.applied": "at worker run result request",
    "result.invalid": "at worker run pipeline step field attempt category",
    "pipeline.captured": "at card generation pipeline step revision version",
    "pipeline.transition": "at pipeline step result destination state generation",
    "pipeline.loop": "at pipeline step generation limit path",
    "cards": "id closed stop eligible captured run_state run_worker last_outcome hold destination pipeline active_pipeline node priority effective position dependencies require_closed waiting",
    "active": "worker run session request",
    "slots": "used",
    "timeline": "kind run at start finish available_mib",
    "samples": "at available_mib cpu_percent disk_mib",
    "occurrences": "job at outcome reason",
    "github.issues": "issue closed",
    "forum.topics": "id title card closed posts participants unread",
    "forum.posts": "topic at seq author body mentions closing",
}
SYMBOLS = {"I": ISSUE, "P": PR, "h1": HEAD, "A": ISSUE + "1", "B": ISSUE + "2"}
REFERENCE = re.compile(r"^\$([a-z][a-z0-9_-]*)\.([a-z][a-z0-9_]*)$")


class Invalid(ValueError):
    """The scenario cannot be executed as written."""


def url_for(symbol):
    match = re.fullmatch(r"([IAB])#([1-9]\d*)", symbol)
    if match:
        return SYMBOLS[match[1]] + "#issuecomment-" + match[2]
    return SYMBOLS[symbol]


def require(condition, reason):
    if not condition:
        raise Invalid(reason)


class Loader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        keys = [self.construct_object(n, deep=True) for n, _ in node.value]
        require(
            all(isinstance(k, str) for k in keys) and len(set(keys)) == len(keys),
            "Duplicate or non-string key",
        )
        return super().construct_mapping(node, deep)


def document(path):
    raw = path.read_text()
    require(
        len(raw) < 200000
        and not any(
            isinstance(t, (yaml.AliasToken, yaml.AnchorToken, yaml.TagToken)) for t in yaml.scan(raw)
        ),
        "Unsupported YAML feature",
    )
    data = yaml.load(raw, Loader=Loader)
    json.dumps(data, allow_nan=False)
    jsonschema.Draft7Validator(SCHEMA).validate(data)
    require(path.stem == data["id"], "Filename must match id")
    return data


def visit(obj, resolve):
    if isinstance(obj, dict):
        return {k: visit(v, resolve) for k, v in obj.items()}
    if isinstance(obj, list):
        return [visit(v, resolve) for v in obj]
    if isinstance(obj, str) and obj.startswith("$"):
        match = REFERENCE.fullmatch(obj)
        require(match, "Invalid reference " + obj)
        return resolve(match[1], match[2])
    return obj


def validate(data, params):
    jsonschema.Draft7Validator(SCHEMA).validate(data)
    require(
        data["fixture"] in ("card", "scheduled", "github", "polled-intake", "planning", "forum"),
        "Unknown fixture",
    )
    require(len(data["steps"]) < 5000, "Too many steps")
    last = -1
    bindings = {"case": params}

    def check(key, field):
        require(key in bindings and field in bindings[key], f"Undefined reference {key}.{field}")

    for step in data["steps"]:
        require(last <= step["at"] <= 7 * 86400, "Time moved backwards or exceeded the fixture budget")
        last = step["at"]
        visit(step, check)
        if "send" in step:
            op = step["send"]
            require(op in INPUTS, "Unknown input " + op)
            if op.startswith(("github.", "staff.")):
                require(data["fixture"] in ("github", "planning", "forum"), "Wrong fixture")
            if op in ("operator.track", "github.plan"):
                require(data["fixture"] == "planning", "Wrong fixture")
            payload = step.get("with", {})
            fields = INPUTS[op].split()
            require(
                {f for f in fields if not f.endswith("?")} <= set(payload) <= {f.rstrip("?") for f in fields},
                "Wrong fields for " + op,
            )
            if op in ("operator.reply", "staff.post"):
                require(data["fixture"] == "forum", "Wrong fixture")
                require(isinstance(payload["body"], str), "Post a text message")
                require(type(payload.get("close", False)) is bool, "Use a boolean for close")
                require("card" not in payload or "title" in payload, "Attach a card to a new topic")
            if op == "operator.workflow":
                require(payload, "Supply the workflow.yaml fields to change")
            if op == "worker.reply":
                require(("raw" in payload) != ("result" in payload), "Supply raw or result")
                require("raw" not in payload or isinstance(payload["raw"], str), "raw must be text")
                require("reason" not in payload or isinstance(payload["reason"], str), "reason must be text")
                require(
                    "raw" not in payload or set(payload) == {"request", "raw"},
                    "raw cannot include other fields",
                )
                require(
                    "links" not in payload or isinstance(payload["links"], (list, dict)),
                    "Use a link array or named links",
                )
            if op == "github.comment":
                require(("request" in payload) != ("actor" in payload), "Supply a Worker request or a user")
                require(
                    payload["issue"] in ("I", "A", "B")
                    and type(payload["number"]) is int
                    and payload["number"] > 0
                    and isinstance(payload["text"], str),
                    "Invalid issue comment",
                )
            if op == "staff.reply":
                require(
                    payload["script"]
                    in (
                        "intake",
                        "inspect",
                        "confirm",
                        "close",
                        "reconcile",
                        "revise",
                        "approve_plan",
                        "stack",
                        "wait_for_merge",
                    ),
                    "Unknown script",
                )
            if op == "github.plan":
                require(
                    type(payload["priority"]) is int and isinstance(payload["children"], list), "Invalid plan"
                )
                require(all(s in ("A", "B") for s in payload["children"]), "Unknown task")
            for key in ("actor", "author"):
                if key in payload:
                    require(payload[key] in ("operator", "collaborator"), "Unknown actor")
        else:
            op = step["expect"]
            require(op in FIELDS, "Unknown observation " + op)
            require(set(step.get("match", {})) <= set(FIELDS[op].split()), "Unknown observation field")
            if "as" in step:
                key = step["as"]
                require(key not in bindings, "Duplicate binding")
                bindings[key] = FIELDS[op].split()


def equal(x, y):
    if type(x) is not type(y):
        return False
    if isinstance(x, list):
        return len(x) == len(y) and all(equal(a, b) for a, b in zip(x, y))
    if isinstance(x, dict):
        return x.keys() == y.keys() and all(equal(v, y[k]) for k, v in x.items())
    return x == y


def overlay(defaults, overrides):
    """Keep the original defaults unless a fixture explicitly changes a field."""
    if not isinstance(defaults, dict) or not isinstance(overrides, dict):
        return overrides
    return {**defaults, **{key: overlay(defaults.get(key), value) for key, value in overrides.items()}}


class Scenario:
    def __init__(self, path, data, params):
        validate(data, params)
        self.data = data
        self.params = params
        self.checked = set()
        self.bindings = {"case": params}
        settings = {}
        if data["fixture"] == "scheduled":
            settings = dict(
                slots=2, schedules=dict(plan=dict(agent="Architect", assignment="plan", cron="* * * * *"))
            )
        if data["fixture"] in ("github", "forum"):
            settings = dict(schedules=dict(intake=dict(agent="GitHubManager", cron="* * * * *")))
        if data["fixture"] == "planning":
            settings = dict(
                schedules=dict(
                    intake=dict(agent="GitHubManager", cron="*/10 * * * *"),
                    plan=dict(agent="Architect", assignment="plan", cron="0 8 * * *"),
                )
            )
        if data["fixture"] == "polled-intake":
            settings = dict(schedules=dict(intake=dict(agent="GitHubManager", cron="*/10 * * * *")))
        if "project" in data:
            settings = overlay(Project.parse(project(**settings)), data["project"])
        self.lab = Lab(path, **settings)
        self.online = True
        self.tape = []
        if data["fixture"] == "forum":
            with self.lab.store.transaction() as tx:
                for role in ("Technician", "RepairService", "ProjectManager"):
                    project_id = self.lab.project if role == "ProjectManager" else ""
                    tx.execute(
                        "INSERT INTO profiles VALUES(?,?,?,1)", "galere-" + role.lower(), role, project_id
                    )
        self.speaker = self.lab.profile
        staff.register_tool(self, lambda: (self.lab.service, self.speaker))

    def register_tool(self, **kw):
        assert kw["name"] == kw["schema"]["name"] == "galere_staff"
        self.handler = kw["handler"]

    def call(self, action, **data):
        reply = json.loads(self.handler({"action": action, "data": data}))
        self.lab.record("staff.tool", action=action, accepted=reply["ok"])
        assert reply["ok"], reply
        return reply["result"]

    def post(self, run, args):
        # The request, never a field from the scenario, selects the current
        # managed profile. Invoke the registered tool and follow its instructions.
        with self.lab.store.transaction(read=True) as tx:
            self.speaker = tx.one(
                "SELECT * FROM profiles WHERE role=? AND project=? AND managed=1",
                run["worker"],
                run["project"],
            )
        first = self.call("help")["first_read"]
        data = self.call(first["action"], **first.get("data", {}))
        if "title" in args:
            require(first["action"] == "cards" and not args.get("close"), "Open a topic during a scan")
            self.call("forum.create", **{k: args[k] for k in ("body", "title", "card") if k in args})
        else:
            require(first["action"] == "forum.read", "Reply during a Forum turn")
            assert data["id"] == run["context"]["forum"]["topic"]
            self.call(
                "forum.close" if args.get("close") else "forum.reply", topic=data["id"], body=args["body"]
            )

    def staff_script(self, script):
        self.speaker = self.lab.profile
        cards = self.call("cards")
        issues = self.lab.forge.issues
        assert ISSUE in issues
        if script == "reconcile":
            # Also exercise a Manager responding out of order. Dispatch must
            # use the published plan even when a lower-ranked card exists first.
            for url in issues:
                self.call("intake", issue=url)
            return
        if script == "intake":
            assert issues[ISSUE]["user"]["login"] == "operator"
            self.call("intake", issue=ISSUE)
            return
        card = next(c for c in cards if c["source"] == ISSUE)
        if script in {"stack", "wait_for_merge"}:
            dependent = self.call("intake", issue=SYMBOLS["A"])
            args = dict(card=dependent, dependencies=[card["id"]])
            if script == "stack":
                self.call("dependencies", **args)
            else:
                details = self.lab.forge.issue(SYMBOLS["A"])
                assert f"Blocked by {ISSUE}. Wait for merge" in details["comments_log"][-1]["body"]
                self.call("dependencies", **args, require_closed=[card["id"]])
                if any(c["id"] == dependent and c["stop"] == "blocked" for c in cards):
                    self.call("retry", card=dependent)
            return
        if script in {"revise", "approve_plan"}:
            assert card["destination"] == {"wait": "proposal"}
            comments = self.lab.forge.issue(ISSUE)["comments_log"]
            comment = next(c["html_url"] for c in reversed(comments) if c["user"]["login"] == "operator")
            if script == "revise":
                self.call("feedback", card=card["id"], evidence=comment)
            else:
                self.call("confirm", card=card["id"], comment=comment)
            return
        pr = self.lab.forge.pull(card["links"]["delivery"])
        assert pr["html_url"] == PR and pr["head"]["sha"] == HEAD
        if script == "inspect":
            assert pr["reviews"][-1]["user"]["login"] == "collaborator"
        elif script == "confirm":
            assert pr["reviews"][-1]["user"]["login"] == "operator"
            self.call("confirm", card=card["id"])
        else:
            assert script == "close" and pr["merged"]
            self.call("close", card=card["id"])

    def advance(self, target):
        lab = self.lab
        # In a polling replay, only the captured wake-ups drive the clock.
        # Automatically ticking at each due time would erase the delay.
        while self.online and self.data["fixture"] != "polled-intake":
            with lab.store.transaction(read=True) as tx:
                due = tx.one("SELECT min(due) AS due FROM schedules")["due"]
            if not due or due > lab.epoch + target:
                break
            lab.t = int(due) - lab.epoch
            lab.engine.tick()
            self.invariants()
        lab.t = target

    def send(self, op, args):
        lab = self.lab
        req = args.get("request")
        if req and op != "worker.redeliver":
            require(req in lab.pending, "No pending request " + str(req))
            run = lab.pending[req]
            kind = (
                "merge"
                if op in {"github.merge", "merge.finish"}
                else "staff"
                if op.startswith("staff.")
                else "worker"
            )
            require(run["kind"] == kind, "Wrong actor")
        if op == "gateway.crash":
            require(self.online, "Gateway already offline")
            lab.engine = lab.service = None
            self.online = False
        elif op == "gateway.start":
            require(not self.online, "Gateway already running")
            self.online = True
            lab.boot()
            lab.engine.tick()
        elif op == "operator.create":
            require(self.online, "Cannot reach operator API")
            lab.create()
        elif op == "operator.reply":
            require(self.online, "Cannot reach operator API")
            lab.operator("forum.reply", **args)
            lab.engine.deliver_forum(args["topic"])
        elif op == "operator.workflow":
            require(self.online, "Cannot reach operator API")
            with lab.store.transaction(read=True) as tx:
                current = tx.project(lab.project)
            pair = documents.separate(current["config"])
            updated = overlay(pair["workflow"], args)
            config = documents.runtime(pair["project"], updated)
            lab.operator("configure", revision=current["revision"], config=config)
        elif op == "operator.track":
            require(self.online, "Cannot reach operator API")
            lab.operator("card.track", card=args["card"])
        elif op == "merge.finish":
            lab.reply(req)
        elif op == "worker.reply":
            result = args.get("result", "ready")
            require("raw" in args or result in run["context"].get("contract", {}), "Unknown result")
            fields = {}
            if "reason" in args:
                fields["reason"] = args["reason"]
            if "links" in args:
                refs = args["links"]
                pairs = (
                    refs.items() if isinstance(refs, dict) else zip(("task", "delivery"), refs, strict=True)
                )
                fields["links"] = {k: url_for(v) for k, v in pairs}
            lab.reply(req, result, raw=args.get("raw"), **fields)
        elif op == "worker.redeliver":
            require(req in lab.completed, "Unobserved completion")
            complete(lab.store, req, lab.completed[req])
        elif op == "host.memory":
            lab.metrics["available_mib"] = args["available_mib"]
        elif op == "health.sample":
            lab.engine.sample()
        elif op == "staff.post":
            self.post(run, args)
            lab.reply(req)
        elif op == "staff.reply":
            require(run["worker"] == "GitHubManager", "Only the Manager performs scans")
            self.staff_script(args["script"])
            lab.reply(req)
        elif op == "github.open":
            lab.forge.open(SYMBOLS[args["issue"]], args["author"], args["label"])
        elif op == "github.label":
            lab.forge.label(SYMBOLS[args["issue"]], args["label"])
        elif op == "github.comment":
            url = SYMBOLS[args["issue"]]
            link = url_for(f"{args['issue']}#{args['number']}")
            notes = lab.forge.issues[url]["comments_log"]
            require(not any(c["html_url"] == link for c in notes), "Duplicate comment")
            body = re.sub(r"\{([IAB](?:#\d+)?)\}", lambda m: url_for(m[1]), args["text"])
            if req:
                author = run["config"]["identity"]["demo/project"]
                body += "\n" + prompts.signature(run)
                lab.forge.write("comment", author, url=link)
            else:
                author = args["actor"]
            notes.append(item(author, link, body, created_at=f"{lab.t:012.3f}"))
        elif op == "github.plan":
            url = SYMBOLS[args["issue"]]
            assert run["config"]["role"] == "Architect"
            assert any(o["links"]["task"] == url for o in run["context"]["planning"]["objectives"])
            actor = run["config"]["identity"]["demo/project"]
            lines = [
                "Galère plan / build",
                f"Priority: {args['priority']}",
                "Status: tracking",
                *(f"- [ ] {SYMBOLS[s]} Required action" for s in args["children"]),
                prompts.signature(run),
            ]
            link = url + "#issuecomment-1"
            lab.forge.issues[url]["comments_log"].append(item(actor, link, "\n".join(lines)))
            lab.record("github.writes", actor=actor, action="plan", url=link)
        elif op.startswith("github."):
            url, head = SYMBOLS[args["pr"]], SYMBOLS[args["head"]]
            if op == "github.approve":
                lab.forge.approve(args["actor"], url, head)
            elif op == "github.publish":
                lab.forge.publish(run, url, SYMBOLS[args["issue"]], head)
            elif op == "github.report":
                lab.forge.report(run, url, head)
            elif op == "github.merge":
                lab.forge.merge(run, url, head)
        if self.online and op in {
            "scheduler.wake",
            "operator.create",
            "worker.reply",
            "worker.redeliver",
            "merge.finish",
            "staff.reply",
            "staff.post",
        }:
            lab.engine.tick(
                timers=op == "scheduler.wake"
                and self.data["fixture"] in ("polled-intake", "planning", "forum")
            )

    def observations(self, op):
        lab = self.lab
        if op == "github.issues":
            aliases = {v: k for k, v in SYMBOLS.items()}
            return [
                {"issue": aliases[k], "closed": i["state"] == "closed"} for k, i in lab.forge.issues.items()
            ]

        def normalize(r):
            r = dict(r)
            for key in ("start", "finish", "at"):
                if key in r and r[key] is not None:
                    r[key] -= lab.epoch
                    if int(r[key]) == r[key]:
                        r[key] = int(r[key])
            return r

        if op in ("worker.request", "worker.attach", "staff.request", "github.writes", "merge.start"):
            aliases = {v: k for k, v in SYMBOLS.items()}
            return [
                {**i, "links": [aliases.get(k, k) for k in i.get("links", [])]}
                for i in lab.trace
                if i["operation"] == op
            ]
        if op in ("forum.topics", "forum.posts"):
            if self.data["fixture"] != "forum":
                return []
            rows = lab.service.read("forum.list", {"status": "all"})["rows"]
            if op == "forum.topics":
                return [dict(r, closed=r["closed"] is not None, unread=bool(r["unread"])) for r in rows]
            return [
                normalize(dict(post, closing=bool(post["closing"])))
                for r in rows
                for post in lab.service.read("forum.read", {"topic": r["id"]})["posts"]
            ]
        if op == "cards":
            return [
                dict(row, captured=bool(row["snapshot"])) for row in lab.service.read("overview", {})["cards"]
            ]
        with lab.store.transaction(read=True) as tx:
            if op == "active":
                return tx.all(
                    "SELECT id AS run,worker,request,session FROM runs WHERE kind='worker' AND handled=0"
                )
            if op == "slots":
                return [dict(used=slots(tx, lab.project))]
            if op in ("timeline", "samples", "occurrences"):
                return [normalize(r) for r in views.stats(tx, lab.project, lab.epoch - 1, lab.now())[op]]
            return [normalize({**r, **r["details"]}) for r in tx.all("SELECT * FROM events WHERE kind=?", op)]

    def invariants(self):
        rows = self.lab.board()
        active = self.observations("active")
        assert len(active) == self.observations("slots")[0]["used"]
        assert len(set(r["run"] for r in active)) == len(active)
        for card in rows.values():
            if card["closed"] and card["source"]:
                assert card["acceptance"] and self.lab.forge.issues[card["source"]]["state"] == "closed"
        return {
            "active": active,
            "cards": [
                (
                    k,
                    r["active_pipeline"],
                    r["node"],
                    r["closed"],
                    r["hold"],
                    r["stop"],
                    r["run_state"],
                    r["waiting"],
                )
                for k, r in rows.items()
            ],
        }

    def play(self):
        for number, instruction in enumerate(self.data["steps"], 1):
            try:
                step = visit(instruction, lambda key, field: self.bindings[key][field])
                self.advance(step["at"])
                if "send" in step:
                    self.send(step["send"], step.get("with", {}))
                else:
                    rows = self.observations(step["expect"])
                    matches = [
                        r
                        for r in rows
                        if all(k in r and equal(r[k], v) for k, v in step.get("match", {}).items())
                    ]
                    assert len(matches) == step["count"], (
                        f"expected {step['count']} matches, got {len(matches)}"
                    )
                    self.checked.update(i["request"] for i in matches if i.get("request"))
                    if "as" in step:
                        self.bindings[step["as"]] = matches[0]
                self.tape.append(self.invariants())
            except Invalid:
                raise
            except Exception as exc:
                digest = hashlib.sha256(json.dumps(self.data, sort_keys=True).encode()).hexdigest()[:10]
                around = [{k: v for k, v in i.items() if k != "prompt"} for i in self.lab.trace[-5:]]
                with self.lab.store.transaction(read=True) as tx:
                    due = tx.all("SELECT * FROM schedules")
                raise AssertionError(
                    f"{self.data['id']}@{digest} {self.params} step {number} t={self.lab.t} "
                    f"{instruction}: {exc}\n{self.invariants()}, timers={due}, trace={around}"
                ) from exc
        require(not self.lab.pending.keys() - self.checked, "Unchecked pending request")
        return self.tape, self.lab.trace, [self.observations(k) for k in FIELDS]
