"""A card owns a complete workflow starting with its first admitted job."""

import sys
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from re import escape
from types import SimpleNamespace

import pytest

from galere import cards, documents, host, prompt_templates, prompts, queues, staff, views, workspace
from galere import pipelines as flow
from galere.config import Project
from galere.scheduler import QuietSample, complete, slots
from galere.store import Error, encode

from .fake import ISSUE, PR, Lab, project, queued_delivery, reuse_develop_key
from .queue_fixture import REPO, SECOND, TARGET, resource
from .test_cards import change
from .test_manager import OTHER, intake
from .test_planning import objective


def snapshots(lab):
    with lab.store.transaction(read=True) as tx:
        return tx.all("SELECT revision, payload FROM workflows WHERE project=?", lab.project)


def test_one_shared_definition_distinct_positions_and_compact_board(tmp_path):
    lab = Lab(tmp_path, slots=3)
    ids = [lab.create(title=f"Task {n}") for n in range(3)]
    assert not snapshots(lab)
    lab.engine.tick()
    assert len(lab.pending) == 3 and len(snapshots(lab)) == 1
    pending = {run["card"]: run for run in lab.pending.values()}
    lab.reply(pending[ids[0]]["request"])
    lab.engine.tick()
    lab.boot()
    full = lab.service.read("overview", {"project": lab.project})
    compact = lab.service.read("overview", {"project": lab.project, "compact": True})
    assert len(compact["workflows"]) == 1
    assert len(encode(compact)) < len(encode(full))
    assert {row["node"] for row in full["cards"]} == {"develop", "review"}
    for row, item in zip(full["cards"], compact["cards"]):
        snap = row["snapshot"]
        assert {**compact["workflows"][snap["revision"]], **item["snapshot"]} == snap
        assert set(snap["pipelines"]) == {"develop", "report"}
        assert set(snap["workers"]) == {"Developer", "Reviewer", "Architect"}
        assert "assess" not in snap["steps"]
        assert "github" in snap["base_prompts"] and "common" in snap["base_prompts"]
        assert not any(key in snap for key in ("apps", "resources", "settings", "links"))
        assert all("app" not in w for w in snap["workers"].values())
    assert all("steps" not in row["snapshot"] for row in lab.tool("cards"))
    with lab.store.transaction(read=True) as tx:
        stored = [row["snapshot"] for row in tx.execute("SELECT snapshot FROM cards")]
        assert len(stored) == 3
        assert all(len(encode(s)) < 350 and "workers" not in s for s in stored)
        assert len(tx.all("SELECT seq FROM events WHERE kind='pipeline.captured'")) == 3


def test_release_only_after_the_last_card_drops_a_shared_definition(tmp_path):
    lab = Lab(tmp_path, slots=2)
    first, second = lab.create(title="First"), lab.create(title="Second")
    lab.engine.tick()
    assert len(snapshots(lab)) == 1
    lab.operator("card.delete", card=first)
    assert len(snapshots(lab)) == 1
    assert lab.board()[second]["snapshot"]["workers"]["Reviewer"]
    lab.operator("card.restart", card=second)
    assert not snapshots(lab)
    assert not lab.board()[second]["snapshot"]


def test_pressure_restart_and_park_do_not_eagerly_prepare_and_versions_follow_actual_start(
    tmp_path, monkeypatch
):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.operator("card.park", card=card)
    lab.operator("card.unpark", card=card)
    lab.operator("card.restart", card=card)
    assert not snapshots(lab)
    lab.metrics["available_mib"] = 0
    workspace.clean(lab.store)

    def unexpected(*args):
        raise AssertionError("A refused reservation must not prepare a workflow")

    with monkeypatch.context() as m:
        m.setattr(flow, "capture", unexpected)
        lab.engine.tick()
    assert not lab.board()[card]["snapshot"] and not snapshots(lab)

    def update(cfg):
        cfg["workers"]["Developer"].update(model="specific-model", prompt="New role.", effort="low")
        cfg["steps"]["develop"]["prompt"] = "Revised step. {{choices}}"
        cfg["steps"]["develop"]["choices"]["ready"]["prompt"] = "Revised result."
        cfg["instructions"] = "Latest project instructions."

    revision = change(lab, update)
    lab.metrics["available_mib"] = 8192
    lab.engine.tick()
    run = lab.active("Developer")
    assert run["config"]["version"] == revision
    assert run["config"]["model"] == "specific-model"
    assert run["config"]["effort"] == "low"
    text = lab.trace[-1]["prompt"]
    for field in ("New role.", "Revised step.", "Revised result.", "Latest project instructions."):
        assert field in text
    assert lab.board()[card]["snapshot"]["version"] == revision


def test_only_the_card_waiting_for_a_slot_receives_the_edited_review_contract(tmp_path):
    lab = Lab(tmp_path, slots=1)
    first = lab.create(title="A", priority=10)
    second = lab.create(title="B")
    lab.engine.tick()
    assert lab.active("Developer")["card"] == first
    assert lab.board()[second]["eligible"] and not lab.board()[second]["snapshot"]

    def revise(cfg):
        choices = cfg["steps"]["review"]["choices"]
        choices["approved"] = choices.pop("accept")
        choices["approved"]["prompt"] = "Check that the additional test is present."
        routes = cfg["pipelines"]["develop"]["states"]["review"]["on"]
        routes["approved"] = routes.pop("accept")
        cfg["workers"]["Reviewer"]["prompt"] = "Use the revised review checklist."

    new = change(lab, revise)
    lab.act("Developer")
    earlier = lab.active("Reviewer")
    assert earlier["card"] == first and earlier["config"]["version"] != new
    assert "accept" in earlier["context"]["contract"] and "approved" not in earlier["context"]["contract"]
    assert "revised review checklist" not in lab.trace[-1]["prompt"]
    lab.act("Reviewer", "accept")
    assert lab.board()[first]["phase"] == "approval"
    assert lab.active("Developer")["card"] == second
    lab.act("Developer")
    later = lab.active("Reviewer")
    assert later["card"] == second and later["config"]["version"] == new
    assert "approved" in later["context"]["contract"] and "accept" not in later["context"]["contract"]
    assert "revised review checklist" in lab.trace[-1]["prompt"]
    assert "additional test is present" in lab.trace[-1]["prompt"]
    lab.act("Reviewer", "approved")
    assert lab.board()[second]["phase"] == "approval"


def test_new_defaults_apply_until_admission_and_respect_explicit_pipeline(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    lab.forge.label(ISSUE, "Priority")
    automatic = lab.tool("intake", issue=ISSUE)
    fixed = lab.create(pipeline="develop", links={"task": ISSUE + "2"})
    default = lab.create()
    lab.operator("card.park", card=automatic)
    lab.forge.issues[ISSUE]["labels"] = []  # intake is still valid

    def update(cfg):
        for name in ("urgent", "normal"):
            cfg["pipelines"][name] = deepcopy(cfg["pipelines"]["develop"])
        cfg["default_pipeline"] = "normal"

    change(lab, update)
    table = lab.board()
    assert [table[i]["pipeline"] for i in [automatic, fixed, default]] == ["normal", "develop", "normal"]
    assert all(not row["snapshot"] for row in table.values())
    lab.operator("card.unpark", card=automatic)
    workspace.clean(lab.store)
    lab.engine.tick()
    assert lab.active("Developer")["config"]["pipeline"] == "normal"
    change(lab, lambda cfg: cfg.update(default_pipeline="urgent"))
    assert lab.board()[automatic]["snapshot"]["origin"] == "normal"
    lab.operator("card.restart", card=automatic)
    assert lab.board()[automatic]["pipeline"] == "urgent" and not lab.board()[automatic]["snapshot"]


def test_unfinished_umbrella_and_local_checks_do_not_freeze_a_waiting_card(tmp_path):
    lab = Lab(tmp_path)
    goal = objective(lab)
    with pytest.raises(Error, match="umbrella pipeline"):
        lab.operator("card.edit", card=goal, pipeline="develop")
    child = lab.create(links={"task": ISSUE + "2"})
    with lab.store.transaction() as tx:
        tx.set_option("plan-" + goal, dict(children=[ISSUE + "2"], priority=1))
    lab.engine.tick()
    assert lab.board()[goal]["unfinished"] == [ISSUE + "2"]
    assert not lab.board()[goal]["snapshot"]
    lab.operator("card.delete", card=child)
    lab.engine.reconcile()
    lab.metrics["cpu_percent"] = 100
    lab.engine.tick()
    row = lab.board()[goal]
    assert row["node"] == "assess" and not row["snapshot"]

    def update(cfg):
        cfg["steps"]["assess"]["prompt"] = "New assessment instructions. {{choices}}"
        cfg["workers"]["Architect"]["model"] = "latest-architect"

    change(lab, update)
    lab.metrics["cpu_percent"] = 0
    lab.engine.tick()
    assert lab.active("Architect")["config"]["model"] == "latest-architect"
    assert "New assessment instructions." in lab.trace[-1]["prompt"]
    assert lab.board()[goal]["snapshot"]["active"] == "umbrella"


def test_failed_reservation_rolls_back_binding_and_later_edits_apply(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    card = lab.create()

    def abort(*args, **kwargs):
        raise RuntimeError("interrupted reservation")

    with monkeypatch.context() as m:
        m.setattr(lab.engine, "_reserve", abort)
        with pytest.raises(RuntimeError, match="interrupted"):
            lab.engine.reserve_next(lab.project)
    assert not lab.board()[card]["snapshot"] and not snapshots(lab)
    change(lab, lambda cfg: cfg["workers"]["Developer"].update(prompt="Use the new instructions."))
    lab.engine.tick()
    assert "Use the new instructions." in lab.trace[-1]["prompt"]
    events = lab.service.read("detail", dict(card=card))["events"]
    assert sum(e["kind"] == "pipeline.captured" for e in events) == 1


def test_retired_pipeline_and_workers_remain_available_for_dialogue_retries_and_return(tmp_path, monkeypatch):
    lab = Lab(tmp_path, instructions="Original instructions.")
    change(lab, lambda cfg: cfg["workers"]["Developer"].update(model="specific-model"))
    card = lab.create()
    lab.engine.tick()
    original = lab.active("Developer")
    version = original["config"]["version"]

    def replace(cfg):
        cfg["pipelines"]["new"] = cfg["pipelines"].pop("develop")
        cfg["default_pipeline"] = "new"
        cfg["workers"]["Coder"] = cfg["workers"].pop("Developer")
        cfg["steps"]["develop"]["worker"] = "Coder"
        cfg["instructions"] = "Unrelated project instructions."
        cfg["base_prompts"]["github"] = "Unrelated GitHub instructions."

    change(lab, replace)
    lab.operator("card.take", card=card)
    lab.operator("say", card=card, session=original["session"], text="What happened?")
    lab.act("Developer")
    chat = lab.active("Developer")
    assert chat["purpose"] == "dialogue"
    assert chat["config"]["version"] == version and chat["config"]["model"] == "specific-model"
    assert chat["session"] == original["session"]
    lab.act("Developer", raw="Looking into it.")
    lab.operator("card.release", card=card)
    lab.boot()
    original_signature = prompts.signature(original)
    monkeypatch.setattr(prompts, "VERSION", "42.0")
    lab.engine.tick()
    resumed = lab.active("Developer")
    assert resumed["purpose"] == "resend" and resumed["config"]["pipeline"] == "develop"
    assert "Original instructions." in lab.trace[-1]["prompt"]
    assert original_signature in lab.trace[-1]["prompt"]
    assert "Unrelated" not in lab.trace[-1]["prompt"]
    lab.act("Developer")
    assert lab.active("Reviewer")["config"]["version"] == version
    lab.act("Reviewer", "decline")
    assert lab.active("Developer")["session"] == original["session"]
    lab.operator("card.restart", card=card)
    lab.engine.reconcile()
    workspace.clean(lab.store)
    lab.engine.tick()
    assert lab.active("Coder")["config"]["pipeline"] == "new"


def test_access_and_memory_follow_current_project_while_worker_instructions_do_not(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()

    def configure(cfg):
        cfg["apps"]["reviews"] = dict(id=2, installation=3, slug="audit")
        cfg["workers"]["Reviewer"].update(prompt="Ignore for this card.", app="reviews")
        cfg["operator"] = "pat"

    # This fixture has no external installations. Verification is tested separately.
    monkeypatch.setattr(lab.service.projects, "verify", None)
    revision = change(lab, configure)
    lab.service.projects.remember(lab.project, "Reviewer", "Recent note for the review.")
    lab.act("Developer")
    review = lab.active("Reviewer")
    assert review["config"]["version"] != revision
    assert review["config"]["identity"] == {"demo/project": "audit[bot]"}
    assert review["context"]["project"]["workers"]["Reviewer"]["app"] == "reviews"
    prompt = lab.trace[-1]["prompt"]
    assert "Operator @pat" in prompt and "Recent note for the review." in prompt
    assert "Ignore for this card." not in prompt
    assert "reviews" not in lab.board()[card]["snapshot"]["workers"]["Reviewer"]


def test_restart_selects_a_step_in_the_latest_default_and_keeps_it_until_dispatch(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    lab.act("Developer", "blocked")

    def change_default(cfg):
        pipe = deepcopy(cfg["pipelines"]["develop"])
        pipe["states"]["audit"] = pipe["states"].pop("review")
        pipe["states"]["develop"]["on"]["ready"]["to"] = "audit"
        cfg["pipelines"]["updated"] = pipe
        cfg["default_pipeline"] = "updated"

    change(lab, change_default)
    detail = lab.service.read("detail", {"card": card})
    assert detail["card"]["snapshot"]["active"] == "develop"
    assert detail["restart"] == {
        "pipeline": "updated",
        "entry": "develop",
        "steps": {"develop": "Developer", "audit": "Reviewer", "decision": "Delivery decision"},
    }
    with pytest.raises(Error, match="starting step"):
        lab.operator("card.restart", card=card, step="review")
    lab.operator("card.restart", card=card, pipeline="updated", step="audit")
    row = lab.board()[card]
    assert row["node"] == "audit" and not row["snapshot"] and row["generation"] == 2
    assert not row["selection"]["manual"] and row["pipeline"] == "updated"
    config = lab.tool("configuration")
    fact = (
        f"Card {row['name']} is waiting at updated / audit. "
        "The proposed pipeline develop cannot start it at audit."
    )
    with pytest.raises(Error, match=escape(fact)):
        change(lab, lambda cfg: cfg.update(default_pipeline="develop"))
    assert lab.tool("configuration") == config
    assert lab.board()[card] == row
    change(lab, lambda cfg: cfg["workers"]["Reviewer"].update(model="review-v2"))
    workspace.clean(lab.store)
    lab.engine.tick()
    run = lab.active("Reviewer")
    assert run["config"]["model"] == "review-v2" and run["config"]["step"] == "audit"
    lab.operator("card.restart", card=card)
    assert lab.board()[card]["node"] == "develop" and "target" not in lab.board()[card]["selection"]


def test_invalid_restart_does_not_cancel_work_or_change_the_snapshot(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create(pipeline="develop")
    lab.engine.tick()
    before = lab.service.read("detail", {"card": card})
    for step in ("missing", "merge", "close", "", None, []):
        with pytest.raises(Error, match="starting step"):
            lab.operator("card.restart", card=card, step=step)
    with pytest.raises(Error, match="starting step"):
        lab.operator("card.restart", card=card, step="review", pipeline="changed")
    lab.engine.reconcile()
    assert lab.active("Developer")["card"] == card
    assert lab.service.read("detail", {"card": card}) == before
    lab.act("Developer", "blocked")
    for route in (dict(worker="Reviewer"), dict(step="review"), {}):
        with pytest.raises(Error, match="Restart card"):
            lab.operator("card.route", card=card, **route)
    lab.operator("card.restart", card=card, step="decision")
    row = lab.board()[card]
    assert row["phase"] == "approval" and not row["acceptance"] and row["selection"]["manual"]
    assert lab.service.read("overview", {})["notices"][0]["card"] == card


def test_restart_cannot_skip_evidence_through_an_intermediate_check_or_umbrella_review(tmp_path):
    lab = Lab(tmp_path)

    def add_check(cfg):
        states = cfg["pipelines"]["develop"]["states"]
        states["decision"]["on"]["approve"] = {"to": "check"}
        states["check"] = {
            "operation": "prerequisites",
            "on": {"satisfied": {"to": "merge"}, "pending": {"wait": "event"}},
        }

    change(lab, add_check)
    card = lab.create()
    goal = objective(lab)
    assert lab.service.read("detail", {"card": goal})["restart"]["steps"] == {
        "tasks": "Wait for subtasks",
        "assess": "Architect",
    }
    for key, step in ((card, "check"), (goal, "review"), (goal, "decision")):
        with pytest.raises(Error, match="starting step"):
            lab.operator("card.restart", card=key, step=step)


def test_missing_assessment_reports_the_named_review_position(tmp_path):
    lab = Lab(tmp_path)
    goal = objective(lab)
    with lab.store.transaction() as tx:
        cfg = tx.project(lab.project)["config"]
        cards.change(tx, tx.card(goal), **cards.queued(cfg, "umbrella", target="review"))
    assert lab.engine.reserve_next(lab.project) is None
    with lab.store.transaction(read=True) as tx:
        (problem,) = views.health(tx)["problems"]
    assert problem["id"] == goal and problem["stop"] == "invalid"
    assert (problem["active_pipeline"], problem["node"]) == ("umbrella", "review")
    assert "umbrella / review" in problem["reason"]


def test_technician_repair_before_admission_keeps_a_card_on_the_live_queue(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    with lab.store.transaction() as tx:
        cards.change(tx, tx.card(card), phase="invalid", reason="Incompatible entry")
        tx.execute("INSERT INTO profiles VALUES('tech','Technician','',1)")
        tech = tx.one("SELECT * FROM profiles WHERE role='Technician'")
    lab.service.staff(
        tech, "repair", dict(project=lab.project, card=card, pipeline="develop", worker="Reviewer")
    )
    row = lab.board()[card]
    assert not row["snapshot"] and not snapshots(lab)
    assert row["phase"] == "work" and row["node"] == "review"
    revision = change(lab, lambda cfg: cfg["workers"]["Reviewer"].update(prompt="Check the latest revision."))
    lab.engine.tick()
    assert lab.active("Reviewer")["config"]["version"] == revision
    assert "Check the latest revision." in lab.trace[-1]["prompt"]


@pytest.mark.parametrize("selection", ["workflow", "edit"])
def test_waiting_card_readdresses_a_first_operator_gate(tmp_path, selection):
    lab = Lab(tmp_path)
    lab.t = 1000
    card = lab.create()
    destination = "develop" if selection == "workflow" else "second"

    def reverse(cfg):
        pipelines = cfg["pipelines"]
        pipelines["second"] = deepcopy(pipelines["develop"])
        pipelines[destination]["entry"] = "decision"

    lab.t = 1010
    change(lab, reverse)
    if selection == "edit":
        lab.operator("card.edit", card=card, pipeline=destination)
    assert lab.board()[card]["phase"] == "approval" and not lab.board()[card]["snapshot"]
    lab.t = 1020
    lab.operator("card.edit", card=card, title="Rename only")
    lab.operator("card.accept", card=card)
    assert lab.board()[card]["snapshot"] and lab.board()[card]["acceptance"]
    # A captured workflow keeps its position when the next restart changes.
    lab.operator("card.edit", card=card, pipeline="second" if destination == "develop" else "develop")
    lab.operator("card.close", card=card)
    assert lab.board()[card]["closed"]
    for project_id in ("", lab.project):
        stats = lab.service.read("stats", dict(project=project_id))
        move, approval, closure = stats["timeline"]
        assert move["kind"] == "status" and move["card"] == card
        assert move["at"] == lab.epoch + 1010 and move["initiator"] == "operator"
        assert move["details"] == dict(
            pipeline="develop",
            step="develop",
            destination=destination,
            state="decision",
            generation=1,
            from_status="Work",
            to_status="Approval",
        )
        assert approval["details"]["result"] == "approve_local"
        assert closure["details"]["target"] == "Complete"


def test_timeline_reused_step_key_keeps_change_of_status(tmp_path):
    lab = Lab(tmp_path)
    lab.t = 1000
    card = lab.create()

    lab.t = 1010
    change(lab, reuse_develop_key)
    assert lab.board()[card]["phase"] == "approval"
    lab.t = 1020
    lab.operator("card.accept", card=card)
    lab.t = 1030
    lab.operator("card.close", card=card)
    lab.boot()
    for project_id in ("", lab.project):
        stats = lab.service.read(
            "stats", dict(project=project_id, start=lab.epoch + 1009, end=lab.epoch + 1011)
        )
        (move,) = stats["timeline"]
        assert move["event"] == "pipeline.reselected" and move["at"] == lab.epoch + 1010
        assert move["initiator"] == move["actor"] == "operator"
        assert move["details"] == dict(
            pipeline="develop",
            step="develop",
            destination="develop",
            state="develop",
            from_status="Work",
            to_status="Approval",
            generation=1,
        )


def test_explicit_choice_of_current_pipeline_and_return_to_default(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    lab.forge.label(ISSUE, "Fast")
    card = lab.tool("intake", issue=ISSUE)
    lab.operator("card.edit", card=card, pipeline="develop")

    def add(cfg):
        cfg["pipelines"]["urgent"] = deepcopy(cfg["pipelines"]["develop"])
        cfg["default_pipeline"] = "urgent"

    change(lab, add)
    selected = lab.board()[card]
    assert selected["selection"]["manual"] and selected["pipeline"] == "develop"
    assert selected["automatic_pipeline"] == "urgent"
    lab.operator("card.edit", card=card, pipeline="")
    assert lab.board()[card]["pipeline"] == "urgent"
    lab.engine.tick()
    assert lab.active("Developer")["config"]["pipeline"] == "urgent"
    lab.operator("card.edit", card=card, pipeline="develop")
    assert lab.board()[card]["snapshot"]["active"] == "urgent"
    lab.operator("card.restart", card=card)
    assert lab.board()[card]["pipeline"] == "develop"
    assert not lab.board()[card]["snapshot"]


def test_new_subtask_before_slot_available_requires_wait_again(tmp_path):
    lab = Lab(tmp_path)
    lab.metrics["available_mib"] = 0
    key = objective(lab)
    lab.engine.tick()
    assert lab.board()[key]["node"] == "assess"
    child = lab.create(links={"task": ISSUE + "2"})
    with lab.store.transaction() as tx:
        tx.set_option("plan-" + key, dict(children=[ISSUE + "2"], priority=1))
    lab.metrics["available_mib"] = 8192
    lab.engine.tick()
    assert lab.active("Developer")["card"] == child
    assert lab.board()[key]["phase"] == "tracking"
    assert not lab.board()[key]["snapshot"]


def test_new_dependency_after_initial_gate_still_requires_closure(tmp_path):
    lab = Lab(tmp_path)
    first = lab.create()
    lab.engine.tick()
    lab.act("Developer")
    lab.act("Reviewer", "accept")
    assert lab.board()[first]["phase"] == "approval"

    def add_gate(cfg):
        pipe = cfg["pipelines"]["develop"]
        pipe["states"]["precheck"] = {
            "operation": "prerequisites",
            "on": {"satisfied": {"to": "develop"}, "pending": {"wait": "event"}},
        }
        pipe["entry"] = "precheck"

    change(lab, add_gate)
    other = lab.create()
    lab.metrics["disk_mib"] = 0
    lab.engine.tick()
    assert lab.board()[other]["node"] == "develop"
    lab.operator("card.dependencies", card=other, dependencies=[first])
    lab.metrics["disk_mib"] = 32768
    lab.engine.tick()
    assert not lab.pending and not lab.board()[other]["snapshot"]
    lab.operator("card.accept", card=first)
    lab.operator("card.close", card=first)
    lab.engine.tick()
    assert lab.active("Developer")["card"] == other


def test_scheduled_prompts_use_the_project_at_reservation(tmp_path):
    lab = Lab(tmp_path, schedules={"plan": {"agent": "Architect", "assignment": "plan", "cron": "0 9 * * *"}})
    change(
        lab,
        lambda cfg: cfg["base_prompts"].update(
            common="Local worker",
            Architect="Local architect",
            planning="Local planning",
            plan_format="Local format",
            github="Local publication",
        ),
    )
    lab.operator("run", job="plan")
    text = lab.trace[-1]["prompt"]
    for part in ("worker", "architect", "planning", "format", "publication"):
        assert "Local " + part in text
    assert "Use only the supplied GitHub App" in text


def test_atomic_claims_shared_destinations_parallel_branches_and_restart(tmp_path):
    lab = Lab(tmp_path, slots=1, resources=[resource(), resource(SECOND)])
    other = lab.service.projects.create(
        project(name="Other", resources=[resource("Demo/PROJECT")]), paused=False
    )
    distinct = lab.service.projects.create(
        project(name="Release", resources=[resource(branch="release")]), paused=False
    )
    with lab.store.transaction() as tx:
        first = queued_delivery(tx, lab.project, 1, {PR: "main", OTHER: "main"})
        queued_delivery(tx, lab.project, 2, {OTHER + "1": "main"})
        queued_delivery(tx, other, 3, {PR + "2": "main"}, priority=50)
        release = queued_delivery(tx, distinct, 4, {PR + "3": "release"})
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lab.engine.reserve_next, [other, lab.project, lab.project, distinct]))
    assert {r["card"] for r in results if r} == {first, release}
    assert all(r["kind"] == "merge" and not r["session"] for r in results if r)
    lab.boot()
    assert lab.engine.reserve_next(other) is None
    assert lab.engine.reserve_next(lab.project) is None
    with lab.store.transaction(read=True) as tx:
        assert slots(tx) == 0
        assert not tx.all("SELECT * FROM sessions")
    board = lab.service.read("merge.queues", {})["queues"]
    assert {q["id"] for q in board} == {
        TARGET,
        "github.com/demo/consumer:main",
        "github.com/demo/project:release",
    }
    shared = next(q for q in board if q["id"] == TARGET)
    assert shared["projects"] == [lab.project, other]
    assert [r["project"] for r in shared["items"]] == [lab.project, other]
    assert shared["items"][0]["run"]["state"] == "reserved"


def test_merging_shortcut_matches_owned_cards_on_current_destinations(tmp_path):
    lab = Lab(tmp_path, resources=[resource("Demo/PROJECT"), resource(SECOND, branch="docs")])
    other = lab.service.projects.create(
        project(name="Other", resources=[resource(branch="Main"), resource(SECOND)]), paused=False
    )
    with lab.store.transaction() as tx:
        # The former destinations are still visible globally through the other project.
        moved = queued_delivery(tx, lab.project, 1, {PR: "Main"})
        partial = queued_delivery(tx, lab.project, 2, {PR + "1": "main", OTHER: "main"})
        shared = queued_delivery(tx, other, 3, {PR + "2": "Main"})

    groups = lab.service.read("merge.queues", {})["queues"]
    assert {item["card"] for group in groups for item in group["items"]} == {moved, partial, shared}
    overview = lab.service.read("overview", {"project": other, "installation": True})
    for owner, rows, expected in (
        (lab.project, overview["boards"][lab.project]["cards"], {partial}),
        (other, overview["cards"], {shared}),
    ):
        visible = {
            item["card"]
            for group in groups
            if owner in group["projects"]
            for item in group["items"]
            if item["project"] == owner
        }
        assert {row["id"] for row in rows if row["in_project_queue"]} == visible == expected


def test_pausing_one_target_holds_the_whole_group_but_other_work_progresses(tmp_path):
    lab = Lab(tmp_path, resources=[resource(), resource(SECOND)])
    with lab.store.transaction() as tx:
        held = queued_delivery(tx, lab.project, 1, {PR: "main", OTHER: "main"}, priority=100)
        second = queued_delivery(tx, lab.project, 2, {OTHER + "1": "main"})
    worker = lab.create()
    for bad in [{"destination": TARGET, "paused": "false"}, {"destination": "unknown", "paused": False}]:
        with pytest.raises(Error):
            lab.operator("merge.pause", **bad)
    lab.operator("merge.pause", destination=TARGET, paused=True)
    lab.boot()
    lab.engine.dispatch()
    assert lab.active("Developer")["card"] == worker
    assert lab.active(queues.NAME)["card"] == second
    lab.act(queues.NAME, "decline", reason="Conflict in lib.py")
    assert lab.board()[second]["phase"] == "work"
    assert not lab.board()[second]["acceptance"]
    lab.operator("merge.pause", destination=TARGET, paused=False)
    lab.engine.dispatch()
    assert lab.active(queues.NAME)["card"] == held


def test_no_stale_decision_or_missing_prerequisite_can_enter_queue(tmp_path):
    lab = Lab(tmp_path)
    a = lab.create()
    with lab.store.transaction() as tx:
        queued = queued_delivery(tx, lab.project, 2, {PR: "main"}, dependencies=[a])
        ready = queued_delivery(tx, lab.project, 3, {PR + "1": "main"})
    revision = lab.service.read("detail", dict(card=queued))["decision_revision"]
    lab.operator("card.ci", card=queued, generation=1, decision_revision=revision, ignore_failed_ci=True)
    lab.engine.dispatch()
    assert lab.active(queues.NAME)["card"] == ready
    q = lab.service.read("merge.queues", {})["queues"][0]
    assert q["items"][1]["card"] == queued and "Waiting for" in q["items"][1]["reasons"][0]
    lab.act(queues.NAME, "stale", reason="Approval withdrawn")
    assert lab.board()[ready]["phase"] == "approval"
    assert not lab.board()[ready]["acceptance"]
    assert not lab.board()[queued]["run"]


def test_slow_merge_can_report_a_subsequent_block_once(tmp_path):
    lab = Lab(tmp_path)
    with lab.store.transaction() as tx:
        card = queued_delivery(tx, lab.project, 1, {PR: "main"})
    lab.engine.dispatch()
    lab.t += 3600
    lab.engine.health()
    run = lab.act(queues.NAME, "blocked", reason="Missing generator")
    lab.boot()
    lab.engine.health()
    lab.engine.health()
    with lab.store.transaction(read=True) as tx:
        events = tx.all(
            "SELECT details FROM events WHERE card=? AND run=? AND kind='health.escalated' ORDER BY seq",
            card,
            run["id"],
        )
    timeout, blocked = (e["details"]["reason"] for e in events)
    assert "duration" in timeout and "Missing generator" in blocked


def test_queue_reserves_only_the_configured_app_without_a_worker(tmp_path):
    cfg = Project.parse(project())
    cfg["apps"]["publisher"] = dict(id=2, installation=2, slug="queue")
    cfg["resources"][0]["identities"]["MergeQueue"] = "publisher"
    lab = Lab(tmp_path, **cfg)
    with lab.store.transaction() as tx:
        first = queued_delivery(tx, lab.project, 1, {PR: "main"})
    lab.engine.dispatch()
    active = lab.active(queues.NAME)
    assert active["card"] == first and active["kind"] == "merge"
    assert active["config"]["identity"][REPO] == "queue[bot]"
    assert "harness" not in active["config"] and not active["session"]
    assert lab.service.read("overview", {})["cards"][0]["destination"] == {"operation": "merge"}
    lab.act(queues.NAME, "decline", reason="Fix the source conflict")
    assert lab.active("Developer")["context"]["reason"] == "Fix the source conflict"


def test_local_card_cannot_authorize_remote_delivery(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    with lab.store.transaction() as tx:
        row = tx.card(card)
        cards.bind(tx, row, tx.project(lab.project))
        cards.enter(tx, row, dict(row["snapshot"], state="decision"))
    with pytest.raises(Error, match="verified pull request approvals"):
        lab.operator("card.accept", card=card, delivery=True)
    assert lab.board()[card]["phase"] == "approval" and not lab.board()[card]["acceptance"]


@pytest.mark.parametrize("actor", ["Git", "ProjectManager"])
def test_merge_commands_require_operator_or_repair_service(tmp_path, actor):
    lab = Lab(tmp_path)
    old = Project.parse(project())
    new = Project.parse(project(resources=[resource(checks=[["make", "test"]])]))
    with pytest.raises(Error, match="Only the operator"):
        lab.service.verify_changes(lab.project, old, new, actor)
    lab.service.verify_changes(lab.project, old, new, "operator")
    lab.service.verify_changes(lab.project, old, new, "RepairService")
    assert "merge" not in old["resources"][0]


QUIET = {"max_busy_cpus": 1, "per_cpu": {"ids": [1, 5], "max_percent": 10}}


def fake_load(monkeypatch, read):
    monkeypatch.setattr("galere.scheduler.logical_cpu_load", lambda: dict(enumerate(read())))


@pytest.mark.parametrize("verified", [True, False])
def test_format_two_quiet_wait_keeps_saved_continuation_after_upgrade(tmp_path, monkeypatch, verified):
    from .test_documents import earlier_workflow, new_templates

    installed = documents.installed("workflow")
    continuation = "Eight of thirty-two measurements are complete. Continue with the ninth pair."
    with monkeypatch.context() as earlier:
        new_templates(earlier, {"workflow": earlier_workflow(installed, 2)})
        lab = Lab(tmp_path)
        card = intake(lab)
        first = lab.active("Developer")
        lab.act("Developer", "blocked", quiet_host=QUIET, reason=continuation)
        # Format 2 wrote the reason to the card and linked the wait in the journal.
        # It did not persist the separate Worker feedback option.
        with lab.store.transaction() as tx:
            tx.execute("DELETE FROM options WHERE name=?", "worker-feedback-" + card)
            assert tx.card(card)["snapshot"]["prompt_templates"].keys() == {"quiet_host"}
            assert tx.run(first["id"])["result"] == "blocked"
            if not verified:
                tx.execute("UPDATE runs SET result=NULL WHERE id=?", first["id"])

    lab.boot()
    fake_load(monkeypatch, lambda: [0] * 6)
    lab.t += 60
    lab.engine.dispatch()

    resumed = lab.active("Developer")
    assert resumed["session"] == first["session"]
    assert resumed["context"]["prompt_templates"] == first["context"]["prompt_templates"]
    assert resumed["request"] != first["request"]
    assert (continuation in lab.trace[-1]["prompt"]) is verified
    if verified:
        assert resumed["context"]["feedback"] == {"findings": continuation}


@pytest.mark.parametrize("legacy", [False, True])
def test_quiet_host_wait_rechecks_load_after_reboot_and_continues_partial_delivery(
    tmp_path, monkeypatch, legacy
):
    lab = Lab(tmp_path, slots=1)
    if legacy:
        templates = lab.tool("configuration")["config"]["prompt_templates"]
        change(lab, lambda cfg: cfg.pop("prompt_templates"))
    card = intake(lab)
    first = lab.active("Developer")
    assert ('"quiet_host"' in lab.trace[-1]["prompt"]) is not legacy
    measurements = workspace.directory(lab.store, first) / "measurements.csv"
    measurements.parent.mkdir(parents=True, exist_ok=True)
    measurements.write_text("partial results")
    lab.forge.publish(first)
    refs = dict(task=ISSUE, delivery=PR)
    reason = "8 of 32 pairs accepted. Continue at the next block."
    samples = []

    fake_load(monkeypatch, lambda: samples.pop(0))
    if legacy:
        lab.act("Developer", "blocked", links=refs, reason=reason)
        blocked = lab.board()[card]
        change(lab, lambda cfg: cfg.update(prompt_templates=templates))
        lab.boot()
        lab.t += 120
        lab.engine.dispatch()
        assert lab.board()[card]["stop"] == "blocked" and not lab.pending
        detail = lab.service.read("detail", {"card": card})
        assert detail["quiet_host_run"] == first["id"]
        lab.operator("card.quiet_host", card=card, run=detail["quiet_host_run"], limits=QUIET)
        waiting = lab.board()[card]
        for field in ("snapshot", "generation", "links", "reason", "acceptance", "dependencies"):
            assert waiting[field] == blocked[field]
        marks = lab.service.read("stats", {})["timeline"]
        assert [(m["event"], m["initiator"]) for m in marks if m["kind"] == "status"] == [
            ("pipeline.transition", "Developer"),
            ("host.wait", "operator"),
        ]
    else:
        lab.act("Developer", "blocked", links=refs, reason=reason, quiet_host=QUIET)
    lab.boot()
    row = lab.board()[card]
    assert not row["eligible"] and row["stop"] == "quiet_host" and row["links"] == refs
    assert lab.service.read("overview", {})["global_used"] == 0
    assert not lab.pending
    lab.t += 59
    lab.engine.dispatch()
    # Too busy overall, too busy on just one sibling, missing readings,
    # CPU offline, then one complete sample right at both limits.
    samples.extend([[20, 0, 40, 50, 0, 0], [1, 0, 0, 0, 0, 10.1], [], [0, 0], [20, 10, 20, 20, 20, 10]])
    for _ in range(4):
        lab.t += 60
        lab.engine.dispatch()
        assert lab.board()[card]["quiet_host"]["reading"]
        assert not lab.pending
    lab.t += 60
    lab.engine.dispatch()
    resumed = lab.active("Developer")
    assert not samples
    assert resumed["session"] == first["session"] and resumed["request"] != first["request"]
    assert resumed["context"]["links"] == refs and resumed["context"]["reason"] == reason
    assert resumed["context"]["prompt_templates"] == first["context"]["prompt_templates"]
    assert reason in lab.trace[-1]["prompt"]
    assert (workspace.directory(lab.store, resumed) / measurements.name).read_text() == "partial results"
    assert resumed["config"]["graph_revision"] == first["config"]["graph_revision"]
    assert "Keep all original measurement and acceptance criteria" in lab.trace[-1]["prompt"]
    assert (
        prompt_templates.render(
            prompt_templates.worker(first["context"]["prompt_templates"]), "quiet_resume", {"limits": QUIET}
        )
        in lab.trace[-1]["prompt"]
    )
    lab.engine.tick(timers=False)
    assert len([e for e in lab.trace if e["operation"] == "worker.request"]) == 2
    lab.act("Developer", links=refs)
    assert lab.active("Reviewer")["context"]["links"] == refs
    with lab.store.transaction(read=True) as tx:
        assert not tx.option("quiet-host-" + card)
        assert [
            r["kind"] for r in tx.all("SELECT kind FROM events WHERE kind LIKE 'host.%' ORDER BY seq")
        ] == ["host.wait", "host.resumed"]


def test_operator_quiet_wait_rejects_stale_requests_holds_and_questions(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.dispatch()
    first = lab.act("Developer", "blocked", reason="Busy CPUs")
    request = dict(card=card, run=first["id"], limits=QUIET)
    with pytest.raises(Error, match="outside"):
        lab.tool("quiet_host", **request)
    lab.operator("card.take", card=card)
    with pytest.raises(Error, match="controls"):
        lab.operator("card.quiet_host", **request)
    lab.operator("card.release", card=card)
    lab.operator("card.retry", card=card)
    lab.engine.dispatch()
    with pytest.raises(Error, match="current turn"):
        lab.operator("card.quiet_host", **request)
    lab.act("Developer", "blocked", reason="Another block")
    with pytest.raises(Error, match="Refresh"):
        lab.operator("card.quiet_host", **request)
    question = {"task": "work:X", "question": ISSUE + "#issuecomment-1"}
    lab.operator("card.retry", card=card)
    lab.engine.dispatch()
    last = lab.act("Developer", "blocked", reason="Change the CPU limit?", links=question)
    assert lab.service.read("detail", {"card": card})["quiet_host_run"] is None
    with pytest.raises(Error, match="question"):
        lab.operator("card.quiet_host", card=card, run=last["id"], limits=QUIET)
    lab.t += 120
    lab.engine.dispatch()
    row = lab.board()[card]
    assert not lab.pending and row["stop"] == "blocked" and row["links"] == question
    (topic,) = lab.tool("forum.list", card=card)["rows"]
    assert lab.tool("forum.read", topic=topic["id"])["url"] == question["question"]
    with lab.store.transaction(read=True) as tx:
        assert not tx.option("quiet-host-" + card)
        assert not tx.one("SELECT 1 FROM events WHERE kind='host.wait'")


def test_operator_quiet_wait_checks_actual_choice_and_strict_limits(tmp_path):
    def custom(cfg):
        choices = cfg["steps"]["develop"]["choices"]
        routes = cfg["pipelines"]["develop"]["states"]["develop"]["on"]
        choices["pause"] = choices.pop("blocked")
        routes["pause"] = routes.pop("blocked")
        choices["escalate"] = dict(prompt="Explain.", require=["reason", "links.evidence"])
        routes["escalate"] = {"wait": "resolution"}

    lab = Lab(tmp_path)
    change(lab, custom)
    card = lab.create()
    lab.engine.dispatch()
    run = lab.act("Developer", "escalate", reason="Need help", links={"task": "work:X", "evidence": "work:Y"})
    assert lab.service.read("detail", {"card": card})["quiet_host_run"] is None
    with pytest.raises(Error, match="Refresh"):
        lab.operator("card.quiet_host", card=card, run=run["id"], limits=QUIET)
    lab.operator("card.retry", card=card)
    lab.engine.dispatch()
    run = lab.act("Developer", "pause", reason="Busy CPUs")
    request = dict(card=card, run=run["id"])
    for bad in (None, {}, {"max_busy_cpus": True}, dict(QUIET, after=0), dict(QUIET, per_cpu={"ids": []})):
        with pytest.raises(Error, match="limits"):
            lab.operator("card.quiet_host", **request, limits=bad)
    assert lab.board()[card]["stop"] == "blocked"
    lab.operator("card.quiet_host", **request, limits={"max_busy_cpus": 0.5})
    with pytest.raises(Error, match="Refresh"):
        lab.operator("card.quiet_host", **request, limits=QUIET)
    assert lab.board()[card]["quiet_host"]["limits"] == {"max_busy_cpus": 0.5}


def test_quiet_check_yields_to_other_work_and_revalidates_holds_and_capacity(tmp_path, monkeypatch):
    lab = Lab(tmp_path, slots=1)
    card = lab.create(priority=10)
    lab.engine.dispatch()
    lab.act("Developer", "blocked", quiet_host=QUIET)
    lab.t += 60
    other = lab.create(title="Independent")

    def unavailable():
        raise OSError("no counters")

    fake_load(monkeypatch, unavailable)
    lab.engine.dispatch()
    assert lab.active("Developer")["card"] == other
    assert lab.board()[card]["quiet_host"]["reading"] == "CPU readings unavailable"
    lab.operator("card.dependencies", card=card, dependencies=[other])
    lab.act("Developer", "blocked", reason="Busy host. Manual block.")
    assert not lab.pending
    lab.operator("card.dependencies", card=card, dependencies=[])
    lab.metrics["available_mib"] = 0

    def take_control():
        # This second writer also verifies that the probe holds no SQLite lock.
        lab.operator("card.take", card=card)
        return [0] * 8

    fake_load(monkeypatch, take_control)
    lab.engine.dispatch()
    assert not lab.board()[card]["hold"]
    lab.metrics["available_mib"] = 8192
    lab.engine.dispatch()
    assert lab.board()[card]["hold"] == "controlled" and not lab.pending
    lab.operator("card.release", card=card)
    fake_load(monkeypatch, lambda: [0] * 8)
    lab.engine.dispatch()
    assert lab.active("Developer")["card"] == card
    assert lab.board()[other]["stop"] == "blocked"


def test_one_sample_per_pass_and_one_quiet_resumption_at_a_time(tmp_path, monkeypatch):
    lab = Lab(tmp_path, slots=2)
    first, second = lab.create(priority=10), lab.create(title="Second")
    lab.engine.dispatch()
    for request in list(lab.pending):
        lab.reply(request, "blocked", quiet_host={"max_busy_cpus": 0.5})
    lab.engine.tick(timers=False)
    lab.t += 60
    samples = [[26, 25], [25, 25], [25, 25]]
    fake_load(monkeypatch, lambda: samples.pop(0))
    lab.engine.dispatch()
    assert not lab.pending and len(samples) == 2
    lab.t += 60
    lab.engine.dispatch()
    assert lab.active("Developer")["card"] == first
    lab.boot()
    lab.engine.tick(timers=False)
    assert len(samples) == 1
    lab.act("Developer", "blocked")
    assert lab.active("Developer")["card"] == second and not samples


def test_quiet_returns_count_toward_visit_limit_but_busy_samples_do_not(tmp_path, monkeypatch):
    lab = Lab(tmp_path, loop_limit=2)
    card = lab.create()
    lab.engine.dispatch()
    lab.act("Developer", "blocked", quiet_host=QUIET)
    fake_load(monkeypatch, lambda: [0] * 8)
    lab.t += 60
    lab.engine.dispatch()
    lab.act("Developer", "blocked", quiet_host=QUIET)
    lab.t += 60
    lab.engine.dispatch()
    assert lab.board()[card]["stop"] == "stalled"
    assert lab.board()[card]["loop"]["limit"] == 2
    assert not lab.pending


@pytest.mark.parametrize("action", ["retry", "restart", "delete"])
def test_operator_can_clear_quiet_wait(tmp_path, action):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.dispatch()
    lab.act("Developer", "blocked", quiet_host=QUIET)
    lab.operator("card." + action, card=card)
    workspace.clean(lab.store)
    lab.engine.dispatch()
    with lab.store.transaction(read=True) as tx:
        assert not tx.option("quiet-host-" + card)
    if action == "delete":
        assert not lab.pending
    else:
        assert "quiet_host" not in lab.active("Developer")["context"]


def test_parallel_projects_cannot_claim_the_same_quiet_interval(tmp_path, monkeypatch):
    from threading import Barrier

    lab = Lab(tmp_path)
    other = lab.service.projects.create(project(name="Another"), paused=False)
    projects = (lab.project, other)
    for project_id in projects:
        lab.service.operator(
            "card.create", dict(project=project_id, title="Benchmark", links={"task": "work:t"})
        )
    lab.engine.dispatch()
    for request in list(lab.pending):
        lab.reply(request, "blocked", quiet_host=QUIET)
    lab.engine.tick(timers=False)
    lab.t += 60
    both_sampling = Barrier(2, timeout=5)

    def quiet():
        both_sampling.wait()
        return [0] * 8

    fake_load(monkeypatch, quiet)
    with ThreadPoolExecutor(2) as pool:
        reserved = list(pool.map(lab.engine.reserve_next, projects))
    assert sum(bool(r) for r in reserved) == 1
    with lab.store.transaction(read=True) as tx:
        assert slots(tx) == 1
        assert sum(bool(next(iter(cards.board(tx, p).values())).get("quiet_host")) for p in projects) == 1


def test_timeline_quiet_host_waits_and_resumptions_after_lost_reply(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    lab.t = 1000
    card = lab.create()
    lab.engine.dispatch()

    def reply(tokens, **data):
        request = lab.active("Developer")["request"]
        del lab.pending[request]
        complete(
            lab.store,
            request,
            encode(dict(request=request, **data)),
            metrics=dict(tokens=tokens, token_status="complete"),
        )
        lab.engine.reconcile()

    lab.t = 1010
    reply(20, status="blocked", reason="Need a quiet host", quiet_host=QUIET)
    lab.boot()
    samples = [[n] * 8 for n in (50, 0, 50, 0)]
    fake_load(monkeypatch, lambda: samples.pop(0))
    for lab.t in (1070, 1130):
        lab.engine.tick(timers=False)
    lost = lab.active("Developer")
    del lab.pending[lost["request"]]
    lab.t = 1140
    lab.engine.tick(timers=False)
    lab.boot()
    lab.t = 1200
    lab.engine.tick(timers=False)
    lab.t = 1210
    reply(28, status="ready")
    lab.t += 1
    for project_id in ("", lab.project):
        stats = lab.service.read("stats", dict(project=project_id))
        moves = [e for e in stats["timeline"] if e["kind"] == "status"]
        assert [(e["at"] - lab.epoch, e["event"], e["initiator"]) for e in moves] == [
            (1010, "pipeline.transition", "Developer"),
            (1130, "host.resumed", "scheduler"),
            (1140, "host.wait", "scheduler"),
            (1200, "host.resumed", "scheduler"),
            (1210, "pipeline.transition", "Developer"),
        ]
        assert moves[0]["details"]["target"] == moves[2]["details"]["target"] == "Wait for quiet host"
        assert moves[2]["run"] == lost["id"] and moves[2]["card"] == card
        assert stats["lanes"][0]["working"] == 30
        (usage,) = stats["usage"]
        assert usage["runs"] == 3 and usage["tokens"] == 48 and usage["token_status"] == "partial"


def test_lost_quiet_reply_needs_fresh_load_and_preserves_continuation(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    change(lab, lambda c: c["prompt_templates"].update(reply_lost="Saved loss", resend="Resume {{request}}"))
    card = lab.create()
    lab.engine.dispatch()
    reason = "Continue with block five."
    lab.act("Developer", "blocked", quiet_host=QUIET, reason=reason)
    samples = [[0] * 8, [50] * 8, [0] * 8]
    fake_load(monkeypatch, lambda: samples.pop(0))
    lab.t += 60
    lab.engine.dispatch()
    lost = lab.active("Developer")
    del lab.pending[lost["request"]]
    lab.engine.tick(timers=False)
    assert not lab.pending and len(samples) == 1
    assert lab.board()[card]["stop"] == "quiet_host"
    change(lab, lambda c: c["prompt_templates"].update(reply_lost="Revised loss"))
    lab.boot()
    lab.t += 60
    lab.engine.tick(timers=False)
    retry = lab.active("Developer")
    assert retry["purpose"] == "resend" and retry["session"] == lost["session"]
    assert retry["context"]["quiet_host"] == QUIET
    assert retry["context"]["reason"] == reason
    error = retry["context"]["previous_error"]
    assert "Process exited" in error
    prompt = lab.trace[-1]["prompt"]
    assert reason in prompt and "Saved loss" in prompt and "Revised loss" not in prompt
    assert (
        error not in prompt and "Resume " + retry["request"] in prompt and retry["request"] != lost["request"]
    )
    assert not samples


def test_failed_quiet_launch_consumes_sample_and_retry_excludes_second_waiter(tmp_path, monkeypatch):
    lab = Lab(tmp_path, slots=2)
    first, second = lab.create(priority=10), lab.create(title="Second")
    lab.engine.dispatch()
    for request in list(lab.pending):
        lab.reply(request, "blocked", quiet_host=QUIET)
    lab.engine.tick(timers=False)
    lab.t += 60
    samples = [[0] * 8, [0] * 8, [0] * 8]
    fake_load(monkeypatch, lambda: samples.pop(0))
    start = lab.start

    def fail_once(run):
        monkeypatch.setattr(lab, "start", start)
        raise OSError("Launch interrupted")

    monkeypatch.setattr(lab, "start", fail_once)
    lab.engine.dispatch()
    assert not lab.pending and len(samples) == 2
    assert all(row["stop"] == "quiet_host" for row in lab.board().values())
    lab.t += 60
    lab.engine.dispatch()
    retry = lab.active("Developer")
    assert retry["card"] == first and retry["purpose"] == "resend"
    assert retry["context"]["quiet_host"] == QUIET
    assert "Launch interrupted" in retry["context"]["previous_error"]
    assert lab.board()[second]["stop"] == "quiet_host" and len(samples) == 1
    lab.act("Developer")
    assert lab.active("Developer")["card"] == second and not samples


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux CPU counters")
def test_quiet_sample_uses_logical_ids_across_offline_cpu(tmp_path, monkeypatch):
    monkeypatch.setattr("psutil.PROCFS_PATH", str(tmp_path))

    def counters(ticks, offline=4):
        lines = ["cpu  0 0 0 0 0 0 0 0 0 0"]
        for cpu in range(8):
            if cpu == offline:
                continue
            busy = ticks if cpu == 5 else 0
            lines.append(f"cpu{cpu} {busy} 0 0 {ticks - busy} 0 0 0 0 0 0")
        (tmp_path / "stat").write_text("\n".join(lines) + "\n")

    counters(100)

    def interval(seconds):
        assert seconds == 2
        counters(300)

    monkeypatch.setattr("time.sleep", interval)
    sample = QuietSample()
    sample.measure(SimpleNamespace(now=lambda: 60))
    assert sample.check({"max_busy_cpus": 1})[0]
    assert not sample.check(QUIET)[0]
    assert not sample.check(dict(QUIET, per_cpu={"ids": [4], "max_percent": 10}))[0]
    assert sample.check(dict(QUIET, per_cpu={"ids": [6], "max_percent": 10}))[0]

    # Replacing one CPU with another keeps the count but invalidates the interval.
    monkeypatch.setattr("time.sleep", lambda seconds: counters(500, offline=3))
    changed = QuietSample()
    changed.measure(SimpleNamespace(now=lambda: 120))
    assert not changed.check({"max_busy_cpus": 1})[0]
    assert not changed.check(QUIET)[0]


def test_quiet_sample_without_cpu_ids_only_allows_host_wide_work(monkeypatch):
    monkeypatch.setattr("galere.scheduler.logical_cpu_load", lambda: None)
    monkeypatch.setattr("psutil.cpu_percent", lambda **kw: [5] * 8)
    sample = QuietSample()
    sample.measure(SimpleNamespace(now=lambda: 60))
    assert sample.check({"max_busy_cpus": 1})[0]
    assert not sample.check(QUIET)[0]


@pytest.mark.parametrize("hold, resume", [("take", "release"), ("park", "unpark")])
def test_interrupted_quiet_run_rechecks_after_operator_release(tmp_path, monkeypatch, hold, resume):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.dispatch()
    lab.act("Developer", "blocked", quiet_host=QUIET)
    samples = [[0] * 8, [50] * 8, [0] * 8]
    fake_load(monkeypatch, lambda: samples.pop(0))
    lab.t += 60
    lab.engine.dispatch()
    lab.operator("card." + hold, card=card)
    if hold == "take":
        lab.reply(lab.active("Developer")["request"])
    lab.engine.tick(timers=False)
    workspace.clean(lab.store)
    lab.operator("card." + resume, card=card)
    lab.engine.dispatch()
    assert not lab.pending and len(samples) == 1
    lab.engine.dispatch()
    assert lab.active("Developer")["context"]["quiet_host"] == QUIET
    assert not samples


def test_repository_scope_guidance_for_planning_and_manager_turns(tmp_path, monkeypatch):
    lab = Lab(
        tmp_path,
        schedules={
            "plan": {"agent": "Architect", "assignment": "plan", "cron": "0 8 * * *"},
            "intake": {"agent": "GitHubManager", "cron": "*/10 * * * *"},
        },
    )
    with lab.store.transaction() as tx:
        plan = lab.engine._reserve(tx, lab.project, "Architect", job="plan")
        manager = lab.engine._reserve(tx, lab.project, "GitHubManager", job="intake")
    monkeypatch.setattr(host, "installation", lambda: (lab.store, lab.profile))
    for message in (
        prompts.worker(plan, "", plan["context"]["project"]["resources"]),
        prompts.staff(manager, github_commands={"demo/project": "gh"}),
        staff.context()["context"],
    ):
        assert "project resources" in message and "destination branch" in message
        assert "gh api installation/repositories" in message and "unverified" in message
        assert "Find installation" in message and "Verify access" in message
        assert "intake label" in message and "umbrella label" in message
        assert "grant change only for a verified permission or repository access gap" in message


def test_schedule_and_staff_take_reservation_text(tmp_path, monkeypatch):
    lab = Lab(
        tmp_path,
        schedules={
            "job": {"agent": "Developer", "cron": "0 9 * * *"},
            "intake": {"agent": "GitHubManager", "cron": "*/10 * * * *"},
        },
        prompt_templates={"quiet_host": "Local CPU limits · {{example}}"},
    )
    change(
        lab, lambda cfg: cfg["base_prompts"].update(GitHubManager="Reserved manager", forum="Reserved forum")
    )
    with lab.store.transaction() as tx:
        schedule = lab.engine._reserve(tx, lab.project, "Developer", job="job")
        manager = lab.engine._reserve(tx, lab.project, "GitHubManager", job="intake")
        tech = lab.engine._reserve(tx, "", "Technician")

    def update(cfg):
        cfg["prompt_templates"]["quiet_host"] = "Revised CPU limits · {{example}}"
        cfg["base_prompts"].update(
            common="Future common", GitHubManager="Future manager", forum="Future forum"
        )

    change(lab, update)
    (lab.store.root / prompt_templates.STAFF_FILE).write_text("forum: New installation policy\n")
    lab.boot()
    with lab.store.transaction(read=True) as tx:
        schedule, manager, tech = [tx.run(r["id"]) for r in (schedule, manager, tech)]
    for run in (schedule, manager):
        assert run["context"]["prompt_templates"] == {"quiet_host": "Local CPU limits · {{example}}"}
    assert "Future common" not in prompts.worker(schedule, "", [])
    monkeypatch.setattr(host, "installation", lambda: (lab.store, lab.profile))
    message = prompts.staff(manager, github_commands={"demo/project": "gh"})
    assert "Reserved manager" in message and "Reserved forum" in message and "Future" not in message
    assert staff.context(user_message=message) is None
    monkeypatch.setenv("GALERE_STAFF_RUN", manager["id"])
    assert staff.context() is None
    monkeypatch.setenv("GALERE_STAFF_RUN", tech["id"])
    assert "Future manager" in staff.context(user_message=prompts.staff(tech))["context"]
    monkeypatch.delenv("GALERE_STAFF_RUN")
    chat = staff.context(user_message="What does Future manager mean?")["context"]
    assert "Future manager" in chat and "Future forum" in chat and "Reserved" not in chat
    assert "prompt_templates" not in tech["context"]
    assert "New installation policy" not in prompts.staff(tech)
    assert prompt_templates.installation(lab.store.root)["forum"] == "New installation policy"


@pytest.mark.parametrize("role", ["Technician", "RepairService"])
def test_legacy_installation_reservations_keep_historical_forum_text(tmp_path, role):
    lab = Lab(tmp_path)
    with lab.store.transaction() as tx:
        old = lab.engine._reserve(tx, "", role)
        # 0.9 stored the profile additions but no bundled role or Forum text.
        tx.execute(
            "UPDATE runs SET context=json_remove(context,'$.base_prompts','$.installation_templates') WHERE id=?",
            old["id"],
        )
    (lab.store.root / prompt_templates.STAFF_FILE).write_text("forum: Next installation forum\n")
    lab.boot()
    with lab.store.transaction() as tx:
        legacy = tx.run(old["id"])
        current = lab.engine._reserve(tx, "", role)
    assert legacy["context"].keys() == {"links", "roles"}
    original = prompts.staff(legacy)
    assert (
        "Check health, recent runs" if role == "Technician" else "Diagnose installation faults"
    ) in original
    assert "Next installation forum" not in original
    assert "Check authors. Only the Operator" in original
    assert "Next installation forum" in prompts.staff(current)


def test_scheduled_github_query_uses_literal_reserved_values(tmp_path):
    lab = Lab(tmp_path, label="one/two")

    def customize(cfg, version):
        cfg["prompt_templates"].update(
            github_query=version + " query {{label}}", github_commands=version + " commands {{commands}}"
        )

    change(lab, lambda cfg: customize(cfg, "Saved"))
    with lab.store.transaction() as tx:
        run = lab.engine._reserve(tx, lab.project, "GitHubManager", job="intake", prompt="Scan once")
    change(lab, lambda cfg: customize(cfg, "New"))
    text = prompts.staff(run, github_commands={"demo/project": "gh {{commands}}"})
    assert "Saved query one%2Ftwo" in text and "Saved commands demo/project  gh {{commands}}" in text
    assert text.count("Scan once") == 1 and "New query" not in text and "Saved topic" not in text


@pytest.mark.parametrize("assignment", ["routine", "plan"])
def test_worker_reservation_pins_blank_goal_and_scheduled_contract(tmp_path, assignment):
    cfg = Project.parse(
        project(schedules={"job": {"agent": "Architect", "assignment": assignment, "cron": "0 9 * * *"}})
    )
    cfg["workers"]["Architect"]["prompt"] = ""
    cfg["prompt_templates"].update(
        role_architect="Reserved goal",
        scheduled_ready="Reserved success",
        scheduled_blocked="Reserved obstacle",
        scheduled_links="Reserved summary",
        planning_context="Reserved plans {{planning}}",
        plan_header="Reserved header {{marker}}",
    )
    lab = Lab(tmp_path, **cfg)
    with lab.store.transaction() as tx:
        run = lab.engine._reserve(tx, lab.project, "Architect", job="job")

    def update(cfg):
        for key, text in cfg["prompt_templates"].items():
            cfg["prompt_templates"][key] = text.replace("Reserved", "Future")

    change(lab, update)
    lab.boot()
    with lab.store.transaction(read=True) as tx:
        run = tx.run(run["id"])
    text = prompts.worker(run, "", [])
    assert "Reserved goal" in text and "Reserved summary" in text and "Future" not in text
    assert '"ready":{"description":"Reserved success"}' in text
    assert '"blocked":{"description":"Reserved obstacle","require":["reason"]}' in text
    assert ("Reserved plans " in text) == (assignment == "plan")
    assert ("Reserved header Galère plan / build" in text) == (assignment == "plan")
