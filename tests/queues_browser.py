"""Inspect a shared merge queue, its run, card, and pause controls offline."""

import random

from playwright.sync_api import expect

from galere.store import encode

from .fake import queued_delivery
from .test_github import key
from .usability import run_browser_tasks


def changed_destinations(w, folder=None):
    """Keep approved work waiting while the operator changes the project’s destinations."""
    home = w.home
    home.secret = encode({"1": key()[1]})
    main = dict(type="github_repository", name="demo/project", branch="main")
    release = dict(main, branch="release")
    docs = dict(main, name="demo/docs")
    for number, name, resources, remaining in (
        (81, "Release", [release], 0),
        (82, "Combined", [main, docs], 1),
    ):
        home.now += 1
        project = home.create(
            name=name, resources=resources, apps={"default": dict(id=1, installation=2, slug="example")}
        )
        parent = home.service.operator(
            "card.create", dict(project=project, title="Prerequisite", links={"task": "work:parent"})
        )
        urls = {f"https://github.com/{repo['name']}/pull/{number}": repo["branch"] for repo in resources}
        with home.store.transaction("GitHubManager") as tx:
            card = queued_delivery(tx, project, number + 10, urls, dependencies=[parent])
        w.click("Refresh")
        w.nav("Projects")
        expect(w.button(f"Blocked or waiting · {name} · 1")).to_be_visible()
        expect(w.button(f"Other open · {name} · 1")).to_be_visible()
        w.click(f"Merging · {name} · 1")
        expect(w.field("Project")).to_have_value(project)
        expect(w.root.locator(".gl-queue-list li")).to_have_count(len(urls))
        w.contains("Waiting for ")

        current = home.service.read("overview", {"project": project})["project"]
        current["config"]["resources"] = [main]
        home.service.operator(
            "configure", dict(project=project, revision=current["revision"], config=current["config"])
        )
        with home.store.transaction(read=True) as tx:
            pulls = tx.card(card)["acceptance"]["pulls"]
            assert {url: record["target"] for url, record in pulls.items()} == urls
        w.click("Refresh")
        for overview in (False, True):
            w.nav("Projects")
            if overview:
                w.click(name)
                w.click(f"Merging {remaining}")
            else:
                w.click(f"Merging · {name} · {remaining}")
            expect(w.field("Project")).to_have_value(project)
            expect(w.root.locator(".gl-panel-title h3")).to_have_text(["demo/project → main"])
            expect(w.root.locator(".gl-queue-list li")).to_have_count(remaining)
            if remaining:
                assert w.link("#82").path == "/demo/project/pull/82"
                w.contains("Waiting for ")
            else:
                w.contains("0 pull requests")

    # Both projects now share main. Only Combined owns a card visible there.
    w.page.set_viewport_size(dict(width=1280, height=860))
    w.nav("Projects")
    w.click("Filter")
    w.field("Search projects").fill("demo/project")
    w.click("Done")
    w.page.mouse.move(1, 1)
    expect(w.button("Merging · Release · 0")).to_be_visible()
    expect(w.button("Merging · Combined · 1")).to_be_visible()
    w.audit("merge-destinations")
    if folder:
        w.root.locator(".gl-projects").screenshot(path=folder / "merge-destinations.png")
    w.click("Merging · Release · 0")
    w.contains("Shared by ")
    assert w.link("#82").path == "/demo/project/pull/82"


def scenarios(w, folder=None):
    home = w.home
    ids = random.Random(42)
    home.store.ident = lambda: f"{ids.getrandbits(80):020x}"
    project = home.create(
        name="Portside",
        resources=[
            {"type": "github_repository", "name": "portside/example"},
            {"type": "github_repository", "name": "portside/docs"},
        ],
    )
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    titles = [
        "Add an export button to the dashboard",
        "Keep filters when switching tabs",
        "Update the keyboard shortcuts",
    ]
    for i, title in enumerate(titles):
        with home.store.transaction("GitHubManager") as tx:
            url = f"https://github.com/portside/example/pull/{81 + i}"
            urls = {url: "main"}
            if i == 2:
                urls["https://github.com/portside/docs/pull/42"] = "main"
            queued_delivery(tx, project, 51 + i, urls, title=title)
        home.now += 120
    home.engine.dispatch()
    (run,) = home.pending
    assert run["kind"] == "merge"
    with home.store.transaction() as tx:
        tx.execute(
            "UPDATE runs SET metrics=? WHERE id=?",
            encode(dict(activity="Running UI checks", base="4c71ab0f" * 5)),
            run["id"],
        )
    home.scheduler(None, True, 1)
    w.click("Refresh")
    w.nav("Merge Queues")
    w.contains("Running UI checks")
    w.contains("After PORT-52 in portside/example:main")
    assert w.link("#81").path == "/portside/example/pull/81"
    w.audit("merge-queues")
    w.click("View run log")
    w.contains("Working on the test task")
    w.close()
    w.click("Pause queue for portside/example main")
    w.contains("Queue paused")
    w.contains("Paused · github.com/portside/example:main")
    w.click("Resume queue for portside/example main")
    w.button("Pause queue for portside/example main").wait_for()
    w.field("Project").select_option(project)
    w.root.get_by_role("button", name="Open card ", exact=False).first.click()
    w.root.get_by_role("dialog").first.wait_for()
    w.close()
    w.nav("Overview")
    w.button("Merging 3").press("Enter")
    w.contains("Running UI checks")
    expect(w.field("Project")).to_have_value(project)
    for width in [668, 360]:
        w.page.set_viewport_size(dict(width=width, height=820))
        w.audit(f"merge-queues-{width}")

    w.page.set_viewport_size(dict(width=1280, height=860))
    second = home.create(
        name="Harbor",
        resources=[
            {"type": "github_repository", "name": "portside/example"},
            {"type": "github_repository", "name": "portside/manual"},
        ],
    )
    w.click("Refresh")
    w.nav("Merge Queues")
    w.contains("Shared by ")
    w.field("Project").select_option(second)
    w.contains("Running UI checks")
    assert not w.button("Pause queue for portside/docs main").count()
    title = w.button("Open card PORT-51 " + titles[0])
    log = w.button("View run log")
    breadcrumb = w.root.locator(".gl-breadcrumb strong")
    repositories = w.root.locator(".gl-panel-title").get_by_role("link")

    def dismiss(opener):
        w.page.keyboard.press("Escape")
        expect(opener).to_be_focused()
        expect(opener).to_be_in_viewport()
        assert opener.evaluate("el => el.matches(':focus-visible')")

    def inspect(opener):
        opener.press("Enter")
        if opener is log:
            w.contains("Working on the test task")
            expect(w.root.get_by_role("dialog")).to_contain_text("Portside")
        else:
            expect(w.dialog("Card PORT-51")).to_contain_text(titles[0])
        dismiss(opener)

    for opener in (title, log):
        inspect(opener)
        expect(w.field("Project")).to_have_value(second)
        expect(repositories).to_have_text(["portside/example", "portside/manual"])
    w.click("Pause queue for portside/example main")
    w.dialog("Pause shared queue").wait_for()
    w.contains("This affects Portside, Harbor")
    w.click("Pause shared queue")
    w.contains("Queue paused")
    w.click("Resume queue for portside/example main")
    w.click("Resume shared queue")
    w.button("Pause queue for portside/example main").wait_for()
    w.audit("merge-queues-shared")

    # Four PRs on three Portside cards. Harbor shares the branch but owns none.
    for name, owner, private, count in (("Portside", project, "docs", 3), ("Harbor", second, "manual", 0)):
        for width, height in ((1280, 860), (320, 610)):
            w.page.set_viewport_size(dict(width=width, height=height))
            expected = ["portside/example", "portside/" + private]
            for opener in (title, log):
                w.nav("Projects")
                w.page.mouse.move(1, 1)
                if opener is title:
                    w.button(f"Merging · {name} · {count}").press("Enter")
                else:
                    table = w.root.get_by_role("table", name="Projects")
                    row = table.get_by_role("row").filter(
                        has=w.page.get_by_role("button", name=name, exact=True)
                    )
                    labels = table.locator("th").all_text_contents()[1:-1]
                    counts = row.locator("button[aria-label]").all_text_contents()
                    assert len(labels) == len(counts) == 6
                    w.button(name).press("Enter")
                    expect(breadcrumb).to_have_text(name)
                    expect(w.root.locator(".gl-metrics button > span:first-child")).to_have_text(labels)
                    expect(w.root.locator(".gl-metrics strong")).to_have_text(counts)
                    w.button(f"Merging {count}").press("Enter")
                expect(w.root.locator("nav [aria-current]")).to_have_text("Merge Queues")
                expect(w.field("Project")).to_be_focused()
                expect(w.field("Project")).to_have_value(owner)
                expect(repositories).to_have_text(expected)
                inspect(opener)
                expect(w.field("Project")).to_have_value(owner)
                expect(repositories).to_have_text(expected)
                if folder and name == "Harbor" and width == 1280 and opener is title:
                    w.root.screenshot(path=folder / "merge-queues.png")

    # Cancelling while the owner is unavailable must also return to Harbor.
    title.wait_for()
    home.failure = "overview"
    title.press("Enter")
    expect(w.dialog("Opening project")).to_contain_text("Test connection lost")
    home.failure = ""
    dismiss(title)
    expect(w.field("Project")).to_have_value(second)

    # Nested edits use Portside's project data, including its other cards.
    log.press("Enter")
    w.button("Open card").press("Enter")
    expect(w.dialog("Card PORT-51")).to_contain_text(titles[0])
    w.button("Edit").press("Enter")
    editor = w.dialog("Edit card")
    expect(editor).to_contain_text("Galère adds PORT-")
    expect(editor).to_contain_text(titles[1])
    expect(w.field("Project")).to_have_value(second)
    w.field("Title").fill("Export the dashboard")
    w.button("Save card").press("Enter")
    w.has("Card updated")
    expect(w.dialog("Card PORT-51")).to_contain_text("Export the dashboard")
    dismiss(w.button("Open card"))
    dismiss(log)
    expect(w.field("Project")).to_have_value(second)
    expect(repositories).to_have_text(["portside/example", "portside/manual"])

    log.press("Enter")
    w.button("Current pipeline").press("Enter")
    expect(breadcrumb).to_have_text("Portside")
    expect(w.root.get_by_role("region", name="Pipeline develop")).to_be_visible()
    changed_destinations(w, folder)


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
