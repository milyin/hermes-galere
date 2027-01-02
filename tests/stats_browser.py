"""Check the Stats timeline against real card, schedule and Staff runs."""

import re

from playwright.sync_api import expect

from galere import cards
from galere.manager import Manager
from galere.scheduler import QuietSample, complete
from galere.store import encode

from .fake import ISSUE, Forge, item, reuse_develop_key
from .usability import run_browser_tasks

IDLE = "Idle international shipping operations and logistics planning for the winter release cycle"


def check_limit(chart, y, value):
    line = chart.locator("line")
    expect(line).to_have_count(1)
    assert float(line.get_attribute("y1")) == float(line.get_attribute("y2")) == y
    assert line.get_attribute("stroke-dasharray")
    label = chart.locator(".gl-chart-limit")
    expect(label).to_have_count(1)
    expect(label).to_have_text(value)
    expect(chart).to_have_accessible_description("Current limit " + value)
    start = line.bounding_box()
    box = label.bounding_box()
    assert abs(box["x"] - start["x"]) <= 2
    assert abs(box["y"] + box["height"] / 2 - start["y"]) <= 1


def toggle(w, name, *, expand=False):
    button = w.root.locator(".gl-timeline").get_by_role("button", name=name, exact=True)
    expect(button).to_have_attribute("aria-expanded", "false" if expand else "true")
    button.press("Enter" if expand else "Space")
    expect(button).to_be_focused()
    expect(button).to_be_in_viewport()
    expect(button).to_have_attribute("aria-expanded", "true" if expand else "false")


def check_headings(timeline, width):
    buttons = timeline.locator(".gl-fold")
    expect(buttons).to_have_count(10)
    for button in buttons.all():
        arrow = button.locator("svg").bounding_box()
        title = button.locator("span")
        box = title.bounding_box()
        assert arrow["x"] + arrow["width"] <= box["x"]
        assert abs(arrow["y"] + arrow["height"] / 2 - box["y"] - box["height"] / 2) <= 1
        assert title.evaluate("e => e.offsetHeight <= Math.ceil(parseFloat(getComputedStyle(e).lineHeight))")
    long_name = timeline.get_by_role("button", name=IDLE, exact=True)
    expect(long_name).to_have_attribute("title", IDLE)
    if width == 320:
        title = long_name.locator("span")
        expect(title).to_have_css("text-overflow", "ellipsis")
        assert title.evaluate("e => e.scrollWidth > e.clientWidth")


def compare_projects(w, plan, other_title):
    timeline = w.root.locator(".gl-timeline")
    expect(w.field("Running tasks only")).not_to_be_checked()
    task = w.button("Collect notes")
    job = timeline.get_by_role("button", name=re.compile("^Inspect lane plan ·"))
    slots = timeline.locator(".gl-slot-tracks")
    architect = slots.get_by_role("button", name=re.compile("^Inspect lane Worker slots · 2"))
    total = timeline.get_by_text(re.compile("tokens in view$"))
    initial = total.inner_text()
    sliders = timeline.get_by_role("slider")
    shared = timeline.locator(".gl-timeline-group").filter(
        has=w.page.get_by_role("button", name="Shared statistics")
    )
    expect(shared.get_by_role("slider")).to_have_count(sliders.count())
    readings = [slider.get_attribute("aria-valuetext") for slider in sliders.all()]
    for width in (1280, 320):
        w.page.set_viewport_size(dict(width=width, height=700))
        check_headings(timeline, width)
        toggle(w, "Runs · Portside")
        expect(job).to_have_count(0)
        expect(task).to_be_visible()
        expect(architect).to_be_visible()
        toggle(w, "Portside")
        expect(task).to_have_count(0)
        expect(w.button("Tasks · Portside")).to_have_count(0)
        expect(slots).to_have_count(1)
        w.has("Peak 0 · Limit 1")
        expect(w.button("Runs · " + IDLE)).to_have_attribute("aria-expanded", "true")
        w.button(other_title).press("Enter")
        expect(w.dialog("Card IDLE-local-1")).to_contain_text(other_title)
        w.close()
        toggle(w, "Installation Staff")
        expect(total).to_have_text(initial)
        toggle(w, "Shared statistics")
        expect(sliders).to_have_count(0)
        expect(shared.locator('[tabindex="0"]')).to_have_count(0)
        expect(total).to_have_count(0)
        expect(w.button(other_title)).to_be_visible()
        expect(w.button("Portside")).to_have_attribute("aria-expanded", "false")
        expect(w.button("Installation Staff")).to_have_attribute("aria-expanded", "false")
        w.audit(f"folded-shared-{width}")
        toggle(w, "Shared statistics", expand=True)
        assert [slider.get_attribute("aria-valuetext") for slider in sliders.all()] == readings
        w.page.keyboard.press("Tab")
        expect(sliders.first).to_be_focused()
        w.page.keyboard.press("Shift+Tab")
        expect(w.button("Shared statistics")).to_be_focused()
        toggle(w, "Installation Staff", expand=True)
        expect(w.root.get_by_role("slider", name="CPU readings")).to_be_visible()
        expect(w.root.get_by_role("slider", name="Codex primary · 5h readings")).to_be_visible()
        expect(total).to_have_text(initial)
        expect(w.field("Project")).to_have_value("")
        expect(w.field("Interval")).to_have_value("3600")
        w.audit(f"folded-project-{width}")
        toggle(w, "Portside", expand=True)
        expect(w.button("Runs · Portside")).to_have_attribute("aria-expanded", "false")
        expect(task).to_be_visible()
        toggle(w, "Runs · Portside", expand=True)
        toggle(w, "Tasks · Portside")
        expect(task).to_have_count(0)
        expect(w.button(other_title)).to_be_visible()
        expect(job).to_be_visible()
        expect(architect).to_be_visible()
        toggle(w, "Tasks · Portside", expand=True)
        toggle(w, "Stats · Portside")
        expect(slots).to_have_count(1)
        expect(architect).to_have_count(0)
        expect(task).to_be_visible()
        expect(job).to_be_visible()
        expect(total).to_have_text(initial)
        toggle(w, "Stats · Portside", expand=True)
        architect.press("Enter")
        expect(w.dialog("Architect")).to_contain_text(plan)
        w.close()


def inspect_changes(w, name):
    # The change falls exactly where Developer finishes and Reviewer starts.
    source = name + " · Collect notes"
    lane = w.root.get_by_role("button", name=re.compile(f"^Inspect lane {source} · 5 events"))
    mark = lane.locator(".gl-block.status").first
    expect(lane.locator(".gl-block.status")).to_have_count(3)
    expect(mark).to_have_css("width", "2px")
    summary = "Status change · ready · develop / develop → develop / review · Developer"
    expect(mark).to_have_attribute("title", re.compile(summary))
    expect(w.root.locator(".gl-slot-tracks .status")).to_have_count(0)
    group = w.dialog("Events · " + source)
    for width in (1280, 320):
        w.page.set_viewport_size(dict(width=width, height=700))
        lane.press("Enter")
        expect(group).to_contain_text("5 events")
        change = group.get_by_role("button", name=re.compile("Status change · ready"))
        change.press("Enter")
        details = w.dialog("Status change")
        expect(details.locator("dd")).to_have_text(
            ["ready", "develop / develop", "develop / review", "Developer", "Scheduler", re.compile(".+")]
        )
        expect(details).to_contain_text(re.compile(r"\d+:\d+:\d+"))
        w.audit(f"status-change-{width}")
        w.page.keyboard.press("Escape")
        expect(change).to_be_focused()
        release = group.get_by_role("button", name=re.compile("Card returned to workflow"))
        release.press("Enter")
        expect(details.locator("dd")).to_have_text(["Card returned to workflow", "review", "Operator"])
        w.page.keyboard.press("Escape")
        expect(release).to_be_focused()
        reviewer = group.get_by_role("button", name=re.compile("Collect notes · Reviewer"))
        reviewer.press("Enter")
        expect(w.dialog("Reviewer")).to_contain_text("Duration")
        w.page.keyboard.press("Escape")
        expect(reviewer).to_be_focused()
        w.page.keyboard.press("Escape")
        expect(lane).to_be_focused()
        expect(lane).to_be_in_viewport()
    lane.locator(".gl-block.status").last.click()
    expect(group).to_contain_text("5 events")
    w.page.keyboard.press("Escape")
    w.page.set_viewport_size(dict(width=1280, height=860))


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
    disk_sample = folder / "test"
    disk_sample.write_bytes(b"x" * 1024 * 1024)
    home.now += 120
    plan = home.engine.now(project, "plan")
    assert plan and home.engine.now(project, "intake")
    home.metrics["workspace_disks"] = {"7": dict(free_mib=512, projects=[project])}
    home.engine.sample(quotas={"codex": {"primary": {"remaining": 85, "minutes": 300}}})
    home.now += 60
    assert not home.engine.now(project, "plan")
    home.finish()
    home.service.operator("card.take", dict(project=project, card=card))
    home.service.operator("card.release", dict(project=project, card=card))
    home.engine.dispatch()  # Reviewer reuses the Developer's slot at the same instant.
    home.now += 180
    assert [r["worker"] for r in home.pending] == ["Architect", "GitHubManager", "Reviewer"]
    home.service.operator("settings", dict(settings=dict(memory_mib=4096, cpu_percent=80, disk_mib=16384)))
    w.click("Refresh")
    w.has("Portside")
    w.nav("Stats")
    w.field("Project").select_option(project)
    w.field("Interval").select_option("900")
    w.has("Peak 2 · Limit 2")
    lane = w.root.locator(".gl-lane-name").filter(has_text="Collect notes")
    task = w.button("Collect notes")
    expect(lane.locator("p")).to_have_text("ready from develop → Reviewer · Running · develop / review")
    # Use a clipboard stand-in so the walkthrough never changes the operator's clipboard.
    w.page.evaluate("""Object.defineProperty(navigator, 'clipboard', {
        configurable: true, value: {writeText: async text => { window.copied = text }}
    })""")
    name = "PORT-local-1"
    copy = w.button("Copy card name " + name)
    expect(w.root.get_by_text(card, exact=True)).to_have_count(0)
    copy.click()
    w.has("Card name copied.")
    assert w.page.evaluate("window.copied") == name
    assert w.page.evaluate("getSelection().toString()") == name
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    task.hover()
    expect(task).to_have_attribute(
        "title", f"{name} Collect notes\n6m 14s work\n0s wait\n1 MiB disk usage\n312 tokens · partial"
    )
    expect(task).to_have_accessible_description(re.compile("312 tokens · partial"))
    task.click()
    dialog = w.dialog(f"Card {name}")
    expect(dialog).to_contain_text("Collect notes")
    outcome = dialog.locator(".gl-current-step").filter(has_text="Developer")
    expect(outcome.get_by_role("button", name="develop / develop")).to_be_visible()
    expect(outcome.locator(".gl-tag")).to_have_text("ready")
    w.page.evaluate("() => { navigator.clipboard.writeText = async () => { throw Error('denied') } }")
    dialog.get_by_role("button", name="Copy card ID " + card).press("Enter")
    w.contains("Card ID selected.")
    assert w.page.evaluate("getSelection().toString()") == card
    w.close()
    slots = w.root.locator(".gl-slot-tracks")
    tracks = slots.locator(".gl-track")
    expect(tracks).to_have_count(2)
    expect(slots.locator(".gl-block")).to_have_count(3)
    expect(tracks.first.locator(".run")).to_have_count(2)
    expect(tracks.last.locator(".run.live")).to_have_count(1)
    for source in (
        f"{name} · Collect notes · Developer",
        f"{name} · Collect notes · Reviewer",
        "plan · Architect",
    ):
        block = w.root.locator(f'.gl-block[title^="{source}"]')
        expect(block).to_have_count(1)
        role = source.split(" · ")[-1]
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
    # Current limits apply to earlier samples too. The scratch disk is below its minimum
    # throughout the interval, so its scale must include the limit above the readings.
    limits = w.root.locator(".gl-axis-row:has(svg line)")
    expect(limits.locator("b")).to_have_text(
        ["Available memory", "CPU", "Hermes free disk", "Scratch disk free space · Portside"]
    )
    values = ["4,096 MiB", "80 %", "16,384 MiB", "16,384 MiB"]
    for row, y, value in zip(limits.all(), [22.5, 12, 31.25, 5], values, strict=True):
        check_limit(row.get_by_role("slider"), y, value)
    expect(primary.locator("line, .gl-chart-limit")).to_have_count(0)
    temperature = w.root.get_by_role("slider", name="CPU temperature readings")
    expect(temperature).to_have_count(0)
    w.audit("timeline")
    inspect_changes(w, name)
    w.tab("Usage")
    runs = w.root.get_by_role("figure", name="Runs")
    expect(runs.locator("figcaption")).to_have_text("Runs · 4")
    expect(runs.locator("li b")).to_have_text(["25%"] * 4)
    expect(runs.locator(".gl-pie")).to_have_css("background-image", re.compile("conic-gradient.*25%.*75%"))
    # Only the finished Developer run has a token report. No costs were reported.
    tokens = w.root.get_by_role("figure", name="Tokens")
    expect(tokens.locator("li > :not(i)")).to_have_text(["Developer", "312", "100%"])
    expect(w.root.get_by_role("figure")).to_have_count(3)
    w.audit("usage")
    w.click("Earlier")
    w.contains("No agent runs here")
    expect(w.root.get_by_role("figure")).to_have_count(0)
    w.click("Now")
    w.tab("Events")
    inspect = w.root.locator('button[aria-label^="Inspect "]')
    count = inspect.count()
    assert count > 0
    w.click("Filter")
    search = w.field("Find a timeline event")
    for reference in (name.lower(), card):
        search.fill(reference)
        expect(inspect).to_have_count(5)
        expect(w.root.locator(".gl-timeline-events b")).to_have_text([f"{name} · Collect notes"] * 5)
    search.fill("Status change")
    expect(inspect).to_have_count(3)
    search.fill("zzzz-missing")
    expect(inspect).to_have_count(0)
    w.click("Clear")
    expect(inspect).to_have_count(count)
    # Tab trapping alone cannot prevent focus on newly mounted background rows.
    for button in inspect.all():
        button.focus()
        expect(button).not_to_be_focused()
    expect(w.root.locator('[inert] button[aria-label^="Inspect "]')).to_have_count(count)
    w.click("Done")
    developer = w.root.get_by_role("button", name=re.compile(f"^Inspect {name} · Collect notes · Developer"))
    developer.focus()
    expect(developer).to_be_focused()
    developer.press("Enter")
    expect(w.dialog("Developer")).to_contain_text("312")
    w.close()
    w.tab("Timeline")
    toggle(w, "Tasks · Portside")
    expect(task).to_have_count(0)
    w.has("plan")
    toggle(w, "Runs · Portside")
    expect(w.root.locator(".gl-lane-name")).to_have_count(0)
    expect(slots.locator(".run")).to_have_count(3)
    tracks.last.get_by_role("button").press("Enter")
    expect(w.dialog("Architect")).to_contain_text(plan)
    expect(w.dialog("Architect")).to_contain_text("Pending")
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
                "primary": dict(remaining=70, minutes=300, resets_at=home.now + 1800),
                "secondary": dict(remaining=0, minutes=10080, resets_at=home.now + 6 * 86400),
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
    home.service.operator("settings", dict(settings=dict(cpu_temperature_c=90, codex_allowance_percent=150)))
    w.click("Refresh")
    expect(primary.locator("path")).to_have_count(2)
    expect(primary.locator("path[stroke-dasharray]")).to_have_count(1)
    primary.press("End")
    expect(primary).to_have_attribute(
        "aria-valuetext", re.compile("70 % remaining.*Used · 30 %.*Allowed so far · 135 %")
    )
    primary.press("Home")
    expect(primary).to_have_attribute("aria-valuetext", re.compile("Used · 15 %.*Allowed so far · —"))
    expect(w.root.get_by_role("slider", name="Codex secondary · 7d readings")).to_have_attribute(
        "aria-valuetext", re.compile("Used · 100 %.*Allowed so far · 21.429 %")
    )
    w.audit("quota-allowance")
    for readings in ({"Package": 57, "Core 0": 60}, {"Package": 65}, {"Package": 78, "Core 0": 81.5}):
        home.now += 1
        home.metrics["cpu_temperatures_c"] = readings
        home.engine.sample()
    w.click("Refresh")
    check_limit(temperature, 5, "90 °C")
    paths = temperature.locator("path")
    expect(paths).to_have_count(2)
    assert paths.first.get_attribute("stroke") != paths.last.get_attribute("stroke")
    assert paths.first.get_attribute("d").count("M") == 1
    assert paths.last.get_attribute("d").count("M") == 2  # Gap when Core 0 disappeared.
    w.has("Max 81.5 °C")
    temperature.press("Home")
    expect(temperature).to_have_attribute(
        "aria-valuetext", re.compile("60 °C.*Package · 57 °C.*Core 0 · 60 °C")
    )
    temperature.press("ArrowRight")
    w.has("Core 0 · —")
    w.has("Max 65 °C")
    temperature.press("End")
    w.has("Core 0 · 81.5 °C")
    w.audit("cpu-temperature")
    # With readings below zero and above the limit, both ends of the scale affect its position.
    home.now += 1
    home.metrics["cpu_temperatures_c"] = {"Package": 115, "Core 0": -10}
    home.engine.sample()
    w.click("Refresh")
    expect(temperature).to_have_attribute("aria-valuetext", re.compile("115 °C"))
    check_limit(temperature, 12, "90 °C")
    home.service.operator(
        "settings", dict(settings=dict(memory_mib=0, cpu_percent=0, disk_mib=0, cpu_temperature_c=0))
    )
    w.click("Refresh")
    expect(limits).to_have_count(0)
    expect(w.root.locator(".gl-chart-limit")).to_have_count(0)
    expect(temperature).to_be_visible()
    expect(temperature).to_have_accessible_description("")
    expect(primary.locator("path")).to_have_count(1)
    expect(paths).to_have_count(2)
    expect(primary).to_be_visible()
    home.now += 750
    w.click("Refresh")
    expect(slots.locator(".run")).to_have_count(2)
    expect(slots.locator(".run").first).to_have_css("left", "0px")
    w.click("Earlier")
    expect(slots.locator(".run")).to_have_count(3)
    expect(w.button("Runs · Portside")).to_have_attribute("aria-expanded", "false")
    w.click("Now")
    expect(slots.locator(".run")).to_have_count(2)
    toggle(w, "Stats · Portside")
    expect(w.root.locator(".gl-lane-name, .gl-slot-tracks")).to_have_count(0)
    toggle(w, "Tasks · Portside", expand=True)
    task.wait_for()
    expect(task).to_have_attribute("title", re.compile("Tokens pending"))
    expect(slots).to_have_count(0)
    expect(primary).to_be_visible()
    toggle(w, "Runs · Portside", expand=True)
    w.has("plan")
    expect(slots).to_have_count(0)
    toggle(w, "Stats · Portside", expand=True)
    w.has("Machine health · shared")
    home.finish()  # GitHub Manager
    # The disk usage checks are complete. Review requires a clean card workspace.
    disk_sample.unlink()
    home.finish("accept")  # Reviewer
    deleted = home.service.operator(
        "card.create", dict(project=project, title="Discarded", links={"task": "work:discarded"})
    )
    home.service.operator("card.delete", dict(project=project, card=deleted))
    idle = home.create(name=IDLE)
    title = "Collect release notes for all projects and verify every delivery link"
    long_card = home.service.operator(
        "card.create", dict(project=idle, title=title, links={"task": "work:release"})
    )
    w.click("Refresh")
    w.field("Interval").select_option("3600")
    expect(task).to_have_attribute("title", re.compile("624 tokens"))
    expect(lane.locator("p")).to_have_text(
        "accept from review → Delivery decision · No active run · develop / decision"
    )
    w.field("Project").select_option("")
    w.has("Peak 0 · Limit 1")
    compare_projects(w, plan, title)
    w.field("Interval").select_option("900")
    w.has("Installation Staff")
    expect(slots).to_have_count(2)
    expect(slots.locator(".run")).to_have_count(2)
    w.page.set_viewport_size(dict(width=320, height=700))
    expect(task).to_have_css("white-space", "nowrap")
    expect(lane.locator("p")).to_have_css("white-space", "nowrap")
    assert lane.evaluate("e => e.parentElement.offsetHeight") <= 56
    archived = w.root.locator(".gl-task-row .gl-lane-name b")
    expect(archived).to_have_text("Deleted card")
    expect(w.button("Copy card name PORT-local-2")).to_be_visible()
    expect(archived).to_have_attribute("title", "PORT-local-2 Deleted card\n0s work\n0s wait")
    expect(w.button("Copy card name IDLE-local-1")).to_be_visible()
    long_task = w.button(title)
    expect(long_task).to_have_css("text-overflow", "ellipsis")
    assert long_task.evaluate("e => e.scrollWidth > e.clientWidth")
    expect(long_task).to_have_attribute("title", re.compile(title))
    w.audit("all-projects-phone")
    w.page.set_viewport_size(dict(width=1280, height=860))
    w.project_list()
    w.click("Awaiting approval 1 · Portside")
    w.click("Filter")
    expect(w.field("Project")).to_have_value(project)
    expect(w.button("Awaiting approval")).to_have_attribute("aria-pressed", "true")
    w.click("Done")
    row = w.root.get_by_role("row").filter(has_text="Collect notes")
    outcome = row.locator(".gl-current-step").filter(has_text="Reviewer")
    expect(outcome.get_by_role("button", name="develop / review")).to_be_visible()
    expect(outcome.locator(".gl-tag")).to_have_text("accept")
    expect(row).to_contain_text("Delivery decision")
    row.get_by_role("button", name="Open card Collect notes").press("Enter")
    expect(w.dialog(f"Card {name}")).to_contain_text(card)
    w.close()
    copy.click()
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    assert w.page.evaluate("getSelection().toString()") == name
    toolbar = w.root.get_by_role("searchbox", name="Search all cards")
    expect(toolbar).to_be_visible()
    expect(w.field("Card status")).to_have_count(0)
    actions = [
        toolbar.bounding_box(),
        *(w.button(n).bounding_box() for n in ("Filter", "Columns", "New card")),
    ]
    assert len({round(box["y"] + box["height"] / 2) for box in actions}) == 1
    w.click("Columns")
    headers = w.root.locator(".gl-card-table th")
    w.click("Clear")
    expect(headers).to_have_text(["Card", "Priority", "Updated"])
    w.click("Select all")
    expect(headers).to_have_text(
        [
            "Card",
            "Current step Route / step",
            "Run",
            "Last outcome Route / step",
            "Hold",
            "Unmet prerequisites",
            "Priority",
            "Updated",
        ]
    )
    w.field("Last outcome").uncheck()
    w.audit("card-columns")
    w.click("Done")
    w.button("Filter").press("Enter")
    dialog = w.dialog("Filter")
    expect(dialog).to_be_focused()
    expect(w.root.locator("[inert] .gl-card-table")).to_have_count(1)
    expect(w.field("Step interruption").locator('option[value="stalled"]')).to_have_count(1)
    search = w.field("Search cards")
    for term in ("COLLECT", name.lower(), card, "work:notes"):
        search.fill(term)
        expect(dialog).to_contain_text("1 of 2 cards")
    search.fill("missing")
    expect(dialog).to_contain_text("0 of 2 cards")
    w.click("Clear")
    expect(search).to_have_value("")
    expect(dialog.locator("input:checked")).to_have_count(0)
    w.click("Select all")
    expect(dialog.locator("input:not(:checked)[type=checkbox]")).to_have_count(0)
    expect(dialog).to_contain_text("1 of 2 cards")
    w.close()
    w.field("Project").select_option("")
    w.click("Filter")
    expect(dialog).to_contain_text("2 of 2 cards")
    w.close()
    w.field("Project").select_option(project)
    w.click("Filter")
    w.field("Pending decision").select_option("proposal")
    expect(dialog).to_contain_text("0 of 2 cards")
    w.audit("card-filter")
    w.page.keyboard.press("Escape")
    expect(w.button("Filter")).to_be_focused()
    expect(row).to_have_count(0)
    w.click("Show all cards")
    expect(row).to_be_visible()
    w.nav("Stats")
    w.nav("Cards")
    expect(row).to_have_count(0)
    w.click("Filter")
    expect(w.field("Pending decision")).to_have_value("proposal")
    expect(w.field("Closed")).to_be_checked()
    w.click("Restore defaults")
    expect(w.field("Closed")).not_to_be_checked()
    expect(w.field("Hold")).to_have_value("unparked")
    w.close()
    expect(row).to_be_visible()
    expect(w.root.get_by_role("columnheader", name="Last outcome")).to_have_count(0)
    expect(w.root.get_by_role("columnheader", name="Status")).to_have_count(0)
    w.click("Filter")
    expect(w.field("Project")).to_have_value(project)
    w.field("Search cards").fill("notes")
    w.field("Hold").select_option("-")
    w.click("Done")
    w.click("Columns")
    w.click("Restore defaults")
    w.close()
    expect(w.root.get_by_role("columnheader", name="Last outcome")).to_be_visible()
    expect(w.root.get_by_role("columnheader", name="Pipeline phase")).to_have_count(0)
    w.click("Filter")
    expect(search).to_have_value("notes")
    expect(w.field("Hold")).to_have_value("-")
    w.click("Restore defaults")
    expect(search).to_have_value("")
    expect(w.field("Project")).to_have_value(project)
    w.close()

    # Two approvals at the same step. Only the base can merge now.
    stacked = home.service.operator(
        "card.create",
        dict(project=project, title="Publish notes", links={"task": "work:publish"}, dependencies=[card]),
    )
    home.engine.dispatch()
    home.finish()
    home.engine.dispatch()
    home.finish("accept")
    with home.store.transaction("GitHubManager") as tx:
        for i, key in enumerate((stacked, card), 1):
            evidence = {
                "pulls": {f"https://github.com/demo/project/pull/{i}": {"target": "main", "head": "1" * 40}}
            }
            cards.command(tx, project, key, "accept", dict(evidence=evidence, delivery=True))
    home.engine.dispatch()
    assert [r["worker"] for r in home.pending] == ["Merge queue"]
    home.scheduler(None, True, 1)
    w.click("Refresh")
    dependent = w.root.get_by_role("row").filter(has_text="Publish notes")
    base = w.root.get_by_role("row").filter(has=w.page.get_by_role("button", name="Open card Collect notes"))
    for entry in (base, dependent):
        current, previous = entry.locator(".gl-current-step").all()
        expect(current).to_contain_text("Merge approved deliveries")
        expect(current.get_by_role("button", name="develop / merge")).to_be_visible()
        expect(previous).to_contain_text("Delivery decision")
        expect(previous.get_by_role("button", name="develop / decision")).to_be_visible()
        expect(previous.locator(".gl-tag")).to_have_text("approve")
    expect(base).to_contain_text("Merge queue · Running")
    expect(dependent).to_contain_text("No active run")
    expect(dependent).to_contain_text("Collect notes")
    w.audit("merge-cards")
    source = base.get_by_role("button", name="develop / decision")
    source.press("Enter")
    dialog = w.dialog(f"Card {name}")
    expect(w.root.get_by_role("dialog")).to_have_count(1)
    decision = dialog.locator(".gl-map li:focus")
    expect(decision.locator(".gl-map-id code")).to_have_text("decision")
    expect(decision.locator("details[open]")).to_be_visible()
    expect(decision).to_be_in_viewport()
    w.audit("outcome-route")
    dialog.get_by_role("button", name="develop / merge").click()
    expect(dialog.locator(".gl-map .current")).to_be_focused()
    w.page.keyboard.press("Escape")
    expect(source).to_be_focused()
    base.get_by_role("button", name="develop / merge").click()
    expect(dialog.locator(".gl-map .current")).to_be_focused()
    w.close()
    dialog = w.dialog("Filter")
    w.click("Filter")
    for field, value in (
        ("Pipeline", "develop"),
        ("Step", "merge"),
        ("Automatic check", "merge"),
        ("Last outcome", "approve"),
    ):
        w.field(field).select_option(value)
    expect(dialog).to_contain_text("2 of 3 cards")
    w.field("Run state").select_option("running")
    expect(dialog).to_contain_text("1 of 3 cards")
    w.field("Unmet prerequisites").select_option("some")
    expect(dialog).to_contain_text("0 of 3 cards")
    w.field("Unmet prerequisites").select_option("")
    w.field("Waiting for").select_option(card)
    expect(dialog).to_contain_text("0 of 3 cards")
    w.field("Run state").select_option("-")
    expect(dialog).to_contain_text("1 of 3 cards")
    w.page.set_viewport_size(dict(width=360, height=740))
    w.audit("merge-filters")
    w.click("Done")
    expect(base).to_have_count(0)
    expect(dependent).to_be_visible()
    dependent.get_by_role("button", name=re.compile("^Collect notes")).click()
    expect(w.root.get_by_role("dialog")).to_contain_text("Merge queue · Running")
    w.close()

    w.page.set_viewport_size(dict(width=1280, height=860))
    w.project_list()
    w.click(IDLE)
    w.click("Open cards 1")
    card_tree(w, idle, long_card, title)
    preview = queued_transfer(w)
    combined_usage(w, project)
    inspect_recovered_stall(w, preview)
    inspect_queued_approval(w)
    inspect_decisions_and_waits(w)
    check_quota_polling(w)
    check_quota_refresh(w)


def check_time_scale(w, start, span):
    axis = w.root.locator(".gl-axis > div:last-child")
    ticks = axis.locator("time")
    expect(ticks).to_have_count(5)
    assert ticks.evaluate_all("ts => ts.map(t => Date.parse(t.dateTime)/1000)") == [
        start + span * i / 4 for i in range(5)
    ]
    # Include every row, even when the small screen needs horizontal scrolling.
    left, width, tracks = w.root.locator(".gl-timeline").evaluate("""el => {
        const bounds = node => { const r = node.getBoundingClientRect(); return [r.x, r.width] }
        return [...bounds(el.querySelector('.gl-axis > div:last-child')),
                Array.from(el.querySelectorAll('.gl-track'), bounds)]
    }""")
    assert len(tracks) >= 5
    assert all(abs(x - left) < 1 and abs(size - width) < 1 for x, size in tracks)


def check_quota_polling(w):
    home = w.home
    home.scheduler(None, True, 5)
    home.service.operator(
        "settings", dict(settings=dict(codex_allowance_percent=100, codex_recheck_minutes=5))
    )
    home.now += 3600
    reset = home.now + 29 * 60
    for i in range(13):
        if i:
            home.now += 300
        if i == 11:  # No scheduler pulse.
            continue
        if i == 8:  # Pulse with a failed account poll.
            home.engine.sample(quotas={"codex": {}})
            continue
        if i == 6:
            reset += 300 * 60
        remaining = 30 - i * 4 if i < 6 else 100 - (i - 6) * 3
        window = dict(remaining=remaining, minutes=300, resets_at=reset)
        home.engine.sample(quotas={"codex": {"primary": window}})

    # Changing the schedule must not disconnect older five-minute readings.
    home.scheduler(None, True, 1)
    home.service.operator("settings", dict(settings=dict(codex_allowance_percent=100)))
    w.click("Refresh")
    w.nav("Stats")
    w.field("Interval").select_option("3600")
    chart = w.root.get_by_role("slider", name="Codex primary · 5h readings")
    expect(chart).to_have_attribute("aria-valuemax", "11")
    paths = chart.locator("path")
    expect(paths).to_have_count(2)
    for path in paths.all():
        # Five segments before reset, then separate runs around both missed readings.
        assert "".join(re.findall("[ML]", path.get_attribute("d"))) == "MLLLLLMLMLM"
    expect(chart).to_have_accessible_description(re.compile("Expected pickup"))
    # The last reading at Now belongs at the far right of the shared axis.
    assert "M1000 " in paths.first.get_attribute("d")
    check_time_scale(w, home.now - 3600, 3600)
    expect(w.root.locator(".gl-pickup-bar")).to_have_count(0)
    w.contains("Next check")
    w.audit("quota-polling")


def check_pickup_page(w):
    w.click("Later")
    marker = w.root.locator(".gl-pickup-bar")
    expect(marker).to_have_count(1)
    check_time_scale(w, w.home.now, 3600)
    # 18% used at 31 minutes. The first eligible second is 23m 1s from now.
    x = float(marker.get_attribute("x1"))
    assert abs(x - 1000 * 1381 / 3600) < 0.1 and x == float(marker.get_attribute("x2"))
    expect(w.root.locator(".gl-timeline [role=slider]")).to_have_count(0)
    w.audit("quota-pickup")


def check_quota_refresh(w):
    home = w.home
    header = w.root.locator(".gl-pickup-time b")
    before = header.inner_text()
    check_pickup_page(w)
    expect(header).to_have_text(before)
    w.click("Earlier")
    expect(w.root.get_by_role("slider", name="Codex primary · 5h readings")).to_be_visible()
    expect(w.root.locator(".gl-pickup-bar")).to_have_count(0)
    w.click("Earlier")
    expect(header).to_have_count(0)
    w.click("Now")
    expect(header).to_have_text(before)
    home.now += 60
    home.engine.sample()
    w.click("Refresh")
    expect(header).to_have_text(before)
    home.now += 14 * 60
    window = dict(remaining=75, minutes=300, resets_at=home.now + 254 * 60)
    home.engine.sample(quotas={"codex": {"primary": window}})
    w.click("Refresh")
    expect(header).not_to_have_text(before)
    chart = w.root.get_by_role("slider", name="Codex primary · 5h readings")
    assert chart.locator("path").first.get_attribute("d").count("M") == 4
    w.field("Interval").select_option("900")
    marker = w.root.locator(".gl-pickup-bar")
    expect(w.button("Show pickup")).to_be_visible()
    w.click("Later")
    w.contains("Future interval")
    check_time_scale(w, home.now, 900)
    expect(marker).to_have_count(0)
    w.click("Later")
    w.contains("in 29m 1s")
    check_time_scale(w, home.now + 900, 900)
    assert abs(float(marker.get_attribute("x1")) - 1000 * 841 / 900) < 0.1
    w.click("Now")
    toggle(w, "Shared statistics")
    w.click("Show pickup")
    expect(marker).to_have_count(1)
    w.page.set_viewport_size(dict(width=320, height=800))
    header.scroll_into_view_if_needed()
    expect(header).to_be_in_viewport()
    check_time_scale(w, home.now + 900, 900)
    marker.scroll_into_view_if_needed()
    expect(marker).to_be_in_viewport()
    check_time_scale(w, home.now + 900, 900)
    w.audit("quota-forecast-phone")
    w.page.set_viewport_size(dict(width=1280, height=860))
    w.click("Now")
    expect(chart).to_be_visible()
    expect(marker).to_have_count(0)
    w.click("Later")
    w.contains("Future interval")
    # A recheck moves the estimate onto the boundary, then one second beyond.
    home.now += 60
    weekly = dict(remaining=0, minutes=10080, resets_at=home.now + 900)
    home.engine.sample(quotas={"codex": {"secondary": weekly}})
    w.click("Refresh")
    expect(marker).to_have_attribute("x1", "1000")
    w.click("Later")
    check_time_scale(w, home.now + 900, 900)
    expect(marker).to_have_count(0)
    home.now += 60
    home.engine.sample(quotas={"codex": {"secondary": dict(weekly, resets_at=home.now + 901)}})
    w.click("Refresh")
    expect(marker).to_have_count(1)
    assert abs(float(marker.get_attribute("x1")) - 1000 / 900) < 0.1
    w.tab("Events")
    expect(w.button("Now")).to_have_count(0)
    expect(w.button("Later")).to_be_disabled()
    w.tab("Timeline")
    expect(chart).to_be_visible()
    w.nav("System")
    field = w.field("Codex quota recheck (minutes)")
    expect(field).to_have_value("15")
    field.fill("0")
    w.click("Save installation settings")
    w.contains("Enter a whole number of at least 1")
    field.fill("7")
    w.click("Save installation settings")
    w.has("Changes saved")
    assert home.overview()["settings"]["codex_recheck_minutes"] == 7
    home.now += 420
    home.engine.sample(quotas={"codex": {"primary": dict(window, remaining=95)}})
    w.nav("Stats")
    expect(chart).to_be_visible()
    expect(header).to_have_count(0)
    expect(chart.locator(".gl-pickup-bar")).to_have_count(0)


def inspect_recovered_stall(w, project):
    home = w.home
    run = next(r for r in home.pending if r["project"] == project)
    data = dict(project=project, card=run["card"])
    home.service.operator("card.terminate", data)
    home.now += 10
    home.pending.remove(run)
    complete(home.store, run["request"], error="Stopped")
    assert home.engine.collect(run["request"])
    home.now += 10
    home.service.operator("card.retry", data)
    w.field("Project").select_option(project)
    w.tab("Timeline")
    lane = w.root.get_by_role("button", name=re.compile("Inspect lane .*Prepare release · 3 events"))
    lane.press("Enter")
    group = w.dialog("Events · PREV-local-1 · Prepare release")
    change = group.get_by_role("button", name=re.compile("Status change · Run terminated"))
    change.press("Enter")
    expect(w.dialog("Status change").locator("dd")).to_have_text(
        ["Run terminated", "develop / develop", "Stalled", "Operator", "Scheduler", run["id"]]
    )
    w.audit("recovered-stall")
    w.page.keyboard.press("Escape")
    expect(change).to_be_focused()
    w.page.keyboard.press("Escape")
    expect(lane).to_be_focused()


def inspect_queued_approval(w):
    queued = w.root.get_by_role("button", name=re.compile("Inspect lane .*Publish release · 2 events"))
    queued.press("Enter")
    group = w.dialog("Events · PREV-local-2 · Publish release")
    move = group.get_by_role("button", name=re.compile("Status change · Queued step changed"))
    move.press("Enter")
    expect(w.dialog("Status change").locator("dd")).to_have_text(
        ["Queued step changed", "Work · develop / develop", "Approval · approval / decision", "Operator"]
    )
    w.audit("queued-approval")
    w.page.keyboard.press("Escape")
    expect(move).to_be_focused()
    w.page.keyboard.press("Escape")
    expect(queued).to_be_focused()


def inspect_decisions_and_waits(w):
    home = w.home
    cfg = home.overview()["project"]["config"]
    cfg.update(name="Benchmarks", slots=1, operator="benchmark-owner")
    cfg["pipelines"]["approval"] = {**cfg["pipelines"]["develop"], "entry": "decision"}
    project = home.service.projects.create(cfg, paused=False)

    def task(title, pipeline="develop"):
        return home.service.operator(
            "card.create",
            dict(project=project, title=title, links={"task": "work:" + pipeline}, pipeline=pipeline),
        )

    task("Measure throughput")
    for delay, reply in [
        (0, dict(status="blocked", reason="Waiting for idle CPUs", quiet_host={"max_busy_cpus": 1})),
        (120, None),
        (60, dict(status="ready")),
    ]:
        home.now += delay
        home.start(home.engine.reserve_next(project, sample=QuietSample(at=home.now, busy=0)))
        run = home.pending.pop()
        home.now += 10
        if reply:
            complete(home.store, run["request"], encode(dict(request=run["request"], **reply)))
        else:
            complete(home.store, run["request"], error="Process exited")
        assert home.engine.collect(run["request"])

    # Replay the two journal records made by a conflicting prerequisite check.
    conflict = task("Rework release")
    with home.store.transaction() as tx:
        cards.bind(tx, tx.card(conflict), tx.project(project))
        tx.event(
            "pipeline.preflight",
            project,
            card=conflict,
            pipeline="develop",
            step="check",
            destination="develop",
            state="decision",
            from_status="Prerequisites",
            to_status="Approval",
            cause="Delivery conflict",
        )
        tx.event(
            "pipeline.transition",
            project,
            card=conflict,
            pipeline="develop",
            step="decision",
            destination="develop",
            state="develop",
            result="revise",
        )
    accepted = task("Approve release", "approval")
    with home.store.transaction("GitHubManager") as tx:
        cards.command(tx, project, accepted, "accept", dict(evidence={"operator": "fixture"}))
    home.now += 10
    with home.store.transaction("GitHubManager") as tx:
        cards.command(tx, project, accepted, "close")

    # An edited workflow reuses the same key for approval. A verified
    # operator reply then routes the queued card to the renamed Worker step.
    forge = Forge(lambda *args, **kw: None)
    manager = Manager(home.store, project, forge)
    forge.open(author=manager.operator, label=manager.cfg["label"])
    forge.issues[ISSUE]["title"] = "Revise benchmark"
    queued = manager.intake(dict(issue=ISSUE))
    with home.store.transaction(read=True) as tx:
        saved = tx.project(project)
    reuse_develop_key(saved["config"])
    home.service.projects.save(project, saved["config"], saved["revision"])
    home.now += 10
    reply = ISSUE + "#issuecomment-42"
    forge.issues[ISSUE]["comments_log"].append(item(manager.operator, reply, "Please revise"))
    assert manager.feedback(dict(card=queued, evidence=reply)) == "routed"
    for number in (43, 44):
        home.now += 10
        reply = ISSUE + f"#issuecomment-{number}"
        forge.issues[ISSUE]["comments_log"].append(item(manager.operator, reply, "Please review"))
        assert manager.feedback(dict(card=queued, evidence=reply, worker="Reviewer")) == "routed"
    w.click("Refresh")
    w.field("Project").select_option("")
    w.has("Approve release")

    def inspect(title, expected, capture=None):
        lane = w.root.get_by_role("button", name=re.compile(f"^Inspect lane .* · {title} ·"))
        expect(lane.locator(".gl-block.status")).to_have_count(len(expected))
        lane.press("Enter")
        buttons = w.root.get_by_role("button", name=re.compile(f"^Inspect .* · {title} · Status change"))
        expect(buttons).to_have_count(len(expected))
        for index, (button, values) in enumerate(zip(buttons.all(), expected, strict=True)):
            button.press("Enter")
            expect(w.dialog("Status change").locator("dd")).to_have_text(values)
            if capture:
                w.audit(f"{capture[index]}-{width}")
            w.page.keyboard.press("Escape")
            expect(button).to_be_focused()
        w.page.keyboard.press("Escape")
        expect(lane).to_be_focused()

    for width, scope in ((320, project), (1280, "")):
        w.page.set_viewport_size(dict(width=width, height=700))
        w.field("Project").select_option(scope)
        inspect(
            "Approve release",
            [
                ["closed", "approval / close", "Complete", "GitHub Manager"],
                ["approve_local", "approval / decision", "approval / close", "Operator", "GitHub Manager"],
            ],
            ("local-closure", "verified-approval"),
        )
        inspect(
            "Revise benchmark",
            [
                [
                    "Card returned to a Worker",
                    "develop / implement",
                    "develop / review",
                    "Operator",
                    "GitHub Manager",
                ],
                ["revise", "develop / develop", "develop / implement", "Operator", "GitHub Manager"],
                [
                    "Queued step changed",
                    "Work · develop / develop",
                    "Approval · develop / develop",
                    "Operator",
                ],
            ],
            ("verified-route", "verified-feedback", "reused-step"),
        )
        inspect(
            "Rework release",
            [
                [
                    "Delivery conflict",
                    "Prerequisites · develop / check",
                    "Approval · develop / decision",
                    "Scheduler",
                ],
                ["revise", "develop / decision", "develop / develop", "Scheduler"],
            ],
        )
        inspect(
            "Measure throughput",
            [
                [
                    "ready",
                    "develop / develop",
                    "develop / review",
                    "Developer",
                    "Scheduler",
                    re.compile(".+"),
                ],
                ["Resumed on a quiet host", "Scheduler"],
                ["Waiting for a quiet host", "Wait for quiet host", "Scheduler", re.compile(".+")],
                ["Resumed on a quiet host", "Scheduler"],
                [
                    "blocked",
                    "develop / develop",
                    "Wait for quiet host",
                    "Developer",
                    "Scheduler",
                    re.compile(".+"),
                ],
            ],
        )


def combined_usage(w, project):
    # The same agent ran in Portside and Preview routes. Only one project reported cost.
    with w.home.store.transaction() as tx:
        tx.execute(
            "UPDATE runs SET metrics=json_set(metrics, '$.cost', 0.125) WHERE project=? AND worker='Developer'",
            project,
        )
    w.nav("Stats")
    w.tab("Usage")
    runs = w.root.get_by_role("figure", name="Runs")
    developer = runs.locator("li").filter(has_text="Developer")
    expect(developer.locator("small, b")).to_have_text(["3", "37.5%"])
    table = w.root.get_by_role("table", name="Agent usage by project")
    expect(table.get_by_role("row").filter(has_text="Developer")).to_have_count(2)
    cost = w.root.get_by_role("figure", name="Cost")
    expect(cost.locator("li > :not(i)")).to_have_text(["Developer", "0.250", "100%"])
    w.page.set_viewport_size(dict(width=320, height=700))
    w.audit("usage-phone")
    w.field("Project").select_option(project)
    expect(developer.locator("small, b")).to_have_text(["2", "28.6%"])
    expect(table.get_by_role("row").filter(has_text="Developer")).to_have_count(1)


def queued_transfer(w):
    # An automatic check can transfer a queued card while the only Worker slot is occupied.
    home = w.home
    cfg = home.overview()["project"]["config"]
    cfg.update(name="Preview routes", slots=1)
    cfg["pipelines"]["approval"] = {**cfg["pipelines"]["develop"], "entry": "decision"}
    cfg["pipelines"]["gate"] = {
        "entry": "check",
        "states": {
            "check": {
                "operation": "prerequisites",
                "on": {"satisfied": {"pipeline": "develop"}, "pending": {"wait": "event"}},
            }
        },
    }
    project = home.service.projects.create(cfg, paused=False)
    home.service.operator(
        "card.create", dict(project=project, title="Prepare release", links={"task": "work:prepare"})
    )
    home.engine.dispatch()
    queued = home.service.operator(
        "card.create",
        dict(project=project, title="Publish release", links={"task": "work:publish"}, pipeline="gate"),
    )
    home.engine.dispatch()
    card = home.service.read("detail", {"card": queued})["card"]
    assert card["snapshot"] is None and card["active_pipeline"] == "develop"

    w.page.set_viewport_size(dict(width=1280, height=860))
    w.click("Refresh")
    w.nav("Cards")
    w.field("Project").select_option("")
    w.click("Filter")
    w.click("Restore defaults")
    w.click("Done")
    w.click("List")
    row = w.root.get_by_role("row").filter(has_text="Publish release")
    expect(row.get_by_role("button", name="develop / develop")).to_be_visible()
    outcome = row.locator(".gl-current-step").filter(has_text="gate / check")
    expect(outcome).to_contain_text("Check prerequisites")
    expect(outcome.locator(".gl-tag")).to_have_text("satisfied")
    w.audit("queued-transfer")
    outcome.get_by_role("button", name="gate / check").click()
    dialog = w.dialog(f"Card {card['name']}")
    expect(dialog.get_by_text("Waiting to start")).to_be_visible()
    expect(dialog.get_by_text("develop · Preview")).to_be_visible()
    previous = dialog.locator(".gl-current-step").filter(has_text="gate / check")
    expect(previous).to_contain_text("Check prerequisites")
    expect(previous.locator(".gl-tag")).to_have_text("satisfied")
    gate = dialog.get_by_role("list", name="gate steps")
    expect(gate.locator("li:focus .gl-map-id code")).to_have_text("check")
    expect(gate.locator("li:focus")).to_be_in_viewport()
    expect(gate.locator("[aria-current]")).to_have_count(0)
    dialog.get_by_role("heading", name="Publish release").scroll_into_view_if_needed()
    w.audit("queued-route")
    dialog.get_by_role("button", name="develop / develop").click()
    expect(dialog.locator(".gl-map .current")).to_be_focused()
    dialog.get_by_role("button", name="gate / check").click()
    expect(gate.locator("li")).to_be_focused()
    w.close()
    home.now += 10
    home.service.operator("card.edit", dict(project=project, card=queued, pipeline="approval"))
    return project


def check_branch(parent, child):
    elbow = child.locator(".gl-tree-elbow")
    border = child.evaluate("row => getComputedStyle(row).borderLeftColor")
    expect(elbow).to_have_css("border-left-style", "solid")
    expect(elbow).to_have_css("border-left-color", border)
    expect(elbow).to_have_css("border-bottom-color", border)
    expect(elbow).to_have_css("pointer-events", "none")
    start, line, end = parent.bounding_box(), elbow.bounding_box(), child.bounding_box()
    assert start["x"] < line["x"] < end["x"]
    assert abs(line["y"] - (start["y"] + start["height"])) <= 1
    assert abs(line["x"] + line["width"] - end["x"]) <= 1
    assert abs(line["y"] + line["height"] - (end["y"] + end["height"] / 2)) <= 1


def card_tree(w, project, manual, manual_title):
    def issue(number, title, *needs, priority=0):
        return w.home.service.operator(
            "card.create",
            dict(
                project=project,
                title=title,
                priority=priority,
                links=dict(task=f"https://github.com/demo/project/issues/{number}"),
                dependencies=list(needs),
            ),
        )

    w.home.now += 1
    draft = issue(48, "Draft updates", priority=5)
    review = issue(49, "Check the draft", manual, draft)
    release = issue(50, "Publish updates", review, priority=-1)
    w.click("Refresh")
    expect(w.button("List")).to_have_attribute("aria-pressed", "true")
    w.button("Tree").press("Enter")
    rows = w.root.locator(".gl-card-table tbody tr:has(.gl-name)")
    references = w.root.locator(".gl-card-references")
    expect(rows.locator(".gl-name")).to_have_text(
        ["#48 Draft updates", "#49 Check the draft", "#50 Publish updates", manual_title]
    )
    expect(references).to_have_text("Also needed by IDLE-49")
    expect(rows.nth(1)).not_to_contain_text("Needs")
    expect(rows.nth(1).locator(".gl-name")).to_have_accessible_description(re.compile(manual_title))
    left = [row.bounding_box()["x"] for row in rows.all()]
    assert left[0] == left[3] < left[1] < left[2]
    assert rows.first.bounding_box()["width"] > rows.nth(1).bounding_box()["width"]
    check_branch(rows.first, rows.nth(1))
    check_branch(rows.nth(1), rows.nth(2))
    check_branch(rows.last, references.first)
    w.audit("card-tree")
    rows.first.get_by_role("button", name="develop / develop").click()
    expect(w.dialog("Card IDLE-48").locator(".gl-map .current")).to_be_focused()
    w.has("develop · Preview")
    w.close()
    w.project_list()
    w.click(f"Open cards · {IDLE} · 4")
    expect(w.button("Tree")).to_have_attribute("aria-pressed", "true")
    w.click("Filter")
    w.field("Waiting for").select_option(draft)
    w.click("Done")
    expect(rows.locator(".gl-name")).to_have_text("#49 Check the draft")
    expect(references.first).to_have_accessible_description("Prerequisites")
    labels = ["IDLE-local-1", "IDLE-48"] if manual < draft else ["IDLE-48", "IDLE-local-1"]
    expect(references.first).to_have_text(f"Filtered open {', '.join(labels)}")
    expect(references.last).to_have_accessible_description("Dependents")
    expect(references.last).to_have_text("Filtered open IDLE-50")
    expect(references.first.locator(".gl-tree-join")).to_have_count(1)
    assert references.first.bounding_box()["x"] == references.last.bounding_box()["x"]
    expect(references.last.locator(".gl-tree-elbow")).to_have_count(1)
    w.click("Filter")
    w.click("Restore defaults")
    expect(w.field("Project")).to_have_value(project)
    w.field("Search cards").fill("updates")
    w.click("Done")
    expect(rows).to_have_count(2)
    expect(references).to_have_text(["Filtered open IDLE-49", "Filtered open IDLE-49"])
    assert rows.first.bounding_box()["x"] == rows.last.bounding_box()["x"]
    assert references.first.bounding_box()["x"] > rows.first.bounding_box()["x"]
    assert references.first.bounding_box()["height"] < rows.first.bounding_box()["height"]
    check_branch(rows.first, references.first)
    check_branch(rows.last, references.last)
    references.first.get_by_role("button", name="Open IDLE-49 · Check the draft").press("Enter")
    expect(w.dialog("Card IDLE-49")).to_contain_text("Check the draft")
    w.close()
    w.page.set_viewport_size(dict(width=320, height=700))
    w.click("Filter")
    w.click("Restore defaults")
    expect(w.field("Project")).to_have_value(project)
    w.click("Done")
    assert rows.first.bounding_box()["x"] < rows.nth(1).bounding_box()["x"]
    w.page.emulate_media(color_scheme="dark")
    check_branch(rows.first, rows.nth(1))
    w.audit("card-tree-phone")
    assert w.root.locator(".gl-card-table").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    w.click("List")
    expect(references).to_have_count(0)
    expect(w.root.locator(".gl-tree-lines")).to_have_count(0)
    expect(rows.locator(".gl-name")).to_have_text(
        ["Draft updates", manual_title, "Check the draft", "Publish updates"]
    )

    # A deep branch must keep moving right without pushing controls off the phone.
    for number in range(51, 57):
        release = issue(number, f"Follow-up {number}", release)
    w.click("Refresh")
    w.click("Tree")
    expect(rows).to_have_count(10)
    left = [row.bounding_box()["x"] for row in rows.all()]
    assert all(a < b for a, b in zip(left, left[1:-1]))
    assert w.root.locator(".gl-card-table").evaluate("e => e.scrollWidth <= e.clientWidth + 1")

    # The next sibling's line must cross the entire nested branch.
    issue(57, "Another draft task", draft, priority=-5)
    w.click("Refresh")
    expect(rows).to_have_count(11)
    join = rows.nth(1).locator(".gl-tree-join").bounding_box()
    guide = rows.nth(2).locator(".gl-tree-lines > span").first.bounding_box()
    last = rows.nth(9).locator(".gl-tree-elbow").bounding_box()
    assert abs(join["x"] - guide["x"]) <= 1
    assert abs(guide["x"] - last["x"]) <= 1
    expect(rows.last.locator(".gl-tree-lines")).to_have_count(0)

    # Hidden prerequisites group by card state even when a visible child follows.
    closed = issue(58, "Check spelling")
    with w.home.store.transaction() as tx:
        cards.finish(tx, tx.card(closed))
    w.home.service.operator(
        "card.dependencies", dict(project=project, card=review, dependencies=[manual, draft, closed])
    )
    w.click("Refresh")
    expect(references.first).to_have_text("Filtered closed IDLE-58")
    expect(references.first.locator(".gl-tree-join")).to_have_count(1)
    assert references.first.bounding_box()["x"] == rows.nth(2).bounding_box()["x"]
    w.click("Filter")
    w.field("Search cards").fill("Check the draft")
    w.click("Done")
    toolbar = w.field("Search all cards")
    for term in ("IDLE-58", "58"):
        toolbar.fill(term)
        # A second matching card may mention IDLE-58 among its dependencies.
        match = rows.filter(has=w.page.get_by_role("button", name="Copy card name IDLE-58", exact=True))
        expect(match).to_contain_text("#58 Check spelling")
    toolbar.fill("")
    expect(rows.locator(".gl-name")).to_have_text("#49 Check the draft")
    expect(references.first).to_have_text(f"Filtered open {', '.join(labels)}, closed IDLE-58")
    references.first.get_by_role("button", name="Open IDLE-58 · Check spelling").press("Enter")
    expect(w.dialog("Card IDLE-58")).to_contain_text("Check spelling")
    w.close()
    expect(rows).to_have_count(1)
    w.audit("card-tree-filtered-phone")


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
