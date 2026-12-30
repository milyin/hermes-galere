"""Follow a saved issue through intake on the combined Cards board."""

from playwright.sync_api import expect

from galere.manager import Manager

from .fake import Forge
from .usability import run_browser_tasks


def scenarios(w):
    home = w.home
    home.service.github = forge = Forge(lambda *args, **kw: None)
    home.scheduler(None, True, 1)

    def setup(name, repo, title):
        project = home.create(name=name, resources=[dict(type="github_repository", name=repo)])
        home.service.projects.pause(project, False)
        manager = Manager(home.store, project, forge)
        task, earlier, pending = (f"https://github.com/{repo}/issues/{n}" for n in (1, 12, 13))
        for url in (task, earlier, pending):
            forge.open(url)
        forge.issues[task]["title"] = title
        forge.issues[earlier].update(state="closed", state_reason="completed")
        forge.issues[pending]["title"] = "Rotate keys"
        card = manager.intake(dict(issue=task, dependencies=[earlier, pending], require_closed=[pending]))
        extra = f"https://github.com/{repo}/issues/2"
        forge.open(extra)
        forge.issues[extra]["title"] = "Document usage"
        sibling = manager.intake(dict(issue=extra, dependencies=[pending]))
        return manager, card, pending, title, repo, sibling

    portside = setup("Portside", "demo/project", "Measure key rotation")
    handbook = setup("Handbook", "team/guide", "Document key rotation")

    def press(name):
        w.button(name).press("Enter")

    def navigate(name):
        w.root.locator("nav").get_by_role("button", name=name, exact=True).press("Enter")

    keyboard = w.page.keyboard
    waiting = w.field("Waiting for")
    board = w.root.get_by_role("table", name="Cards")

    def dismiss_filter():
        keyboard.press("Escape")
        expect(w.button("Filter")).to_be_focused()

    press("Refresh")
    navigate("Cards")

    def check_intake(project, prefix, width, height):
        manager, card, pending, title, repo, sibling = project
        w.page.set_viewport_size(dict(width=width, height=height))
        press("Tree")
        w.field("Project").select_option(manager.project)
        press("Filter")
        w.field("Unmet prerequisites").select_option("some")
        w.field("Search cards").fill("rotation")
        waiting.press(repo[0])
        expect(waiting).to_have_value(pending)
        dismiss_filter()

        def open_dependent():
            opener = board.locator(".gl-name", has_text=title)
            opener.press("Enter")
            expect(w.dialog("Card " + prefix + "-1")).to_contain_text(card)
            keyboard.press("Escape")
            expect(opener).to_be_focused()

        open_dependent()
        manager.intake(dict(issue=pending))
        press("Refresh")
        expect(board.locator(".gl-card-references")).to_have_text("Filtered open " + prefix + "-13")
        press("Filter")
        expect(w.field("Search cards")).to_have_value("rotation")
        expect(waiting.locator("option:checked")).to_have_text(prefix + "-13 · Rotate keys")
        expect(waiting.locator("option")).to_have_count(2)
        waiting.focus()
        w.audit("waiting-for" if width == 1280 else "waiting-for-phone")
        dismiss_filter()

        toolbar = w.field("Search all cards")
        toolbar.fill("13")
        expect(board).to_contain_text(prefix + "-13")
        if width == 320:
            expect(board).to_contain_text("PORT-13")
        keyboard.press("ControlOrMeta+a")
        keyboard.press("Backspace")
        expect(board.locator(".gl-name")).to_have_text(repo + "#1 " + title)
        press("Filter")
        expect(w.field("Search cards")).to_have_value("rotation")
        dismiss_filter()

        for view in ("Tree", "List"):
            press(view)
            toolbar.fill("13")
            navigate("Projects")
            navigate("Cards")
            expect(w.button(view)).to_have_attribute("aria-pressed", "true")
            expect(toolbar).to_have_value("")
            expect(board.locator(".gl-name")).to_have_text(
                [repo + "#1 " + title if view == "Tree" else title]
            )
            press("Filter")
            expect(w.field("Search cards")).to_have_value("rotation")
            expect(w.field("Project")).to_have_value(manager.project)
            expect(w.field("Unmet prerequisites")).to_have_value("some")
            expect(waiting.locator("option:checked")).to_have_text(prefix + "-13 · Rotate keys")
            dismiss_filter()
            open_dependent()
        manager.dependencies(dict(card=sibling, dependencies=[]))

    def shared_issue():
        # A second project tracks the same issue on another branch with its own intake label.
        port, _, pending, *_ = portside
        library = home.create(
            name="Library",
            label="docs",
            resources=[dict(type="github_repository", name="demo/project", branch="docs")],
        )
        home.service.projects.pause(library, False)
        manager = Manager(home.store, library, forge)
        task = "https://github.com/demo/project/issues/3"
        forge.open(task, label="docs")
        forge.issues[task]["title"] = "Publish rotation notes"
        manager.intake(dict(issue=task, dependencies=[pending], priority=-1))
        press("Refresh")
        selected = waiting.locator("option:checked")

        def inspect_wait(owner):
            w.field("Project").select_option(owner)
            press("Filter")

        inspect_wait(library)
        expect(selected).to_contain_text("demo/project#13")
        dismiss_filter()
        inspect_wait(port.project)
        expect(selected).to_have_text("PORT-13 · Rotate keys")
        dismiss_filter()
        inspect_wait("")
        expect(selected).to_have_text("demo/project#13 · All projects")
        expect(waiting.locator("option", has_text="PORT-13")).to_have_count(1)
        dismiss_filter()
        expect(board.locator(".gl-name")).to_have_count(2)

        forge.issues[pending]["labels"] = [dict(name="docs")]
        manager.intake(dict(issue=pending))
        press("Refresh")
        for owner, prefix in ((library, "LIBR"), (port.project, "PORT")):
            inspect_wait(owner)
            expect(selected).to_have_text(prefix + "-13 · Rotate keys")
            expect(waiting.locator("option", has_text=prefix + "-13")).to_have_count(1)
            dismiss_filter()
        inspect_wait("")
        expect(selected).to_have_text("demo/project#13 · All projects")
        dismiss_filter()
        press("Tree")
        expect(board.locator(".gl-card-references")).to_have_text(
            ["Filtered open PORT-13", "Filtered open LIBR-13"]
        )
        press("Filter")
        waiting.focus()
        w.audit("waiting-shared")
        dismiss_filter()
        press("List")
        press("Filter")
        for prefix, title in (("PORT", "Measure key rotation"), ("LIBR", "Publish rotation notes")):
            waiting.select_option(label=prefix + "-13 · Rotate keys")
            dismiss_filter()
            expect(board.locator(".gl-name")).to_have_text([title])
            press("Filter")
        waiting.select_option(pending)
        dismiss_filter()
        expect(board.locator(".gl-name")).to_have_count(2)

    check_intake(portside, "PORT", 1280, 980)
    shared_issue()

    # Project shortcuts bypass the combined board's saved query and issue wait.
    port, _, pending, *_ = portside
    for overview in (False, True):
        navigate("Projects")
        if overview:
            press("Portside")
            press("Open cards 3")
        else:
            press("Open cards · Portside · 3")
        expect(board.locator(".gl-name")).to_have_count(3)
        press("Filter")
        expect(w.field("Search cards")).to_have_value("")
        expect(w.field("Project")).to_have_value(port.project)
        expect(waiting).to_have_value("")
        w.field("Search cards").fill("usage")
        dismiss_filter()
        expect(board.locator(".gl-name")).to_have_text(["Document usage"])
        if overview:
            navigate("Projects")
            navigate("Cards")
            press("Filter")
        else:
            press("Filter")
            press("Open cards")
        expect(w.field("Search cards")).to_have_value("rotation")
        expect(w.field("Project")).to_have_value(port.project)
        expect(waiting).to_have_value(pending)
        dismiss_filter()
        expect(board.locator(".gl-name")).to_have_count(1)
        w.field("Project").select_option("")
        expect(board.locator(".gl-name")).to_have_count(2)

    check_intake(handbook, "HAND", 320, 610)

    # Both repositories still have a #13. Dropping Project must not broaden the wait.
    w.field("Project").select_option("")
    expect(board.locator(".gl-name")).to_have_text("Document key rotation")
    manager, card, *_ = handbook
    manager.dependencies(dict(card=card, dependencies=[], require_closed=[]))
    press("Refresh")
    w.has("No cards match this view.")
    press("Filter")
    expect(waiting.locator("option:checked")).to_have_text("No longer waiting")
    dismiss_filter()


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
