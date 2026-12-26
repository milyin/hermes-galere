"""Copy a real card command and exercise the CLI hold while its WebApp is open."""

import json
import shlex
import sys
from argparse import ArgumentParser
from unittest.mock import patch

from playwright.sync_api import expect

from galere import terminal, workspace

from .test_github import key
from .usability import run_browser_tasks


def manual_models(w):
    def save():
        w.click("Apply to draft")
        w.click("Save changes")
        expect(w.button("Save changes")).to_have_count(0)
        return w.home.overview()["project"]["config"]["workers"]["Architect"]

    # A paused project can be prepared before the target account is available.
    w.click("Edit Architect")
    w.field("Model").fill("provider-model")
    w.field("Reasoning").select_option("xhigh")
    save()
    w.click("Edit Developer")
    w.click("Load Codex models")
    w.contains("Default · fixture-model")
    w.click("Cancel")

    w.click("Edit Architect")
    w.contains("Saved list · 2 models")
    expect(w.field("Model").locator("option:checked")).to_have_text("provider-model (not listed)")
    w.field("Role prompt").fill("Review project priorities.")
    expect(w.button("Apply to draft")).to_be_enabled()
    w.home.login = False
    w.click("Check models again")
    w.contains("codex login")
    w.contains("Saved list · 2 models")
    saved = save()
    assert saved["prompt"] == "Review project priorities."
    assert saved["model"] == "provider-model" and saved["effort"] == "xhigh"

    w.click("Edit Architect")
    w.click("Enter model ID")
    expect(w.field("Model")).to_have_value("provider-model")
    expect(w.field("Reasoning")).to_have_value("xhigh")
    w.field("Model").fill("another-provider-model")
    w.click("Choose from list")
    expect(w.field("Model")).to_have_value("another-provider-model")
    expect(w.field("Reasoning")).to_have_value("xhigh")
    w.click("Enter model ID")
    w.field("Model").fill("fast-codex")
    w.click("Check models again")
    w.contains("codex login")
    w.contains("Saved list · 2 models")
    expect(w.field("Model")).to_be_editable()
    expect(w.field("Reasoning")).to_have_value("xhigh")
    w.audit("manual-model-after-failed-refresh")
    saved = save()
    assert saved["model"] == "fast-codex" and saved["effort"] == "xhigh"

    w.home.login = True
    w.click("Edit Architect")
    w.contains("Saved list · 2 models")
    expect(w.field("Reasoning").locator("option:checked")).to_have_text("xhigh (not listed)")
    expect(w.button("Apply to draft")).to_be_enabled()
    w.field("Model").select_option("fixture-model")
    expect(w.field("Reasoning")).to_have_value("high")
    save()


def scenarios(w):
    home = w.home
    app = home.service
    home.secret = json.dumps({"1": key()[1]})
    home.tools.update(copilot=True, codex=False)
    w.click("Check again")
    expect(w.button("Connect a project")).to_be_enabled()
    w.click("Connect a project")
    w.field("Repository").fill("demo/project")
    w.field("Operator account").fill("operator")
    w.click("Verify access")
    w.contains("Copilot will run each")
    w.audit("copilot-only")
    w.click("Back")
    w.click("Cancel")
    w.click("Discard changes")
    home.tools["codex"] = True
    w.click("Check again")
    expect(w.button("Connect a project")).to_be_enabled()
    w.click("Connect a project")
    w.field("Repository").fill("demo/project")
    w.field("Operator account").fill("operator")
    w.click("Verify access")
    expect(w.field("Developer CLI")).to_have_value("codex")
    w.field("Reviewer CLI").select_option("copilot")
    w.audit("mixed-team")
    w.click("Create project")
    w.contains("Codex and Copilot can run commands")
    w.click("Keep paused")
    project = home.overview()["project"]["id"]
    w.nav("Team")
    w.contains("Reviewer · Copilot")
    w.click("Edit Reviewer")
    expect(w.field("Harness")).to_have_value("copilot")
    home.copilot_login = False
    w.click("Load Copilot models")
    w.contains("copilot login")
    home.copilot_login = True
    w.click("Load Copilot models")
    w.contains("2 models available")
    w.field("Model").select_option("simple-model")
    expect(w.field("Reasoning")).to_have_value("none")
    w.field("Model").select_option("fixture-copilot")
    w.field("Reasoning").select_option("max")
    w.field("Harness").select_option("codex")
    expect(w.field("Model")).to_have_value("")
    expect(w.field("Reasoning")).to_have_value("high")
    w.field("Model").fill("unavailable")
    w.click("Load Codex models")
    w.contains("Default · fixture-model")
    w.contains("This model is unavailable")
    expect(w.button("Apply to draft")).to_be_disabled()
    w.field("Model").select_option("fast-codex")
    expect(w.field("Reasoning")).to_have_value("low")
    expect(w.button("Apply to draft")).to_be_enabled()
    w.audit("codex-models")
    home.tools["ollama"] = True
    w.field("Harness").select_option("ollama")
    w.click("Load Ollama models")
    w.contains("Default · qwen2.5-coder:7b")
    w.field("Model").select_option("example:3b")
    expect(w.root.get_by_label("Reasoning", exact=True)).to_have_count(0)
    shell = w.root.get_by_role("checkbox", name="Allow shell commands")
    expect(shell).not_to_be_checked()
    shell.check()
    w.contains("publish to GitHub without asking")
    w.audit("ollama-models")
    checks = home.actions.count("check_tools")
    w.field("Harness").select_option("codex")
    w.contains("Saved list · 2 models available. Default · fixture-model")
    expect(shell).to_have_count(0)
    w.field("Harness").select_option("ollama")
    w.contains("Saved list · 2 models available. Default · qwen2.5-coder:7b")
    assert home.actions.count("check_tools") == checks
    expect(shell).not_to_be_checked()
    w.click("Enter model ID")
    expect(w.field("Model")).to_have_value("example:3b")
    w.field("Model").fill("custom:7b")
    expect(w.root.get_by_label("Reasoning", exact=True)).to_have_count(0)
    w.click("Choose from list")
    expect(w.field("Model")).to_have_value("custom:7b")
    expect(w.button("Apply to draft")).to_be_enabled()
    w.field("Model").select_option("example:3b")
    w.click("Check models again")
    w.has("2 models available. Default · qwen2.5-coder:7b")
    assert home.actions.count("check_tools") == checks + 1
    expect(shell).not_to_be_checked()
    w.field("Harness").select_option("copilot")
    expect(w.field("Model")).to_have_value("fixture-copilot")
    expect(w.field("Reasoning")).to_have_value("max")
    w.contains("Saved list · 2 models")
    w.click("Apply to draft")
    w.tab("workflow.yaml")
    raw = w.root.get_by_role("textbox", name="workflow.yaml", exact=True).input_value()
    assert "harness: copilot" in raw and "harness: codex" in raw
    w.click("Save changes")
    expect(w.button("Save changes")).to_have_count(0)
    assert home.overview()["project"]["config"]["workers"]["Reviewer"]["effort"] == "max"
    w.tab("Team")
    checks = home.actions.count("check_tools")
    w.click("Edit Developer")
    w.contains("Saved list · 2 models available. Default · fixture-model")
    w.click("Cancel")
    w.click("Edit Reviewer")
    w.contains("Saved list · 2 models available. Default · fixture-copilot")
    expect(w.field("Reasoning")).to_have_value("max")
    assert home.actions.count("check_tools") == checks
    w.audit("copilot-models")
    home.copilot_login = False
    w.click("Check models again")
    w.contains("copilot login")
    w.contains("Saved list · 2 models")
    home.copilot_login = True
    w.click("Check models again")
    w.has("2 models available. Default · fixture-copilot")
    assert home.actions.count("check_tools") == checks + 2
    w.field("Harness").select_option("codex")
    w.contains("Saved list · 2 models available. Default · fixture-model")
    w.click("Check models again")
    w.has("2 models available. Default · fixture-model")
    assert home.actions.count("check_tools") == checks + 3
    home.versions["ollama"] = "0.40.26"
    w.field("Harness").select_option("ollama")
    expect(w.button("Load Ollama models")).to_be_enabled()
    expect(shell).not_to_be_checked()
    expect(w.root.get_by_label("Reasoning", exact=True)).to_have_count(0)
    home.versions["codex"] = "0.181.0"
    w.field("Harness").select_option("codex")
    expect(w.button("Load Codex models")).to_be_enabled()
    expect(w.field("Model")).to_be_editable()
    w.field("Harness").select_option("copilot")
    w.contains("Saved list · 2 models available. Default · fixture-copilot")
    w.click("Cancel")
    home.versions["copilot"] = "1.0.130"
    w.click("Edit Reviewer")
    expect(w.button("Load Copilot models")).to_be_enabled()
    expect(w.field("Reasoning")).to_have_value("max")
    w.click("Cancel")
    manual_models(w)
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
    card_name = details()["card"]["name"]
    expected = {session["worker"]: session["thread"] for session in details()["sessions"]}

    w.click("Refresh")
    w.nav("Cards")
    w.click("Open card Explain the result")
    w.click("Sessions and runs ↓")
    region = w.root.get_by_role("region", name="Sessions and runs", exact=True)
    expect(region).to_be_focused()
    expect(w.button("Copy command for Developer")).to_be_in_viewport()
    for name, tool in (("Developer", "Codex"), ("Reviewer", "Copilot")):
        expect(w.field(tool + " command for " + name)).to_have_text(
            f"hermes galere-session {name} {card_name} --take"
        )
    w.page.evaluate("""() => Object.defineProperty(navigator, "clipboard", {configurable:true,
        value:{writeText: async t => { window.copiedCommand = t }} }) && true""")
    w.click("Copy command for Developer")
    w.contains("Copied. Paste")
    copied = w.page.evaluate("window.copiedCommand")
    assert copied == f"hermes galere-session Developer {card_name} --take"
    assert not details()["card"]["hold"]
    w.audit("card-commands")

    w.page.set_viewport_size(dict(width=360, height=740))
    w.click("Sessions and runs ↓")
    w.page.evaluate(
        """() => { navigator.clipboard.writeText = async () => { throw Error("Clipboard unavailable") } }"""
    )
    w.click("Copy command for Reviewer")
    w.contains("Command selected.")
    field = w.field("Copilot command for Reviewer")
    expect(field).to_be_focused()
    assert w.page.evaluate("window.getSelection().toString()") == (
        f"hermes galere-session Reviewer {card_name} --take"
    )
    w.audit("clipboard-fallback-phone")
    w.page.set_viewport_size(dict(width=1280, height=860))
    region.get_by_role("button", name="View session · Developer").click()
    session = w.root.get_by_role("dialog").filter(has=w.page.locator(".gl-transcript"))
    expect(session.get_by_label("Codex command for Developer")).to_have_text(copied)
    expect(session.get_by_label("Copilot command for Reviewer")).to_have_count(0)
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

    checkout = home.store.root / "work/cards" / card / "Developer/demo--project"
    checkout.mkdir(parents=True)
    (checkout / "new.py").write_text("local source")
    expect(w.root.get_by_role("combobox", name="Return to step")).to_have_count(0)
    w.click("Restart card")
    start = w.field("Starting step")
    expect(start).to_have_value("")
    expect(start.locator("option:checked")).to_have_text("develop · Developer (default)")
    expect(start.locator("option[value=merge], option[value=close]")).to_have_count(0)
    start.select_option("review")
    w.audit("restart-step")
    w.click("Cancel")
    assert details()["card"]["generation"] == 1
    w.click("Restart card")
    expect(start).to_have_value("")
    start.select_option("review")
    w.contains("including clean checkouts")
    w.click("Restart card")
    w.contains("Cleanup pending")
    restarted = details()
    assert restarted["card"]["node"] == "review" and restarted["card"]["generation"] == 2
    assert not restarted["sessions"] and not restarted["card"]["snapshot"]
    workspace.clean(home.store)
    w.root.get_by_text("Card scratch directories saved on restart (1)", exact=True).click()
    saved = w.root.locator("details[open]").filter(has_text="Card scratch directories saved on restart")
    expect(saved).to_contain_text(card + ".restart-1")
    expect(saved).to_contain_text("Developer (demo/project)")
    w.audit("restart-recovery")
    w.close()
    w.nav("Runs")
    w.tab("Event journal")
    recovery = w.root.locator(".gl-event").filter(has_text="Card scratch directory saved on restart")
    expect(recovery).to_contain_text(card_name)
    expect(w.root).not_to_contain_text(card)
    w.audit("restart-journal")

    app.operator("card.delete", dict(project=project, card=card_name))
    w.click("Refresh")
    expect(recovery).to_contain_text("Previous card")
    w.tab("Runs and skips")
    history = w.root.locator(".gl-history-table tbody tr")
    expect(history.first).to_contain_text(card_name)
    expect(w.root).not_to_contain_text(card)
    w.click("View run")
    session.get_by_text("Run events", exact=True).click()
    archived = session.locator(".gl-event")
    expect(archived.first).to_contain_text("Previous card")
    for event in archived.all():
        expect(event).to_contain_text(card_name)
        expect(event).not_to_contain_text(card)
    w.audit("archived-run-events")


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
