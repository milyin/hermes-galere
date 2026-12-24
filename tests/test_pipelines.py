"""Exercise the published graph through configuration, dispatch and the operator API."""

from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from galere import cards, migration, prompts, protocol, runtime, workspace
from galere import pipelines as flow
from galere.config import Project
from galere.github import GitHubResponseError, Unavailable
from galere.projects import History
from galere.store import Error, encode

from .fake import HEAD, ISSUE, PR, Lab, legacy_document, project
from .test_manager import deliver, intake
from .test_planning import CHILD, SECOND, approve, assessment, candidate, objective
from .test_projects import config
from .test_reports import REPORT, comment, propose


def named():
    cfg = Project.parse(project())
    roles = {"Developer": "Builder", "Reviewer": "Auditor", "Architect": "Planner", "Merger": "Integrator"}
    cfg["workers"] = {roles[k]: v for k, v in cfg["workers"].items()}
    cfg["workers"]["Tester"] = {"role": "Custom", "prompt": "Compare the release benchmarks."}
    for step in cfg["steps"].values():
        step["worker"] = roles[step["worker"]]
    standard, report, umbrella = cfg["pipelines"].values()
    cfg.update(
        pipelines={"ship": standard, "research": report, "release": umbrella},
        default_pipeline="ship",
        umbrella_pipeline="release",
    )
    s = standard["states"]
    s["develop"]["on"]["report"]["pipeline"] = "research"
    cfg["steps"]["develop"]["choices"]["needs_benchmark"] = {
        "prompt": "Measure throughput first.",
        "publish": "delivery",
        "require": ["reason"],
    }
    cfg["steps"]["benchmark"] = {
        "worker": "Tester",
        "prompt": "Measure sustained load.\n\n{{choices}}",
        "choices": {
            "ready": {"prompt": "Request review."},
            "decline": {"prompt": "Request fixes."},
            "blocked": {"prompt": "Explain what is missing."},
        },
    }
    s["develop"]["on"]["needs_benchmark"] = flow.to("benchmark")
    s["benchmark"] = {
        "step": "benchmark",
        "on": {"ready": flow.to("audit"), "decline": flow.to("develop"), "blocked": {"wait": "resolution"}},
    }
    s["develop"]["on"]["ready"]["to"] = "audit"
    s["audit"] = s.pop("review")
    s["audit"]["on"]["decline"] = {"to": "benchmark"}
    return cfg


def test_renamed_graph_dispatch_and_custom_tester_branch(tmp_path):
    lab = Lab(tmp_path, **named())
    card = intake(lab)
    dev = lab.active("Builder")
    assert set(dev["context"]["contract"]) == {"ready", "report", "blocked", "needs_benchmark"}
    assert "Measure throughput first." in lab.trace[-1]["prompt"]
    lab.forge.publish(dev)
    lab.act("Builder", "needs_benchmark", links=dict(task=ISSUE, delivery=PR), reason="Hot path")
    tester = lab.active("Tester")
    assert "Measure sustained load." in lab.trace[-1]["prompt"]
    assert lab.board()[card]["node"] == "benchmark"
    lab.act("Tester")
    auditor = lab.active("Auditor")
    assert auditor["config"]["step"] == "audit"
    lab.act("Auditor", "decline", reason="Check memory as well")
    assert lab.active("Tester")["session"] == tester["session"]
    assert "Check memory as well" in lab.trace[-1]["prompt"]
    lab.act("Tester")
    lab.forge.report(lab.active("Auditor"))
    lab.act("Auditor", "accept")
    assert not lab.pending and lab.service.read("overview", {})["notices"][0]["url"] == PR
    lab.forge.approve()
    lab.tool("confirm", card=card)
    lab.engine.dispatch()
    lab.forge.merge(lab.active("Integrator"))
    lab.act("Integrator")
    lab.tool("close", card=card)
    assert lab.board()[card]["closed"]
    history = lab.service.read("detail", {"card": card})["events"]
    steps = [e["details"] for e in reversed(history) if e["kind"] == "pipeline.transition"]
    assert [s["step"] for s in steps] == [
        "develop",
        "benchmark",
        "audit",
        "benchmark",
        "audit",
        "decision",
        "merge",
        "close",
    ]
    assert all(s["pipeline"] == s["destination"] == "ship" for s in steps)
    assert len({s["revision"] for s in steps}) == 1


def test_captured_handoff_and_restart_with_current_settings(tmp_path):
    spec = named()
    spec["workers"]["Planner"]["model"] = "original-model"
    lab = Lab(tmp_path, **spec)
    card = intake(lab)
    before = lab.board()[card]
    saved = before["snapshot"]
    assert set(saved["pipelines"]) == {"ship", "research"}
    assert "assess" not in saved["steps"] and "propose" in saved["steps"]
    previous = config(lab)
    cfg = previous["config"]
    cfg["workers"]["Planner"].update(model="other-model", prompt="Use the new briefing style.")
    cfg["steps"]["propose"]["prompt"] = "Use this for fresh work. {{choices}}"
    cfg["steps"]["develop"]["choices"]["report"]["prompt"] = "Revised result"
    lab.operator("configure", revision=previous["revision"], config=cfg)
    dev = lab.active("Builder")
    comment(lab, REPORT, "example[bot]", "Finding\n" + prompts.signature(dev), 1)
    lab.act("Builder", "report", links=dict(task=ISSUE, report=REPORT))
    row = lab.board()[card]
    assert row["active_pipeline"] == "research" and row["pipeline"] == "ship"
    assert row["snapshot"]["revision"] == saved["revision"]
    assert all(before[k] == row[k] for k in ("generation", "source", "priority", "dependencies"))
    assert lab.active("Planner")["config"]["model"] == saved["workers"]["Planner"]["model"]
    assert "Use the new briefing style." not in lab.trace[-1]["prompt"]
    assert "Use this for fresh work." not in lab.trace[-1]["prompt"]
    propose(lab, worker="Planner")
    assert lab.board()[card]["node"] == "decision"
    history = lab.service.read("detail", {"card": card})
    assert len(history["sessions"]) == 2
    assert any(
        e["details"].get("destination") == "research" and e["details"]["pipeline"] == "ship"
        for e in history["events"]
    )
    lab.operator("card.restart", card=card)
    workspace.clean(lab.store)
    lab.engine.tick()
    assert lab.active("Builder")["session"] != dev["session"]
    assert "Revised result" in lab.trace[-1]["prompt"]
    assert lab.board()[card]["snapshot"]["revision"] != saved["revision"]
    assert not lab.service.read("overview", {})["notices"]


def test_reply_preview_does_not_run_a_worker_or_write_data(tmp_path):
    lab = Lab(tmp_path, **named())
    data = {"config": config(lab)["config"], "pipeline": "ship", "state": "develop"}

    def inspect(raw):
        return lab.service.read("preview", {**data, "reply": raw})

    before = lab.service.read("overview", {})["events"]
    result = inspect('{"request":"preview","status":"report"}')
    assert result["field"] == "/links/report"
    Draft202012Validator.check_schema(result["schema"])
    answer = {
        "request": "preview",
        "status": "report",
        "links": {"task": "work:example", "report": "work:result"},
    }
    good = inspect(encode(answer))
    assert good["destination"] == {"pipeline": "research"}
    assert inspect(encode({**answer, "request": "old"}))["field"] == "/request"
    assert inspect(encode({**answer, "status": "accept"}))["field"] == "/status"
    assert inspect(encode({**answer, "links": {"report": "x"}}))["field"] == "/links/task"
    assert inspect(encode({**answer, "status": "needs_benchmark"}))["field"] == "/reason"
    assert inspect(encode({**answer, "links": {**answer["links"], "delivery": "x"}}))["field"] == "/links"
    assert not lab.pending and not lab.board()
    assert lab.service.read("overview", {})["events"] == before
    with pytest.raises(Error, match="sample"):
        lab.service.read("preview", {**data, "links": [{}]})


@pytest.mark.parametrize(
    "raw",
    [
        "{}",
        '{"request":"preview","status":"blocked","reason":" "}',
        '{"request":"preview","status":"ready","status":"report"}',
        "NaN",
        "null",
        "[]",
        '{"request":"preview","status":[]}',
        '{"request":"preview","status":"ready","other":1}',
        '{"request":"preview","status":"ready","links":[]}',
        '{"request":"preview","status":"ready","links":{"task":"x","delivery":42}}',
        '{"request":"preview","status":"ready","links":{"task":"x","delivery":"  "}}',
    ],
)
def test_bad_envelope_is_recoverable(raw):
    result = protocol.preview(named(), {"pipeline": "ship", "state": "develop", "reply": raw})
    assert "destination" not in result and result["field"].startswith("/")


@pytest.mark.parametrize(
    ("path", "replacement", "message"),
    [
        ("entry", "missing", "entry"),
        ("states.develop.on.ready.to", "missing", "destination"),
        ("states.audit.step", "missing", "exists in Operations"),
        ("states.audit.worker", "Builder", "Edit instructions in Operations"),
        ("states.develop.on", {"ready": {"to": "audit"}}, "destination for blocked"),
        (
            "states.develop.on.report",
            {"pipeline": "research", "require": ["links.delivery-2"]},
            "Set required fields",
        ),
        ("states.develop.on.typo", {"to": "audit"}, "choices defined"),
        ("states.develop.on.ready", {"to": "audit", "pipeline": "research"}, "exactly one"),
        ("states.develop.on.ready", {"pipeline": "research"}, "investigation report"),
        ("states.develop.on.ready", {"to": "merge"}, "without delivery evidence"),
        ("states.develop.on.ready", {"to": "close"}, "without verified evidence"),
        ("states.develop.on.ready", {"complete": True}, "verified closure"),
        ("states.develop.on.ready", {"to": "audit", "require": ["unknown"]}, "Set required fields"),
        ("states.decision.on.approve", {"to": "decision"}, "Unreachable"),
        ("states.decision.on.approve", {"to": "close"}, "Unreachable"),
        ("states.decision.on", {"approve": {"to": "merge"}}, "every declared"),
        ("states.audit.on.decline", {"to": "decision"}, "declined review"),
        ("states.develop.assignment", ["develop"], "Edit instructions in Operations"),
    ],
)
def test_invalid_graph_paths_rejected_before_save(path, replacement, message):
    cfg = named()
    state = cfg["pipelines"]["ship"]
    *keys, field = path.split(".")
    for key in keys:
        state = state[key]
    state[field] = replacement
    with pytest.raises(Error, match=message):
        Project.parse(cfg)


def test_report_author_cannot_review_their_own_findings():
    cfg = named()
    cfg["steps"]["propose"]["worker"] = "Builder"
    with pytest.raises(Error, match="different Worker for independent review"):
        Project.parse(cfg)


def test_publication_requires_its_link_and_wait_does_not_change_the_contract():
    cfg = named()
    cfg["steps"]["develop"]["choices"]["blocked"].pop("require")
    snap = flow.capture(Project.parse(cfg), "ship")
    assert protocol.contract(snap)["report"]["require"] == ["links.report"]
    assert protocol.contract(snap)["blocked"]["require"] == []


def test_graph_rejects_automatic_cycles_and_non_independent_review():
    cfg = named()
    states = cfg["pipelines"]["release"]["states"]
    cfg["steps"]["verify_goal"]["worker"] = "Planner"
    with pytest.raises(Error, match="different Worker"):
        Project.parse(cfg)
    cfg["steps"]["verify_goal"]["worker"] = "Auditor"
    states["assess"]["on"]["more_work"]["to"] = "decision"
    with pytest.raises(Error, match="without reviewed"):
        Project.parse(cfg)
    states["assess"]["on"]["more_work"]["to"] = "tasks"
    states["tasks"]["on"]["done"] = flow.to("worklist")
    states["worklist"] = flow.operation("subtasks", done="tasks")
    cfg["pipelines"]["release"]["entry"] = "assess"
    with pytest.raises(Error, match="automatic loop|directly after"):
        Project.parse(cfg)


def test_invalid_then_corrected_same_session_logs_and_stats(tmp_path):
    lab = Lab(tmp_path, **named())
    card = intake(lab)
    leaked = "ghs_" + "abc" * 12
    first = lab.act("Builder", "report", reason=leaked)
    again = lab.active("Builder")
    assert again["request"] != first["request"] and again["session"] == first["session"]
    assert "/links/report" in lab.trace[-1]["prompt"] and "Do not post it again" in lab.trace[-1]["prompt"]
    lab.act("Builder", "needs_benchmark", links={"task": ISSUE, "delivery": PR})
    lab.forge.publish(lab.active("Builder"))
    lab.act("Builder", "needs_benchmark", links={"task": ISSUE, "delivery": PR}, reason="Stress case")
    assert lab.board()[card]["node"] == "benchmark"
    faults = lab.service.read("stats", {"project": lab.project})["validation"]
    assert [r["field"] for r in faults] == ["/reason", "/links/report"]
    assert [r["attempt"] for r in faults] == [2, 1]
    assert all(
        r["step"] == "develop" and r["pipeline"] == "ship" and r["outcome"] == "needs_benchmark"
        for r in faults
    )
    assert all(r["revision"] and r["model"] and r["harness"] and r["version"] for r in faults)
    log = lab.service.read("session", {"run": first["id"]})
    assert leaked not in encode(log) and "[redacted]" in encode(log)
    assert leaked not in encode(faults)


def test_outage_retries_evidence_without_repeating_the_worker(monkeypatch):
    checks, log = [], []

    class Log:
        def write(self, *args):
            log.append(args)

    faults = [
        Unavailable("Network"),
        GitHubResponseError(429, "GET", "/issues/1"),
        GitHubResponseError(502, "GET", "/issues/1"),
    ]

    def verify():
        if faults:
            raise faults.pop(0)
        return "verified"

    monkeypatch.setattr(runtime.time, "sleep", lambda _s: None)
    assert runtime.verify_available(verify, lambda: checks.append(1), Log()) == "verified"
    assert len(checks) >= 7 and len(log) == 3
    with pytest.raises(GitHubResponseError):
        runtime.verify_available(
            lambda: (_ for _ in ()).throw(GitHubResponseError(422, "GET", "/issues/1")), lambda: None, Log()
        )


def test_priorities_do_not_discard_independent_approval(tmp_path):
    lab, card, note, _ = candidate(tmp_path)
    decision = approve(lab, card)
    lab.tool("confirm", card=card, comment=decision["html_url"])
    previous = lab.board()[card]["acceptance"]
    note["body"] = note["body"].replace("Priority: 900", "Priority: 888")
    note["updated_at"] = "2026-01-03T08:00:00Z"
    lab.reconcile_sources()
    assert lab.board()[card]["effective"] == 888
    assert lab.board()[card]["acceptance"] == previous
    lab.tool("close", card=card)
    assert lab.board()[card]["closed"]


def test_reopened_or_new_member_invalidates_goal_review(tmp_path):
    lab, card, note, _ = candidate(tmp_path)
    approve(lab, card)
    lab.forge.open(SECOND)
    note["body"] = note["body"].replace("Status: verify", "Status: tracking\n- [ ] " + SECOND)
    lab.reconcile_sources()
    row = lab.board()[card]
    assert (
        row["node"] == "tasks"
        and row["unfinished"] == [SECOND]
        and row["subtasks"][SECOND] == "awaiting intake"
    )
    assert not lab.service.read("overview", {})["notices"]
    del lab.forge.issues[SECOND]
    lab.reconcile_sources()
    assert lab.board()[card]["subtasks"][SECOND] == "lookup failed"
    lab.engine.tick(timers=False)
    assert not lab.pending
    lab.forge.open(SECOND)
    lab.forge.issues[SECOND]["state"] = "closed"
    lab.reconcile_sources()
    lab.engine.tick(timers=False)
    assert lab.active("Architect")["card"] == card
    assert lab.active("Architect")["context"]["assessment"]["subtasks"][SECOND] == "closed"


def test_missing_intake_label_is_visible_only_before_admission(tmp_path):
    lab, card, note, _ = candidate(tmp_path)
    approve(lab, card)
    lab.forge.open(SECOND, label="backlog")
    note["body"] = note["body"].replace("Status: verify", "Status: tracking\n- [ ] " + SECOND)
    lab.reconcile_sources()
    assert lab.board()[card]["subtasks"][SECOND] == "not selected"
    assert lab.board()[card]["unfinished"] == [SECOND]
    lab.engine.tick(timers=False)
    assert not lab.pending
    lab.forge.label(SECOND, "Build")
    lab.reconcile_sources()
    assert lab.board()[card]["subtasks"][SECOND] == "awaiting intake"
    member = lab.tool("intake", issue=SECOND)
    lab.forge.issues[SECOND]["labels"] = []
    lab.reconcile_sources()
    assert lab.board()[card]["subtasks"][SECOND] == "work"
    lab.engine.tick(timers=False)
    assert lab.active("Developer")["card"] == member


def test_membership_cycle_cannot_deadlock_an_existing_graph(tmp_path):
    lab = Lab(tmp_path)
    first = objective(lab)
    other = objective(lab, CHILD)
    lab.engine.tick()
    note = assessment(lab, lab.active("Architect"))
    lab.act("Architect", "more_work", links={"task": ISSUE, "plan": note["html_url"]})
    assert lab.active("Architect")["card"] == other
    cycle = assessment(lab, lab.active("Architect"), CHILD, children=[ISSUE])
    lab.act("Architect", "more_work", links={"task": CHILD, "plan": cycle["html_url"]})
    assert "cycle" in lab.active("Architect")["context"]["previous_error"]
    assert lab.board()[other]["plan"] == {}
    assert lab.board()[first]["unfinished"] == [CHILD]
    with pytest.raises(Error, match="cycle"):
        lab.operator("card.dependencies", card=other, dependencies=[first])


def test_nested_release_requires_a_fresh_global_review_with_no_schedule(tmp_path):
    """Two passing adapters using incompatible interfaces must not pass the release."""
    lab = Lab(tmp_path, **named())
    root = objective(lab)
    left = objective(lab, CHILD)
    right = objective(lab, SECOND)
    shared = ISSUE + "3"
    repair = ISSUE + "4"
    lab.forge.open(shared)
    lab.forge.issues[ISSUE]["body"] = "Both adapters must use one common API."
    lab.engine.tick()

    def allocate(card, tasks, priority):
        source = lab.board()[card]["source"]
        run = lab.active("Planner")
        assert run["card"] == card and "planning" not in run["context"]
        note = assessment(lab, run, source, children=tasks, priority=priority)
        lab.act("Planner", "more_work", links=dict(task=source, plan=note["html_url"]))

    allocate(root, [CHILD, SECOND], 991)
    allocate(left, [shared], 813)
    allocate(right, [shared], 851)
    child = lab.tool("intake", issue=shared)
    assert lab.tool("intake", issue=shared) == child
    board = lab.board()
    assert board[child]["effective"] == 991 and set(board[child]["parents"]) == {left, right}
    assert not board[child]["dependencies"]
    lab.engine.tick()
    lab.act("Builder", "blocked", reason="Awaiting access")
    assert lab.board()[right]["subtasks"][shared] == "blocked" and not lab.pending
    lab.operator("card.park", card=child)
    lab.engine.tick()
    assert not lab.pending and lab.board()[left]["subtasks"][shared] == "parked"
    lab.operator("card.delete", card=child)
    lab.engine.tick()

    def examine(card, tasks, *, decline=False, index=2):
        run = lab.active("Planner")
        assert run["card"] == card
        source = lab.board()[card]["source"]
        note = assessment(
            lab, run, source, children=tasks, verify=True, extra="Evidence for every criterion " + str(index)
        )
        plan = note["html_url"]
        lab.act("Planner", links={"task": source, "plan": plan})
        reviewer = lab.active("Auditor")
        assert reviewer["card"] == card
        assert "entire objective, including a global release" in lab.trace[-1]["prompt"]
        report = source + f"#issuecomment-{index}"
        reason = "Incompatible APIs" if decline else "Shared interface tested"
        comment(
            lab,
            report,
            "example[bot]",
            f"{reason} {plan} at {HEAD}\n" + prompts.signature(reviewer),
            index,
            source=source,
        )
        lab.act(
            "Auditor",
            "decline" if decline else "accept",
            reason=reason,
            links={"task": source, "plan": plan, "report": report},
        )
        return run, reviewer

    def close(card, n=3):
        source = lab.board()[card]["source"]
        url = source + f"#issuecomment-{n}"
        comment(lab, url, "operator", "I authorize closure of this entire objective", n, source=source)
        lab.tool("confirm", card=card, comment=url)
        lab.tool("close", card=card)
        assert lab.board()[card]["closed"]

    assert lab.active("Planner")["context"]["assessment"]["subtasks"] == {shared: "deleted"}
    examine(left, [shared])
    assert lab.board()[right]["node"] == "assess"
    close(left)
    assert lab.board()[root]["unfinished"] == [SECOND]
    examine(right, [shared])
    close(right)
    lab.engine.tick()
    original, rejected = examine(root, [CHILD, SECOND], decline=True)
    assert lab.active("Planner")["session"] == original["session"]
    assert "Incompatible APIs" in lab.trace[-1]["prompt"]
    assert lab.board()[root]["node"] == "assess" and not lab.board()[root]["acceptance"]
    with pytest.raises(Error):
        lab.tool("confirm", card=root, comment=CHILD + "#issuecomment-3")
    with pytest.raises(Error):
        lab.tool("close", card=root)
    assert lab.forge.issues[ISSUE]["state"] == "open"
    lab.forge.open(repair)
    allocate(root, [CHILD, SECOND, repair], 991)
    assert lab.board()[root]["unfinished"] == [repair] and not lab.pending
    fix = lab.tool("intake", issue=repair)
    lab.engine.tick()
    lab.forge.publish(lab.active("Builder"), issue=repair)
    lab.act("Builder", links=dict(task=repair, delivery=PR))
    lab.forge.report(lab.active("Auditor"))
    lab.act("Auditor", "accept")
    lab.forge.approve()
    lab.tool("confirm", card=fix)
    lab.engine.tick()
    lab.forge.merge(lab.active("Integrator"))
    lab.act("Integrator")
    lab.tool("close", card=fix)
    lab.engine.tick()
    _, second = examine(root, [CHILD, SECOND, repair], index=4)
    assert second["session"] == rejected["session"] and second["request"] != rejected["request"]
    assert lab.board()[root]["node"] == "decision"
    close(root, n=5)
    assert not lab.pending and all(r["closed"] for r in lab.board().values())
    assert all(r["operation"] != "worker.request" or r["session"] for r in lab.trace)


def legacy_config(lab, card, *, snapshot=None):
    """Use a real v1 project document in both durable stores before reboot."""
    cfg = config(lab)["config"]
    cfg["default_pipeline"] = "standard"
    for field in ("steps", "choice_presets", "loop_limit", "umbrella_pipeline"):
        cfg.pop(field)
    old = {"steps": ["Developer", "Reviewer"], "delivery": "Merger", "tracking": False}
    cfg.update(
        version=1,
        pipelines={
            "standard": old,
            "planning": {"steps": ["Architect", "QA"], "delivery": "Merger", "tracking": True},
        },
    )
    cfg["workers"]["QA"] = {**cfg["workers"]["Reviewer"], "role": "QA"}
    cfg["schedules"] = {
        "plan": dict(agent="Architect", cron="0 8 * * *", enabled=False),
        "qa": dict(agent="QA", cron="0 6 * * *", enabled=True),
    }
    rev = legacy_document(History(lab.store, lab.project), cfg)
    with lab.store.transaction() as tx:
        tx.execute("UPDATE projects SET config=?,revision=? WHERE id=?", encode(cfg), rev, lab.project)
        cards.change(tx, tx.card(card), pipeline="standard", snapshot=snapshot or old)
    return rev


def test_migration_preserves_operator_review_and_disabled_schedule_once(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    prior = lab.service.read("detail", {"card": card})
    with lab.store.transaction(read=True) as tx:
        notices = tx.all("SELECT * FROM notices ORDER BY id")
    old_rev = legacy_config(lab, card)
    lab.boot()
    new = config(lab)
    assert new["revision"] != old_rev and new["config"]["version"] == 3
    assert "QA" not in new["config"]["workers"]
    assert not new["config"]["schedules"]["plan"]["enabled"] and "qa" not in new["config"]["schedules"]
    current = lab.service.read("detail", {"card": card})
    assert current["sessions"] == prior["sessions"] and current["card"]["node"] == "decision"
    assert current["card"]["generation"] == prior["card"]["generation"]
    with lab.store.transaction(read=True) as tx:
        assert all(n in tx.all("SELECT * FROM notices") for n in notices)
    lab.boot()
    assert config(lab) == new
    lab.forge.approve()
    lab.tool("confirm", card=card)
    lab.engine.dispatch()
    assert lab.active("Merger")["card"] == card


def test_finished_v1_reply_collected_after_upgrade_only_once(tmp_path):
    from galere.scheduler import complete

    lab = Lab(tmp_path)
    card = intake(lab)
    lab.forge.publish(lab.active("Developer"))
    lab.act("Developer", links={"task": ISSUE, "delivery": PR})
    run = lab.active("Reviewer")
    lab.forge.report(run)
    legacy_config(lab, card)
    ctx = deepcopy(run["context"])
    ctx.pop("contract")
    cfg = {
        key: value
        for key, value in run["config"].items()
        if key not in {"checks", "publications", "definition"}
    }
    with lab.store.transaction() as tx:
        tx.execute("UPDATE runs SET context=?,config=? WHERE id=?", encode(ctx), encode(cfg), run["id"])
    complete(lab.store, run["request"], encode({"request": run["request"], "status": "approved"}))
    lab.boot()
    assert lab.engine.collect(run["request"]) and not lab.engine.collect(run["request"])
    assert lab.board()[card]["node"] == "decision"
    bad = {"request": run["request"], "status": "approved", "links": {"task": "wrong"}}
    with pytest.raises(Error, match="original"):
        migration.old_reply(encode(bad), {**run, "context": ctx})


def test_migration_does_not_replace_custom_names_or_routing_order():
    old = project(
        routes={"urgent": "umbrella", "minor": "Report"},
        pipelines={
            "standard": {},
            "planning": {"steps": ["Architect", "QA"], "tracking": True},
            "umbrella": {"steps": ["Reviewer"]},
            "Report": {"steps": ["Developer"]},
        },
    )
    cfg = Project.parse(old)
    assert cfg["umbrella_pipeline"] == "umbrella2"
    assert list(cfg["routes"].items()) == [("urgent", "umbrella"), ("minor", "Report")]
    assert cfg["pipelines"]["umbrella"]["entry"] == "review"
    assert cfg["pipelines"]["Report"]["entry"] == "develop"
    assert cfg["pipelines"]["develop"]["states"]["check_report"]["on"]["verified"] == {"pipeline": "Report2"}
    assert Project.parse(cfg) == cfg


def test_unused_custom_signals_remain_available_as_presets():
    cfg = Project.parse(
        project(signals={"measure": {"description": "Measure throughput.", "require": ["links.delivery"]}})
    )
    assert cfg["choice_presets"] == {
        "measure": {"prompt": "Measure throughput.", "require": ["links.delivery"]}
    }


def test_upgrading_a_team_without_delivery_reviewer_preserves_verification_settings():
    cfg = project(
        workers={
            "Reviewer": {"role": "Custom"},
            "Developer": {"role": "Developer"},
            "Architect": {"role": "Architect"},
            "Checker": {"role": "QA", "model": "special", "prompt": "Retired"},
            "Merger": {"role": "Merger"},
        },
        pipelines={
            "standard": {"steps": ["Developer", "Checker"]},
            "planning": {"steps": ["Architect", "Checker"], "tracking": True},
        },
        repositories=[{"name": "demo/project", "identities": {"Checker": "default"}}],
    )
    migrated = Project.parse(cfg)
    assert migrated["steps"]["verify_goal"]["worker"] == "Reviewer2"
    assert migrated["steps"]["review"]["worker"] == "Reviewer2"
    assert migrated["workers"]["Reviewer2"]["model"] == "special"
    assert migrated["workers"]["Reviewer2"]["prompt"] == ""
    assert migrated["repositories"][0]["identities"] == {"Reviewer2": "default"}
    assert "Checker" not in migrated["workers"]


def test_migration_quarantines_only_the_drifted_project_and_recovers_once(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    other = lab.service.projects.create(project(name="Another project"), paused=False)
    before = legacy_config(lab, card)
    path = History(lab.store, lab.project).path / "project.json"
    original = path.read_text()
    path.write_text(original.replace('"name": "Test"', '"name": "Local edit"'))
    lab.boot()
    lab.boot()
    old = config(lab)
    assert old["paused"] and old["revision"] == before and old["config"]["version"] == 1
    assert "Local edit" in path.read_text()
    view = lab.service.read("overview", {})
    assert view["project"]["id"] == other and len(view["upgrades"]) == 1
    assert "differ" in view["upgrades"][0]["problem"]
    assert len([e for e in lab.service.read("activity", {}) if e["kind"] == "config.migration_failed"]) == 1
    with pytest.raises(Error, match="upgrade"):
        lab.service.projects.pause(lab.project, False)
    lab.service.operator("card.create", dict(project=other, title="Other work", links={"task": "other"}))
    lab.engine.tick()
    assert lab.active("Developer")["project"] == other
    path.write_text(original)
    lab.boot()
    assert config(lab)["config"]["version"] == 3 and config(lab)["paused"]
    assert lab.service.read("overview", {})["upgrades"] == []
    assert lab.board()[card]["node"] == "develop"


@pytest.mark.parametrize(
    ("phase", "step", "expected"),
    [
        ("tracking", 0, "tasks"),
        ("work", 0, "assess"),
        ("work", 1, "review"),
        ("stalled", 0, "assess"),
        ("stalled", 1, "review"),
        ("blocked", 0, "assess"),
    ],
)
def test_migration_of_legacy_umbrella_cursors(tmp_path, phase, step, expected):
    lab = Lab(tmp_path)
    card = objective(lab)
    old = {"steps": ["Architect", "QA"], "delivery": "Merger", "tracking": True}
    legacy_config(lab, card, snapshot=old)
    with lab.store.transaction() as tx:
        cards.change(tx, tx.card(card), pipeline="planning", phase=phase, step=step, hold="parked")
    lab.boot()
    row = lab.board()[card]
    assert (row["pipeline"], row["node"], row["hold"], row["phase"]) == (
        "umbrella",
        expected,
        "parked",
        phase,
    )


def test_pinned_custom_legacy_step_replaced_even_if_removed_from_current_configuration(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    legacy_config(lab, card, snapshot={"steps": ["Developer", "QA"], "delivery": "Merger"})
    with lab.store.transaction() as tx:
        cards.change(tx, tx.card(card), phase="work", step=1)
    lab.boot()
    lab.engine.dispatch()
    assert lab.active("Reviewer")["config"]["assignment"] == "review"
    lab.act("Reviewer", "accept")
    assert lab.board()[card]["node"] == "decision"


@pytest.mark.parametrize("interrupt", ["recover", "lost", "launch", "take", "terminate", "restart"])
def test_supervised_reply_survives_provider_outage_and_gateway_restart(tmp_path, monkeypatch, interrupt):
    from galere.scheduler import slots

    lab = Lab(tmp_path)
    lab.forge.open()
    card = lab.tool("intake", issue=ISSUE)
    run = lab.engine.reserve_next(lab.project)
    attempts, prepares = [], []
    original_issue = lab.forge.issue

    class Apps:
        client = None

        def grants(self, *_args):
            return {"demo/project": "fixture"}

    def execute(store, request, *_args):
        runtime.runs.identify(store, request, "test", thread="same-session")
        attempts.append(request["id"])
        lab.t += 7
        comment(lab, REPORT, "example[bot]", "Evidence\n" + prompts.signature(request), 1)
        return encode(
            {"request": request["request"], "status": "report", "links": {"task": ISSUE, "report": REPORT}}
        ), {"tokens": 20}

    def unavailable(*_args):
        raise Unavailable("Network failure")

    def launch(r):
        runtime.supervise(
            lab.store, r["id"], apps=Apps(), prepare=lambda *_args: prepares.append(r["id"]) or tmp_path
        )

    monkeypatch.setattr(runtime.codex, "execute", execute)
    monkeypatch.setattr(runtime, "GitHub", lambda *_args: lab.forge)
    monkeypatch.setattr(runtime.time, "sleep", lambda _s: None)
    monkeypatch.setattr(lab.forge, "issue", unavailable)
    launch(run)
    lab.boot()
    with lab.store.transaction(read=True) as tx:
        assert tx.run(run["id"])["state"] == "verifying" and slots(tx, lab.project) == 0
    assert lab.board()[card]["state"] == "verifying" and not lab.board()[card]["failures"]
    view = lab.service.read("overview", {})
    assert "pending_check" not in encode(view) and "raw" not in view["active"][0]
    assert not lab.service.read("stats", {})["validation"]
    lab.t += 3600
    assert lab.service.read("stats", {})["lanes"][0]["working"] == 7
    if interrupt in {"take", "terminate", "restart"}:
        lab.operator("card." + interrupt, card=card)
        lab.engine.reconcile()
        if interrupt == "take":
            lab.operator("card.release", card=card)
            assert lab.board()[card]["purpose"] == "resend"
        elif interrupt == "terminate":
            assert lab.board()[card]["state"] == "stalled"
        else:
            assert lab.board()[card]["generation"] > run["generation"]
        assert not lab.board()[card]["run"]
    else:
        lab.service.projects.pause(lab.project, True)
        lab.engine.reconcile()
        lab.service.projects.pause(lab.project, False)
        if interrupt == "lost":
            monkeypatch.setattr(lab, "start", lambda r: None)
            lab.engine.reconcile()
            with lab.store.transaction(read=True) as tx:
                assert runtime.Processes(lab.store).observe(tx.run(run["id"])) == "starting"
            lab.t += 121
            lab.engine.reconcile()
        elif interrupt == "launch":
            monkeypatch.setattr(lab, "start", lambda r: (_ for _ in ()).throw(OSError("offline")))
            lab.engine.reconcile()
        else:
            monkeypatch.setattr(lab, "start", launch)
            lab.engine.reconcile()
        assert lab.board()[card]["state"] == "verifying"
        lab.t += 122
        monkeypatch.setattr(lab.forge, "issue", original_issue)
        monkeypatch.setattr(lab, "start", launch)
        lab.engine.reconcile()
        lab.engine.reconcile()
        assert lab.board()[card]["node"] == "propose"
        assert not lab.service.read("stats", {})["validation"]
        with lab.store.transaction(read=True) as tx:
            assert tx.run(run["id"])["context"] == {}
            assert tx.run(run["id"])["result"] == "report"
    assert attempts == prepares == [run["id"]]
    assert len(lab.forge.issues[ISSUE]["comments_log"]) == 1


def test_replacing_entry_name_preserves_run_history_and_points_future_restarts_to_current_definition(
    tmp_path,
):
    lab = Lab(tmp_path)
    active = lab.create()
    lab.engine.dispatch()
    queued = lab.create()
    worker = lab.active("Developer")
    previous = lab.board()[active]["snapshot"]
    edit = lab.tool("configuration")
    cfg = edit["config"]
    cfg["pipelines"]["build"] = cfg["pipelines"].pop("develop")
    cfg["default_pipeline"] = "build"
    with pytest.raises(Error, match="Rename one"):
        lab.operator("configure", **edit, rename_pipeline={"from": "report", "to": "build"})
    lab.operator("configure", **edit, rename_pipeline={"from": "develop", "to": "build"})
    assert lab.board()[active]["snapshot"] == previous and lab.board()[active]["pipeline"] == "build"
    assert lab.board()[queued]["snapshot"] is None and lab.board()[queued]["pipeline"] == "build"
    lab.act("Developer", "blocked")
    assert lab.active("Developer")["config"]["pipeline"] == "build"
    lab.operator("card.restart", card=active)
    assert lab.board()[active]["snapshot"] is None
    workspace.clean(lab.store)
    lab.act("Developer", "blocked")
    assert lab.board()[active]["snapshot"]["origin"] == "build"
    assert lab.board()[active]["generation"] > worker["generation"]


def test_save_related_diagrams_in_one_revision_with_multiple_renames_and_a_copy(tmp_path):
    lab = Lab(tmp_path)
    active = lab.create()
    lab.engine.dispatch()
    previous = lab.board()[active]["snapshot"]
    queued = lab.create()
    goal = objective(lab)
    edit = lab.tool("configuration")
    cfg = edit["config"]
    pipes = cfg["pipelines"]
    names = {"develop": "build", "umbrella": "goal", "report": "investigate"}
    for old, new in names.items():
        pipes[new] = pipes.pop(old)
    pipes["build"]["states"]["develop"]["on"]["report"] = {"pipeline": "investigate"}
    pipes["extra"] = deepcopy(pipes["build"])
    cfg.update(default_pipeline="build", umbrella_pipeline="goal", routes={"optional": "extra"})
    for malformed in (
        ["build"],
        {"develop": ["build"]},
        {"develop": "goal"},
        {"unknown": "build"},
        {"develop": "missing"},
        {"develop": "build", "report": "build"},
        {"develop": "develop"},
    ):
        with pytest.raises(Error, match="Rename each"):
            lab.operator("configure", **edit, rename_pipelines=malformed)
    with pytest.raises(Error, match="Rename one"):
        lab.operator(
            "configure", **edit, rename_pipeline={"from": "develop", "to": "build"}, rename_pipelines=names
        )
    assert lab.tool("configuration")["revision"] == edit["revision"]
    lab.operator("configure", **edit, rename_pipelines=names)
    assert lab.board()[active]["snapshot"] == previous and lab.board()[active]["pipeline"] == "build"
    assert lab.board()[goal]["pipeline"] == lab.board()[goal]["active_pipeline"] == "goal"
    assert lab.board()[goal]["snapshot"] is None
    assert lab.board()[queued]["pipeline"] == "build" and not lab.board()[queued]["snapshot"]
    assert lab.tool("configuration")["config"] == cfg
    with pytest.raises(Error, match="Settings changed"):
        lab.operator("configure", **edit, rename_pipelines=names)


def test_rejected_pipeline_save_preserves_previous_git_head_and_memory(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    card = lab.create()
    history = History(lab.store, lab.project)
    before = lab.tool("configuration")
    lab.service.projects.remember(lab.project, "Developer", "Evidence before the edit")
    head = history.git("rev-parse", "HEAD")
    assert head != before["revision"]
    (history.path / "README.md").write_text("Separate work")
    history.git("add", "README.md")
    edit = deepcopy(before)
    pipes = edit["config"]["pipelines"]
    pipes["new"] = pipes.pop("develop")
    edit["config"]["default_pipeline"] = "new"

    def fail(*args):
        assert history.git("rev-parse", "HEAD") != head
        assert history.document()["default_pipeline"] == "new"
        raise Error("Could not activate")

    with monkeypatch.context() as m:
        m.setattr("galere.projects.set_jobs", fail)
        with pytest.raises(Error, match="Could not activate"):
            lab.operator("configure", **edit, rename_pipelines={"develop": "new"})
    assert lab.board()[card]["pipeline"] == "develop"
    assert lab.tool("configuration") == before
    assert history.git("rev-parse", "HEAD") == head
    assert history.document() == before["config"]
    assert history.memory("Developer") == "Evidence before the edit\n"
    assert history.git("status", "--porcelain") == "A  README.md"
    lab.operator("configure", **edit, rename_pipelines={"develop": "new"})
    assert lab.board()[card]["pipeline"] == "new"
    assert history.git("status", "--porcelain") == "A  README.md"


def test_programmable_verification_outcomes(tmp_path):
    from . import test_reports
    from .test_manager import land

    cfg = Project.parse(project(version=2))
    dev = cfg["pipelines"]["develop"]["states"]
    dev["verify"]["on"]["stale"] = flow.to("develop")
    cfg["pipelines"]["report"]["states"]["verify"]["on"]["incomplete"] = flow.to("propose")
    lab = Lab(tmp_path / "delivery", **cfg)
    card = deliver(lab)
    land(lab, card)
    lab.forge.pulls[PR]["reviews"][-1]["state"] = "DISMISSED"
    with pytest.raises(Error, match="approval"):
        lab.tool("close", card=card)
    assert lab.board()[card]["node"] == "develop"
    assert not lab.board()[card]["acceptance"] and lab.forge.issues[ISSUE]["state"] == "open"

    lab = Lab(tmp_path / "report", **cfg)
    card = test_reports.start(lab)
    propose(lab)
    test_reports.approve(lab, card)
    test_reports.apply(lab)
    assert lab.board()[card]["node"] == "propose"
    assert lab.active("Architect")["config"]["definition"] == "propose"
    assert not lab.board()[card]["acceptance"] and lab.forge.issues[ISSUE]["state"] == "open"
    assert any(e["details"].get("result") == "incomplete" for e in lab.service.read("activity", {}))


def test_custom_planning_job_and_overlapping_individual_assessments(tmp_path):
    cfg = named()
    cfg["workers"]["Planner"]["role"] = "Custom"
    cfg["schedules"] = {
        "portfolio": {"agent": "Planner", "assignment": "plan", "cron": "0 8 * * *", "enabled": False}
    }
    lab = Lab(tmp_path, **{**cfg, "slots": 3})
    first, second = objective(lab), objective(lab, SECOND)
    lab.engine.tick()
    assert {r["card"] for r in lab.pending.values()} == {first, second}
    assert all(r["config"]["definition"] == "assess" for r in lab.pending.values())
    assert lab.engine.now(lab.project, "portfolio") is None
    for request in list(lab.pending):
        lab.reply(request, "blocked", reason="Need operator input")
    lab.engine.reconcile()
    lab.t += 60
    assert lab.engine.now(lab.project, "portfolio")
    assert lab.active("Planner")["context"]["planning"]["trigger"] == "manual"
    assert "On each planning pass" in lab.trace[-1]["prompt"]
    assert len(lab.active("Planner")["context"]["planning"]["objectives"]) == 2


def test_bad_unexpected_link_key_is_not_kept_in_the_validation_field():
    cfg = named()
    result = protocol.preview(
        cfg,
        dict(
            pipeline="ship",
            state="develop",
            reply=encode(
                dict(
                    request="preview",
                    status="ready",
                    links={"task": "work:example", "delivery": "pr:25", "PrivateLabel": 1},
                )
            ),
        ),
    )
    assert not result.get("valid") and "PrivateLabel" not in encode(result)


def test_approval_without_delivery_cannot_authorize_integration():
    cfg = named()
    cfg["pipelines"]["ship"]["states"]["decision"]["on"]["approve_local"] = flow.to("merge")
    with pytest.raises(Error, match="without delivery evidence"):
        Project.parse(cfg)


def test_queued_worker_obeys_first_step_closure_requirement_before_capture(tmp_path):
    cfg = named()
    cfg["pipelines"]["ship"]["states"]["develop"]["requires_closed"] = True
    lab = Lab(tmp_path, **cfg)
    first = lab.create()
    second = lab.create(dependencies=[first])
    lab.engine.tick()
    lab.act("Builder")
    lab.act("Auditor", "accept")
    row = lab.board()[second]
    assert row["snapshot"] is None and row["waiting"] == [first]
    assert not lab.pending
    lab.operator("card.accept", card=first, delivery=False)
    lab.operator("card.close", card=first)
    lab.engine.tick()
    assert lab.active("Builder")["card"] == second


def test_new_operation_entry_uses_no_slot_and_does_not_invalidate_a_queued_card(tmp_path):
    lab = Lab(tmp_path, **named())
    busy = lab.create()
    lab.engine.tick()
    assert lab.active("Builder")["card"] == busy
    queued = lab.create()
    edit = lab.tool("configuration")
    pipe = edit["config"]["pipelines"]["ship"]
    pipe["states"]["checkOne"] = flow.operation("prerequisites", satisfied="checkTwo")
    pipe["states"]["checkTwo"] = flow.operation("prerequisites", satisfied="develop")
    pipe["entry"] = "checkOne"
    lab.operator("configure", **edit)
    lab.engine.tick()
    row = lab.board()[queued]
    assert row["node"] == "develop" and row["phase"] == "work"
    assert row["snapshot"] is None
    assert len(lab.pending) == 1
    lab.act("Builder", "blocked", reason="Waiting for integration")
    assert lab.active("Builder")["card"] == queued
    assert lab.board()[queued]["snapshot"]["pipelines"]["ship"]["entry"] == "checkOne"


def test_stale_manager_cannot_admit_an_issue_against_changed_authentication_settings(tmp_path):
    from galere.manager import Manager

    lab = Lab(tmp_path)
    previous = {**lab.tool("configuration")["config"], "operator": "old-operator"}
    manager = Manager(lab.store, lab.project, lab.forge, previous)
    lab.forge.open(author="old-operator")
    with pytest.raises(Error, match="Intake settings changed"):
        manager.intake({"issue": ISSUE})
    assert not lab.board()


@pytest.mark.parametrize("stage", ["in_flight", "awaiting_operator", "approved", "declined"])
def test_migration_preserves_signed_legacy_goal_review(tmp_path, stage):
    from galere.scheduler import complete

    from .fake import item
    from .test_planning import DECISION, PLAN, REVIEW

    lab, card, _, report = candidate(tmp_path)
    run = lab.active("Reviewer")
    if stage in ("awaiting_operator", "approved"):
        approve(lab, card)
        if stage == "approved":
            lab.tool("confirm", card=card, comment=DECISION)
    else:
        lab.pending.pop(run["request"])
    old = {"steps": ["Architect", "QA"], "delivery": "Merger", "tracking": True}
    legacy_config(lab, card, snapshot=old)
    with lab.store.transaction() as tx:
        current = tx.run(run["id"])
        cfg, ctx = current["config"], current["context"]
        cfg.pop("checks", None)
        cfg.pop("publications", None)
        cfg.pop("definition", None)
        cfg["role"] = "QA"
        ctx.pop("contract", None)
        if stage in ("in_flight", "declined"):
            previous = cfg["signature"]
            cfg["signature"] = previous.replace("Reviewer ", "QA ", 1)
            report["body"] = report["body"].replace(previous, cfg["signature"])
        tx.execute(
            "UPDATE runs SET worker='QA',config=?,context=? WHERE id=?", encode(cfg), encode(ctx), run["id"]
        )
        tx.execute("DELETE FROM options WHERE name=?", "review-" + card)
        cards.change(tx, tx.card(card), pipeline="planning", step=1)
    lab.boot()
    if stage in ("in_flight", "declined"):
        complete(
            lab.store,
            run["request"],
            encode(
                {
                    "request": run["request"],
                    "status": "ready" if stage == "in_flight" else "changes_requested",
                    "links": dict(task=ISSUE, plan=PLAN, report=REVIEW),
                }
            ),
        )
        assert lab.engine.collect(run["request"])
        if stage == "declined":
            assert lab.board()[card]["node"] == "assess" and not lab.board()[card]["acceptance"]
            assert lab.forge.issues[ISSUE]["state"] == "open"
            return
        lab.forge.issues[ISSUE]["comments_log"].append(
            item("operator", DECISION, "Close this objective", updated_at="2026-01-01T05:00:00Z")
        )
    if stage != "approved":
        assert lab.board()[card]["node"] == "decision"
        lab.tool("confirm", card=card, comment=DECISION)
    assert lab.board()[card]["node"] == "verify"
    lab.tool("close", card=card)
    assert lab.board()[card]["closed"] and lab.forge.issues[ISSUE]["state"] == "closed"


def test_rework_from_active_pre_upgrade_developer_resumes_same_session(tmp_path):
    from galere.scheduler import complete

    lab = Lab(tmp_path)
    card = intake(lab)
    dev = lab.active("Developer")
    lab.pending.pop(dev["request"])
    legacy_config(lab, card)
    ctx = deepcopy(dev["context"])
    ctx.pop("contract")
    with lab.store.transaction() as tx:
        tx.execute("UPDATE runs SET context=? WHERE id=?", encode(ctx), dev["id"])
    lab.boot()
    complete(
        lab.store,
        dev["request"],
        encode({"request": dev["request"], "status": "changes_requested", "reason": "Rebuild the library."}),
    )
    lab.engine.tick(timers=False)
    again = lab.active("Developer")
    assert again["session"] == dev["session"]
    assert again["purpose"] == "task" and again["context"]["reason"] == "Rebuild the library."
    assert not lab.board()[card]["failures"]


def test_json_schema_agrees_with_runtime_on_every_worker_step_and_schedule():
    """Compare the exported draft to a separate validator over valid and invalid envelopes."""

    cfg = named()
    for graph, pipe in cfg["pipelines"].items():
        for key, state in flow.definition(flow.capture(cfg, graph))["states"].items():
            if not state.get("worker"):
                continue
            snap = flow.capture(cfg, graph)
            snap["state"] = key
            sample = protocol.preview(cfg, {"pipeline": graph, "state": key})
            run = {
                "config": {**state, "report_results": flow.report_results(snap)},
                "context": {"contract": sample["contract"], "links": sample["links"]},
                "card": "preview",
                "request": "preview",
            }
            assert protocol.schema(run) == sample["schema"]
            check_form_consistency(run, sample["schema"])
    for planning in (True, False):
        ctx = {"contract": protocol.schedule(), "links": {}}
        if planning:
            ctx["planning"] = {}
        run = {"config": {}, "context": ctx, "card": None, "request": "test"}
        check_form_consistency(run, protocol.schema(run))


def check_form_consistency(run, schema):
    from pydantic_core import SchemaValidator, ValidationError

    Draft202012Validator.check_schema(schema)
    reference = Draft202012Validator(schema)
    compiled = SchemaValidator(protocol._envelope(run))

    def verify(value, expected):
        try:
            actual = compiled.validate_python(value, strict=True)
        except ValidationError:
            valid = False
        else:
            assert actual == value
            valid = True
        assert valid == expected, (value, expected)
        assert reference.is_valid(value) == expected, value

    for result, spec in run["context"]["contract"].items():
        fields = spec.get("require", [])
        body = {"request": run["request"], "status": result}
        if run["card"]:
            body["links"] = dict(run["context"]["links"])
        for field in fields:
            if field == "reason":
                body["reason"] = "Missing access"
            else:
                body["links"].setdefault(field[6:], "work:valid")
        verify(body, True)
        verify({**body, "memory": "Updated note"}, True)
        for key in ["status", "request"]:
            verify({k: v for k, v in body.items() if k != key}, False)
        for k, bad in (
            ("status", "undefined"),
            ("status", {}),
            ("request", "wrong"),
            ("extra", "unexpected"),
            ("reason", True),
            ("memory", None),
            ("memory", "x" * 4097),
            ("reason", "x" * 4097),
        ):
            verify({**body, k: bad}, False)
        if "reason" in fields:
            verify({**body, "reason": " "}, False)
            verify({k: v for k, v in body.items() if k != "reason"}, False)
        if run["card"]:
            for name in body["links"]:
                verify({**body, "links": {k: v for k, v in body["links"].items() if k != name}}, False)
            verify({**body, "links": {**body["links"], "task": "changed"}}, False)
            verify({**body, "links": {**body["links"], "detail": "work:more"}}, True)
            for k, v in [
                ("", "url"),
                ("invalid*", "url"),
                ("good", ""),
                ("good", "x\ny"),
                ("good", "y" * 2049),
                ("good", 42),
                ("good", " "),
            ]:
                verify({**body, "links": {**body["links"], k: v}}, False)
            verify({**body, "links": {**body["links"], **{f"key-{i}": "x" for i in range(65)}}}, False)
            if result == "report" or result in run["config"]["report_results"]:
                for k in ("delivery", "delivery-2"):
                    verify({**body, "links": {**body["links"], k: "work:pr"}}, False)
            verify({**body, "updates": []}, False)
        else:
            update = {"source": "work:t", "plan": "work:p"}
            verify({**body, "updates": [update]}, "planning" in run["context"])
            for bad in ([{}], [{"source": "work:t"}], [{**update, "extra": True}], [update] * 101):
                verify({**body, "updates": bad}, False)
            verify({**body, "links": {}}, False)


@pytest.mark.parametrize(("state", "result"), [("audit", "accept"), ("merge", "ready")])
def test_review_and_merge_keep_all_original_deliveries(state, result):
    cfg = named()
    links = {"task": ISSUE, "delivery": PR, "delivery-2": PR + "4"}
    data = {"pipeline": "ship", "state": state, "links": links}

    def check(refs):
        body = {"request": "preview", "status": result, "links": refs}
        return protocol.preview(cfg, {**data, "reply": encode(body)})

    assert check(links)["destination"]
    for k in ("delivery", "delivery-2"):
        for bad in [{**links, k: "work:other"}, {f: v for f, v in links.items() if f != k}]:
            assert check(bad)["field"] == "/links/" + k


@pytest.mark.parametrize("final", ["good", "bad", "outage"])
def test_scheduled_corrections_preserve_thread_and_budget(tmp_path, monkeypatch, final):
    from .test_planning import PLAN, PLAN_JOB

    lab = Lab(tmp_path, schedules=PLAN_JOB)
    parent = objective(lab)
    lab.forge.open(CHILD)
    attempts, frames = [], []
    issued = lab.forge.issue
    offline = False

    def issue(url):
        if offline:
            raise Unavailable("Offline after correction")
        return issued(url)

    class Apps:
        client = None

        def grants(self, *_):
            return {"demo/project": "fixture"}

    def execute(store, run, *_):
        nonlocal offline
        with store.transaction(read=True) as tx:
            thread = tx.one("SELECT thread FROM sessions WHERE id=?", run["session"])["thread"]
        attempts.append(thread)
        runtime.runs.identify(store, run, "test-model", thread="same")
        frames.append(prompts.worker(run, "", []))
        lab.t += 5
        if len(attempts) == 1:
            assessment(lab, run)
            return encode({"request": run["request"], "status": "ready", "updates": [{"source": ISSUE}]}), {
                "tokens": 11
            }
        if len(attempts) == 2 and final == "outage":
            offline = True
        update = {"source": ISSUE, "plan": PLAN if len(attempts) >= 3 and final == "good" else PLAN + "3"}
        return encode({"request": run["request"], "status": "ready", "updates": [update]}), {"tokens": 11}

    def launch(run):
        runtime.supervise(lab.store, run["id"], apps=Apps(), prepare=lambda *_: tmp_path)

    monkeypatch.setattr(lab, "start", launch)
    monkeypatch.setattr(runtime.codex, "execute", execute)
    monkeypatch.setattr(runtime, "GitHub", lambda *_: lab.forge)
    monkeypatch.setattr(lab.forge, "issue", issue)
    monkeypatch.setattr(runtime.time, "sleep", lambda _s: None)
    run_id = lab.engine.now(lab.project, "plan")
    if final == "outage":
        with lab.store.transaction(read=True) as tx:
            assert tx.run(run_id)["state"] == "verifying"
        assert attempts == [None, "same"]
        lab.boot()
        offline = False
        lab.t += 3600
        lab.engine.reconcile()
    lab.engine.reconcile()
    assert attempts == [None, "same", "same"]
    assert "/updates/0/plan" in frames[1] and "/updates/0/plan" in frames[2]
    with lab.store.transaction(read=True) as tx:
        run = tx.run(run_id)
        assert run["handled"] and run["metrics"]["tokens"] == 33
        assert not tx.one("SELECT * FROM sessions WHERE id=?", run["session"])
        assert bool(tx.one("SELECT 1 FROM forum_deliveries WHERE member='Technician' AND run IS NULL")) == (
            final != "good"
        )
    stats = lab.service.read("stats", {})["validation"]
    assert [r["attempt"] for r in reversed(stats)] == ([1, 2] if final == "good" else [1, 2, 3])
    assert {r["outcome"] for r in stats} == ({"ready"} if final == "good" else {"failed"})
    if final == "good":
        assert run["metrics"]["updates"] == {ISSUE: PLAN}
        lab.reconcile_sources()
        assert lab.board()[parent]["unfinished"] == [CHILD]


def test_planning_publications_are_visible_before_automatic_assessment(tmp_path):
    """The Manager can finish scanning before the Architect publishes a split."""
    from .test_planning import PLAN_JOB

    lab = Lab(tmp_path, schedules=PLAN_JOB, slots=3)
    parent = objective(lab)
    lab.forge.open(CHILD)
    lab.engine.now(lab.project, "plan")
    writer = lab.active("Architect")
    child = objective(lab, SECOND)
    lab.reconcile_sources()
    plans = []
    for source, tasks in [(ISSUE, [SECOND, CHILD]), (SECOND, [CHILD])]:
        note = assessment(
            lab, writer, source=source, children=tasks, priority=920 if source == SECOND else 900
        )
        plans.append({"source": source, "plan": note["html_url"]})
    lab.reply(writer["request"], updates=plans)
    lab.engine.tick(timers=False)
    assert not lab.pending
    table = lab.board()
    assert table[parent]["unfinished"] == [SECOND, CHILD]
    assert table[child]["unfinished"] == [CHILD]
    assert table[child]["effective"] == 920
    assert {table[c]["node"] for c in [parent, child]} == {"tasks"}
    lab.reconcile_sources()
    assert lab.board()[parent]["unfinished"] == [SECOND, CHILD]

    # Reparent in the nontrivial order. Neither list on its own can safely
    # insert the new root until the other has been detached.
    lab.t += 120
    lab.engine.now(lab.project, "plan")
    writer = lab.active("Architect")
    plans = []
    for source, tasks in [(SECOND, [ISSUE, CHILD]), (ISSUE, [CHILD])]:
        note = assessment(
            lab, writer, source=source, children=tasks, priority=920 if source == SECOND else 900
        )
        plans.append({"source": source, "plan": note["html_url"]})
    lab.act("Architect", updates=plans)
    assert not lab.pending
    table = lab.board()
    assert table[parent]["unfinished"] == [CHILD]
    assert table[child]["unfinished"] == [ISSUE, CHILD]
    assert {table[c]["phase"] for c in [parent, child]} == {"tracking"}
    assert not lab.service.read("overview", {})["notices"]
