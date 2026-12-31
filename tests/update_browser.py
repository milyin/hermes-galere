"""Reopen Projects after an older dashboard rejects the installed settings."""

import asyncio
from unittest.mock import patch

from playwright.sync_api import expect

from galere import api

from .fake import webapp_request
from .projects_browser import tab_to
from .usability import Walk, run_browser_tasks

UNKNOWN = "Remove the unrecognized field. Check the project document format."
OLD = "a" * 16


def scenarios(w, folder=None):
    home = w.home
    first = home.create(name="Portside")
    handbook = home.create(name="Handbook", resources=[dict(type="github_repository", name="team/docs")])
    home.service.projects.pause(first, False)
    current_errors = {"denied": "Access denied", "missing": "Project not found"}
    calls = []
    original = home.call

    async def simulate(route, body):
        action = (body or {}).get("action")
        project = body["data"]["project"] if action == "overview" else None
        calls.append((route, action, project))
        if route == "/status":
            if mode in ("status unavailable", "forbidden"):
                raise ConnectionError
            response = await webapp_request(home.api, route)
            assert response.status_code == 200
            status = response.json()
            if mode == "malformed":
                status["build"] = [OLD]
            elif mode == "incomplete":
                del status["installed_build"]
            elif mode != "current" and mode not in current_errors:
                status["build"] = OLD
            return status
        if route == "/view" and action == "overview":
            if mode == "offline":
                raise ConnectionError
            if mode == "forbidden":
                return dict(ok=False, error="Access denied")
            if mode in current_errors:
                return dict(ok=False, error=current_errors[mode])
            if mode != "initial":
                return dict(ok=False, error=UNKNOWN, fields={"config": UNKNOWN})
        if route == "/rpc/view":
            if mode == "stale":
                return dict(ok=False, error=UNKNOWN)
            if mode == "delayed" and not project:
                await asyncio.sleep(0.4)
            return await asyncio.to_thread(api.webapp_rpc, dict(route="view", body=body))
        if route.endswith("/action"):
            return dict(ok=False, error="Pause refused")
        return await original(route, body)

    def open_tab(wait_for):
        calls.clear()
        with patch.object(home, "call", simulate):
            return Walk(w.page.context, home, w.script, w.shots, wait_for=wait_for)

    overview = ("/view", "overview", "")
    status = ("/status", None, None)
    gateway = ("/rpc/view", "overview", "")
    for mode, error, expected in (
        ("offline", "No response from Galère", [overview]),
        ("forbidden", "Access denied", [overview, status]),
        ("current", UNKNOWN, [overview, status]),
        ("incomplete", UNKNOWN, [overview, status]),
        ("malformed", UNKNOWN, [overview, status]),
        ("status unavailable", UNKNOWN, [overview, status]),
    ):
        tab = open_tab(".gl-problem")
        expect(tab.root.get_by_role("alert")).to_contain_text(error)
        assert calls == expected, (mode, calls)
        tab.page.close()

    # The HTTP API catches up before it can return a usable overview.
    # Check both a fresh tab and an open page with previously enabled writes.
    for cached in (False, True):
        mode = "initial" if cached else "stale"
        tab = open_tab(".gl-body" if cached else ".gl-update")
        alert = tab.root.get_by_role("alert")
        pause = tab.button("Pause project")
        if cached:
            expect(pause).to_be_enabled()
            mode = "stale"
            tab.button("Refresh").press("Enter")
        expect(alert).to_contain_text(OLD)
        tab.button("Check again").focus()
        for mode, error in current_errors.items():
            before = len(calls)
            tab.page.keyboard.press("Enter")
            tab.contains(error)
            expect(alert).to_have_count(1)
            expect(alert).not_to_contain_text(OLD)
            expect(alert).not_to_contain_text("--refresh-http")
            expect(tab.button("Try again")).to_be_enabled()
            expect(tab.button("Try again")).to_be_focused()
            if cached:
                expect(pause).to_be_disabled()
                pause.dispatch_event("click")
            assert calls[before:] == [overview, status], calls
            if not cached and mode == "denied":
                tab.audit("overview-retry")
                if folder:
                    alert.screenshot(path=folder / "overview-retry.png")
        mode = "initial"
        tab.page.keyboard.press("Enter")
        expect(alert).to_have_count(0)
        expect(pause).to_be_enabled()
        assert calls[-1] == overview
        assert not tab.errors and not tab.failures
        tab.page.close()

    for mode in ("initial", "stale", "live"):
        expected_writes = [("/action", "pause", None)] if mode == "initial" else []
        tab = open_tab(".gl-update" if mode == "stale" else ".gl-body")
        table = tab.root.get_by_role("table", name="Projects")
        if mode == "initial":
            assert calls == [overview]
            mode = "delayed"
            table.get_by_role("button", name="Pause project").press("Enter")
            tab.contains("Pause refused")
            assert calls == [overview, ("/action", "pause", None)]
            # The old table already shows both names. Wait for a change that
            # only the delayed gateway overview can supply.
            home.service.projects.pause(handbook, False)
            tab.button("Refresh").press("Enter")
            row = table.get_by_role("row").filter(has_text="Handbook")
            expect(row.get_by_role("button", name="Pause project")).to_be_visible()
        elif mode == "stale":
            alert = tab.root.get_by_role("alert")
            expect(alert).to_contain_text(OLD)
            expect(alert).to_contain_text(api.LOADED_BUILD)
            expect(alert).to_contain_text("hermes galere-check --refresh-http --require-http")
            expect(alert).to_contain_text("hermes gateway restart")
            expect(alert).not_to_contain_text(UNKNOWN)
            expect(table).to_have_count(0)
            tab.page.set_viewport_size(dict(width=390, height=660))
            tab_to(tab.page.keyboard, tab.button("Check again"))
            tab.audit("stale-http")
            if folder:
                alert.screenshot(path=folder / "stale-http.png")
            assert calls == [overview, status, gateway]
            mode = "live"
            tab.page.keyboard.press("Enter")
        expect(table).to_contain_text("Portside")
        expect(table).to_contain_text("Handbook")
        assert calls[-3:] == [overview, status, gateway], calls
        before = len(calls)
        tab.button("Handbook").press("Enter")
        expect(tab.root.locator(".gl-breadcrumb strong")).to_have_text("Handbook")
        assert calls[before:] == [("/rpc/view", "overview", handbook)], calls
        assert [x for x in calls if x[0].endswith("/action")] == expected_writes
        assert not tab.errors and not tab.failures
        tab.page.close()


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
