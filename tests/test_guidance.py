"""Regression checks for the information needed to complete operator tasks."""

import asyncio
import base64
import json
import re
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from ruamel.yaml import YAML

from galere import api, documents, host, keys, owner, prompt_templates, protocol, scheduler, staff
from galere.config import Backup, BackupSource, InvalidFields, Project, Settings, schedule_preview
from galere.github import Apps
from galere.store import Error

from .fake import Lab, project, webapp_request
from .test_github import key


@pytest.fixture
def browser(tmp_path, monkeypatch):
    lab = Lab(tmp_path / "plugin-data" / "galere")
    monkeypatch.setattr(host, "installation", lambda: (lab.store, None))
    monkeypatch.setattr(api, "_wake", lambda service: None)
    application = FastAPI()
    application.include_router(api.router)

    def client(path, **kwargs):
        return asyncio.run(webapp_request(application, path, **kwargs))

    return client, lab


def test_stats_pages_share_now_and_keep_observations_out_of_future_windows(browser):
    client, lab = browser
    lab.create()
    lab.engine.dispatch()
    lab.operator("settings", settings=dict(codex_allowance_percent=100))
    lab.t += 0.125
    window = dict(remaining=0, minutes=300, resets_at=int(lab.now()) + 1320)
    lab.engine.sample(quotas={"codex": {"primary": window}})

    def page(step):
        body = dict(action="stats", data=dict(project=lab.project, span=900, step=step))
        return client("/view", json=body).json()["value"]

    earlier, current, later, second = map(page, (1, 0, -1, -2))
    assert earlier["end"] == current["start"]
    assert current["end"] == later["start"] == lab.now()
    assert later["end"] == second["start"] == lab.now() + 900
    assert second["end"] == lab.now() + 1800
    assert current["samples"][-1]["at"] == current["now"]
    assert current["lanes"] and current["timeline"] and current["usage"]
    assert earlier["codex_schedule"] is None
    assert current["codex_schedule"]["pickup_at"] == window["resets_at"]
    for upcoming in (later, second):
        assert upcoming["codex_schedule"] == current["codex_schedule"]
        assert all(
            not upcoming[k] for k in ("samples", "lanes", "timeline", "usage", "occurrences", "validation")
        )


def test_session_activity_and_detail_share_public_run_events(browser):
    client, lab = browser
    card = lab.create()
    lab.engine.tick()
    developer = lab.act("Developer")
    reviewer = lab.act("Reviewer", "accept")

    def read(action, **data):
        return client("/view", json=dict(action=action, data=data)).json()["value"]

    activity = read("activity", card=card)
    detail = read("detail", card=card)["events"]
    for run, result, step, destination in (
        (developer, "ready", "develop", "review"),
        (reviewer, "accept", "review", "decision"),
    ):
        events = read("session", run=run["id"])["events"]
        for other in (activity, detail):
            expected = [e for e in other if e["run"] == run["id"]]
            assert [(e["seq"], e["details"]) for e in events] == [(e["seq"], e["details"]) for e in expected]
        assert all("phase" not in e["details"] for e in events)
        applied = next(e for e in events if e["kind"] == "result.applied")
        assert applied["details"]["result"] == result
        transition = next(e["details"] for e in events if e["kind"] == "pipeline.transition")
        assert (transition["step"], transition["result"], transition["state"]) == (step, result, destination)

    # The planning cursor still needs the stored approval marker.
    approval = next(e for e in activity if e["run"] == reviewer["id"] and e["kind"] == "result.applied")
    with lab.store.transaction(read=True) as tx:
        assert scheduler.planning_evidence(tx, lab.project)["seq"] == approval["seq"]


def test_api_keeps_field_locations_without_raw_input(browser):
    client, _ = browser
    invalid = project(operator="bad@email.example", label="missing,something", slots=-2)
    result = client("/view", json=dict(action="template", data={"config": invalid})).json()
    assert result["ok"] is False and set(result["fields"]) == {"label", "operator", "slots"}
    text = json.dumps(result)
    assert "bad@email" not in text and "pattern" not in text and "missing,something" not in text
    assert "1–128" in result["fields"]["slots"]
    result = client(
        "/action",
        json=dict(
            action="create",
            build=api.LOADED_BUILD,
            data={"config": project(resources=[{"type": "github_repository", "name": "bad url"}])},
        ),
    ).json()
    assert set(result["fields"]) == {"resources.0.name"}
    assert "owner/repository" in result["error"]
    result = client("/view", json=dict(action="template", data={"config": project()})).json()
    assert result["value"]["default_pipeline"] == "develop"


@pytest.mark.parametrize(
    "route,body",
    [
        ("/view", {}),
        ("/action", []),
        ("/view", {"action": "overview", "data": "bad"}),
        ("/action", {"action": []}),
    ],
)
def test_bad_request_envelope_explains_the_format(browser, route, body):
    client, _ = browser
    res = client(route, json=body)
    assert res.status_code == 422
    assert "Supply" in res.json()["detail"]


def test_missing_values_and_unknown_commands_have_corrections(browser):
    client, lab = browser
    bad = client(
        "/action",
        json=dict(
            action="configure", build=api.LOADED_BUILD, data={"project": lab.project, "config": project()}
        ),
    ).json()
    assert not bad["ok"] and "revision" in bad["error"]
    bad = client("/view", json=dict(action="instead")).json()
    assert not bad["ok"] and "overview" in bad["error"]
    bad = client("/action", json=dict(action="instead", build=api.LOADED_BUILD)).json()
    assert not bad["ok"] and "docs/API.md" in bad["error"]


@pytest.mark.parametrize(
    "disk,tab,reason",
    [
        (api.LOADED_BUILD, "old-browser", "reload"),
        ("new-files", api.LOADED_BUILD, "restart"),
        (None, api.LOADED_BUILD, "incomplete"),
    ],
)
def test_installation_mismatch_explains_recovery_before_writes(browser, monkeypatch, disk, tab, reason):
    client, lab = browser
    monkeypatch.setattr(api, "installed_build", lambda: disk)
    overview = client("/view", json={"action": "overview", "build": tab}).json()["value"]
    status = client("/status").json()
    assert status["build"] == overview["build"] == api.LOADED_BUILD
    assert status["installed_build"] == overview["installed_build"] == disk
    assert not overview["project"]["paused"]
    monkeypatch.setattr(api, "import_key", lambda *a, **k: pytest.fail("A key must not be stored"))
    for path, body in [
        ("/action", dict(action="pause", data=dict(project=lab.project))),
        ("/github-key", dict(app_id=1, replace=False, pem="private-test-input")),
    ]:
        result = client(path, json={**body, "build": tab}).json()
        assert result["ok"] is False and result["recovery"] == reason
        assert "private-test-input" not in str(result)
        assert api.webapp_rpc(dict(route=path[1:], body={**body, "build": tab})) == result
    assert not lab.service.read("overview", {})["project"]["paused"]


def test_http_writes_require_a_current_build(browser, monkeypatch):
    client, lab = browser
    monkeypatch.setattr(api, "import_key", lambda *a, **k: pytest.fail("A key must not be stored"))
    body = dict(action="pause", data=dict(project=lab.project))
    assert client("/action", json=body).json()["recovery"] == "reload"
    key = dict(app_id=1, replace=False, pem="private-test-input")
    assert client("/github-key", json=key).json()["recovery"] == "reload"
    assert not lab.service.read("overview", {})["project"]["paused"]
    build = client("/status").json()["build"]
    assert client("/action", json={**body, "build": build}).json()["ok"]
    assert lab.service.read("overview", {})["project"]["paused"]


def test_gateway_connection_uses_the_same_checks_and_state_as_http(browser, monkeypatch):
    client, lab = browser
    status = api.webapp_rpc(dict(route="status"))
    assert status["build"] == status["installed_build"] == api.LOADED_BUILD
    assert status["version"] == client("/status").json()["version"]
    body = dict(action="pause", data=dict(project=lab.project))
    for bad in (None, {}, dict(route="action", body=body), dict(route="action", body=[])):
        assert api.webapp_rpc(bad)["ok"] is False
    body["build"] = api.LOADED_BUILD
    assert not api.webapp_rpc(dict(route="unrelated", body=body))["ok"]
    assert not api.webapp_rpc(dict(route="action", body={**body, "data": []}))["ok"]
    assert not lab.service.read("overview", {})["project"]["paused"]
    assert api.webapp_rpc(dict(route="action", body=body))["ok"]
    assert client("/view", json={"action": "overview"}).json()["value"]["project"]["paused"]
    overview = dict(route="view", body=dict(action="overview", build=api.LOADED_BUILD))
    assert api.webapp_rpc(overview)["value"]["project"]["paused"]

    def broken(*args, **kwargs):
        raise RuntimeError("private-test-input")

    monkeypatch.setattr(api, "import_key", broken)
    monkeypatch.setattr(api, "_call", broken)
    key = dict(app_id=1, replace=False, pem="private-test-input", build=api.LOADED_BUILD)
    for request in (overview, dict(route="github-key", body=key)):
        result = api.webapp_rpc(request)
        assert result["ok"] is False and "private-test-input" not in str(result)


def test_cron_preview_is_utc_and_has_no_side_effects(browser):
    client, lab = browser
    before = lab.service.read("overview", {})
    times = client("/view", json=dict(action="schedule_preview", data={"cron": "0 8 * * 1-5"})).json()
    assert times["value"] == [lab.epoch + 8 * 3600 + day * 86400 for day in range(3)]
    for expr in ("", "every hour", "0 0 31 2 *", "60 11 * * *"):
        with pytest.raises(InvalidFields) as invalid:
            schedule_preview(expr, lab.epoch)
        assert "cron" in invalid.value.fields
    after = lab.service.read("overview", {})
    assert after["schedules"] == before["schedules"]
    assert before["project"] == after["project"]


def test_project_pause_and_estop_are_independent(browser):
    client, lab = browser

    def read():
        return client("/view", json={"action": "overview"}).json()["value"]

    assert not read()["hermes_paused"]
    (lab.path.parents[1] / "ESTOP").touch()
    overview = read()
    assert overview["hermes_paused"] and not overview["project"]["paused"]


def test_owner_side_field_errors_survive_a_profile_switch(browser, monkeypatch):
    client, lab = browser
    monkeypatch.setattr(host, "installation", lambda: (lab.store, lab.profile))
    monkeypatch.setattr(host, "hermes", lambda store, _cmd, _flag, nonce, **kw: owner.apply(store, nonce))
    payload = project(resources=[dict(type="github_repository", name="demo/project", branch="bad branch")])
    result = client(
        "/action", json=dict(action="verify", build=api.LOADED_BUILD, data=dict(config=payload))
    ).json()
    assert not result["ok"] and "resources.0.branch" in result["fields"]
    with lab.store.transaction(read=True) as tx:
        assert not tx.one("SELECT 1 FROM options WHERE name LIKE 'owner-%'")


def test_late_memory_and_settings_edits_leave_newer_data_intact(browser):
    _, lab = browser
    lab.service.projects.remember(lab.project, "Developer", "New observation")
    with pytest.raises(Error, match="notes changed"):
        lab.operator("memory", worker="Developer", text="Stale replacement", expected="")
    assert "New observation" in lab.service.read("memory", dict(project=lab.project, worker="Developer"))
    settings = lab.service.read("overview", {})["settings"]
    lab.operator("settings", settings={**settings, "cpu_percent": 90}, expected=settings)
    with pytest.raises(Error, match="Installation settings changed"):
        lab.operator("settings", settings={**settings, "cpu_percent": 34}, expected=settings)
    assert lab.service.read("overview", {})["settings"]["cpu_percent"] == 90


def test_staff_help_is_role_specific_and_actionable(tmp_path):
    lab = Lab(tmp_path)

    def call(data):
        return json.loads(staff.handle(data, lambda: (lab.service, lab.profile)))

    help_result = call({"action": "help"})["result"]
    assert help_result["first_read"] == dict(action="cards")
    assert "scan" not in help_result["actions"]
    assert "configure" not in help_result["actions"]
    for bad in [{}, [], dict(action="cards", data=[]), dict(action="terminate")]:
        result = call(bad)
        assert not result["ok"] and "help" in result["error"]


def test_interactive_key_import_recovers_without_echoing_input(tmp_path, monkeypatch, capsys):
    path = tmp_path / "local private.pem"
    path.write_bytes(base64.b64decode(key()[1]))
    answers = iter(["ID-not-a-number", "7"])
    files = iter([str(tmp_path / "does-not-exist.pem"), str(path)])
    calls = []
    monkeypatch.setattr(keys.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr(keys.getpass, "getpass", lambda _: next(files))
    monkeypatch.setattr(keys, "import_key", lambda app_id, data, **_: calls.append((app_id, data)) or True)
    keys.import_command(SimpleNamespace(app_id=None, replace=False))
    output = capsys.readouterr().out
    assert "Try again" in output and "Verify access" in output
    assert path.name not in output and "does-not-exist" not in output
    assert calls == [("7", path.read_bytes())]


@pytest.fixture
def discovery():
    pem = key()[1]
    calls = []
    responses = {
        "/app": (200, {"slug": "example", "id": 1}),
        "/repos/demo/project/installation": (
            200,
            {"app_id": 1, "id": 2, "account": {"login": "private"}, "permissions": ["other"]},
        ),
    }

    def github(req):
        calls.append((req.method, req.url.path))
        assert req.headers["authorization"].startswith("Bearer ey") and req.url.host == "api.github.com"
        status, data = responses[req.url.path]
        return httpx.Response(status, json=data)

    with httpx.Client(transport=httpx.MockTransport(github)) as client:
        yield Apps(lambda: json.dumps({1: pem}), client), calls, responses


def test_discovery_only_reads_the_requested_repository(discovery):
    apps, calls, responses = discovery
    for app_id in (None, True, 0, "abc", []):
        with pytest.raises(InvalidFields, match="numeric App ID"):
            apps.discover(app_id, "demo/project")
    with pytest.raises(InvalidFields):
        apps.discover(1, "../garbage")
    assert calls == []
    assert apps.discover(1, "demo/project") == dict(id=1, slug="example", installation=2)
    assert calls == [("GET", path) for path in responses]


@pytest.mark.parametrize(
    "endpoint,status,payload,hint",
    [
        ("/app", 401, {}, "gateway clock"),
        ("/app", 200, {"slug": "wrong", "id": 2}, "same GitHub App"),
        ("/app", 429, {}, "rate limit"),
        ("/repos/demo/project/installation", 404, {}, "Install App"),
        ("/repos/demo/project/installation", 403, {}, "organization approval"),
        ("/repos/demo/project/installation", 200, {"app_id": 1, "id": 4, "suspended_at": "today"}, "resume"),
        ("/repos/demo/project/installation", 200, {"app_id": 2, "id": 4}, "match this App"),
    ],
)
def test_discovery_failure_gives_a_next_step(discovery, endpoint, status, payload, hint):
    apps, calls, responses = discovery
    responses[endpoint] = (status, {**payload, "message": "arbitrary remote response"})
    with pytest.raises(Error, match=hint) as exc:
        apps.discover(1, "demo/project")
    assert calls[-1] == ("GET", endpoint)
    assert "arbitrary remote" not in str(exc.value)


@pytest.mark.parametrize("status", [404, 422])
def test_failed_exchange_leaves_installation_unverified(discovery, status):
    apps, calls, responses = discovery
    responses["/app/installations/1/access_tokens"] = (status, {})
    (report,) = apps.verify(Project.parse(project()))
    assert not report["ready"]
    checks = report["checks"]
    assert checks["app"]["status"] == "unknown"
    message = checks["app"]["message"]
    assert "unverified" in message and "Find installation" in message and "Verify access" in message
    assert {row["status"] for key, row in checks.items() if key != "app"} == {"blocked"}
    assert calls == [("GET", "/app"), ("POST", "/app/installations/1/access_tokens")]


@pytest.mark.parametrize(
    "status,expected", [(200, "present"), (404, "missing"), (403, "unknown"), (500, "unknown")]
)
def test_verify_distinguishes_label_from_access(status, expected):
    requests = []
    branches = [200]
    users = [200]

    def github(req):
        path = req.url.path
        requests.append(path)
        if path == "/users/operator":
            return httpx.Response(users[0], json=dict(login="operator", type="User"))
        if path == "/repos/demo/project/branches/main":
            return httpx.Response(branches[0], json={"name": "main"})
        if path == "/repos/demo/project/labels/umbrella":
            return httpx.Response(200, json={"name": "umbrella"})
        assert path == "/repos/demo/project/labels/ready to build"
        assert b"/labels/ready%20to%20build" in req.url.raw_path
        return httpx.Response(status, json={"name": "Ready to build"})

    cfg = Project.parse(project(label="ready to build"))
    with httpx.Client(transport=httpx.MockTransport(github)) as client:
        apps = Apps(client=client, clock=lambda: 1)
        apps._grant = lambda *a, **kwargs: (
            "fictional",
            {
                "contents": "write",
                "issues": "write",
                "pull_requests": "write",
                "checks": "read",
                "statuses": "read",
            },
        )
        (group,) = apps.verify(cfg)
        assert group["label_status"] == expected
        assert group["checks"]["app"]["status"] == group["checks"]["permissions"]["status"] == "ready"
        assert group["ready"] == (status == 200)
        assert len(requests) == 4
        users[0] = 404
        branches[0] = 404
        (group,) = apps.verify(cfg)
        assert not group["ready"]
        assert group["checks"]["operator"]["status"] == group["checks"]["branch"]["status"] == "missing"
        assert group["label_status"] == expected


@pytest.mark.parametrize(
    "route,action,name,value",
    [
        ("view", "detail", "card", []),
        ("view", "session", "run", {}),
        ("view", "stats", "step", -1.5),
        ("view", "stats", "step", False),
        ("view", "stats", "span", False),
        ("view", "activity", "before", {}),
        ("action", "profile", "role", "Reviewer"),
        ("action", "scheduler", "enabled", "no"),
        ("action", "card.accept", "delivery", "false"),
        ("action", "say", "session", 123),
        ("action", "resume", "require_scheduler", "false"),
        ("action", "memory", "expected", None),
    ],
)
def test_prevent_ambiguous_request_fields(browser, route, action, name, value):
    client, lab = browser
    result = client(
        "/" + route,
        json={"action": action, "build": api.LOADED_BUILD, "data": {"project": lab.project, name: value}},
    ).json()
    assert not result["ok"] and name in result["fields"]


def test_invalid_config_keys_do_not_echo_arbitrary_text(browser):
    client, _ = browser
    bad = "bad-key@example.com"
    cfg = project(workers={bad: {}})
    cfg[bad] = "private"
    result = client("/view", json=dict(action="template", data=dict(config=cfg))).json()
    assert bad not in json.dumps(result)
    assert "workers.[key]" in result["fields"] and "config" in result["fields"]


def test_published_api_examples_use_live_handlers(browser, tmp_path):
    client, lab = browser
    doc = Path(__file__).resolve().parents[1] / "docs" / "API.md"
    examples = [json.loads(s) for s in re.findall(r"```json\n(.*?)\n```", doc.read_text(), re.S)]
    preview, form, reply, help_request, intake = examples
    status = client("/status").json()
    assert status["projects"][0]["id"] == lab.project
    initial = client("/view", json={"action": "overview"}).json()["value"]
    assert len(client("/view", json=preview).json()["value"]) == 3
    template = client("/view", json=form).json()["value"]
    assert template["resources"] == [
        dict(type="github_repository", name="acme/widget", branch="main", app="default", identities={})
    ]
    request = {
        "action": "preview",
        "data": {"config": template, "pipeline": "develop", "state": "develop", "reply": json.dumps(reply)},
    }
    checked = client("/view", json=request).json()["value"]
    assert checked["destination"] == {"pipeline": "report"}
    assert "Choose one result" in checked["prompt"]
    assert json.loads(staff.handle(help_request, lambda: (lab.service, lab.profile)))["result"][
        "first_read"
    ] == dict(action="cards")
    assert client("/view", json={"action": "overview"}).json()["value"]["project"] == initial["project"]

    # Exercise the documented write on its own synthetic repository.
    widget = Lab(tmp_path / "widget", resources=template["resources"])
    widget.forge.open(intake["data"]["issue"])
    response = json.loads(staff.handle(intake, lambda: (widget.service, widget.profile)))
    assert response["ok"], response
    card = widget.board()[response["result"]]
    (source,) = card["waiting"]
    assert card["require_closed"] == [source]
    assert card["issue_dependencies"][source]["pulls"] == intake["data"]["merge_evidence"][source]


def test_restore_needs_only_a_backup_branch():
    src = {"name": "demo/config", "backup": "main"}
    assert BackupSource.parse(src)["backup"] == "main"
    with pytest.raises(InvalidFields, match="differ"):
        Backup.parse(src)
    with pytest.raises(InvalidFields, match="branch"):
        BackupSource.parse({**src, "backup": "broken branch"})


def test_documented_configuration_matches_the_project_template():
    docs = Path(__file__).resolve().parents[1] / "docs"
    reference = (docs / "CONFIGURATION.md").read_text()
    setup = (docs / "SETUP.md").read_text()
    example, merge, conditional, review, workers, operation = re.findall(
        r"```yaml\n(.*?)\n```", reference, re.S
    )
    two_apps = re.search(r"```yaml\n(.*?)\n```", setup, re.S)[1]
    workflow = documents.installed("workflow")
    parsed = documents.parse({"project": example, "workflow": workflow})
    assert parsed["label"] == "galere"
    assert parsed["version"] == 3
    assert parsed["pipelines"]["develop"]["states"]["develop"]["on"]["report"] == {"pipeline": "report"}
    assert parsed["pipelines"]["umbrella"]["states"]["review"]["step"] == "verify_goal"
    assert parsed["steps"]["verify_goal"]["worker"] == "Reviewer"
    assert parsed["umbrella_pipeline"] == "umbrella"
    assert parsed["schedules"]["plan"]["enabled"]
    assert parsed["schedules"]["plan"]["cron"] == "0 8 * * *"
    assert parsed["schedules"]["intake"]["cron"] == "*/10 * * * *"
    yaml = YAML(typ="safe", pure=True)
    public = yaml.load(example) | yaml.load(two_apps)
    public["resources"][0].update(yaml.load(merge))
    fragment = yaml.load(operation)
    template = yaml.load(workflow)
    template["prompt_templates"].update(yaml.load(conditional)["prompt_templates"])
    override = yaml.load(review)
    assert (
        prompt_templates.installed(
            override, "repair_review", repair="123", read_id="123", replaces="123"
        ).count("123")
        == 3
    )
    examples = yaml.load(workers)["workers"]
    assert set(examples) - set(template["workers"]) == {"Librarian"}
    template["workers"]["Librarian"] = examples.pop("Librarian")
    for name, changes in examples.items():
        template["workers"][name].update(changes)
    template["operations"].update(fragment["operations"])
    template["pipelines"]["develop"]["states"].update(fragment["pipelines"]["develop"]["states"])
    combined = Project.parse(documents.runtime(public, template))
    preview = protocol.preview(combined, {"pipeline": "develop", "state": "develop"})
    assert 'For automatic resumption include "quiet_host":{"max_busy_cpus":1,' in preview["prompt"]
    assert combined["workers"]["Developer"]["harness"] == "codex"
    assert combined["workers"]["Reviewer"]["harness"] == "copilot"
    local = combined["workers"]["Librarian"]
    assert local["harness"] == "ollama" and local["model"] == "qwen2.5-coder:7b"
    assert local["effort"] == "none" and not local["ollama_shell"]
    assert combined["resources"][0]["identities"]["Reviewer"] == "review"
    policy = combined["resources"][0]["merge"]
    assert policy["generators"]["galere-ui"][:2] == ["sh", "-ec"]
    assert len(policy["checks"]) == 1
    attributes = re.search(r"```gitattributes\n(.*?)\n```", reference, re.S)[1]
    assert (docs.parent / ".gitattributes").read_text().strip() == attributes
    assert combined["pipelines"]["develop"]["states"]["review"]["step"] == "inspect"
    for section, fields in (
        ("Project fields", (*documents.PROJECT, "version")),
        ("Workflow fields", (*documents.WORKFLOW, "version")),
        ("Installation settings", Settings.model_fields),
    ):
        text = reference.split("## " + section + "\n")[1].split("\n## ")[0]
        assert set(re.findall(r"^\| `(\w+)` \|", text, re.M)) == set(fields)


def test_plugin_update_rechecks_offer_and_preserves_project_data(browser, monkeypatch):
    from galere import activation
    from galere.projects import History

    client, lab = browser
    history = History(lab.store, lab.project)
    before = history.files(), history.files(templates=True), history.git("rev-parse", "HEAD")
    current, latest = "a" * 40, "b" * 40
    report = {
        "name": "galere",
        "class": "git",
        "current": current,
        "latest": latest,
        "update_available": True,
    }
    calls = []

    def hermes(store, *args, **kwargs):
        calls.append(args)
        assert store is lab.store
        if args == ("plugins", "check-updates", "--json"):
            rows = [{"name": "other", "reason": "private"}, report]
            return SimpleNamespace(returncode=0, stdout=json.dumps(rows))
        assert args == ("plugins", "update", "galere")
        return SimpleNamespace(returncode=0, stdout="private")

    monkeypatch.setattr(host, "hermes", hermes)
    revisions = iter((current, latest))
    monkeypatch.setattr(activation, "_commit", lambda: next(revisions))

    def send(action, **data):
        return client("/action", json=dict(action=action, data=data, build=api.LOADED_BUILD)).json()

    offer = dict(current=current, latest=latest)
    assert send("check_update") == {"ok": True, "value": dict(status="available", **offer)}
    assert not send("update_plugin", **offer, force=True)["ok"]
    report["latest"] = "c" * 40
    assert not send("update_plugin", **offer)["ok"]
    report["latest"] = latest
    with host.lock(lab.store.root / "update.lock"):
        assert not send("update_plugin", **offer)["ok"]
    assert send("update_plugin", **offer)["value"]["revision"] == latest
    assert calls == [("plugins", "check-updates", "--json")] * 4 + [("plugins", "update", "galere")]
    assert before == (history.files(), history.files(templates=True), history.git("rev-parse", "HEAD"))
    logs = lab.service.read("diagnostics", {})
    assert logs[0]["action"] == "update_plugin" and "private" not in json.dumps(logs)


def test_update_requires_current_default_profile(browser, monkeypatch):
    client, lab = browser
    monkeypatch.setattr(host, "hermes", lambda *a, **k: pytest.fail("unexpected CLI call"))
    for action in ("check_update", "update_plugin"):
        for build in (None, "old"):
            assert not client("/action", json=dict(action=action, build=build)).json()["ok"]
    monkeypatch.setattr(host, "installation", lambda: (lab.store, {"role": "Technician"}))
    for action in ("check_update", "update_plugin"):
        reply = api.webapp_rpc(dict(route="action", body=dict(action=action, build=api.LOADED_BUILD)))
        assert "default Hermes profile" in reply["error"]


@pytest.mark.parametrize(
    ("overrides", "status"),
    [
        ({"latest": "a" * 40, "update_available": False}, "current"),
        ({"latest": None, "reason": "pinned @ abc", "update_available": False}, "pinned"),
        ({"needs_fixing": "private"}, None),
        ({"reason": "private", "update_available": None}, None),
        ({"latest": "private"}, None),
        ({"name": "other"}, None),
    ],
)
def test_unavailable_plugin_updates_never_run_installer(browser, monkeypatch, overrides, status):
    client, _ = browser
    row = {
        "name": "galere",
        "class": "git",
        "current": "a" * 40,
        "latest": "b" * 40,
        "update_available": True,
    }
    row.update(overrides)

    def hermes(store, *args, **kwargs):
        assert args == ("plugins", "check-updates", "--json")
        return SimpleNamespace(returncode=0, stdout=json.dumps([row]))

    monkeypatch.setattr(host, "hermes", hermes)
    body = dict(action="check_update", build=api.LOADED_BUILD)
    reply = client("/action", json=body).json()
    assert "private" not in json.dumps(reply)
    if status:
        assert reply["value"]["status"] == status
    else:
        assert not reply["ok"]
    body.update(action="update_plugin", data=dict(current=row["current"], latest=row["latest"]))
    assert not client("/action", json=body).json()["ok"]


@pytest.mark.parametrize("failure", ["refused", "moved"])
def test_failed_update_does_not_confirm_or_repeat_install(browser, monkeypatch, failure):
    from unittest.mock import Mock

    from galere import activation, updates

    client, _ = browser
    data = {"current": "a" * 40, "latest": "b" * 40}
    monkeypatch.setattr(updates, "check", lambda store: dict(status="available", **data))
    monkeypatch.setattr(activation, "_commit", Mock(side_effect=[data["current"], "c" * 40]))
    cli = Mock(return_value=SimpleNamespace(returncode=int(failure == "refused"), stdout="private"))
    monkeypatch.setattr(host, "hermes", cli)
    body = dict(action="update_plugin", build=api.LOADED_BUILD, data=data)
    result = client("/action", json=body).json()
    assert not result["ok"] and "private" not in result["error"]
    assert cli.call_count == 1


@pytest.mark.parametrize("status", [404, 422, 201])
def test_configure_renders_owner_access_evidence_with_profile_guidance(
    tmp_path, discovery, monkeypatch, status
):
    from .test_cards import change
    from .test_forum import install_overrides, member, registered_error

    lab = Lab(tmp_path)
    manager = member(lab, "ProjectManager", lab.project).profile
    repair = member(lab, "RepairService").profile
    apps, _, responses = discovery
    responses["/app/installations/1/access_tokens"] = (
        status,
        dict(token="ey-fixture", repositories=[dict(full_name="demo/project")], permissions={}),
    )
    for path in (
        "/repos/demo/project/branches/main",
        "/users/operator",
        "/repos/demo/project/labels/changed",
        "/repos/demo/project/labels/umbrella",
    ):
        responses[path] = (404, {})
    monkeypatch.setattr(host, "hermes", lambda store, cmd, flag, key, **kw: owner.apply(store, key))
    monkeypatch.setattr("galere.service.Apps", lambda: apps)

    def policy(version):
        change(
            lab,
            lambda cfg: cfg["prompt_templates"].update(
                github_installation=version + " lookup", github_permission_gap=version + " grant"
            ),
        )
        install_overrides(lab, github_installation="Service lookup", github_permission_gap="Service grant")

    policy("Saved")
    lab.operator("forum.create", body="@ProjectManager check")
    lab.engine.deliver_forum()
    monkeypatch.setenv("GALERE_STAFF_RUN", lab.active("ProjectManager")["id"])
    policy("Live")
    current = lab.tool("configuration")
    draft = dict(current, config=dict(current["config"], label="changed"))
    for profile, version in ((manager, "Saved"), (manager, "Live"), (repair, "Service")):
        message = registered_error(lab, profile)("configure", project=lab.project, **draft)
        assert "demo/project" in message and "fixture" not in message
        if status == 201:
            assert "contents (write)" in message and message.endswith(version + " grant")
        else:
            assert f"GitHub returned {status}" in message and "unverified" in message
            assert message.endswith(version + " lookup") and "grant" not in message
        assert lab.tool("configuration") == current
        monkeypatch.delenv("GALERE_STAFF_RUN", raising=False)
