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

from playwright.sync_api import sync_playwright

from galere import VERSION, activation, diagnostics, host, updates
from galere.store import Error, encode

from .browser_engine import add_browser_options, browser_target
from .fake import Forge
from .usability import browser


def example(home, *, extra_repositories=(), label="ready"):
    """Use real scheduling decisions and fictional Worker replies for the gallery."""
    # Short card IDs are visible. Keep them stable when regenerating screenshots.
    ids = random.Random(42)
    home.store.ident = lambda: f"{ids.getrandbits(80):020x}"
    home.service.github = forge = Forge(lambda *args, **kw: None)
    repo = "portside/example"
    url = f"https://github.com/{repo}"
    home.now += 11 * 3600
    start = home.now
    project = home.create(
        name="Portside", repositories=[{"name": repo}, *extra_repositories], slots=2, label=label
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
            home.engine.sample(
                quotas={
                    "codex": {
                        "primary": {"remaining": 98 - int(t / 5), "minutes": 300},
                        "secondary": {"remaining": 76 - int(t / 30), "minutes": 10080},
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
    develop(41, "Remember the selected workspace", 38, 17)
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
        patch("galere.patches.adopt_legacy", return_value=False),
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


def gallery(w, folder):
    def capture(name, height=900):
        w.page.mouse.move(1, 1)
        w.page.set_viewport_size(dict(width=1280, height=height))
        if name not in ("setup", "workflow-yaml"):
            frame = w.root.locator(".gl-frame")
            full = frame.evaluate("(e)=>e.scrollHeight")
            w.page.set_viewport_size(dict(width=1280, height=max(full, height)))
        w.root.locator(".gl-frame").evaluate("(e)=>e.scrollTo({top:0,behavior:'instant'})")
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
    capture("overview")
    w.nav("Project")
    w.field("Project priority").fill("9")
    w.click("Save changes")
    w.has("Saved to project Git")
    assert w.home.overview()["project"]["config"]["priority"] == 9
    capture("project-priority")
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
    capture("cards")
    w.click("Filter")
    capture("card-filter")
    w.close()
    w.click("Columns")
    capture("card-columns")
    w.close()
    w.page.emulate_media(color_scheme="light")
    w.nav("Stats")
    w.has("Machine health · shared")
    w.root.get_by_role("slider", name="CPU temperature readings").wait_for()
    capture("stats")
    w.click("Events")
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
    w.nav("Runs")
    w.contains("All Worker slots")
    capture("runs")
    w.nav("workflow.yaml")
    w.has("Current template")
    capture("workflow-yaml", 970)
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
    for number, title, parent in (
        (49, "Publish the rotation guide", "46"),
        (50, "Test key rotation during a deployment", "42"),
        (51, "Remove expired keys", "42"),
        (52, "Update the audit log", "42"),
    ):
        w.home.service.operator(
            "card.create",
            dict(
                project=project_id,
                title=title,
                links=dict(task=f"https://github.com/portside/example/issues/{number}"),
                dependencies=[issues[parent]],
            ),
        )
    w.click("Refresh")
    w.nav("Cards")
    w.click("Tree")
    w.click("Filter")
    w.field("Search cards").fill("rotation")
    w.click("Done")
    w.contains("Filtered dependents")
    capture("card-tree")
    assert not w.failures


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
    w.click("Open operation for develop")
    w.contains("develop / develop")
    capture("step")
    w.nav("Team")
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
    w.audit("ollama-worker")
    w.root.get_by_role("dialog", name="Add Worker").screenshot(path=folder / "ollama-worker.png")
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
