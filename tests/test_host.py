import json
from types import SimpleNamespace

import httpx
import pytest
import yaml

from galere import channel, host, runtime
from galere.github import Apps
from galere.manager import Manager
from galere.store import Error, Store

from .fake import ISSUE, Lab, project


def test_install_skips_plugin_settings():
    # Hermes offers the settings editor for any nonempty schema, even optional fields.
    manifest = yaml.safe_load((host.PACKAGE / "plugin.yaml").read_text())
    assert not manifest.get("config_schema")


def test_native_heartbeat_updates_replaces_and_removes(tmp_path, monkeypatch):
    s = Store(tmp_path / "plugin-data/galere")
    existing = set()
    serial = []

    def cli(store, *args, **kwargs):
        result = SimpleNamespace(stdout="", stderr="", returncode=0)
        if args[:2] == (host.PULSE, "--help"):
            result.stdout = "--run"
        elif args[:2] == ("cron", "create"):
            assert "--no-agent" in args and args[args.index("--catch-up") + 1] == "off"
            serial.append("job" + str(len(serial)))
            existing.add(serial[-1])
            result.stdout = "Created job: " + serial[-1]
        elif args[:2] == ("cron", "edit"):
            if args[2] not in existing:
                result.stderr = "Job not found: " + args[2]
                result.returncode = 1
            else:
                assert args[4] == "*/2 * * * *"
        elif args[:2] == ("cron", "resume"):
            assert args[2] in existing
        elif args[:2] == ("cron", "remove"):
            existing.remove(args[2])
        else:
            pytest.fail(str(args))
        return result

    monkeypatch.setattr(host, "hermes", cli)
    for minutes in (1, 2):
        host.scheduler(s, True, minutes)
        assert list(existing) == ["job0"]
    existing.clear()
    host.scheduler(s, True)
    assert list(existing) == ["job1"]
    host.scheduler(s, False)
    assert not existing
    path = tmp_path / "scripts/galere-pulse.py"
    assert not path.exists()
    path.write_text("# Unrelated script\n")
    with pytest.raises(Error, match="unrelated"):
        host.scheduler(s, True)
    assert path.read_text() == "# Unrelated script\n"


def test_scheduler_never_replaces_a_link(tmp_path):
    store = Store(tmp_path / "plugin-data/galere")
    path = tmp_path / "scripts/galere-pulse.py"
    path.parent.mkdir()
    target = tmp_path / "target"
    target.write_text(host.CRON)
    path.symlink_to(target)
    with pytest.raises(Error, match="unrelated"):
        host.scheduler(store, False)
    assert path.is_symlink() and target.read_text() == host.CRON


def test_incompatible_plugin_mode_refuses_activation(tmp_path, monkeypatch):
    s = Store(tmp_path / "plugin-data/galere")
    monkeypatch.setattr(host, "hermes", lambda *_a, **_k: SimpleNamespace(returncode=1, stdout=""))
    with pytest.raises(Error, match="isolation"):
        host.scheduler(s, True)
    assert not (tmp_path / "scripts/galere-pulse.py").exists()


def test_child_environment(tmp_path, monkeypatch):
    for k in (
        "GITHUB_TOKEN",
        "COPILOT_GITHUB_TOKEN",
        "COPILOT_PROVIDER_API_KEY",
        "GH_TOKEN",
        "GIT_CONFIG",
        "HERMES_YOLO",
        "HERMES_NON_INTERACTIVE",
        "HERMES_HOME",
        "GALERE_GITHUB_KEYS",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "BASH_ENV",
    ):
        monkeypatch.setenv(k, "never-forward")
    monkeypatch.setenv("COPILOT_HOME", str(tmp_path / "copilot-home"))
    assert host.environment(tmp_path)["COPILOT_HOME"] == str(tmp_path / "copilot-home")
    assert host.environment(tmp_path, worker=True)["COPILOT_HOME"] == str(tmp_path / "copilot-home")
    assert "never-forward" not in host.environment(tmp_path, worker=True).values()
    assert "never-forward" not in host.environment(tmp_path).values()
    assert host.environment(tmp_path)["HERMES_HOME"] == str(tmp_path)
    assert "HERMES_HOME" not in host.environment(tmp_path, worker=True)
    monkeypatch.setenv("HERMES_DISABLE_LAZY_INSTALLS", "yes")
    assert host.environment(tmp_path)["HERMES_DISABLE_LAZY_INSTALLS"] == "1"
    assert "HERMES_DISABLE_LAZY_INSTALLS" not in host.environment(tmp_path, worker=True)


def test_native_profile_waits_for_default_plugins_and_reports_a_real_timeout(tmp_path, monkeypatch):
    s = Store(tmp_path / "plugin-data/galere")

    def slow(args, **kw):
        assert args[3:5] == ["profile", "create"] and kw["timeout"] > 120
        raise host.subprocess.TimeoutExpired(args, kw["timeout"])

    monkeypatch.setattr(host.subprocess, "run", slow)
    with pytest.raises(Error, match=r"profile create did not finish in \d+ seconds"):
        host.provision(s, "RepairService")
    with s.transaction(read=True) as tx:
        assert not tx.all("SELECT * FROM profiles")


def test_asynchronous_supervision_respects_owner_stop(tmp_path):
    lab = Lab(
        tmp_path / "plugin-data/galere",
        schedules={"job": dict(agent="Architect", assignment="plan", cron="* * * * *")},
    )
    (tmp_path / "ESTOP").touch()
    with pytest.raises(Error, match="paused"):
        lab.operator("run", job="job")
    assert not lab.pending
    runtime.pulse(lab.store)
    assert not lab.service.read("overview", {})["pulse"]


def test_pulse_warns_running_projects_of_new_app_permissions(tmp_path, monkeypatch):
    primary = dict(type="github_repository", name="demo/project")
    secondary = dict(type="github_repository", name="demo/other", identities={"MergeQueue": "queue"})
    lab = Lab(tmp_path)
    other = lab.service.projects.create(
        project(
            name="Another project",
            resources=[primary, secondary],
            apps=dict(
                default=dict(id=1, installation=1, slug="example"),
                queue=dict(id=2, installation=2, slug="merge-bot"),
            ),
        ),
        paused=False,
    )
    lab.service.projects.create(project(name="Paused project"))
    with lab.store.transaction() as tx:
        tx.set_option("cron", {"enabled": True})
    full = dict(issues="write", contents="write", pull_requests="write", checks="read", statuses="read")
    before_ci = {k: v for k, v in full.items() if k not in {"checks", "statuses"}}
    grants = {(1, "project"): full, (1, "other"): full, (2, "other"): full}
    calls = []

    def exchange(req):
        assert req.method == "POST"
        _, _, _, installation, operation = req.url.path.split("/")
        assert operation == "access_tokens"
        (repo,) = json.loads(req.content)["repositories"]
        key = (int(installation), repo)
        calls.append(key)
        permissions = grants[key]
        if isinstance(permissions, int):
            return httpx.Response(permissions)
        result = dict(repositories=[{"full_name": "demo/" + repo}], token="fixture-grant")
        if permissions is not None:
            result["permissions"] = permissions
        return httpx.Response(201, json=result)

    monkeypatch.setattr(runtime.reassessment, "observe", lambda store: True)
    monkeypatch.setattr(runtime.profiles, "refresh_idle", lambda store: None)
    monkeypatch.setattr(runtime, "engine", lambda store: lab.engine)
    monkeypatch.setattr(runtime, "_codex_quota", lambda store: None)
    with httpx.Client(transport=httpx.MockTransport(exchange)) as client:
        apps = Apps(client=client)
        monkeypatch.setattr(
            apps, "_identity", lambda app, **kw: ("fixture", {1: "example", 2: "merge-bot"}[app])
        )
        monkeypatch.setattr(runtime, "Apps", lambda: apps)

        def notices():
            return lab.service.read("overview", {})["notices"]

        monkeypatch.setattr(runtime.activation, "LOADED_BUILD", "a" * 16)
        runtime.pulse(lab.store)
        assert sorted(calls) == sorted(grants) and not notices()

        monkeypatch.setattr(runtime.activation, "LOADED_BUILD", "b" * 16)
        grants.update({(1, "project"): before_ci, (1, "other"): 404, (2, "other"): None})
        lab.t = 60
        card = lab.service.operator(
            "card.create", dict(project=other, title="Unrelated task", links={"task": "work:unrelated"})
        )
        runtime.pulse(lab.store)
        assert lab.active("Developer")["card"] == card
        warnings = notices()
        assert len(warnings) == 2 and {n["project"] for n in warnings} == {lab.project, other}
        assert {n["title"] for n in warnings} == {
            "example needs checks (read), commit statuses (read) on demo/project."
        }
        assert len(calls) == 6

        lab.boot()
        lab.t += 60
        runtime.pulse(lab.store)
        assert notices() == warnings and len(calls) == 6

        lab.t += 300
        grants.update({(1, "project"): full, (1, "other"): full, (2, "other"): before_ci})
        runtime.pulse(lab.store)
        (warning,) = notices()
        assert warning["project"] == other
        assert warning["title"] == "merge-bot needs checks (read), commit statuses (read) on demo/other."
        assert sorted(calls[6:]) == sorted(grants)

        lab.t += 300
        grants[(2, "other")] = full
        runtime.pulse(lab.store)
        assert not notices() and calls[9:] == [(2, "other")]


def test_owner_manager_channel_scoped_and_closed(tmp_path):
    lab = Lab(tmp_path, schedules={"intake": dict(agent="GitHubManager", cron="* * * * *")})
    lab.forge.open()
    lab.t = 60
    lab.engine.tick()
    run = lab.active("GitHubManager")
    manager = Manager(lab.store, lab.project, lab.forge)

    def call(action, **data):
        return channel.call(lab.store, lab.project, action, data)

    with channel.serve(lab.store, run, manager):
        with pytest.raises(Error, match="Unknown"):
            call("scan")
        assert call("intake", issue=ISSUE)
        with pytest.raises(Error, match="Unknown"):
            call("propose")
        lab.operator("pause")
        with pytest.raises(Error, match="no longer active"):
            call("intake", issue=ISSUE)
    with pytest.raises(Error, match="schedule"):
        call("intake", issue=ISSUE)


def test_registered_project_staff_scope(tmp_path):
    lab = Lab(tmp_path)
    with lab.store.transaction() as tx:
        tx.execute("INSERT INTO profiles VALUES('manager','ProjectManager',?,1)", lab.project)
        pm = tx.one("SELECT * FROM profiles WHERE name='manager'")
    label_help = lab.service.staff(pm, "help", {})["actions"]["label"]
    assert "intake label" in label_help and "route" not in label_help
    doc = lab.service.staff(pm, "configuration", {})
    doc["config"]["slots"] = 2
    lab.service.staff(pm, "configure", doc)
    assert lab.tool("configuration")["config"]["slots"] == 2
    with pytest.raises(Error, match="another project"):
        lab.service.staff(pm, "cards", {"project": "other"})
    with pytest.raises(Error, match="no longer registered"):
        lab.service.staff({**pm, "role": "Technician"}, "health", {})
    with pytest.raises(Error, match="outside"):
        lab.service.staff(pm, "terminate", {})
    with pytest.raises(Error, match="outside"):
        lab.tool("configure", **doc)


def test_webapp_owner_command_one_use_and_scoped_credentials(tmp_path, monkeypatch):
    from galere import api, owner
    from galere.github import Apps

    lab = Lab(tmp_path)
    monkeypatch.setattr(host, "installation", lambda: (lab.store, lab.profile))
    requests = []

    def cli(store, cmd, flag, key, **kwargs):
        assert cmd == host.PULSE and flag == "--owner"
        requests.append(key)
        owner.apply(store, key)
        with pytest.raises(Error, match="expired"):
            owner.apply(store, key)

    monkeypatch.setattr(host, "hermes", cli)
    monkeypatch.setattr(Apps, "verify", lambda self, cfg: [cfg["operator"]])
    assert api.action({"build": api.LOADED_BUILD, "action": "verify", "data": {"project": lab.project}}) == {
        "ok": True,
        "value": ["operator"],
    }
    assert len(requests) == 1
    with pytest.raises(Error):
        owner.request(lab.store, "remove", {"project": lab.project})
    with lab.store.transaction(read=True) as tx:
        assert not tx.one("SELECT 1 FROM options WHERE name LIKE 'owner-%'")


@pytest.mark.parametrize("role", ["GitHubManager", "ProjectManager", "Technician", "RepairService"])
def test_staff_terminal_toolset(tmp_path, monkeypatch, role):
    from unittest.mock import Mock

    lab = Lab(tmp_path)
    project = lab.project if role.endswith("Manager") else ""
    if role != "GitHubManager":
        with lab.store.transaction() as tx:
            tx.execute("INSERT INTO profiles VALUES(?,?,?,1)", role.lower(), role, project)
    run = dict(
        id="reserved",
        worker=role,
        metrics={},
        project=project,
        context={
            "project": lab.tool("configuration")["config"],
            "base_prompts": lab.tool("configuration")["config"]["base_prompts"],
        }
        if project
        else {},
        config=dict(role=role, prompt="", cron_prompt="", model="", provider="", effort="high"),
    )
    monkeypatch.setattr(runtime.profiles, "before_turn", Mock())
    launch = Mock(return_value=Mock(returncode=0))
    monkeypatch.setattr(runtime.subprocess, "Popen", launch)
    output = Mock(return_value=({"exit_code": 0, "text": "done"}, b""))
    monkeypatch.setattr(runtime, "_staff_output", output)
    runtime._staff(lab.store, run, Mock(), lambda: None)
    args = launch.call_args.args[0]
    assert launch.call_args.kwargs["env"]["GALERE_STAFF_RUN"] == run["id"]
    assert set(args[args.index("--toolsets") + 1].split(",")) == {"galere", "memory", "terminal"}
    assert b"terminal" in output.call_args.args[1]
    if role == "RepairService":
        run["context"]["merge"] = {"case": {}}
        runtime._staff(lab.store, run, Mock(), lambda: None)
        args = launch.call_args.args[0]
        assert set(args[args.index("--toolsets") + 1].split(",")) == {"galere", "terminal"}


@pytest.mark.parametrize("forum", [False, True])
def test_manager_receives_turn_scoped_gh_commands_without_mandatory_rpc(tmp_path, monkeypatch, forum):
    from pathlib import Path
    from shlex import split

    lab = Lab(tmp_path, schedules={"intake": dict(agent="GitHubManager", cron="* * * * *")})
    lab.forge.open()
    folders = []
    reconciled = []
    reconcile = Manager.reconcile

    def observe(manager, check):
        reconciled.append((manager.project, check))
        return reconcile(manager, check)

    monkeypatch.setattr(Manager, "reconcile", observe)

    def chat(store, run, log, check, *, github_commands):
        command = github_commands["demo/project"]
        prompt = runtime.prompts.staff(run, github_commands=github_commands)
        assert command in prompt and "fixture-manager" not in prompt
        folder = Path(
            next(arg.split("=", 1)[1] for arg in split(command) if arg.startswith("GH_CONFIG_DIR="))
        )
        assert (folder / "hosts.yml").is_file()
        assert reconciled == ([] if forum else [(lab.project, check)])
        assert ("api --paginate" in prompt) == (not forum)
        folders.append(folder)
        return "Done"

    apps = SimpleNamespace(client=None, grants=lambda *_: {"demo/project": "fixture-manager"})
    monkeypatch.setattr(runtime, "GitHub", lambda *_: lab.forge)
    monkeypatch.setattr(runtime, "_staff", chat)
    monkeypatch.setattr(lab, "start", lambda run: runtime.supervise(lab.store, run["id"], apps=apps))
    if forum:
        lab.operator("forum.create", title="Question", body="@GitHubManager Check this issue.")
    else:
        lab.t = 60
    lab.engine.tick()
    assert len(folders) == 1 and not folders[0].exists()
    with lab.store.transaction(read=True) as tx:
        assert tx.one("SELECT error FROM completions")["error"] == ""


@pytest.mark.parametrize(
    "tokens,exit_code,expected",
    [
        (dict(total=48, input=40, output=8), 1, dict(tokens=48, input=40, output=8, token_status="complete")),
        (dict(input=40, output=8), 0, dict(tokens=48, input=40, output=8, token_status="complete")),
        (dict(total=51, input=40, output=8), 0, dict(tokens=51, input=40, output=8, token_status="complete")),
        (dict(total=0, input=40, output=8), 0, dict(tokens=0, input=40, output=8, token_status="unknown")),
        (dict(total=0, input=0, output=0), 0, dict(tokens=0, input=0, output=0, token_status="unknown")),
        (dict(input=40), 0, dict(input=40, token_status="partial")),
        (None, 0, dict(token_status="missing")),
    ],
)
def test_staff_usage_in_stats(tmp_path, monkeypatch, tokens, exit_code, expected):
    import json
    import os

    lab = Lab(tmp_path / "store")
    with lab.store.transaction() as tx:
        tx.execute("INSERT INTO profiles VALUES('tech','Technician','',1)")
    result = dict(type="result", exit_code=exit_code, text="done", error="failed")
    if tokens is not None:
        result["tokens"] = tokens
    cli = tmp_path / "hermes"
    cli.write_text(f"#!/bin/sh\ncat >/dev/null\necho '{json.dumps(result)}'\nexit {exit_code}\n")
    cli.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    monkeypatch.setattr(runtime.profiles, "before_turn", lambda *_: None)
    monkeypatch.setattr(lab, "start", lambda r: runtime.supervise(lab.store, r["id"], apps=object()))
    topic = lab.operator("forum.create", title="Question", body="@Technician Check this.")
    lab.engine.deliver_forum()
    if not exit_code:
        tech = dict(role="Technician", name="tech", project="", managed=1)
        lab.service.staff(tech, "forum.reply", dict(topic=topic, body="Done"))
    lab.engine.reconcile()
    lab.t += 1  # The Stats window excludes its ending instant.
    stats = lab.service.read("stats", {})
    (run,) = [row for row in stats["timeline"] if row["kind"] == "run"]
    assert run["state"] == ("failed" if exit_code else "finished")
    assert run["metrics"] == expected
    (group,) = stats["usage"]
    assert group["runs"] == 1 and group["tokens"] == expected.get("tokens")
    assert group["token_status"] == expected["token_status"]
