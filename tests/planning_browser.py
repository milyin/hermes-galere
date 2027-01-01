"""Existing issue to living plan with a real scheduler and a local forge."""

from playwright.sync_api import expect

from galere.manager import Manager
from galere.prompts import signature

from .fake import HEAD, ISSUE, Forge, item
from .layout import tab_through
from .usability import run_browser_tasks


def scenarios(w):
    home = w.home
    home.engine.github = home.service.github = forge = Forge(lambda *args, **kw: None)
    project = home.create(name="Portside")
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    home.provision(None, "GitHubManager", project)
    manager = Manager(home.store, project, forge)
    forge.open()
    forge.issues[ISSUE]["title"] = "Ship the next release"
    manager.intake({"issue": ISSUE})
    home.engine.dispatch()
    pull = ISSUE.replace("issues", "pull")
    forge.publish(home.pending[0], pull)
    home.finish(links={"task": ISSUE, "delivery": pull})
    home.engine.dispatch()
    forge.report(home.pending[0], pull)
    home.finish("accept")
    forge.label(ISSUE, "umbrella")
    w.click("Refresh")
    w.has("Portside")
    w.nav("Cards")
    w.click("Open card Ship the next release")
    w.click("Track as umbrella")
    w.contains("Add the umbrella label on GitHub first")
    w.click("Track as umbrella")
    w.has("Wait for subtasks")
    w.contains("uses no Worker slot")
    w.audit("converted")
    w.close()
    home.engine.start_work()
    (planner,) = home.pending
    assert planner["worker"] == "Architect"
    first, second = ISSUE + "2", ISSUE + "1"
    for url, title in [(second, "Verify release documentation"), (first, "Remove duplicate allocations")]:
        forge.open(url)
        forge.issues[url]["title"] = title
        manager.intake({"issue": url})
    forge.issues[ISSUE]["comments_log"].append(
        item(
            "example[bot]",
            ISSUE + "#issuecomment-42",
            f"Galère plan / build\nPriority: 900\nStatus: tracking\n\n"
            f"- [ ] {first} Improve performance\n- [ ] {second} Documentation\n"
            f"Target: demo/project@{HEAD}\n" + signature(planner),
        )
    )
    home.finish(reason="Two required tasks")
    manager.reconcile()
    w.click("Refresh")
    w.contains("Plan item 1")
    rows = w.root.get_by_role("table", name="Cards").get_by_role("row")
    expect(rows.nth(1)).to_contain_text("Ship the next release")
    expect(rows.nth(2)).to_contain_text("Remove duplicate allocations")
    w.audit("card-order")
    check_tree(w)
    w.click("Edit priority for Remove duplicate allocations, effective priority 900")
    w.contains("The plan sets the order")
    w.field("Priority").fill("950")
    w.click("Save priority")
    w.has("Card updated")
    w.click("Open card Remove duplicate allocations")
    w.contains("Priority 950")
    w.contains("effective priority 900")
    w.close()
    expect(rows.nth(2)).to_contain_text("Remove duplicate allocations")
    w.nav("Overview")
    w.has("Project direction")
    w.contains("2 of 2 open")
    assert w.link("Read plan").fragment == "issuecomment-42"
    w.audit("objectives")
    expect(w.button("Ready to start 2")).to_be_visible()
    expect(w.button("Dependencies 1")).to_be_visible()
    expect(w.button("Tasks 0")).to_be_visible()
    w.button("Umbrellas 1").press("Enter")
    expect(rows).to_have_count(2)
    expect(rows.nth(1)).to_contain_text("Ship the next release")
    w.nav("Overview")
    w.click("Latest planning log")
    w.contains("Result for Architect")
    w.close()
    w.click("Ship the next release")
    w.has("Required work in priority order")
    w.audit("plan")
    w.page.set_viewport_size({"width": 360, "height": 740})
    w.audit("plan-phone")
    w.click("PORT-12 · Remove duplicate allocations")
    w.contains("Umbrella · Ship the next release")
    w.audit("plan-item-phone")
    w.close()
    w.has("Required work in priority order")
    w.close()
    w.audit("objectives-phone")
    tab_through(w)
    w.page.set_viewport_size({"width": 1280, "height": 860})
    w.nav("Pipelines")
    expect(w.field("Destination for report on develop")).to_have_value("pipeline.report")
    w.audit("pipeline-list")
    w.click("umbrella")
    w.contains("Wait for subtasks")
    w.contains("Whole goal decision")
    w.contains("Signed outstanding subtasks")
    w.contains("Signed review requesting changes")
    w.click("Wait for subtasks tasks step")
    expect(w.field("Choose operation")).to_have_value("operation.subtasks")
    w.click("Architect assess step")
    expect(w.field("Choose operation")).to_have_value("step.assess")
    expect(w.field("Destination for more_work on assess")).to_have_value("to.tasks")
    expect(w.field("Destination for more_work on assess").locator('option[value="to.review"]')).to_have_count(
        0
    )
    w.click("Reviewer review step")
    expect(w.field("Choose operation")).to_have_value("step.verify_goal")
    expect(w.field("Destination for decline on review")).to_have_value("to.assess")
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    expect(w.field("Destination for decline on review").locator('option[value="to.decision"]')).to_have_count(
        0
    )
    w.audit("edit-umbrella")
    w.click("Open operation for review")
    expect(w.field("Worker")).to_have_value("Reviewer")
    assert "Independently verify the whole objective" in w.field("Operation prompt").input_value()
    w.contains("Require a fresh assessment before approval.")
    w.audit("configured-goal-review")
    w.nav("Schedules")
    w.contains("New evidence on · Idle queue on")
    w.audit("planning-schedules")
    report_flow(w, manager, forge, first)


def check_tree(w):
    w.button("Tree").press("Enter")
    rows = w.root.locator(".gl-card-table tbody tr:has(.gl-name)")
    names = rows.locator(".gl-name")
    for width in (320, 1280):
        w.page.set_viewport_size(dict(width=width, height=860))
        expect(names).to_have_text(
            [
                "#1 Ship the next release",
                "#12 Remove duplicate allocations",
                "#11 Verify release documentation",
            ]
        )
        left = [row.bounding_box()["x"] for row in rows.all()]
        assert left[0] < left[1] == left[2]
        expect(names.first).to_have_accessible_description("Umbrella with 2 plan items")
        for index in (1, 2):
            expect(rows.nth(index)).to_contain_text(f"Plan item {index} of PORT-1")
            expect(names.nth(index)).to_have_accessible_description(
                "In the plan for PORT-1 · Ship the next release"
            )
        w.audit(f"plan-tree-{width}")

        w.button("Filter").press("Enter")
        w.field("Search cards").fill("release")
        w.page.keyboard.press("Escape")
        expect(names).to_have_count(2)
        reference = w.root.locator(".gl-card-references")
        expect(reference).to_have_text("Plan items · Filtered open PORT-12")
        opener = reference.get_by_role("button", name="Open PORT-12 · Remove duplicate allocations")
        expect(opener).to_have_accessible_description("Plan item of PORT-1 · Filtered open")
        opener.press("Enter")
        expect(w.dialog("Card PORT-12")).to_contain_text("Remove duplicate allocations")
        w.page.keyboard.press("Escape")
        expect(opener).to_be_focused()
        expect(names).to_have_count(2)
        w.button("Filter").press("Enter")
        expect(w.field("Search cards")).to_have_value("release")
        w.field("Search cards").fill("")
        w.page.keyboard.press("Escape")

        search = w.field("Search all cards")
        search.fill("PORT-11")
        expect(names).to_have_text("#11 Verify release documentation")
        expect(reference).to_have_text("Umbrellas · Filtered open PORT-1")
        expect(reference.get_by_role("button")).to_have_accessible_description(
            "Umbrella for PORT-11 · Filtered open"
        )
        search.fill("")
    w.button("List").press("Enter")


def report_flow(w, manager, forge, source):
    home = w.home
    home.engine.dispatch()
    (developer,) = home.pending
    assert developer["context"]["links"]["task"] == source
    card = developer["card"]
    notes = forge.issues[source]["comments_log"]
    report = source + "#issuecomment-1"
    notes.append(item("example[bot]", report, "Benchmark results\n" + signature(developer)))
    home.finish("report", links={"task": source, "report": report})
    home.service.operator("card.take", {"card": card, "project": manager.project})
    w.click("Refresh")
    w.nav("Cards")
    row = w.root.get_by_role("row").filter(has_text="Remove duplicate allocations")
    outcome = row.locator(".gl-current-step").filter(has_text="Developer")
    expect(outcome.locator(".gl-tag")).to_have_text("report")
    outcome.get_by_role("button", name="develop / develop").click()
    original = w.root.get_by_role("list", name="develop steps")
    expect(original.locator("li:focus .gl-map-id code")).to_have_text("develop")
    w.has("develop · Original route")
    w.close()
    w.click("Open card Remove duplicate allocations")
    w.contains("let Architect review the report")
    assert w.link("Read report").fragment == "issuecomment-1"
    w.audit("held-report")
    w.click("Return to workflow")
    w.has("report / propose")
    w.close()
    home.engine.dispatch()
    (architect,) = home.pending
    assert architect["config"]["report_stage"] == "review"
    proposal = source + "#issuecomment-2"
    notes.append(
        item(
            "example[bot]",
            proposal,
            f"Keep compatibility. {report}\nUmbrella: {ISSUE}\n" + signature(architect),
        )
    )
    home.finish(links={"task": source, "report": report, "proposal": proposal})
    w.click("Refresh")
    w.nav("Overview")
    w.contains("Reply on the issue")
    assert w.link("Read proposal and reply").fragment == "issuecomment-2"
    w.audit("report-overview")
    w.click("View card")
    w.has("Proposal decision")
    w.contains("Reply on the original issue as @operator")
    assert w.link("How report decisions work").fragment == "decide-what-to-do-with-a-report"
    expect(w.root.get_by_role("combobox", name="Return to step")).to_have_count(0)
    w.audit("report-decision")
    w.page.set_viewport_size({"width": 360, "height": 740})
    w.audit("report-decision-phone")
    w.close()
    w.page.set_viewport_size({"width": 1280, "height": 860})
    w.click("Awaiting approval 1")
    w.has("Proposal decision")
    consent = source + "#issuecomment-3"
    notes.append(item("operator", consent, "I approve that plan."))
    manager.confirm({"card": card, "comment": consent})
    w.click("Refresh")
    w.click("Filter")
    w.click("Restore defaults")
    w.close()
    w.click("Open card Remove duplicate allocations")
    w.contains("You approved the proposal.")
    w.audit("report-apply")
    w.close()
    home.engine.dispatch()
    (architect,) = home.pending
    assert architect["config"]["report_stage"] == "apply"
    plan = forge.issues[ISSUE]["comments_log"][0]
    plan["body"] += f"\n{report}\n{consent}"
    home.finish(links={**architect["context"]["links"], "plan": plan["html_url"]})
    w.click("Refresh")
    w.click("Filter")
    w.click("Clear")
    w.field("Closed").check()
    w.close()
    w.click("Open card Remove duplicate allocations")
    w.contains("closed this investigation")
    assert w.link("Read updated plan").fragment == "issuecomment-42"
    w.audit("report-complete")
    w.close()
    w.click("Refresh")
    w.click("Filter")
    w.click("Select all")
    w.close()
    w.click("Open card Remove duplicate allocations")
    w.contains("Captured pipeline")
    w.contains("Architect recorded your decision")
    assert w.link("Read report").fragment == "issuecomment-1"
    assert w.link("Read proposal").fragment == "issuecomment-2"
    assert w.link("Your approval").fragment == "issuecomment-3"
    assert w.link("Read updated plan").fragment == "issuecomment-42"
    w.audit("report-archive")
    w.close()
    w.click("Filter")
    w.click("Clear")
    w.field("Closed").check()
    w.close()
    w.click("Open card Remove duplicate allocations")
    w.contains("Architect recorded your decision")
    w.close()
    waiting, selected, unavailable = ISSUE + "3", ISSUE + "4", ISSUE + "5"
    forge.open(waiting, label="backlog")
    forge.open(selected)
    plan["body"] += (
        f"\n- [ ] {waiting} Optional rollout\n- [ ] {selected} New work\n- [ ] {unavailable} Pending check"
    )
    manager.reconcile()
    w.click("Refresh")
    w.nav("Overview")
    w.contains("1 missing the intake label")
    w.contains("1 could not be checked")
    w.click("Ship the next release")
    w.contains("open the issue and add build")
    assert w.link("How to select issues").fragment == "intake-label"
    w.contains("Awaiting intake")
    w.contains("Lookup failed")
    w.audit("required-issues")
    w.page.set_viewport_size({"width": 320, "height": 720})
    w.audit("required-issues-phone")


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
