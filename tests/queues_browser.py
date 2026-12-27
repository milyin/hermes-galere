"""Inspect a shared merge queue, its run, card, and pause controls offline."""

import random

from galere.store import encode

from .fake import queued_delivery
from .usability import run_browser_tasks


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
    if folder:
        w.root.screenshot(path=folder / "merge-queues.png")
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
    w.tab("Merge Queues")
    w.contains("Running UI checks")
    assert not w.field("Project").count()
    for width in [668, 360]:
        w.page.set_viewport_size(dict(width=width, height=820))
        w.audit(f"merge-queues-{width}")

    w.page.set_viewport_size(dict(width=1280, height=860))
    second = home.create(name="Harbor", resources=[{"type": "github_repository", "name": "portside/example"}])
    w.click("Refresh")
    w.nav("Merge Queues")
    w.contains("Shared by ")
    w.field("Project").select_option(second)
    w.contains("Running UI checks")
    assert not w.button("Pause queue for portside/docs main").count()
    w.click("Pause queue for portside/example main")
    w.dialog("Pause shared queue").wait_for()
    w.contains("This affects Portside, Harbor")
    w.click("Pause shared queue")
    w.contains("Queue paused")
    w.click("Resume queue for portside/example main")
    w.click("Resume shared queue")
    w.button("Pause queue for portside/example main").wait_for()
    w.audit("merge-queues-shared")


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
