"""Check scratch directory events and launch refusals in the shipped WebApp."""

import re
from unittest.mock import patch

from playwright.sync_api import expect

from galere import scheduler, workspace

from .usability import run_browser_tasks


def scenarios(w):
    home = w.home
    root = home.path / "scratch"
    root.mkdir()
    project = home.create(name="Portside", project_scratch_directory=str(root))
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    job = home.engine.now(project, "plan")
    assert job
    home.finish()
    card = home.service.operator(
        "card.create", dict(project=project, title="Collect notes", links={"task": "work:notes"})
    )
    # Exercise both refusal codes before the next dispatch pauses the project.
    device = root.stat().st_dev + 1
    with (
        patch.object(scheduler, "workspace_device", return_value=(root, device)),
        patch.object(scheduler, "disk_free", return_value=100),
    ):
        assert home.engine.reserve_next(project) is None
    home.now += 60
    root.rmdir()
    assert home.engine.reserve_next(project) is None
    home.engine.dispatch()
    assert home.overview()["project"]["paused"]

    # Both kinds of cleanup use the same event IDs. Only the card has a card ID.
    home.service.operator("card.park", dict(project=project, card=card))
    with patch.object(workspace, "_remove", side_effect=PermissionError):
        workspace.clean(home.store)
    workspace.clean(home.store)
    w.click("Refresh")
    w.has("Portside")
    w.nav("Runs")
    w.click("Event journal")
    journal = w.root.locator(".gl-event")
    for subject in ("Card scratch directory", "Scheduled job directory"):
        for outcome in ("cleanup failed", "cleaned"):
            row = journal.filter(has_text=f"{subject} {outcome}")
            expect(row).to_have_count(1)
            if subject.startswith("Card"):
                expect(row).to_contain_text("PORT-local-1 · Collect notes")
    escalation = journal.filter(has_text="Could not release the card scratch directory")
    expect(escalation).to_contain_text("PORT-local-1 · Collect notes")
    expect(w.root).not_to_contain_text(card)
    expect(journal.filter(has_text="Project paused")).to_contain_text("Check the project scratch directory")
    expect(journal.filter(has_text=re.compile("workspace", re.I))).to_have_count(0)
    w.audit("scratch-cleanup")
    w.click("Filter")
    w.field("Filter activity").fill("card scratch directory")
    w.click("Done")
    expect(journal).to_have_count(3)

    w.nav("Stats")
    blocks = w.root.locator(".gl-block.refusal")
    expect(blocks).to_have_count(2)
    reasons = [
        ("Low free space on the project scratch disk", "Free space on the project scratch disk"),
        ("Project scratch directory unavailable", "Check the project scratch directory"),
    ]
    for label, _ in reasons:
        expect(w.root.locator(f'.gl-block.refusal[title*="{label}"]')).to_have_count(1)
    w.click("Events")
    for label, guidance in reasons:
        w.root.get_by_role(
            "button", name=re.compile("Inspect PORT-local-1 · Collect notes .*" + guidance)
        ).click()
        dialog = w.dialog("Launch refused")
        expect(dialog).to_contain_text(guidance)
        expect(dialog.locator(".gl-pairs")).to_contain_text(label)
        expect(dialog).not_to_contain_text(re.compile("workspace", re.I))
        if label.startswith("Low"):
            expect(dialog).to_contain_text("100")
            expect(dialog).to_contain_text("2048")
            w.audit("scratch-refusal")
        w.close()


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
