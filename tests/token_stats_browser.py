"""Check Stats token reports, window boundaries and keyboard inspection with synthetic runs."""

import re

from playwright.sync_api import expect

from galere import runs
from galere.scheduler import complete
from galere.store import encode

from .fake import Forge, project
from .usability import run_browser_tasks


def forum_turns(w):
    home = w.home
    home.service.github = Forge(lambda *args, **kw: None)
    port = home.service.projects.create(project(name="Portside"), paused=False)
    home.scheduler(None, True, 1)
    counts = dict(RepairService=123, Technician=234, ProjectManager=345, GitHubManager=456)
    for role in counts:
        home.provision(None, role, "" if role in ("RepairService", "Technician") else port)
    topic = home.service.operator(
        "forum.create", dict(project=port, body="Check the release notes", mentions=list(counts))
    )
    home.engine.deliver_forum()
    assert {r["worker"] for r in home.pending} == counts.keys()
    home.now += 45
    home.service.operator("forum.close", dict(project=port, topic=topic))
    while home.pending:
        run = home.pending.pop()
        complete(
            home.store,
            run["request"],
            "Done",
            metrics=dict(tokens=counts[run["worker"]], token_status="complete"),
        )
        assert home.engine.collect(run["request"])
    home.now += 30
    w.click("Refresh")
    w.has("Portside")
    w.nav("Stats")
    w.has("≈ 1,158 tokens in view")
    return port, counts


def standalone(w, tokens, duration=2):
    home = w.home
    run = home.engine.reserve_local("Summarize the release notes")
    assert runs.claim(home.store, run["id"], 42, home.now)
    home.now += duration
    raw = encode(dict(request=run["request"], status="ready", reason="Done"))
    complete(home.store, run["request"], raw, metrics=dict(tokens=tokens, token_status="complete"))
    assert home.engine.collect(run["request"])
    w.click("Refresh")
    return run["id"]


def check_totals(w, port, counts):
    scope = w.field("Project")
    tokens = w.root.get_by_role("figure", name="Tokens")
    local = w.root.get_by_role("button", name=re.compile("^Inspect lane Standalone Ollama"))
    for span in ("21600", "900"):
        w.field("Interval").select_option(span)
        w.has("Estimated tokens per " + ("1m" if span == "21600" else "3s"))
        w.has("≈ 1,158 tokens in view")
        for role, value in counts.items():
            row = w.root.locator(".gl-axis-row").filter(has_text="Forum · " + role)
            expect(row.locator("small")).to_have_text(f"{value} tokens")
            block = row.locator(".gl-block")
            assert (block.bounding_box()["width"] < 36) == (span == "21600")
            assert block.locator(".gl-short-role").is_visible() == (span == "900")
        w.tab("Usage")
        expect(tokens.locator("figcaption")).to_have_text("Tokens · 1,158")
        scope.select_option(port)
        expect(tokens.locator("figcaption")).to_have_text("Tokens · 801")
        w.tab("Timeline")
        w.has("≈ 801 tokens in view")
        scope.select_option("")
        w.has("≈ 1,158 tokens in view")

    first = standalone(w, 42)
    w.has("≈ 1,200 tokens in view")
    expect(w.root.locator(".gl-slot-tracks .run")).to_have_count(0)
    local.press("Enter")
    expect(w.dialog("Local")).to_contain_text("Installation · Standalone Ollama")
    expect(w.dialog("Local")).to_contain_text(first)
    expect(w.dialog("Local")).to_contain_text("42")
    w.page.keyboard.press("Escape")
    expect(local).to_be_focused()
    w.tab("Usage")
    expect(tokens.locator("figcaption")).to_have_text("Tokens · 1,200")
    scope.select_option(port)
    expect(tokens.locator("figcaption")).to_have_text("Tokens · 801")
    w.tab("Timeline")
    w.has("≈ 801 tokens in view")
    expect(local).to_have_count(0)
    scope.select_option("")
    w.field("Interval").select_option("21600")
    second = standalone(w, 12345)
    w.page.set_viewport_size(dict(width=320, height=700))
    w.has("12,387 tokens")
    expect(local.locator(".run")).to_have_count(2)
    local.press("Space")
    group = w.dialog("Events · Standalone Ollama")
    for value, key in [("42", first), ("12,345", second)]:
        opener = group.get_by_role("button", name=re.compile(value + " tokens"))
        opener.press("Enter")
        expect(w.dialog("Local")).to_contain_text(key)
        expect(w.dialog("Local")).to_contain_text(value)
        w.page.keyboard.press("Escape")
        expect(opener).to_be_focused()
    w.audit("adjacent-turns")
    w.page.keyboard.press("Escape")
    expect(local).to_be_focused()


def check_overlap(w):
    home = w.home
    home.now += 3600
    standalone(w, 1200, duration=45)
    home.now += 1800 - 15
    w.field("Interval").select_option("900")
    w.click("Earlier")
    w.has("≈ 400 tokens in view")
    w.has("1,200 tokens")
    w.tab("Usage")
    tokens = w.root.get_by_role("figure", name="Tokens")
    expect(tokens.locator("figcaption")).to_have_text("Tokens · 1,200")
    home.now += 15
    w.click("Refresh")
    expect(tokens).to_have_count(0)
    w.contains("No agent runs here")
    w.click("Now")
    w.tab("Timeline")


def check_shares(w, port):
    home = w.home
    home.now += 86400
    harbor = home.service.projects.create(project(name="Harbor"), paused=False)
    for key in (port, harbor):
        home.service.operator(
            "card.create", dict(project=key, title="Release notes", links={"task": "work:notes"})
        )
        home.engine.dispatch()
        home.finish()
        home.engine.dispatch()
        home.finish("accept")

    def reports(key, developer, reviewer):
        with home.store.transaction() as tx:
            for worker, counts in [("Developer", developer), ("Reviewer", reviewer)]:
                tx.execute(
                    "UPDATE runs SET metrics=? WHERE project=? AND worker=?", encode(counts), key, worker
                )

    zero = dict(tokens=0, token_status="complete")
    missing = dict(token_status="missing")
    reports(port, dict(tokens=48, token_status="complete"), zero)
    reports(harbor, missing, dict(tokens=12, token_status="partial"))
    w.click("Refresh")
    w.has("≈ 60 tokens in view · incomplete")
    w.tab("Usage")
    scope = w.field("Project")
    tokens = w.root.get_by_role("figure", name="Tokens")
    warning = w.root.get_by_role("status").filter(has_text="Token totals and shares are incomplete")
    table = w.root.get_by_role("table", name="Agent usage by project")
    expect(tokens.locator("figcaption")).to_have_text("Tokens · 60 · incomplete")
    expect(tokens.locator("li b")).to_have_text(["80%", "20%"])
    expect(table.locator("tbody tr td:nth-child(4)")).to_have_text(["48", "0", "Missing", "12 · partial"])
    expect(warning).to_be_visible()
    w.audit("incomplete-shares")
    scope.select_option(port)
    expect(tokens.locator("figcaption")).to_have_text("Tokens · 48")
    expect(warning).to_have_count(0)
    scope.select_option(harbor)
    expect(tokens.locator("figcaption")).to_have_text("Tokens · 12 · incomplete")
    expect(tokens.locator("li b")).to_have_text("100%")
    w.tab("Timeline")
    w.has("12 tokens · partial")
    w.root.get_by_role("button", name=re.compile("^Inspect lane HARB-")).press("Enter")
    for role, value in [("Reviewer", "12 · partial"), ("Developer", "Missing")]:
        w.root.get_by_role("button", name=re.compile("Inspect .*" + role)).last.press("Enter")
        expect(w.dialog(role)).to_contain_text(value)
        w.button("View session").press("Enter")
        session = w.root.get_by_role("dialog", name=re.compile("^" + role + " · "))
        expect(session).to_contain_text(value)
        w.page.keyboard.press("Escape")
        w.page.keyboard.press("Escape")
    w.page.keyboard.press("Escape")
    w.tab("Usage")
    reports(harbor, missing, missing)
    w.click("Refresh")
    expect(tokens).to_have_count(0)
    expect(warning).to_be_visible()
    expect(table.locator("tbody tr td:nth-child(4)")).to_have_text(["Missing", "Missing"])
    w.audit("missing-shares")
    reports(harbor, dict(tokens=0), dict(input=8, token_status="partial"))
    w.click("Refresh")
    expect(table.locator("tbody tr td:nth-child(4)")).to_have_text(["0 · unknown", "Partial · no total"])
    expect(warning).to_be_visible()
    reports(harbor, zero, dict(tokens=12, token_status="complete"))
    w.click("Refresh")
    scope.select_option("")
    expect(tokens.locator("figcaption")).to_have_text("Tokens · 60")
    expect(warning).to_have_count(0)
    expect(table.locator("tbody tr td:nth-child(4)")).to_have_text(["48", "0", "0", "12"])


def scenarios(w):
    port, counts = forum_turns(w)
    check_totals(w, port, counts)
    check_overlap(w)
    check_shares(w, port)


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
