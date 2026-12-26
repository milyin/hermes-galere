"""Navigate two projects, edit the other board and inspect history with the keyboard."""

from playwright.sync_api import expect

from .usability import run_browser_tasks


def scenarios(w):
    def press(name):
        w.button(name).press("Enter")

    def navigate(name):
        w.root.locator("nav").get_by_role("button", name=name, exact=True).press("Enter")

    home = w.home
    first = home.create(name="Portside")
    home.now += 1
    second = home.create(
        name="Handbook",
        repositories=[{"name": "team/guide"}, {"name": "team/docs", "branch": "release"}],
    )
    home.scheduler(None, True, 1)
    for project, repo, title in (
        (first, "demo/project", "Write the feature"),
        (second, "team/guide", "Write the guide"),
    ):
        home.service.projects.pause(project, False)
        home.service.operator(
            "card.create",
            dict(project=project, title=title, links={"task": f"https://github.com/{repo}/issues/42"}),
        )
    home.engine.dispatch()
    press("Refresh")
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
    press("Filter")
    w.field("Search projects").fill("team/docs")
    expect(table.locator("tbody tr")).to_have_count(1)
    press("Clear")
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
    press("Cancel")
    expect(w.field("Project name")).to_have_value("Draft")
    navigate("Cards")
    press("Discard changes")
    w.button("Open card Write the feature").wait_for()
    w.button("Open card Write the guide").wait_for()
    w.button("Tree").press("Enter")
    feature = w.button("Open card demo/project#42 Write the feature")
    guide = w.button("Open card team/guide#42 Write the guide")
    expect(feature).to_be_visible()
    expect(guide).to_be_visible()
    press("New card")
    w.field("Project").select_option(second)
    press("Continue")
    expect(w.dialog("New card")).to_contain_text("Handbook")
    w.page.keyboard.press("Escape")
    w.button("Filter").press("Enter")
    w.field("Project").select_option(second)
    w.field("Search cards").fill("Write")
    expect(w.dialog("Filter")).to_contain_text("1 of 2 cards")
    w.page.keyboard.press("Escape")
    expect(w.button("Filter")).to_be_focused()
    expect(feature).to_have_count(0)
    guide.press("Enter")
    press("Edit")
    expect(w.dialog("Edit card")).to_contain_text("once another card exists in this project")
    w.field("Title").fill("Publish the guide")
    press("Save card")
    w.has("Card updated")
    w.page.keyboard.press("Escape")
    press("Filter")
    w.field("Search cards").fill("")
    press("Done")
    w.button("Open card team/guide#42 Publish the guide").wait_for()
    navigate("Stats")
    w.root.get_by_role("tab", name="Timeline").press("End")
    w.root.get_by_role("tab", name="Event journal").press("ArrowLeft")
    history = w.root.locator(".gl-history-table tbody tr")
    expect(history).to_have_count(2)
    w.field("Project").select_option(first)
    expect(history).to_have_count(1)
    expect(history).to_contain_text("Write the feature")
    inspect = history.get_by_role("button", name="View run")
    inspect.press("Enter")
    expect(w.root.get_by_role("dialog")).to_contain_text("Write the feature")
    w.page.keyboard.press("Escape")
    expect(inspect).to_be_focused()
    w.root.get_by_role("tab", name="Runs and skips").press("ArrowRight")
    expect(w.field("Project")).to_have_value(first)
    navigate("Cards")
    expect(feature).to_have_count(0)
    w.button("Open card team/guide#42 Publish the guide").wait_for()
    navigate("Projects")
    w.button("Open cards · Portside · 1").press("Enter")
    w.button("Open card Write the feature").wait_for()
    expect(w.button("Open card Publish the guide")).to_have_count(0)
    w.audit("project-cards-phone")


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
