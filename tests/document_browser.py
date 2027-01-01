"""Edit the same two Git files through forms and YAML, then replay an installation template upgrade."""

import json
import re
from unittest.mock import patch

from playwright.sync_api import expect
from ruamel.yaml import YAML

from galere import documents, updates
from galere.projects import History

from .test_github import key
from .usability import run_browser_tasks


def textbox(w, name):
    return w.root.get_by_role("textbox", name=name + ".yaml", exact=True)


def save(w):
    w.click("Save changes")
    w.has("Saved to project Git")
    expect(w.button("Save changes")).to_have_count(0)


def workflow(w, history):
    w.nav("Workflow")
    expect(w.root.get_by_role("tablist", name="Workflow").get_by_role("tab")).to_have_text(
        ["Team", "Operations", "Pipelines", "Schedules", "Instructions", "workflow.yaml"]
    )
    original = history.files()
    assert original["workflow"] == documents.installed("workflow")
    w.tab("workflow.yaml")
    area = textbox(w, "workflow")
    expect(area).to_have_value(original["workflow"])
    w.field("Wrap long lines").check()
    expect(area).to_have_attribute("wrap", "soft")
    w.field("Go to section").select_option(label="schedules")
    assert area.evaluate("e=> e.value.slice(e.selectionStart,e.selectionEnd)") == "schedules:"
    w.field("Wrap long lines").uncheck()
    expect(area).to_have_attribute("wrap", "off")
    w.page.evaluate("""() => Object.defineProperty(navigator, "clipboard", {
        configurable:true, value:{writeText:async text => {window.copiedText=text}}
    }) && true""")
    w.click("Copy YAML")
    w.has("Copied workflow.yaml")
    assert w.page.evaluate("window.copiedText") == original["workflow"]
    w.page.evaluate("() => delete navigator.clipboard")
    expect(w.button("Save changes")).to_have_count(0)
    w.tab("Team")
    expect(w.button("Save changes")).to_have_count(0)
    w.field("Instructions for").select_option("ProjectManager")
    w.field("Base prompt").fill("Help maintain our local workflow.")
    w.field("Template").select_option("staff_mention")
    w.field("Conditional prompt").fill("Read and reply on topic {{topic}}.")
    w.field("Template").select_option("ollama_after_tool")
    w.field("Conditional prompt").fill("Summarize the checklist. {{reply}} Task · {{task}}")
    w.field("Template").select_option("reply_status")
    w.field("Conditional prompt").fill("Select one result from {{choices}}.")
    w.field("Template").select_option("quiet_host")
    w.field("Conditional prompt").fill("Our lab limits · {{example}}")
    w.click("Edit Developer")
    w.field("Role prompt").fill("Preserve compatibility across releases.")
    w.click("Apply to draft")
    w.tab("Operations")
    w.click("Operation develop Developer")
    w.field("Operation prompt").fill("Check the migration. {{choices}}")
    w.click("Preview prompt")
    expect(w.root.locator(".gl-preview pre")).to_contain_text('Our lab limits · {"max_busy_cpus":1')
    w.click("Hide preview")
    w.tab("workflow.yaml")
    text = area.input_value()
    assert "Read and reply on topic {{topic}}." in text
    assert "Our lab limits · {{example}}" in text
    assert "Summarize the checklist. {{reply}} Task · {{task}}" in text
    assert "Select one result from {{choices}}." in text
    assert "Help maintain our local workflow." in text
    assert "Preserve compatibility" in text and "Check the migration." in text
    workflow_fields = YAML(typ="safe").load(text)
    assert {"operator", "apps"}.isdisjoint(workflow_fields)
    assert "{{operator}}" in workflow_fields["prompt_templates"]["operator"]
    w.audit("workflow-yaml")
    area.fill(text + "loop_limit: 2\n")
    w.click("Validate")
    w.contains("Duplicate key")
    line = w.root.get_by_role("button", name=re.compile("^Go to line "))
    line.click()
    expect(area).to_be_focused()
    assert area.evaluate("e=> e.value.slice(e.selectionStart,e.selectionEnd)") == "loop_limit: 2"
    assert history.files() == original
    edited = "# Site policy\n" + text.replace("Check the migration.", "Inspect both versions.")
    area.fill(edited)
    w.click("Validate")
    w.contains("Both files are valid.")
    w.click("Compare")
    w.contains("+# Site policy")
    w.audit("compare")
    w.click("Close comparison")
    # The Hermes application can keep a notification open in the bottom-right.
    # Check every persistent editing action remains a real pointer target.
    w.page.evaluate("""() => {
        const panel=document.createElement("aside")
        panel.id="fixture-toast"
        panel.style="position:fixed;bottom:0;right:0;width:400px;height:110px;z-index:500"
        document.body.appendChild(panel)
    }""")
    for action in ("Save changes", "Discard", "Undo"):
        w.button(action).click(trial=True)
    w.page.locator("#fixture-toast").evaluate("(e)=>e.remove()")
    w.tab("Operations")
    expect(w.field("Operation prompt")).to_have_value("Inspect both versions. {{choices}}")
    w.field("Prompt for ready").fill("Publish a test report for the entire change.")
    w.click("Undo")
    expect(w.field("Prompt for ready")).not_to_have_value("Publish a test report for the entire change.")
    w.click("Undo")
    expect(area).to_have_value(text + "loop_limit: 2\n")
    w.click("Redo")
    expect(w.field("Operation prompt")).to_have_value("Inspect both versions. {{choices}}")
    w.tab("workflow.yaml")
    expect(area).to_have_value(edited)
    w.click("Redo")
    expect(w.field("Prompt for ready")).to_have_value("Publish a test report for the entire change.")
    w.tab("workflow.yaml")
    expected = area.input_value()
    assert expected.startswith("# Site policy\n") and "Publish a test report" in expected
    assert history.files() == original
    save(w)
    expect(area).to_have_value(expected)
    assert history.files() == {**original, "workflow": expected}
    w.click("Merge")
    w.has("This draft already includes the installed template.")
    w.tab("Team")
    expect(w.button("Save changes")).to_have_count(0)
    w.field("Instructions for").select_option("ProjectManager")
    expect(w.field("Base prompt")).to_have_value("Help maintain our local workflow.")
    w.field("Template").select_option("ollama_after_tool")
    expect(w.field("Conditional prompt")).to_have_value("Summarize the checklist. {{reply}} Task · {{task}}")
    w.field("Template").select_option("reply_status")
    expect(w.field("Conditional prompt")).to_have_value("Select one result from {{choices}}.")
    w.field("Template").select_option("quiet_host")
    expect(w.field("Conditional prompt")).to_have_value("Our lab limits · {{example}}")
    w.click("Edit Developer")
    expect(w.field("Role prompt")).to_have_value("Preserve compatibility across releases.")
    w.click("Cancel")


def repeat_saves(w, history):
    # A pipeline rename is metadata for one commit only. A second save
    # must work without resubmitting the old name from the graph.
    w.tab("Pipelines")
    w.click("Rename pipeline develop")
    w.field("Pipeline name").fill("ship")
    w.click("Done")
    w.tab("workflow.yaml")
    area = textbox(w, "workflow")
    renamed = area.input_value()
    assert "default_pipeline: ship" in renamed
    save(w)
    assert history.files()["workflow"] == renamed
    area.fill(renamed + "# Changed after the rename\n")
    save(w)
    saved = history.files()["workflow"]
    assert saved.endswith("# Changed after the rename\n")
    # Discard a form change by reverting the raw text to the saved revision.
    w.tab("Pipelines")
    w.click("Defaults & limits")
    w.field("Maximum visits to the same Worker step").fill("9")
    w.tab("workflow.yaml")
    assert "loop_limit: 9" in area.input_value()
    area.fill(saved)
    expect(w.button("Save changes")).to_be_disabled()
    w.tab("Pipelines")
    w.click("Defaults & limits")
    expect(w.field("Maximum visits to the same Worker step")).to_have_value("3")
    assert history.files()["workflow"] == saved


def merge(w, history):
    original = history.files()
    old = history.files(templates=True)
    templates = {
        "project": old["project"].replace("slots: 1", "slots: 3"),
        "workflow": old["workflow"]
        .replace("loop_limit: 3", "loop_limit: 6")
        .replace("You are a project Worker.", "Read project policy first."),
    }
    # Installing a new build reloads the WebApp. Start from the saved Git revision.
    w.nav("Overview")
    with patch.object(documents, "installed", templates.__getitem__):
        w.nav("Updates")
        w.has("Review project.yaml")
        w.has("Review workflow.yaml")
        w.root.get_by_text("Prompts and definitions that differ", exact=False).click()
        w.has("base prompts → common")
        assert history.files() == original and history.files(templates=True) == old
        w.nav("Workflow")
        w.contains("base prompts → common")
        w.click("Review workflow update")
        w.has("Template update available")
        w.click("Merge")
        area = textbox(w, "workflow")
        expected = (
            original["workflow"]
            .replace("loop_limit: 3", "loop_limit: 6")
            .replace("You are a project Worker.", "Read project policy first.")
        )
        expect(area).to_have_value(expected)
        assert history.files() == original
        w.click("Undo merge")
        expect(area).to_have_value(original["workflow"])
        w.click("Merge")
        w.tab("Pipelines")
        w.click("Defaults & limits")
        expect(w.field("Maximum visits to the same Worker step")).to_have_value("6")
        save(w)
        assert history.files(templates=True) == {**old, "workflow": templates["workflow"]}
        assert history.files() == {**original, "workflow": expected}

        w.nav("Project")
        expect(w.root.get_by_role("tablist", name="Project", exact=True).get_by_role("tab")).to_have_text(
            ["General", "GitHub access", "Backup", "project.yaml"]
        )
        w.field("Worker slots").fill("2")
        folder = str(w.home.path)
        scratch = w.field("Project scratch directory")
        scratch.fill("relative")
        w.contains("Enter an absolute project scratch directory")
        expect(w.button("Save changes")).to_be_disabled()
        scratch.fill(str(w.home.path / "missing"))
        w.contains("mounted and accessible")
        scratch.fill(folder)
        expect(scratch).not_to_have_attribute("aria-invalid", "true")
        w.tab("project.yaml")
        area = textbox(w, "project")
        mine = original["project"].replace("slots: 1", "slots: 2")
        mine = mine.replace("project_scratch_directory: ''", f"project_scratch_directory: '{folder}'")
        expect(area).to_have_value(mine)
        w.click("Merge")
        w.has("Resolve every conflict before saving")
        conflict = area.input_value()
        assert "<<<<<<< Project\nslots: 2\n=======\nslots: 3\n>>>>>>> Installed Galère" in conflict
        expect(w.button("Save changes")).to_be_disabled()
        w.tab("General")
        w.contains("Resolve every merge conflict")
        expect(area).to_have_value(conflict)
        w.audit("conflict")
        w.page.set_viewport_size(dict(width=320, height=700))
        w.page.emulate_media(color_scheme="dark", reduced_motion="reduce")
        w.audit("conflict-phone")
        w.page.set_viewport_size(dict(width=1280, height=860))
        w.click("Accept ours")
        expect(area).to_have_value(mine)
        w.click("Undo")
        expect(area).to_have_value(conflict)
        w.click("Accept theirs")
        expect(area).to_have_value(mine.replace("slots: 2", "slots: 3"))
        w.click("Undo")
        w.click("Ask Repair Service")
        w.dialog("Ask Repair Service").wait_for()
        w.click("Ask Repair Service")
        w.contains("Waiting for Repair Service")
        assert len(w.home.pending) == 1
        run = w.home.finish(reason="Allow four concurrent Workers.", resolutions=["slots: 4"])
        assert run["worker"] == "RepairService"
        w.has("Proposal ready for review")
        w.has("Allow four concurrent Workers.")
        w.audit("proposal")
        w.click("Use proposal in draft")
        expected_project = mine.replace("slots: 2", "slots: 4")
        expect(area).to_have_value(expected_project)
        assert history.files()["project"] == original["project"]
        assert history.files(templates=True)["project"] == old["project"]
        w.tab("General")
        expect(w.field("Worker slots")).to_have_value("4")
        expect(w.field("Project scratch directory")).to_have_value(folder)
        save(w)
        assert history.files() == {"project": expected_project, "workflow": expected}
        assert history.files(templates=True) == templates
        w.tab("project.yaml")
        w.has("Current template")
        expect(area).to_have_value(expected_project)


def reuse(w, old):
    w.home.secret = json.dumps({"1": key()[1]})
    w.nav("Project")
    w.click("Connect a project")
    dialog = w.dialog("Connect a project")
    dialog.get_by_label("Repository", exact=True).fill("demo/project")
    dialog.get_by_label("Operator account", exact=True).fill("operator")
    w.field("Project name (optional)").fill("Custom workflow")
    w.click("Verify access")
    w.has("Access verified")
    w.field("Use an existing workflow.yaml").check()
    expect(w.button("Create project")).to_be_disabled()
    w.field("Workflow YAML").fill("version: 1\noperator: other")
    w.click("Validate workflow")
    w.contains("Unknown setting")
    expect(w.button("Create project")).to_be_disabled()
    assert len(w.home.overview()["projects"]) == 1
    text = old.files()["workflow"]
    with w.page.expect_file_chooser() as picker:
        w.click("Choose workflow.yaml")
    picker.value.set_files(dict(name="local.yaml", mimeType="application/yaml", buffer=text.encode()))
    expect(w.field("Workflow YAML")).to_have_value(text)
    w.click("Validate workflow")
    w.has("Valid workflow")
    w.contains("Default pipeline ship")
    w.audit("initial-workflow")
    w.field("Workflow YAML").fill(text + "# new note\n")
    expect(w.button("Create project")).to_be_disabled()
    w.field("Workflow YAML").fill(text)
    w.click("Validate workflow")
    w.has("Valid workflow")
    w.click("Create project")
    w.has("Project created")
    w.click("Keep paused")
    w.has("Custom workflow")
    w.nav("workflow.yaml")
    expect(textbox(w, "workflow")).to_have_value(text)
    projects = w.home.overview()["projects"]
    assert len(projects) == 2
    new = next(p for p in projects if p["id"] != old.id)
    assert new["paused"]
    target = History(w.home.store, new["id"])
    assert target.files()["workflow"] == text
    assert target.document()["slots"] == 1 and old.document()["slots"] == 4
    assert target.document()["name"] == "Custom workflow"
    assert target.document()["operator"] == "operator"
    assert "local.yaml" not in target.files()["project"]

    w.nav("Updates")
    w.has("Template bases current")
    w.has("Review project.yaml")
    w.has("Review workflow.yaml")
    w.page.set_viewport_size(dict(width=320, height=700))
    w.audit("project-updates-phone")
    w.page.set_viewport_size(dict(width=1280, height=860))
    w.click("Open project.yaml for " + old.document()["name"])
    expect(textbox(w, "project")).to_have_value(old.files()["project"])
    w.nav("Updates")
    w.click("Open workflow.yaml for Custom workflow")
    expect(textbox(w, "workflow")).to_have_value(text)
    w.has("Current template")


def update_controls(w):
    w.nav("Updates")
    w.has("No projects connected.")
    with patch.object(updates, "check", return_value=dict(status="current", current="a" * 40)):
        w.click("Check for updates")
        w.has("Up to date")
        expect(w.button("Update Galère")).to_have_count(0)
    offer = dict(current="a" * 40, latest="b" * 40)
    with (
        patch.object(updates, "check", return_value=dict(status="available", **offer)),
        patch.object(updates, "install", return_value=dict(revision=offer["latest"])) as install,
    ):
        w.click("Check for updates")
        w.click("Update Galère")
        w.click("Cancel")
        install.assert_not_called()
        w.audit("update-offer")
        w.click("Update Galère")
        w.dialog("Update Galère").get_by_role("button", name="Update Galère").click()
        w.contains("Update installed")
        install.assert_called_once_with(w.home.store, offer)
        expect(w.button("Update Galère")).to_have_count(0)


def scenarios(w):
    home = w.home
    update_controls(w)
    w.nav("Services")
    w.click("Edit Technician")
    w.contains("Shared across every project")
    w.click("Cancel")
    w.nav("Projects")
    project = home.create(name="Test configuration")
    home.scheduler(None, True, 1)
    home.provision(None, "RepairService", "")
    history = History(home.store, project)
    w.click("Refresh")
    w.has("Test configuration")
    expect(w.root.locator(".gl-nav button")).to_have_text(
        ["Projects", "Cards", "Merge Queues", "Stats", "Forum", "Settings"]
    )
    expect(w.root.locator("nav")).to_have_count(1)
    workflow(w, history)
    repeat_saves(w, history)
    merge(w, history)
    w.nav("Runs")
    expect(w.root.get_by_role("tab")).to_have_text(
        ["Timeline", "Events", "Usage", "Replies", "Runs and skips", "Event journal"]
    )
    w.click("Filter")
    w.field("Trigger").select_option("template")
    w.click("Done")
    w.contains("Template merge")
    w.contains("Repair Service")
    w.audit("template-run")
    w.click("View run")
    w.audit("repair-log")
    w.close()
    reuse(w, history)


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
