"""Optional browser-only assertions in the disposable native test."""

import re

from playwright.sync_api import TimeoutError as BrowserTimeout
from playwright.sync_api import sync_playwright


def check(native, chrome, check_answer=None, rotate_key=None):
    launch = native.command("webapp", "--no-open", "--skip-build")
    origin = f"http://127.0.0.1:{native.port}"
    match = re.search(re.escape(origin) + r"/[^\s]+", launch)
    assert match, "Hermes did not return a local WebApp URL"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=str(chrome), headless=True, args=["--disable-dev-shm-usage"]
        )
        context = browser.new_context(viewport=dict(width=1480, height=1000))
        context.route(
            "**/*",
            lambda r: (
                r.continue_() if r.request.url.startswith((origin + "/", "data:", "blob:")) else r.abort()
            ),
        )
        page = context.new_page()
        page.set_default_timeout(12000)
        failures = []
        page.on("pageerror", lambda e: failures.append(str(e)[:150]))
        try:
            page.goto(match.group(0))
            page.get_by_text("Hermes Market", exact=True).first.wait_for(timeout=30000)
            skip = page.get_by_text("I'll choose a provider later", exact=True).first
            try:
                skip.wait_for(timeout=8000)
                skip.click()
            except BrowserTimeout:
                pass
            decline = page.get_by_role("button", name="No thanks", exact=True).first
            try:
                decline.wait_for(timeout=4000)
                decline.click()
            except BrowserTimeout:
                pass
            page.wait_for_timeout(800)
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
            plugin = page.get_by_text("Galère", exact=True).first
            if not plugin.is_visible():
                page.get_by_text("Hermes Market", exact=True).first.click()
                page.get_by_text("GalèRe", exact=True).first.click()
                switch = page.get_by_role("switch", name="Desktop: Galère")
                if switch.get_attribute("aria-checked") != "true":
                    switch.click()
                page.wait_for_timeout(1000)
                page.keyboard.press("Escape")
            plugin.click()
            app = page.locator(".gl-root")

            def has(text):
                return app.get_by_text(text, exact=True).filter(visible=True).first.wait_for()

            def nav(name):
                app.locator(".gl-nav").get_by_role("button", name=name, exact=True).click()

            def button(name):
                app.get_by_role("button", name=name, exact=True).last.click()

            has("Port test")
            if check_answer:
                nav("Cards")
                button("Session check")
                button("View")
                session = app.get_by_role("dialog").filter(has=page.locator(".gl-transcript"))
                session.get_by_role("button", name="Take control", exact=True).click()
                app.get_by_label("Message this Worker").fill("Explain your result")
                button("Send")
                check_answer()
                has("I checked the same workspace and reproduced the problem.")
                session.get_by_role("button", name="Return to workflow", exact=True).click()
                session.get_by_role("button", name="Take control").wait_for()
                button("Close")
                button("Close")
                nav("Overview")
            if app.get_by_role("button", name="Pause", exact=True).count():
                button("Pause")
            has("Paused")
            nav("Team")
            has("Developer")
            nav("Pipelines")
            has("standard")
            nav("Schedules")
            has("New schedule")
            nav("Activity")
            app.locator(".gl-event").first.wait_for()
            nav("Stats")
            app.get_by_label("Scope").select_option("all")
            has("Installation Staff")
            page.screenshot(path=native.root / "stats.png")
            button("Usage")
            has("Time by card")
            nav("Cards")
            app.get_by_label("Filter state").select_option("All")
            button("Example")
            button("View")
            app.get_by_role("dialog").last.wait_for()
            button("Close")
            button("Close")
            nav("Settings")
            button("Check Codex")
            app.get_by_text("Codex ready", exact=False).first.wait_for()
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
            app.get_by_label("Link", exact=True).fill("work:demo")
            button("Save card")
            app.get_by_role("dialog").wait_for(state="hidden")
            nav("Cards")
            button("Browser fixture")
            button("Park")
            button("Park card")
            button("Unpark")
            button("Restart Card")
            button("Restart Card")
            button("Delete")
            button("Delete card")
            app.get_by_role("dialog").first.wait_for(state="hidden")
            nav("Settings")
            button("Connect a project")
            for name, value in {
                "Project name": "Activation check",
                "Operator account": "operator",
                "Repository": "demo/project",
                "Intake label": "activation-check",
                "App slug": "example",
                "App ID": "1",
                "Installation ID": "1",
            }.items():
                app.get_by_role("dialog").get_by_label(name, exact=True).fill(value)
            button("Setup guide")
            has("Download the App private key")
            has("Credentials → Key pairs → New key")
            has("Import the key into Hermes")
            has("hermes galere-import-key")
            button("Back")
            assert (
                app.get_by_role("dialog").get_by_label("Repository", exact=True).input_value()
                == "demo/project"
            )
            if rotate_key:
                wizard = app.get_by_role("dialog", name="Connect a project")

                def upload(contents):
                    with page.expect_file_chooser() as picker:
                        wizard.get_by_role("button", name="Import .pem", exact=True).click()
                    picker.value.set_files(
                        dict(name="replacement.pem", mimeType="application/x-pem-file", buffer=contents)
                    )

                upload(b"malformed key")
                has("Choose one unencrypted RSA private key downloaded from your GitHub App.")
                button("Dismiss")
                replacement = rotate_key()
                upload(replacement)
                has("Replace key")
                button("Cancel")
                upload(replacement)
                button("Replace key")
                has("Key imported for App 1")
                has("You can delete the download.")
                assert "replacement.pem" not in app.inner_text()
                print("PASS browser rejected invalid key, cancelled then confirmed replacement")
            button("Verify access")
            has("example[bot] · demo/project")
            has("Check permissions for contents (write)")
            button("Create project")
            button("Keep paused")
            has("Activation check")
            nav("Schedules")
            job = app.locator(".gl-line").filter(has_text="intake · GitHub Manager")
            job.get_by_role("button", name="Edit").click()
            app.get_by_role("dialog").get_by_role("checkbox", name="Enabled").uncheck()
            button("Save changes")
            job.get_by_text("Off", exact=True).wait_for()
            nav("Overview")
            button("Start automation")
            button("Enable and start")
            has("Some GitHub actions may fail")
            button("Start with these permissions")
            app.get_by_role("dialog").first.wait_for(state="hidden", timeout=150000)
            button("Pause")
            has("Paused")
            nav("Team")
            assert app.get_by_role("button", name="Chat", exact=True).count() == 4
            nav("Settings")
            button("Remove project")
            button("Remove project")
            app.get_by_role("dialog").first.wait_for(state="hidden", timeout=60000)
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
                "Team",
                "Cards",
                "Stats",
                "Pipelines",
                "Schedules",
                "Activity",
                "Overview",
            ):
                nav(tab)
                page.wait_for_timeout(180)
                assert frame.evaluate("el => !el.scrollTop && el.scrollWidth <= el.clientWidth"), tab
            page.screenshot(path=native.root / "narrow.png")
            assert not app.locator(".gl-toast.error").count() and not failures, failures
            print("PASS Hermes WebApp browser-only navigation, Stats, settings and card lifecycle")
        except Exception:
            page.screenshot(path=native.root / "browser-failure.png")
            (native.root / "browser-failure.txt").write_text(page.locator("body").inner_text()[-1500:])
            raise
        finally:
            context.close()
            browser.close()
