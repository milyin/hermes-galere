"""Reproduce the public WebApp screenshots from synthetic data, offline."""

import argparse
import math
import random
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from .browser_engine import add_browser_options, browser_target
from .usability import browser


def example(home, *, extra_repositories=(), label="ready"):
    """Use real scheduling decisions and fictional Worker replies for the gallery."""
    # Short card IDs are visible. Keep them stable when regenerating screenshots.
    ids = random.Random(42)
    home.store.ident = lambda: f"{ids.getrandbits(80):020x}"
    repo = "portside/example"
    url = f"https://github.com/{repo}"
    home.now += 11 * 3600
    start = home.now
    project = home.create(
        name="Portside", repositories=[{"name": repo}, *extra_repositories], slots=2, label=label
    )

    def act(action, **fields):
        return home.service.operator(action, dict(project=project, **fields))

    def advance(minutes):
        for _ in range(minutes):
            home.now += 60
            t = (home.now - start) / 60
            slots = len(home.pending)
            home.metrics.update(
                cpu_percent=round(8 + slots * (27 + 12 * math.sin(t / 6) + 7 * math.sin(t / 2))),
                available_mib=round(12500 - slots * (2300 + 540 * math.sin(t / 19))),
                disk_mib=round(47000 - slots * 3350 - t * 7),
            )
            home.engine.sample()
        home.scheduler(None, True, 1)

    def issue(n, title, priority, requires=None):
        return act(
            "card.create",
            title=title,
            priority=priority,
            links=dict(task=f"{url}/issues/{n}"),
            dependencies=[requires] if requires else [],
        )

    def develop(n, title, minutes, review=None):
        issue(n, title, 6)
        home.engine.dispatch()
        advance(minutes)
        home.finish(links=dict(task=f"{url}/issues/{n}", delivery=f"{url}/pull/{n + 20}"))
        if review:
            home.engine.dispatch()
            advance(review)
            home.finish("approved")
        advance(3)

    for name in ("GitHubManager", "ProjectManager", "Technician", "RepairService"):
        act("profile", role=name)
    home.service.projects.pause(project, False)
    advance(18)
    home.engine.now(project, "plan")
    advance(27)
    home.finish()
    advance(14)
    develop(41, "Remember the selected workspace", 38, 17)
    key_card = issue(42, "Support overlapping key rotation", 5)
    home.engine.dispatch()
    advance(30)
    home.finish(
        "blocked",
        reason="Which keys should be accepted during rotation?",
        links=dict(task=url + "/issues/42", question=url + "/issues/42#issuecomment-81"),
    )
    advance(13)
    develop(43, "Link failed checks to the build log", 32, 26)
    advance(7)
    develop(44, "Add a compact view for recent runs", 46)
    home.engine.dispatch()
    advance(9)
    issue(45, "Sort project activity by date", 7)
    home.engine.dispatch()
    advance(12)
    issue(46, "Document the key rotation procedure", 9, key_card)
    advance(3)
    issue(47, "Export a weekly usage summary", 4)
    advance(2)
    issue(48, "Make the help panel keyboard accessible", 5)
    advance(1)
    assert len(home.pending) == 2


def gallery(w, folder):
    def capture(name, height=900):
        w.page.mouse.move(1, 1)
        w.page.set_viewport_size(dict(width=1280, height=height))
        if name != "setup":
            frame = w.root.locator(".gl-frame")
            full = frame.evaluate("(e)=>e.scrollHeight")
            w.page.set_viewport_size(dict(width=1280, height=max(full, height)))
        w.audit(name)
        w.root.screenshot(path=folder / (name + ".png"))

    w.has("No key")
    capture("prerequisites", 790)
    w.click("Set up GitHub App")
    w.field("App owner").select_option("org")
    w.field("Organization name").fill("portside")
    capture("setup", 1100)
    w.close()
    w.click("Discard changes")
    example(w.home)
    w.click("Refresh")
    w.has("Active")
    capture("overview")
    w.nav("Cards")
    w.page.emulate_media(color_scheme="dark")
    capture("cards")
    w.page.emulate_media(color_scheme="light")
    w.nav("Stats")
    w.has("Machine health · shared")
    capture("stats")
    assert not w.failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_browser_options(parser, required=True)
    parser.add_argument("--output", type=Path, required=True, help="Save the PNG files here")
    args = parser.parse_args()
    target = browser_target(parser, args)
    args.output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        gallery(browser(stack, pw, target, Path(tmp)), args.output)
