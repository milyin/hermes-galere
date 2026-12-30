"""Exercise a real WebApp discussion with deterministic, profile-bound Staff calls."""

from pathlib import Path

from playwright.sync_api import expect

from .usability import run_browser_tasks


def project_topics(w, project, card, call):
    home = w.home
    app = home.service
    home.now += 1
    handbook = home.create(name="Handbook")
    title = "Portside release checklist"
    guides = [f"Handbook chapter {n}" for n in range(1, 5)]
    shared = "Installation updates"

    def create(scope, name, **links):
        return app.operator(
            "forum.create", dict(project=scope, title=name, body="@Technician Please check.", **links)
        )

    port = create(project, title, card=card)
    others = [create(handbook, name) for name in guides]
    installation = create("", shared)

    def press(name):
        w.button(name).press("Enter")

    def overview(name):
        press("Projects")
        w.root.locator(".gl-project-selector").select_option(label=name)
        expect(w.root.locator(".gl-breadcrumb strong")).to_have_text(name)

    def check_filter(scope, audience, status):
        press("Filter")
        expect(w.dialog("Filter").get_by_label("Project", exact=True)).to_have_value(scope)
        expect(w.field("Participants")).to_have_value(audience)
        expect(w.field("Status")).to_have_value(status)
        press("Done")

    topics = w.root.locator(".gl-topic-title")
    badge = w.root.locator("nav .gl-nav-count")
    viewport = w.page.viewport_size
    press("Refresh")
    for width in (1280, 320):
        w.page.set_viewport_size(dict(width=width, height=720))
        overview("Portside")
        expect(topics).to_have_text([title])
        overview("Handbook")
        expect(topics).to_have_text(guides[::-1])
        press("View in Forum · 4")
        check_filter(handbook, "mine", "open")
        expect(topics).to_have_text(guides[::-1])
        overview("Portside")
        expect(topics).to_have_text([title])
        w.audit(f"project-topics-{width}")
        press("View in Forum · 1")
        check_filter(project, "mine", "open")
        expect(topics).to_have_text([title])
        press(title)
        press("Card · Update release notes")
        expect(w.dialog("Card PORT-7")).to_be_visible()
        w.page.keyboard.press("Escape")
        press("← Forum topics")
        expect(topics).to_have_text([title])
        overview("Portside")
        press(title)
        press("← Forum topics")
        check_filter(project, "mine", "open")
        expect(topics).to_have_text([title])
        overview("Portside")
        press("Forum")
        check_filter("*", "all", "open")
        expect(topics).to_have_text([shared, *reversed(guides), title])

    call("Technician", "reply", topic=installation, body="Updated.")
    call("Technician", "close", topic=port, body="Checklist complete.")
    press("Refresh")
    expect(badge).to_have_text("2 unread topics")
    overview("Handbook")
    press("View in Forum · 4")
    check_filter(handbook, "mine", "open")
    overview("Portside")
    expect(topics).to_have_text([title])
    press("View in Forum · 1")
    check_filter(project, "mine", "all")
    press(title)
    w.contains("Checklist complete.")
    expect(badge).to_have_text("1 unread topic")
    overview("Portside")
    expect(w.root.get_by_text("Your Forum topics")).to_have_count(0)
    expect(topics).to_have_count(0)
    expect(badge).to_have_text("1 unread topic")
    for key in [*others, installation]:
        app.operator("forum.close", dict(topic=key))
    w.page.set_viewport_size(viewport)


def cross_project_topics(w, portside):
    """The card owns the filtered inbox even when the header points elsewhere."""
    app = w.home.service
    harbor = w.home.create(name="Harbor")
    card = app.operator(
        "card.create",
        dict(
            project=harbor,
            title="Check the lock",
            links={"task": "https://github.com/demo/project/issues/42"},
        ),
    )
    w.click("Refresh")
    w.nav("Cards")
    header = w.root.locator(".gl-project-selector")
    header.select_option(portside)
    owner = w.root.locator("main").get_by_label("Project", exact=True)
    picker = w.field("Link a card (optional)")

    def check_form():
        expect(owner).to_be_disabled()
        expect(owner).to_have_value(harbor)
        expect(picker).to_be_disabled()
        expect(picker).to_have_value(card)
        expect(picker.locator("option:checked")).to_have_text("HARB-42 · Check the lock")

    for entry, width in (("New topic", 1280), ("All topics for this card", 320)):
        if entry == "All topics for this card":
            # The sixth topic exposes the link to the full inbox.
            for n in range(5):
                app.operator("forum.create", dict(project=harbor, card=card, body=f"@Technician Check {n}"))
        w.page.set_viewport_size(dict(width=width, height=800))
        w.field("Search all cards").fill("HARB-42")
        w.click("Open card Check the lock")
        w.click(entry)
        if entry == "New topic":
            check_form()
            w.click("Cancel")
        expect(w.button("Copy card name HARB-42")).to_be_visible()
        expect(header).to_be_disabled()
        expect(header).to_have_value(portside)
        w.click("New topic")
        check_form()
        title = f"Check lock via {entry}"
        w.field("Topic title (optional)").fill(title)
        w.field("Message").fill("@Technician Please advise.")
        w.click("Create topic")
        expect(w.button("Card · Check the lock")).to_be_visible()
        topic = app.read("forum.list", {"card": card})["rows"][0]
        assert topic["project"] == harbor and topic["card"] == card
        assert topic["title"] == title
        w.nav("Cards")
        expect(header).to_have_value(portside)
        expect(w.button("Open card Update release notes")).to_be_visible()
        expect(w.button("Open card Check the lock")).to_have_count(0)


def scenarios(w):
    home = w.home
    app = home.service
    w.nav("Forum")
    w.contains("No open topics")
    assert w.link("How mentions work").path.endswith("/docs/forum/")
    w.click("New topic")
    w.field("Topic title (optional)").fill("Why did this turn stop?")
    message = w.field("Message")
    options = w.root.get_by_role("listbox", name="Mention Staff")
    message.fill("mail@Tech")
    expect(options).to_have_count(0)
    message.fill("@")
    expect(options.get_by_role("option")).to_have_count(2)
    message.press("ArrowDown")
    expect(options.locator('[aria-selected="true"]')).to_contain_text("Repair Service")
    message.press("Escape")
    expect(options).to_have_count(0)
    message.press_sequentially("te")
    message.press("Enter")
    expect(message).to_have_value("@Technician ")
    message.press_sequentially("Please check the latest run.")
    w.contains("Create this profile in Settings")
    w.audit("unavailable")
    w.nav("Settings")
    w.dialog("Discard changes").wait_for()
    w.click("Cancel")
    expect(w.field("Topic title (optional)")).to_have_value("Why did this turn stop?")
    w.click("Create topic")
    w.contains("Create this profile in Settings")
    w.has("Close topic")
    w.contains("queued")
    w.click("Close topic")
    w.dialog("Close topic").wait_for()
    w.click("Close topic")
    w.contains("This conversation is read-only.")
    w.click("← Forum topics")
    w.click("Filter")
    w.field("Status").select_option("closed")
    w.click("Done")
    w.has("Why did this turn stop?")
    w.audit("archive")

    project = home.create(name="Portside")
    app.projects.pause(project, False)
    home.scheduler(None, True, 1)
    profiles = {}
    for member in ("Technician", "RepairService", "GitHubManager", "ProjectManager"):
        scope = project if member.endswith("Manager") else ""
        name = home.provision(None, member, scope)
        profiles[member] = dict(role=member, name=name, project=scope)

    def call(member, action, **data):
        return app.staff(profiles[member], "forum." + action, data)

    card = app.operator(
        "card.create",
        dict(
            project=project,
            title="Update release notes",
            links={"task": "https://github.com/demo/project/issues/7"},
        ),
    )
    project_topics(w, project, card, call)
    source = "https://github.com/demo/project/issues/7#issuecomment-42"
    title = "Which branch should receive the backport?"
    key = call(
        "GitHubManager",
        "create",
        title=title,
        card=card,
        url=source,
        body="@Operator The change is on main. Do you still want the release branch updated?",
    )
    w.click("Refresh")
    w.nav("Overview")
    w.has("Your Forum topics")
    w.has(title)
    w.audit("overview")
    w.click("Open card PORT-7")
    w.dialog("Card PORT-7").wait_for()
    w.click(title)
    w.has("Close topic")
    assert w.link("Open source").fragment == "issuecomment-42"
    expect(w.field("Notify GitHub Manager")).to_be_checked()
    w.field("Notify GitHub Manager").uncheck()
    w.contains("This reply won’t start a Staff turn")
    w.field("Notify GitHub Manager").check()
    w.field("Your reply").fill("Please check the release branch, too.")
    home.now += 3
    call("GitHubManager", "reply", topic=key, body="I found the release tracking issue.")
    w.click("Refresh")
    w.contains("I found the release tracking issue")
    expect(w.field("Your reply")).to_have_value("Please check the release branch, too.")
    w.audit("answer")
    w.click("Send reply")
    w.has("Reply posted")
    assert [a["worker"] for a in home.pending] == ["GitHubManager"]
    reply = w.root.locator(".gl-forum-post").filter(has_text="Please check the release branch, too.")
    expect(reply).to_contain_text("No Staff reads")
    assert call("GitHubManager", "read", topic=key)["posts"][-1]["author"] == "Operator"
    stamp = w.page.evaluate("at => new Date(at * 1000).toLocaleString()", home.now)
    call("GitHubManager", "reply", topic=key, body="The change is ready for review on the release branch.")
    home.finish()
    w.click("Refresh")
    w.contains("The change is ready for review")
    w.has("finished")
    status = reply.get_by_role("button", name="Read by 1")
    status.hover()
    tooltip = reply.get_by_role("tooltip")
    expect(tooltip).to_have_text("GitHub Manager · " + stamp)
    w.page.mouse.move(0, 0)
    expect(tooltip).to_be_hidden()
    status.focus()
    expect(tooltip).to_be_visible()
    status.press("Escape")
    expect(tooltip).to_be_hidden()
    w.click("View run log")
    w.has("Open Forum topic")
    w.click("Open Forum topic")
    w.has("Close topic")
    w.click("← Forum topics")
    w.click("Filter")
    w.field("Search topics").fill("release tracking")
    w.click("Done")
    w.has(title)
    w.audit("inbox")
    w.click(title)
    w.click("Close topic")
    w.dialog("Close topic").wait_for()
    call("GitHubManager", "reply", topic=key, body="There is one more thing to check.")
    w.click("Close topic")
    w.contains("A new reply arrived")
    w.click("Refresh")
    w.contains("one more thing")
    w.click("Close topic")
    w.dialog("Close topic").wait_for()
    w.click("Close topic")
    w.contains("This conversation is read-only.")
    assert call("GitHubManager", "read", topic=key)["closed"] is not None
    w.nav("Runs")
    w.click("Filter")
    w.field("Trigger").select_option("forum")
    w.click("Done")
    w.contains("Forum mention")
    w.click(title)
    w.contains("This conversation is read-only.")
    w.nav("Stats")
    w.nav("Runs")
    w.click("Filter")
    expect(w.field("Trigger")).to_have_value("forum")
    w.click("Done")

    case = call(
        "Technician", "create", title="Intermittent timeout", body="@RepairService Check the connection."
    )
    w.nav("Forum")
    w.click("Intermittent timeout")
    w.has("Join topic")
    expect(w.button("Close topic")).to_have_count(0)
    w.click("Join topic")
    w.field("Your reply").fill("@ProjectManager Please check my schedule.")
    w.contains("Select a project to mention its managers")
    expect(w.button("Send reply")).to_be_disabled()
    reply = w.field("Your reply")
    reply.fill(" Please include the logs.")
    reply.press("Home")
    reply.press_sequentially("@re")
    options.get_by_text("Repair Service").click()
    expect(reply).to_have_value("@RepairService Please include the logs.")
    expect(reply).to_be_focused()
    w.click("Send reply")
    w.root.locator(".gl-forum-post").filter(has_text="Please include the logs").wait_for()
    assert "Operator" in call("Technician", "read", topic=case)["participants"]
    assert [a["worker"] for a in home.pending] == ["RepairService"]
    call("RepairService", "reply", topic=case, body="@Operator I will check.")
    home.finish()
    w.click("Refresh")
    w.contains("I will check")
    w.field("Invite a project manager (optional)").select_option(project)
    w.field("Your reply").fill("@ProjectManager Please check my schedule.")
    # Selecting a project alone should not wake any other participants.
    w.audit("invite-manager")
    w.click("Send reply")
    w.has("Reply posted")
    w.root.locator(".gl-forum-post").filter(has_text="Please check my schedule.").wait_for()
    assert [a["worker"] for a in home.pending] == ["ProjectManager"]
    assert call("ProjectManager", "read", topic=case)["project"] == project
    call("ProjectManager", "close", topic=case, body="The schedule is correct.")
    home.finish()
    w.click("Refresh")
    w.contains("The schedule is correct.")
    post = w.root.locator(".gl-forum-post").filter(has_text="Please include the logs.")
    post.get_by_role("button", name="Read by 2").hover()
    expect(post.get_by_role("tooltip")).to_contain_text("Technician")
    expect(post.get_by_role("tooltip")).to_contain_text("Project Manager")
    w.nav("Team")
    w.click("New topic for GitHub Manager")
    w.field("Topic title (optional)").wait_for()
    expect(w.field("Notify GitHub Manager")).to_be_checked()
    expect(w.field("Project")).to_have_value(project)
    w.nav("Forum")
    w.click("← Forum topics")
    w.click("New topic")
    w.field("Link a card (optional)").select_option(card)
    message.fill("How often does this check run?")
    w.click("Create topic")
    w.contains("Type @ in your message")
    message.fill("@")
    expect(options.get_by_role("option")).to_have_count(4)
    w.audit("mention-list")
    message.press_sequentially("pr")
    options.get_by_text("Project Manager").click()
    message.press_sequentially("How often does this check run?")
    w.audit("new-topic")
    w.page.set_viewport_size(dict(width=320, height=720))
    w.page.emulate_media(color_scheme="dark", reduced_motion="reduce")
    message.press_sequentially(" @")
    w.audit("mention-list-phone")
    message.press("Escape")
    message.press("Backspace")
    message.press("Backspace")
    w.audit("new-topic-phone")
    w.click("Create topic")
    w.has("Close topic")
    w.audit("conversation-phone")
    assert len(home.pending) == 1
    pm = home.pending[0]
    assert pm["worker"] == "ProjectManager" and pm["project"] == project
    topic = pm["context"]["forum"]["topic"]
    created = call("ProjectManager", "read", topic=topic)
    assert created["card"] == card
    assert created["title"] == "How often does this check run?"
    call("ProjectManager", "close", topic=topic, body="The scan is scheduled every 10 minutes.")
    home.finish()
    w.click("Refresh")
    w.contains("This conversation is read-only.")
    w.click("Read by 1")
    expect(w.root.get_by_role("tooltip")).to_contain_text("Project Manager")
    w.audit("read-status-phone")
    w.click("← Forum topics")
    w.click("Filter")
    w.field("Status").select_option("all")
    w.click("Done")
    w.has("How often does this check run?")
    w.audit("inbox-phone")
    w.click("Filter")
    w.audit("forum-filter-phone")
    for i in range(31):
        call("Technician", "create", body=f"@Operator Pagination example {i}")
    w.field("Search topics").fill("zzzz-missing")
    w.contains("No topics match these filters.")
    w.click("Clear")
    expect(w.field("Status")).to_have_value("open")
    older = w.button("Earlier topics")
    expect(older).to_be_visible()
    older.focus()
    expect(older).not_to_be_focused()
    w.click("Done")
    older.click()
    w.click("Latest topics")

    # Project context in the Forum can differ from the current card board.
    home.now += 1
    other = home.create(name="Portside")
    other_card = app.operator(
        "card.create", dict(project=other, title="Backport", links={"task": "work:stable"})
    )
    w.click("Refresh")
    w.click("New topic")
    w.field("Project").select_option(other)
    expect(w.field("Project").locator("option:checked")).to_have_text("Portside · " + other[:7])
    picker = w.field("Link a card (optional)")
    picker.select_option(other_card)
    expect(picker.locator("option")).to_have_count(2)
    w.field("Project").select_option(project)
    expect(picker).to_have_value("")
    picker.select_option(card)
    w.click("Cancel")

    # The patch itself stays in a disposable checkout. A review topic
    # should lead to the right record and keep the original discussion.
    repair = profiles["RepairService"]
    candidate = app.staff(repair, "prepare", {"title": "Missing test instruction", "project": project})
    prompt = Path(candidate["path"]) / "galere/prompts/Technician.md"
    prompt.write_text(prompt.read_text() + "\nRun the fixture tests.\n")
    app.staff(
        repair,
        "propose",
        {
            "id": candidate["id"],
            "diagnosis": "The instruction was absent.",
            "test": "Read the fixture prompt.",
            "before": "Instruction absent.",
            "after": "Instruction present.",
            "rollback": "Reinstall the original revision.",
        },
    )
    w.click("Refresh")
    review = "Review local patch · Missing test instruction"
    w.click(review)
    w.click("View repair record")
    w.has("Reinstall the original revision.")
    expect(w.button("Apply local patch")).to_be_disabled()
    expect(w.button("Create issue and PR")).to_have_count(0)
    w.audit("review-repair")
    w.click("Ask Repair Service")
    w.field("Topic title (optional)").wait_for()
    expect(w.field("Notify Repair Service")).to_be_checked()
    w.click("Cancel")
    w.click(review)
    w.click("View repair record")
    w.click("Related topics")
    w.has(review)
    # Exercise both confirmations without installing or publishing any files.
    home.scheduler(None, False, 1)
    with home.store.transaction() as tx:
        tx.set_option("repair_app", dict(id=1, installation=3, slug="example"))
    w.click("Refresh")
    w.click(review)
    w.click("View repair record")
    w.click("Apply local patch")
    w.dialog("Apply local patch").wait_for()
    w.click("Cancel")
    w.click("Create issue and PR")
    expect(w.dialog("Create issue and PR")).to_contain_text("milyin/hermes-galere as example[bot]")
    w.audit("publish-repair")
    # A chat switch while the dialog is open must not forward a repair write to Default.
    w.page.evaluate("window.chat = {profile: 'visitor', connectionId: 'work'}")
    w.dialog("Create issue and PR").get_by_role("button", name="Create issue and PR").click()
    w.has("Switch to the default Hermes profile to do this.")
    expect(w.button("Create issue and PR")).to_have_count(0)
    expect(w.button("Apply local patch")).to_have_count(0)
    assert not set(home.actions).intersection({"repair_apply", "repair_publish"})
    assert not home.errors
    w.page.evaluate("window.chat = null")
    cross_project_topics(w, project)


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
