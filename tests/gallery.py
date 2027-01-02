"""Reproduce the public WebApp screenshots from synthetic data, offline."""

import argparse
import json
import math
import random
import re
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from galere import (
    VERSION,
    activation,
    cards,
    diagnostics,
    documents,
    host,
    permission_notices,
    runs,
    staff_models,
    updates,
    workspace,
)
from galere.github import Unavailable
from galere.manager import Manager
from galere.prompts import signature
from galere.scheduler import complete
from galere.store import Error, encode

from .browser_engine import add_browser_options, browser_target
from .fake import HEAD, ISSUE, PR, Forge, item, resolve_reasoning
from .projects_browser import tab_to, visible_focus
from .queues_browser import scenarios as merge_queues
from .stats_browser import check_quota_polling
from .test_ci import (
    OTHER,
    REPO,
    SECOND,
    Actions,
    action,
    completed_suite,
    dormant_suite,
    resource,
    suite,
    suite_job,
)
from .test_github import key as github_key
from .token_stats_browser import forum_turns, standalone
from .update_browser import scenarios as overview_recovery
from .usability import browser, hold_reply


def permission_warning(w, folder):
    home = w.home
    keyboard = w.page.keyboard

    def focus_with_keyboard(button):
        button.focus()
        keyboard.press("Shift+Tab")
        tab_to(keyboard, button)

    home.secret = json.dumps({1: github_key()[1]})
    project = home.create(name="Portside", apps={"default": {"id": 1, "installation": 2, "slug": "example"}})
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    home.permissions.pop("checks")
    home.permissions.pop("statuses")
    permission_notices.check(home.store, home.service.apps, activation.LOADED_BUILD)
    w.click("Refresh")
    w.has("example needs checks (read), commit statuses (read) on demo/project.")
    w.audit("github-permission-warning")
    w.root.screenshot(path=folder / "github-permission-warning.png", animations="disabled")
    w.button("Open GitHub access").press("Enter")
    w.has("Test repository access")
    expect(w.root.get_by_role("tab", name="GitHub access")).to_have_attribute("aria-selected", "true")
    w.click("Verify access")
    w.contains("Grant example checks (read), commit statuses (read) on demo/project.")
    home.permissions.update(checks="read", statuses="read")
    w.click("Verify access")
    w.has("Access verified")
    home.now += permission_notices.RETRY_SECONDS
    permission_notices.check(home.store, home.service.apps, activation.LOADED_BUILD)
    w.click("All projects")
    expect(w.button("Open GitHub access")).to_have_count(0)
    w.page.clock.install()
    for view, fallback in (("Projects", "Filter"), ("Overview", "Timeline →")):
        w.nav(view)
        for move_focus in (False, True):
            build = f"{home.now:016x}"
            home.permissions.pop("checks")
            home.permissions.pop("statuses")
            permission_notices.check(home.store, home.service.apps, build)
            w.click("Refresh")
            warning = w.button("Open GitHub access")
            focus_with_keyboard(warning)
            target = w.button(fallback)
            if move_focus:
                target = w.button("Refresh")
                focus_with_keyboard(target)
            home.permissions.update(checks="read", statuses="read")
            home.now += permission_notices.RETRY_SECONDS
            permission_notices.check(home.store, home.service.apps, build)
            w.page.clock.fast_forward(5000)
            expect(warning).to_have_count(0)
            visible_focus(target)
    assert not w.failures


def rejected_turn(w, folder):
    """Compare operator-only recovery with an ordinary retry exhaustion."""
    home = w.home
    ids = random.Random(42)
    home.store.ident = lambda: f"{ids.getrandbits(80):020x}"
    home.service.github = forge = Forge(lambda *args, **kw: None)
    project = home.create(name="Portside", slots=1)
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    forge.open()
    title = "Keep the release build checks active"
    home.service.operator("card.create", dict(project=project, title=title, links={"task": ISSUE}))
    home.engine.dispatch()
    forge.publish(home.pending[0])
    forge.pulls[PR]["draft"] = True
    home.finish(links={"task": ISSUE, "delivery": PR})
    home.engine.dispatch()
    home.finish("decline", reason="Run the checks with assertions disabled.")
    home.engine.dispatch()
    run = home.pending.pop()
    forge.pulls[PR]["head"]["sha"] = "b" * 40
    complete(
        home.store,
        run["request"],
        error="Codex rejected this request (policy). No automatic retry.",
        metrics=dict(provider_rejection="policy", changed_heads={PR: dict(recorded=HEAD, observed="b" * 40)}),
    )
    home.engine.reconcile()
    home.service.operator(
        "card.create", dict(project=project, title="Update release notes", links={"task": "work:notes"})
    )
    for _ in range(3):
        home.engine.dispatch()
        complete(home.store, home.pending.pop()["request"], error="Missing reply")
        home.engine.reconcile()
    w.page.set_viewport_size(dict(width=1280, height=1160))
    w.click("Refresh")
    w.nav("Cards")
    w.click("Open card " + title)
    dialog = w.dialog("Card PORT-1")
    w.page.mouse.move(1, 1)
    expect(dialog.locator(".gl-card-pulls")).to_contain_text("bbbbbbbb")
    advice = dialog.locator(".gl-advice")
    expect(advice).to_contain_text("Only the operator")
    expect(advice).to_contain_text("Leave it stalled")
    expect(advice).not_to_contain_text("Technician")
    w.audit("rejected-turn")
    dialog.screenshot(path=folder / "rejected-turn.png", animations="disabled")
    w.close()
    w.click("Open card Update release notes")
    w.contains("have the Technician repair this card")
    assert not w.failures


def quota_polling(w, folder):
    w.home.create(name="Portside")
    check_quota_polling(w)
    w.page.mouse.move(1, 1)
    w.page.evaluate("document.activeElement?.blur()")
    w.page.set_viewport_size(dict(width=1280, height=1500))
    header = w.root.locator(".gl-group").filter(has_text="Codex quota used").bounding_box()
    primary = w.root.locator(".gl-axis-row").filter(has_text="Codex primary").bounding_box()
    header["height"] = primary["y"] + primary["height"] - header["y"]
    w.page.screenshot(path=folder / "quota-polling.png", clip=header)
    assert not w.failures


def token_lanes(w, folder):
    forum_turns(w)
    w.home.now += 1800
    standalone(w, 42)
    w.home.now += 3600
    w.click("Refresh")
    w.has("≈ 1,200 tokens in view")
    w.page.mouse.move(1, 1)
    w.page.evaluate("document.activeElement?.blur()")
    w.audit("token-lanes")
    w.page.set_viewport_size(dict(width=1280, height=1500))
    timeline = w.root.locator(".gl-timeline")
    box = timeline.bounding_box()
    chart = timeline.locator(".gl-axis-row").filter(has_text="Estimated tokens").bounding_box()
    box["height"] = chart["y"] + chart["height"] - box["y"]
    w.page.screenshot(path=folder / "token-lanes.png", clip=box)
    assert not w.failures


def review_evidence(w, folder):
    home = w.home
    ids = random.Random(42)
    home.store.ident = lambda: f"{ids.getrandbits(80):020x}"
    project = home.create(name="Portside", slots=1)
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    title = "Measure allocation costs for the new parser"
    card = home.service.operator(
        "card.create", dict(project=project, title=title, links={"task": "work:parser"})
    )
    home.engine.dispatch()
    home.finish()
    home.engine.dispatch()
    review = home.pending[0]
    selection = workspace.directory(home.store, review) / workspace.evidence_name(review)
    selection.mkdir(parents=True)
    for name in ("timings.csv", "allocations.csv", "README", "SHA256SUMS"):
        (selection / name).write_bytes(b"x" * 32768)
    home.finish("accept")
    w.click("Refresh")
    w.nav("Cards")
    w.click("Open card " + title)
    dialog = w.dialog("Card PORT-local-1")
    dialog.get_by_text("Saved review evidence (1)").click()
    expect(dialog).to_contain_text("Reviewer · 4 files · 128 KiB")
    expect(dialog).to_contain_text(f"cards/{card}.evidence-" + review["request"])
    w.audit("review-evidence")
    dialog.screenshot(path=folder / "review-evidence.png")
    w.page.set_viewport_size(dict(width=390, height=844))
    w.audit("review-evidence-phone")
    assert not w.failures


def stalled_cards(w, folder):
    """Stop a real review loop, then find it alongside an ordinary block."""
    home = w.home
    project = home.create(name="Portside", slots=1)
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)

    def create(title, task):
        home.service.operator("card.create", dict(project=project, title=title, links={"task": task}))

    create("Handle empty imports", "work:imports")
    for _ in range(3):
        home.engine.dispatch()
        home.finish("ready")
        home.engine.dispatch()
        home.finish("decline", reason="Check the empty file case.")
    home.engine.dispatch()
    assert not home.pending
    create("Update the export format", "work:export")
    home.engine.dispatch()
    home.finish("blocked", reason="Which date format should we use?")
    create("Document the new format", "work:guide")

    w.click("Refresh")
    expect(w.button("Blocked or waiting · Portside · 2")).to_be_visible()
    expect(w.button("Blocked 1 · Portside")).to_be_visible()
    w.click("Stalled 1 · Portside")
    board = w.root.get_by_role("table", name="Cards")
    expect(board.locator("tbody tr")).to_have_count(1)
    expect(board).to_contain_text("Handle empty imports")
    w.button("Filter").press("Enter")
    stalled = w.button("Stalled")
    expect(stalled).to_have_attribute("aria-pressed", "true")
    stalled.press("Enter")
    expect(stalled).to_be_focused()
    expect(stalled).to_have_attribute("aria-pressed", "false")
    w.page.keyboard.press("Escape")
    expect(board.locator("tbody tr")).to_have_count(3)
    w.project_list()
    w.click("Ready to start · Portside · 1")
    expect(board.locator("tbody tr")).to_have_count(1)
    expect(board).to_contain_text("Document the new format")
    w.nav("Overview")
    expect(w.button("Open cards 3")).to_be_visible()
    expect(w.button("Stalled 1")).to_be_visible()
    w.page.mouse.move(1, 1)
    w.page.evaluate("document.activeElement?.blur()")
    w.audit("stalled-overview")
    w.root.locator(".gl-metrics").screenshot(path=folder / "stalled-overview.png")
    w.click("Blocked 1")
    expect(board.locator("tbody tr")).to_have_count(1)
    expect(board).to_contain_text("Update the export format")
    w.nav("Overview")
    w.click("Blocked or waiting 2")
    expect(board.locator("tbody tr")).to_have_count(2)
    expect(board.locator("tr").filter(has_text="Handle empty imports")).to_contain_text("Stalled")
    expect(board.locator("tr").filter(has_text="Update the export format")).to_contain_text("Blocked")
    w.page.set_viewport_size(dict(width=1180, height=500))
    w.page.mouse.move(1, 1)
    w.page.evaluate("document.activeElement?.blur()")
    w.audit("stalled-cards")
    w.root.screenshot(path=folder / "stalled-cards.png")
    w.click("Open card Handle empty imports")
    w.contains("Loop paused after 3 visits to develop/develop")
    w.close()
    w.click("Open card Update the export format")
    w.contains("Which date format should we use?")
    assert not w.failures


def quiet_host(w, folder):
    home = w.home
    ids = random.Random(42)
    home.store.ident = lambda: f"{ids.getrandbits(80):020x}"
    project = home.create(name="Portside", slots=1)
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    title = "Measure callback latency"
    home.service.operator("card.create", dict(project=project, title=title, links={"task": ISSUE}))
    home.engine.dispatch()
    home.finish("blocked", reason="Eight pairs met the load limits. Continue with the remaining 24 pairs.")
    w.click("Refresh")
    w.click("Portside")
    w.click("Blocked or waiting 1")
    w.button("Open card " + title).press("Enter")
    w.click("Wait for a quiet host")
    expect(w.button("Start waiting")).to_be_disabled()
    w.field("Maximum busy CPUs").fill("1")
    expect(w.button("Start waiting")).to_be_enabled()
    w.field("Also check individual CPUs").check()
    w.field("Maximum use per selected CPU (%)").fill("10")
    w.field("Logical CPU IDs").fill("1,")
    expect(w.button("Start waiting")).to_be_disabled()
    w.field("Logical CPU IDs").fill("1, 5")
    w.page.mouse.move(1, 1)
    w.page.evaluate("document.activeElement?.blur()")
    w.page.set_viewport_size(dict(width=1280, height=640))
    w.audit("blocked-quiet-host")
    w.dialog("Wait for a quiet host").screenshot(path=folder / "blocked-quiet-host.png")
    w.page.set_viewport_size(dict(width=390, height=844))
    w.audit("blocked-quiet-host-phone")
    w.page.set_viewport_size(dict(width=1280, height=860))
    w.click("Start waiting")
    dialog = w.dialog("Card PORT-1")
    expect(dialog).to_contain_text("Logical CPUs 1, 5")
    expect(w.button("Wait for a quiet host")).to_have_count(0)
    w.close()
    home.now += 60
    with patch(
        "galere.scheduler.logical_cpu_load", return_value=dict(enumerate([50, 25, 30, 30, 50, 40, 10, 5]))
    ):
        home.engine.dispatch()
    assert not home.pending
    w.click("Refresh")
    w.contains("Waiting for quiet host")
    w.button("Open card " + title).press("Enter")
    dialog = w.dialog("Card PORT-1")
    expect(dialog).to_contain_text("selected CPU peak 40%")
    w.audit("quiet-host")
    dialog.screenshot(path=folder / "quiet-host.png")
    assert not w.failures


def verification_retry(w, folder):
    """Refresh the waiting shortcut and run filter while a saved reply is being checked."""
    home = w.home
    ids = random.Random(42)
    home.store.ident = lambda: f"{ids.getrandbits(80):020x}"
    project = home.create(name="Portside", slots=1)
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    title = "Keep filters when switching tabs"
    card = home.service.operator("card.create", dict(project=project, title=title, links={"task": ISSUE}))
    home.engine.dispatch()
    run = home.pending.pop()
    home.now += 7
    reply = encode(
        dict(
            request=run["request"],
            status="report",
            links={"task": ISSUE, "report": ISSUE + "#issuecomment-1"},
        )
    )
    assert runs.defer_check(home.store, run, reply, {"tokens": 20, "token_status": "complete"})
    home.now += 3600

    def press(name):
        w.button(name).press("Enter")

    def refresh_filter(total):
        # A new row distinguishes a completed refresh from the previous board.
        home.service.operator(
            "card.create", dict(project=project, title=f"Other task {total}", links={"task": f"work:{total}"})
        )
        press("Refresh")
        press("Filter")
        expect(w.dialog("Filter")).to_contain_text(f"1 of {total} cards")

    press("Refresh")
    press("Portside")
    w.contains("Verifying reply")
    press("Blocked or waiting 1")
    board = w.root.get_by_role("table", name="Cards")
    expect(board).to_contain_text("Developer · Verifying reply")
    with patch.object(home, "start") as launch:
        home.engine.reconcile()
        launch.assert_called_once()
    refresh_filter(2)
    expect(w.button("Blocked or waiting")).to_have_attribute("aria-pressed", "true")
    w.field("Run state").press("End")
    expect(w.field("Run state")).to_have_value("verifying")
    w.page.keyboard.press("Escape")
    expect(board).to_contain_text("Developer · Verifying reply")

    assert runs.claim(home.store, run["id"], 42, home.now)
    refresh_filter(3)
    expect(w.field("Run state")).to_have_value("verifying")
    w.page.keyboard.press("Escape")
    opener = w.button("Open card " + title)
    opener.press("Enter")
    dialog = w.dialog("Card PORT-1")
    expect(dialog).to_contain_text(card)
    expect(dialog).to_contain_text("Developer · Verifying reply")
    expect(dialog).to_contain_text("Galère saved the Worker’s reply")
    expect(dialog).to_contain_text("The Worker slot is free")
    expect(dialog.locator(".gl-line").filter(has_text="Developer")).to_contain_text("7s · Verifying reply")
    w.audit("verifying-reply")
    dialog.screenshot(path=folder / "verifying-reply.png")
    w.page.keyboard.press("Escape")
    expect(opener).to_be_focused()
    w.root.locator("nav").get_by_role("button", name="Stats", exact=True).press("Enter")
    lane = w.root.locator(".gl-lane-name").filter(has_text=title)
    expect(lane).to_contain_text("Developer · Verifying reply")
    w.field("Project").select_option(project)
    expect(lane).to_contain_text("Developer · Verifying reply")
    w.tab("Events")
    w.root.get_by_role("button", name=re.compile("^Inspect .*Verifying reply · 7s · 20 tokens")).click()
    w.click("View session")
    session = w.root.get_by_role("dialog", name=re.compile("^Developer · "))
    expect(session).to_contain_text("Working on the test task")
    expect(session.locator(".gl-tag").first).to_have_text("Verifying reply")
    w.page.set_viewport_size(dict(width=1280, height=1120))
    w.page.mouse.move(1, 1)
    w.page.evaluate("document.activeElement?.blur()")
    w.audit("verification-session")
    session.screenshot(path=folder / "verification-session.png")
    assert not w.failures


def reviewed_delivery(home, manager, issue, title, first, second):
    forge = manager.gh
    forge.open(issue)
    forge.issues[issue]["title"] = title
    card = manager.intake(dict(issue=issue))
    home.engine.dispatch()
    for url in (first, second):
        forge.publish(home.pending[0], url, issue=issue)
        forge.pulls[url]["draft"] = True
    home.finish(links={"task": issue, "delivery": first, "delivery-2": second})
    home.engine.dispatch()
    for url in (first, second):
        forge.report(home.pending[0], url)
    home.finish("accept")
    manager.reconcile()
    return card


def request_review(home, manager, issue, card):
    evidence = issue + "#issuecomment-42"
    manager.gh.issues[issue]["comments_log"].append(item(manager.operator, evidence, "Please review again."))
    manager.feedback(dict(card=card, evidence=evidence, worker="Reviewer"))
    home.engine.dispatch()


def delivery_ci(w, folder):
    home = w.home
    ids = random.Random(42)
    home.store.ident = lambda: f"{ids.getrandbits(80):020x}"
    home.engine.github = home.service.github = forge = Forge(lambda *args, **kw: None)
    api = Actions(forge)
    api.checks[SECOND] = [action(200, "Integration tests", "failure", SECOND)]
    project = home.create(name="Portside", resources=[resource(), resource(SECOND)])
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    manager = Manager(home.store, project, forge)
    card = reviewed_delivery(home, manager, ISSUE, "Build the command line client for macOS", PR, OTHER)
    w.click("Refresh")
    w.nav("Overview")
    panel = w.root.locator(".gl-panel").filter(has_text="Needs your decision")
    expect(panel).to_contain_text("CI · Passed")
    expect(panel).to_contain_text("CI · Failed")
    expect(panel.get_by_role("link", name="Integration tests")).to_have_attribute(
        "href", api.checks[SECOND][0]["details_url"]
    )
    w.audit("delivery-ci")
    panel.screenshot(path=folder / "delivery-ci.png")
    w.click("View card")
    dialog = w.dialog("Card PORT-1")
    expect(dialog).to_contain_text("Integration tests")
    expect(dialog).to_contain_text("Ready")
    w.page.evaluate("document.activeElement?.blur()")
    w.audit("delivery-card")
    dialog.screenshot(path=folder / "delivery-card.png")

    def keyboard():
        dialog.get_by_role("link", name="demo/project#2").focus()
        for control in (
            dialog.get_by_role("link", name="demo/consumer#42"),
            dialog.get_by_role("link", name="Integration tests"),
            w.field("Failed CI at merge"),
        ):
            w.page.keyboard.press("Tab")
            expect(control).to_be_focused()

    keyboard()
    w.field("Failed CI at merge").select_option("true")
    expect(w.field("Failed CI at merge")).to_have_value("true")
    w.click("Mark read")
    w.click("Mark unread")
    w.click("Mark read")
    w.button("Mark unread").wait_for()
    w.close()
    expect(panel).to_contain_text("Read")
    w.click("View card")
    w.button("Mark read").wait_for()
    expect(w.field("Failed CI at merge")).to_have_value("true")
    w.page.set_viewport_size(dict(width=390, height=844))
    keyboard()
    w.audit("delivery-ci-phone")
    w.close()
    w.page.set_viewport_size(dict(width=1280, height=1000))
    failed = api.checks[SECOND]
    api.suites[SECOND] = [completed_suite(HEAD, 40), dormant_suite()]
    api.checks[SECOND] = [suite_job(HEAD, 40, 100, "Integration tests")]
    w.click("View card")
    w.field("Failed CI at merge").select_option("false")
    mark = dialog.get_by_role("button", name="Mark suite dormant · CodSpeed suite #42")
    expect(mark).to_be_enabled()
    mark.focus()
    w.page.keyboard.press("Enter")
    confirmation = w.dialog("Mark suite dormant")
    expect(confirmation).to_contain_text("from an inactive integration")
    confirmation.get_by_role("button", name="Mark suite dormant", exact=True).click()
    restore = dialog.get_by_role("button", name="Wait for suite · Suite #42")
    expect(restore).to_be_visible()
    expect(dialog.get_by_text("CI · Passed", exact=True)).to_have_count(2)
    w.page.evaluate("document.activeElement?.blur()")
    w.audit("dormant-check-suite")
    dialog.locator(".gl-card-pulls").screenshot(path=folder / "dormant-check-suite.png")
    suites = api.suites[SECOND]
    api.suites[SECOND] = Unavailable("Cannot list suites.")
    w.close()
    w.click("Refresh")
    w.click("View card")
    expect(dialog).to_contain_text("CI · Unknown")
    expect(restore).to_be_enabled()
    expect(mark).to_have_count(0)
    w.page.evaluate("document.activeElement?.blur()")
    w.audit("dormant-suite-listing-outage")
    dialog.locator(".gl-card-pulls").screenshot(path=folder / "dormant-suite-listing-outage.png")
    restore.click()
    expect(restore).to_have_count(0)
    api.suites[SECOND] = suites
    w.close()
    w.click("Refresh")
    w.click("View card")
    expect(mark).to_be_visible()
    expect(dialog).to_contain_text("CI · Pending")
    api.suites[SECOND] = []
    api.checks[SECOND] = failed
    w.close()
    w.nav("Project")
    policy = w.field("Ignore failed CI by default when merging")
    expect(policy).not_to_be_checked()
    policy.check()
    w.click("Save changes")
    w.has("Saved to project Git")
    assert home.overview()["project"]["config"]["ignore_failed_ci"]
    policy.locator("..").screenshot(path=folder / "delivery-default.png")

    for repo, number in ((REPO, 42), (SECOND, 43)):
        api.suites[repo] = [dict(suite(jobs=1), id=number)]
        api.checks[repo][0]["check_suite"] = {"id": number}
    request_review(home, manager, ISSUE, card)
    w.click("Refresh")
    w.nav("Cards")
    w.click("Open card " + forge.issues[ISSUE]["title"])
    expect(dialog.get_by_text("Draft", exact=True)).to_have_count(2)
    expect(dialog).to_contain_text("CI · Pending")
    expect(dialog).to_contain_text("CI · Failed")
    for number, url in ((42, PR), (43, OTHER)):
        expect(dialog.get_by_role("link", name=f"GitHub Actions suite #{number}")).to_have_attribute(
            "href", url + "/checks"
        )
    expect(dialog.get_by_role("link", name="Integration tests")).to_have_attribute(
        "href", api.checks[SECOND][0]["details_url"]
    )
    expect(w.field("Failed CI at merge")).to_have_count(0)
    expect(w.button("Mark read")).to_have_count(0)
    w.page.evaluate("document.activeElement?.blur()")
    w.audit("delivery-rework")
    dialog.screenshot(path=folder / "delivery-rework.png")
    w.close()

    api.suites[REPO] = []
    api.checks[REPO][0].pop("check_suite")
    api.suites[SECOND] = [completed_suite(HEAD, 40), dormant_suite()]
    api.checks[SECOND] = [suite_job(HEAD, 40, 100, "Integration tests")]
    for url in (PR, OTHER):
        forge.report(home.pending[0], url)
    home.finish("accept")
    manager.reconcile()
    w.click("Refresh")
    w.click("Open card " + forge.issues[ISSUE]["title"])
    expect(mark).to_be_enabled()
    mark.click()
    confirmation.get_by_role("button", name="Mark suite dormant", exact=True).click()
    expect(restore).to_be_visible()
    for url in (PR, OTHER):
        forge.approve(url=url)
    manager.confirm(dict(card=card))
    suites = api.suites[SECOND]
    api.suites[SECOND] = Unavailable("Cannot list suites.")
    w.close()
    w.click("Refresh")
    w.click("Open card " + forge.issues[ISSUE]["title"])
    expect(dialog).to_contain_text("CI · Unknown")
    expect(restore).to_be_enabled()
    restore.click()
    expect(restore).to_have_count(0)
    api.suites[SECOND] = suites
    w.close()
    w.click("Refresh")
    w.click("Open card " + forge.issues[ISSUE]["title"])
    expect(mark).to_be_enabled()
    mark.click()
    confirmation.get_by_role("button", name="Mark suite dormant", exact=True).click()
    expect(restore).to_be_visible()
    with home.store.transaction("supervisor") as tx:
        cards.advance(tx, tx.card(card), "blocked", reason="Cannot verify CI for the consumer.")
    api.rules[SECOND] = Unavailable("Cannot read destination rules.")
    w.close()
    w.click("Refresh")
    w.click("Open card " + forge.issues[ISSUE]["title"])
    expect(restore).to_be_enabled()
    expect(dialog).to_contain_text("CI · Unknown")
    w.page.evaluate("document.activeElement?.blur()")
    w.audit("blocked-dormant-suite")
    dialog.locator(".gl-card-pulls").screenshot(path=folder / "blocked-dormant-suite.png")
    w.page.set_viewport_size(dict(width=390, height=844))
    w.audit("blocked-dormant-suite-phone")
    restore.click()
    expect(restore).to_have_count(0)
    expect(dialog).to_contain_text("CI · Pending")
    with home.store.transaction(read=True) as tx:
        assert tx.card(card)["phase"] == "blocked"
    assert not w.failures


def decision_focus(w, folder):
    """Follow keyboard focus through separate list and detail polls."""
    home = w.home
    home.engine.github = home.service.github = forge = Forge(lambda *args, **kw: None)
    api = Actions(forge)
    api.checks[SECOND] = [action(200, "Integration tests", "failure", SECOND)]
    project = home.create(name="Portside", resources=[resource(), resource(SECOND)])
    home.now += 1
    other_project = home.create(name="Handbook")
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    manager = Manager(home.store, project, forge)

    panel = w.root.locator(".gl-panel").filter(has_text="Needs your decision")
    selector = w.field("Project")
    dialogs = w.root.locator('[role="dialog"]')
    keyboard = w.page.keyboard
    w.button("Refresh").press("Enter")
    expect(selector).to_be_enabled()
    w.page.clock.install()
    sequence = iter(range(50, 100))

    def deliver(title):
        number = next(sequence)
        issue = f"https://github.com/{REPO}/issues/{number}"
        card = reviewed_delivery(
            home,
            manager,
            issue,
            title,
            f"https://github.com/{REPO}/pull/{number}",
            f"https://github.com/{SECOND}/pull/{number}",
        )
        return issue, card

    def check_late_overview(other, issue, card):
        opener = other.get_by_role("button", name="View card")
        opener.press("Enter")
        tab_to(keyboard, w.field("Failed CI at merge"))
        delayed = hold_reply(w, "overview")
        request_review(home, manager, issue, card)
        w.page.clock.fast_forward(5000)
        w.page.wait_for_function("held => held.value", arg=delayed)
        visible_focus(w.button("Close"))
        keyboard.press("Escape")
        visible_focus(opener)
        new_card = w.button("New card")
        tab_to(keyboard, new_card, "Shift+Tab")
        delayed.evaluate("held => held.release()")
        expect(other).to_have_count(0)
        visible_focus(new_card)

    for width in (390, 1280):
        w.page.set_viewport_size(dict(width=width, height=844))
        for view in ("Projects", "Overview"):
            w.project_list()
            if view == "Overview":
                selector.select_option(project)
                fallback = w.button("Timeline →")
            else:
                fallback = w.button("Filter")
                fallback.press("Enter")
                w.field("Search projects").fill("Portside")
                keyboard.press("Escape")
            for remaining in (True, False):
                issue, card = deliver("Build the command line client for macOS")
                if remaining:
                    other_issue, other_card = deliver("Publish the release notes")
                w.button("Refresh").press("Enter")
                opener = (
                    panel.locator(".gl-line")
                    .filter(has_text="Build the command line client")
                    .get_by_role("button", name="View card", include_hidden=True)
                )
                other = panel.locator(".gl-line").filter(has_text="Publish the release notes")
                ci_choice = w.field("Failed CI at merge")
                mark_read = w.button("Mark read")
                action_button = ci_choice if width == 1280 else mark_read

                opener.press("Enter")
                tab_to(keyboard, action_button)
                keyboard.press("Escape")
                visible_focus(opener)
                if remaining and view == "Overview":
                    selector.select_option(other_project)
                    expect(w.root.locator(".gl-breadcrumb strong")).to_have_text("Handbook")
                    opener.press("Enter")
                    tab_to(keyboard, action_button)
                    keyboard.press("Escape")
                    visible_focus(w.root.get_by_role("tab", name="Overview"))
                    expect(selector).to_have_value(project)

                opener.press("Enter")
                tab_to(keyboard, action_button)
                request_review(home, manager, issue, card)
                delayed = hold_reply(w, "detail")
                w.page.clock.fast_forward(5000)
                w.page.wait_for_function("held => held.value", arg=delayed)
                expect(opener).to_have_count(0)
                expect(other).to_have_count(int(remaining))
                if remaining:
                    edit = w.button("Edit priority")
                    tab_to(keyboard, edit, "Shift+Tab")
                    if width == 1280:
                        keyboard.press("Enter")
                        tab_to(keyboard, w.field("Priority"))
                delayed.evaluate("held => held.release()")
                expect(ci_choice).to_have_count(0)
                expect(mark_read).to_have_count(0)
                # The card refresh must also render beneath the nested editor.
                expect(dialogs.first.get_by_text("Draft", exact=True)).to_have_count(2)
                if remaining:
                    if width == 1280:
                        visible_focus(w.field("Priority"))
                        keyboard.press("Escape")
                    visible_focus(edit)
                else:
                    visible_focus(w.button("Close"))
                keyboard.press("Escape")
                expect(dialogs).to_have_count(0)
                visible_focus(fallback)
                expect(selector).to_have_value(project if view == "Overview" else "")
                if view == "Projects":
                    expect(w.root.get_by_role("table", name="Projects").locator("tbody tr")).to_have_count(1)
                    expect(w.root.get_by_role("table", name="Projects")).to_contain_text("Portside")
                elif not remaining:
                    expect(panel).to_contain_text("No decisions pending.")
                    if width == 1280:
                        w.audit("decision-return-focus")
                        panel.locator("..").screenshot(path=folder / "decision-return-focus.png")
                home.finish("blocked", reason="Waiting for the review fixture.")
                if remaining:
                    if view == "Overview" and width == 1280:
                        check_late_overview(other, other_issue, other_card)
                    else:
                        request_review(home, manager, other_issue, other_card)
                    home.finish("blocked", reason="Waiting for the review fixture.")
    assert not w.failures


def issue_wait(w, folder):
    home = w.home
    home.service.github = forge = Forge(lambda *args, **kw: None)
    project = home.create(name="Portside")
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    manager = Manager(home.store, project, forge)
    task, earlier, pending, pull = (ISSUE, ISSUE + "2", ISSUE + "3", ISSUE.replace("issues/1", "pull/17"))
    for url in (task, earlier, pending):
        forge.open(url)
    forge.issues[task]["title"] = "Measure key rotation on the target branch"
    forge.issues[earlier].update(state="closed", state_reason="completed")
    forge.issues[pending].update(state="closed", state_reason="completed")
    forge.pulls[pull] = item("author", pull, pending, merged=False, base=dict(ref="main"))
    manager.intake(
        dict(
            issue=task,
            dependencies=[earlier, pending],
            require_closed=[pending],
            merge_evidence={pending: [pull]},
        )
    )
    w.click("Refresh")
    w.nav("Cards")
    w.click("Open card Measure key rotation on the target branch")
    w.contains("Waiting for merge into demo/project")
    w.has("Completed on GitHub")
    assert w.link(pull).geturl() == pull
    w.audit("issue-prerequisites")
    w.root.get_by_role("heading", name="Prerequisites", exact=True).locator("..").screenshot(
        path=folder / "issue-prerequisites.png"
    )
    w.page.set_viewport_size(dict(width=390, height=844))
    w.audit("issue-prerequisites-phone")
    assert not w.failures


def approval_reply(w, folder, *, proposal):
    home = w.home
    home.service.github = forge = Forge(lambda *args, **kw: None)
    project = home.create(name="Portside")
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    forge.open()
    issue = forge.issues[ISSUE]
    title = "Reduce parser allocations" if proposal else "Keep the last selected project"
    issue["title"] = title
    Manager(home.store, project, forge).intake({"issue": ISSUE})
    home.engine.tick(timers=False)
    if proposal:
        links = dict(task=ISSUE)
        for key in ("report", "proposal"):
            links[key] = ISSUE + "#issuecomment-" + str(len(links))
            issue["comments_log"].append(
                item(
                    "example[bot]",
                    links[key],
                    signature(home.pending[0]),
                    updated_at=f"2026-01-01T10:0{len(links)}:00Z",
                )
            )
            home.finish("report" if key == "report" else "ready", links=links)
            home.engine.tick(timers=False)
        name = "proposal-approval"
    else:
        forge.publish(home.pending[0])
        pull = forge.pulls[PR]
        pull["comments_log"].append(item("example[bot]", PR + "#issuecomment-1", pull["body"]))
        pull.update(user={"login": "operator"}, body=ISSUE)
        home.finish(links=dict(task=ISSUE, delivery=PR))
        home.engine.tick(timers=False)
        forge.report(home.pending[0])
        home.finish("accept")
        name = "pr-approval"
    w.click("Refresh")
    w.nav("Cards")
    w.click("Open card " + title)
    field = w.root.locator(".gl-approval-reply code")
    expect(field).to_contain_text(links["proposal"] if proposal else HEAD)
    w.audit(name)
    w.root.locator(".gl-advice").screenshot(path=folder / f"{name}.png")
    w.page.evaluate(
        "Object.defineProperty(navigator, 'clipboard', {value: {writeText: text => window.copied = text}})"
    )
    w.click("Copy approval")
    assert w.page.evaluate("window.copied") == field.inner_text()
    w.page.set_viewport_size(dict(width=390, height=844))
    w.audit(name + "-phone")
    assert not w.failures


def umbrella_decision(w, folder):
    home = w.home
    home.service.github = forge = Forge(lambda *args, **kw: None)
    project = home.create(name="Portside")
    home.service.projects.pause(project, False)
    home.scheduler(None, True, 1)
    manager = Manager(home.store, project, forge)
    forge.open()
    forge.label(ISSUE, "umbrella")
    issue = forge.issues[ISSUE]
    issue["title"] = "Ship the next release"
    manager.intake({"issue": ISSUE})
    links = {"task": ISSUE}
    for key, result, at in (("plan", "ready", "10:00"), ("report", "accept", "11:40")):
        home.engine.tick(timers=False)
        links[key] = ISSUE + "#issuecomment-" + str(len(links))
        issue["comments_log"].append(
            item("example[bot]", links[key], signature(home.pending[0]), updated_at=f"2026-01-01T{at}:00Z")
        )
        home.finish(result, links=links)
    for name, message, closed_at in (
        ("umbrella-decision", "close the umbrella as completed", None),
        ("umbrella-closed", "closed before the latest review", "11:15"),
        ("umbrella-completed", "No comment is needed", "11:45"),
    ):
        if closed_at:
            issue.update(
                state="closed",
                state_reason="completed",
                closed_by={"login": "operator"},
                closed_at=f"2026-01-01T{closed_at}:00Z",
            )
            manager.reconcile()
        w.click("Refresh")
        w.nav("Cards")
        w.click("Open card Ship the next release")
        w.contains(message)
        assert w.link("Open umbrella issue").geturl() == ISSUE
        assert w.link("Read latest review").geturl() == links["report"]
        assert w.link("Read plan").geturl() == links["plan"]
        w.audit(name)
        expect(w.root.get_by_role("button", name="Copy approval")).to_have_count(
            int(name != "umbrella-completed")
        )
        if name != "umbrella-completed":
            w.root.locator(".gl-advice").screenshot(path=folder / f"{name}.png")
        w.close()
    # Switch accounts after the completed closure, before the next Manager scan.
    saved = home.overview()["project"]
    with patch.object(home.service.projects, "verify", None):
        home.service.projects.save(project, {**saved["config"], "operator": "successor"}, saved["revision"])
    w.click("Refresh")
    w.click("Open card Ship the next release")
    w.contains("Another account closed this umbrella.")
    w.contains("post a fresh approval comment as @successor")
    w.contains("You can leave the issue closed.")
    expect(w.root.get_by_text("No comment is needed", exact=False)).to_have_count(0)
    w.audit("umbrella-operator-change")
    w.root.locator(".gl-advice").screenshot(path=folder / "umbrella-operator-change.png")
    assert not w.failures


def example(home, *, extra_resources=(), label="ready"):
    """Use real scheduling decisions and fictional Worker replies for the gallery."""
    # Keep the synthetic IDs stable when regenerating screenshots.
    ids = random.Random(42)
    home.store.ident = lambda: f"{ids.getrandbits(80):020x}"
    home.engine.github = home.service.github = forge = Forge(lambda *args, **kw: None)
    repo = "portside/example"
    url = f"https://github.com/{repo}"
    home.now += 11 * 3600
    start = home.now
    project = home.create(
        name="Portside",
        resources=[{"type": "github_repository", "name": repo}, *extra_resources],
        slots=2,
        label=label,
    )

    def act(action, **fields):
        return home.service.operator(action, dict(project=project, **fields))

    def advance(minutes):
        for _ in range(minutes):
            home.now += 60
            t = (home.now - start) / 60
            slots = len(home.pending)
            temperature = 40 + slots * 15 + 3 * math.sin(t / 4)
            home.metrics.update(
                cpu_percent=round(8 + slots * (27 + 12 * math.sin(t / 6) + 7 * math.sin(t / 2))),
                cpu_temperatures_c={
                    "coretemp · Package id 0": round(temperature + 3),
                    "coretemp · Core 0": round(temperature - 3 + 4 * math.sin(t / 3)),
                    "coretemp · Core 1": round(temperature - 5 + 6 * math.cos(t / 5)),
                },
                available_mib=round(12500 - slots * (2300 + 540 * math.sin(t / 19))),
                disk_mib=round(47000 - slots * 3350 - t * 7),
                workspace_disks={"7": dict(free_mib=12500 - slots * 2200 - t * 12, projects=[project])},
            )
            elapsed = (t + 20) % 300
            home.engine.sample(
                quotas={
                    "codex": {
                        "primary": dict(
                            remaining=100 - int(elapsed / 5),
                            minutes=300,
                            resets_at=home.now + (300 - elapsed) * 60,
                        ),
                        "secondary": dict(
                            remaining=76 - int(t / 30), minutes=10080, resets_at=start + 6 * 86400
                        ),
                    }
                }
            )
        home.scheduler(None, True, 1)

    def issue(n, title, priority, requires=None):
        return act(
            "card.create",
            title=title,
            priority=priority,
            links=dict(task=f"{url}/issues/{n}"),
            dependencies=[requires] if requires else [],
        )

    def develop(n, title, minutes, review=None):
        issue(n, title, 6)
        home.engine.dispatch()
        advance(minutes)
        task, pull = f"{url}/issues/{n}", f"{url}/pull/{n + 20}"
        forge.open(task)
        forge.publish(home.pending[0], pull, task)
        home.finish(links=dict(task=task, delivery=pull))
        if review:
            home.engine.dispatch()
            advance(review)
            forge.report(home.pending[0], pull)
            home.finish("accept")
        advance(3)

    for name in ("GitHubManager", "ProjectManager", "Technician", "RepairService"):
        act("profile", role=name)
    home.service.projects.pause(project, False)
    advance(18)
    home.engine.now(project, "plan")
    advance(27)
    home.finish()
    advance(14)
    develop(41, "Remember the selected project", 38, 17)
    key_card = issue(42, "Support overlapping key rotation", 5)
    home.engine.dispatch()
    advance(30)
    home.finish(
        "blocked",
        reason="Which keys should be accepted during rotation?",
        links=dict(task=url + "/issues/42", question=url + "/issues/42#issuecomment-81"),
    )
    advance(13)
    develop(43, "Link failed checks to the build log", 32, 26)
    advance(7)
    develop(44, "Add a compact view for recent runs", 46)
    home.engine.dispatch()
    advance(9)
    issue(45, "Sort project activity by date", 7)
    home.engine.dispatch()
    advance(12)
    issue(46, "Document the key rotation procedure", 9, key_card)
    advance(3)
    issue(47, "Export a weekly usage summary", 4)
    advance(2)
    issue(48, "Make the help panel keyboard accessible", 5)
    advance(1)
    assert len(home.pending) == 2


def repair_gallery(w, capture):
    """Render a moving Git source and a private notebook using only fictional data."""
    home = w.home
    revision, latest = "27e9b1793e" * 4, "58bded59d1" * 4
    report = {
        "name": "galere",
        "class": "git",
        "current": revision,
        "latest": latest,
        "update_available": True,
    }
    rows = [
        ("applied", "Refresh idle profiles", "Retested and installed on " + revision[:12] + "."),
        (
            "reassessing",
            "Retry a delayed GitHub response",
            "Repair Service will retest the original failure.",
        ),
        (
            "closed",
            "Restore the selected project",
            "The installed release contains the recorded source changes.",
        ),
        (
            "postponed",
            "Handle an interrupted checkout",
            "The test now passes. Wait for another failed checkout.",
        ),
    ]
    with home.store.transaction() as tx:
        tx.set_option("release", dict(version=VERSION, build="650afa1e675be817", revision=revision))
        for i, (status, title, reason) in enumerate(rows):
            key = home.store.ident()
            at = home.now - 3600 * (i + 1)
            if not i:
                tx.set_option(
                    "local-patch",
                    dict(
                        base=revision, revision="53def9c810" * 4, build=activation.LOADED_BUILD, repairs=[key]
                    ),
                )
            details = dict(assessment=reason)
            history = [dict(at=at, version=VERSION, status=status, assessment=reason)]
            tx.execute(
                "INSERT INTO repairs VALUES(?,?,?,?,?,?,?,?)",
                key,
                "",
                at,
                title,
                status,
                VERSION,
                encode(details),
                encode(history),
            )
    w.click("Refresh")
    w.nav("Updates")
    with patch.object(
        host, "hermes", return_value=SimpleNamespace(returncode=0, stdout=json.dumps([report]))
    ):
        w.click("Check for updates")
        w.button("Update Galère").wait_for()
    w.has("1 active")
    w.has("1 awaiting review")
    capture("updates", 670)
    w.click("Open repair notebook")
    w.contains("Refresh idle profiles")
    capture("repairs", 760)
    w.tab("Updates")
    with (
        patch.object(host, "hermes", return_value=SimpleNamespace(returncode=0, stdout=json.dumps([report]))),
        patch.object(activation, "_commit", side_effect=SystemExit),
    ):
        try:
            with diagnostics.operation(home.store, "update_plugin", {}):
                updates.install(home.store, dict(current=revision, latest=latest))
        except Error as exc:
            assert str(exc) == updates.DIRTY
    w.click("View installations")
    w.has(updates.DIRTY)
    capture("update-diagnostics", 700)
    w.click("Close log")


def staff_gallery(w, capture):
    """Compare the live profile with the main one, refresh and save both types of Staff."""
    home = w.home
    project = home.overview()["project"]["id"]
    with home.store.transaction() as tx:
        tx.set_option("profile-suffix-" + project, "portside")
        for role, scope in (("GitHubManager", project), ("ProjectManager", project), ("Technician", "")):
            name = host.profile_name(role, "portside" if scope else "")
            tx.execute("UPDATE profiles SET name=? WHERE role=? AND project=?", name, role, scope)
            plugins = home.path / "profiles" / name / "plugins"
            plugins.mkdir(parents=True)
            (plugins / "galere").symlink_to(host.PACKAGE, target_is_directory=True)
    main = dict(
        model=dict(provider="openrouter", default="openai/gpt-5.4"),
        agent=dict(reasoning_effort={"enabled": True, "effort": "medium"}),
    )
    manager = dict(
        model=dict(provider="anthropic", default="claude-sonnet-4-6"),
        agent=dict(reasoning_effort="high", reasoning_overrides={"claude-sonnet-4-6": "low"}),
    )
    catalog = {
        "openai-codex": ["gpt-6.3-astra", "gpt-5.4"],
        "anthropic": ["claude-sonnet-4-6"],
        "openrouter": ["openai/gpt-5.4", "openai/gpt-5.4-mini"],
    }
    with (
        patch.object(
            staff_models, "_config", lambda path: manager if path.name == "galere-gm-portside" else main
        ),
        patch.object(staff_models, "_catalog", return_value=catalog),
        patch.object(staff_models, "_resolve", resolve_reasoning),
        patch.object(
            staff_models, "_persistent", lambda cfg, p, m: (p, m) == ("openai-codex", "gpt-6.3-astra")
        ),
    ):
        w.click("Refresh")
        w.nav("Team")
        w.has("Galère turns · anthropic · claude-sonnet-4-6 · high")
        w.has("Hermes chat · anthropic · claude-sonnet-4-6 · low")
        w.click("Edit GitHub Manager")
        w.has("hermes -p galere-gm-portside model")
        w.has("Main profile · openrouter · openai/gpt-5.4 · medium")
        assert w.dialog("GitHub Manager").get_by_label("Model", exact=True).count() == 1
        assert not w.field("Allow shell commands").count()
        capture("staff-models", 1100)
        manager["model"]["default"] = "claude-haiku-4-5"
        w.click("Refresh profiles")
        w.has("Hermes chat · anthropic · claude-haiku-4-5 · high")
        manager["agent"]["reasoning_effort"] = False
        w.click("Refresh profiles")
        w.has("Hermes chat · anthropic · claude-haiku-4-5 · none")
        w.field("Hermes provider").select_option("openai-codex")
        w.field("Model").select_option("gpt-6.3-astra")
        w.field("Reasoning").select_option("persistent")
        capture("staff-persistent", 1100)
        w.field("Model").select_option("gpt-5.4")
        w.has("Choose a supported reasoning level.")
        assert w.button("Apply to draft").is_disabled()
        w.field("Reasoning").select_option("high")
        assert not w.field("Reasoning").locator('option[value="persistent"]').count()
        w.click("Copy main provider and model")
        assert w.field("Model").input_value() == "openai/gpt-5.4"
        w.field("Hermes provider").select_option("anthropic")
        assert not w.field("Model").input_value()
        w.field("Model").select_option("claude-sonnet-4-6")
        w.field("Reasoning").select_option("medium")
        w.click("Apply to draft")
        assert not home.overview()["project"]["config"]["staff"]["GitHubManager"]["model"]
        w.click("Save changes")
        w.button("Save changes").wait_for(state="hidden")
        saved = home.overview()["project"]["config"]["staff"]["GitHubManager"]
        assert (saved["provider"], saved["model"], saved["effort"]) == (
            "anthropic",
            "claude-sonnet-4-6",
            "medium",
        )
        w.nav("Services")
        w.click("Edit Technician")
        w.has("hermes -p galere-technician model")
        w.field("Enter IDs manually").check()
        w.field("Hermes provider").fill("custom:lab")
        w.field("Model").fill("local/model:v2")
        w.field("Reasoning").select_option("max")
        w.page.set_viewport_size(dict(width=360, height=700))
        w.audit("staff-manual")
        w.click("Save changes")
        w.has("Galère turns · custom:lab · local/model:v2 · max")
        assert home.overview()["settings"]["staff"]["Technician"]["model"] == "local/model:v2"
        w.page.set_viewport_size(dict(width=1280, height=900))


def gallery(w, folder):
    def capture(name, height=900, *, width=1280, keep_focus=False):
        w.page.mouse.move(1, 1)
        w.page.set_viewport_size(dict(width=width, height=height))
        if width == 1280 and name not in ("setup", "workflow-yaml", "staff-models", "staff-persistent"):
            frame = w.root.locator(".gl-frame")
            full = frame.evaluate("(e)=>e.scrollHeight")
            w.page.set_viewport_size(dict(width=1280, height=max(full, height)))
        w.root.locator(".gl-frame").evaluate("(e)=>e.scrollTo({top:0,behavior:'instant'})")
        if not keep_focus:
            w.page.evaluate("document.activeElement?.blur()")
        w.audit(name)
        w.root.screenshot(path=folder / (name + ".png"))

    w.has("No key")
    capture("prerequisites", 790)
    w.click("Set up GitHub App")
    w.field("App owner").select_option("org")
    w.field("Organization name").fill("portside")
    capture("setup", 1100)
    w.close()
    w.click("Discard changes")
    example(w.home)
    w.click("Refresh")
    w.has("Active")
    w.nav("System")
    w.field("Global Worker slots").fill("3")
    w.field("CPU temperature limit (°C)").fill("85")
    w.field("Codex quota allowance (%)").fill("100")
    w.click("Save installation settings")
    w.has("Changes saved")
    w.page.set_viewport_size(dict(width=1280, height=1100))
    w.page.mouse.move(1, 1)
    w.audit("machine-limits")
    w.root.locator(".gl-panel").filter(has_text="Global Worker slots").screenshot(
        path=folder / "machine-limits.png"
    )
    w.nav("Overview")
    w.has("Global · 2 / 3")
    decisions = w.root.locator(".gl-line").filter(has=w.page.get_by_role("button", name="View card"))
    expect(decisions.filter(has_text="Remember the selected project")).to_contain_text("PORT-41")
    w.root.locator(".gl-metrics button").filter(has_text="Worker slots").click()
    expect(w.field("Running tasks only")).to_be_checked()
    expect(w.root.locator(".gl-task-row")).to_have_count(2)
    expect(w.root.locator(".gl-task-row .gl-lane-name small")).to_have_text(
        ["312 tokens · partial", "Tokens pending"]
    )
    capture("running-cards", 560, width=1000)
    w.nav("Project")
    capture("project-navigation", 388, width=668)
    analysis = w.field("Analyze recurring merge conflicts")
    expect(analysis).not_to_be_checked()
    analysis.check()
    w.field("Project priority").fill("9")
    w.click("Save changes")
    w.has("Saved to project Git")
    assert w.home.overview()["project"]["config"]["priority"] == 9
    assert w.home.overview()["project"]["config"]["mergeability_analysis"] is True
    capture("project-priority")
    w.click("Add GitHub repository")
    w.field("GitHub repository 2").fill("portside/docs")
    w.field("Destination branch 2").fill("release/2")
    w.page.evaluate("document.activeElement?.blur()")
    w.audit("project-resources")
    w.root.locator(".gl-panel").filter(has_text="Project resources").screenshot(
        path=folder / "project-resources.png"
    )
    w.tab("project.yaml")
    area = w.root.get_by_role("textbox", name="project.yaml", exact=True)
    typed = documents.parse({"project": area.input_value(), "workflow": documents.installed("workflow")})
    assert [(r["type"], r["name"], r["branch"]) for r in typed["resources"]] == [
        ("github_repository", "portside/example", "main"),
        ("github_repository", "portside/docs", "release/2"),
    ]
    w.tab("General")
    w.click("Remove repository 2")
    assert w.field("Destination branch").input_value() == "main"
    w.click("Discard")
    w.click("Discard changes")
    w.nav("Forum")
    w.click("Worker question · Support overlapping key rotation")
    w.field("Your reply").fill(
        "I posted the overlap period and the retirement date on the issue. Please check the latest reply."
    )
    capture("forum")
    w.click("Discard reply")
    w.click("Discard changes")
    w.nav("Cards")
    w.page.emulate_media(color_scheme="dark")
    expect(w.button("Open card Support overlapping key rotation")).to_be_visible()
    capture("cards")
    w.click("Columns")
    capture("card-columns")
    w.close()
    w.page.emulate_media(color_scheme="light")
    viewport = w.page.viewport_size
    w.click("Open card Support overlapping key rotation")
    w.dialog("Card PORT-42").wait_for()
    w.click("Edit")
    w.page.mouse.move(1, 1)
    w.page.evaluate("document.activeElement?.blur()")
    w.audit("card-name")
    w.dialog("Edit card").screenshot(path=folder / "card-name.png")
    w.click("Cancel")
    w.page.set_viewport_size(dict(width=1280, height=440))
    w.click("Restart card")
    w.field("Starting step").select_option("review")
    w.page.mouse.move(1, 1)
    w.page.evaluate("document.activeElement?.blur()")
    w.audit("restart-card")
    w.dialog("Restart card").screenshot(path=folder / "restart-card.png")
    w.click("Cancel")
    w.close()
    w.page.set_viewport_size(viewport)
    w.nav("Stats")
    w.has("Machine health · shared")
    w.root.get_by_role("slider", name="CPU temperature readings").wait_for()
    w.click("Tasks · Portside")
    w.click("Shared statistics")
    capture("stats-navigation", 840, width=668)
    w.click("Shared statistics")
    w.click("Tasks · Portside")
    capture("stats")
    w.tab("Usage")
    w.root.get_by_role("figure", name="Tokens").wait_for()
    capture("agent-usage", 882, width=1000)
    w.tab("Events")
    w.click("Filter")
    w.field("Find a timeline event").fill("zzzz-missing")
    w.contains("Clear the filter or try a different term.")
    w.click("Clear")
    capture("event-filter")
    w.click("Done")
    project_id = w.home.overview()["project"]["id"]
    with diagnostics.operation(w.home.store, "run", {"project": project_id, "job": "plan"}) as operation:
        assert not w.home.engine.now(project_id, "plan")
        operation.outcome(None)
    with patch.object(staff_models, "uses_codex", return_value=True):
        assert not w.home.engine.now(project_id, "intake")
        # Advance to the next regular scan with allowance available and
        # eligible cards waiting behind the two running Workers.
        w.home.now += 600 - w.home.now % 600
        window = dict(remaining=95, minutes=300, resets_at=w.home.now + 9000)
        w.home.engine.sample(quotas={"codex": {"primary": window}})
        with w.home.store.transaction() as tx:
            tx.execute("UPDATE schedules SET due=? WHERE project=? AND job='intake'", tx.at, project_id)
        w.home.engine.start_work()
    w.nav("Runs")
    w.contains("All Worker slots")
    w.contains("Codex usage reached the current allowance")
    w.contains("Codex Workers had priority")
    capture("runs")
    history = w.root.locator(".gl-history-table tbody tr")
    history.filter(has_text="Support overlapping key rotation").get_by_role("button", name="View run").click()
    w.has("Current pipeline")
    w.contains("Result for Developer")
    capture("run-pipeline", 1120)
    w.close()
    w.nav("workflow.yaml")
    w.has("Current template")
    capture("workflow-yaml", 970)
    staff_gallery(w, capture)
    repair_gallery(w, capture)
    w.home.secret = '{"1":"fixture","24":"fixture","36":"fixture"}'
    w.home.service.operator("assign_app", dict(role="RepairService", app_id=24, expected=None))
    w.click("Refresh")
    w.tab("GitHub")
    w.has("Used by Repair Service")
    capture("github-settings")
    w.home.secret = ""
    w.home.service.operator("assign_app", dict(role="RepairService", app_id=None, expected=24))
    pipeline_guide(w, folder)

    # Show a branch, a second level and the references left by a search.
    issues = {row["source"].split("/")[-1]: row["id"] for row in w.home.overview()["cards"]}
    for number, title, parents in (
        ("51", "Remove expired keys", []),
        ("52", "Update the audit log", ["42"]),
        ("53", "Review the examples", []),
        ("49", "Publish the rotation guide", ["46", "51", "53"]),
        ("50", "Test key rotation during a deployment", ["42"]),
    ):
        issues[number] = w.home.service.operator(
            "card.create",
            dict(
                project=project_id,
                title=title,
                links=dict(task=f"https://github.com/portside/example/issues/{number}"),
                dependencies=[issues[parent] for parent in parents],
            ),
        )
    with w.home.store.transaction() as tx:
        cards.finish(tx, tx.card(issues["51"]))
    w.click("Refresh")
    w.nav("Cards")
    w.click("Tree")
    w.click("Filter")
    w.field("Search cards").fill("rotation")
    w.click("Done")
    w.has("Filtered open PORT-52")
    w.has("Filtered open PORT-53, closed PORT-51")
    w.field("Search all cards").fill("PORT-51")
    expect(w.button("Open card #51 Remove expired keys")).to_be_visible()
    capture("card-search", 520)
    w.button("Filter").press("Enter")
    w.button("Clear toolbar search").press("Enter")
    expect(w.field("Search cards")).to_be_focused()
    capture("card-filter", 980, keep_focus=True)
    w.page.keyboard.press("Escape")
    expect(w.button("Filter")).to_be_focused()

    w.home.now += 1
    handbook = w.home.create(
        name="Handbook",
        resources=[
            {"type": "github_repository", "name": "portside/docs"},
            {"type": "github_repository", "name": "portside/examples", "branch": "release/2"},
        ],
    )
    w.home.service.operator(
        "card.create",
        dict(
            project=handbook,
            title="Publish the migration checklist",
            priority=10,
            links={"task": "https://github.com/portside/docs/issues/73"},
        ),
    )
    w.home.now += 1
    tools = w.home.create(
        name="Build tools", resources=[{"type": "github_repository", "name": "portside/tools"}]
    )
    w.home.service.projects.pause(tools, False)
    w.click("Refresh")
    w.project_list()
    w.has("Build tools")
    expect(decisions.filter(has_text="Link failed checks")).to_contain_text("PORT-43")
    capture("projects", 640)
    w.click("Portside")
    expect(decisions.filter(has_text="Remember the selected project")).to_contain_text("PORT-41")
    capture("overview")
    w.nav("Cards")
    w.click("List")
    w.click("Filter")
    w.click("Restore defaults")
    w.click("Done")
    w.field("Project").select_option("")
    w.has("Publish the migration checklist")
    capture("all-cards")
    w.project_list()
    w.click("Awaiting approval 2 · Portside")
    expect(w.root.locator(".gl-card-table tbody .gl-name")).to_have_count(2)
    capture("project-approvals", 500, width=1180)

    w.field("Search all cards").fill("HAND-73")
    w.click("Open card Publish the migration checklist")
    w.click("New topic")
    w.click("Cancel")
    w.button("Copy card name HAND-73").wait_for()
    w.click("New topic")
    expect(w.root.locator(".gl-project-selector option:checked")).to_have_text("Portside")
    expect(w.root.locator("main").get_by_label("Project", exact=True)).to_have_value(handbook)
    expect(w.field("Link a card (optional)").locator("option:checked")).to_contain_text("HAND-73")
    capture("forum-card-owner", 580)
    w.click("Cancel")
    w.nav("Cards")
    expect(w.field("Project")).to_have_value(project_id)

    # The second member also depends on the first. Keep both in plan order.
    forge = w.home.service.github
    source = "https://github.com/portside/example/issues/54"
    forge.open(source, label="ready")
    forge.label(source, "umbrella")
    forge.issues[source]["title"] = "Roll out key rotation"
    goal = Manager(w.home.store, project_id, forge).intake({"issue": source})
    with w.home.store.transaction() as tx:
        plan = dict(
            priority=900,
            url=source + "#issuecomment-1",
            children=[tx.card(issues[n])["source"] for n in ("42", "50", "52")],
        )
        cards.record_plan(tx, tx.card(goal), plan, {})
    w.click("Refresh")
    w.click("Tree")
    w.click("Filter")
    w.click("Restore defaults")
    w.field("Search cards").fill("rotation")
    w.click("Done")
    w.has("Plan items · Filtered open PORT-52")
    w.has("Also needed by PORT-50")
    w.click("Columns")
    w.field("Run").uncheck()
    w.field("Last outcome").uncheck()
    w.click("Done")
    capture("card-tree")
    assert not w.failures


def correction_guide(w, folder):
    w.field("Template").select_option("reply_status")
    w.page.evaluate("document.activeElement?.blur()")
    w.audit("correction-prompt")
    w.root.locator(".gl-panel").filter(has_text="Conditional prompts").screenshot(
        path=folder / "correction-prompt.png"
    )
    w.field("Template").select_option("quiet_host")


def pipeline_guide(w, folder):
    """Follow the public guide, including its exact sample reply."""
    from .pipeline_browser import library

    def capture(name, height=None):
        frame = w.root.locator(".gl-frame")
        if not height:
            w.page.set_viewport_size(dict(width=1280, height=900))
            height = frame.evaluate("(e) => e.scrollHeight")
        w.page.set_viewport_size(dict(width=1280, height=height))
        w.page.mouse.move(1, 1)
        frame.evaluate("(e) => e.scrollTo({top:0, behavior:'instant'})")
        w.page.evaluate("document.activeElement?.blur()")
        w.audit(name)
        w.root.screenshot(path=folder / (name + ".png"))

    w.nav("Pipelines")
    w.has("Delivery decision")
    capture("pipeline")
    w.nav("Instructions")
    w.root.get_by_text("Instruction sources", exact=True).wait_for()

    def instruction_example(position, mode, phrase, name, height=920, correction=None):
        w.field("Worker position").select_option(position)
        w.field("Turn example").select_option(mode)
        if correction:
            w.field("Reply correction").select_option(correction)
        preview = w.root.get_by_label("User instructions", exact=True)
        expect(preview).to_contain_text(phrase)
        sources = w.root.get_by_text("Instruction sources", exact=True)
        if not sources.evaluate("(summary) => summary.parentElement.open"):
            sources.click()
        w.page.set_viewport_size(dict(width=1280, height=height))
        w.page.mouse.move(1, 1)
        w.page.evaluate("document.activeElement?.blur()")
        preview.evaluate(
            """(element, {phrase, before}) => {
            const offset = element.textContent.indexOf(phrase)
            const range = document.createRange()
            range.setStart(element.firstChild, offset)
            range.setEnd(element.firstChild, offset + phrase.length)
            element.scrollTop = range.getBoundingClientRect().top - element.getBoundingClientRect().top - before
        }""",
            {"phrase": phrase, "before": 220 if correction else 120},
        )
        w.audit(name)
        w.root.get_by_role("region", name="Prompt preview").screenshot(path=folder / (name + ".png"))

    instruction_example("develop / review", "conflict", "keep_approval", "instruction-preview")
    instruction_example(
        "report / propose",
        "approval_changed",
        "The previous agreement could not be verified.",
        "report-instruction-preview",
        height=1150,
    )
    instruction_example(
        "develop / develop",
        "retry",
        "/links/task · A report discussion needs an external task.",
        "retry-instruction-preview",
        height=1150,
        correction="external",
    )
    w.nav("Pipelines")
    w.click("Open operation for develop")
    w.contains("develop / develop")
    capture("step")
    w.nav("Team")
    w.page.mouse.move(1, 1)
    w.audit("team")
    conditional = w.root.locator(".gl-panel").filter(has_text="Conditional prompts")
    for key, name in (
        ("staff_mention", "staff-mention"),
        ("quiet_host", "conditional-prompts"),
        ("conflict_review", "conflict-review"),
        ("ollama_after_tool", "ollama-prompts"),
    ):
        w.field("Template").select_option(key)
        w.page.evaluate("document.activeElement?.blur()")
        conditional.screenshot(path=folder / (name + ".png"))
    correction_guide(w, folder)
    w.root.locator(".gl-panel").filter(has_text="Each Worker has separate checkouts").screenshot(
        path=folder / "team.png"
    )
    w.click("Add Worker")
    w.field("Name").fill("Librarian")
    w.home.tools["ollama"] = True
    w.home.service.operator("check_tools", {"harness": "ollama"})
    w.field("Harness").select_option("ollama")
    w.contains("Saved list · 2 models available. Default · qwen2.5-coder:7b")
    w.field("Model").select_option("qwen2.5-coder:7b")
    w.field("Role prompt").fill(
        "Summarize the five most recent commits in three bullets. Include commit hashes for reference."
    )
    w.page.set_viewport_size(dict(width=1280, height=1030))
    w.page.evaluate("document.activeElement?.blur()")
    assert not w.field("Reasoning").count()
    assert not w.field("Allow shell commands").is_checked()
    w.audit("ollama-worker")
    w.root.get_by_role("dialog", name="Add Worker").screenshot(path=folder / "ollama-worker.png")
    w.field("Allow shell commands").check()
    w.field("Harness").select_option("codex")
    assert not w.field("Allow shell commands").count()
    assert w.field("Reasoning").input_value() == "high"
    w.field("Harness").select_option("ollama")
    assert not w.field("Allow shell commands").is_checked()
    assert w.field("Model").input_value() == "qwen2.5-coder:7b"
    w.field("Harness").select_option("codex")
    w.field("Name").fill("Tester")
    w.field("Role prompt").fill("Run benchmarks and publish evidence.")
    w.click("Apply to draft")
    w.button("Edit Tester").wait_for()
    w.nav("Pipelines")
    library(w)
    w.click("New operation")
    w.field("Operation name").fill("measure")
    w.field("Worker").select_option("Tester")
    w.field("Operation prompt").fill("Measure the proposed revision. {{choices}}")
    w.field("Prompt for ready").fill("Publish results tied to the exact revision.")
    w.click("Operation develop Developer")
    w.click("Add choice")
    w.field("Choice name").fill("needs_benchmark")
    w.field("Prompt for needs_benchmark").fill(
        "The change touches a hot path. Publish the proposed delivery and explain why it needs a benchmark before review."
    )
    w.field("GitHub publication").select_option("delivery")
    w.field("Required fields").fill("reason")
    w.click("Route needs_benchmark in develop / develop")
    w.field("Destination for needs_benchmark on develop").select_option(label="review")
    w.click("Insert step after develop · needs_benchmark")
    w.field("Choose operation").select_option(label="measure · Tester")
    w.field("Continue to review on").select_option(label="ready")
    w.click("Insert step")
    w.click("Test reply for develop")
    w.field("Sample choice").select_option("needs_benchmark")
    guide = (Path(__file__).resolve().parents[1] / "docs" / "PIPELINES.md").read_text()
    sample = json.loads(re.search(r"```json\n(.*?)\n```", guide.split("## Test a reply\n")[1], re.S)[1])
    reply = w.field("Sample JSON reply")
    reply.fill(json.dumps(sample, indent=2))
    w.click("Check reply")
    w.contains("→ measure")
    capture("test-reply", 1247)
    del sample["reason"]
    reply.fill(json.dumps(sample))
    w.click("Check reply")
    w.contains("/reason")
    reply.fill(json.dumps({**sample, "status": "ready"}))
    w.click("Check reply")
    w.contains("→ review")
    w.click("Save changes")
    w.button("Save changes").wait_for(state="hidden")
    assert (
        w.home.overview()["project"]["config"]["pipelines"]["develop"]["states"]["develop"]["step"]
        == "develop"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_browser_options(parser, required=True)
    parser.add_argument("--output", type=Path, required=True, help="Save the PNG files here")
    args = parser.parse_args()
    target = browser_target(parser, args)
    args.output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        gallery(browser(stack, pw, target, Path(tmp)), args.output)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        permission_warning(browser(stack, pw, target, Path(tmp)), args.output)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        merge_queues(browser(stack, pw, target, Path(tmp)), args.output)
    for proposal in (True, False):
        with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
            approval_reply(browser(stack, pw, target, Path(tmp)), args.output, proposal=proposal)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        umbrella_decision(browser(stack, pw, target, Path(tmp)), args.output)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        delivery_ci(browser(stack, pw, target, Path(tmp)), args.output)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        decision_focus(browser(stack, pw, target, Path(tmp)), args.output)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        issue_wait(browser(stack, pw, target, Path(tmp)), args.output)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        verification_retry(browser(stack, pw, target, Path(tmp)), args.output)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        rejected_turn(browser(stack, pw, target, Path(tmp)), args.output)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        token_lanes(browser(stack, pw, target, Path(tmp)), args.output)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        quota_polling(browser(stack, pw, target, Path(tmp)), args.output)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        review_evidence(browser(stack, pw, target, Path(tmp)), args.output)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        quiet_host(browser(stack, pw, target, Path(tmp)), args.output)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        stalled_cards(browser(stack, pw, target, Path(tmp)), args.output)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        overview_recovery(browser(stack, pw, target, Path(tmp)), args.output)
