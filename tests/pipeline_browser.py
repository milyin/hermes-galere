"""Edit every default, test drafts, follow custom replies and inspect corrected attempts."""

import json

from playwright.sync_api import expect

from galere.manager import Manager
from galere.prompts import signature
from galere.scheduler import complete

from .fake import ISSUE, PR, Forge, item, reply_evidence
from .layout import tab_through
from .queues_browser import scenarios as merge_queues
from .usability import run_browser_tasks


def library(w):
    w.root.get_by_role("tab", name="Operations", exact=True).click()


def pipelines(w):
    w.root.get_by_role("tab", name="Pipelines", exact=True).click()


def scenarios(w):
    home = w.home
    home.tools["copilot"] = True
    home.engine.github = home.service.github = forge = Forge(lambda *args, **kw: None)
    project = home.create(name="Test routes")
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    w.click("Refresh")
    w.has("Test routes")
    w.nav("Team")
    for previous, name in (
        ("Developer", "Builder"),
        ("Reviewer", "Auditor"),
        ("Architect", "Planner"),
    ):
        w.click("Edit " + previous)
        if previous == "Developer":
            w.field("Role prompt").fill("Make the library reliable under sustained load.")
        w.field("Name").fill(name)
        w.click("Apply to draft")
        expect(w.root.get_by_role("dialog")).to_have_count(0)
        expect(w.button("Edit " + name)).to_be_enabled()
    w.field("Template").select_option("role_custom")
    w.field("Conditional prompt").fill("Keep the test reproducible.")
    w.click("Add Worker")
    expect(w.field("Role prompt")).to_have_value("Keep the test reproducible.")
    w.field("Name").fill("Tester")
    w.field("Harness").select_option("copilot")
    w.field("Role prompt").fill("Run benchmarks and publish evidence.")
    w.click("Apply to draft")
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    expect(w.button("Edit Tester")).to_be_enabled()
    w.nav("Schedules")
    w.has("plan · Planner")
    w.click("Edit schedule plan")
    w.field("Review the plan sooner when new evidence leaves the queue idle").uncheck()
    w.audit("planner-triggers")
    w.click("Apply to draft")
    w.contains("New evidence on · Idle queue off")
    w.click("Save changes")
    expect(w.button("Save changes")).to_have_count(0)
    w.nav("Pipelines")
    # One page draft spans the library, diagrams and routing. Simulate an
    # operator changing their mind before publishing anything.
    w.audit("inline-diagram")
    tabs = w.root.get_by_role("tablist", name="Workflow").get_by_role("tab")
    expect(tabs).to_have_text(
        ["Team", "Operations", "Pipelines", "Schedules", "Instructions", "workflow.yaml"]
    )
    expect(w.root.get_by_role("button", name="Edit pipeline develop")).to_have_count(0)
    w.click("Open pipeline report from develop")
    w.contains("From develop / develop · report")
    w.nav("Cards")
    w.nav("Pipelines")
    w.contains("From develop / develop · report")
    expect(w.root.locator("[data-node]")).to_have_count(4)
    w.click("Inputs & outcomes for decision")
    w.has("Built-in · read only")
    w.has("approve")
    w.has("revise")
    w.has("stale")
    expect(w.field("Operation prompt")).to_have_count(0)
    w.audit("fixed-decision")
    index = w.root.get_by_role("group", name="All operations")
    expect(index.get_by_role("button")).to_have_count(12)
    expect(w.button("Operation Check proposal")).to_have_count(0)
    expect(w.button("Operation Check delivery links")).to_have_count(0)
    w.click("Operation Wait for subtasks")
    w.contains("An empty list passes immediately")
    w.click("Operation Close the source and card")
    w.contains("operator’s agreement still applies")
    w.click("Operation propose Planner")
    w.has("links.proposal")
    expect(w.root.locator('[data-choice="ready"] select')).to_have_value("proposal")
    w.click("Preview prompt")
    expect(w.root.locator(".gl-preview pre")).to_contain_text("Required fields · links.proposal")
    w.root.locator('[data-choice="ready"] select').select_option("")
    expect(w.root.locator(".gl-preview pre")).not_to_contain_text("Required fields · links.proposal")
    w.click("Undo")
    expect(w.root.locator(".gl-preview pre")).to_contain_text("Required fields · links.proposal")
    w.click("Hide preview")
    assert "Do not change plans or create tasks yet" in w.field("Operation prompt").input_value()
    w.field("Operation prompt").fill("Start a proposal.")
    w.click("Save changes")
    w.contains("Include {{choices}} exactly once")
    expect(w.field("Operation prompt")).to_be_focused()
    w.click("Insert choices")
    expect(w.field("Operation prompt")).to_have_value("Start a proposal.\n\n{{choices}}")
    w.click("Undo")
    w.click("Undo")
    assert "Do not change plans or create tasks yet" in w.field("Operation prompt").input_value()
    w.click("Discard")
    assert "Do not change plans or create tasks yet" in w.field("Operation prompt").input_value()
    w.field("Operation prompt").fill("First change. {{choices}}")
    w.click("Preview prompt")
    w.field("Operation prompt").fill("Second change. {{choices}}")
    w.click("Undo")
    expect(w.field("Operation prompt")).to_have_value("First change. {{choices}}")
    w.click("Discard")
    w.click("Discard changes")
    assert "Do not change plans or create tasks yet" in w.field("Operation prompt").input_value()
    pipelines(w)
    w.click("develop")
    w.click("Open operation for review")
    w.field("Worker").select_option("Builder")
    w.click("Save changes")
    w.contains("Choose a different Worker for independent review")
    w.nav("Cards")
    w.click("Cancel")
    w.click("Discard")
    w.click("Discard changes")
    pipelines(w)
    w.click("Defaults & limits")
    expect(w.field("Umbrella pipeline")).to_be_in_viewport()
    w.field("Maximum visits to the same Worker step").fill("0")
    w.click("Save changes")
    w.contains("Enter a whole number from 1 to 100.")
    w.field("Maximum visits to the same Worker step").fill("4")
    w.audit("loop-limit")
    writes = len(home.actions)
    for previous, name in (("report", "analysis"), ("umbrella", "objective"), ("develop", "ship")):
        w.click(previous)
        w.click("Rename pipeline " + previous)
        w.field("Pipeline name").fill(name)
        expect(w.root.get_by_role("dialog")).to_have_count(0)
        w.click("Done")
    w.click("Refresh")
    expect(w.field("Destination for report on develop").locator("option:checked")).to_have_text(
        "Pipeline analysis"
    )
    w.click("Defaults & limits")
    expect(w.field("Umbrella pipeline").locator("option:checked")).to_have_text("objective")
    expect(w.field("Default pipeline").locator("option:checked")).to_have_text("ship")
    library(w)
    w.field("Find an operation").fill("uilder")
    expect(w.button("Operation develop Builder")).to_be_visible()
    w.field("Find an operation").fill("")
    w.click("Operation develop Builder")
    w.contains("ship / develop")
    expect(w.button("Delete operation develop")).to_be_disabled()
    expect(w.button("Add choice")).to_be_enabled()
    expect(w.field("Choice name")).to_be_editable()
    expect(w.field("Required fields")).to_be_editable()
    expect(w.button("Remove choice ready")).to_be_enabled()
    w.contains("Renaming keeps each destination.")
    w.button("Add choice").scroll_into_view_if_needed()
    w.audit("linked-choices")
    expect(w.field("Prompt for ready")).to_be_editable()
    assert "{{choices}}" in w.field("Operation prompt").input_value()
    w.click("Preview prompt")
    expect(w.root.locator(".gl-preview pre")).to_contain_text("Required fields · links.delivery")
    expect(w.root.locator(".gl-preview pre")).to_contain_text(
        "Make the library reliable under sustained load."
    )
    expect(w.field("Preview for")).to_have_count(0)
    expect(w.root.locator('[data-choice="ready"] select')).to_have_value("delivery")
    w.root.locator('[data-choice="ready"] select').select_option("report")
    expect(w.button("Route ready in ship / develop")).to_be_visible()
    w.click("Undo")
    expect(w.button("Route ready in ship / develop")).to_have_count(0)
    expect(w.root.locator('[data-choice="ready"] select')).to_have_value("delivery")
    w.audit("shared-preview")
    w.click("Clone operation develop")
    expect(w.field("Choice name")).to_be_editable()
    expect(w.field("Required fields")).to_be_editable()
    expect(w.button("Add choice")).to_be_enabled()
    expect(w.field("Operation name")).to_be_focused()
    w.field("Operation name").fill("conditional")
    w.field("Operation prompt").fill("Design the smallest fix. {{choices}}")
    w.field("Prompt for ready").fill("Proceed to independent review.")
    w.click("Add choice")
    w.field("Choice name").fill("needs_benchmark")
    w.field("Prompt for needs_benchmark").fill("Test throughput before review.")
    w.field("GitHub publication").select_option("delivery")
    w.field("Required fields").fill("reason")
    w.click("Undo")
    expect(w.field("Required fields")).to_have_value("")
    w.click("Redo")
    expect(w.field("Required fields")).to_have_value("reason")
    w.click("Preview prompt")
    expect(w.root.locator(".gl-preview pre")).to_contain_text(
        "needs_benchmark — Test throughput before review."
    )
    w.field("Prompt for needs_benchmark").fill("Verify throughput for hot paths.")
    expect(w.root.locator(".gl-preview pre")).to_contain_text(
        "needs_benchmark — Verify throughput for hot paths."
    )
    w.audit("create-choice")
    w.tab("Team")
    for key, text in (
        ("new_operation", r"Start with \{{choices}}. {{choices}}"),
        ("new_ready", r"Show \{{choices}} literally."),
        ("new_blocked", "Identify missing inputs."),
    ):
        w.field("Template").select_option(key)
        w.field("Conditional prompt").fill(text)
    library(w)
    w.click("New operation")
    expect(w.field("Operation prompt")).to_have_value(r"Start with \{{choices}}. {{choices}}")
    expect(w.field("Prompt for ready")).to_have_value("Show {{choices}} literally.")
    expect(w.field("Prompt for blocked")).to_have_value("Identify missing inputs.")
    w.click("Preview prompt")
    expect(w.root.locator(".gl-preview pre")).to_contain_text("Start with {{choices}}. Choose one result")
    expect(w.root.locator(".gl-preview pre")).to_contain_text("ready — Show {{choices}} literally.")
    w.click("Hide preview")
    w.field("Operation name").fill("measure")
    w.field("Worker").select_option("Tester")
    w.field("Operation prompt").fill("Measure the proposed revision.\n{{choices}}")
    w.field("Prompt for ready").fill("Relate each sample to a revision.")
    w.click("Add choice")
    w.field("Choice name").fill("ready")
    w.click("Save changes")
    w.contains("Choose a unique choice name.")
    pipelines(w)
    w.click("ship")
    w.click("Insert step after develop · ready")
    expect(w.field("Choose operation").locator("option[value='operation.check_delivery']")).to_have_count(0)
    w.page.keyboard.press("Escape")
    expect(w.button("Insert step after develop · ready")).to_be_focused()
    w.click("Insert step after develop · ready")
    w.field("Choose operation").select_option(label="measure · Tester")
    expect(w.button("Insert step")).to_be_disabled()
    w.audit("invalid-definition")
    w.click("Fix in Operations")
    expect(w.field("Choice name")).to_be_focused()
    w.field("Choice name").fill("unneeded")
    w.click("Remove choice unneeded")
    pipelines(w)
    w.click("ship")
    expect(w.field("Destination for needs_benchmark on develop")).to_have_count(0)
    w.click("Builder develop step")
    w.field("Choose operation").select_option(label="conditional · Builder")
    w.click("Replace step")
    w.click("objective")
    w.click("Save changes")
    w.contains("Choose exactly one destination")
    expect(w.field("Destination for needs_benchmark on develop")).to_be_focused()
    expect(w.root.locator('[data-node="develop"] [role=alert]')).to_be_in_viewport()
    w.audit("missing-route")
    w.field("Destination for needs_benchmark on develop").select_option(label="review")
    w.click("Insert step after develop · needs_benchmark")
    w.field("Choose operation").select_option(label="measure · Tester")
    w.field("Continue to review on").select_option(label="ready")
    w.click("Insert step")
    expect(w.field("Position name")).to_be_focused()
    expect(w.field("Destination for ready on measure")).to_have_value("to.review")
    w.audit("insert-step")
    w.click("Auditor review step")
    w.field("Position name").fill("audit")
    w.field("Destination for decline on audit").select_option(label="measure")
    w.click("Tester measure step")
    w.click("Remove step")
    w.contains("develop · needs_benchmark")
    w.contains("audit · decline")
    w.field("Send incoming routes to").select_option(label="audit")
    w.click("Remove from pipeline")
    expect(w.field("Destination for needs_benchmark on develop").locator("option:checked")).to_have_text(
        "audit"
    )
    expect(w.field("Destination for decline on audit").locator("option:checked")).to_have_text(
        "audit (repeat)"
    )
    w.click("Undo")
    expect(w.button("Tester measure step")).to_have_count(1)
    w.click("Redo")
    expect(w.button("Tester measure step")).to_have_count(0)
    w.click("Undo")
    w.click("Keep step")
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    w.click("Result needs_benchmark on develop")
    w.contains("Verify throughput for hot paths.")
    w.click("Open choice in Operations")
    expect(w.field("Prompt for needs_benchmark")).to_be_focused()
    expect(w.button("Delete operation conditional")).to_be_disabled()
    expect(w.button("Remove choice needs_benchmark")).to_be_enabled()
    w.click("Open ship / develop")
    assert len(home.actions) == writes
    writes = len(home.actions)
    w.click("Test reply for develop")
    w.field("Sample choice").select_option("needs_benchmark")
    reply = w.field("Sample JSON reply")
    good = reply.input_value()
    invalid = json.loads(good)
    del invalid["reason"]
    reply.fill(json.dumps(invalid))
    w.click("Check reply")
    w.contains("/reason")
    w.audit("invalid-preview")
    reply.fill(good)
    w.click("Check reply")
    w.contains("Valid reply")
    w.contains("→ measure")
    w.audit("preview")
    assert len(home.actions) == writes and not home.pending
    w.page.set_viewport_size(dict(width=340, height=660))
    w.audit("preview-phone")
    tab_through(w)
    w.page.set_viewport_size(dict(width=1280, height=860))
    w.field("Destination for needs_benchmark on develop").select_option(label="audit")
    w.click("Test reply for develop")
    w.field("Sample choice").select_option("needs_benchmark")
    w.click("Check reply")
    w.contains("→ audit")
    w.click("Undo")
    expect(w.field("Sample choice")).to_have_count(0)
    w.click("Test reply for develop")
    w.field("Sample choice").select_option("needs_benchmark")
    w.click("Check reply")
    w.contains("→ measure")
    w.click("Save changes")
    expect(w.button("Save changes")).to_have_count(0)
    expect(w.button("Tester measure step")).to_be_visible()
    w.audit("edited-pipelines")
    cfg = home.overview()["project"]["config"]
    stages = cfg["pipelines"]["ship"]["states"]
    assert stages["develop"]["on"]["needs_benchmark"] == {"to": "measure"}
    assert stages["develop"]["step"] == "conditional"
    assert stages["develop"]["on"]["report"] == {"pipeline": "analysis"}
    assert cfg["loop_limit"] == 4
    branch = cfg["steps"]["conditional"]["choices"]["needs_benchmark"]
    assert branch["publish"] == "delivery" and branch["require"] == ["reason"]
    assert cfg["steps"]["measure"]["worker"] == "Tester"
    assert stages["audit"]["on"]["decline"] == {"to": "measure"}
    assert stages["measure"]["on"]["ready"] == {"to": "audit"}
    assert cfg["schedules"]["plan"]["agent"] == "Planner"
    assert not cfg["schedules"]["plan"]["on_idle"]

    manager = Manager(home.store, project, forge)
    forge.open()
    card = manager.intake({"issue": ISSUE})
    w.click("Refresh")
    w.nav("Cards")
    w.click("Open card Example")
    w.contains("Waiting to start")
    w.contains("ship · Preview")
    w.audit("waiting-preview")
    assert home.overview()["cards"][0]["snapshot"] is None
    w.close()
    home.engine.dispatch()
    run = home.pending.pop(0)
    assert run["worker"] == "Builder"
    raw = json.dumps(
        {"request": run["request"], "status": "needs_benchmark", "links": {"task": ISSUE, "delivery": PR}}
    )
    message, metrics = reply_evidence(home.store, run, forge, raw)
    assert "/reason" in message
    complete(home.store, run["request"], raw, error=message, metrics=metrics)
    home.engine.tick(timers=False)
    assert home.pending[0]["session"] == run["session"]
    assert "Verify throughput for hot paths." in run["context"]["contract"]["needs_benchmark"]["description"]
    forge.publish(home.pending[0])
    home.finish("needs_benchmark", links=dict(task=ISSUE, delivery=PR), reason="New hot path")
    home.engine.dispatch()
    assert home.pending[0]["worker"] == "Tester"
    assert home.pending[0]["config"]["harness"] == "copilot"
    home.finish()
    home.engine.dispatch()
    assert home.pending[0]["worker"] == "Auditor"
    home.finish("decline", reason="Repeat with a larger input")
    home.engine.dispatch()
    assert home.pending[0]["worker"] == "Tester"
    w.click("Refresh")
    w.nav("Cards")
    w.click("Open card Example")
    w.contains("ship / measure")
    w.root.get_by_text("ship · Current route").click()
    expect(w.root.locator(".gl-map .current")).to_contain_text("Tester")
    w.contains("needs_benchmark → ship / measure")
    w.root.locator(".gl-map .current summary").click()
    w.contains("Run benchmarks and publish evidence.")
    w.root.get_by_text("Review captured instructions", exact=True).click()
    expect(w.root.get_by_label("User instructions", exact=True)).to_contain_text(
        "Run benchmarks and publish evidence."
    )
    w.root.get_by_text("Review captured instructions", exact=True).click()
    w.audit("captured-pipeline")
    w.click("Open project pipeline · ship")
    expect(w.button("Rename pipeline ship")).to_be_visible()
    w.click("Copy pipeline ship")
    w.field("Pipeline name").fill("future")
    w.click("Defaults & limits")
    w.field("Default pipeline").select_option(label="future")
    w.click("ship")
    expect(w.button("Delete pipeline ship")).to_be_enabled()
    w.contains("1 open card assigned")
    w.click("Discard")
    w.click("Discard changes")
    w.nav("Stats")
    w.tab("Replies")
    w.contains("Invalid replies")
    table = w.root.get_by_role("table", name="Reply validation")
    expect(table).to_contain_text("TEST-1")
    expect(table).not_to_contain_text(card[:7])
    expect(table).to_contain_text("needs_benchmark")
    expect(table).to_contain_text("/reason")
    expect(table).to_contain_text("Builder")
    w.audit("reply-errors")
    w.page.set_viewport_size(dict(width=360, height=740))
    w.audit("reply-errors-phone")
    w.click("View log")
    w.contains("/reason")
    assert home.overview()["cards"][0]["id"] == card
    w.audit("correction-log")
    w.close()
    w.page.set_viewport_size(dict(width=1280, height=860))
    w.nav("Team")
    w.click("Edit Tester")
    expect(w.field("Role")).to_be_enabled()
    w.field("Name").fill("Benchmarker")
    w.contains("1 open card uses Tester")
    w.contains("keep their original role, CLI, model and prompts")
    w.audit("rename-pinned-worker")
    w.click("Apply to draft")
    w.click("Save changes")
    expect(w.button("Save changes")).to_have_count(0)
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    w.has("Benchmarker")
    updated = home.overview()["project"]["config"]
    assert "Benchmarker" in updated["workers"] and "Tester" not in updated["workers"]
    assert updated["steps"]["measure"]["worker"] == "Benchmarker"
    assert updated["workers"]["Benchmarker"]["harness"] == "copilot"
    w.nav("Pipelines")
    w.click("Rename pipeline ship")
    w.field("Pipeline name").fill("build")
    w.click("Save changes")
    expect(w.button("Save changes")).to_have_count(0)
    w.button("Rename pipeline build").wait_for()
    row = home.overview()["cards"][0]
    assert row["pipeline"] == "build" and row["active_pipeline"] == "ship"
    assert row["snapshot"]["steps"]["measure"]["worker"] == "Tester"
    home.finish()
    home.engine.dispatch()
    assert home.pending[0]["worker"] == "Auditor"
    home.finish("decline", reason="Repeat the benchmark.")
    home.engine.dispatch()
    assert home.pending[0]["worker"] == "Tester"
    home.finish("blocked", reason="Waiting for a spare benchmark machine.")
    w.click("Refresh")
    w.nav("Cards")
    w.click("Open card Example")
    w.contains("Retry step to resume with Tester")
    w.click("Retry step")
    w.contains("Assigned to Tester")
    w.close()
    home.engine.dispatch()
    assert home.pending[0]["worker"] == "Tester"
    home.finish()
    home.engine.dispatch()
    forge.report(home.pending[0])
    home.finish("accept")
    exercise_discussion_and_goal(w, manager, forge)
    inline_branches(w)
    repeat_review(w)


def repeat_review(w):
    """A real saved limit stops two Workers before an extra turn is reserved."""
    home = w.home
    pipelines(w)
    w.click("Defaults & limits")
    w.field("Maximum visits to the same Worker step").fill("2")
    w.click("Save changes")
    expect(w.button("Save changes")).to_have_count(0)
    project = home.overview()["project"]
    card = home.service.operator(
        "card.create", dict(project=project["id"], title="Repeated review", links={"task": "local:42"})
    )
    home.engine.dispatch()
    home.finish("ready")
    for _ in range(2):
        home.engine.dispatch()
        assert home.pending[0]["worker"] == "Auditor"
        home.finish("decline", reason="Repeat with a larger input.")
        home.engine.dispatch()
        assert home.pending[0]["worker"] == "Benchmarker"
        home.finish()
    home.engine.dispatch()
    assert not home.pending
    w.click("Refresh")
    w.nav("Cards")
    w.click("Open card Repeated review")
    w.contains("Loop paused after 2 visits to build/audit")
    w.contains("build/measure (ready)")
    w.contains("Retry step to reset the count")
    w.audit("loop-paused")
    w.click("Retry step")
    w.contains("Assigned to Auditor")
    w.close()
    home.engine.dispatch()
    assert home.pending[0]["card"] == card and home.pending[0]["worker"] == "Auditor"


def inline_branches(w):
    """Build and remove a private branch without ever leaving the diagram."""
    home = w.home
    w.nav("Pipelines")
    # Copy while the original name is temporarily invalid. Correct both names
    # and reference the copy. A draft key must never be split on punctuation.
    w.click("Rename pipeline build")
    w.field("Pipeline name").fill("build.v2")
    w.click("Copy pipeline build.v2")
    w.field("Pipeline name").fill("trial")
    w.click("Done")
    w.click("build.v2")
    w.click("Rename pipeline build.v2")
    w.field("Pipeline name").fill("build")
    w.click("Done")
    w.field("Destination for ready on develop").select_option(label="Pipeline trial")
    w.click("Open pipeline trial from develop")
    w.contains("From build / develop · ready")
    w.click("Discard")
    w.click("Discard changes")
    w.click("Copy pipeline build")
    w.field("Pipeline name").fill("build")
    w.click("Save changes")
    w.contains("Choose a unique pipeline name")
    expect(w.field("Pipeline name")).to_be_focused()
    w.field("Pipeline name").fill("experimental")
    w.click("Insert first step before develop")
    w.field("Choose operation").select_option(label="measure · Benchmarker")
    w.click("Insert step")
    w.field("Position name").fill("develop")
    w.click("Save changes")
    w.contains("Choose a unique position name")
    expect(w.field("Position name")).to_be_focused()
    w.field("Position name").fill("triage")
    expect(w.field("Entry step").locator("option:checked")).to_have_text("triage")
    expect(w.field("Destination for ready on triage")).to_have_value("to.develop")
    w.click("Remove step")
    expect(w.field("Send incoming routes to")).to_have_value("develop")
    w.audit("replace-entry")
    w.click("Remove from pipeline")
    expect(w.field("Entry step")).to_have_value("develop")

    # A copy references the same definitions. Changing a prompt is shared.
    w.click("Open operation for develop")
    w.contains("build / develop")
    w.contains("experimental / develop")
    # Editing one shared operation preserves both destinations. A new
    # choice must have a destination at every use before it can be saved.
    w.root.locator('[data-choice="ready"] input').first.fill("published")
    w.click("Add choice")
    w.field("Choice name").fill("followup")
    w.field("Prompt for followup").fill("Explain a related task.")
    w.field("Required fields").fill("reason")
    w.click("Route followup in build / develop")
    expect(w.field("Destination for followup on develop")).to_be_focused()
    expect(w.field("Destination for published on develop")).not_to_have_value("")
    w.field("Destination for followup on develop").select_option("wait.resolution")
    w.click("Save changes")
    w.contains("Choose exactly one destination for followup")
    expect(w.field("Destination for followup on develop")).to_have_attribute("aria-invalid", "true")
    w.field("Destination for followup on develop").select_option(label="audit")
    w.click("Open operation for develop")
    w.click("Remove choice followup")
    w.root.locator('[data-choice="ready"] input').first.fill("ready")
    w.field("Prompt for ready").fill("Publish a reproducible test case.")
    w.click("Open experimental / develop")
    w.click("Result ready on develop")
    w.contains("Publish a reproducible test case.")
    w.click("Open choice in Operations")
    expect(w.field("Prompt for ready")).to_be_focused()
    w.click("Clone operation conditional")
    w.field("Operation name").fill("extended")
    w.click("Add choice")
    w.field("Choice name").fill("needs_data")
    w.field("Prompt for needs_data").fill("Collect more evidence before review.")
    w.field("Required fields").fill("reason,links.sample")
    w.page.set_viewport_size(dict(width=360, height=740))
    w.audit("new-choice-phone")
    w.click("Preview prompt")
    expect(w.root.locator(".gl-preview pre")).to_contain_text("Collect more evidence")
    w.audit("step-preview-phone")
    tab_through(w)
    pipelines(w)
    w.click("experimental")
    w.click("Builder develop step")
    w.field("Choose operation").select_option(label="extended · Builder")
    w.click("Replace step")
    w.field("Destination for needs_data on develop").select_option(label="audit")
    w.click("Insert step after develop · needs_data")
    w.field("Choose operation").select_option(label="measure · Benchmarker")
    w.click("Insert step")
    w.field("Position name").fill("measure_more")
    w.audit("insert-inline-phone")
    w.click("Test reply for develop")
    w.field("Sample choice").select_option("needs_data")
    body = json.loads(w.field("Sample JSON reply").input_value())
    assert body["reason"] and body["links"]["sample"]
    w.click("Check reply")
    w.contains("→ measure_more")
    w.audit("reply-inline-phone")
    w.page.set_viewport_size(dict(width=1280, height=860))
    w.click("Save changes")
    expect(w.button("Save changes")).to_have_count(0)
    now = home.overview()["project"]["config"]
    assert now["steps"]["extended"]["choices"]["needs_data"]["require"] == ["reason", "links.sample"]
    assert now["pipelines"]["experimental"]["states"]["develop"]["step"] == "extended"
    assert now["pipelines"]["build"]["states"]["develop"]["step"] == "conditional"
    assert "needs_data" not in now["steps"]["conditional"]["choices"]
    w.click("Delete pipeline experimental")
    w.click("Remove pipeline")
    library(w)
    w.click("Operation extended Builder")
    expect(w.button("Delete operation extended")).to_be_enabled()
    w.contains("Unused. Select this operation")
    w.click("Delete operation extended")
    w.click("Save changes")
    expect(w.button("Save changes")).to_have_count(0)
    assert "extended" not in home.overview()["project"]["config"]["steps"]
    # Discard after Undo clears history without a redundant confirmation.
    pipelines(w)
    w.click("build")
    w.click("Insert first step before develop")
    w.field("Choose operation").select_option(label="measure · Benchmarker")
    w.click("Insert step")
    w.click("Undo")
    w.click("Discard")
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    expect(w.button("Redo")).to_have_count(0)

    # A newer Worker model or prompt is compatible with this change to a step.
    w.click("Open operation for develop")
    local = "Local instructions. {{choices}}"
    w.field("Operation prompt").fill(local)
    server = home.overview()["project"]
    cfg = server["config"]
    cfg["workers"]["Builder"]["prompt"] = "Updated elsewhere."
    cfg["schedules"]["plan"]["on_idle"] = True
    home.service.projects.save(server["id"], cfg, server["revision"])
    w.click("Refresh")
    expect(w.field("Operation prompt")).to_have_value(local)
    expect(w.button("Save changes")).to_be_enabled()
    w.audit("draft-across-refresh")
    w.click("Save changes")
    expect(w.button("Save changes")).to_have_count(0)
    cfg = home.overview()["project"]["config"]
    assert cfg["steps"]["conditional"]["prompt"] == local
    assert cfg["workers"]["Builder"]["prompt"] == "Updated elsewhere."
    assert cfg["schedules"]["plan"]["on_idle"]

    # A competing edit to a shared step must never be overwritten.
    w.field("Operation prompt").fill("Local work in progress. {{choices}}")
    server = home.overview()["project"]
    cfg = server["config"]
    cfg["steps"]["conditional"]["prompt"] = "Other operator’s revision. {{choices}}"
    home.service.projects.save(server["id"], cfg, server["revision"])
    w.click("Refresh")
    w.contains("Project settings changed while you were editing")
    expect(w.field("Operation prompt")).to_have_value("Local work in progress. {{choices}}")
    expect(w.button("Save changes")).to_be_disabled()
    w.audit("diagram-stale")
    w.click("Reload")
    w.click("Discard changes")
    expect(w.root.get_by_role("tab", name="Operations")).to_have_attribute("aria-selected", "true")
    expect(w.field("Operation prompt")).to_have_value("Other operator’s revision. {{choices}}")


def exercise_discussion_and_goal(w, manager, forge):
    home = w.home
    source, goal = ISSUE + "1", ISSUE + "2"
    for url, title in [(source, "Check the change"), (goal, "Agree on compatibility")]:
        forge.open(url)
        forge.issues[url]["title"] = title
    manager.intake({"issue": source})
    home.engine.dispatch()
    (builder,) = home.pending
    report = source + "#issuecomment-1"
    notes = forge.issues[source]["comments_log"]
    notes.append(item("example[bot]", report, "Findings\n" + signature(builder)))
    home.finish("report", links={"task": source, "report": report})
    w.click("Refresh")
    w.click("Open card Check the change")
    w.contains("build → analysis")
    w.contains("Planner will review the report")
    w.audit("renamed-discussion")
    w.close()
    home.engine.dispatch()
    (planner,) = home.pending
    assert planner["worker"] == "Planner" and planner["config"]["definition"] == "propose"
    proposal = source + "#issuecomment-2"
    notes.append(
        item(
            "example[bot]",
            proposal,
            "Keep compatibility. I suggest amending the release plan. Approve?\n" + signature(planner),
        )
    )
    home.finish(links={"task": source, "report": report, "proposal": proposal})
    w.click("Refresh")
    w.nav("Overview")
    w.contains("Decide on Planner’s proposal for Check the change")
    w.nav("Cards")
    w.click("Open card Check the change")
    w.contains("Send questions and corrections to Planner")
    w.close()
    forge.label(goal, "umbrella")
    manager.intake({"issue": goal})
    home.engine.tick(timers=False)
    (assessor,) = home.pending
    assert assessor["worker"] == "Planner" and assessor["config"]["definition"] == "assess"
    plan = goal + "#issuecomment-1"
    notes = forge.issues[goal]["comments_log"]
    notes.append(
        item(
            "example[bot]",
            plan,
            "Galère plan / build\nPriority: 900\nBoth adapters pass.\n" + signature(assessor),
        )
    )
    home.finish(links={"task": goal, "plan": plan})
    w.click("Refresh")
    w.click("Open card Agree on compatibility")
    card = w.dialog("Card TEST-12")
    advice = card.locator(".gl-advice")
    current = card.locator(".gl-current-step").first
    expect(advice.get_by_text("Auditor will independently verify the entire goal")).to_be_visible()
    expect(current.get_by_role("button", name="objective / review", exact=True)).to_be_visible()
    w.audit("renamed-goal")
    w.close()
    home.engine.dispatch()
    (auditor,) = home.pending
    assert auditor["worker"] == "Auditor" and auditor["config"]["definition"] == "verify_goal"
    review = goal + "#issuecomment-2"
    notes.append(
        item(
            "example[bot]", review, "Verified both adapters on the integrated branch.\n" + signature(auditor)
        )
    )
    home.finish("accept", links={"task": goal, "plan": plan, "report": review})
    w.click("Refresh")
    w.click("Open card Agree on compatibility")
    expect(current.get_by_role("button", name="objective / decision", exact=True)).to_be_visible()
    operator = home.overview()["project"]["config"]["operator"]
    expect(advice.get_by_text(f"approve the whole goal as @{operator},")).to_be_visible()
    expect(advice.get_by_text("close the umbrella as completed on GitHub")).to_be_visible()
    expect(advice.get_by_text("or post an approval comment on the issue")).to_be_visible()
    for label, url in (("Open umbrella issue", goal), ("Read latest review", review), ("Read plan", plan)):
        expect(advice.get_by_role("link", name=label, exact=True)).to_have_attribute("href", url)
    w.close()
    w.nav("Overview")
    notice = "Check Auditor’s review of the whole goal · Agree on compatibility"
    expect(w.root.get_by_role("heading", name=notice, exact=True)).to_be_visible()
    w.audit("renamed-decisions")


def instructions(w):
    home = w.home
    first = home.create(name="Preview project")
    second = home.create(name="Another preview project", instructions="Project two policy.")
    w.click("Refresh")
    w.root.locator(".gl-project-selector").select_option(first)
    w.nav("Instructions")
    displayed = w.root.get_by_label("User instructions", exact=True)
    expect(displayed).to_contain_text("sample-request")
    w.field("Worker position").select_option("develop / develop")
    for scope in ("draft", "saved"):
        w.field("Instruction version").select_option(scope)
        w.field("Turn example").select_option("retry")
        w.field("Reply correction").select_option("external")
        expect(displayed).to_contain_text("/links/task · A report discussion needs an external task.")
        expect(displayed).to_contain_text('"task":"work:sample"')
        expect(displayed).not_to_contain_text("Required fields · links.delivery")
    w.field("Instruction version").select_option("draft")
    w.field("Worker position").select_option("report / propose")
    w.field("Turn example").select_option("approval_changed")
    expect(displayed).to_contain_text("The previous agreement could not be verified.")
    w.root.get_by_text("Instruction sources", exact=True).click()
    expect(w.button("approval_changed")).to_be_visible()
    w.root.get_by_text("Instruction sources", exact=True).click()
    w.field("Worker position").select_option("umbrella / assess")
    w.field("Turn example").select_option("reassess")
    expect(displayed).to_contain_text("The objective or its evidence needs reassessment.")
    w.root.get_by_text("Instruction sources", exact=True).click()
    expect(w.button("reassess")).to_be_visible()
    w.root.get_by_text("Instruction sources", exact=True).click()
    w.field("Worker position").select_option("develop / review")
    w.field("Turn example").select_option("conflict")
    expect(displayed).to_contain_text("keep_approval")
    w.root.get_by_text("Instruction sources", exact=True).focus()
    w.page.keyboard.press("Enter")
    w.click("conflict_review")
    expect(w.field("Conditional prompt")).to_be_focused()
    old = w.field("Conditional prompt").input_value()
    w.field("Conditional prompt").fill("Draft conflict note. " + old)
    w.nav("Instructions")
    w.field("Worker position").select_option("develop / review")
    w.field("Turn example").select_option("conflict")
    expect(displayed).to_contain_text("Draft conflict note.")
    w.field("Instruction version").select_option("saved")
    expect(displayed).to_contain_text("keep_approval")
    expect(displayed).not_to_contain_text("Draft conflict note.")
    w.field("Turn example").select_option("retry")
    expect(displayed).to_contain_text("Choose accept, decline, blocked.")
    expect(w.field("Reply correction").locator('option[value="required"]')).to_have_count(0)
    expect(w.field("Reply correction").locator('option[value="external"]')).to_have_count(0)
    w.field("Reply correction").select_option("json")
    expect(displayed).to_contain_text("Invalid JSON response.")
    w.page.set_viewport_size({"width": 390, "height": 720})
    w.audit("instruction-preview-phone")
    tab_through(w)
    w.page.set_viewport_size({"width": 1280, "height": 900})

    with home.store.transaction(read=True) as tx:
        saved = tx.project(first)
    saved["config"]["prompt_templates"]["conflict_review"] = "New saved conflict note. " + old
    home.service.projects.save(first, saved["config"], saved["revision"])
    w.click("Refresh")
    w.field("Instruction version").select_option("draft")
    w.contains("Project settings changed")
    w.field("Instruction version").select_option("saved")
    w.field("Turn example").select_option("conflict")
    expect(displayed).to_contain_text("New saved conflict note.")
    w.root.locator(".gl-project-selector").select_option(second)
    w.click("Discard changes")
    w.nav("Instructions")
    expect(displayed).to_contain_text("Project two policy.")
    expect(displayed).not_to_contain_text("New saved conflict note.")

    w.nav("Services")
    w.field("Installation template").select_option("repair_review")
    previous = w.field("Installation prompt").input_value()
    w.field("Installation prompt").fill("Installation repair note. " + previous)
    w.click("Save instruction")
    w.field("Turn example").select_option("repair")
    expect(displayed).to_contain_text("Installation repair note.")
    w.root.get_by_text("Tool help and first read", exact=True).click()
    expect(w.root.get_by_text("sample-repair", exact=False).last).to_be_visible()
    w.audit("installation-instruction-preview")
    w.click("Restore packaged default")
    w.field("Turn example").select_option("repair")
    expect(displayed).to_contain_text("sample-repair")
    expect(displayed).not_to_contain_text("Installation repair note.")
    assert not home.pending


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
    run_browser_tasks(instructions, "Preview saved, draft and installation instructions.")
    run_browser_tasks(merge_queues, "Inspect approved deliveries and control their shared queues.")
