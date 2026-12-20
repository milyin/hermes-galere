"""Copy a real card command and exercise the CLI hold while its WebApp is open."""

import shlex
import sys
from argparse import ArgumentParser
from unittest.mock import patch

from playwright.sync_api import expect

from galere import terminal

from .usability import run_browser_tasks


def scenarios(w):
    home = w.home
    app = home.service
    project = home.create()
    app.projects.pause(project, False)
    home.scheduler(None, True, 1)
    card = app.operator(
        "card.create", dict(project=project, title="Explain the result", links={"task": "work:t"})
    )

    def details():
        return app.read("detail", {"card": card})

    home.engine.sample()
    for status in ("ready", "accept"):
        home.engine.dispatch()
        home.finish(status)
    expected = {session["worker"]: session["thread"] for session in details()["sessions"]}

    w.click("Refresh")
    w.nav("Cards")
    w.click("Open card Explain the result")
    w.click("Sessions and runs ↓")
    region = w.root.get_by_role("region", name="Sessions and runs", exact=True)
    expect(region).to_be_focused()
    expect(w.button("Copy command for Developer")).to_be_in_viewport()
    for name in ("Developer", "Reviewer"):
        expect(w.field("Codex command for " + name)).to_have_text(
            f"hermes galere-session {name} {card} --take"
        )
    w.page.evaluate("""() => Object.defineProperty(navigator, "clipboard", {configurable:true,
        value:{writeText: async t => { window.copiedCommand = t }} }) && true""")
    w.click("Copy command for Developer")
    w.contains("Copied. Paste")
    copied = w.page.evaluate("window.copiedCommand")
    assert copied == f"hermes galere-session Developer {card} --take"
    assert not details()["card"]["hold"]
    w.audit("card-commands")

    w.page.set_viewport_size(dict(width=360, height=740))
    w.click("Sessions and runs ↓")
    w.page.evaluate(
        """() => { navigator.clipboard.writeText = async () => { throw Error("Clipboard unavailable") } }"""
    )
    w.click("Copy command for Reviewer")
    w.contains("Command selected.")
    field = w.field("Codex command for Reviewer")
    expect(field).to_be_focused()
    assert w.page.evaluate("window.getSelection().toString()") == (
        f"hermes galere-session Reviewer {card} --take"
    )
    w.audit("clipboard-fallback-phone")
    w.page.set_viewport_size(dict(width=1280, height=860))
    region.get_by_role("button", name="View session · Developer").click()
    session = w.root.get_by_role("dialog").filter(has=w.page.locator(".gl-transcript"))
    expect(session.get_by_label("Codex command for Developer")).to_have_text(copied)
    expect(session.get_by_label("Codex command for Reviewer")).to_have_count(0)
    w.audit("session-command")
    w.close()
    assert not details()["card"]["hold"] and not details()["queued"]

    def interact(store, reference, thread, descriptors):
        assert reference["worker"] == "Developer" and thread == expected["Developer"]
        expect(region).to_contain_text("Terminal in control", timeout=8500)
        expect(region.locator(".gl-terminal code")).to_have_count(0)
        for action in ("Return to workflow", "Delete", "Restart card", "Park"):
            expect(w.button(action)).to_be_disabled()
        region.get_by_role("button", name="View session · Reviewer").click()
        expect(session).to_contain_text("Developer · Terminal in control")
        expect(session.get_by_role("button", name="Queue message")).to_have_count(0)
        expect(session.get_by_role("button", name="Return to workflow")).to_have_count(0)
        w.audit("terminal-active")
        w.close()
        return 0

    parser = ArgumentParser()
    terminal.session_parser(parser)
    with (
        patch.object(sys.stdin, "isatty", return_value=True),
        patch.object(sys.stdout, "isatty", return_value=True),
        patch.object(terminal.shutil, "which", return_value="codex"),
        patch.object(terminal, "_interactive", interact),
    ):
        terminal.session_command(parser.parse_args(shlex.split(copied)[2:]))
    expect(w.button("Return to workflow")).to_be_enabled(timeout=8500)
    assert details()["card"]["hold"] == "controlled"
    w.click("Return to workflow")
    w.has("Take control")
    assert not details()["card"]["hold"] and len(details()["runs"]) == 2


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
