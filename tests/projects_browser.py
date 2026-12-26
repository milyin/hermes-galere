"""Navigate two projects, edit the other board and inspect history with the keyboard."""

from playwright.sync_api import expect

from .usability import run_browser_tasks


def scenarios(w):
    home = w.home
    first = home.create(name="Portside")
    home.now += 1
    second = home.create(
        name="Handbook",
        repositories=[{"name": "team/guide"}, {"name": "team/docs", "branch": "release"}],
    )
    home.scheduler(None, True, 1)
    for project, title in ((first, "Write the feature"), (second, "Write the guide")):
        home.service.projects.pause(project, False)
        home.service.operator("card.create", dict(project=project, title=title, links={"task": title}))
    home.engine.dispatch()
    w.click("Refresh")
    table = w.root.get_by_role("table", name="Projects")
    row = table.get_by_role("row").filter(has_text="Handbook")
    expect(row.get_by_role("link", name="team/docs")).to_have_attribute(
        "href", "https://github.com/team/docs"
    )
    expect(row).to_contain_text("release")
    expect(row.get_by_role("cell").nth(1).get_by_role("button")).to_have_text("1")
    row.get_by_role("button", name="Pause project").press("Enter")
    row.get_by_role("button", name="Start automation").press("Enter")
    expect(w.dialog("Start automation")).to_contain_text("Handbook")
    w.page.keyboard.press("Escape")
    assert [p["paused"] for p in home.overview()["projects"]] == [False, True]
    w.click("Filter")
    w.field("Search projects").fill("team/docs")
    expect(table.locator("tbody tr")).to_have_count(1)
    w.click("Clear")
    w.page.keyboard.press("Escape")
    w.page.set_viewport_size(dict(width=320, height=610))
    w.audit("projects-phone")
    w.button("Portside").press("Enter")
    tabs = w.root.get_by_role("tablist", name="Project pages").get_by_role("tab")
    expect(tabs).to_have_text(["Overview", "Cards", "Workflow", "Settings"])
    expect(tabs.first).to_be_focused()
    tabs.first.press("ArrowRight")
    expect(tabs.nth(1)).to_be_focused()
    expect(w.button("Open card Write the guide")).to_have_count(0)
    w.button("Open card Write the feature").wait_for()
    tabs.nth(1).press("End")
    expect(w.field("Project name")).to_have_value("Portside")
    w.field("Project name").fill("Draft")
    tabs.last.press("Home")
    w.dialog("Discard changes").wait_for()
    w.click("Cancel")
    expect(w.field("Project name")).to_have_value("Draft")
    w.nav("Cards")
    w.click("Discard changes")
    w.button("Open card Write the feature").wait_for()
    w.button("Open card Write the guide").wait_for()
    w.click("New card")
    w.field("Project").select_option(second)
    w.click("Continue")
    expect(w.dialog("New card")).to_contain_text("Handbook")
    w.close()
    w.button("Filter").press("Enter")
    w.field("Project").select_option(second)
    w.field("Search cards").fill("Write")
    expect(w.dialog("Filter")).to_contain_text("1 of 2 cards")
    w.page.keyboard.press("Escape")
    expect(w.button("Filter")).to_be_focused()
    expect(w.button("Open card Write the feature")).to_have_count(0)
    w.button("Open card Write the guide").press("Enter")
    w.click("Edit")
    expect(w.dialog("Edit card")).to_contain_text("once another card exists in this project")
    w.field("Title").fill("Publish the guide")
    w.click("Save card")
    w.has("Card updated")
    w.close()
    w.click("Filter")
    w.field("Search cards").fill("")
    w.click("Done")
    w.button("Open card Publish the guide").wait_for()
    w.nav("Stats")
    w.root.get_by_role("tab", name="Timeline").press("End")
    w.root.get_by_role("tab", name="Event journal").press("ArrowLeft")
    history = w.root.locator(".gl-history-table tbody tr")
    expect(history).to_have_count(2)
    w.field("Project").select_option(first)
    expect(history).to_have_count(1)
    expect(history).to_contain_text("Write the feature")
    w.tab("Event journal")
    expect(w.field("Project")).to_have_value(first)
    w.nav("Cards")
    expect(w.button("Open card Write the feature")).to_have_count(0)
    w.button("Open card Publish the guide").wait_for()
    w.nav("Projects")
    w.button("Open cards · Portside · 1").press("Enter")
    w.button("Open card Write the feature").wait_for()
    expect(w.button("Open card Publish the guide")).to_have_count(0)
    w.audit("project-cards-phone")


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
