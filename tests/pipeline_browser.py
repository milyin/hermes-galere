"""Edit every default, test drafts, follow custom replies and inspect corrected attempts."""

import json

from playwright.sync_api import expect

from galere.manager import Manager
from galere.prompts import signature
from galere.scheduler import complete

from .fake import HEAD, ISSUE, PR, Forge, item, reply_evidence
from .layout import tab_through
from .usability import run_browser_tasks


def scenarios(w):
    home = w.home
    forge = Forge(lambda *args, **kw: None)
    home.service.github = forge
    project = home.create(name="Test routes")
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    w.click("Refresh")
    w.has("Test routes")
    w.nav("Team")
    for previous, name in (
        ("Developer", "Builder"),
        ("Reviewer", "Auditor"),
        ("Merger", "Integrator"),
        ("Architect", "Planner"),
    ):
        w.click("Edit " + previous)
        w.field("Name").fill(name)
        w.click("Save changes")
        expect(w.root.get_by_role("dialog")).to_have_count(0)
        expect(w.button("Edit " + name)).to_be_enabled()
    w.click("Add Worker")
    w.field("Name").fill("Tester")
    w.field("Prompt override").fill("Run benchmarks and publish evidence.")
    w.click("Save changes")
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    expect(w.button("Edit Tester")).to_be_enabled()
    w.nav("Schedules")
    w.has("plan · Planner")
    w.click("Edit schedule plan")
    w.field("Review the plan sooner when new evidence leaves the queue idle").uncheck()
    w.audit("planner-triggers")
    w.click("Save changes")
    w.contains("New evidence on · Idle queue off")
    w.nav("Pipelines")
    # One page draft spans every pipeline, vocabulary and intake. It must
    # survive switching diagrams and overview refreshes without writing to Git.
    w.audit("inline-diagram")
    expect(w.root.get_by_role("button", name="Edit pipeline standard")).to_have_count(0)
    w.click("Open pipeline Report from develop")
    w.contains("From standard / develop · report")
    w.click("Issue routing")
    expect(w.field("Umbrella pipeline")).to_be_in_viewport()
    writes = len(home.actions)
    for previous, name in (("Report", "analysis"), ("umbrella", "objective"), ("standard", "ship")):
        w.click(previous)
        w.click("Rename pipeline " + previous)
        w.field("Pipeline name").fill(name)
        expect(w.root.get_by_role("dialog")).to_have_count(0)
        w.click("Done")
    w.click("Refresh")
    expect(w.field("Destination for report on develop").locator("option:checked")).to_have_text(
        "Pipeline analysis"
    )
    w.click("Issue routing")
    expect(w.field("Umbrella pipeline").locator("option:checked")).to_have_text("objective")
    expect(w.field("Default pipeline").locator("option:checked")).to_have_text("ship")
    w.click("Results")
    w.click("Result ready")
    w.field("Required fields").fill("reason, links.test")
    w.click("Undo")
    expect(w.field("Required fields")).to_have_value("")
    w.click("Redo")
    expect(w.field("Required fields")).to_have_value("reason, links.test")
    w.click("Restore built-in definition")
    expect(w.field("Required fields")).to_have_value("")
    w.click("Result report")
    w.contains("Always required")
    expect(w.field("Additional required fields")).to_have_value("")
    w.click("Done")
    w.click("New result")
    w.field("Result name").fill("needs_benchmark")
    w.field("When to return it").fill("Test throughput before review.")
    w.field("Required fields").fill("links.delivery, reason")
    w.click("Done")
    w.has("needs_benchmark")
    w.audit("create-result")
    assert len(home.actions) == writes
    w.click("Save changes")
    expect(w.button("Save changes")).to_have_count(0)
    assert len(home.actions) == writes + 1
    w.click("ship")
    expect(w.field("Destination for report on develop")).to_have_value("pipeline.analysis")
    expect(w.field("Destination for blocked on develop")).to_have_value("wait.resolution")
    w.click("Auditor review step")
    w.field("Worker").select_option("Builder")
    w.click("Save changes")
    w.contains("different Worker for independent review")
    expect(w.root.locator('[data-node="review"] [role=alert]')).to_be_in_viewport()
    w.click("Delivery decision decision step")
    w.field("Step type").select_option("worker")
    expect(w.field("Destination for ready on decision")).to_have_value("")
    expect(w.field("Allow dependent cards to stack on work at this step")).to_be_checked()
    w.nav("Cards")
    w.dialog("Discard changes").wait_for()
    w.click("Cancel")
    expect(w.field("Step type")).to_have_value("worker")
    w.click("Discard")
    w.click("Discard changes")
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    saved = home.overview()["project"]["config"]["pipelines"]["ship"]["states"]
    assert saved["decision"]["wait"] == "delivery" and saved["review"]["worker"] == "Auditor"
    w.click("Result blocked on develop")
    expect(w.button("Remove result blocked from develop")).to_have_count(0)
    w.click("Insert step after develop · ready")
    expect(w.field("Step name")).to_be_focused()
    w.field("Step name").fill("measure")
    w.field("Worker").select_option("Tester")
    w.field("Step instructions").fill("Test the proposed revision.")
    expect(w.field("Destination for ready on measure")).to_have_value("to.review")
    w.audit("insert-step")
    w.click("Auditor review step")
    w.field("Step name").fill("audit")
    w.field("Destination for decline on audit").select_option(label="measure")
    w.field("Destination for ready on develop").select_option(label="audit")
    w.click("Add result to develop")
    w.field("Available result").select_option(label="needs_benchmark")
    w.click("Add result")
    w.click("objective")
    w.click("Save changes")
    w.contains("Choose exactly one destination")
    expect(w.field("Destination for needs_benchmark on develop")).to_be_focused()
    expect(w.root.locator('[data-node="develop"] [role=alert]')).to_be_in_viewport()
    w.audit("missing-route")
    w.field("Destination for needs_benchmark on develop").select_option(label="measure")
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
    w.click("Remove result needs_benchmark from develop")
    expect(w.field("Destination for needs_benchmark on develop")).to_have_count(0)
    w.click("Undo")
    expect(w.field("Destination for needs_benchmark on develop").locator("option:checked")).to_have_text(
        "measure"
    )
    writes = len(home.actions)
    w.click("Test reply for develop")
    w.field("Sample result").select_option("needs_benchmark")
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
    w.field("Sample result").select_option("needs_benchmark")
    w.click("Check reply")
    w.contains("→ audit")
    w.click("Undo")
    expect(w.field("Sample result")).to_have_count(0)
    w.click("Test reply for develop")
    w.field("Sample result").select_option("needs_benchmark")
    w.click("Check reply")
    w.contains("→ measure")
    w.click("Save changes")
    expect(w.button("Save changes")).to_have_count(0)
    expect(w.button("Tester measure step")).to_be_visible()
    w.audit("edited-pipelines")
    cfg = home.overview()["project"]["config"]
    stages = cfg["pipelines"]["ship"]["states"]
    assert stages["develop"]["on"]["needs_benchmark"] == {"to": "measure"}
    assert stages["develop"]["on"]["report"] == {"pipeline": "analysis"}
    assert stages["audit"]["on"]["decline"] == {"to": "measure"}
    assert stages["measure"]["on"]["ready"] == {"to": "audit"}
    assert cfg["schedules"]["plan"]["agent"] == "Planner"
    assert not cfg["schedules"]["plan"]["on_idle"]

    manager = Manager(home.store, project, forge)
    forge.open()
    card = manager.intake({"issue": ISSUE})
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
    home.finish("needs_benchmark", links=dict(task=ISSUE, delivery=PR), reason="New hot path")
    home.engine.dispatch()
    assert home.pending[0]["worker"] == "Tester"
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
    w.audit("captured-pipeline")
    w.close()
    w.nav("Stats")
    w.click("Replies")
    w.contains("Invalid replies")
    table = w.root.get_by_role("table", name="Reply validation")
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
    expect(w.field("Role")).to_be_disabled()
    w.field("Name").fill("Benchmarker")
    w.contains("1 open card uses Tester")
    w.contains("will keep Tester")
    w.audit("rename-pinned-worker")
    w.click("Save changes")
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    w.has("Benchmarker")
    updated = home.overview()["project"]["config"]
    assert {"Tester", "Benchmarker"} <= updated["workers"].keys()
    assert updated["pipelines"]["ship"]["states"]["measure"]["worker"] == "Benchmarker"
    w.nav("Pipelines")
    w.click("Rename pipeline ship")
    w.field("Pipeline name").fill("build")
    w.click("Save changes")
    expect(w.button("Save changes")).to_have_count(0)
    w.button("Rename pipeline build").wait_for()
    row = home.overview()["cards"][0]
    assert row["pipeline"] == "build" and row["active_pipeline"] == "ship"
    assert row["snapshot"]["pipelines"]["ship"]["states"]["measure"]["worker"] == "Tester"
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
    w.contains("Ready for Tester")
    w.close()
    home.engine.dispatch()
    assert home.pending[0]["worker"] == "Tester"
    home.finish()
    home.engine.dispatch()
    home.finish("accept")
    exercise_discussion_and_goal(w, manager, forge)
    inline_branches(w)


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
    w.field("Step name").fill("develop")
    w.click("Save changes")
    w.contains("Choose a unique step name")
    expect(w.field("Step name")).to_be_focused()
    w.field("Step name").fill("triage")
    expect(w.field("Entry step").locator("option:checked")).to_have_text("triage")
    expect(w.field("Destination for ready on triage")).to_have_value("to.develop")
    w.click("Remove step")
    expect(w.field("Send incoming routes to")).to_have_value("develop")
    w.audit("replace-entry")
    w.click("Remove from pipeline")
    expect(w.field("Entry step")).to_have_value("develop")

    # Define a result on its originating branch and handle it with a new Worker.
    w.click("Add result to develop")
    w.click("New result")
    w.field("Result name").fill("needs_data")
    w.field("When to return it").fill("Collect more evidence before review.")
    w.field("Required fields").fill("reason")
    w.field("Extra fields for needs_data").fill("links.sample")
    w.page.set_viewport_size(dict(width=340, height=660))
    w.page.emulate_media(color_scheme="dark", reduced_motion="reduce")
    w.audit("result-inline-phone")
    w.field("Destination for needs_data on develop").select_option(label="audit")
    w.click("Insert step after develop · needs_data")
    w.field("Step name").fill("measure_more")
    w.field("Worker").select_option("Benchmarker")
    expect(w.field("Destination for ready on measure_more")).to_have_value("to.audit")
    w.audit("insert-inline-phone")
    w.click("Test reply for develop")
    w.field("Sample result").select_option("needs_data")
    reply = json.loads(w.field("Sample JSON reply").input_value())
    assert reply["reason"] and reply["links"]["sample"]
    w.click("Check reply")
    w.contains("→ measure_more")
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    w.audit("reply-inline-phone")
    tab_through(w)
    w.page.set_viewport_size(dict(width=1280, height=860))
    w.page.emulate_media(color_scheme="light")
    w.click("Results")
    w.click("Result needs_data")
    expect(w.button("Delete result")).to_be_disabled()
    w.field("Result name").fill("gather_data")
    w.click("experimental")
    expect(w.field("Destination for gather_data on develop").locator("option:checked")).to_have_text(
        "measure_more"
    )
    w.click("Save changes")
    expect(w.button("Save changes")).to_have_count(0)
    now = home.overview()["project"]["config"]
    assert now["signals"]["gather_data"]["require"] == ["reason"]
    assert now["pipelines"]["experimental"]["states"]["develop"]["on"]["gather_data"] == dict(
        to="measure_more", require=["links.sample"]
    )
    assert "gather_data" not in now["pipelines"]["build"]["states"]["develop"]["on"]
    w.click("Delete pipeline experimental")
    w.click("Remove pipeline")
    w.click("Results")
    w.click("Result gather_data")
    w.click("Delete result")
    w.click("Save changes")
    expect(w.button("Save changes")).to_have_count(0)
    assert "experimental" not in home.overview()["project"]["config"]["pipelines"]
    assert "gather_data" not in home.overview()["project"]["config"]["signals"]

    # Discard after Undo clears history without a redundant confirmation.
    w.click("build")
    w.click("Insert first step before develop")
    w.click("Undo")
    w.click("Discard")
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    expect(w.button("Redo")).to_have_count(0)

    # Editing a Worker prompt in another session must never lose a page of
    # changes or let a stale configuration overwrite the new Worker prompt.
    w.click("Builder develop step")
    w.field("Step instructions").fill("Local instructions.")
    server = home.overview()["project"]
    cfg = server["config"]
    cfg["workers"]["Builder"]["prompt"] = "Updated elsewhere."
    cfg["schedules"]["plan"]["on_idle"] = True
    home.service.projects.save(server["id"], cfg, server["revision"])
    w.click("Refresh")
    expect(w.field("Step instructions")).to_have_value("Local instructions.")
    expect(w.button("Save changes")).to_be_enabled()
    w.audit("draft-across-refresh")
    w.click("Save changes")
    expect(w.button("Save changes")).to_have_count(0)
    cfg = home.overview()["project"]["config"]
    assert cfg["pipelines"]["build"]["states"]["develop"]["prompt"] == "Local instructions."
    assert cfg["workers"]["Builder"]["prompt"] == "Updated elsewhere."
    assert cfg["schedules"]["plan"]["on_idle"]

    # A second operator saved in the meantime. Keep local work available and
    # require a deliberate reload before accepting the other revision.
    w.click("build")
    w.click("Builder develop step")
    w.field("Step instructions").fill("Local work in progress.")
    server = home.overview()["project"]
    cfg = server["config"]
    cfg["pipelines"]["build"]["states"]["develop"]["prompt"] = "Other operator’s revision."
    home.service.projects.save(server["id"], cfg, server["revision"])
    w.click("Refresh")
    w.contains("Project settings changed while you were editing")
    expect(w.field("Step instructions")).to_have_value("Local work in progress.")
    expect(w.button("Save changes")).to_be_disabled()
    w.audit("diagram-stale")
    w.click("Reload")
    w.click("Discard changes")
    w.click("Builder develop step")
    expect(w.field("Step instructions")).to_have_value("Other operator’s revision.")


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
    assert planner["worker"] == "Planner" and planner["config"]["assignment"] == "propose"
    proposal = source + "#issuecomment-2"
    notes.append(
        item(
            "example[bot]", proposal, f"Keep compatibility. {report}\nUmbrella: {goal}\n" + signature(planner)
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
    assert assessor["worker"] == "Planner" and assessor["config"]["assignment"] == "assess"
    plan = goal + "#issuecomment-1"
    notes = forge.issues[goal]["comments_log"]
    notes.append(
        item(
            "example[bot]",
            plan,
            f"Galère plan / build\nPriority: 900\nStatus: verify\n"
            f"Both adapters pass.\nTarget: demo/project@{HEAD}\n" + signature(assessor),
        )
    )
    home.finish(links={"task": goal, "plan": plan})
    w.click("Refresh")
    w.click("Open card Agree on compatibility")
    w.contains("Auditor will independently verify the entire goal")
    w.contains("objective / review")
    w.audit("renamed-goal")
    w.close()
    home.engine.dispatch()
    (auditor,) = home.pending
    assert auditor["worker"] == "Auditor" and auditor["config"]["assignment"] == "verify_goal"
    review = goal + "#issuecomment-2"
    notes.append(item("example[bot]", review, f"Verified {plan} at {HEAD}\n" + signature(auditor)))
    home.finish("accept", links={"task": goal, "plan": plan, "report": review})
    w.click("Refresh")
    w.click("Open card Agree on compatibility")
    w.contains("independent review by Auditor")
    w.close()
    w.nav("Overview")
    w.contains("Check Auditor’s review of the whole goal")
    w.audit("renamed-decisions")


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
