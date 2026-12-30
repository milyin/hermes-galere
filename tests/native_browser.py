"""Optional browser-only assertions in the disposable native test."""

import re
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import TimeoutError as BrowserTimeout
from playwright.sync_api import expect, sync_playwright

from .browser_engine import drag_text, launch


def check_text_selection(page, wizard):
    """Enable selection with a draft open in the real Hermes WebApp."""
    hint = wizard.get_by_text("Your personal GitHub login.", exact=False)
    assert not drag_text(hint, "personal GitHub login")
    page.keyboard.press("ControlOrMeta+k")
    page.locator("input[role='combobox']").press_sequentially("text selection")
    command = page.get_by_text("Toggle Galère text selection", exact=True)
    command.wait_for()
    page.keyboard.press("ArrowDown")
    page.get_by_role("option", selected=True).filter(has=command).wait_for()
    page.keyboard.press("Enter")
    command.wait_for(state="hidden")
    assert drag_text(hint, "personal GitHub login") == "personal GitHub login"
    assert wizard.get_by_label("Repository", exact=True).input_value() == "demo/project"
    print("PASS Hermes command palette enabled text selection without losing the draft")


def webapp_context(native, browser):
    """Use a fresh browser profile. Block any request outside this disposable gateway."""
    origin = f"http://127.0.0.1:{native.port}"
    context = browser.new_context(viewport=dict(width=1480, height=1000), service_workers="block")
    # Only intercept requests that must be refused. A catch-all route also
    # parks the gateway's own requests in the synchronous Python client while
    # plugins install/update runs, causing artificial sidebar and RPC timeouts.
    outside = re.compile(r"^(?!(?:" + re.escape(origin) + r"/|data:|blob:))")
    context.route(outside, lambda route: route.abort())
    return context


def open_galere(native, page, *, reload=False):
    """Use the real launch handoff and the same component toggle as a first-time operator."""
    if reload:
        page.reload(wait_until="domcontentloaded")
    else:
        response = native.command("webapp", "--no-open", "--skip-build")
        origin = f"http://127.0.0.1:{native.port}"
        match = re.search(re.escape(origin) + r"/[^\s]+", response)
        assert match, "Hermes did not return a local WebApp URL"
        # Hermes onboarding can appear after the sidebar has rendered. Dismiss
        # only blocking prompts, not the similarly named optional sidebar offer.
        later = page.get_by_text("I'll choose a provider later", exact=True).filter(visible=True).first
        decline = page.get_by_role("dialog").get_by_role("button", name="No thanks", exact=True).first

        # A locator handler cannot invoke a second one. Give the blocking
        # onboarding dialogs precedence over the non-modal host notifications.
        for option in (later, decline):
            page.add_locator_handler(option, lambda button: button.click(), times=1)

        # The host can keep a notice over the wizard footer, even after
        # reloading a tab. Dismiss only these two non-error environment tips.
        def dismiss_tip(button):
            try:
                # The host can render these behind the reconnect overlay, or
                # shift their position while the tab reloads. Target only the
                # named host tip here. All Galère actions use real pointer input.
                button.dispatch_event("click", timeout=2000)
            except BrowserTimeout:
                # A temporary toast can expire or move behind another one
                # while its entrance animation is still running.
                if button.is_visible():
                    raise

        notices = page.get_by_role("region", name="Notifications").locator("[role=status][aria-live=polite]")
        for message in ("Software rendering active", "Update ready"):
            button = (
                notices.filter(has_text=message)
                .locator('button[aria-label="Dismiss notification"]:enabled')
                .first
            )
            page.add_locator_handler(button, dismiss_tip)
        try:
            page.goto(match.group(0), wait_until="domcontentloaded")
        except Exception:
            # Browser errors here can contain a private launch URL.
            raise AssertionError("Hermes WebApp navigation failed") from None
    market = page.get_by_text("Hermes Market", exact=True).first
    market.wait_for(timeout=30000)
    page.keyboard.press("Escape")
    entry = page.get_by_text("Galère", exact=True).filter(visible=True).first
    try:
        entry.wait_for(timeout=3500)
    except BrowserTimeout:
        market.click(timeout=30000)
        # Market title-cases this as "GalèRe" on some releases. A substring
        # also matches hidden agent subtitles such as "Galère GitHubManager".
        page.get_by_text(re.compile(r"^Gal[eè]re$", re.I)).filter(visible=True).first.click()
        switch = page.get_by_role("switch", name="Desktop: Galère")
        if switch.get_attribute("aria-checked") != "true":
            assert not reload, "The update turned off Galère's Desktop component in the existing browser"
            switch.click()
            print("Enabled Desktop for Galère in Hermes Market", flush=True)
        page.keyboard.press("Escape")
        entry.wait_for()
    app = page.locator(".gl-root")
    if not app.is_visible():
        entry.click(timeout=30000)
        try:
            app.wait_for(timeout=5000)
        except BrowserTimeout:
            # A direct reload can resolve the shell route before the contribution loads.
            page.get_by_text("Settings", exact=True).first.click()
            entry.click()
            app.wait_for(timeout=15000)
    return app


def check(native, engine, github, check_answer=None, *, upgrade=None):
    with sync_playwright() as pw:
        browser = launch(pw, engine)
        context = webapp_context(native, browser)
        # Exercise Hermes' external-link bridge without reaching a real registration.
        docs = "https://milyin.github.io/hermes-galere/docs/"
        context.route(
            docs + "**",
            lambda route: route.fulfill(
                status=200, content_type="text/html", body="<title>Documentation fixture</title>"
            ),
        )
        context.route(
            "https://github.com/organizations/demo/settings/apps/new?*",
            lambda route: route.fulfill(
                status=200, content_type="text/html", body="<title>Registration fixture</title>"
            ),
        )
        page = context.new_page()
        page.set_default_timeout(12000)
        failures = []
        page.on("pageerror", lambda e: failures.append(str(e)[:150]))
        try:
            app = open_galere(native, page)

            def has(text):
                return app.get_by_text(text, exact=True).filter(visible=True).first.wait_for()

            def nav(name):
                parent = {
                    "System": "Settings",
                    "Services": "Settings",
                    "Team": "Workflow",
                    "Pipelines": "Workflow",
                    "Schedules": "Workflow",
                    "workflow.yaml": "Workflow",
                    "project.yaml": "Project",
                }.get(name)
                if name in ("Overview", "Workflow", "Project"):
                    tabs = app.get_by_role("tablist", name="Project pages")
                    if not tabs.count():
                        nav("Projects")
                        if not app.locator(".gl-project-selector").input_value():
                            app.locator(".gl-projects .gl-name").first.click()
                    tabs.get_by_role(
                        "tab", name="Settings" if name == "Project" else name, exact=True
                    ).click()
                elif name == "Runs":
                    nav("Stats")
                    app.get_by_role("tab", name="Runs and skips").click()
                elif parent:
                    nav(parent)
                    app.get_by_role("tab", name=name, exact=True).click()
                else:
                    app.locator("nav").get_by_role(
                        "button", name=re.compile("^" + re.escape(name) + r"\b")
                    ).click()

            def button(name):
                app.get_by_role("button", name=name, exact=True).last.click()

            def project_ready():
                has("Port test")

            project_ready()
            if upgrade:
                nav("Cards")
                button("New card")
                draft = app.get_by_label("Title", exact=True)
                draft.fill("Keep these unsaved words")
                upgrade()
                visible = app.get_by_role("dialog").get_by_role("alert")
                expect(visible).to_contain_text("Reload the tab", timeout=30000)
                expect(draft).to_have_value("Keep these unsaved words")
                expect(draft).not_to_be_editable()
                draft.select_text()
                assert draft.evaluate("el => el.value.slice(el.selectionStart, el.selectionEnd)") == (
                    "Keep these unsaved words"
                )
                page.once("dialog", lambda dialog: dialog.accept())  # Leave after copying the draft.
                app = open_galere(native, page, reload=True)
                project_ready()
                expect(app.get_by_role("alert")).to_have_count(0)
                print("PASS open tab protected an unsaved card across a live update")
            if check_answer:
                nav("Cards")
                button("Open card Session check")
                button("Sessions and runs ↓")
                command = app.get_by_label(re.compile("^(Codex|Copilot) command for Developer$"))
                expect(command).to_have_text(
                    re.compile(r"^hermes galere-session Developer PORT-[A-Za-z0-9._-]+ --take$")
                )
                expect(app.get_by_role("button", name="Copy command for Developer")).to_be_in_viewport()
                app.get_by_role("dialog").get_by_role("button", name="View session ·").first.click()
                session = app.get_by_role("dialog").filter(has=page.locator(".gl-transcript"))
                session.get_by_role("button", name="Take control", exact=True).click()
                app.get_by_label("Message this Worker").fill("Explain your result")
                button("Queue message")
                check_answer()
                has("I checked the same workspace and reproduced the problem.")
                session.get_by_role("button", name="Return to workflow", exact=True).click()
                session.get_by_role("button", name="Take control").wait_for()
                button("Close")
                button("Close")
                nav("Overview")
            if app.get_by_role("button", name="Pause project", exact=True).count():
                button("Pause project")
            has("Paused")
            nav("Team")
            has("Developer")
            nav("Pipelines")
            has("develop")
            # Exercise the installed renderer and both gateway preview paths.
            # No real repository is connected in this isolated Hermes home.
            app.get_by_role("tab", name="Operations", exact=True).click()
            button("New operation")
            app.get_by_label("Operation name", exact=True).fill("measure")
            app.get_by_label("Worker", exact=True).select_option("Developer")
            app.get_by_label("Operation prompt", exact=True).fill("Measure throughput. {{choices}}")
            app.get_by_label("Prompt for ready", exact=True).fill("Publish the throughput result.")
            button("Preview prompt")
            expect(app.locator(".gl-preview pre")).to_contain_text("Publish the throughput result.")
            app.get_by_role("tab", name="Pipelines", exact=True).click()
            button("Copy pipeline develop")
            app.get_by_label("Pipeline name", exact=True).fill("trial")
            button("Insert step after develop · ready")
            expect(app.get_by_role("dialog")).to_have_count(0)
            app.get_by_label("Choose operation", exact=True).select_option(label="measure · Developer")
            button("Insert step")
            expect(app.get_by_label("Destination for ready on measure", exact=True)).to_have_value(
                "to.review"
            )
            button("Test reply for measure")
            app.get_by_label("Sample choice", exact=True).select_option("ready")
            button("Check reply")
            expect(app.locator(".gl-test")).to_contain_text("Valid reply → review")
            button("Save changes")
            expect(app.get_by_role("button", name="Save changes", exact=True)).to_have_count(0)
            nav("Team")
            nav("Pipelines")
            button("trial")
            expect(app.get_by_label("Destination for ready on develop", exact=True)).to_have_value(
                "to.measure"
            )
            button("Developer measure step")
            button("Remove step")
            expect(app.get_by_label("Send incoming routes to", exact=True)).to_have_value("review")
            button("Remove from pipeline")
            expect(app.get_by_label("Destination for ready on develop", exact=True)).to_have_value(
                "to.review"
            )
            button("Delete pipeline trial")
            button("Remove pipeline")
            button("Save changes")
            expect(app.get_by_role("button", name="Save changes", exact=True)).to_have_count(0)
            expect(app.get_by_role("button", name="trial", exact=True)).to_have_count(0)
            app.get_by_role("tab", name="Operations", exact=True).click()
            button("Operation measure Developer")
            button("Delete operation measure")
            button("Save changes")
            expect(app.get_by_role("button", name="Save changes", exact=True)).to_have_count(0)
            expect(app.get_by_role("button", name="Operation measure Developer", exact=True)).to_have_count(0)
            nav("workflow.yaml")
            workflow = app.get_by_role("textbox", name="workflow.yaml", exact=True)
            text = workflow.input_value()
            assert "operations:" in text and "resources:" not in text
            workflow.fill("# Keep my instructions\n" + text)
            button("Validate")
            has("Both files are valid. No changes were saved.")
            button("Save changes")
            has("Saved to project Git")
            nav("project.yaml")
            settings = app.get_by_role("textbox", name="project.yaml", exact=True)
            assert "resources:" in settings.input_value() and "operations:" not in settings.input_value()
            button("Merge")
            has("This draft already includes the installed template.")
            nav("workflow.yaml")
            assert workflow.input_value().startswith("# Keep my instructions\n")
            print(
                "PASS create and preview an operation, insert it into a copy, save, reopen, detach and delete"
            )
            print("PASS switch between workflow and project YAML, validate and save comments")
            nav("Schedules")
            has("New schedule")
            nav("Forum")
            button("Filter")
            app.get_by_label("Status", exact=True).select_option("closed")
            button("Done")
            button("Fixture incident")
            has("@Operator Ready for inspection.")
            app.get_by_text("This conversation is read-only.", exact=False).first.wait_for()
            button("View run log")
            button("Open Forum topic")
            has("Fixture incident")
            print("PASS real WebApp follows the Technician handoff, reply, linked run and archived topic")
            nav("Runs")
            app.locator(".gl-history-table tbody tr").first.wait_for()
            app.get_by_role("tab", name="Event journal").click()
            app.locator(".gl-event").first.wait_for()
            app.get_by_role("tab", name="Timeline").click()
            app.get_by_label("Project", exact=True).select_option("")
            has("Installation Staff")
            page.screenshot(path=native.root / "stats.png")
            app.get_by_role("tab", name="Usage").click()
            has("Time by card")
            nav("Cards")
            button("Filter")
            button("Select all")
            button("Done")
            button("Open card Example")
            app.get_by_role("dialog").get_by_role("button", name="View session ·").first.click()
            app.get_by_role("dialog").last.wait_for()
            button("Close")
            button("Close")
            nav("Settings")
            has("Developer settings")
            nav("System")
            has("Prerequisites")
            app.get_by_text("Ready to connect.", exact=False).first.wait_for()
            button("Check again")
            app.get_by_text("Ready to connect.", exact=False).first.wait_for()
            app.get_by_text("example[bot] can work", exact=False).first.wait_for()
            page.screenshot(path=native.root / "prerequisites.png")
            button("Add or check App")
            button("Register a new App")
            app.get_by_label("App owner", exact=True).select_option("org")
            app.get_by_label("Organization name", exact=True).fill("demo")
            has("Open prefilled GitHub form")
            with context.expect_page(timeout=8000) as popup:
                app.get_by_role("link", name="Open prefilled GitHub form").click()
            registration = popup.value
            registration.wait_for_load_state("domcontentloaded")
            assert registration.title() == "Registration fixture"
            url = urlparse(registration.url)
            fields = parse_qs(url.query)
            assert url.hostname == "github.com" and url.path == "/organizations/demo/settings/apps/new"
            assert {k for k, v in fields.items() if v == ["write"]} == {"contents", "issues", "pull_requests"}
            assert fields["public"] == fields["webhook_active"] == ["false"]
            assert "demo/project" not in str(fields)
            assert not registration.evaluate("Boolean(window.opener)")
            registration.close()
            page.bring_to_front()
            print("PASS Hermes opened a prefilled registration from Prerequisites in a separate tab")
            button("Use existing App")
            app.get_by_role("dialog").get_by_label("App ID", exact=True).fill("1")
            button("Continue to access")
            has("Credentials → Key pairs → New key")
            app.get_by_text("Where is the key stored?", exact=True).click()
            has("hermes galere-import-key")
            wizard = app.get_by_role("dialog", name="Set up GitHub App")

            def upload(contents):
                with page.expect_file_chooser() as picker:
                    wizard.get_by_role("button", name="Import .pem", exact=True).click()
                picker.value.set_files(
                    dict(name="replacement.pem", mimeType="application/x-pem-file", buffer=contents)
                )

            upload(b"malformed key")
            has("Choose one unencrypted RSA private key downloaded from your GitHub App.")
            replacement = github.rotate_key()
            upload(replacement)
            has("Replace key")
            button("Cancel")
            upload(replacement)
            button("Replace key")
            has("Key imported for App 1")
            app.get_by_text("You can delete the download.", exact=False).first.wait_for()
            assert "replacement.pem" not in app.inner_text()
            print("PASS browser rejected invalid key, cancelled then confirmed replacement")
            button("Check App")
            app.get_by_role("dialog").first.wait_for(state="hidden")
            app.get_by_text("Ready to connect.", exact=False).first.wait_for()
            print("PASS gateway tools and installed App verified with the replaced key")
            nav("Overview")
            button("New card")
            sheet = app.get_by_role("dialog")
            close = sheet.get_by_role("button", name="Close", exact=True)
            close.focus()
            page.keyboard.press("Shift+Tab")
            assert sheet.get_by_role("button", name="Save card").evaluate(
                "el => el === document.activeElement"
            )
            page.keyboard.press("Tab")
            assert close.evaluate("el => el === document.activeElement")
            app.get_by_label("Title", exact=True).fill("Browser fixture")
            app.get_by_label("Link 1", exact=True).fill("work:demo")
            button("Save card")
            has("What happens next")
            button("Close")
            app.get_by_role("dialog").wait_for(state="hidden")
            nav("Cards")
            button("Open card Browser fixture")
            button("Park")
            button("Park card")
            button("Unpark")
            button("Restart card")
            button("Restart card")
            button("Delete")
            button("Delete card")
            app.get_by_role("dialog").first.wait_for(state="hidden")
            nav("Project")
            button("Connect a project")
            for name, value in {
                "Project name (optional)": "Activation check",
                "Operator account": "operator",
                "Repository": "demo/project",
                "Intake label": "activation-check",
            }.items():
                app.get_by_role("dialog").get_by_label(name, exact=True).fill(value)
            check_text_selection(page, app.get_by_role("dialog"))
            with context.expect_page(timeout=8000) as popup:
                app.get_by_role("dialog").get_by_role("link", name="Intake rules").click()
            guide = popup.value
            guide.wait_for_load_state("domcontentloaded")
            assert guide.title() == "Documentation fixture"
            assert guide.url == docs + "cards/#intake-label"
            assert not guide.evaluate("Boolean(window.opener || document.referrer)")
            guide.close()
            page.bring_to_front()
            assert app.get_by_role("dialog").get_by_label("Intake label").input_value() == "activation-check"
            print("PASS Hermes opened contextual help without exposing or losing the project draft")
            button("Verify access")
            has("example[bot] · demo/project")
            checks = app.get_by_role("table", name="Project prerequisites")
            checks.get_by_text("Cannot find the intake label", exact=False).wait_for()
            assert app.get_by_role("button", name="Create project").is_disabled()
            github.labels.add("activation-check")
            github.labels.remove("umbrella")
            button("Check again")
            checks.get_by_text("Create the “umbrella” label", exact=False).wait_for()
            assert app.get_by_role("button", name="Create project").is_disabled()
            github.labels.add("umbrella")
            button("Check again")
            has("Access verified")
            github.labels.remove("activation-check")
            button("Create project")
            checks.get_by_text("Cannot find the intake label", exact=False).wait_for()
            assert app.get_by_role("button", name="Create project").is_disabled()
            github.labels.add("activation-check")
            button("Check again")
            has("Access verified")
            button("Create project")
            button("Keep paused")
            has("Activation check")
            nav("Schedules")
            job = app.locator(".gl-line").filter(has_text="intake · GitHub Manager")
            job.get_by_role("button", name="Edit schedule intake").click()
            app.get_by_role("dialog").get_by_role(
                "checkbox", name="Run automatically on this schedule"
            ).uncheck()
            button("Apply to draft")
            job.get_by_text("Off", exact=True).wait_for()
            button("Save changes")
            has("Saved to project Git")
            nav("Overview")
            github.permissions["contents"] = "read"
            button("Start automation")
            if app.get_by_role("button", name="Enable scheduler and start").count():
                button("Enable scheduler and start")
            else:
                button("Start project")
            has("Startup stopped")
            checks.get_by_text("Grant example contents (write)", exact=False).first.wait_for()
            assert not app.get_by_role("button", name="Start with warnings").count()
            github.permissions["contents"] = "write"
            github.labels.remove("activation-check")
            button("Retry startup")
            checks.get_by_text("Cannot find the intake label", exact=False).wait_for()
            button("View diagnostic log")
            app.get_by_role("dialog", name="Diagnostic log").get_by_text(
                "label missing", exact=False
            ).first.wait_for()
            button("Close log")
            github.labels.add("activation-check")
            button("Retry startup")
            startup = app.get_by_role("list", name="Startup steps")
            startup.get_by_text("Preparing GitHub Manager", exact=True).wait_for()
            button("View diagnostic log")
            attempts = app.get_by_role("dialog", name="Diagnostic log")
            expect(attempts).to_contain_text("Create an isolated Hermes profile", timeout=60000)
            expect(attempts).not_to_contain_text("label missing")
            button("Close log")
            app.get_by_text("Automation started", exact=True).wait_for(timeout=150000)
            assert startup.get_by_text("Done", exact=True).count() >= 8
            button("View diagnostic log")
            expect(attempts).to_contain_text("Compare project revision and shared scheduler settings")
            expect(attempts).to_contain_text("Activate the verified revision")
            button("Close log")
            print("PASS repository gates, live startup steps and a separate diagnostic log for each retry")
            button("Done")
            app.get_by_role("dialog").first.wait_for(state="hidden", timeout=150000)
            button("Pause project")
            has("Paused")
            nav("Team")
            assert app.get_by_role("button", name="Chat with ").count() == 2
            nav("Services")
            assert app.get_by_role("button", name="Chat with ").count() == 2
            nav("Projects")
            expect(app.locator(".gl-breadcrumb strong")).to_have_text("Activation check")
            nav("Project")
            button("Remove project")
            button("Remove project")
            # Confirmation closes immediately. Wait for the operation itself
            # including both profile deletions and the new project selection.
            notice = app.locator(".gl-message").filter(has_text="Project removed")
            notice.wait_for(timeout=120000)
            notice.get_by_role("button", name="View diagnostic log").click()
            removal = app.get_by_role("dialog", name="Diagnostic log")
            expect(removal).to_contain_text("Pause the project and stop outstanding runs")
            expect(removal).to_contain_text("Remove local settings and Worker notes")
            button("Close log")
            has("Port test")
            print("PASS project wizard, scoped App verification, schedule edit, activation and removal")
            nav("Overview")
            for width in (320, 568, 860, 425):
                page.set_viewport_size(dict(width=width, height=870))
                page.wait_for_timeout(350)
                frame = app.locator(".gl-frame")
                banner = app.locator(".gl-head")
                assert frame.evaluate("el => !el.scrollTop && el.scrollWidth <= el.clientWidth")
                assert banner.bounding_box()["y"] >= frame.bounding_box()["y"]
                assert app.locator(".gl-nav").evaluate("el => el.scrollWidth <= el.clientWidth")
            page.set_viewport_size(dict(width=320, height=870))
            for tab in (
                "Settings",
                "Services",
                "Project",
                "project.yaml",
                "Team",
                "workflow.yaml",
                "Cards",
                "Stats",
                "Pipelines",
                "Schedules",
                "Runs",
                "Forum",
                "Overview",
            ):
                nav(tab)
                page.wait_for_timeout(180)
                assert frame.evaluate("el => !el.scrollTop && el.scrollWidth <= el.clientWidth"), tab
            page.screenshot(path=native.root / "narrow.png")
            assert not app.locator(".gl-message.gl-problem").count() and not failures, failures
            print("PASS Hermes WebApp browser-only navigation, Stats, settings and card lifecycle")
        except Exception:
            page.screenshot(path=native.root / "browser-failure.png")
            (native.root / "browser-failure.txt").write_text(page.locator("body").inner_text()[-1500:])
            raise
        finally:
            context.close()
            browser.close()
