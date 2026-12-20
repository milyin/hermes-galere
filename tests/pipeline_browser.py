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
    w.click("Issue routing")
    expect(w.field("Umbrella pipeline")).to_be_in_viewport()
    for previous, name in (("Report", "analysis"), ("umbrella", "objective"), ("standard", "ship")):
        w.click("Edit pipeline " + previous)
        w.field("Name").fill(name)
        w.click("Save changes")
        w.button("Edit pipeline " + name).wait_for()
    w.contains("Pipeline analysis")
    expect(w.field("Umbrella pipeline")).to_have_value("objective")
    expect(w.field("Default pipeline")).to_have_value("ship")
    w.click("Results")
    w.click("Edit result report")
    w.contains("Always required")
    expect(w.field("Additional required fields")).to_have_value("")
    w.click("Cancel")
    w.click("New result")
    w.field("Result name").fill("needs_benchmark")
    w.field("When to return it").fill("Test throughput before review.")
    w.field("Required fields").fill("links.delivery, reason")
    w.audit("create-result")
    w.click("Save result")
    w.has("needs_benchmark")
    w.click("Results")
    w.contains("Wait for resolution, then retry develop")
    w.click("Edit pipeline ship")
    w.field("Step to edit").select_option("review")
    w.field("Worker").select_option("Builder")
    w.click("Save changes")
    w.contains("different Worker for independent review")
    w.field("Step to edit").select_option("decision")
    w.field("Step type").select_option("worker")
    expect(w.field("Destination for ready")).to_have_value("")
    expect(w.field("Allow dependent cards to stack on work at this step")).to_be_checked()
    w.click("Cancel")
    w.click("Discard changes")
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    saved = home.overview()["project"]["config"]["pipelines"]["ship"]["states"]
    assert saved["decision"]["wait"] == "delivery" and saved["review"]["worker"] == "Auditor"
    w.click("Edit pipeline ship")
    expect(w.button("Remove result blocked")).to_have_count(0)
    w.click("Add step")
    w.field("Step name").fill("measure")
    w.field("Worker").select_option("Tester")
    w.field("Step instructions").fill("Test the proposed revision.")
    expect(w.field("Destination for ready")).to_have_value("to.review")
    w.field("Step to edit").select_option("review")
    w.field("Step name").fill("audit")
    w.field("Destination for decline").select_option("to.measure")
    w.field("Step to edit").select_option("develop")
    w.field("Destination for ready").select_option("to.audit")
    w.field("Available result").select_option("needs_benchmark")
    w.click("Add result")
    w.field("Step to edit").select_option("audit")
    w.click("Save changes")
    w.contains("Choose exactly one destination")
    expect(w.field("Step to edit")).to_have_value("develop")
    expect(w.root.locator(".gl-edit-picker [role=alert]")).to_be_in_viewport()
    w.audit("missing-route")
    w.field("Destination for needs_benchmark").select_option("to.measure")
    writes = len(home.actions)
    w.click("Test reply")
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
    tab_through(w, dialog=True)
    w.page.set_viewport_size(dict(width=1280, height=860))
    w.click("Save changes")
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    w.has("measure")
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
    w.click("Edit pipeline ship")
    w.field("Name").fill("build")
    w.click("Save changes")
    w.button("Edit pipeline build").wait_for()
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
