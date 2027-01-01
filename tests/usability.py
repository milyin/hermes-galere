"""Offline task checks for the shipped Galère browser bundle. See docs/USABILITY.md."""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import re
import subprocess
from contextlib import ExitStack, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from uuid import NAMESPACE_OID, uuid5

import httpx
from fastapi import FastAPI
from playwright.sync_api import expect, sync_playwright

from galere import api, diagnostics, host, local, runs, workspace
from galere.github import Apps
from galere.logs import Log
from galere.scheduler import Scheduler, complete
from galere.service import Service
from galere.store import Error, Store

from .browser_engine import add_browser_options, browser_target, drag_text, launch
from .fake import Forge, begin_turn, project, reply_evidence, webapp_request
from .local_git import local_git
from .test_github import key

ROOT = Path(__file__).resolve().parents[1]
TOOLS = dict.fromkeys(["git", "gh", "codex"], True)


class BrowserHome:
    """Exercise the real API, SQLite and Git. No credentials, processes or outside traffic."""

    def __init__(self, path, stack, stale_dashboard=False):
        self.path = path
        self.stale_dashboard = stale_dashboard
        self.now = 1767571200
        self.store = Store(path / "plugin-data/galere", now=lambda: self.now)
        self.actions = []
        self.failure = ""
        self.staff = None
        self.secret = ""
        self.tools = TOOLS.copy()
        self.versions = {"codex": "0.180.0", "copilot": "1.0.129", "ollama": "0.40.25"}
        self.login = True
        self.copilot_login = True
        self.suspended = False
        self.offline = False
        self.errors = []
        self.label = True
        self.umbrella = True
        self.permissions = dict(
            issues="write", contents="write", pull_requests="write", checks="read", statuses="read"
        )
        self.github = stack.enter_context(httpx.Client(transport=httpx.MockTransport(self.respond)))
        self.service = Service(self.store, apps=Apps(lambda: self.secret, self.github))
        self.service.projects.remote = self.reject
        self.metrics = dict(available_mib=8192, disk_mib=65536, cpu_percent=14)
        self.engine = Scheduler(self.store, self, probe=lambda: dict(self.metrics))
        self.service.engine = lambda: self.engine
        self.pending = []
        self.service.update_profiles = lambda _p, _before, _after: None
        for module, name, fn in [
            (host, "installation", lambda: (self.store, self.staff)),
            (host, "prerequisites", lambda: self.tools),
            ("galere.prerequisites", "_harness_version", lambda store, name, backend: self.versions[name]),
            ("galere.prerequisites", "_git", lambda store: None),
            ("galere.prerequisites", "_gh", lambda store: None),
            ("galere.owner", "request", lambda store, action, data: self.service.operator(action, data)),
            (host, "hermes", self.reject),
            (host, "credential_store", lambda: self),
            (host, "secret", lambda: self.secret),
            (host, "scheduler", self.scheduler),
            (host, "provision", self.provision),
            (host, "unregister", self.reject),
            (api, "_wake", lambda app: None),
            ("galere.service", "Service", lambda store: self.service),
            ("galere.codex", "check_access", self.access),
            ("galere.copilot", "check_access", self.copilot_access),
            ("galere.ollama", "check_access", self.ollama_access),
        ]:
            target = (
                patch(module + "." + name, fn) if isinstance(module, str) else patch.object(module, name, fn)
            )
            stack.enter_context(target)
        app = FastAPI()
        app.include_router(api.router)
        self.api = app

    def access(self, store):
        if not self.login:
            raise Error("Run codex login as the system user that runs Hermes, then check again.")
        return dict(
            model="fixture-model",
            models={"fixture-model": ["medium", "high"], "fast-codex": ["low"]},
            access="dangerFullAccess",
            approval="never",
        )

    def ollama_access(self, store):
        return dict(
            model="qwen2.5-coder:7b",
            models={"qwen2.5-coder:7b": [], "example:3b": []},
            access="local",
            approval="never",
            backend="http",
        )

    def copilot_access(self, store):
        if not self.copilot_login:
            raise Error("Run copilot login as the system user that runs Hermes, then check again.")
        return dict(
            model="fixture-copilot",
            models={"fixture-copilot": ["low", "medium", "high", "max"], "simple-model": []},
            access="allow-all",
            approval="never",
        )

    def start(self, r):
        claimed = runs.claim(self.store, r["id"], 42, self.now)
        assert claimed
        if claimed["kind"] == "worker":
            if not begin_turn(self.store, claimed, self.service.github):
                return
            runs.identify(
                self.store, claimed, "fixture-model", thread=str(uuid5(NAMESPACE_OID, claimed["session"]))
            )
        Log(self.store, claimed).write("start", "Working on the test task")
        self.pending.append(claimed)

    def finish(self, status="ready", **fields):
        run = self.pending.pop(0)
        self.now += 14
        Log(self.store, run).write("reply", "Result for " + run["worker"])
        raw = json.dumps(dict(status=status, request=run["request"], **fields))
        error, metrics = reply_evidence(self.store, run, self.service.github, raw)
        assert not error, error
        assert metrics.get("checked", {}).get("outcome") != "invalid", metrics.get("checked")
        complete(
            self.store,
            run["request"],
            raw,
            metrics={"tokens": 312, "token_status": "complete", **metrics},
        )
        assert self.engine.collect(run["request"])
        self.engine.sample()
        return run

    def reject(self, *args, **kwargs):
        raise AssertionError("Unexpected external operation")

    def get(self, name):
        assert name == host.KEYS
        return self.secret

    def set(self, name, value, *, level):
        assert name == host.KEYS and level == "agent"
        self.secret = value

    def scheduler(self, _, enabled, minutes):
        with self.store.transaction() as tx:
            tx.set_option("cron", dict(enabled=enabled, minutes=minutes))
            if enabled:
                tx.set_option("pulse", self.now)

    def provision(self, _, role, project_id):
        name = "fixture-" + role.lower() + project_id[:5]
        with self.store.transaction() as tx:
            tx.execute("INSERT OR REPLACE INTO profiles VALUES(?,?,?,1)", name, role, project_id)
        return name

    def respond(self, request):
        path = request.url.path
        assert request.url.host == "api.github.com"
        if path == "/app":
            value = dict(id=1, slug="example")
        elif path == "/app/installations":
            assert request.method == "GET"
            value = [dict(id=2, app_id=1, suspended_at=self.suspended or None, permissions=self.permissions)]
        elif path in {"/repos/demo/project/installation", "/repos/demo/config/installation"}:
            value = dict(id=2, app_id=1)
        elif path == "/repos/milyin/hermes-galere/installation":
            value = dict(id=3, app_id=1)
        elif path == "/app/installations/3/access_tokens":
            assert json.loads(request.content) == {"repositories": ["hermes-galere"]}
            value = dict(
                token="fixture",
                repositories=[dict(full_name="milyin/hermes-galere")],
                permissions=self.permissions,
            )
        elif path == "/app/installations/2/access_tokens":
            assert json.loads(request.content) == {"repositories": ["project"]}
            value = dict(
                token="fixture", repositories=[dict(full_name="demo/project")], permissions=self.permissions
            )
        elif path == "/repos/demo/project/branches/main":
            value = dict(name="main")
        elif path == "/users/operator":
            value = dict(login="operator", type="User")
        elif path == "/repos/demo/project/labels/umbrella":
            if not self.umbrella:
                return httpx.Response(404)
            value = {"name": "umbrella"}
        elif path.startswith("/repos/demo/project/labels/") and self.label:
            value = {"name": path.split("/")[-1]}
        else:
            return httpx.Response(404)
        return httpx.Response(200, json=value)

    async def call(self, route, body):
        rpc = route.startswith("/rpc/")
        if rpc:
            route = route.removeprefix("/rpc")
        assert route in {"/action", "/view", "/github-key"}
        action = body.get("action", route)
        if self.stale_dashboard and not rpc:
            assert route == "/view" and action == "overview", "Call sent to stale dashboard"
        if rpc and not self.stale_dashboard:
            raise AssertionError("Unexpected fallback to gateway")
        if route == "/action":
            self.actions.append(action)
        if self.offline or (self.failure and action == self.failure):
            return dict(ok=False, error="Test connection lost. Try again.")
        if rpc:
            return await asyncio.to_thread(api.webapp_rpc, dict(route=route[1:], body=body))
        response = await webapp_request(self.api, route, json=body)
        assert response.status_code == 200
        result = response.json()
        if self.stale_dashboard:
            result["value"]["build"] = "aaaaaaaaaaaaaaaa"
        return result

    def create(self, **kw):
        cfg = project(**kw)
        cfg.pop("schedules")
        return self.service.projects.create(cfg)

    def overview(self):
        return self.service.read("overview", {})


class Walk:
    def __init__(self, context, fixture, script, shots=None, *, wait_for=".gl-body"):
        self.page = p = context.new_page()
        self.script = script
        self.shots = shots
        self.home = fixture
        self.errors = []
        self.failures = []
        p.set_default_timeout(4500)
        p.route("**/*", lambda route: route.abort())
        p.on("pageerror", lambda e: self.errors.append(str(e)))
        p.on(
            "console", lambda m: self.errors.append(m.text[:140]) if m.type in {"error", "warning"} else None
        )
        p.expose_function("galereCall", fixture.call)
        p.set_content("""<!doctype html><html lang="en"><title>Galère task test</title>
            <style>
                body {margin:0;user-select:none}
                button {user-select:none}
                input,textarea,[data-selectable-text=true],[data-selectable-text=true] * {user-select:text}
                #mount {height:100vh;color-scheme:light dark}
            </style>
            <div id="mount"></div></html>""")
        p.add_script_tag(path=str(ROOT / "ui/node_modules/axe-core/axe.min.js"))
        p.add_script_tag(content=script)
        self.root = p.locator(".gl-root")
        self.root.locator(wait_for).wait_for()

    def button(self, name):
        return self.root.get_by_role("button", name=name, exact=True).last

    def dialog(self, name):
        return self.root.get_by_role("dialog", name=name, exact=True)

    def close(self):
        self.click("Close")

    def contains(self, phrase):
        self.root.get_by_text(phrase, exact=False).filter(visible=True).last.wait_for()

    def click(self, name):
        self.button(name).click()

    def tab(self, name):
        self.root.get_by_role("tab", name=name, exact=True).click()

    def nav(self, name):
        parent = {
            "Team": "Workflow",
            "Operations": "Workflow",
            "Pipelines": "Workflow",
            "Schedules": "Workflow",
            "Instructions": "Workflow",
            "workflow.yaml": "Workflow",
            "General": "Project",
            "GitHub access": "Project",
            "Backup": "Project",
            "project.yaml": "Project",
            "Updates": "Settings",
            "System": "Settings",
            "Services": "Settings",
            "GitHub": "Settings",
            "Developer settings": "Settings",
            "Repairs": "Settings",
        }.get(name)
        if parent:
            self.nav(parent)
            self.tab(name)
            return
        if name in ("Overview", "Workflow", "Project"):
            tabs = self.root.get_by_role("tablist", name="Project pages")
            if not tabs.count():
                self.nav("Projects")
                if not self.root.locator(".gl-project-selector").input_value():
                    self.root.locator(".gl-projects .gl-name").first.click()
            tabs.get_by_role("tab", name="Settings" if name == "Project" else name, exact=True).click()
            return
        if name == "Runs":
            self.nav("Stats")
            self.tab("Runs and skips")
            return
        self.root.locator("nav").get_by_role("button", name=re.compile("^" + re.escape(name) + r"\b")).click()

    def project_list(self):
        self.nav("Projects")
        self.root.locator(".gl-project-selector").select_option("")
        self.root.get_by_role("table", name="Projects").wait_for()

    def field(self, name):
        return self.root.get_by_label(name, exact=True).filter(visible=True).last

    def has(self, message):
        self.root.get_by_text(message, exact=True).filter(visible=True).first.wait_for()

    def link(self, name):
        return urlparse(self.root.get_by_role("link", name=name, exact=True).last.get_attribute("href"))

    def upload(self, content, button="Import .pem"):
        with self.page.expect_file_chooser() as picker:
            self.click(button)
        picker.value.set_files(
            {"name": "example-secret-try-123.pem", "mimeType": "application/x-pem-file", "buffer": content}
        )

    def audit(self, name):
        self.page.wait_for_timeout(120)
        if self.shots:
            self.page.screenshot(path=self.shots / (name + ".png"))
        findings = self.page.evaluate("""async () => {
            const result = await axe.run(document, {runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']}})
            return result.violations.map(v=>[v.id,v.nodes.length,v.nodes.slice(0,2).map(n=>n.target.join(' '))])
        }""")
        overflow = self.page.evaluate("""() => [...document.querySelectorAll('.gl-frame,.gl-body,.gl-sheet,.gl-sheet-body,.gl-panel')]
            .filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>e.className)""")
        print(name, "axe", findings, "overflow", overflow, flush=True)
        if findings or overflow:
            self.failures.append(name)
        assert not self.errors, self.errors


def browser(stack, pw, target, path, shots=None, width=1280, *, stale_dashboard=False):
    script = subprocess.check_output(["node", str(ROOT / "ui/test-host.mjs")], text=True)
    b = launch(pw, target)
    stack.callback(b.close)
    context = b.new_context(
        viewport=dict(width=width, height=860), timezone_id="Europe/Paris", locale="en-US"
    )
    home = BrowserHome(path, stack, stale_dashboard)
    return Walk(context, home, script, shots)


def mixed_installation(w):
    """Reproduce a new tab with an earlier mounted API, then a stale tab with a draft."""
    mode = "gateway"
    call = w.home.call
    actions = []

    async def simulate(route, body):
        if route.startswith("/rpc/"):
            return dict(ok=False, error="Gateway has not reloaded the plugin yet")
        response = await call(route, body)
        if body.get("action") == "overview":
            value = response["value"]
            if mode == "incomplete":
                value["installed_build"] = None
            elif mode == "gateway":
                value["installed_build"] = "aaaaaaaaaaaaaaaa"
            elif mode == "browser":
                value["build"] = value["installed_build"] = "bbbbbbbbbbbbbbbb"
        elif route == "/action":
            actions.append(body["action"])
            if mode == "partial":
                del response["value"]["checks"]["git"]
        return response

    with patch.object(w.home, "call", simulate):
        tab = Walk(w.page.context, w.home, w.script, w.shots, wait_for=".gl-update")
    try:
        tab.contains("hermes gateway restart")
        expect(tab.root.get_by_role("table")).to_have_count(0)
        assert not actions, "Older APIs must never receive the new command"
        tab.audit("update-gateway")
        tab.page.set_viewport_size(dict(width=320, height=440))
        tab.contains("hermes gateway restart")
        tab.audit("update-gateway-phone")
        mode = "incomplete"
        tab.click("Check again")
        tab.has("hermes galere-check")
        tab.audit("update-incomplete-phone")
        mode = "browser"
        tab.click("Check again")
        tab.contains("Reload the tab to continue.")
        assert not actions
        tab.audit("update-browser-phone")
        mode = "partial"
        tab.click("Check again")
        tab.contains("Some check results are missing")
        expect(tab.button("Connect a project")).to_be_disabled()
        mode = "current"
        tab.click("Check again")
        tab.has("No key")
        assert actions == ["check_prerequisites", "check_prerequisites"]
        tab.page.set_viewport_size(dict(width=1280, height=860))
        tab.click("Set up GitHub App")
        tab.field("App owner").select_option("org")
        tab.field("Organization name").fill("keep-my-draft")
        mode = "browser"
        tab.page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        dialog = tab.root.get_by_role("dialog")
        expect(dialog.get_by_role("alert")).to_contain_text("Copy any unsaved edits")
        expect(tab.root.get_by_role("alert")).to_have_count(1)
        draft = tab.field("Organization name")
        expect(draft).to_be_enabled()
        expect(draft).not_to_be_editable()
        draft.select_text()
        assert draft.evaluate("el => el.value.slice(el.selectionStart, el.selectionEnd)") == "keep-my-draft"
        expect(tab.button("Continue to access")).to_have_attribute("aria-disabled", "true")
        tab.button("Continue to access").dispatch_event("click")
        expect(draft).to_have_value("keep-my-draft")
        tab.audit("update-with-draft")
        mode = "current"
        dialog.get_by_role("button", name="Check again").click()
        expect(dialog.get_by_role("alert")).to_have_count(0)
        expect(tab.field("Organization name")).to_have_value("keep-my-draft")
        expect(tab.button("Continue to access")).to_be_enabled()
        w.failures.extend(tab.failures)
    finally:
        tab.page.close()


def secondary_chat(w):
    """The selected chat has no Galère backend. Two connections offer Default."""
    requests = []

    async def simulate(route, body):
        action = body["action"]
        requests.append((route, action))
        if not route.startswith("/owner/"):
            raise RuntimeError("Plugin unavailable on this profile")
        return await asyncio.to_thread(api.webapp_rpc, dict(route=route.split("/")[-1], body=body))

    script = """
        window.chat = {connectionId: 'work', profile: 'visitor'}
        window.routes = [
          {connectionId: 'local', profile: 'default', targetProfile: 'default'},
          {connectionId: 'work', profile: 'default', targetProfile: 'visitor'},
          {connectionId: 'work', profile: 'owner', targetProfile: 'default'},
        ]
        window.profileCall = (target, method, {route, body}, timeout) => {
          if (target !== window.routes[2] || method !== 'plugin.galere.webapp' || timeout !== 120000)
            throw new Error('Wrong gateway request')
          return window.galereCall('/owner/' + route, body)
        }
    """
    with patch.object(w.home, "call", simulate):
        tab = Walk(w.page.context, w.home, script + w.script, w.shots)
    try:
        tab.has("No key")
        tab.contains("switch to the default Hermes profile")
        assert requests[:2] == [("/owner/view", "overview"), ("/owner/action", "check_prerequisites")]
        assert not tab.page.evaluate("window.lastChat")
        tab.page.evaluate("window.owner = window.routes.pop()")
        tab.click("Check again")
        tab.has("Open Galère in the default Hermes profile on this connection.")
        assert all(route.startswith("/owner/") for route, _ in requests)
        assert [action for _, action in requests if action != "overview"] == ["check_prerequisites"]

        tab.page.evaluate("window.routes.push(window.owner)")
        tab.nav("Repairs")
        tab.contains("Open the default Hermes profile to manage repairs.")
        expect(tab.field("Allow Repair Service to publish issues and pull requests")).to_be_disabled()
    finally:
        tab.page.close()


def text_selection(w):
    title = w.root.get_by_role("heading", name="Connect your first repository")
    assert not drag_text(title, "your first")
    w.nav("System")
    w.root.get_by_role("tab", name="System", exact=True).press("End")
    expect(w.root.get_by_role("tab", name="Developer settings")).to_be_focused()
    toggle = w.field("Allow text selection")
    expect(toggle).not_to_be_checked()
    toggle.check()
    w.audit("developer-settings")
    label = w.root.get_by_text("Allow text selection", exact=True)
    assert drag_text(label, "text selection") == "text selection"
    expect(toggle).to_be_checked()
    w.page.evaluate("window.reloadPlugin()")
    w.nav("Projects")
    assert drag_text(title, "your first") == "your first"
    button = w.button("Connect a project")
    assert drag_text(button, "a project") == "a project"
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    button.click()
    hint = w.root.get_by_text("Your personal GitHub login.", exact=False)
    assert drag_text(hint, "personal GitHub login") == "personal GitHub login"
    w.page.keyboard.press("ControlOrMeta+c")
    w.field("Repository").click()
    w.page.keyboard.press("ControlOrMeta+v")
    expect(w.field("Repository")).to_have_value("personal GitHub login")
    w.field("Repository").fill("demo/project")
    w.field("Operator account").fill("operator")
    w.click("Set up another App")
    w.click("Register a new App")
    link = w.root.get_by_role("link", name="Open prefilled GitHub form")
    # Firefox can report an empty Selection string inside a stacked dialog
    # while the selected range still copies correctly. Test the actual paste.
    drag_text(link, "prefilled GitHub")
    w.page.keyboard.press("ControlOrMeta+c")
    w.field("App ID").click()
    w.page.keyboard.press("ControlOrMeta+v")
    expect(w.field("App ID")).to_have_value("prefilled GitHub")
    w.field("App ID").fill("")
    assert len(w.page.context.pages) == 1
    w.click("Cancel")
    # A palette command can change the setting without leaving an unsaved form.
    for state, selection in [("off", ""), ("on", "personal GitHub login")]:
        w.page.evaluate("window.textSelectionCommand.run()")
        assert w.page.evaluate("window.textSelectionCommand.detail()") == state
        assert drag_text(hint, "personal GitHub login") == selection
        expect(w.field("Repository")).to_have_value("demo/project")
    w.click("Cancel")
    w.click("Discard changes")
    w.nav("Developer settings")
    toggle.uncheck()
    w.nav("Projects")
    assert not drag_text(title, "your first")
    assert set(w.home.actions) == {"check_prerequisites"}


def hold_reply(w, action):
    """Hold the next reply for this action independently of any earlier replies."""
    return w.page.evaluate_handle(
        """action => {
            const call = window.galereCall
            const held = {}
            const delay = new Promise(resolve => { held.release = resolve })
            window.galereCall = async (route, body) => {
                if (body.action !== action) return call(route, body)
                window.galereCall = call
                const result = await call(route, body)
                held.value = result.value
                await delay
                return result
            }
            return held
        }""",
        action,
    )


def prerequisites(w):
    docs = "https://milyin.github.io/hermes-galere/docs/"
    table = w.root.get_by_role("table", name="Prerequisites")
    expect(table.get_by_role("columnheader")).to_have_text(
        ["Item", "Requirement", "Availability", "Configuration"]
    )
    expect(table.get_by_role("rowheader")).to_have_text(
        ["Git", "GitHub CLI (gh)", "Codex CLI", "Copilot CLI", "Ollama", "GitHub App"]
    )
    expect(table.get_by_text("Required", exact=True)).to_have_count(2)
    expect(table.get_by_text("Codex, Copilot or Ollama", exact=True)).to_have_count(1)
    expect(table.get_by_text("Installed", exact=True)).to_have_count(3)
    ollama = table.get_by_role("row", name=re.compile("^Ollama "))
    expect(ollama).to_contain_text("curl missing")
    expect(ollama.get_by_role("link", name="Install curl")).to_be_visible()
    w.has("At least one")
    w.has("No key")
    assert all(
        term not in w.root.inner_text() for term in ("Staff", "Workers", "Gateway tools", "Codex approvals")
    )
    for label, target in [
        ("Docs", ""),
        ("Setup guide", "setup/"),
        ("GitHub App", "team/#github-app"),
        ("computer running Hermes", "team/#gateway"),
        ("full access", "setup/#how-codex-runs"),
    ]:
        assert w.link(label).geturl() == docs + target

    def blocked():
        expect(w.button("Connect a project")).to_be_disabled()
        expect(w.button("Restore backup")).to_be_disabled()
        expect(w.button("Connect a project")).to_have_accessible_description(
            "Finish the required setup to continue."
            if not w.home.failure
            else "Couldn’t finish the checks. Try again."
        )
        assert not w.home.overview()["projects"]

    blocked()
    w.audit("start")
    w.page.set_viewport_size(dict(width=320, height=670))
    w.audit("prerequisites-phone")
    w.page.set_viewport_size(dict(width=1280, height=860))
    w.nav("System")
    w.has("No key")
    blocked()
    w.home.failure = "check_prerequisites"
    w.click("Check again")
    w.has("Test connection lost. Try again.")
    blocked()
    w.audit("prerequisites-offline")
    w.home.failure = ""
    w.nav("Projects")
    w.click("Set up GitHub App")
    expect(w.field("App ID")).not_to_be_visible()
    w.contains("GitHub will give you an App ID")
    w.field("App owner").select_option("org")
    w.field("Organization name").fill("../private")
    expect(w.root.get_by_role("link", name="Open prefilled GitHub form")).to_have_count(0)
    w.click("Continue to access")
    expect(w.field("Organization name")).to_be_focused()
    w.field("Organization name").fill("demo")
    w.audit("register")
    guide = w.root.get_by_role("link", name="GitHub form field guide", exact=True)
    expect(guide).to_have_attribute("href", docs + "github-app/#register-the-bot")
    expect(guide).to_have_attribute("target", "_blank")
    expect(guide).to_have_attribute("rel", "noopener noreferrer")
    link = w.link("Open prefilled GitHub form")
    assert link.hostname == "github.com" and link.path == "/organizations/demo/settings/apps/new"
    fields = parse_qs(link.query)
    assert fields["public"] == fields["webhook_active"] == ["false"]
    assert {k for k, v in fields.items() if v == ["write"]} == {"contents", "issues", "pull_requests"}
    assert fields["checks"] == fields["statuses"] == ["read"]
    w.root.get_by_text("Restoring a configuration backup?", exact=True).click()
    backup_only = w.field("Request only Contents access for backups")
    backup_only.check()
    query = parse_qs(w.link("Open prefilled GitHub form").query)
    assert {k for k, v in query.items() if v == ["write"]} == {"contents"}
    backup_only.uncheck()
    w.field("App owner").select_option("self")
    assert w.link("Open prefilled GitHub form").path == "/settings/apps/new"
    w.click("Use existing App")
    w.audit("existing")
    w.field("App ID").fill("Iv1_wrong")
    w.click("Continue to access")
    expect(w.field("App ID")).to_be_focused()
    w.field("App ID").fill("1")
    w.click("Continue to access")
    w.audit("access")
    w.click("Check App")
    w.contains("Import the private key for App 1")
    w.upload(b"this is not a private key")
    w.contains("Choose one unencrypted RSA private key")
    w.audit("invalid-key")
    w.upload(base64.b64decode(key()[1]))
    w.has("Key imported for App 1")
    expect(w.root.locator(".gl-body [role=status]").first).to_contain_text("Key saved.")
    w.home.suspended = True
    w.click("Check App")
    w.dialog("Set up GitHub App").get_by_text("resume its suspended installation", exact=False).wait_for()
    w.audit("suspended-app")
    w.close()
    w.contains("resume its suspended installation")
    blocked()
    w.click("Set up GitHub App")
    w.field("App ID").fill("99")
    w.click("Continue to access")
    w.click("Check App")
    expect(w.dialog("Set up GitHub App").get_by_role("alert")).to_contain_text(
        "Import the private key for App 99"
    )
    w.close()
    w.click("Discard changes")
    w.home.suspended = False
    w.home.permissions["issues"] = "read"
    w.click("Check again")
    w.contains("Backup access only")
    expect(w.button("Connect a project")).to_be_disabled()
    expect(w.button("Restore backup")).to_be_enabled()
    w.audit("backup-only")
    w.home.permissions["issues"] = "write"
    w.home.login = False
    w.click("Check again")
    w.contains("codex login")
    blocked()
    w.audit("codex-sign-in")
    w.home.login = True
    w.click("Check again")
    w.contains("example[bot] can work")
    expect(w.button("Connect a project")).to_be_enabled()
    expect(w.button("Restore backup")).to_be_enabled()
    w.audit("prerequisites-ready")
    assert set(w.home.actions) == {"check_prerequisites"}
    # A slow successful result from the old page cannot unlock the form over a
    # later failed check. Hold the reply while switching to the System tab.
    previous = hold_reply(w, "check_prerequisites")
    w.click("Check again")
    w.page.wait_for_function("held => held.value?.ready", arg=previous)
    expect(w.button("Connect a project")).to_be_disabled()
    expect(w.button("Restore backup")).to_be_disabled()
    w.audit("checking-prerequisites")
    w.home.login = False
    w.nav("System")
    w.contains("codex login")
    previous.evaluate("held => held.release()")
    w.audit("prerequisites-after-navigation")
    blocked()
    w.home.login = True
    w.nav("Projects")
    expect(w.button("Connect a project")).to_be_enabled()


def connect(w):
    w.click("Connect a project")
    w.audit("repository")
    w.page.keyboard.press("Shift+Tab")
    expect(w.button("Verify access")).to_be_focused()
    w.page.keyboard.press("Tab")
    expect(w.button("Close")).to_be_focused()
    w.click("Verify access")
    expect(w.field("Repository")).to_be_focused()
    w.audit("errors")
    w.field("Repository").fill("demo/unavailable")
    w.field("Operator account").fill("@operator")
    w.click("Verify access")
    w.contains("could not find its installation")
    expect(w.dialog("Connect a project").get_by_text("Not checked", exact=True)).to_have_count(5)
    expect(w.button("Create project")).to_be_disabled()
    w.audit("unavailable-repository")
    w.click("Back")
    w.field("Repository").fill("https://github.com/demo/project.git")
    w.field("Target branch").fill("draft")
    expect(w.field("GitHub App")).to_have_value("1")
    w.click("Verify access")
    w.contains("Cannot see branch draft")
    expect(w.button("Create project")).to_be_disabled()
    w.audit("wrong-branch")
    w.click("Back")
    w.field("Target branch").fill("main")
    w.home.label = False
    w.click("Verify access")
    w.contains("Cannot find the intake label")
    dialog = w.dialog("Connect a project")
    expect(dialog.get_by_role("table")).to_contain_text("Intake label")
    expect(w.button("Create project")).to_be_disabled()
    assert w.link("Find or create the label").path == "/demo/project/labels"
    assert w.link("Intake rules").fragment == "intake-label"
    w.audit("missing-label")
    w.click("View diagnostic log")
    w.contains("label missing")
    w.audit("repository-log")
    w.click("Close log")
    expect(w.button("Create project")).to_be_disabled()
    w.home.label = True
    w.home.umbrella = False
    w.click("Check again")
    w.contains("Create the “umbrella” label")
    expect(w.button("Create project")).to_be_disabled()
    assert w.link("Create umbrella label").path == "/demo/project/labels"
    assert w.link("How planning works").fragment == "umbrella-issues"
    w.audit("missing-umbrella")
    w.home.umbrella = True
    w.click("Check again")
    w.has("Access verified")
    w.audit("review")
    # Revocation after a good check must preserve the draft and refuse the save.
    w.home.permissions["contents"] = "read"
    w.click("Create project")
    expect(dialog.get_by_role("alert")).to_contain_text("Grant example")
    expect(dialog.get_by_role("table")).to_contain_text("Grant example contents (write)")
    assert not w.home.overview()["projects"]
    expect(w.button("Create project")).to_be_disabled()
    w.home.permissions["contents"] = "write"
    w.home.label = False
    w.click("Check again")
    w.contains("Cannot find the intake label")
    expect(w.button("Create project")).to_be_disabled()
    w.home.label = True
    w.click("Check again")
    w.has("Access verified")
    w.click("Back")
    expect(w.field("Repository")).to_have_value("https://github.com/demo/project.git")
    w.click("Verify access")
    w.has("Access verified")
    w.home.failure = "create"
    probes = w.home.actions.count("check_prerequisites")
    w.click("Create project")
    w.has("Test connection lost. Try again.")
    assert w.home.actions.count("check_prerequisites") == probes
    w.home.failure = ""
    w.home.label = True
    w.click("Create project")
    w.has("Project created")
    w.contains("Codex can run commands without asking")
    assert w.link("full file and network access").geturl().endswith("setup/#how-codex-runs")
    w.audit("activate")
    w.click("Keep paused")
    assert w.home.overview()["project"]["paused"]
    assert not set(w.home.actions) & {"resume", "scheduler", "profile"}
    w.audit("paused")


def settings(w):
    w.nav("Project")
    w.audit("project")
    expect(w.field("Project priority")).to_have_value("1")
    w.field("Project priority").fill("9")
    w.field("Project name").fill("Edited project")
    w.nav("Overview")
    w.dialog("Discard changes").wait_for()
    w.audit("discard")
    w.page.keyboard.press("Escape")
    expect(w.field("Project name")).to_have_value("Edited project")
    w.tab("project.yaml")
    f = w.root.get_by_role("textbox", name="project.yaml", exact=True)
    raw = f.input_value()
    assert "priority: 9" in raw
    invalid = raw + "\nbad: ["
    f.fill(invalid)
    w.tab("General")
    w.contains("Invalid YAML")
    expect(f).to_have_value(invalid)
    w.audit("yaml-invalid")
    f.fill(raw.replace("Edited project", "Edited via YAML"))
    w.tab("General")
    expect(w.field("Project name")).to_have_value("Edited via YAML")
    w.tab("GitHub access")
    w.audit("github")
    w.click("Find installation")
    w.contains("Found example on demo/project")
    w.home.label = False
    w.click("Verify access")
    w.contains("Cannot find the intake label")
    expect(w.button("Save changes")).to_be_disabled()
    w.home.label = True
    w.click("Verify access")
    w.has("Access verified")
    w.click("Add App")
    w.click("Register a new App")
    assert w.link("Open prefilled GitHub form").path == "/organizations/demo/settings/apps/new"
    w.audit("add-app")
    w.click("Use existing App")
    w.field("App alias").fill("default")
    w.field("App ID").fill("2")
    w.click("Add to draft")
    w.contains("This alias is already in use.")
    w.field("App alias").fill("review")
    w.click("Add to draft")
    w.field("review · App slug").fill("example-review")
    w.field("review · Installation ID").fill("987")
    w.tab("General")
    w.root.get_by_text("Assign Apps by agent", exact=False).first.click()
    w.field("Reviewer identity").select_option("review")
    w.audit("identities")
    w.tab("Backup")
    w.field("Sync this project with GitHub").check()
    w.field("Configuration repository").fill("demo/config")
    w.field("Back up to").fill("main")
    w.click("Save changes")
    w.contains("base branches must differ")
    w.audit("backup")
    w.field("Back up to").fill("galere/active")
    w.field("Sync this project with GitHub").uncheck()
    w.tab("General")
    expect(w.field("Project name")).to_have_value("Edited via YAML")
    w.root.get_by_text("Assign Apps by agent", exact=False).first.click()
    expect(w.field("Reviewer identity")).to_have_value("review")
    w.field("Reviewer identity").select_option("")
    w.tab("GitHub access")
    w.click("Remove alias")
    w.click("Save changes")
    w.has("Saved to project Git")
    saved = w.home.overview()["project"]["config"]
    assert saved["name"] == "Edited via YAML" and saved["priority"] == 9
    w.tab("General")
    w.field("Project name").fill("Keep this draft")
    p = w.home.overview()["project"]
    w.home.service.projects.save(p["id"], {**p["config"], "name": "Portside"}, p["revision"])
    w.click("Refresh")
    w.contains("Project settings changed")
    expect(w.field("Project name")).to_have_value("Keep this draft")
    expect(w.button("Save changes")).to_be_disabled()
    w.audit("stale")
    w.click("Reload")
    w.click("Discard changes")
    expect(w.field("Project name")).to_have_value("Portside")
    w.nav("Updates")
    w.click("Open repair notebook")
    w.has("Repair notebook")
    w.tab("Updates")
    w.root.get_by_text("Verify a Galère update", exact=True).click()
    w.has(api.LOADED_BUILD)
    w.has("hermes galere-check")
    w.has("hermes galere-check --refresh-staff")
    w.has("hermes galere-check --refresh-http")
    assert w.link("How to verify an update").fragment == "verify-an-update"
    w.audit("updates")
    with diagnostics.operation(w.home.store, "refresh_staff", {"role": "RepairService"}):
        diagnostics.step("Request a plugin reload for this profile from Hermes")
    w.click("View profile reloads")
    w.has("Reloading Galère for Repair Service")
    w.contains("Request a plugin reload for this profile from Hermes")
    w.audit("profile-reload-log")
    w.click("Close log")
    with diagnostics.operation(w.home.store, "refresh_http", {}):
        diagnostics.step("Verify both builds on the same running gateway")
    w.click("View API reloads")
    w.has("Reloading the Galère HTTP API")
    w.contains("Verify both builds on the same running gateway")
    w.audit("http-reload-log")
    w.click("Close log")
    w.nav("System")
    w.has("Key saved")
    w.audit("installation")
    expect(w.field("Global Worker slots")).to_have_value("0")
    w.field("Global Worker slots").fill("-1")
    w.click("Save installation settings")
    expect(w.field("Global Worker slots")).to_be_focused()
    w.field("Global Worker slots").fill("3")
    w.field("CPU limit (%)").fill("101")
    w.click("Save installation settings")
    expect(w.field("CPU limit (%)")).to_be_focused()
    w.field("CPU limit (%)").fill("92")
    w.field("CPU temperature limit (°C)").fill("85")
    w.click("Save installation settings")
    w.has("Changes saved")
    assert w.home.overview()["settings"]["cpu_percent"] == 92
    assert w.home.overview()["settings"]["global_slots"] == 3
    assert w.home.overview()["settings"]["cpu_temperature_c"] == 85
    w.root.locator(".gl-message").get_by_role("button", name="View diagnostic log").click()
    expect(w.dialog("Diagnostic log")).to_contain_text("Saving installation settings")
    w.click("Close log")
    w.click("Start Galère")
    w.dialog("Start Galère").wait_for()
    w.audit("shared-cron")
    w.click("Start Galère")
    w.has("Scheduler active")
    assert w.home.overview()["project"]["paused"]
    assert "resume" not in w.home.actions
    w.tab("Repairs")
    w.audit("repairs")
    allow = w.field("Allow Repair Service to publish issues and pull requests")
    expect(allow).to_be_disabled()
    w.tab("GitHub")
    w.field("Repair Service").select_option("1")
    w.has("Service assignment saved")
    w.tab("Repairs")
    w.home.permissions["issues"] = "read"
    allow.click()
    w.contains("Grant Issues, Contents and Pull requests write access")
    expect(allow).not_to_be_checked()
    w.home.permissions["issues"] = "write"
    allow.click()
    w.has("Repair publication access verified")
    expect(allow).to_be_checked()
    allow.click()
    w.has("Repair publication disabled")
    w.tab("System")
    w.click("Stop Galère")
    w.dialog("Stop Galère").get_by_role("button", name="Stop Galère").click()
    w.has("Galère stopped")
    w.home.tools["gh"] = False
    w.click("Start Galère")
    w.dialog("Start Galère").get_by_role("button", name="Start Galère").click()
    w.contains("Complete the prerequisites")
    assert not w.home.overview()["cron"]["enabled"]
    w.home.tools["gh"] = True
    w.click("Start Galère")
    w.dialog("Start Galère").get_by_role("button", name="Start Galère").click()
    w.has("Scheduler active")


def activation(w):
    scheduler_changes = w.home.actions.count("scheduler")
    w.nav("Overview")
    w.click("Start automation")
    w.home.permissions["contents"] = "read"
    w.click("Start project")
    w.has("Startup stopped")
    w.contains("Grant example contents (write)")
    expect(w.button("Start with warnings")).to_have_count(0)
    assert w.home.overview()["project"]["paused"]
    assert not w.home.overview()["profiles"]
    w.audit("limited-access")
    w.home.permissions["contents"] = "write"
    w.home.label = False
    w.click("Retry startup")
    w.contains("Cannot find the intake label")
    assert w.home.overview()["project"]["paused"] and not w.home.overview()["profiles"]
    w.audit("start-no-label")
    w.home.label = True
    w.home.failure = "profile"
    w.click("Retry startup")
    w.contains("Preparing GitHub Manager failed")
    w.audit("failed-start")
    w.home.failure = ""
    w.page.evaluate("""() => {
        const call = window.galereCall
        let release
        const delay = new Promise(resolve => { release = resolve })
        window.galereCall = async (route, body) => {
            if (body.action === 'profile' && body.data.role === 'Technician') await delay
            return call(route,body)
        }
        window.finishProfile = () => { window.galereCall = call; release() }
    }""")
    w.click("Retry startup")
    dialog = w.dialog("Start automation")
    steps = dialog.get_by_role("list", name="Startup steps")
    expect(steps.get_by_text("Preparing Technician", exact=True)).to_be_visible()
    expect(steps.get_by_text("Done", exact=True)).to_have_count(4)
    expect(steps.get_by_text("In progress", exact=True)).to_have_count(1)
    expect(steps.get_by_text("Waiting", exact=True)).to_have_count(3)
    w.audit("starting")
    w.click("View diagnostic log")
    expect(w.dialog("Diagnostic log")).to_contain_text("Preparing Technician")
    w.audit("startup-log")
    w.page.keyboard.press("Escape")
    expect(dialog).to_be_visible()
    assert w.home.overview()["project"]["paused"]
    w.page.evaluate("window.finishProfile()")
    w.has("Automation started")
    expect(steps.get_by_text("Done", exact=True)).to_have_count(8)
    w.audit("startup-complete")
    w.click("View diagnostic log")
    expect(w.dialog("Diagnostic log")).to_contain_text("Activate the verified revision")
    expect(w.dialog("Diagnostic log")).to_contain_text("Compare project revision and shared scheduler")
    expect(w.dialog("Diagnostic log").locator(".gl-log > li")).to_have_count(8)
    expect(w.dialog("Diagnostic log")).not_to_contain_text("label missing")
    w.click("Show all operations")
    expect(w.dialog("Diagnostic log")).to_contain_text("label missing")
    w.click("Show related operations")
    expect(w.dialog("Diagnostic log")).not_to_contain_text("label missing")
    w.click("Close log")
    w.click("Done")
    w.has("Active")
    assert not w.home.overview()["project"]["paused"]
    assert len(w.home.overview()["profiles"]) == 4
    assert w.home.actions.count("scheduler") == scheduler_changes
    w.audit("active")
    w.has("Global · 0 / 3")
    w.home.engine.reserve_local("Standalone task")
    w.click("Refresh")
    w.has("Global · 1 / 3")
    assert w.home.overview()["project"]["used"] == 0
    assert local.status(w.home.store, cancel=True)["state"] == "cancelled"
    w.click("Refresh")
    w.has("Global · 0 / 3")


def team_and_routes(w):
    w.nav("Team")
    w.audit("team")
    w.home.failure = "memory"
    w.click("Memory · Developer")
    w.has("Test connection lost. Try again.")
    w.home.failure = ""
    w.click("Try again")
    w.has("Project notes")
    w.click("Cancel")
    w.click("Chat with Project Manager")
    assert w.page.evaluate("window.lastChat").startswith("fixture-projectmanager")
    w.click("Edit Developer")
    w.contains("In use · Operation develop")
    default_goal = w.field("Role prompt").input_value()
    assert "maintainable changes" in default_goal
    w.field("Role prompt").fill("Preserve backward compatibility.")
    w.click("Use default role prompt")
    expect(w.field("Role prompt")).to_have_value(default_goal)
    expect(w.button("Delete")).to_be_disabled()
    w.field("Model").fill("not a model")
    w.click("Apply to draft")
    w.contains("Use the model identifier without spaces")
    expect(w.field("Model")).to_be_focused()
    w.audit("invalid-model")
    w.field("Model").fill("gpt-6..3-astra")
    w.click("Apply to draft")
    w.contains("model version has consecutive dots")
    expect(w.field("Model")).to_be_focused()
    w.click("Cancel")
    w.click("Discard changes")
    w.nav("Services")
    w.click("Edit Technician")
    w.contains("Shared across every project")
    w.audit("technician")
    w.click("Cancel")
    w.nav("Team")
    w.click("Add Worker")
    w.field("Name").fill("Developer")
    w.click("Apply to draft")
    w.contains("This name is in use")
    w.field("Name").fill("Tester")
    w.field("Role prompt").fill("Run the tests specified by the issue.")
    w.audit("worker")
    w.click("Apply to draft")
    w.has("Tester")
    expect(w.button("Memory · Tester")).to_have_count(0)
    w.click("Save changes")
    w.has("Saved to project Git")
    w.click("Memory · Tester")
    w.field("Project notes").fill("Use temporary data.")
    w.audit("memory")
    w.click("Save to Git")
    w.has("Memory saved to project Git")
    w.click("Memory · Tester")
    expect(w.root.get_by_text("Memory saved to project Git", exact=True)).not_to_be_visible()
    expect(w.field("Project notes")).to_have_value("Use temporary data.")
    w.field("Project notes").fill("A draft")
    w.home.service.projects.remember(
        w.home.overview()["project"]["id"], "Tester", "Observed during execution"
    )
    w.click("Save to Git")
    w.contains("notes changed")
    expect(w.field("Project notes")).to_have_value("A draft")
    w.audit("memory-stale")
    w.click("Cancel")
    w.click("Discard changes")
    w.nav("Pipelines")
    w.contains("Default pipeline")
    expect(w.button("Delete pipeline develop")).to_be_disabled()
    w.root.get_by_role("tab", name="Operations", exact=True).click()
    w.click("New operation")
    w.field("Operation name").fill("test")
    w.field("Worker").select_option("Tester")
    w.field("Operation prompt").fill("Check the change before review. {{choices}}")
    w.root.get_by_role("tab", name="Pipelines", exact=True).click()
    w.click("New pipeline")
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    w.field("Pipeline name").fill("checked")
    w.click("Insert step after develop · ready")
    w.field("Choose operation").select_option(label="test · Tester")
    w.click("Insert step")
    expect(w.field("Destination for ready on test")).to_have_value("to.review")
    expect(w.field("Destination for ready on develop").locator("option:checked")).to_have_text("test")
    w.audit("pipeline")
    w.click("Defaults & limits")
    w.field("Default pipeline").select_option(label="checked")
    w.audit("defaults")
    # The write can finish before the overview delivers the new revision.
    w.page.evaluate("""() => {
        const call = window.galereCall
        let release
        const delay = new Promise(resolve => { release = resolve })
        window.galereCall = async (route, body) => {
            if (body.action === 'overview') await delay
            return call(route, body)
        }
        window.finishRefresh = () => { window.galereCall = call; release() }
    }""")
    w.click("Save changes")
    w.has("Loading saved changes…")
    expect(w.field("Default pipeline")).to_be_disabled()
    w.page.evaluate("window.finishRefresh()")
    expect(w.button("Save changes")).to_have_count(0)
    assert w.home.overview()["project"]["config"]["default_pipeline"] == "checked"
    w.field("Default pipeline").select_option(label="develop")
    w.click("Save changes")
    w.has("Saved to project Git")
    expect(w.button("Save changes")).to_have_count(0)
    assert w.home.overview()["project"]["config"]["default_pipeline"] == "develop"


def schedules(w):
    w.nav("Schedules")
    w.click("Edit schedule intake")
    w.field("Run automatically on this schedule").uncheck()
    w.click("Apply to draft")
    w.click("Save changes")
    w.has("Saved to project Git")
    w.has("Automatic GitHub checks are off")
    w.nav("Overview")
    w.has("Automatic GitHub checks are off")
    w.audit("no-intake")
    w.click("View schedules")
    w.click("Edit schedule intake")
    w.field("Run automatically on this schedule").check()
    w.click("Apply to draft")
    w.click("Save changes")
    expect(w.root.get_by_text("Automatic GitHub checks are off", exact=True)).not_to_be_visible()
    w.has("Saved to project Git")
    w.click("New schedule")
    expect(w.root.get_by_text("Saved to project Git", exact=True)).not_to_be_visible()
    w.field("Name").fill("weekly")
    w.field("Agent").select_option("Tester")
    w.field("Cron in UTC").fill("wrong")
    w.contains("five-field numeric")
    w.click("Weekdays at 08:00 UTC")
    w.contains("Next three times if enabled")
    w.contains("9:00 AM")
    w.audit("schedule")
    w.field("Run automatically on this schedule").uncheck()
    w.click("Apply to draft")
    expect(w.button("Run now · weekly")).to_be_disabled()
    w.click("Save changes")
    w.has("Saved to project Git")
    w.has("weekly · Tester")
    w.click("Run now · weekly")
    w.dialog("Run weekly").wait_for()
    w.audit("manual-run")
    w.click("Run weekly")
    w.has("Run started · follow it in Stats → Runs and skips")
    assert w.home.pending[0]["worker"] == "Tester"
    w.home.now += 2
    w.click("Run now · weekly")
    w.click("Run weekly")
    w.has("Run skipped · see Stats → Runs and skips for the reason")
    assert len(w.home.pending) == 1
    w.audit("skipped")
    w.home.finish()
    w.home.metrics["disk_mib"] = 45
    w.click("Run now · weekly")
    w.click("Run weekly")
    w.has("Run skipped · see Stats → Runs and skips for the reason")
    assert not w.home.pending
    w.home.metrics["disk_mib"] = 65536
    w.click("Run history · weekly")
    w.contains("Free disk space was below")
    w.contains("A previous turn was still running.")
    w.click("Filter")
    expect(w.field("Scheduled job")).to_have_value("weekly")
    w.audit("run-filters")
    w.close()
    w.audit("runs")
    w.click("View run")
    w.contains("Scheduled runs start a new session")
    w.audit("schedule-log")
    w.close()
    w.click("Filter")
    w.field("Status").select_option("skipped")
    expect(w.dialog("Filter")).to_contain_text("2 entries")
    w.click("Done")
    expect(w.root.locator(".gl-history-table tbody tr")).to_have_count(2)
    w.tab("Event journal")
    w.click("Filter")
    w.field("Filter activity").fill("Tester")
    w.click("Done")
    w.tab("Timeline")
    w.tab("Event journal")
    w.click("Filter")
    expect(w.field("Filter activity")).to_have_value("Tester")
    w.click("Clear")
    w.close()
    w.tab("Runs and skips")
    w.click("Filter")
    expect(w.field("Status")).to_have_value("skipped")
    expect(w.field("Scheduled job")).to_have_value("weekly")
    expect(w.root.locator(".gl-history-table tbody tr")).to_have_count(2)
    w.field("Find runs").fill("NOTHING-FITS")
    expect(w.dialog("Filter")).to_contain_text("0 entries")
    w.close()
    w.contains("No runs match these filters")
    w.click("Filter")
    w.click("Clear")
    w.click("Done")
    w.click("View log")
    expect(w.dialog("Diagnostic log")).to_contain_text("Skipped")
    w.click("Close log")
    w.tab("Event journal")
    w.root.get_by_role("button", name="View diagnostic log for Scheduled run skipped").first.click()
    skipped = w.dialog("Diagnostic log")
    expect(skipped).to_contain_text("Starting a scheduled job")
    expect(skipped.locator(".gl-log > li")).to_have_count(1)
    expect(skipped).to_contain_text("Skipped")
    w.click("Close log")
    w.click("Filter")
    w.field("Filter activity").fill("NOTHING-FITS")
    w.contains("Nothing matches")
    w.click("Clear")
    w.field("Filter activity").fill("Tester")
    w.click("Done")
    w.contains("Run finished")
    w.audit("activity")


def cards_and_sessions(w):
    w.nav("Cards")
    w.audit("empty-cards")
    w.click("New card")
    w.click("Save card")
    expect(w.field("Title")).to_be_focused()
    w.field("Title").fill("Collect notes")
    w.field("Card name").fill("notes")
    w.field("Link 1").fill("work:notes")
    w.click("Add link")
    w.field("Link name 2").fill("task")
    w.field("Link 2").fill("work:context")
    w.click("Save card")
    w.contains("Each link needs its own name.")
    w.audit("duplicate-link")
    w.field("Link name 2").fill("context")
    w.click("Save card")
    w.has("What happens next")
    prefix = w.home.overview()["project"]["card_prefix"]
    w.dialog(f"Card {prefix}-notes").wait_for()
    w.click("Edit")
    w.field("Card name").fill("draft")
    w.click("Save card")
    w.dialog(f"Card {prefix}-draft").wait_for()
    w.close()
    w.click("New card")
    w.field("Title").fill("Propose documentation")
    w.field("Priority").fill("10")
    w.field("Link 1").fill("https://github.com/demo/project/issues/42")
    prerequisite = w.field(
        f"{prefix}-draft · Collect notes · No outcome → Developer · No active run · develop / develop"
    )
    prerequisite.check()
    gate = w.field("Wait for closure of Collect notes")
    expect(gate).not_to_be_checked()
    gate.check()
    prerequisite.uncheck()
    expect(gate).to_have_count(0)
    prerequisite.check()
    expect(gate).not_to_be_checked()
    gate.check()
    w.audit("dependencies")
    w.click("Save card")
    w.has("What happens next")
    w.contains("Work resumes automatically")
    w.contains("Collect notes · waiting for closure")
    w.click("Edit")
    expect(gate).to_be_checked()
    w.page.set_viewport_size(dict(width=360, height=740))
    w.audit("dependency-closure-phone")
    w.page.set_viewport_size(dict(width=1280, height=860))
    gate.uncheck()
    w.click("Save card")
    w.contains("once they reach approval")
    w.click("Edit")
    gate.check()
    w.click("Save card")
    w.contains("Collect notes · waiting for closure")
    w.audit("waiting-card")
    w.click("Edit priority")
    priority = w.field("Priority")
    expect(priority).to_have_value("10")
    expect(w.button("Save priority")).to_be_disabled()
    for invalid in ("", "1.5", "10000", "-10000"):
        priority.fill(invalid)
        w.click("Save priority")
        w.has("Use a whole number from −9999 to 9999.")
        expect(priority).to_be_focused()
    priority.fill("-9999")
    w.click("Save priority")
    w.contains("Priority -9999")
    w.contains("Collect notes · waiting for closure")
    w.close()
    w.page.set_viewport_size(dict(width=360, height=740))
    w.click("Edit priority for Propose documentation, effective priority -9999")
    expect(priority).to_have_value("-9999")
    w.audit("priority-phone")
    priority.fill("9999")
    w.click("Save priority")
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    w.button("Edit priority for Collect notes, effective priority 9999").press("Enter")
    expect(priority).to_have_value("0")
    w.contains("is currently 9999")
    priority.fill("5")
    w.click("Cancel")
    w.click("Discard changes")
    w.contains("(base 0)")
    w.page.set_viewport_size(dict(width=1280, height=860))
    w.nav("Overview")
    w.page.evaluate("window.textSelectionCommand.run()")
    activity = w.root.locator(".gl-event button").filter(has_text="Propose documentation").first
    assert drag_text(activity, "documentation") == "documentation"
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    w.click("Tasks 1")
    expect(w.button("Open card Collect notes")).not_to_be_visible()
    w.click("Filter")
    expect(w.button("Tasks")).to_have_attribute("aria-pressed", "true")
    w.click("Restore defaults")
    w.close()
    w.audit("cards")
    assert drag_text(w.button("Open card Collect notes"), "Collect notes") == "Collect notes"
    expect(w.root.get_by_role("dialog")).to_have_count(0)
    w.page.evaluate("window.textSelectionCommand.run()")
    w.click("Open card Collect notes")
    w.click("Edit")
    expect(w.field(f"{prefix}-42 · Propose documentation · Would create a cycle")).to_be_disabled()
    w.click("Cancel")
    w.close()
    w.home.engine.sample()
    w.home.engine.dispatch()
    assert w.home.pending[0]["worker"] == "Developer"
    card = w.home.pending[0]["card"]
    turn = w.home.finish()
    w.click("Refresh")
    w.click("Open card Collect notes")
    w.root.get_by_role("button", name="View session · Developer").first.click()
    w.has("Result for Developer")
    assert not w.home.service.read("detail", dict(card=card))["card"]["hold"]
    w.audit("session")
    w.click("Take control")
    w.field("Message this Worker").fill("Can you explain the recommendation?")
    w.click("Queue message")
    w.has("Discard message")
    w.audit("session-queued")
    expect(w.button("Return to workflow")).to_be_disabled()
    w.click("Discard message")
    w.dialog("Discard message").wait_for()
    w.page.keyboard.press("Escape")
    expect(w.button("Discard message")).to_be_focused()
    w.click("Discard message")
    w.click("Discard message")
    w.has("Queued message removed")
    w.field("Message this Worker").fill("Explain the recommendation.")
    w.click("Queue message")
    w.has("Discard message")
    w.home.engine.dispatch()
    assert w.home.pending[0]["purpose"] == "dialogue"
    assert w.home.pending[0]["session"] == turn["session"]
    w.home.finish()
    expect(w.button("Return to workflow")).to_be_enabled()
    w.click("Return to workflow")
    w.has("Take control")
    w.close()
    w.close()
    w.home.engine.dispatch()
    assert w.home.pending[0]["worker"] == "Reviewer"
    w.home.finish("accept")
    w.home.engine.dispatch()
    assert not w.home.pending, "Waiting for closure must survive review approval"
    w.click("Refresh")
    w.click("Open card Collect notes")
    expect(w.button("Authorize delivery")).not_to_be_visible()
    w.audit("local-approval")
    w.click("Approve without delivery")
    w.click("Approve without delivery")
    w.click("Close card")
    w.click("Close card")
    w.contains("Work is complete")
    w.close()
    w.home.engine.dispatch()
    assert w.home.pending[0]["worker"] == "Developer"
    source = w.home.pending[0]["context"]["source"]
    w.home.engine.github = w.home.service.github = forge = Forge(lambda *args, **kw: None)
    pull = source.replace("/issues/", "/pull/")
    forge.open(source)
    forge.publish(w.home.pending[0], pull, source)
    w.home.finish(links={"task": source, "delivery": pull})
    w.home.engine.dispatch()
    forge.report(w.home.pending[0], pull)
    reviewed = w.home.finish("accept")
    folder = workspace.directory(w.home.store, reviewed)
    folder.mkdir(parents=True)
    (folder / "test").write_bytes(b"x" * 1024 * 1024)
    w.click("Refresh")
    w.nav("Overview")
    w.click("Awaiting approval 1")
    w.click("Open card Propose documentation")
    w.contains("On GitHub, approve")
    w.audit("external-approval")
    expect(w.button("Authorize delivery")).not_to_be_visible()
    w.contains("Disk 1 MiB")
    w.contains("Card disk now · 1 MiB")
    w.click("Park")
    with patch.object(api, "_wake", lambda app: workspace.clean(app.store)):
        w.click("Park card")
        w.has("Unpark")
    w.contains("Card disk now · 0 B")
    assert not folder.parent.exists()
    w.audit("parked")
    w.click("Unpark")
    w.has("Park")
    w.click("Restart card")
    w.click("Restart card")
    w.contains("Assigned to Developer")
    w.close()
    w.click("Filter")
    w.click("Restore defaults")
    w.close()
    w.click("Open card Propose documentation")
    w.click("Delete")
    w.click("Delete card")
    w.has("Card deleted")
    assert len(w.home.overview()["cards"]) == 1


def statistics(w):
    w.nav("Stats")
    w.has("Machine health · shared")
    w.audit("timeline")
    task = f"{w.home.overview()['project']['card_prefix']}-draft · Collect notes"
    w.root.get_by_role("button", name="Inspect lane " + task).focus()
    w.page.keyboard.press("Enter")
    w.dialog("Events · " + task).wait_for()
    w.audit("lane")
    w.close()
    w.field("Interval").select_option("900")
    w.has("Machine health · shared")
    chart = w.root.get_by_role("slider", name="CPU readings")
    chart.focus()
    w.page.keyboard.press("Home")
    expect(chart).to_have_attribute("aria-valuenow", "1")
    w.page.keyboard.press("ArrowRight")
    expect(chart).to_have_attribute("aria-valuenow", "2")
    w.audit("inspect-health")
    w.tab("Events")
    w.click("Filter")
    w.field("Find a timeline event").fill("refused")
    w.close()
    w.root.get_by_role("button", name="Inspect weekly").first.click()
    w.has("Launch refused")
    w.contains("Free disk space was below")
    w.audit("refused")
    w.close()
    w.click("Filter")
    w.field("Find a timeline event").fill("developer")
    w.close()
    w.root.get_by_role("button", name="Inspect " + task).first.click()
    w.click("View session")
    w.has("Working on the test task")
    w.audit("event-log")
    w.close()
    w.close()
    w.click("Filter")
    w.click("Clear")
    w.close()
    w.audit("events")
    w.click("Earlier")
    w.contains("No events here")
    w.click("Now")
    w.tab("Usage")
    w.has("Agent usage")
    w.audit("usage")
    w.field("Project").select_option("")
    w.tab("Timeline")
    w.has("Installation Staff")


def narrow(w):
    w.page.set_viewport_size(dict(width=320, height=700))
    w.page.emulate_media(color_scheme="dark", reduced_motion="reduce")
    for section in [
        "Stats",
        "Settings",
        "Project",
        "Team",
        "Cards",
        "Pipelines",
        "Schedules",
        "Runs",
        "Forum",
        "Overview",
    ]:
        w.nav(section)
        w.audit(section + "-phone")
        assert w.root.locator(".gl-nav").evaluate("(el)=>el.scrollWidth<=el.clientWidth+1")
        if section == "Runs":
            w.tab("Runs and skips")
            rows = w.root.get_by_role("region", name="Run history")
            rows.wait_for()
            assert rows.evaluate("e => e.scrollWidth <= e.clientWidth+1")
            w.root.locator(".gl-history-table tbody tr").first.scroll_into_view_if_needed()
            w.audit("runs-phone")
        if section == "Stats":
            w.tab("Usage")
            w.audit("usage-phone")
        if section == "Project":
            w.nav("GitHub access")
            w.audit("github-phone")
            w.nav("System")
            w.audit("installation-phone")
        if section == "Team":
            w.click("Add Worker")
            w.audit("worker-phone")
            w.page.keyboard.press("Escape")
        if section == "Cards":
            w.click("Filter")
            w.click("Select all")
            w.audit("card-filter-phone")
            w.click("Done")
            w.click("Columns")
            w.audit("card-columns-phone")
            w.close()
            w.audit("cards-list-phone")
            assert w.root.locator(".gl-card-table").evaluate(
                "(e)=>e.scrollWidth<=e.parentElement.clientWidth+1"
            )
            w.click("Open card Collect notes")
            w.audit("card-phone")
            w.close()
            w.click("New card")
            w.audit("edit-phone")
            w.close()
    w.project_list()
    w.click("Add project")
    w.field("Repository").fill("demo/project")
    w.field("Operator account").fill("operator")
    w.audit("connect-phone")
    w.click("Set up another App")
    w.click("Register a new App")
    w.audit("register-phone")
    w.field("App ID").fill("1")
    w.click("Continue to access")
    w.audit("access-phone")
    w.click("Check App")
    w.click("Verify access")
    w.has("Access verified")
    w.audit("review-phone")
    w.close()
    w.click("Discard changes")
    w.page.set_viewport_size(dict(width=1280, height=860))
    w.page.emulate_media(color_scheme="light")


def refresh_prerequisites(w):
    refresh = w.button("Refresh")
    connect = w.button("Connect a project")
    table = w.root.get_by_role("table", name="Prerequisites", exact=True)
    cli = table.get_by_role("row").filter(has_text="GitHub CLI (gh)")
    profile = w.root.get_by_text("To import a new App key", exact=False)
    technician = w.home.staff
    w.home.staff = None
    for installed, width, height in [(True, 1280, 860), (False, 320, 610)]:
        w.page.set_viewport_size(dict(width=width, height=height))
        probes = w.home.actions.count("check_prerequisites")
        previous = hold_reply(w, "check_prerequisites")
        w.nav("System")
        held = w.page.wait_for_function("held => held.value", arg=previous).json_value()
        assert held["checks"]["gh"]["available"] is not installed
        assert held["ready"] is not installed
        expect(table).to_have_attribute("aria-busy", "true")
        expect(connect).to_be_disabled()
        # Only the Refresh overview should introduce the Technician notice.
        expect(profile).to_have_count(0)
        w.home.tools["gh"] = installed
        status = "Installed" if installed else "Missing"
        # Deliver the CLI result first on desktop and the overview first on the phone.
        delayed = hold_reply(w, "overview" if installed else "check_prerequisites")
        w.home.staff = technician
        refresh.press("Enter")
        w.page.wait_for_function("held => held.value", arg=delayed)
        if installed:
            expect(cli).to_contain_text(status)
            expect(profile).to_have_count(0)
        else:
            expect(profile).to_be_visible()
            expect(table).to_have_attribute("aria-busy", "true")
        delayed.evaluate("held => held.release()")
        expect(cli).to_contain_text(status)
        expect(profile).to_be_visible()
        previous.evaluate("held => held.release()")

        # The Refresh overview has rendered. A background poll can now update
        # the profile without probing again.
        w.home.staff = None
        w.page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(profile).to_have_count(0)
        cli.scroll_into_view_if_needed()
        w.audit("refresh-installed" if installed else "refresh-missing")
        expect(cli).to_contain_text(status)
        expect(connect).to_be_enabled(enabled=installed)
        expect(refresh).to_be_focused()
        assert w.home.actions.count("check_prerequisites") == probes + 2
        if installed:
            w.nav("Projects")

    # A late success must not unlock connection after a failed Refresh.
    w.page.set_viewport_size(dict(width=1280, height=860))
    w.home.tools["gh"] = True
    previous = hold_reply(w, "check_prerequisites")
    w.click("Check again")
    w.page.wait_for_function("held => held.value?.ready", arg=previous)
    w.home.failure = "check_prerequisites"
    refresh.press("Enter")
    w.has("Test connection lost. Try again.")
    previous.evaluate("held => held.release()")
    w.audit("refresh-failed")
    w.has("Test connection lost. Try again.")
    expect(connect).to_be_disabled()
    expect(w.button("Restore backup")).to_be_disabled()
    expect(refresh).to_be_focused()
    w.home.failure = ""
    w.click("Check again")
    w.contains("Can use App credentials.")
    expect(connect).to_be_enabled()


def recovery(w):
    # Hold a single read for longer than the normal poll interval. A slow
    # gateway must not be flooded or have every response thrown away as stale.
    w.page.evaluate("""() => {
        const call = window.galereCall
        let resume
        const reading = new Promise(resolve => { resume = resolve })
        window.heldReads = 0
        window.galereCall = async (route, body) => {
            if (body.action === 'overview') {
                window.heldReads++
                await reading
            }
            return call(route, body)
        }
        window.releaseRead = () => { window.galereCall = call; resume() }
        document.querySelector('button[aria-label="Refresh"]').click()
    }""")
    w.page.wait_for_function(
        "() => window.heldReads > 1 || document.body.innerText.includes('Waiting for updated data')",
        timeout=8500,
    )
    assert w.page.evaluate("window.heldReads") == 1
    w.audit("slow-gateway")
    w.page.evaluate("window.releaseRead()")
    expect(w.button("Try again")).not_to_be_visible()
    w.home.offline = True
    w.click("Refresh")
    w.contains("Showing the last available data.")
    w.audit("offline")
    w.home.offline = False
    w.click("Try again")
    expect(w.button("Try again")).not_to_be_visible()
    w.click("Scheduler active")
    w.has("Save installation settings")
    w.nav("GitHub access")
    w.click("Scheduler active")
    w.has("Save installation settings")
    w.nav("GitHub access")
    w.home.tools["gh"] = False
    w.home.staff = {"role": "Technician", "name": "fixture-technician", "project": ""}
    w.click("Refresh")
    w.contains("Switch to the default Hermes profile to import private keys")
    expect(w.button("Import .pem")).not_to_be_visible()
    w.audit("staff")
    w.nav("System")
    w.has("Install GitHub CLI (gh)")
    expect(w.button("Connect a project")).to_be_disabled()
    w.project_list()
    w.click("Add project")
    w.dialog("Connect a project").get_by_text("Install GitHub CLI (gh)").wait_for()
    expect(w.field("Repository")).not_to_be_visible()
    w.close()
    w.audit("tool-missing")
    refresh_prerequisites(w)
    w.nav("GitHub access")
    secret = w.home.secret
    pem = key()[1]
    raw = base64.b64decode(pem)
    w.upload(raw)
    w.dialog("Replace key").wait_for()
    w.audit("replace")
    w.page.keyboard.press("Escape")
    assert w.home.secret == secret
    w.upload(raw)
    w.click("Replace key")
    w.has("Key imported for App 1")
    assert json.loads(w.home.secret) == {"1": pem}
    for path in w.home.store.root.rglob("*"):
        if path.is_file():
            content = path.read_bytes()
            assert all(x not in content for x in (pem.encode(), raw, b"example-secret-try-123.pem")), (
                path.name
            )
    w.tab("General")
    w.click("Connect a project")
    wizard = w.dialog("Connect a project")
    wizard.get_by_label("Repository", exact=True).fill("demo/project")
    wizard.get_by_label("Operator account", exact=True).fill("operator")
    expect(w.field("GitHub App")).to_have_value("1")
    w.field("Enter App details manually").check()
    w.field("App slug").fill("https://github.com/apps/example")
    w.field("Installation ID").fill("https://github.com/organizations/demo/settings/installations/2")
    w.home.failure = "verify"
    w.click("Verify access")
    w.has("Test connection lost. Try again.")
    w.home.failure = ""
    slug = w.field("App slug")
    slug.focus()
    slug.press("End")
    w.page.keyboard.type("-draft")
    expect(slug).to_be_focused()
    expect(slug).to_have_value("https://github.com/apps/example-draft")
    slug.fill("example")
    w.audit("manual")
    before = len(w.home.actions)
    expect(w.button("Review without checking access")).to_have_count(0)
    w.click("Verify access")
    w.has("Access verified")
    assert w.home.actions[before:] == ["verify"]
    w.close()
    w.click("Discard changes")
    w.tab("GitHub access")
    w.has("Find installation")


def backup_and_restore(w, folder):
    with (
        local_git(folder) as remote,
        patch.object(w.home.service.projects, "remote", lambda cfg, backup: nullcontext((remote.url, {}))),
    ):
        old = w.home.overview()["project"]
        w.tab("Backup")
        w.field("Sync this project with GitHub").check()
        w.field("Configuration repository").fill("demo/config")
        w.click("Save changes")
        w.has("Saved to project Git")
        w.click("Sync now")
        w.dialog("Sync now").wait_for()
        w.audit("sync")
        w.click("Sync now")
        w.has("Configuration synchronized")
        saved = w.home.overview()["project"]
        assert remote.head("galere/active") == saved["revision"]
        before = len(remote.commands)
        # A restore started from another Settings section can encounter a missing
        # prerequisite too. It should never ask for issue or PR permissions.
        with patch.object(w.home, "permissions", {"contents": "read"}):
            w.tab("General")
            w.click("Restore backup")
            gate = w.dialog("Restore from GitHub")
            expect(gate.get_by_role("table")).to_contain_text("Contents read and write")
            expect(gate.get_by_role("table")).not_to_contain_text("issues (write)")
            expect(gate.get_by_label("Configuration repository", exact=True)).not_to_be_visible()
            w.click("Set up GitHub App")
            w.contains("This App needs access to the backup repository.")
            w.click("example · 1")
            w.click("Continue to access")
            w.click("Check App")
            error = w.dialog("Set up GitHub App").get_by_role("alert")
            expect(error).to_contain_text("Contents read and write")
            expect(error).not_to_contain_text("pull requests")
            w.audit("restore-access")
            w.home.permissions["contents"] = "write"
            w.click("Check App")
            w.dialog("Set up GitHub App").wait_for(state="hidden")
        w.dialog("Restore from GitHub").get_by_label("Configuration repository", exact=True).fill(
            "demo/config"
        )
        w.audit("restore")
        w.click("Set up another App")
        w.click("Register a new App")
        query = parse_qs(w.link("Open prefilled GitHub form").query)
        assert {k for k, v in query.items() if v == ["write"]} == {"contents"}
        w.click("Use existing App")
        w.click("example · 1")
        w.click("Continue to access")
        w.click("Check App")
        w.click("Find installation")
        w.has("Restore project")
        assert len(remote.commands) == before
        w.audit("restore-confirm")
        w.click("Restore project")
        w.has("Backup restored")
        w.click("Keep paused")
        projects = w.home.overview()["projects"]
        assert len(projects) == 2
        restored = next(p["id"] for p in projects if p["id"] != old["id"])
        overview = w.home.service.read("overview", dict(project=restored))
        assert not overview["cards"] and overview["project"]["paused"]
        assert overview["project"]["config"] == saved["config"]
        assert overview["project"]["revision"] == saved["revision"]
        assert not any(path.endswith("git-receive-pack") for method, path in remote.commands[before:])
        current = w.root.locator(".gl-breadcrumb")
        expect(current).to_contain_text(restored[:7])
        w.audit("restored")
        w.nav("Project")
        w.field("Project name").fill("Separate the restored project")
        w.click("All projects")
        w.dialog("Discard changes").wait_for()
        w.click("Cancel")
        expect(current).to_contain_text(restored[:7])
        expect(w.field("Project name")).to_have_value("Separate the restored project")
        w.click("All projects")
        w.click("Discard changes")
        names = w.root.locator(".gl-projects .gl-name")
        expect(names).to_have_count(2)
        assert len(set(names.all_text_contents())) == 2
        names.filter(has_text=old["id"][:7]).click()
        expect(current).to_contain_text(old["id"][:7])
        w.has("Active")


def run_browser_tasks(tasks, description):
    parser = argparse.ArgumentParser(description=description)
    add_browser_options(parser, required=True)
    parser.add_argument("--stale-dashboard", action="store_true", help="Require the live gateway RPC path")
    parser.add_argument("--screenshots", type=Path, help="Optional output directory for fixture images")
    args = parser.parse_args()
    target = browser_target(parser, args)
    if args.screenshots:
        args.screenshots.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, ExitStack() as stack:
        w = browser(stack, pw, target, Path(tmp), args.screenshots, stale_dashboard=args.stale_dashboard)
        try:
            tasks(w)
            assert not w.failures, w.failures
        except Exception:
            if w.shots:
                w.page.screenshot(path=w.shots / "failure.png")
            raise
        print("Galère browser tasks passed")


def scenarios(w):
    if not w.home.stale_dashboard:
        mixed_installation(w)
        secondary_chat(w)
    prerequisites(w)
    text_selection(w)
    connect(w)
    settings(w)
    activation(w)
    team_and_routes(w)
    schedules(w)
    cards_and_sessions(w)
    statistics(w)
    narrow(w)
    recovery(w)
    backup_and_restore(w, w.home.path)


if __name__ == "__main__":
    run_browser_tasks(scenarios, __doc__)
