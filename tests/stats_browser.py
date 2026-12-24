"""Check the Stats timeline against real card, schedule and Staff runs."""

import re

from playwright.sync_api import expect

from .fake import Forge
from .usability import run_browser_tasks


def scenarios(w):
    home = w.home
    home.service.github = Forge(lambda *args, **kw: None)
    project = home.create(name="Portside", slots=2)
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    home.provision(None, "GitHubManager", project)
    card = home.service.operator(
        "card.create", dict(project=project, title="Collect notes", links={"task": "work:notes"})
    )
    home.metrics["disk_mib"] = 45
    assert not home.engine.now(project, "plan")
    home.metrics["disk_mib"] = 65536
    home.engine.dispatch()
    folder = home.store.root / "work/cards" / card / "Developer"
    folder.mkdir(parents=True)
    (folder / "test").write_bytes(b"x" * 1024 * 1024)
    home.now += 120
    plan = home.engine.now(project, "plan")
    assert plan and home.engine.now(project, "intake")
    home.metrics["workspace_disks"] = {"7": dict(free_mib=512, projects=[project])}
    home.engine.sample(quotas={"codex": {"primary": {"remaining": 85, "minutes": 300}}})
    home.now += 60
    assert not home.engine.now(project, "plan")
    home.finish()
    home.engine.dispatch()  # Reviewer reuses the Developer's slot at the same instant.
    home.now += 180
    assert [r["worker"] for r in home.pending] == ["Architect", "GitHubManager", "Reviewer"]
    w.click("Refresh")
    w.has("Portside")
    w.nav("Stats")
    w.field("Interval").select_option("900")
    w.has("Peak 2 · Limit 2")
    lane = w.root.locator(".gl-lane-name").filter(has_text="Collect notes")
    expect(lane.locator("button + p")).to_have_text(card[:7])
    expect(lane.locator("button + p")).to_have_attribute("title", card)
    expect(lane.locator("button + p + p")).to_contain_text("work ·")
    expect(lane).to_contain_text("Disk now · 1 MiB")
    slots = w.root.locator(".gl-slot-tracks")
    tracks = slots.locator(".gl-track")
    expect(tracks).to_have_count(2)
    expect(slots.locator(".gl-block")).to_have_count(3)
    expect(tracks.first.locator(".run")).to_have_count(2)
    expect(tracks.last.locator(".run.live")).to_have_count(1)
    for source in ("Collect notes · Developer", "Collect notes · Reviewer", "plan · Architect"):
        block = w.root.locator(f'.gl-block[title^="{source}"]')
        expect(block).to_have_count(1)
        role = source.split(" · ")[1]
        original = w.root.locator(f'.gl-lane-name + .gl-track .run[title^="{role} ·"]')
        assert block.get_attribute("style") == original.get_attribute("style")
    expect(w.root.locator(".gl-block.refusal")).to_have_count(1)
    expect(slots.locator(".run").first).to_contain_text("312 tokens")
    expect(slots.locator(".run").first).to_have_attribute(
        "title", re.compile("312 tokens · Card disk now 1 MiB")
    )
    w.contains("≈ 312 tokens in view")
    primary = w.root.get_by_role("slider", name="Codex primary · 5h readings")
    expect(primary).to_have_attribute("aria-valuetext", re.compile("^85 %"))
    expect(w.root.get_by_role("slider", name="Hermes free disk readings")).to_have_attribute(
        "aria-valuetext", re.compile("MiB")
    )
    expect(
        w.root.get_by_role("slider", name="Scratch disk free space · Portside readings")
    ).to_have_attribute("aria-valuetext", re.compile("^512 MiB"))
    w.audit("timeline")
    w.field("Tasks").uncheck()
    expect(w.button("Collect notes")).to_have_count(0)
    w.has("plan")
    w.field("Scheduled runs").uncheck()
    expect(w.root.locator(".gl-lane-name")).to_have_count(0)
    expect(slots.locator(".run")).to_have_count(3)
    tracks.last.get_by_role("button").press("Enter")
    expect(w.dialog("Architect")).to_contain_text(plan)
    expect(w.dialog("Architect")).to_contain_text("Unavailable")
    expect(w.dialog("Architect")).not_to_contain_text("Card disk")
    w.click("View session")
    w.has("Working on the test task")
    w.close()
    w.close()
    tracks.first.get_by_role("button").press("Enter")
    w.dialog("Events · Worker slots · 1").wait_for()
    w.contains("2 events")
    w.contains("312 tokens")
    w.dialog("Events · Worker slots · 1").get_by_role("button", name=re.compile("Developer")).click()
    expect(w.dialog("Developer")).to_contain_text("312")
    expect(w.dialog("Developer")).to_contain_text("Card disk now")
    expect(w.dialog("Developer")).to_contain_text("1 MiB")
    w.click("View session")
    w.has("Card disk now")
    w.has("1 MiB")
    w.close()
    w.close()
    w.close()
    w.audit("slots-only")
    home.finish()  # The Architect overlapped the Developer. Both now have reports.
    home.engine.sample(
        quotas={
            "codex": {
                "primary": {"remaining": 70, "minutes": 300},
                "secondary": {"remaining": 0, "minutes": 10080},
            }
        }
    )
    w.click("Refresh")
    w.contains("≈ 624 tokens in view")
    expect(primary).to_have_attribute("aria-valuetext", re.compile("^70 %"))
    expect(w.root.get_by_role("slider", name="Codex secondary · 7d readings")).to_have_attribute(
        "aria-valuetext", re.compile("^0 %")
    )
    chart = w.root.get_by_role("slider", name="Estimated tokens per 3s readings")
    paths = chart.locator("path")
    expect(paths).to_have_count(2)
    assert paths.first.get_attribute("fill") != paths.last.get_attribute("fill")
    chart.press("Home")
    for _ in range(22):
        chart.press("PageUp")
    expect(chart).to_have_attribute("aria-valuetext", re.compile("Developer .*Architect"))
    w.audit("token-overlap")
    home.now += 750
    w.click("Refresh")
    expect(slots.locator(".run")).to_have_count(2)
    expect(slots.locator(".run").first).to_have_css("left", "0px")
    w.click("Earlier")
    expect(slots.locator(".run")).to_have_count(3)
    expect(w.field("Scheduled runs")).not_to_be_checked()
    w.click("Now")
    expect(slots.locator(".run")).to_have_count(2)
    w.field("Stats").uncheck()
    w.contains("Choose another row type")
    w.field("Tasks").check()
    w.button("Collect notes").wait_for()
    expect(slots).to_have_count(0)
    expect(w.root.get_by_role("slider")).to_have_count(0)
    w.field("Scheduled runs").check()
    w.has("plan")
    expect(slots).to_have_count(0)
    w.field("Stats").check()
    w.has("Machine health · shared")
    home.create(name="Idle")
    w.click("Refresh")
    w.field("Scope").select_option("all")
    w.has("Peak 0 · Limit 1")
    w.has("Installation Staff")
    w.field("Scheduled runs").uncheck()
    expect(w.root.get_by_text("Installation Staff", exact=True)).to_have_count(0)
    expect(slots).to_have_count(2)
    expect(slots.locator(".run")).to_have_count(2)
    w.page.set_viewport_size(dict(width=320, height=700))
    w.audit("all-projects-phone")


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
