"""Prerequisites must be useful before a project exists and binding at connection time."""

import asyncio
import base64
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI

from galere import api, codex, copilot, github, host, keys, ollama, owner, prerequisites
from galere.config import InvalidFields
from galere.github import Apps
from galere.service import Service
from galere.store import Error, Store

from .fake import project, webapp_request
from .test_copilot import ACCESS, mixed
from .test_github import key, unpack


@pytest.fixture
def gateway(tmp_path, monkeypatch):
    store = Store(tmp_path / "plugin-data/galere")
    settings = SimpleNamespace(
        tools=dict.fromkeys(("git", "gh", "codex"), True),
        calls=[],
        secret="",
        installs={},
        permissions={"contents": "write", "issues": "write", "pull_requests": "write"},
        label_status=200,
        umbrella_status=200,
    )
    monkeypatch.setattr(host, "installation", lambda: (store, None))
    monkeypatch.setattr(host, "shutil", SimpleNamespace(which=settings.tools.get))
    monkeypatch.setattr(prerequisites, "_git", lambda store: None)
    monkeypatch.setattr(prerequisites, "_gh", lambda store: None)
    monkeypatch.setattr(
        codex,
        "check_access",
        lambda store: dict(
            model="fixture",
            models={"fixture": ["medium", "high"], "fast": ["low"]},
            access="dangerFullAccess",
            approval="never",
        ),
    )

    def github(request):
        path = request.url.path
        settings.calls.append((request.method, path))
        assert request.url.host == "api.github.com"
        if path.startswith("/app"):
            jwt = request.headers["Authorization"].removeprefix("Bearer ")
            app = int(json.loads(unpack(jwt)[1])["iss"])
            if path == "/app":
                if app not in settings.installs:
                    return httpx.Response(401, json={"message": "raw response must stay private"})
                return httpx.Response(200, json=dict(id=app, slug="example"))
            if path == "/app/installations":
                assert request.method == "GET" and request.url.params["per_page"] == "100"
                start = (int(request.url.params["page"]) - 1) * 100
                return httpx.Response(200, json=settings.installs[app][start : start + 100])
            assert path == "/app/installations/1/access_tokens" and request.method == "POST"
            assert json.loads(request.content) == {"repositories": ["project"]}
            return httpx.Response(
                201,
                json=dict(
                    token="private-grant",
                    repositories=[dict(full_name="demo/project")],
                    permissions=settings.permissions,
                ),
            )
        assert request.headers["Authorization"] == "Bearer private-grant"
        if path == "/repos/demo/project/branches/main":
            return httpx.Response(200, json={"name": "main"})
        if path == "/repos/demo/project/labels/umbrella":
            return httpx.Response(settings.umbrella_status, json={"name": "umbrella"})
        if path.startswith("/repos/demo/project/labels/"):
            return httpx.Response(settings.label_status, json={"name": path.split("/labels/")[1]})
        assert path == "/users/operator"
        return httpx.Response(200, json=dict(login="operator", type="User"))

    with httpx.Client(transport=httpx.MockTransport(github)) as client:
        service = Service(store, apps=Apps(lambda: settings.secret, client))
        settings.service = service
        settings.inspect = lambda **data: service.operator("check_prerequisites", data)
        yield settings


def install(app=1, **fields):
    return {
        "id": 1,
        "app_id": app,
        "suspended_at": None,
        "permissions": dict(contents="write", issues="write", pull_requests="write"),
        "account": {"login": "private-customer"},
        **fields,
    }


def test_overview_never_launches_probes_or_requests_tokens(gateway, monkeypatch):
    gateway.secret = json.dumps({"1": key()[1]})
    monkeypatch.setattr(codex, "check_access", lambda store: pytest.fail("unexpected probe"))
    for _ in range(3):
        overview = gateway.service.read("overview", {})
        assert overview["prerequisites"] == dict(gateway.tools, copilot=False, ollama=False)
    assert not gateway.calls


def test_preflight_is_read_only_and_one_good_app_is_enough(gateway):
    private = key()[1]
    gateway.secret = json.dumps(dict.fromkeys(["1", "2", "3"], private))
    gateway.installs[2] = [install(2, suspended_at="yesterday")] * 100 + [install(2)]
    result = gateway.inspect()
    assert result["ready"] and result["can_restore"]
    assert result["checks"]["github"] == dict(requirement="at_least_one", available=True, configured=True)
    assert "approval" not in result["checks"]
    assert result["apps"][1] == dict(id=2, slug="example", backup=True)
    assert result["apps"][2] == {"id": 3}
    assert [m for m, _ in gateway.calls] == ["GET"] * 4
    for secret in (private, "raw response", "private-customer", "private-grant"):
        assert secret not in json.dumps(result)
    gateway.calls.clear()
    result = gateway.inspect(app_id=2)
    assert result["checks"]["codex"]["configured"]
    assert len(gateway.calls) == 3
    assert not gateway.service.read("overview", {})["projects"]


@pytest.mark.parametrize("bad_id", [True, -1, None, 0, 1.3, 2**53, "2", "", []])
def test_bad_ids_never_select_a_key(gateway, bad_id):
    if bad_id is None:
        assert not gateway.inspect()["ready"]
    else:
        with pytest.raises(InvalidFields):
            gateway.inspect(app_id=bad_id)
    assert not gateway.calls


def test_unlabelled_key_cannot_be_overwritten_by_an_unrelated_import(gateway, monkeypatch):
    private = gateway.secret = key()[1]
    new = key()[1]

    def save(name, value, *, level):
        assert name == host.KEYS and level == "agent"
        gateway.secret = value

    credentials = SimpleNamespace(get=lambda name: gateway.secret, set=save)
    monkeypatch.setattr(host, "credential_store", lambda: credentials)
    for replace in (False, True):
        with pytest.raises(Error, match="App ID map"):
            keys.import_key("2", base64.b64decode(new), replace=replace)
        assert gateway.secret == private
    assert not gateway.inspect(app_id=1)["ready"]
    assert not gateway.calls


def test_read_failure_hides_the_provider_error_and_keeps_other_checks(gateway):
    def unavailable():
        raise RuntimeError("sensitive provider message")

    gateway.service.apps.secret = unavailable
    report = gateway.inspect()
    assert not report["ready"] and "sensitive" not in str(report)
    assert "secret settings" in report["checks"]["github"]["error"]
    assert report["checks"]["git"]["configured"]


@pytest.mark.parametrize(
    "value",
    [
        '{"x":"private-text"}',
        '{"1":',
        '{"1":null}',
        '{"1":"private-text"}',
        '{"9007199254740992":"private-text"}',
    ],
)
def test_malformed_key_settings_are_not_echoed(gateway, value):
    gateway.secret = value
    result = gateway.inspect()
    assert not result["ready"] and not result["can_restore"] and not gateway.calls
    assert result["checks"]["github"]["error"]
    assert "private-text" not in json.dumps(result)


def test_installed_is_distinct_from_configured_and_optional(gateway, monkeypatch):
    gateway.tools["gh"] = False

    def fail(_):
        raise Error("Storage is full.")

    monkeypatch.setattr(prerequisites, "_git", fail)
    monkeypatch.setattr(prerequisites, "_gh", lambda _: pytest.fail("missing executable"))
    monkeypatch.setattr(codex, "check_access", fail)
    checks = gateway.inspect()["checks"]
    assert checks["git"]["available"] and not checks["git"]["configured"]
    assert not checks["gh"]["available"] and not checks["gh"]["configured"]
    assert checks["codex"]["error"] == "Storage is full."
    assert not checks["github"]["available"]
    assert "hermes" not in checks
    with pytest.raises(Error, match="Storage is full"):
        gateway.service.operator("check_tools", {})


def test_missing_or_suspended_installation_and_backup_only_rights(gateway):
    gateway.secret = json.dumps({"1": key()[1]})
    for entries in ([], [install(suspended_at="yesterday")], [install(2)]):
        gateway.installs[1] = entries
        report = gateway.inspect()
        assert not report["ready"] and not report["can_restore"]
        assert report["checks"]["github"]["available"]
    gateway.installs[1] = [install(permissions={})]
    report = gateway.inspect()
    assert not report["ready"] and not report["can_restore"]
    assert "Contents read and write" in report["apps"][0]["backup_error"]
    assert "issues" not in report["apps"][0]["backup_error"]
    gateway.permissions = {"contents": "write"}
    gateway.installs[1] = [install(permissions=gateway.permissions)]
    report = gateway.inspect()
    assert not report["ready"] and report["can_restore"]
    assert "backup_error" not in report["apps"][0]
    assert "pull requests" in report["checks"]["github"]["error"]
    source = {"app": "default", "name": "demo/project"}
    with gateway.service.apps.backup(project(), source) as (url, auth):
        assert url == "https://github.com/demo/project.git"
        folder = Path(auth["GH_CONFIG_DIR"])
        assert "private-grant" in (folder / "hosts.yml").read_text()
    assert not folder.exists()
    with pytest.raises(InvalidFields, match="issues"):
        gateway.service.operator("create", {"config": project()})
    gateway.tools["codex"] = False
    assert not gateway.inspect()["can_restore"]


def test_connect_and_restore_recheck_even_if_browser_claims_ready(gateway):
    gateway.installs[1] = [install()]
    gateway.secret = json.dumps({"1": key()[1]})
    assert gateway.inspect()["ready"]
    data = {"config": project(), "ready": True, "can_restore": True}
    restore = {**data, "config": {**data["config"], "backup": {"name": "demo/project"}}}
    do = gateway.service.operator
    gateway.tools["git"] = False
    with pytest.raises(InvalidFields, match="Git needs attention") as failure:
        do("create", data)
    assert "prerequisites" in failure.value.fields
    with pytest.raises(InvalidFields, match="Git needs attention"):
        do("restore", restore)
    gateway.tools["git"] = True
    gateway.secret = ""
    with pytest.raises(Error, match="Import your GitHub App"):
        do("create", data)
    with pytest.raises(Error, match="Import your GitHub App"):
        do("restore", restore)
    gateway.secret = json.dumps({"1": key()[1]})
    assert "warning" not in do("verify", data)[0]
    gateway.permissions["contents"] = "read"
    with pytest.raises(Error, match="contents"):
        do("create", data)
    with pytest.raises(Error, match="Contents"):
        do("restore", restore)
    assert not gateway.service.read("overview", {})["projects"]
    gateway.permissions["contents"] = "write"
    p = do("create", data)
    project_row = gateway.service.read("overview", {"project": p})["project"]
    assert project_row["paused"]
    assert gateway.secret not in json.dumps(project_row)


def test_managed_profile_uses_owner_for_probes_and_create(gateway, monkeypatch):
    store = gateway.service.store
    monkeypatch.setattr(host, "installation", lambda: (store, {"role": "Technician"}))
    calls = []

    def use_owner(s, action, data):
        assert s is store and action in owner.OPERATOR
        calls.append(action)
        return "owner"

    monkeypatch.setattr(owner, "request", use_owner)
    app = FastAPI()
    app.include_router(api.router)
    for action in ["check_prerequisites", "check_tools", "create", "restore", "resume", "configure"]:
        response = asyncio.run(webapp_request(app, "/action", json={"action": action}))
        assert response.json() == {"ok": True, "value": "owner"} and calls[-1] == action


@pytest.mark.parametrize("name", ["git", "gh"])
def test_real_local_probe_is_isolated(name, tmp_path, monkeypatch):
    if not shutil.which(name):
        pytest.skip(f"requires {name}")
    store = Store(tmp_path / "data")
    home = tmp_path / "empty"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GITHUB_TOKEN", "must-not-use")
    monkeypatch.setenv("GH_TOKEN", "must-not-use")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "no-user-config"))
    before = set(store.root.iterdir())
    getattr(prerequisites, "_" + name)(store)
    assert set(store.root.iterdir()) == before
    assert not list(home.iterdir())


def test_gh_probe_keeps_cli_state_out_of_the_gateway_home(tmp_path, monkeypatch):
    store = Store(tmp_path / "data")
    binary = tmp_path / "gh"
    binary.write_text("""#!/bin/sh
set -e
mkdir -p "$HOME/.local/state/gh"
test -f "$GH_CONFIG_DIR/hosts.yml"
echo "password=galere-local-check"
""")
    binary.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + ":/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(tmp_path))
    before = set(store.root.iterdir())
    prerequisites._gh(store)
    assert not (tmp_path / ".local").exists()
    assert set(store.root.iterdir()) == before


def test_failed_probe_does_not_copy_program_output_or_credentials(gateway, monkeypatch):
    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "git", output="sensitive", stderr="also-sensitive")

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(Error, match="installation") as exc:
        prerequisites._command(gateway.service.store.root, {}, "git", "status")
    assert "sensitive" not in str(exc.value)


@pytest.mark.parametrize(
    ("sandbox", "policy"),
    [
        ({}, "never"),
        ({"type": "unrecognized"}, "never"),
        ({"type": "readOnly"}, "never"),
        ({"type": "workspaceWrite", "networkAccess": True}, "never"),
        ({"type": "externalSandbox", "networkAccess": "enabled"}, "never"),
        ({"type": "dangerFullAccess"}, "on-request"),
        ({"type": "dangerFullAccess"}, None),
    ],
)
def test_codex_reports_when_the_requested_session_was_not_granted(sandbox, policy):
    with pytest.raises(Error, match="managed policy"):
        codex._checked_access(
            {"model": "fixture", "sandbox": sandbox, "approvalPolicy": policy}, {"requiresOpenaiAuth": False}
        )


def test_codex_checks_sign_in_and_model_without_returning_account_details():
    bound = {"model": "fixture", "approvalPolicy": "never", "sandbox": {"type": "dangerFullAccess"}}
    for account in ({}, {"requiresOpenaiAuth": True, "account": None}):
        with pytest.raises(Error, match="codex login"):
            codex._checked_access(bound, account)
    for account in (
        {"account": {"type": "chatgpt", "email": "private@example.org"}},
        {"requiresOpenaiAuth": False, "account": None},
    ):
        assert codex._checked_access(bound, account) == dict(
            model="fixture", access="dangerFullAccess", approval="never"
        )
    with pytest.raises(Error, match="default model"):
        codex._checked_access({**bound, "model": ""}, {"requiresOpenaiAuth": False})


def test_codex_check_has_a_deadline_and_cleans_up(tmp_path, monkeypatch):
    folder = Store(tmp_path / "data")
    binary = tmp_path / "codex"
    binary.write_text("#!/bin/sh\nwhile read -r line; do :; done\n")
    binary.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    before = set(folder.root.iterdir())
    # Advance only the probe's clock, leaving subprocess shutdown deadlines alone.
    ticks = iter([10, 10, 26])
    monkeypatch.setattr(codex, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    with pytest.raises(Error, match="took too long"):
        codex.check_access(folder)
    assert set(folder.root.iterdir()) == before


@pytest.mark.parametrize(
    "reply", ["exit 2", """echo '{"id":1,"error":{"message":"private configuration"}}'"""]
)
def test_failed_codex_probe_explains_recovery_without_a_session_log(tmp_path, monkeypatch, reply):
    store = Store(tmp_path / "data")
    binary = tmp_path / "codex"
    binary.write_text("#!/bin/sh\nread -r line\n" + reply + "\n")
    binary.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(Error, match="Update Codex CLI") as exc:
        codex.check_access(store)
    assert "private" not in str(exc.value) and "session log" not in str(exc.value)


def test_codex_probe_explains_session_refusal_without_echoing_policy_details(tmp_path, monkeypatch):
    store = Store(tmp_path / "data")
    binary = tmp_path / "codex"
    binary.write_text("""#!/bin/sh
read -r line
echo '{"id":1,"result":{}}'
read -r line
read -r line
echo '{"id":2,"error":{"message":"private policy details"}}'
""")
    binary.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(Error, match="managed policy") as exc:
        codex.check_access(store)
    assert "private" not in str(exc.value)


def test_github_requests_share_the_remaining_owner_budget(gateway, monkeypatch):
    gateway.secret = json.dumps({"1": key()[1]})
    now = [0.0]
    clock = SimpleNamespace(monotonic=lambda: now[0])
    monkeypatch.setattr(prerequisites, "time", clock)
    monkeypatch.setattr(github, "time", clock)

    def slow_tools(_):
        now[0] += 70
        return {}, {}

    monkeypatch.setattr(prerequisites, "tools", slow_tools)

    def verify_timeout(request):
        assert request.extensions["timeout"]["read"] == 5
        now[0] += 6
        return httpx.Response(200, json=dict(id=1, slug="demo"))

    with httpx.Client(transport=httpx.MockTransport(verify_timeout)) as client:
        gateway.service.apps.client = client
        report = gateway.inspect()
    assert not report["ready"] and "timed out" in report["checks"]["github"]["error"]


@pytest.mark.parametrize("http_status,outcome", [(404, "missing"), (403, "unknown"), (500, "unknown")])
def test_intake_label_is_a_gate_for_connection_updates_and_resuming(
    gateway, http_status, outcome, monkeypatch
):
    monkeypatch.setattr("galere.service.Service", lambda store: gateway.service)
    gateway.installs[1] = [install()]
    gateway.secret = json.dumps({"1": key()[1]})
    call = gateway.service.operator
    data = {"config": project(), "check_label": False, "ready": True}
    assert call("verify", data)[0]["ready"]
    gateway.label_status = http_status
    report = call("verify", data)
    assert report[0]["label_status"] == outcome and not report[0]["ready"]
    assert report[0]["checks"]["app"]["status"] == "ready"
    assert "private-grant" not in json.dumps(report)
    with pytest.raises(InvalidFields) as rejected:
        call("create", data)
    assert rejected.value.checks == report and "label" in rejected.value.fields
    assert not gateway.service.read("overview", {})["projects"]
    gateway.label_status = 200
    project_id = call("create", data)
    saved = gateway.service.read("overview", {})["project"]
    request = dict(project=project_id, revision=saved["revision"])
    gateway.label_status = http_status
    failed = api.action({"action": "resume", "data": {**request, "ready": True, "check_label": False}})
    assert not failed["ok"] and failed["checks"] == report
    assert gateway.service.read("overview", {})["project"]["paused"]
    gateway.label_status = 200
    assert call("resume", request)
    gateway.label_status = http_status
    with pytest.raises(InvalidFields) as rejected:
        call("configure", {**request, "config": project(label="another")})
    assert "label" in rejected.value.fields
    row = gateway.service.read("overview", {})["project"]
    assert not row["paused"] and row["revision"] == saved["revision"]
    assert row["config"]["label"] == "build"
    # Losing a label should not prevent editing unrelated Worker settings.
    call("configure", {**request, "config": project(instructions="new instructions")})


@pytest.mark.parametrize("http_status,outcome", [(404, "missing"), (403, "unknown")])
def test_umbrella_label_required_even_when_intake_ready(gateway, http_status, outcome):
    gateway.installs[1] = [install()]
    gateway.secret = json.dumps({"1": key()[1]})
    call = gateway.service.operator
    data = {"config": project()}
    gateway.umbrella_status = http_status
    report = call("verify", data)
    assert not report[0]["ready"] and report[0]["checks"]["label"]["status"] == "ready"
    assert report[0]["checks"]["umbrella"]["status"] == outcome
    with pytest.raises(InvalidFields) as rejected:
        call("create", data)
    assert "umbrella" in rejected.value.fields
    gateway.umbrella_status = 200
    pid = call("create", data)
    gateway.umbrella_status = http_status
    with pytest.raises(InvalidFields):
        call("resume", {"project": pid})
    assert gateway.service.read("overview", {})["project"]["paused"]


def test_startup_guards_the_approved_scheduler_scope(gateway):
    gateway.installs[1] = [install()]
    gateway.secret = json.dumps({"1": key()[1]})
    service = gateway.service
    pid = service.operator("create", {"config": project()})
    revision = service.read("overview", {})["project"]["revision"]
    expected = dict(project=pid, revision=revision, enabled=False, affected=[])
    assert service.operator("check_start", expected)
    other = service.projects.create(project(name="Other project"), paused=False)
    with pytest.raises(Error, match="changed"):
        service.operator("check_start", expected)
    expected["affected"].append(other)
    assert service.operator("check_start", expected)
    with pytest.raises(Error, match="scheduler was disabled"):
        service.operator("resume", dict(project=pid, revision=revision, require_scheduler=True))
    with service.store.transaction() as tx:
        assert tx.project(pid)["paused"]
        tx.set_option("cron", {"enabled": True})
    with pytest.raises(Error, match="changed"):
        service.operator("check_start", expected)
    assert service.operator("check_start", {**expected, "enabled": True})
    assert service.operator("resume", dict(project=pid, revision=revision, require_scheduler=True))


def test_resume_cannot_start_a_different_revision(gateway, monkeypatch):
    gateway.installs[1] = [install()]
    gateway.secret = json.dumps({"1": key()[1]})
    service = gateway.service
    project_id = service.operator("create", {"config": project()})
    saved = service.read("overview", {})["project"]
    verify = service.apps.verify

    def change_during_check(cfg):
        report = verify(cfg)
        service.projects.save(project_id, {**cfg, "instructions": "concurrent edit"}, saved["revision"])
        return report

    monkeypatch.setattr(service.apps, "verify", change_during_check)
    request = dict(project=project_id, revision=saved["revision"])
    with pytest.raises(Error, match="changed"):
        service.operator("resume", request)
    with pytest.raises(Error, match="changed"):
        service.operator("resume", request)
    assert service.read("overview", {})["project"]["paused"]


@pytest.fixture
def both(gateway, monkeypatch):
    gateway.installs[1] = [install()]
    gateway.secret = json.dumps({"1": key()[1]})
    gateway.tools["copilot"] = True
    gateway.versions = {
        "codex": b"codex-cli 0.180.0\n",
        "ollama": "0.40.25",
        "copilot": b"GitHub Copilot CLI 1.0.129.\nRun 'copilot update' to check for updates.\n",
    }

    def version(folder, env, name, *args):
        assert args == (("--no-auto-update", "--version") if name == "copilot" else ("--version",))
        assert name != "ollama", "HTTP model lists must not require the Ollama CLI"
        return gateway.versions[name]

    monkeypatch.setattr(prerequisites, "_command", version)
    monkeypatch.setattr(copilot, "check_access", lambda _: ACCESS)
    return gateway


@pytest.mark.parametrize(
    "name,adapter,changed",
    [
        ("codex", codex, b"codex-cli 0.181.0"),
        ("copilot", copilot, b"GitHub Copilot CLI 1.0.128."),
        ("ollama", ollama, "0.40.26"),
    ],
)
def test_worker_catalog_is_shared_by_version_and_only_refreshes_on_request(
    both, monkeypatch, name, adapter, changed
):
    service = both.service
    both.tools["curl"] = True
    monkeypatch.setattr(ollama, "service_version", lambda _: both.versions["ollama"])
    local = dict(model="local:7b", models={"local:7b": []}, backend="http")
    monkeypatch.setattr(ollama, "check_access", lambda _: local)
    request = {"harness": name}
    with pytest.raises(InvalidFields, match="codex, copilot or ollama"):
        service.read("worker_models", {"harness": ["codex"]})
    both.inspect()
    saved = {}
    for tool in both.versions:
        assert service.read("worker_models", {"harness": tool}) is None
        result = service.operator("check_tools", {"harness": tool})
        saved[tool] = {k: result[k] for k in ("model", "models")}
    reopened = Service(Store(service.store.root))

    def fail(_):
        raise Error("Unavailable")

    monkeypatch.setattr(adapter, "check_access", fail)
    with pytest.raises(InvalidFields, match="Unavailable"):
        service.operator("check_tools", request)
    assert reopened.read("worker_models", request) == saved.pop(name)
    updated = dict(model="new:7b", models={"new:7b": []})
    monkeypatch.setattr(adapter, "check_access", lambda _: updated)
    service.operator("check_tools", request)
    assert reopened.read("worker_models", request) == updated

    previous = both.versions[name]
    both.versions[name] = changed
    assert reopened.read("worker_models", request) is None
    both.versions[name] = previous
    assert service.read("worker_models", request) is None
    for tool, catalog in saved.items():
        assert service.read("worker_models", {"harness": tool}) == catalog


def test_ollama_cpu_list_uses_client_version_only_with_offline_runner(both, monkeypatch):
    store = both.service.store
    monkeypatch.setattr(ollama, "_call", lambda *args: (7, b"", b"000"))
    assert prerequisites._harness_version(store, "ollama") is None
    runner = host.home(store) / "bin/galere-ollama-cpu"
    runner.parent.mkdir()
    runner.touch(mode=0o700)
    assert prerequisites._harness_version(store, "ollama", "http") is None

    def version(folder, env, name, *args):
        assert name == "ollama" and args == ("--version",)
        assert env["OLLAMA_HOST"] == ollama.URL and env["HOME"] == folder
        assert set(env) == {"PATH", "LC_ALL", "HOME", "OLLAMA_HOST"}
        return (
            b"Warning: could not connect to a running Ollama instance\nWarning: client version is 0.40.25\n"
        )

    monkeypatch.setattr(prerequisites, "_command", version)
    assert prerequisites._harness_version(store, "ollama", "cpu") == "cpu:0.40.25"


def test_unknown_version_never_reuses_a_catalog_or_prevents_live_load(both, monkeypatch):
    request = {"harness": "copilot"}
    service = both.service
    service.operator("check_tools", request)
    both.versions["copilot"] = b"version unavailable"
    assert service.read("worker_models", request) is None

    def missing(*args):
        raise Error("Could not run copilot")

    monkeypatch.setattr(prerequisites, "_command", missing)
    assert service.operator("check_tools", request) == ACCESS
    assert service.read("worker_models", request) is None


def test_setup_either_cli_and_explicit_team_choices(both, monkeypatch):
    do = both.service.operator
    report = both.inspect()
    assert report["ready"] and report["can_restore"]
    assert {key for key, row in report["checks"].items() if row.get("group") == "coding"} == {
        "codex",
        "copilot",
        "ollama",
    }
    assert set(report["starter_workers"]) == set(mixed())
    assert do("check_tools", {"harness": "copilot"}) == ACCESS
    with pytest.raises(Error, match="codex, copilot or ollama"):
        do("check_tools", {"harness": "custom"})
    first = do("create", {"config": project()})
    with both.service.store.transaction(read=True) as tx:
        assert all(w["harness"] == "codex" for w in tx.project(first)["config"]["workers"].values())

    def unavailable(store):
        raise Error("Sign in first.")

    monkeypatch.setattr(codex, "check_access", unavailable)
    assert both.inspect()["ready"]
    pid = do("create", {"config": project(name="Copilot only")})
    both.tools["codex"] = False
    assert both.inspect()["ready"]
    assert do("check_tools", {"project": pid}) == ACCESS
    with both.service.store.transaction(read=True) as tx:
        assert all(w["harness"] == "copilot" for w in tx.project(pid)["config"]["workers"].values())
    assert do("resume", {"project": pid})
    with pytest.raises(InvalidFields, match="Codex CLI"):
        do("resume", {"project": first})
    with pytest.raises(InvalidFields, match="Codex CLI"):
        do("create", {"config": project(name="No fallback", workers=mixed())})
    monkeypatch.setattr(copilot, "check_access", unavailable)
    assert not both.inspect()["ready"] and not both.inspect()["can_restore"]
    with pytest.raises(InvalidFields, match="Set up Codex, Copilot or Ollama"):
        do("create", {"config": project()})


def test_mixed_project_start_requires_both_and_captured_harness(both, monkeypatch):
    do = both.service.operator
    pid = do("create", {"config": project(workers=mixed())})
    assert set(do("check_tools", {"project": pid})["harnesses"]) == {"codex", "copilot"}
    both.tools["copilot"] = False
    assert both.inspect()["ready"]
    for action in ("resume", "check_tools"):
        with pytest.raises(InvalidFields, match="Copilot CLI needs attention for Reviewer"):
            do(action, {"project": pid})
    who = mixed()["Reviewer"]
    captured = [{"workers": {"Reviewer": who}}]
    monkeypatch.setattr(both.service, "captured", lambda _: captured)
    cfg = mixed()
    cfg["Reviewer"].update(harness="codex", model="")
    other = do("create", {"config": project(name="Now Codex", workers=cfg)})
    with pytest.raises(InvalidFields, match="including started cards"):
        do("check_tools", {"project": other})
    captured.clear()
    monkeypatch.setattr(copilot, "check_access", lambda _: pytest.fail("unselected CLI probed"))
    both.tools["copilot"] = True
    assert do("check_tools", {"project": other})["model"] == "fixture"


def test_legacy_merge_configuration_does_not_probe_its_model(both, monkeypatch):
    legacy = {"workers": {"Integrator": {"role": "Merger", "harness": "ollama"}}}
    both.tools["ollama"] = True
    monkeypatch.setattr(ollama, "check_access", lambda _: pytest.fail("Legacy Merger probed"))
    cfg = {
        "workers": {
            **legacy["workers"],
            "Developer": {"role": "Developer", "harness": "codex", "model": "", "effort": "high"},
        }
    }
    assert set(prerequisites.require_tools(both.service.store, cfg, captured=[legacy])) == {"codex"}


def test_reject_unavailable_copilot_model_or_effort_at_creation(both):
    workers = mixed()
    workers["Reviewer"]["model"] = "unknown"
    with pytest.raises(InvalidFields, match="Reviewer .* unavailable"):
        both.service.operator("create", {"config": project(workers=workers)})
    workers["Reviewer"].update(model="gpt-5.4", effort="max")
    with pytest.raises(InvalidFields, match="supported level"):
        both.service.operator("create", {"config": project(workers=workers)})
    assert not both.service.read("overview", {})["projects"]


def test_active_project_does_not_dispatch_an_unavailable_new_tool(both, monkeypatch):
    service = both.service
    pid = service.operator("create", {"config": project()})
    saved = service.read("overview", {})["project"]
    service.projects.pause(pid, False)
    update = dict(project=pid, config=project(workers=mixed()), revision=saved["revision"])
    both.tools["copilot"] = False
    monkeypatch.setattr(codex, "check_access", lambda _: pytest.fail("unchanged tool probed"))
    with pytest.raises(InvalidFields, match="Copilot CLI needs attention for Reviewer"):
        service.operator("configure", update)
    assert service.read("overview", {})["project"]["revision"] == saved["revision"]
    both.tools["copilot"] = True
    service.operator("configure", update)
    saved = service.read("overview", {})["project"]
    assert saved["config"]["workers"]["Reviewer"]["harness"] == "copilot"
    update["revision"] = saved["revision"]
    update["config"]["workers"]["Reviewer"]["model"] = "missing"
    with pytest.raises(InvalidFields, match="Copilot model missing"):
        service.operator("configure", update)
    # A paused project can prepare the workflow before installation. It will
    # still undergo the full check at start.
    service.projects.pause(pid, True)
    service.operator("configure", update)
    with pytest.raises(InvalidFields, match="Copilot model missing"):
        with monkeypatch.context() as context:
            context.setattr(
                codex,
                "check_access",
                lambda _: dict(model="fixture", models={"fixture": ["high"]}, approval="never"),
            )
            service.operator("resume", {"project": pid})


def test_codex_catalog_checks_explicit_models_efforts_and_started_cards(both, monkeypatch):
    service = both.service
    do = service.operator
    catalog = do("check_tools", {"harness": "codex"})
    assert catalog["model"] == "fixture" and catalog["models"]["fast"] == ["low"]
    workers = mixed()
    dev = workers["Developer"]
    dev["model"] = "missing"
    with pytest.raises(InvalidFields, match="Developer .* Codex model missing is unavailable"):
        do("create", {"config": project(workers=workers)})
    dev["model"] = "fast"
    with pytest.raises(InvalidFields, match="Codex model fast supports .*low"):
        do("create", {"config": project(workers=workers)})
    dev["effort"] = "low"
    pid = do("create", {"config": project(workers=workers)})
    assert do("check_tools", {"project": pid})["harnesses"]["codex"] == catalog
    saved = {"workers": {"Developer": dict(dev, model="retired")}}
    monkeypatch.setattr(service, "captured", lambda _: [saved])
    with pytest.raises(InvalidFields, match="Codex model retired .*Started cards"):
        do("resume", {"project": pid})


def test_codex_model_edits_checked_when_active_or_at_start(both):
    service = both.service
    do = service.operator
    pid = do("create", {"config": project()})
    saved = service.read("overview", {})["project"]
    service.projects.pause(pid, False)
    update = dict(project=pid, config=saved["config"], revision=saved["revision"])
    dev = update["config"]["workers"]["Developer"]
    dev["model"] = "missing"
    with pytest.raises(InvalidFields, match="Codex model missing"):
        do("configure", update)
    dev.update(model="fast", effort="low")
    update["revision"] = do("configure", update)
    dev["effort"] = "high"
    with pytest.raises(InvalidFields, match="Codex model fast supports"):
        do("configure", update)
    assert service.read("overview", {})["project"]["revision"] == update["revision"]
    service.projects.pause(pid, True)
    do("configure", update)
    with pytest.raises(InvalidFields, match="Codex model fast supports"):
        do("resume", {"project": pid})


def test_ollama_setup_and_resume_with_curl_without_ollama_cli(both, monkeypatch):
    both.tools.update(codex=False, copilot=False, curl=True)
    models = [{"name": "local:7b"}, {"name": "other:cloud"}, {"name": "alias:1", "remote_host": "remote"}]

    version = "0.40.25"
    calls = []

    def discover(args, data, check, timeout):
        assert args[:2] == ["curl", "--disable"] and not data
        assert "--location" not in args and args[args.index("--noproxy") + 1] == "*"
        calls.append(args[-1])
        if args[-1] == "http://127.0.0.1:11434/api/version":
            return 0, json.dumps({"version": version}).encode(), b"200"
        assert args[-1] == "http://127.0.0.1:11434/api/tags"
        return 0, json.dumps({"models": models}).encode(), b"200"

    monkeypatch.setattr(ollama, "_call", discover)
    report = both.inspect()
    assert report["ready"] and report["checks"]["ollama"]["model"] == "local:7b"
    do = both.service.operator
    access = dict(model="local:7b", models={"local:7b": []}, access="local", approval="never", backend="http")
    request = {"harness": "ollama"}
    assert do("check_tools", request) == access
    reopened = Service(Store(both.service.store.root))
    calls.clear()
    assert reopened.read("worker_models", request) == dict(model="local:7b", models={"local:7b": []})
    assert calls == [ollama.URL + "/api/version"]
    models.append({"name": "new:3b"})
    refreshed = do("check_tools", request)
    assert refreshed["models"] == {"local:7b": [], "new:3b": []}
    assert reopened.read("worker_models", request)["models"] == refreshed["models"]
    assert calls.count(ollama.URL + "/api/tags") == 1
    version = "0.40.26"
    assert reopened.read("worker_models", request) is None
    version = "0.40.25"
    assert reopened.read("worker_models", request) is None
    models.pop()
    pid = do("create", {"config": project(name="Local")})
    assert do("check_tools", {"project": pid}) == access
    with both.service.store.transaction(read=True) as tx:
        team = tx.project(pid)["config"]["workers"]
        assert all(w["harness"] == "ollama" and w["effort"] == "none" for w in team.values())
        assert not any(w.get("ollama_shell") for w in team.values())
    local = models.pop(0)
    with pytest.raises(InvalidFields, match="Ollama needs attention for .*No local chat model"):
        do("resume", {"project": pid})
    models.append(local)
    assert do("resume", {"project": pid})


@pytest.mark.parametrize(
    "reply", [(0, b'{"version":"invalid"}', b"200"), (0, b"{}", b"404"), (7, b"", b"000")]
)
def test_unverified_ollama_version_allows_live_tags_but_clears_saved_list(both, monkeypatch, reply):
    both.tools["curl"] = True
    request = {"harness": "ollama"}
    version = (0, b'{"version":"0.40.25"}', b"200")

    def discover(args, *rest):
        if args[-1] == ollama.URL + "/api/version":
            return version
        assert args[-1] == ollama.URL + "/api/tags"
        return 0, b'{"models":[{"name":"local:7b"}]}', b"200"

    monkeypatch.setattr(ollama, "_call", discover)
    both.service.operator("check_tools", request)
    assert both.service.read("worker_models", request)["model"] == "local:7b"
    version = reply
    assert both.service.read("worker_models", request) is None
    assert both.service.operator("check_tools", request)["model"] == "local:7b"
    assert both.service.read("worker_models", request) is None


def test_ollama_unreachable_without_helper(both, monkeypatch):
    both.tools.update(codex=False, copilot=False, curl=True)
    monkeypatch.setattr(ollama, "_call", lambda *args: (7, b"", b"000"))
    report = both.inspect()
    row = report["checks"]["ollama"]
    assert not report["ready"] and row["available"] and not row["configured"]
    assert "Cannot reach local Ollama" in row["error"]
    with pytest.raises(InvalidFields, match="Ollama needs attention.*Cannot reach local Ollama"):
        both.service.operator("check_tools", {"harness": "ollama"})


def test_ollama_cli_alone_cannot_replace_curl(gateway, monkeypatch):
    gateway.tools["ollama"] = True
    monkeypatch.setattr(ollama, "check_access", lambda _: pytest.fail("curl missing"))
    monkeypatch.setattr(ollama, "service_version", lambda _: pytest.fail("curl missing"))
    row = gateway.inspect()["checks"]["ollama"]
    assert not row["available"] and not row["configured"]
    assert "Install curl" in row["error"]
    with pytest.raises(InvalidFields, match="Ollama needs attention.*Install curl"):
        gateway.service.operator("check_tools", {"harness": "ollama"})
