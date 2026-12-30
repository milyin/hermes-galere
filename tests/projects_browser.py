"""Navigate two projects, edit cards and inspect history with the keyboard."""

from unittest.mock import patch

from playwright.sync_api import expect

from galere import runs
from galere.cards import finish

from .fake import ISSUE
from .usability import hold_reply, run_browser_tasks


def compact_navigation(w):
    """Check that the menu, context and section fit three rows at normal zoom."""
    viewport = w.page.viewport_size
    for width in (668, 1280):
        w.page.set_viewport_size(dict(width=width, height=388))
        bars = w.root.locator(".gl-head, .gl-tab-bar, .gl-time-window, .gl-history-tools")
        expect(bars).to_have_count(3)
        heights = bars.evaluate_all("bars => bars.map(b => b.offsetHeight)")
        assert max(heights) <= 56 and sum(heights) <= 140, (width, heights)
        print("Navigation heights", width, heights)
    w.page.set_viewport_size(viewport)


def visible_focus(control):
    expect(control).to_be_focused()
    expect(control).to_be_in_viewport(ratio=1)
    assert control.evaluate("el => el.matches(':focus-visible')")


def tab_to(keyboard, control, key="Tab", limit=30):
    # Allow for the scroll region, repository links and each project's counts.
    for _ in range(limit):
        keyboard.press(key)
        if control.evaluate("el => el.matches(':focus')"):
            break
    visible_focus(control)


def tab_in_filter(keyboard, control):
    # Firefox also tabs through the scrollable dialog body on small screens.
    tab_to(keyboard, control, limit=3)


def check_project_selector(w, first, second):
    """Follow Handbook through the header, then switch to Portside and back to the list."""
    selector = w.root.get_by_role("combobox", name="Project", exact=True)
    table = w.root.get_by_role("table", name="Projects")

    def navigate(name):
        w.root.locator("nav").get_by_role("button", name=name, exact=True).press("Enter")

    def check_selector(value, enabled=True):
        expect(selector).to_have_count(1)
        expect(selector).to_have_value(value)
        expect(selector).to_be_enabled(enabled=enabled)
        expect(selector).to_be_in_viewport(ratio=1)
        assert selector.bounding_box() == box

    for width in (320, 1280):
        w.page.set_viewport_size(dict(width=width, height=700))
        box = selector.bounding_box()

        navigate("Cards")
        selector.press("End")
        check_selector(second)
        expect(w.button("Open card Write the guide")).to_be_visible()
        expect(w.button("Open card Write the feature")).to_have_count(0)
        w.button("New card").press("Enter")
        expect(w.dialog("New card")).to_contain_text("Galère adds HAND-")
        w.page.keyboard.press("Escape")
        expect(w.button("New card")).to_be_focused()
        w.button("Filter").press("Enter")
        expect(w.dialog("Filter").get_by_label("Project", exact=True)).to_have_count(0)
        w.button("Done").press("Enter")
        navigate("Merge Queues")
        check_selector(second)
        expect(w.root.locator(".gl-panel-title").get_by_role("link")).to_have_text(
            ["team/docs", "team/guide"]
        )
        navigate("Stats")
        for tab in ("Timeline", "Events", "Usage", "Replies", "Runs and skips", "Event journal"):
            w.tab(tab)
            check_selector(second)
            if tab == "Runs and skips":
                expect(w.root.locator(".gl-history-table tbody tr")).to_contain_text("HAND-42")
        for page in ("Forum", "Settings"):
            navigate(page)
            check_selector(second, enabled=False)
        navigate("Projects")
        overview = w.root.get_by_role("tab", name="Overview")
        expect(overview).to_be_focused()
        expect(w.root.locator(".gl-breadcrumb strong")).to_have_text("Handbook")
        check_selector(second)
        selector.press("p")
        expect(w.root.locator(".gl-breadcrumb strong")).to_have_text("Portside")
        expect(overview).to_be_focused()
        check_selector(first)
        selector.press("Home")
        expect(table).to_be_visible()
        expect(selector).to_be_focused()
        check_selector("")

    w.button("Portside").press("Enter")
    w.button("All projects").press("Enter")
    expect(table).to_be_visible()
    expect(selector).to_be_focused()
    return selector


def check_project_focus(w, handbook, row):
    """Follow focus through both automation changes without targeting the next control."""
    keyboard = w.page.keyboard
    opener = w.button("Filter")
    search = w.field("Search projects")
    automation = w.field("Automation")
    pause = row.get_by_role("button", name="Pause project")
    start = row.get_by_role("button", name="Start automation")
    dialog = w.dialog("Start automation")

    def check_paused(paused):
        assert [p["paused"] for p in w.home.overview()["projects"]] == [False, paused]

    def start_project():
        # The offline GitHub fixture only serves demo/project.
        checks = {
            k: {"status": "ready"} for k in ("app", "permissions", "branch", "operator", "label", "umbrella")
        }
        reports = [
            dict(repository=repo, identity="example[bot]", checks=checks, ready=True)
            for repo in ("team/guide", "team/docs")
        ]
        with patch.object(w.home.service.apps, "verify", return_value=reports):
            w.button("Start project").press("Enter")
            expect(dialog).to_contain_text("Running")
        expect(w.button("Done")).to_be_enabled()
        w.has("No projects match these filters.")
        expect(dialog.get_by_role("heading", name="Automation started")).to_be_focused()

    def reset():
        w.home.service.projects.pause(handbook, False)
        w.button("Refresh").press("Enter")
        expect(pause).to_be_visible()

    for width, height in ((1280, 860), (320, 610)):
        w.page.set_viewport_size(dict(width=width, height=height))
        for query in ("", "team/docs"):
            opener.press("Enter")
            search.fill(query)
            automation.select_option("enabled")
            keyboard.press("Escape")
            visible_focus(opener)
            if query:
                expect(w.button("Portside")).to_have_count(0)
            tab_to(keyboard, pause)
            keyboard.press("Enter")
            expect(row).to_have_count(0)
            visible_focus(opener)
            check_paused(True)
            if query:
                w.has("No projects match these filters.")
                if width == 320:
                    w.audit("project-filter-focus")
            else:
                expect(w.button("Portside")).to_be_visible()

            keyboard.press("Enter")
            expect(search).to_have_value(query)
            expect(automation).to_have_value("enabled")
            tab_in_filter(keyboard, search)
            keyboard.press("Tab")
            visible_focus(automation)
            keyboard.press("End")
            expect(automation).to_have_value("paused")
            keyboard.press("Escape")
            visible_focus(opener)
            tab_to(keyboard, start)
            keyboard.press("Enter")
            expect(dialog).to_contain_text("Handbook")
            start_project()
            check_paused(False)
            keyboard.press("Escape")
            visible_focus(opener)
            keyboard.press("Enter")
            expect(search).to_have_value(query)
            expect(automation).to_have_value("paused")
            w.button("Clear").press("Enter")
            keyboard.press("Escape")

        # Keep the user's new target when the refresh arrives late.
        opener.press("Enter")
        automation.select_option("enabled")
        keyboard.press("Escape")
        tab_to(keyboard, pause)
        delayed = hold_reply(w, "overview")
        keyboard.press("Enter")
        w.page.wait_for_function("held => held.value", arg=delayed)
        expect(pause).to_be_focused()
        add = w.button("Add project")
        tab_to(keyboard, add, "Shift+Tab")
        delayed.evaluate("held => held.release()")
        expect(row).to_have_count(0)
        visible_focus(add)
        check_paused(True)
        reset()

        # Under All projects the same button stays focused, even with the notice visible.
        opener.press("Enter")
        w.button("Clear").press("Enter")
        keyboard.press("Escape")
        tab_to(keyboard, pause)
        keyboard.press("Enter")
        visible_focus(start)
        w.has("Project paused · current work can finish")
        keyboard.press("Enter")
        expect(dialog).to_contain_text("Handbook")
        keyboard.press("Escape")
        visible_focus(start)
        check_paused(True)
        if width == 1280:
            reset()


def check_card_actions(w):
    """Retry a blocked step without losing the keyboard inside or outside the card."""
    home = w.home
    project = home.create(name="Beacon", label="beacon", slots=1)
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    title = "Measure callback latency"
    home.service.operator("card.create", dict(project=project, title=title, links={"task": ISSUE}))
    keyboard = w.page.keyboard
    row = w.root.locator(".gl-card-table .gl-name", has_text=title)
    retry = w.button("Retry step")
    close = w.button("Close")

    def open_blocked(shortcut):
        home.engine.dispatch()
        home.finish("blocked", reason="Continue with the remaining 24 pairs.")
        w.button("Refresh").press("Enter")
        w.project_list()
        w.button(f"{shortcut} · Beacon · 1").press("Enter")
        row.press("Enter")
        expect(retry).to_be_visible()

    def delay_action(button):
        tab_to(keyboard, button)
        delayed = hold_reply(w, "detail")
        keyboard.press("Enter")
        w.page.wait_for_function("held => held.value", arg=delayed)
        expect(button).to_be_focused()
        return delayed

    for width, height in ((1280, 860), (320, 610)):
        w.page.set_viewport_size(dict(width=width, height=height))
        for shortcut in ("Open cards", "Blocked or waiting"):
            open_blocked(shortcut)
            tab_to(keyboard, retry)
            keyboard.press("Enter")
            expect(retry).to_have_count(0)
            if shortcut == "Blocked or waiting":
                w.has("No cards match this view.")
            visible_focus(close)
            if shortcut == "Open cards":
                w.audit("card-retry-focus" if width == 1280 else "card-retry-phone")
            keyboard.press("Escape")
            visible_focus(row if shortcut == "Open cards" else w.button("Filter"))
            expect(w.field("Project")).to_have_value(project)

        # A refresh removes the confirmation's opener while the card is inert.
        open_blocked("Open cards")
        delayed = delay_action(w.button("Take control"))
        tab_to(keyboard, w.button("Track as umbrella"))
        keyboard.press("Enter")
        cancel = w.button("Cancel")
        tab_to(keyboard, cancel)
        delayed.evaluate("held => held.release()")
        resume = w.button("Return to workflow")
        expect(resume).to_be_visible()
        visible_focus(cancel)
        keyboard.press("Escape")
        visible_focus(close)
        tab_to(keyboard, resume)
        keyboard.press("Enter")
        expect(retry).to_be_visible()

        # Respect focus moved before the retry's new details arrive.
        delayed = delay_action(retry)
        edit = w.button("Edit priority")
        tab_to(keyboard, edit, "Shift+Tab")
        delayed.evaluate("held => held.release()")
        expect(retry).to_have_count(0)
        visible_focus(edit)
        keyboard.press("Enter")
        priority = w.field("Priority")
        priority.fill("10000")
        w.button("Save priority").press("Enter")
        expect(priority).to_have_attribute("aria-invalid", "true")
        visible_focus(priority)
        keyboard.press("Escape")
        w.button("Discard changes").press("Enter")
        visible_focus(edit)
        keyboard.press("Escape")
        visible_focus(row)

    home.service.projects.pause(project, True)


def check_running_focus(w):
    """Let the Stats poll remove a focused task, then use Space to find it again."""
    home = w.home
    project = home.create(name="Harbor", slots=2, label="harbor")
    home.service.projects.pause(project, False)
    keyboard = w.page.keyboard
    w.page.clock.install()
    running = w.field("Running tasks only")
    rows = w.root.locator(".gl-task-row")
    runs_heading = w.button("Runs · Harbor")
    slots = w.root.locator(".gl-axis-row:has(.gl-slot-tracks) > div:first-child")
    total = w.root.get_by_text("tokens in view", exact=False)
    dialog = w.dialog("Developer")

    def start_pair(trial):
        home.scheduler(None, True, 1)
        titles = {}
        for name in ("Review navigation", "Update the guide"):
            title = f"{name} ({trial})"
            card = home.service.operator(
                "card.create", dict(project=project, title=title, links={"task": f"work:{home.now}"})
            )
            titles[card] = title
            home.now += 1
        home.engine.dispatch()
        w.button("Refresh").press("Enter")
        w.project_list()
        w.button("Stats · Worker slots 2 / 2 · Harbor").press("Enter")
        w.field("Interval").select_option("3600")
        expect(rows).to_have_count(2)
        runs_heading.press("Space")
        return [titles[run["card"]] for run in home.pending]

    def focus_task(title, mode):
        row = rows.filter(has_text=title)
        tab_to(keyboard, w.button(title), "Shift+Tab")
        if mode != "title":
            keyboard.press("Tab")
            expect(row.locator(".gl-lane-events")).to_be_focused()
        if mode == "inspect":
            keyboard.press("Enter")
            expect(dialog).to_be_focused()
        return row

    def finish_and_poll():
        home.now += 10
        turn = home.finish("blocked", reason="Waiting for instructions")
        w.page.clock.fast_forward(15000)
        return turn["id"]

    def check_history(row, run):
        visible_focus(running)
        expect(running).to_be_checked()
        tracks = slots.text_content()
        usage = total.text_content()
        keyboard.press("Space")
        expect(row).to_contain_text("312 tokens")
        expect(w.field("Project")).to_have_value(project)
        expect(w.field("Interval")).to_have_value("3600")
        expect(runs_heading).to_have_attribute("aria-expanded", "false")
        expect(slots).to_have_text(tracks)
        expect(total).to_have_text(usage)
        lane = row.locator(".gl-lane-events")
        lane.press("Enter")
        group = w.root.locator(".gl-timeline-events")
        change = group.locator('button[aria-label*="Status change"]')
        change.press("Enter")
        expect(w.dialog("Status change")).to_contain_text(run)
        keyboard.press("Escape")
        expect(change).to_be_focused()
        worker = group.locator('button[aria-label*=" · Developer · blocked · "]')
        worker.press("Enter")
        expect(dialog).to_contain_text(run)
        keyboard.press("Escape")
        expect(worker).to_be_focused()
        keyboard.press("Escape")
        expect(lane).to_be_focused()
        running.press("Space")
        tab_to(keyboard, runs_heading)

    for width in (320, 1280):
        w.page.set_viewport_size(dict(width=width, height=700))
        for mode in ("title", "lane", "inspect"):
            pair = start_pair(f"{mode} {width}")
            for remaining, title in zip((1, 0), pair, strict=True):
                row = focus_task(title, mode)
                run = finish_and_poll()
                expect(row).to_have_count(0)
                expect(rows).to_have_count(remaining)
                if mode == "inspect":
                    expect(dialog).to_be_focused()
                    keyboard.press("Escape")
                if not remaining:
                    w.has("No cards in this interval are running now.")
                    if mode == "inspect" and width == 320:
                        w.audit("running-task-focus")
                check_history(row, run)

        # A late reply must respect a new target, including an open surviving lane.
        first, second = start_pair(f"delayed {width}")
        for title in (first, second):
            row = focus_task(title, "lane")
            delayed = hold_reply(w, "stats")
            finish_and_poll()
            w.page.wait_for_function("held => held.value", arg=delayed)
            tab_to(keyboard, runs_heading)
            if title == first:
                survivor = focus_task(second, "inspect")
            delayed.evaluate("held => held.release()")
            expect(row).to_have_count(0)
            if title == first:
                expect(dialog).to_be_focused()
                keyboard.press("Escape")
                expect(survivor.locator(".gl-lane-events")).to_be_focused()
                keyboard.press("Tab")
            visible_focus(runs_heading)


def recover_card(w, card, project, query, replacement, opener, view):
    """Continue from Escape without focusing anything through Playwright."""
    keyboard = w.page.keyboard
    w.has("No cards match this view.")
    visible_focus(w.button("Edit"))
    keyboard.press("Escape")
    visible_focus(w.button("Filter"))
    expect(w.button(view)).to_have_attribute("aria-pressed", "true")
    if not project:
        expect(w.root.locator("nav [aria-current]")).to_have_text("Cards")
        w.audit("card-filter-focus")

    keyboard.press("Enter")
    search = w.field("Search cards")
    expect(search).to_have_value(query)
    if project:
        expect(w.field("Project")).to_have_value(project)
    tab_in_filter(keyboard, search)
    keyboard.press("ControlOrMeta+a")
    keyboard.type(replacement)
    keyboard.press("Escape")
    visible_focus(w.button("Filter"))
    reopen_card(w, card, opener)


def reopen_card(w, card, opener):
    """Tab from Filter through Columns, New card and the scroll region."""
    keyboard = w.page.keyboard
    for _ in range(4):
        keyboard.press("Tab")
    visible_focus(opener)
    keyboard.press("Enter")
    expect(w.root.get_by_role("dialog")).to_contain_text(card)


def phone_edits(w, card, project, name, renamed, title, revised):
    keyboard = w.page.keyboard
    if project:
        w.field("Project").select_option(project)
    w.button("Filter").press("Enter")
    w.field("Search cards").fill(name)
    keyboard.press("Escape")
    opener = w.button("Open card " + title)
    opener.press("Enter")
    expect(w.dialog("Card " + name)).to_contain_text(card)
    w.button("Edit").press("Enter")
    w.field("Title").fill(revised)
    w.button("Save card").press("Enter")
    w.has("Card updated")
    visible_focus(w.button("Edit"))
    keyboard.press("Escape")
    updated = w.button("Open card " + revised)
    visible_focus(updated)

    keyboard.press("Enter")
    w.button("Edit").press("Enter")
    w.field("Card name").fill(renamed)
    keyboard.press("Escape")
    w.button("Discard changes").press("Enter")
    visible_focus(w.button("Edit"))
    keyboard.press("Escape")
    visible_focus(updated)

    keyboard.press("Enter")
    w.button("Edit").press("Enter")
    expect(w.field("Card name")).to_have_value(name)
    w.field("Card name").fill(renamed)
    w.button("Save card").press("Enter")
    w.has("Card updated")
    expect(w.dialog("Card " + renamed)).to_contain_text(card)
    recover_card(w, card, project, name, renamed, updated, "List")
    keyboard.press("Escape")
    visible_focus(updated)


def toolbar_rename(w, card):
    """Close details before the refreshed results remove the opener."""
    keyboard = w.page.keyboard
    toolbar = w.field("Search all cards")
    toolbar.fill("HAND-edited")
    opener = w.button("Open card Draft the guide")
    opener.press("Enter")
    w.button("Edit").press("Enter")
    w.field("Card name").fill("HAND-revised")
    delayed = hold_reply(w, "overview")
    w.button("Save card").press("Enter")
    w.has("Card updated")
    w.page.wait_for_function("held => held.value", arg=delayed)
    visible_focus(w.button("Edit"))
    keyboard.press("Escape")
    visible_focus(opener)
    delayed.evaluate("held => held.release()")
    w.has("No cards match this search.")
    visible_focus(toolbar)
    expect(toolbar).to_have_value("HAND-edited")
    expect(w.button("List")).to_have_attribute("aria-pressed", "true")
    keyboard.press("ControlOrMeta+a")
    keyboard.type("HAND-revised")
    keyboard.press("Tab")
    visible_focus(w.button("Filter"))
    reopen_card(w, card, opener)
    keyboard.press("Escape")
    visible_focus(opener)


def check_card_search(w, handbook=None):
    """Use the Portside shortcut in List or the Handbook selection in Tree."""
    keyboard = w.page.keyboard
    toolbar = w.field("Search all cards")
    query = w.field("Search cards")
    opener = w.button("Filter")
    dialog = w.dialog("Filter")
    view = w.button("Tree" if handbook else "List")
    saved = "guide" if handbook else "feature"
    other = "PORT-42" if handbook else "HAND-42"
    board = w.root.get_by_role("table", name="Cards")

    def check_saved_view():
        expect(view).to_have_attribute("aria-pressed", "true")
        expect(toolbar).to_have_value("")
        expect(board).to_contain_text("HAND-42" if handbook else "PORT-42")
        expect(board).not_to_contain_text(other)

    for width, height in ((1280, 860), (320, 610)):
        w.page.set_viewport_size(dict(width=width, height=height))
        opener.press("Enter")
        if handbook:
            expect(w.field("Project")).to_have_value(handbook)
        query.fill(saved)
        keyboard.press("Escape")
        expect(opener).to_be_focused()
        check_saved_view()
        if handbook:
            toolbar.fill("port-42")
            expect(board).to_contain_text("PORT-42")
            expect(board).not_to_contain_text("HAND-42")
        toolbar.fill("42")
        expect(view).to_have_attribute("aria-pressed", "true")
        expect(board).to_contain_text("PORT-42")
        expect(board).to_contain_text("HAND-42")
        if handbook:
            expect(w.button("Open card demo/project#42 Write the feature")).to_be_visible()
            expect(w.button("Open card team/guide#42 Write the guide")).to_be_visible()
            w.audit("card-search-phone" if width == 320 else "card-search-desktop")

        keyboard.press("Tab")
        expect(opener).to_be_focused()
        keyboard.press("Enter")
        expect(dialog).to_contain_text("Filters paused")
        expect(dialog).to_contain_text("2 of 2 cards")
        expect(query).to_have_value(saved)
        if handbook:
            expect(w.field("Project")).to_have_value(handbook)
        tab_in_filter(keyboard, w.button("Clear toolbar search"))
        keyboard.press("Enter")
        visible_focus(query)
        expect(query).to_have_value(saved)
        expect(dialog).to_contain_text("1 of 2 cards")
        keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        visible_focus(opener)
        check_saved_view()

        toolbar.fill("no-such-card")
        w.has("No cards match this search.")
        w.button("Clear search").press("Enter")
        visible_focus(toolbar)
        check_saved_view()

        opener.press("Enter")
        expect(query).to_have_value(saved)
        query.fill(other)
        w.button("Done").press("Enter")
        w.button("Search without filters").press("Enter")
        visible_focus(toolbar)
        expect(toolbar).to_have_value(other)
        expect(view).to_have_attribute("aria-pressed", "true")
        expect(board).to_contain_text(other)
        expect(board).not_to_contain_text("HAND-42" if handbook else "PORT-42")
        toolbar.fill("")
        w.has("No cards match this view.")
        expect(view).to_have_attribute("aria-pressed", "true")
        opener.press("Enter")
        expect(query).to_have_value(other)
        if handbook:
            expect(w.field("Project")).to_have_value(handbook)
        query.fill("")
        w.button("Done").press("Enter")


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
        resources=[
            {"type": "github_repository", "name": "team/guide"},
            {"type": "github_repository", "name": "team/docs", "branch": "release"},
        ],
    )
    home.scheduler(None, True, 1)
    cards = {}
    for project, repo, title in (
        (first, "demo/project", "Write the feature"),
        (second, "team/guide", "Write the guide"),
    ):
        home.service.projects.pause(project, False)
        cards[project] = home.service.operator(
            "card.create",
            dict(project=project, title=title, links={"task": f"https://github.com/{repo}/issues/42"}),
        )

    def check_references(project, name):
        board = w.root.get_by_role("table", name="Cards")
        expect(board).to_contain_text(name)
        expect(board).not_to_contain_text(cards[project][:7])
        press("Filter")
        search = w.field("Search cards")
        for reference in (name.lower(), cards[project]):
            search.fill(reference)
            expect(board.locator("tbody tr")).to_have_count(1)
            expect(board).to_contain_text(name)
        search.fill("")
        press("Done")

    home.engine.dispatch()
    press("Refresh")
    table = w.root.get_by_role("table", name="Projects")
    row = table.get_by_role("row").filter(has_text="Handbook")
    expect(row.get_by_role("link", name="team/docs")).to_have_attribute(
        "href", "https://github.com/team/docs"
    )
    expect(row).to_contain_text("release")
    expect(row.get_by_role("cell").nth(1).get_by_role("button")).to_have_text("1")
    selector = check_project_selector(w, first, second)
    w.page.set_viewport_size(dict(width=320, height=610))
    check_project_focus(w, second, row)
    w.audit("projects-phone")
    w.button("Portside").press("Enter")
    tabs = w.root.get_by_role("tablist", name="Project pages").get_by_role("tab")
    expect(tabs).to_have_text(["Overview", "Workflow", "Settings"])
    expect(tabs.first).to_be_focused()
    tabs.first.press("ArrowRight")
    expect(tabs.nth(1)).to_be_focused()
    tabs.nth(1).press("End")
    expect(w.field("Project name")).to_have_value("Portside")
    compact_navigation(w)
    w.field("Project name").fill("Draft")
    selector.press("End")
    w.dialog("Discard changes").wait_for()
    press("Cancel")
    expect(selector).to_be_focused()
    expect(selector).to_have_value(first)
    expect(w.field("Project name")).to_have_value("Draft")
    tabs.last.press("Home")
    w.dialog("Discard changes").wait_for()
    press("Cancel")
    expect(w.field("Project name")).to_have_value("Draft")
    navigate("Cards")
    press("Discard changes")
    expect(selector).to_have_value(first)
    selector.select_option("")
    w.button("Open card Write the feature").wait_for()
    w.button("Open card Write the guide").wait_for()
    check_references(first, "PORT-42")
    check_references(second, "HAND-42")
    toolbar = w.field("Search all cards")
    w.project_list()
    press("Portside")
    press("Open cards 1")
    check_card_search(w)
    w.project_list()
    navigate("Cards")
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
    press("List")
    phone_edits(w, cards[second], second, "HAND-42", "HAND-edited", "Write the guide", "Draft the guide")
    toolbar_rename(w, cards[second])
    w.project_list()
    press("Open cards · Handbook · 1")
    phone_edits(w, cards[second], None, "HAND-revised", "HAND-42", "Draft the guide", "Write the guide")
    navigate("Projects")
    navigate("Cards")
    press("Tree")
    check_card_search(w, handbook=second)
    w.page.set_viewport_size(dict(width=1280, height=860))
    press("Filter")
    w.field("Search cards").fill("Write")
    press("Done")
    guide.press("Enter")
    expect(w.dialog("Card HAND-42")).to_contain_text(cards[second])
    press("Edit")
    expect(w.dialog("Edit card")).to_contain_text("once another card exists in this project")
    w.field("Title").fill("Publish the guide")
    press("Save card")
    w.has("Card updated")
    published = w.button("Open card team/guide#42 Publish the guide")
    recover_card(w, cards[second], second, "Write", "Publish", published, "Tree")
    w.page.keyboard.press("Escape")
    visible_focus(published)
    w.page.set_viewport_size(dict(width=320, height=610))
    navigate("Stats")
    w.has("Timeline")
    w.has("Machine health · shared")
    compact_navigation(w)
    w.root.get_by_role("tab", name="Timeline").press("End")
    w.root.get_by_role("tab", name="Event journal").press("ArrowLeft")
    history = w.root.locator(".gl-history-table tbody tr")
    expect(history).to_have_count(1)
    expect(history).to_contain_text("HAND-42")
    selector.select_option("")
    expect(history).to_have_count(2)
    for project, name in ((first, "PORT-42"), (second, "HAND-42")):
        run = history.filter(has_text=name)
        expect(run).to_have_count(1)
        expect(run).not_to_contain_text(cards[project][:7])
    compact_navigation(w)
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
    expect(selector).to_have_value(first)
    w.has("No cards match this view.")
    selector.select_option(second)
    expect(feature).to_have_count(0)
    published.wait_for()

    def shortcut(label, *, overview):
        w.project_list()
        if overview:
            press("Portside")
            press(f"{label} 1")
        else:
            press(f"{label} · Portside · 1")
        expect(w.root.locator("nav [aria-current]")).to_have_text("Cards")
        expect(w.button("Tree")).to_be_focused()
        expect(feature).to_be_visible()
        expect(w.root.locator(".gl-card-table tbody .gl-name")).to_have_count(1)
        if label == "Open cards":
            w.audit(f"project-cards-{w.page.viewport_size['width']}")
            check_references(first, "PORT-42")
        # Toolbar search pauses the project shortcut without changing the saved Tree filter.
        toolbar.fill("HAND-42")
        expect(published).to_be_visible()
        expect(feature).to_have_count(0)
        published.press("Enter")
        expect(w.dialog("Card HAND-42")).to_contain_text(cards[second])
        press("Edit")
        expect(w.dialog("Edit card")).to_contain_text("Galère adds HAND-")
        w.page.keyboard.press("Escape")
        w.page.keyboard.press("Escape")
        expect(published).to_be_focused()
        expect(selector).to_have_value(first)
        toolbar.fill("42")
        expect(feature).to_be_visible()
        expect(published).to_be_visible()
        toolbar.press("Tab")
        expect(w.button("Filter")).to_be_focused()
        w.page.keyboard.press("Enter")
        expect(w.dialog("Filter")).to_contain_text("Filters paused")
        expect(w.field("Project")).to_have_value(first)
        w.page.keyboard.press("Escape")
        expect(w.button("Filter")).to_be_focused()
        w.page.keyboard.press("Shift+Tab")
        expect(toolbar).to_be_focused()
        toolbar.press("ControlOrMeta+a")
        toolbar.press("Backspace")
        expect(toolbar).to_be_focused()
        expect(feature).to_be_visible()
        expect(published).to_have_count(0)
        feature.press("Enter")
        expect(w.dialog("Card PORT-42")).to_contain_text(cards[first])
        w.page.keyboard.press("Escape")
        expect(feature).to_be_focused()
        press("Filter")
        expect(w.field("Project")).to_have_value(first)
        expect(w.button(label)).to_have_attribute("aria-pressed", "true")
        press(label)
        expect(w.field("Project")).to_have_value(first)
        w.page.keyboard.press("Escape")
        expect(w.button("Filter")).to_be_focused()
        w.has("No cards match this view.")
        selector.select_option(second)
        expect(feature).to_have_count(0)
        expect(published).to_be_visible()

    # A saved query and a duplicate issue number must not redirect either shortcut.
    completed = home.service.operator(
        "card.create", dict(project=first, title="Earlier task", links={"task": "work:earlier"})
    )
    with home.store.transaction() as tx:
        finish(tx, tx.card(completed))
    home.provision(None, "GitHubManager", first)
    assert home.engine.now(first, "intake")
    assert home.pending[-1]["kind"] == "staff"
    press("Refresh")
    running = w.field("Running tasks only")
    for width in (320, 1280):
        w.page.set_viewport_size(dict(width=width, height=700))
        shortcut("Open cards", overview=width == 320)
        shortcut("Processing", overview=width == 1280)
        w.project_list()
        if width == 320:
            press("Stats · Worker slots 1 / 1 · Portside")
        else:
            press("Portside")
            w.audit(f"overview-{width}")
            press("Stats · Worker slots 1 / 1")
        expect(w.root.locator("nav [aria-current]")).to_have_text("Stats")
        expect(w.root.get_by_role("tab", name="Timeline")).to_be_focused()
        expect(w.field("Project")).to_have_value(first)
        expect(w.root.locator(".gl-time-window").get_by_role("checkbox")).to_be_checked()
        expect(w.button("Tasks · Portside")).to_have_attribute("aria-expanded", "true")
        expect(w.root.locator(".gl-task-row")).to_have_count(1)
        expect(w.button("Write the feature")).to_be_visible()
        shared = w.button("Shared statistics")
        shared.press("Enter")
        expect(shared).to_have_attribute("aria-expanded", "false")
        expect(running).to_be_checked()
        running.press("Space")
        expect(running).to_be_focused()
        expect(w.button("Earlier task")).to_be_visible()
        running.press("Space")
        expect(w.button("Earlier task")).to_have_count(0)
        expect(shared).to_have_attribute("aria-expanded", "false")
        shared.press("Enter")
        expect(shared).to_have_attribute("aria-expanded", "true")
        expect(w.root.locator(".gl-task-row")).to_have_count(1)
        w.audit(f"running-cards-{width}")

    # Keep the filter through refresh as both cards finish, even with Staff still active.
    turns = {}
    for _ in range(2):
        turn = home.finish("blocked", reason="Waiting for instructions")
        turns[turn["project"]] = turn
    press("Refresh")
    w.has("No cards in this interval are running now.")
    expect(running).to_be_checked()
    w.project_list()
    press("Portside")
    press("Stats · Worker slots 0 / 1")
    w.has("No cards in this interval are running now.")
    running.press("Space")
    expect(w.root.locator(".gl-task-row")).to_have_count(2)
    expect(w.button("Write the feature")).to_be_visible()
    home.finish()  # GitHub Manager
    press("Refresh")
    for overview in (False, True):
        shortcut("Blocked or waiting", overview=overview)

    # Both projects use develop. A run opened from Forum has no board selection.
    assert turns[first]["config"]["pipeline"] == turns[second]["config"]["pipeline"] == "develop"
    topic = "Check the Handbook turn"
    home.service.operator(
        "forum.create",
        dict(project=second, run=turns[second]["id"], title=topic, body="@Technician Check the run."),
    )

    def check_run(owner):
        dialog = w.root.get_by_role("dialog")
        expect(dialog).to_contain_text("Result for Developer")
        expect(dialog).to_contain_text(owner)
        expect(dialog).to_contain_text("develop")

    def original_run():
        navigate("Forum")
        press(topic)
        press("Original run log")
        check_run("Handbook")

    original_run()
    press("Current pipeline")
    expect(w.root.locator(".gl-breadcrumb strong")).to_have_text("Handbook")
    expect(w.root.get_by_role("region", name="Pipeline develop")).to_be_visible()

    # Retained evidence must never link to Portside's same-named pipeline.
    project = home.service.read("overview", {"project": second})["project"]
    cfg = project["config"]
    cfg["pipelines"]["build"] = cfg["pipelines"].pop("develop")
    cfg["default_pipeline"] = "build"
    home.service.operator(
        "configure",
        dict(project=second, revision=project["revision"], config=cfg, rename_pipelines={"develop": "build"}),
    )
    w.project_list()
    press("Portside")
    expect(w.root.locator(".gl-breadcrumb strong")).to_have_text("Portside")
    original_run()
    expect(w.button("Current pipeline")).to_have_count(0)
    w.page.keyboard.press("Escape")

    # The combined board must still open Handbook's captured develop route,
    # even with Portside selected and Handbook's saved route renamed.
    navigate("Cards")
    w.field("Search all cards").fill("HAND-42")
    row = w.root.get_by_role("row").filter(has_text="Publish the guide")
    links = row.get_by_role("button", name="develop / develop")
    expect(links).to_have_count(2)
    for link in (links.last, links.first):
        link.press("Enter")
        dialog = w.root.get_by_role("dialog")
        expect(dialog).to_contain_text("Publish the guide")
        expect(dialog.locator(".gl-map li:focus .gl-map-id code")).to_have_text("develop")
        w.page.keyboard.press("Escape")
        expect(link).to_be_focused()

    w.project_list()
    press("Portside")
    expect(w.root.locator(".gl-breadcrumb strong")).to_have_text("Portside")
    with patch("galere.host.unregister"):
        home.service.remove(second)
    press("Refresh")
    navigate("Stats")
    selector.select_option("")
    w.root.get_by_role("tab", name="Runs and skips").press("Enter")
    removed = history.filter(has_text="Removed project")
    expect(removed).to_contain_text("HAND-42")
    expect(removed).not_to_contain_text(cards[second][:7])
    removed.get_by_role("button", name="View run").press("Enter")
    check_run("Removed project")
    expect(w.button("Current pipeline")).to_have_count(0)
    w.page.keyboard.press("Escape")
    w.root.get_by_role("tab", name="Event journal").press("Enter")
    events = w.root.locator(".gl-event").filter(has_text="Removed project")
    events.get_by_title("View session output").first.press("Enter")
    check_run("Removed project")
    expect(w.button("Current pipeline")).to_have_count(0)

    w.page.keyboard.press("Escape")

    check_card_actions(w)
    check_running_focus(w)

    # The slot is occupied before claim and released before verification retries.
    home.service.operator(
        "card.create", dict(project=first, title="Check evidence", links={"task": "work:evidence"})
    )
    with patch.object(home, "start") as launch:
        home.engine.dispatch()
    (reserved,) = launch.call_args.args
    press("Refresh")
    w.project_list()
    expect(w.button("Processing · Portside · 1")).to_be_visible()
    press("Stats · Worker slots 1 / 1 · Portside")
    w.has("No cards in this interval are running now.")
    home.start(reserved)
    press("Refresh")
    expect(w.button("Check evidence")).to_be_visible()
    usage = w.root.locator(".gl-task-row").filter(has_text="Check evidence").locator(".gl-lane-name small")
    expect(usage).to_have_text("Tokens pending")
    run = home.pending.pop()
    assert runs.defer_check(home.store, run, "reply", {"tokens": 20, "token_status": "complete"})
    home.now += 61
    home.engine.reconcile()
    retry = home.pending[-1]
    assert retry["state"] == "running" and retry["context"]["pending_check"]
    press("Refresh")
    w.project_list()
    expect(w.button("Processing · Portside · 0")).to_be_visible()
    expect(w.button("Verifying reply 1 · Portside")).to_be_visible()
    press("Stats · Worker slots 0 / 1 · Portside")
    w.has("No cards in this interval are running now.")
    running.press("Space")
    expect(w.button("Check evidence")).to_be_visible()
    expect(usage).to_have_text("20 tokens")


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
