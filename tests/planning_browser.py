"""Existing issue to living plan with a real scheduler and a local forge."""

from playwright.sync_api import expect

from galere.manager import Manager
from galere.prompts import signature

from .fake import HEAD, ISSUE, Forge, item
from .layout import tab_through
from .usability import run_browser_tasks


def scenarios(w):
    home = w.home
    forge = Forge(lambda *args, **kw: None)
    home.service.github = forge
    project = home.create(name="Portside")
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    home.provision(None, "GitHubManager", project)
    manager = Manager(home.store, project, forge)
    forge.open()
    forge.issues[ISSUE]["title"] = "Ship the next release"
    manager.intake({"issue": ISSUE})
    home.engine.dispatch()
    home.finish(links={"task": ISSUE, "report": ISSUE + "#issuecomment-99"})
    home.engine.dispatch()
    home.finish("approved")
    forge.label(ISSUE, "umbrella")
    w.click("Refresh")
    w.has("Portside")
    w.nav("Cards")
    w.click("Open card Ship the next release")
    w.click("Track as umbrella")
    w.contains("Add the umbrella label on GitHub first")
    w.click("Track as umbrella")
    w.has("Tracking")
    w.contains("uses no Worker slot")
    w.audit("converted")
    w.close()
    home.engine.timers()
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
    manager.scan()
    w.click("Refresh")
    w.contains("Plan item 1")
    rows = w.root.get_by_role("table", name="Cards").get_by_role("row")
    expect(rows.nth(1)).to_contain_text("Ship the next release")
    expect(rows.nth(2)).to_contain_text("Remove duplicate allocations")
    w.audit("card-order")
    w.nav("Overview")
    w.has("Project direction")
    w.contains("2 of 2 open")
    assert w.link("Read plan").fragment == "issuecomment-42"
    w.audit("objectives")
    w.click("Latest planning log")
    w.contains("Result for Architect")
    w.close()
    w.click("Ship the next release")
    w.has("Required work in priority order")
    w.audit("plan")
    w.page.set_viewport_size({"width": 360, "height": 740})
    w.audit("plan-phone")
    w.click("Remove duplicate allocations")
    w.contains("Umbrella · Ship the next release")
    w.audit("plan-item-phone")
    w.close()
    w.has("Required work in priority order")
    w.close()
    w.audit("objectives-phone")
    tab_through(w)
    w.page.set_viewport_size({"width": 1280, "height": 860})
    w.nav("Pipelines")
    w.click("Edit pipeline planning")
    expect(w.field("Architect")).to_have_value("Architect")
    expect(w.field("QA Engineer")).to_have_value("QA")
    w.audit("edit-planning")
    w.click("Cancel")
    w.nav("Schedules")
    w.contains("an idle queue can trigger")
    w.audit("planning-schedules")


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
