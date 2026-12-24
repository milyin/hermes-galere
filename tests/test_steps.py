"""Shared Worker instructions, fixed checks, loop protection and upgrade boundaries."""

from copy import deepcopy

import pytest

from galere import cards, loops, prompts, protocol, runtime, steps, workspace
from galere import pipelines as flow
from galere.config import InvalidFields, Project
from galere.github import GitHubResponseError
from galere.manager import Manager
from galere.projects import History
from galere.store import Error, encode

from .fake import ISSUE, PR, Lab, legacy_document, project
from .test_manager import intake
from .test_projects import config, git, setup, upstream
from .test_reports import REPORT, comment, propose, start


def defaults():
    return Project.parse(project())


def external_reply(links, status="ready"):
    return encode({"request": "preview", "status": status, "links": {"task": "work:example", **links}})


def test_three_short_routes_and_placement_independent_operations():
    cfg = defaults()
    assert cfg == Project.parse(cfg) == Project.parse(project(version=3))
    assert cfg["default_pipeline"] == "develop" and list(cfg["pipelines"]) == [
        "develop",
        "report",
        "umbrella",
    ]
    assert cfg["loop_limit"] == 3 and len(cfg["steps"]) == 7
    assert "signals" not in cfg
    catalog = flow.catalog()
    assert "assignments" not in catalog
    assert set(catalog["builtins"]) == {"subtasks", "close"}
    assert catalog["waits"].keys() == {"delivery", "proposal", "objective"}
    assert {k: list(p["states"]) for k, p in cfg["pipelines"].items()} == {
        "develop": ["develop", "review", "decision", "merge", "close"],
        "report": ["propose", "decision", "apply", "close"],
        "umbrella": ["tasks", "assess", "review", "decision", "close"],
    }
    assert catalog["checks"].keys() == catalog["operations"].keys() | catalog["waits"].keys()
    for op, check in catalog["checks"].items():
        assert check["title"] and check["inputs"] and check["actor"]
        assert catalog["operations"].get(op) or catalog["waits"].get(op)
    for name, p in cfg["pipelines"].items():
        for key, node in p["states"].items():
            assert not node.keys() & {"assignment", "worker", "choices", "prompt"}
            if "step" not in node:
                continue
            spec = cfg["steps"][node["step"]]
            assert spec["choices"].keys() == node["on"].keys()
            assert spec["worker"] in cfg["workers"] and spec["prompt"].count("{{choices}}") == 1
            reply = protocol.preview(cfg, dict(pipeline=name, state=key))
            assert reply == protocol.preview(cfg, dict(definition=spec))
            assert reply["role_prompt"] == catalog["role_prompts"][cfg["workers"][spec["worker"]]["role"]]
            assert "{{choices}}" not in reply["role_prompt"]
            assert reply["prompt"] == steps.render(spec["prompt"], reply["contract"])
            for status, choice in spec["choices"].items():
                assert choice["prompt"] in reply["prompt"]
                assert reply["contract"][status]["description"] == choice["prompt"]


def test_unlinked_preview_separates_role_from_steps_and_has_no_destination(tmp_path):
    lab = Lab(tmp_path)
    before = config(lab)
    definition = {
        "worker": "Developer",
        "prompt": "Check facts.\n{{choices}}\nReturn an example.",
        "choices": {"evidence": {"prompt": "Keep {{choices}} literal.", "require": ["links.proof"]}},
    }
    request = {"project": lab.project, "definition": definition}
    read = lab.service.read
    preview = read("preview", request)
    assert preview["role_prompt"] == steps.ROLE_PROMPTS["Developer"]
    assert (
        preview["prompt"]
        == "Check facts.\nChoose one result\n- evidence — Keep {{choices}} literal.\n  Required fields · links.proof\nReturn an example."
    )
    valid = read("preview", request | dict(reply=external_reply({"proof": "urn:a"}, "evidence")))
    assert valid["valid"] and "destination" not in valid
    invalid = read("preview", request | dict(reply=external_reply({}, "evidence")))
    assert invalid["field"] == "/links/proof"
    with pytest.raises(Error, match="exactly once"):
        read("preview", request | dict(definition={**definition, "prompt": "Missing choices"}))
    assert config(lab) == before and not lab.pending and not lab.board()


@pytest.mark.parametrize(
    "pipeline, state, result, route, problem",
    [
        ("report", "apply", "ready", {"wait": "resolution"}, "destination"),
        ("develop", "develop", "report", {"to": "review"}, "report pipeline"),
        ("develop", "merge", "ready", {"to": "review"}, "directly to closure"),
        ("develop", "decision", "approve_local", {"to": "merge"}, "without delivery"),
        ("umbrella", "assess", "more_work", {"to": "decision"}, "without reviewed"),
        ("umbrella", "review", "decline", {"to": "decision"}, "without reviewed"),
        ("umbrella", "assess", "more_work", {"to": "review"}, "without targets"),
    ],
)
def test_publications_cannot_lose_their_destination_or_bypass_approval(
    pipeline, state, result, route, problem
):
    cfg = defaults()
    cfg["pipelines"][pipeline]["states"][state]["on"][result] = route
    with pytest.raises(Error, match=problem):
        Project.parse(cfg)


def test_only_the_approved_operation_can_hold_an_integration_grant():
    cfg = defaults()
    cfg["steps"]["merge"]["choices"]["decline"]["publish"] = "delivery"
    with pytest.raises(Error, match="separate operations"):
        Project.parse(cfg)


@pytest.mark.parametrize(
    "change,message",
    [
        ({"worker": "Unknown"}, "unknown Worker"),
        ({"assignment": "propose"}, "prompt and its choices"),
        ({"prompt": "Ask me twice {{choices}} {{choices}}"}, "exactly once"),
        ({"prompt": "Ask me {{choice}}"}, "exactly once"),
        ({"choices": {}}, "between 1 and 64"),
        ({"choices": {"too many words": {"prompt": "Optional"}}}, "choice name"),
        ({"choices": {"accept": {"prompt": "  "}}}, "choice prompt"),
        ({"choices": {"ready": {"prompt": "Act", "to": "somewhere"}}}, "destinations"),
        ({"choices": {"next": {"prompt": "Act", "publish": "unknown"}}}, "known publication"),
        (
            {"choices": {"publish": {"prompt": "Act", "publish": "report", "require": ["links.delivery"]}}},
            "report cannot require a delivery",
        ),
        ({"choices": {"next": {"prompt": "Follow up.", "require": ["url"]}}}, "unique named links"),
        (
            {"choices": {"next": {"prompt": "Find.", "require": ["links.item", "links.item"]}}},
            "unique named links",
        ),
    ],
)
def test_unplaced_step_is_still_checked(change, message):
    cfg = defaults()
    cfg["steps"]["orphan"] = cfg["steps"]["develop"] | change
    with pytest.raises(InvalidFields, match=message):
        Project.parse(cfg)


def test_choice_is_local_and_names_do_not_change_instructions_or_route(tmp_path):
    cfg = defaults()
    cfg["workers"]["Scout"] = {"role": "Custom", "prompt": "Shared notes."}
    cfg["steps"]["propose"] = {
        "worker": "Scout",
        "prompt": "Run only a dry run.\n{{choices}}",
        "choices": {"report": {"prompt": "Use the existing test plan.", "require": ["reason"]}},
    }
    cfg["pipelines"]["report"]["states"]["propose"]["step"] = "actual_proposal"
    cfg["steps"]["actual_proposal"] = defaults()["steps"]["propose"]
    pipe = cfg["pipelines"]["develop"]
    pipe["states"]["precheck"] = {"step": "propose", "on": {"report": {"to": "develop"}}}
    pipe["entry"] = "precheck"
    lab = Lab(tmp_path, **cfg)
    card = intake(lab)
    run = lab.active("Scout")
    assert run["config"]["publications"] == {} and "assignment" not in run["config"]
    assert not run["config"].get("report_stage")
    prompt = lab.trace[-1]["prompt"]
    assert "Shared notes." in prompt and "Use the existing test plan." in prompt
    assert "Run only a dry run." in prompt and "return blocked" not in prompt.lower()
    assert prompts.base("Custom") not in prompt and prompts.base("report_review") not in prompt
    assert "signed report comment" not in prompt
    exact = lab.service.read("preview", dict(config=cfg, pipeline="develop", state="precheck"))
    assert exact["prompt"] in prompt and run["context"]["contract"] == exact["contract"]
    assert exact["role_prompt"] == "Shared notes."
    assert steps.ROLE_PROMPTS["Custom"] not in prompt
    assert "Role prompt\nShared notes.\n\nOperation prompt\n" + exact["prompt"] in prompt
    lab.act("Scout", "report", reason="A test is available.")
    assert lab.active("Developer")["card"] == card
    assert lab.board()[card]["active_pipeline"] == "develop"


def test_reuse_one_step_different_routes_same_required_fields(tmp_path):
    cfg = defaults()
    pipe = cfg["pipelines"]["develop"]
    cfg["steps"]["write"] = {
        "worker": "Developer",
        "prompt": "Read the issue. {{choices}}",
        "choices": {"ready": {"prompt": "Continue."}},
    }
    pipe["states"]["introduction"] = {"step": "write", "on": {"ready": {"to": "second"}}}
    pipe["states"]["second"] = {"step": "write", "on": {"ready": {"to": "develop"}}}
    pipe["entry"] = "introduction"
    cfg["loop_limit"] = 1
    lab = Lab(tmp_path, **cfg)
    card = intake(lab)
    first = lab.act("Developer")
    second = lab.active("Developer")
    assert first["session"] == second["session"]
    assert first["context"]["contract"]["ready"]["require"] == []
    assert second["context"]["contract"] == first["context"]["contract"]
    lab.act("Developer")
    third = lab.active("Developer")
    assert third["context"]["contract"]["ready"]["require"] == ["links.delivery"]
    lab.forge.publish(third)
    lab.act("Developer", links={"task": ISSUE, "delivery": PR})
    assert lab.active("Reviewer")["card"] == card
    assert list(lab.board()[card]["snapshot"]["steps"]).count("write") == 1


def test_edited_steps_and_worker_settings_apply_only_at_first_dispatch(tmp_path):
    cfg = defaults()
    cfg["pipelines"]["urgent"] = deepcopy(cfg["pipelines"]["develop"])
    lab = Lab(tmp_path, **cfg)
    first = lab.create()
    second = lab.create(pipeline="urgent", links={"task": "urn:second"})
    lab.engine.tick()
    pinned = lab.board()[first]["snapshot"]
    edit = lab.tool("configuration")
    edited = edit["config"]
    edited["steps"]["review"]["prompt"] = "Read the specification carefully. {{choices}}"
    edited["steps"]["review"]["choices"]["accept"]["prompt"] = "Test the failure path."
    edited["workers"]["Reviewer"]["effort"] = "low"
    edited["workers"]["Reviewer"]["prompt"] = "Prioritize backwards compatibility."
    edited["loop_limit"] = 9
    lab.operator("configure", **edit)
    lab.act("Developer")
    old = lab.active("Reviewer")
    assert "Prioritize backwards compatibility." not in lab.trace[-1]["prompt"]
    assert steps.ROLE_PROMPTS["Reviewer"] in lab.trace[-1]["prompt"]
    prompt = lab.trace[-1]["prompt"]
    assert "After publishing a positive review, remove all temporary files" in prompt
    assert "this card’s scratch directory, regardless of who created them" in prompt
    assert "Leave only work results" in prompt
    assert old["config"]["effort"] == pinned["workers"]["Reviewer"]["effort"] == "high"
    assert pinned["steps"]["review"]["prompt"] == old["context"]["step_prompt"]
    assert "Test the failure path." not in lab.trace[-1]["prompt"]
    assert lab.board()[first]["snapshot"]["loop_limit"] == 3
    lab.act("Reviewer", "accept")
    lab.act("Developer")
    new = lab.active("Reviewer")
    assert new["card"] == second and new["config"]["pipeline"] == "urgent"
    assert new["config"]["effort"] == "low"
    assert "Test the failure path." in lab.trace[-1]["prompt"]
    assert "Role prompt\nPrioritize backwards compatibility." in lab.trace[-1]["prompt"]
    assert "After publishing a positive review" not in lab.trace[-1]["prompt"]
    assert lab.board()[second]["snapshot"]["loop_limit"] == 9


@pytest.mark.parametrize("kind", ["add", "remove", "rename", "fields", "delete"])
@pytest.mark.parametrize("actor", ["operator", "ProjectManager"])
def test_atomic_choice_and_route_edits_apply_to_all_write_interfaces(tmp_path, kind, actor):
    lab = Lab(tmp_path)
    edit = lab.tool("configuration")
    cfg = edit["config"]
    step = cfg["steps"]["review"]
    node = cfg["pipelines"]["develop"]["states"]["review"]
    if kind == "add":
        step["choices"]["escalate"] = {"prompt": "Ask someone."}
        node["on"]["escalate"] = {"to": "develop"}
    elif kind == "remove":
        del step["choices"]["blocked"], node["on"]["blocked"]
    elif kind == "rename":
        step["choices"]["hold"] = step["choices"].pop("blocked")
        node["on"]["hold"] = node["on"].pop("blocked")
    elif kind == "fields":
        step["choices"]["accept"]["require"] = ["reason"]
    else:
        cfg["steps"]["audit"] = cfg["steps"].pop("review")
        node["step"] = "audit"
    # The complete graph validates against its own operations, including every route.
    Project.parse(cfg)
    if actor == "ProjectManager":
        with lab.store.transaction() as tx:
            tx.execute("INSERT INTO profiles VALUES(?,?,?,1)", "pm", actor, lab.project)
        profile = {"name": "pm", "project": lab.project, "role": actor}
    if actor == "operator":
        lab.operator("configure", **edit)
    else:
        lab.service.staff(profile, "configure", edit)
    history = History(lab.store, lab.project)
    assert history.git("rev-parse", "HEAD") != edit["revision"]
    assert config(lab)["config"] == history.document() == cfg


def test_git_sync_allows_compatible_changes_and_rolls_back_incomplete_routes(tmp_path):
    lab, seed, _ = setup(tmp_path)
    assert not lab.operator("sync")
    git(seed, "pull", "--ff-only", "origin", "galere/active")
    baseline = config(lab)
    registry = deepcopy(baseline["config"]["steps"])
    registry["review"]["choices"]["escalate"] = {"prompt": "Missing destination"}
    upstream(seed, key="steps", value=registry)
    message = lab.operator("sync")
    assert "review" in message and "escalate" in message
    local = History(lab.store, lab.project)
    assert local.git("rev-parse", "HEAD") == baseline["revision"] and local.document() == baseline["config"]
    assert local.git("status", "--short") == ""
    git(seed, "revert", "--no-edit", "HEAD")
    registry["review"]["choices"].pop("escalate")
    registry["review"]["choices"]["accept"]["require"] = ["reason"]
    registry["review"]["choices"]["accept"]["prompt"] = "Check version compatibility."
    upstream(seed, key="steps", value=registry)
    assert not lab.operator("sync") and config(lab)["config"]["steps"] == registry


def test_unlink_before_delete_and_only_an_explicit_switch_changes_bindings(tmp_path):
    lab = Lab(tmp_path)
    edit = lab.tool("configuration")
    cfg = edit["config"]
    cfg["steps"]["audit"] = deepcopy(cfg["steps"]["review"])
    cfg["steps"]["audit"]["choices"]["accept"]["require"] = ["reason"]
    edit["revision"] = lab.operator("configure", **edit)
    assert cfg["pipelines"]["develop"]["states"]["review"]["step"] == "review"
    cfg["pipelines"]["develop"]["states"]["review"]["step"] = "audit"
    edit["revision"] = lab.operator("configure", **edit)
    cfg["steps"].pop("review")
    lab.operator("configure", **edit)
    lab.create()
    lab.engine.tick()
    lab.act("Developer")
    assert lab.active("Reviewer")["config"]["definition"] == "audit"


def transitions(lab, card):
    with lab.store.transaction(read=True) as tx:
        return [
            (e["details"]["step"], e["details"]["result"])
            for e in tx.all(
                "SELECT details FROM events WHERE card=? AND kind='pipeline.transition' ORDER BY rowid", card
            )
        ]


def rename_choice(cfg, pipeline, position, old, new):
    state = cfg["pipelines"][pipeline]["states"][position]
    choices = cfg["steps"][state["step"]]["choices"]
    choices[new] = choices.pop(old)
    state["on"][new] = state["on"].pop(old)


def test_checks_and_proposal_wait_work_without_any_conventional_choice_names(tmp_path):
    from .test_reports import PLAN, ROOT, approve, record

    cfg = defaults()
    rename_choice(cfg, "develop", "develop", "report", "research")
    rename_choice(cfg, "report", "propose", "ready", "discuss")
    rename_choice(cfg, "report", "apply", "ready", "recorded")
    lab = Lab(tmp_path, **cfg)
    lab.forge.open(ROOT)
    lab.forge.label(ROOT, "umbrella")
    card = intake(lab)
    dev = lab.active("Developer")
    comment(lab, REPORT, "example[bot]", "Evidence\n" + prompts.signature(dev), 1)
    lab.act("Developer", "research", links=dict(task=ISSUE, report=REPORT))
    assert lab.board()[card]["active_pipeline"] == "report"
    architect = lab.active("Architect")
    assert "assignment" not in architect["config"]
    url = ISSUE + "#issuecomment-2"
    comment(
        lab,
        url,
        "example[bot]",
        f"Review of {REPORT}\nProposed plan.\nUmbrella: {ROOT}\n" + prompts.signature(architect),
        2,
    )
    lab.act("Architect", "discuss", links=dict(task=ISSUE, report=REPORT, proposal=url))
    assert lab.board()[card]["phase"] == "report_decision"
    decision = approve(lab, card)
    record(lab, decision)
    lab.act("Architect", "recorded", links=lab.active("Architect")["context"]["links"] | dict(plan=PLAN))
    assert lab.board()[card]["closed"] and lab.forge.issues[ISSUE]["state"] == "closed"
    assert transitions(lab, card) == [
        ("develop", "research"),
        ("propose", "discuss"),
        ("decision", "approve"),
        ("apply", "recorded"),
        ("close", "closed"),
    ]


def test_invalid_report_can_be_routed_to_another_step_without_forwarding_invalid_links(tmp_path):
    cfg = Project.parse(v2())  # Earlier custom graphs retain their explicit invalid route.
    pipe = cfg["pipelines"]["develop"]["states"]
    cfg["workers"]["Investigator"] = {"role": "Custom"}
    cfg["steps"]["fix"] = {
        "worker": "Investigator",
        "prompt": "Check evidence. {{choices}}",
        "choices": {"repair": {"prompt": "Request correction."}},
    }
    pipe["fix"] = {"step": "fix", "on": {"repair": {"to": "develop"}}}
    pipe["check_report"]["on"]["invalid"] = {"to": "fix"}
    lab = Lab(tmp_path, **cfg)
    card = intake(lab)
    dev = lab.act("Developer", "report", links={"task": ISSUE, "report": REPORT})
    audit = lab.active("Investigator")
    assert audit["context"]["links"] == {"task": ISSUE}
    assert "report" in audit["context"]["reason"]
    assert transitions(lab, card) == [("develop", "report"), ("check_report", "invalid")]
    lab.act("Investigator", "repair")
    assert lab.active("Developer")["session"] == dev["session"]
    with lab.store.transaction(read=True) as tx:
        assert (
            tx.one("SELECT details FROM events WHERE kind='result.invalid'")["details"]["field"]
            == "/links/report"
        )


def test_invalid_review_is_configurable_and_outage_keeps_the_same_reply(tmp_path, monkeypatch):
    cfg = Project.parse(v2())
    cfg["pipelines"]["develop"]["states"]["check_review"]["on"]["invalid"] = {"to": "develop"}
    lab = Lab(tmp_path, **cfg)
    card = intake(lab)
    lab.forge.publish(lab.active("Developer"))
    lab.act("Developer", links={"task": ISSUE, "delivery": PR})
    run = lab.active("Reviewer")
    manager = Manager(lab.store, lab.project, lab.forge, run["context"]["project"])
    raw = encode(dict(request=run["request"], status="accept"))

    def missing(url):
        raise GitHubResponseError(503, "GET", "/pull/2")

    with monkeypatch.context() as m:
        m.setattr(lab.forge, "pull", missing)
        with pytest.raises(GitHubResponseError):
            runtime.verify_worker(manager, run, raw)
    del lab.forge.pulls[PR]
    lab.act("Reviewer", "accept")
    assert lab.active("Developer")["card"] == card
    assert transitions(lab, card)[-2:] == [("review", "accept"), ("check_review", "invalid")]
    assert not lab.board()[card]["acceptance"]


def test_custom_review_name_routes_to_configured_acceptance(tmp_path):
    cfg = defaults()
    rename_choice(cfg, "develop", "review", "accept", "passed")
    rename_choice(cfg, "develop", "develop", "ready", "publish")
    rename_choice(cfg, "develop", "merge", "ready", "integrated")
    lab = Lab(tmp_path, **cfg)
    card = intake(lab)
    lab.forge.publish(lab.active("Developer"))
    lab.act("Developer", "publish", links={"task": ISSUE, "delivery": PR})
    lab.forge.report(lab.active("Reviewer"))
    lab.act("Reviewer", "passed")
    lab.forge.approve()
    lab.tool("confirm", card=card)
    lab.engine.tick()
    lab.forge.merge(lab.active("Merger"))
    lab.act("Merger", "integrated")
    lab.tool("close", card=card)
    assert lab.board()[card]["closed"]
    assert transitions(lab, card) == [
        ("develop", "publish"),
        ("review", "passed"),
        ("decision", "approve"),
        ("merge", "integrated"),
        ("close", "closed"),
    ]


def looping(limit=3):
    cfg = defaults()
    cfg["loop_limit"] = limit
    cfg["steps"]["develop"]["choices"]["again"] = {"prompt": "Try another way."}
    cfg["pipelines"]["develop"]["states"]["develop"]["on"]["again"] = {"to": "develop"}
    return cfg


@pytest.mark.parametrize("limit", [1, 3, 7])
def test_loop_stops_before_another_turn_and_retry_is_explicit(tmp_path, limit):
    lab = Lab(tmp_path, **looping(limit))
    card = lab.create()
    lab.engine.tick()
    original = lab.active("Developer")["session"]
    for _ in range(limit):
        lab.act("Developer", "again")
        lab.boot()
        lab.engine.tick(timers=False)
    assert not lab.pending
    assert sum(event["operation"] == "worker.request" for event in lab.trace) == limit
    stalled = lab.board()[card]
    assert stalled["state"] == "stalled" and "develop/develop (again)" in stalled["reason"]
    assert stalled["failures"] == 0 and not stalled["eligible"]
    with lab.store.transaction(read=True) as tx:
        events = tx.all("SELECT * FROM events WHERE kind='pipeline.loop'")
        assert len(events) == 1 and events[0]["details"]["limit"] == limit
        assert (
            tx.one(
                """SELECT t.run FROM forum_topics t JOIN forum_members m ON m.topic=t.id
                    WHERE m.member='Technician' AND t.card=?""",
                card,
            )["run"]
            == events[0]["run"]
        )
    assert any(
        n["card"] == card and "loop" in n["title"] for n in lab.service.read("overview", {})["notices"]
    )
    lab.operator("card.retry", card=card)
    lab.engine.tick(timers=False)
    assert lab.active("Developer")["session"] == original
    assert not lab.service.read("overview", {})["notices"]
    lab.act("Developer")
    assert lab.active("Reviewer")["card"] == card


def test_cross_pipeline_cycle_count_is_durable_and_counts_each_position_separately(tmp_path):
    cfg = defaults()
    cfg["loop_limit"] = 2
    cfg["steps"]["loop"] = {
        "worker": "Developer",
        "prompt": "Inspect. {{choices}}",
        "choices": {"again": {"prompt": "Revisit."}, "finish": {"prompt": "Finish."}},
    }
    for here, next_name in (("one", "two"), ("two", "one")):
        cfg["pipelines"][here] = {
            "entry": "repeat",
            "states": {
                "repeat": {
                    "step": "loop",
                    "on": {"again": {"pipeline": next_name}, "finish": {"pipeline": "develop"}},
                }
            },
        }
    lab = Lab(tmp_path, **cfg)
    card = lab.create(pipeline="one")
    for n in range(4):
        lab.boot()
        lab.engine.tick(timers=False)
        assert lab.active("Developer")["config"]["pipeline"] == ("one" if n % 2 == 0 else "two")
        lab.act("Developer", "again")
    assert not lab.pending
    row = lab.board()[card]
    assert "one/repeat (again) → two/repeat (again) → one/repeat" in row["reason"]
    with lab.store.transaction(read=True) as tx:
        assert loops.read(tx, row)["counts"] == {"one/repeat": 2, "two/repeat": 2}
    lab.operator("card.restart", card=card)
    workspace.clean(lab.store)
    lab.engine.tick(timers=False)
    assert lab.active("Developer")["generation"] != row["generation"]


def test_repeated_operator_decisions_and_real_wait_reset_loop_count(tmp_path):
    lab = Lab(tmp_path, **looping(1))
    card = lab.create()
    lab.engine.tick()
    for _ in range(5):
        lab.act("Developer")
        lab.act("Reviewer", "accept")
        assert lab.board()[card]["phase"] == "approval"
        lab.operator("card.route", card=card)
        lab.engine.tick(timers=False)
    lab.act("Developer", "blocked")
    assert lab.board()[card]["phase"] == "blocked"
    lab.operator("card.retry", card=card)
    lab.engine.tick(timers=False)
    assert lab.active("Developer")["card"] == card


def test_validation_retries_are_separate_from_workflow_visits(tmp_path):
    lab = Lab(tmp_path, **looping(1))
    card = lab.create()
    lab.engine.tick()
    for _ in range(2):
        lab.act("Developer", raw="not an envelope")
        assert lab.active("Developer")["purpose"] == "resend"
    lab.act("Developer", "again")
    assert lab.board()[card]["phase"] == "stalled" and "Loop paused" in lab.board()[card]["reason"]
    assert len(lab.trace) == 3 and not lab.pending


def test_wait_for_new_subtasks_starts_another_assessment_budget(tmp_path):
    from .test_planning import CHILD, PLAN, assessment, objective

    cfg = defaults()
    cfg["loop_limit"] = 1
    lab = Lab(tmp_path, **cfg)
    parent = objective(lab)
    lab.forge.open(CHILD)
    lab.engine.tick()
    assessment(lab, lab.active("Architect"))
    lab.act("Architect", "more_work", links=dict(task=ISSUE, plan=PLAN))
    assert lab.board()[parent]["unfinished"] == [CHILD]
    child = lab.tool("intake", issue=CHILD)
    lab.operator("card.delete", card=child)
    lab.engine.tick(timers=False)
    assert lab.active("Architect")["card"] == parent


def v2():
    cfg = defaults()
    for k in ("steps", "choice_presets", "loop_limit"):
        del cfg[k]
    cfg.update(
        version=2, pipelines=flow.default_pipelines(), signals=flow.vocabulary(), default_pipeline="standard"
    )
    return cfg


def test_fresh_projects_use_the_step_library_without_legacy_assignment_resolution(monkeypatch):
    upgraded = Project.parse(v2())
    monkeypatch.setattr(flow, "legacy", lambda *_: pytest.fail("Legacy assignment lookup in a new project"))
    assert defaults() == Project.parse(project(version=3))
    assert "check_report" in upgraded["pipelines"]["develop"]["states"]
    assert "check_report" not in defaults()["pipelines"]["develop"]["states"]


def test_migration_of_step_collisions_preserves_custom_instructions_and_unused_presets():
    old = v2()
    old["signals"]["ready"]["description"] = "This is our definition of ready."
    old["signals"]["perf"] = {"description": "Check the latency.", "require": ["links.sample"]}
    old["pipelines"]["urgent"] = deepcopy(old["pipelines"]["standard"])
    old["routes"] = {"priority": "standard", "critical": "urgent"}
    alt = old["pipelines"]["urgent"]["states"]
    alt["develop"]["prompt"] = "Retain the custom instructions."
    alt["develop"]["on"]["ready"]["require"] = ["reason"]
    cfg = Project.parse(old)
    assert cfg["default_pipeline"] == "develop"
    assert list(cfg["routes"].items()) == [("priority", "develop"), ("critical", "urgent")]
    assert cfg["choice_presets"] == {"perf": {"prompt": "Check the latency.", "require": ["links.sample"]}}
    normal = cfg["pipelines"]["develop"]["states"]
    urgent = cfg["pipelines"]["urgent"]["states"]
    assert (
        normal["develop"]["step"] != urgent["develop"]["step"]
        and normal["review"]["step"] == urgent["review"]["step"]
    )
    for states in (normal, urgent):
        assert states["check_report"]["on"]["verified"] == {"pipeline": "report"}
        defn = cfg["steps"][states["develop"]["step"]]
        assert "This is our definition of ready." in defn["choices"]["ready"]["prompt"]
    assert "Retain the custom instructions." in defn["prompt"] and defn["choices"]["ready"]["require"] == [
        "reason"
    ]
    assert "prompt" in alt["develop"] and "check_report" not in alt
    assert Project.parse(cfg) == cfg


def test_existing_custom_pipeline_names_do_not_get_overwritten():
    old = v2()
    old["pipelines"]["develop"] = deepcopy(old["pipelines"]["standard"])
    old["pipelines"]["report"] = deepcopy(old["pipelines"]["Report"])
    old["pipelines"]["develop"]["states"]["develop"]["prompt"] = "Build the special project."
    old["pipelines"]["report"]["states"]["propose"]["prompt"] = "Keep this report."
    old["routes"] = {"urgent": "standard", "custom": "develop"}
    cfg = Project.parse(old)
    assert list(cfg["pipelines"]) == list(old["pipelines"])
    assert cfg["default_pipeline"] == "standard" and cfg["routes"] == old["routes"]
    assert cfg["pipelines"]["standard"]["states"]["check_report"]["on"]["verified"] == {"pipeline": "Report"}
    for name, key, phrase in (
        ("develop", "develop", "special project"),
        ("report", "propose", "Keep this report"),
    ):
        definition = cfg["pipelines"][name]["states"][key]["step"]
        assert phrase in cfg["steps"][definition]["prompt"]


def test_upgrade_v2_while_working_keeps_original_graph_until_restart(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    queued = lab.create(links={"task": "urn:queue"})
    old = v2()
    old["routes"] = {"small": "standard"}
    old["pipelines"]["standard"]["states"]["develop"]["prompt"] = "An older custom instruction."
    snap = flow.capture(old, "standard")
    snap.pop("loop_limit")
    history = History(lab.store, lab.project)
    rev = legacy_document(history, old)
    with lab.store.transaction() as tx:
        tx.execute("UPDATE projects SET config=?,revision=? WHERE id=?", encode(old), rev, lab.project)
        cards.change(tx, tx.card(card), pipeline="standard", snapshot=snap)
        cards.change(tx, tx.card(queued), pipeline="standard")
    lab.engine.tick(timers=False)
    first = lab.active("Developer")
    assert "assignment" in first["config"] and "An older custom instruction." in lab.trace[-1]["prompt"]
    lab.boot()
    cfg = config(lab)
    assert cfg["revision"] != rev and cfg["config"]["version"] == 3
    assert cfg["config"] == history.document()
    assert cfg["config"]["routes"] == {"small": "develop"}
    board = lab.board()
    stored = board[card]["snapshot"]
    assert all(stored[k] == v for k, v in snap.items() if k != "revision")
    assert stored["version"] == rev and "Reviewer" in stored["workers"]
    assert not board[queued]["snapshot"]
    assert board[card]["pipeline"] == board[queued]["pipeline"] == "develop"
    assert board[card]["active_pipeline"] == "standard"
    lab.boot()
    assert config(lab) == cfg and history.git("rev-parse", "HEAD^") == rev
    lab.act("Developer")
    old_review = lab.active("Reviewer")
    assert old_review["config"]["assignment"] == "review" and "checks" not in old_review["config"]
    lab.act("Reviewer", "accept")
    assert lab.board()[card]["phase"] == "approval"
    second = lab.active("Developer")
    assert "An older custom instruction." in lab.trace[-1]["prompt"]
    assert second["config"]["pipeline"] == "develop" and "assignment" not in second["config"]
    lab.operator("card.restart", card=card)
    workspace.clean(lab.store)
    assert lab.board()[card]["snapshot"] is None
    lab.act("Developer", "blocked")
    assert lab.board()[card]["snapshot"]["origin"] == "develop"
    assert lab.board()[card]["snapshot"]["steps"] == lab.board()[queued]["snapshot"]["steps"]


def test_removed_approval_at_the_last_moment_follows_explicit_stale_route(tmp_path):
    from .test_reports import approve

    cfg = defaults()
    nodes = cfg["pipelines"]["report"]["states"]
    nodes["revise"] = {"step": "propose", "on": deepcopy(nodes["propose"]["on"])}
    nodes["close"]["on"]["stale"] = {"to": "revise"}
    lab = Lab(tmp_path, **cfg)
    card = start(lab)
    propose(lab)
    approval = approve(lab, card)
    note = next(c for c in lab.forge.issues[ISSUE]["comments_log"] if c["html_url"] == approval)
    note["body"] = "Actually, no."
    active = lab.active("Architect")
    lab.act("Architect", links=active["context"]["links"] | dict(plan="https://example.test/plan"))
    assert lab.board()[card]["node"] == "revise"
    assert not lab.board()[card]["acceptance"] and lab.forge.issues[ISSUE]["state"] == "open"
    assert lab.active("Architect")["config"]["definition"] == "propose"
    assert ("apply", "ready") not in transitions(lab, card)
    assert any(
        e["kind"] == "pipeline.preflight" and e["details"]["state"] == "revise"
        for e in lab.service.read("activity", {})
    )


def test_edit_on_human_wait_does_not_copy_the_old_assessment(tmp_path):
    from .test_reports import reply

    lab = Lab(tmp_path, **(defaults() | {"loop_limit": 1}))
    card = start(lab)
    for i in range(3):
        propose(lab, n=2 + i * 2)
        assert lab.board()[card]["phase"] == "report_decision"
        feedback = reply(lab, n=3 + i * 2, text="Include cost information.")
        lab.tool("feedback", card=card, evidence=feedback)
        lab.engine.tick(timers=False)
        assert lab.active("Architect")["card"] == card
    assert not any(e["operation"] == "staff.request" for e in lab.trace)


def test_pausing_a_prerequisite_does_not_grant_another_lap(tmp_path):
    lab = Lab(tmp_path, **looping(1))
    first = lab.create()
    second = lab.create(dependencies=[first])
    lab.engine.tick()
    lab.act("Developer")
    lab.act("Reviewer", "accept")
    assert lab.active("Developer")["card"] == second
    lab.act("Developer")
    lab.operator("card.take", card=first)
    lab.act("Reviewer", "decline")
    assert lab.board()[second]["waiting"] == [first]
    lab.operator("card.release", card=first)
    lab.boot()
    lab.engine.tick(timers=False)
    assert lab.board()[second]["phase"] == "stalled"
    assert not lab.pending


def test_repeated_confirmation_of_same_delivery_is_not_fresh_human_input(tmp_path):
    from .test_manager import agreement, deliver

    lab = Lab(tmp_path, **looping(1))
    card = deliver(lab)
    agreement(lab, card)
    lab.act("Merger", "stale")
    assert lab.board()[card]["phase"] == "approval"
    lab.tool("confirm", card=card)
    lab.engine.tick(timers=False)
    assert lab.board()[card]["phase"] == "stalled" and not lab.pending
    assert "develop/merge" in lab.board()[card]["reason"]


def test_external_change_to_integrated_heads_refreshes_assessment_budget(tmp_path):
    from .test_planning import approve, candidate

    lab, parent, _, _ = candidate(tmp_path)
    approve(lab, parent)
    with lab.store.transaction(read=True) as tx:
        assert loops.read(tx, tx.card(parent))["counts"]["umbrella/assess"] == 1
    lab.forge.targets["demo/project"] = "2" * 40
    lab.reconcile_sources()
    with lab.store.transaction(read=True) as tx:
        assert loops.read(tx, tx.card(parent))["counts"] == {}
    lab.engine.tick(timers=False)
    assert lab.active("Architect")["card"] == parent


def test_failed_preflight_cannot_repeat_indefinitely(tmp_path):
    from galere.scheduler import complete

    lab = Lab(tmp_path, **looping(1))
    card = start(lab)
    run = lab.active("Architect")
    lab.pending.clear()
    complete(lab.store, run["request"], error="Report changed", metrics={"approval_invalidated": True})
    lab.engine.tick(timers=False)
    assert not lab.pending and lab.board()[card]["phase"] == "stalled"
    assert "report/propose (approval_invalidated)" in lab.board()[card]["reason"]


def test_removing_an_open_cards_pipeline_from_git_keeps_the_previous_settings(tmp_path):
    lab, seed, _ = setup(tmp_path)
    edit = lab.tool("configuration")
    cfg = edit["config"]
    cfg["pipelines"]["urgent"] = deepcopy(cfg["pipelines"]["develop"])
    lab.operator("configure", **edit)
    card = lab.create(pipeline="urgent")
    assert not lab.operator("sync")
    revision = config(lab)["revision"]
    git(seed, "pull", "--ff-only", "origin", "galere/active")
    pipelines = cfg["pipelines"]
    pipelines["priority"] = pipelines.pop("urgent")
    upstream(seed, key="pipelines", value=pipelines)
    message = lab.operator("sync")
    assert "urgent has waiting cards" in message
    local = History(lab.store, lab.project)
    assert local.git("rev-parse", "HEAD") == revision == config(lab)["revision"]
    assert local.git("status", "--short") == ""
    with pytest.raises(Error, match="has waiting cards"):
        lab.operator("configure", config=cfg, revision=revision)
    lab.operator("configure", config=cfg, revision=revision, rename_pipelines={"urgent": "priority"})
    lab.engine.tick(timers=False)
    assert lab.active("Developer")["card"] == card
    assert lab.active("Developer")["config"]["pipeline"] == "priority"


def test_v2_literal_choice_examples_survive_migration_and_preview():
    old = v2()
    literal = r"Explain {{choices}}, \{{choices}} and {{choices}}."
    old["pipelines"]["standard"]["states"]["develop"]["prompt"] = literal
    cfg = Project.parse(old)
    prompt = cfg["steps"]["develop"]["prompt"]
    text = steps.render(prompt, {"done": {"description": "Publish {{choices}}."}})
    assert literal in text and text.count("Choose one result") == 1
    assert text.endswith("Publish {{choices}}.")
    assert Project.parse(cfg)["steps"]["develop"]["prompt"] == prompt


def test_migration_combines_link_fields_with_a_required_reason():
    old = v2()
    all_links = ["links.task", "links.delivery", *(f"links.l{i}" for i in range(62))]
    old["signals"]["extra"] = {"description": "Publish the evidence.", "require": all_links}
    old["pipelines"]["standard"]["states"]["develop"]["on"]["extra"] = {
        "to": "review",
        "require": ["reason", "links.delivery"],
    }
    choice = Project.parse(old)["steps"]["develop"]["choices"]["extra"]
    assert choice["require"] == all_links + ["reason"]


def test_blocked_worker_cannot_supply_a_delivery_signature(tmp_path):
    lab = Lab(tmp_path)
    card = intake(lab)
    lab.act("Developer", "blocked", links=dict(task=ISSUE, delivery=PR))
    manager = Manager(lab.store, lab.project, lab.forge)
    assert manager._authors(lab.board()[card], "Developer") == []


def test_choice_edits_are_allowed_after_saving_the_last_unlink(tmp_path):
    lab = Lab(tmp_path)
    edit = lab.tool("configuration")
    cfg = edit["config"]
    cfg["steps"]["audit"] = deepcopy(cfg["steps"]["review"])
    node = cfg["pipelines"]["develop"]["states"]["review"]
    node["step"] = "audit"
    edit["revision"] = lab.operator("configure", **edit)
    cfg["steps"]["review"]["choices"]["accept"]["require"] = ["reason"]
    node["step"] = "review"
    lab.operator("configure", **edit)
    assert config(lab)["config"]["steps"]["review"]["choices"]["accept"]["require"] == ["reason"]


def test_verification_uses_old_step_duties_and_current_identities_for_open_cards(tmp_path, monkeypatch):
    from galere.github import assignments

    cfg = defaults()
    cfg["apps"]["code"] = dict(id=2, installation=2, slug="code")
    cfg["workers"]["Builder"] = dict(role="Custom", app="code")
    cfg["steps"]["develop"]["worker"] = "Builder"
    lab = Lab(tmp_path, **cfg)
    card = lab.create()
    lab.engine.tick()
    lab.act("Builder", "blocked")
    edited = deepcopy(config(lab)["config"])
    edited["steps"]["develop"]["worker"] = "Developer"
    edited["apps"]["code"]["slug"] = "current-code"
    captured = []

    def verify(cfg, **kwargs):
        captured.append(kwargs.get("captured", ()))
        return {app["slug"]: roles for app, roles in assignments(cfg, cfg["repositories"][0], **kwargs)}

    monkeypatch.setattr(lab.service.apps, "verify", verify)
    assert "Developer" in lab.operator("verify", config=edited)["current-code"]
    assert len(captured[-1]) == 1
    lab.operator("card.delete", card=card)
    assert "Developer" not in lab.operator("verify", config=edited)["current-code"]
    assert not captured[-1]


@pytest.mark.parametrize("secondary", [ISSUE, "https://github.com/outside/org/pull/42", "not a link"])
def test_delivery_check_validates_every_link_before_review(tmp_path, secondary):
    lab = Lab(tmp_path)
    card = intake(lab)
    lab.act("Developer", links={"task": ISSUE, "delivery": PR, "delivery-2": secondary})
    assert lab.active("Developer")["purpose"] == "resend"
    assert lab.board()[card]["links"] == {"task": ISSUE}
    assert transitions(lab, card) == []
    with lab.store.transaction(read=True) as tx:
        assert (
            tx.one("SELECT details FROM events WHERE kind='result.invalid'")["details"]["field"]
            == "/links/delivery"
        )


@pytest.mark.parametrize(
    ("legacy", "conflict"),
    [(False, {"mergeable": False}), (True, {"mergeable": None, "mergeable_state": "dirty"})],
)
def test_conflicting_delivery_returns_to_its_author_before_review(tmp_path, legacy, conflict):
    cfg = Project.parse(v2()) if legacy else defaults()
    if not legacy:
        rename_choice(cfg, "develop", "develop", "ready", "publish")
    lab = Lab(tmp_path, **cfg)
    card = intake(lab)
    dev = lab.active("Developer")
    prompt = prompts.worker(dev, "", [])
    assert "Before testing and publishing each PR" in prompt
    assert "merge the latest base branch into the PR branch" in prompt
    assert "Only the Merger may merge a PR into its base after approval" in prompt
    stacked = PR + "3"
    lab.forge.publish(dev)
    lab.forge.publish(dev, url=stacked, base="parent")
    lab.forge.pulls[PR].update(mergeable=True, mergeable_state="blocked")
    pull = lab.forge.pulls[stacked]
    pull.update(conflict)
    links = {"task": ISSUE, "delivery": PR, "delivery-2": stacked}
    status = "ready" if legacy else "publish"
    lab.act("Developer", status, links=links)
    retry = lab.active("Developer")
    assert retry["session"] == dev["session"] and retry["purpose"] == "resend"
    reason = retry["context"]["previous_error"]
    assert "Merge conflicts" in reason and stacked in reason and "retest" in reason
    assert lab.board()[card]["links"] == {"task": ISSUE}
    assert transitions(lab, card) == ([("develop", "ready"), ("check_delivery", "invalid")] if legacy else [])

    pull.update(mergeable=True, mergeable_state="behind", head={"sha": "2" * 40})
    lab.act("Developer", status, links=links)
    assert lab.active("Reviewer")["context"]["links"] == links


def test_pending_mergeability_rechecks_the_same_reply_before_review(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    intake(lab)
    dev = lab.active("Developer")
    lab.forge.publish(dev)
    manager = Manager(lab.store, lab.project, lab.forge, dev["context"]["project"])
    raw = encode(dict(request=dev["request"], status="ready", links=dict(task=ISSUE, delivery=PR)))
    pull = lab.forge.pulls[PR]
    pull.update(mergeable=None, mergeable_state="unknown")
    delays = []

    def wait(seconds):
        delays.append(seconds)
        pull.update(mergeable=True, mergeable_state="unstable")

    monkeypatch.setattr(runtime.time, "sleep", wait)
    result = runtime.verify_available(
        lambda: runtime.verify_worker(manager, dev, raw), lambda: None, runtime.logs.Log(lab.store, dev)
    )
    assert delays == [1] and result == {"published": "delivery"}
