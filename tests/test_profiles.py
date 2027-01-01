"""Exercise profile-specific upgrade behavior with no live Hermes home."""

import json
import sys
import time
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from galere import VERSION, activation, diagnostics, host, profiles, runtime, staff_models
from galere.config import settings
from galere.service import Service
from galere.store import Error, Store

from .fake import project as project_config
from .fake import resolve_reasoning

BUILD = activation.LOADED_BUILD
OLD = "f" * 16


@pytest.fixture
def managed(tmp_path, monkeypatch):
    store = Store(tmp_path / "plugin-data" / "galere")
    monkeypatch.setattr(host, "installation", lambda: (store, None))
    reload = Mock(return_value=True)
    monkeypatch.setattr(profiles, "_reload", reload)
    roles = {}
    for role, project in (("RepairService", ""), ("GitHubManager", "a" * 20)):
        name = "galere-gm-example" if project else "galere-repair"
        directory = tmp_path / "profiles" / name
        (directory / "plugins").mkdir(parents=True)
        (directory / "plugins/galere").symlink_to(host.PACKAGE, target_is_directory=True)
        with store.transaction() as tx:
            tx.execute("INSERT INTO profiles VALUES(?,?,?,1)", name, role, project)
            if project:
                tx.set_option("profile-suffix-" + project, "example")
            tx.set_option("profile-build-" + name, OLD)
            roles[role] = tx.one("SELECT * FROM profiles WHERE name=?", name)
    return store, reload, roles["RepairService"], roles["GitHubManager"]


@pytest.fixture
def setup_profiles(tmp_path, monkeypatch):
    def hermes(store, *args, **kwargs):
        if args[:2] == ("profile", "create"):
            (tmp_path / "profiles" / args[2]).mkdir(parents=True)

    monkeypatch.setattr(host, "hermes", Mock(side_effect=hermes))
    monkeypatch.setattr(host, "configure_profile", Mock())
    return Service(Store(tmp_path / "plugin-data/galere"))


def test_manager_names_survive_rename_refresh_and_removal(setup_profiles, monkeypatch):
    app = setup_profiles
    pid = app.projects.create(project_config(name="Galère / Tools"))
    gm = app.operator("profile", dict(project=pid, role="GitHubManager"))
    assert gm == "galere-gm-galere-tools"
    with app.store.transaction() as tx:
        saved = tx.project(pid)
        tx.set_option("profile-build-" + gm, OLD)
    saved["config"]["name"] = "Renamed"
    app.projects.save(pid, saved["config"], saved["revision"])
    assert host.provision(app.store, "GitHubManager", pid) == gm
    pm = host.provision(app.store, "ProjectManager", pid)
    assert pm == "galere-pm-galere-tools"
    reload = Mock(return_value=True)
    monkeypatch.setattr(profiles, "_reload", reload)
    profiles.refresh_idle(app.store)
    assert reload.call_count == 1 and reload.call_args.args[1].name == gm
    host.unregister(app.store, pid)
    for name in (gm, pm):
        host.hermes.assert_any_call(app.store, "profile", "delete", name, "-y")
    with app.store.transaction(read=True) as tx:
        assert not tx.all("SELECT * FROM profiles")


def test_matching_project_names_keep_separate_manager_pairs(setup_profiles):
    app = setup_profiles
    first = app.projects.create(project_config(name="My Tools"))
    second = app.projects.create(project_config(name="My.Tools"))
    assert host.provision(app.store, "ProjectManager", first) == "galere-pm-my-tools"
    assert host.provision(app.store, "GitHubManager", second) == "galere-gm-my-tools-2"
    assert host.provision(app.store, "ProjectManager", second) == "galere-pm-my-tools-2"
    assert host.provision(app.store, "GitHubManager", first) == "galere-gm-my-tools"


@pytest.mark.parametrize("label, suffix", [("工具", "widgets"), ("X" * 100, "x" * 54)])
def test_manager_name_fits_hermes(setup_profiles, label, suffix):
    app = setup_profiles
    pid = app.projects.create(
        project_config(name=label, resources=[dict(type="github_repository", name="demo/Widgets")])
    )
    assert host.provision(app.store, "ProjectManager", pid) == "galere-pm-" + suffix


def test_manager_does_not_adopt_unrelated_profile(setup_profiles, tmp_path):
    app = setup_profiles
    pid = app.projects.create(project_config(name="Widgets"))
    (tmp_path / "profiles/galere-pm-widgets").mkdir(parents=True)
    with pytest.raises(Error, match="different profile"):
        host.provision(app.store, "ProjectManager", pid)
    host.hermes.assert_not_called()


def test_changed_manager_registration_blocks_reuse_and_removal(setup_profiles):
    app = setup_profiles
    pid = app.projects.create(project_config(name="Widgets"))
    host.provision(app.store, "ProjectManager", pid)
    with app.store.transaction() as tx:
        tx.execute("UPDATE profiles SET name='galere-pm-other' WHERE project=?", pid)
    host.hermes.reset_mock()
    with pytest.raises(Error, match="ownership changed"):
        host.provision(app.store, "ProjectManager", pid)
    with pytest.raises(Error, match="ownership changed"):
        host.unregister(app.store, pid)
    host.hermes.assert_not_called()


def test_registered_manager_is_reused_and_removed(managed, monkeypatch):
    store, _, _, gm = managed
    monkeypatch.setattr(host, "hermes", Mock())
    monkeypatch.setattr(host, "configure_profile", Mock())
    assert host.provision(store, gm["role"], gm["project"]) == gm["name"]
    host.hermes.assert_not_called()
    host.unregister(store, gm["project"])
    host.hermes.assert_called_once_with(store, "profile", "delete", gm["name"], "-y")


def busy(store, row):
    with store.transaction() as tx:
        tx.execute(
            """INSERT INTO runs
            (id,request,project,worker,kind,purpose,state,config,context,start)
            VALUES('waiting','request',?,?,'staff','cron','running','{}','{}',?)""",
            row["project"],
            row["role"],
            tx.at,
        )


def test_refresh_defers_busy_profile_and_only_runs_once_per_build(managed):
    store, reload, repair, gm = managed
    busy(store, repair)
    with diagnostics.operation(store, "pulse", {}):
        profiles.refresh_idle(store)
    assert reload.call_count == 1
    assert reload.call_args.args[1].name == gm["name"]
    with store.transaction() as tx:
        assert tx.option("profile-build-" + repair["name"]) == OLD
        assert tx.option("profile-build-" + gm["name"]) == BUILD
        by_action = {row["action"]: row for row in diagnostics.recent(tx)}
        upgrade, pulse = by_action["refresh_staff"], by_action["pulse"]
        assert upgrade["state"] == "done"
        assert upgrade["project"] == gm["project"] and upgrade["role"] == gm["role"]
        assert "active Staff turn" in str(pulse["steps"])
        tx.execute("UPDATE runs SET handled=1 WHERE id='waiting'")
    profiles.refresh_idle(store)
    profiles.refresh_idle(store)
    assert reload.call_count == 2 and reload.call_args.args[1].name == repair["name"]
    with store.transaction(read=True) as tx:
        assert tx.option("profile-build-" + repair["name"]) == BUILD


def test_scheduler_refreshes_after_replies_before_triage(managed, monkeypatch):
    store, reload, repair, gm = managed
    busy(store, repair)
    with store.transaction() as tx:
        tx.set_option("cron", {"enabled": True})
    events = []

    def reconcile():
        events.append("collect")
        with store.transaction() as tx:
            tx.execute("UPDATE runs SET handled=1")

    scheduler = runtime.Scheduler(store, Mock())
    scheduler.reconcile = reconcile
    scheduler.deliver_forum = lambda: events.append("forum")
    scheduler.review_repairs = lambda: events.append("repair")
    scheduler.plan_changes = lambda: events.append("planning")
    scheduler.dispatch = lambda: events.append("dispatch")
    scheduler.health = lambda **kwargs: events.append("health")

    def refresh(*args):
        events.append("refresh")
        return True

    reload.side_effect = refresh
    monkeypatch.setattr(runtime, "engine", lambda store: scheduler)
    runtime.pulse(store)
    assert events == ["collect", "refresh", "refresh", "forum", "repair", "planning", "dispatch", "health"]


def test_only_registered_owned_profiles_are_reloaded(managed, tmp_path):
    store, reload, repair, gm = managed
    with store.transaction() as tx:
        tx.execute("UPDATE profiles SET managed=0 WHERE name=?", gm["name"])
    link = tmp_path / "profiles" / repair["name"] / "plugins/galere"
    link.unlink()
    link.mkdir()
    profiles.refresh_idle(store)
    reload.assert_not_called()
    with store.transaction(read=True) as tx:
        assert tx.option("profile-build-" + repair["name"]) == OLD
        assert diagnostics.recent(tx)[0]["state"] == "attention"


def test_failed_reload_and_mid_reload_replacement_are_retried(managed, monkeypatch):
    store, reload, repair, gm = managed
    reload.side_effect = [OSError("sensitive"), True]
    disk = Mock(side_effect=[BUILD, BUILD, OLD])
    monkeypatch.setattr(activation, "installed_build", disk)
    profiles.refresh_idle(store)
    with store.transaction(read=True) as tx:
        rows = diagnostics.recent(tx)
        assert [x["state"] for x in rows] == ["attention", "attention"]
        assert "sensitive" not in json.dumps(rows)
        assert tx.option("profile-build-" + gm["name"]) == OLD
        assert tx.option("profile-build-" + repair["name"]) == OLD
    disk.side_effect = None
    disk.return_value = BUILD
    reload.side_effect = None
    profiles.refresh_idle(store)
    assert reload.call_count == 4


def test_manual_launch_before_next_pulse(managed, monkeypatch):
    store, reload, repair, gm = managed
    busy(store, repair)
    profiles.before_turn(store, repair, {"id": "waiting"}, Mock())
    profiles.before_turn(store, repair, {"id": "waiting"}, Mock())
    assert reload.call_count == 1 and reload.call_args.args[1].name == repair["name"]
    reload.return_value = False
    monkeypatch.setattr(profiles, "_current", lambda *_: False)
    with pytest.raises(Error, match="refresh-staff"):
        profiles.before_turn(store, gm, {"id": "manual"}, Mock())


def test_verification_probes_the_profile_and_rechecks_after_explicit_refresh(managed, monkeypatch, capsys):
    store, reload, repair, gm = managed
    with store.transaction() as tx:
        # Even a correct marker does not prove which code is alive in Hermes.
        tx.set_option("profile-build-" + repair["name"], BUILD)

    def attach(store, *args, profile, timeout):
        assert args == ("gateway", "attach", "--json")
        return SimpleNamespace(stdout=json.dumps({"profile": profile, "ticket": "secret"}))

    def status(attachment):
        build = OLD if attachment["profile"] == repair["name"] and not reload.called else BUILD
        return dict(version=VERSION, build=build, installed_build=BUILD)

    monkeypatch.setattr(host, "hermes", attach)
    monkeypatch.setattr(activation, "_plugin_status", status)
    with pytest.raises(SystemExit, match="galere-repair") as out:
        profiles.check(BUILD, refresh=False)
    assert "secret" not in str(out.value)
    reload.assert_not_called()
    profiles.check(BUILD, refresh=True)
    assert reload.call_count == 1 and reload.call_args.args[1].name == repair["name"]
    assert "in 2 managed Staff profiles" in capsys.readouterr().out
    busy(store, repair)
    monkeypatch.setattr(activation, "_plugin_status", Mock(side_effect=RuntimeError("secret")))
    with pytest.raises(SystemExit, match="active turns") as out:
        profiles.check(BUILD, refresh=True)
    assert "secret" not in str(out.value) and reload.call_count == 2
    assert reload.call_args.args[1].name == gm["name"]


@pytest.mark.parametrize("secondary", [True, False])
def test_control_targets_only_the_secondary(tmp_path, monkeypatch, secondary):
    directory = tmp_path / "profiles" / "galere-repair"
    result = {"reloaded": True, "plugins": ["galere"]}
    reload = Mock(side_effect=[result] if secondary else [None, result])
    monkeypatch.setitem(sys.modules, "gateway.control_socket", SimpleNamespace(reload_gateway_plugins=reload))
    assert profiles._reload(tmp_path, directory, time.monotonic() + 15)
    expected = [call(directory, timeout=4)]
    if not secondary:
        expected.append(call(tmp_path, profile_home=directory, timeout=6))
    assert reload.call_args_list == expected


def test_manager_requires_the_registered_project_suffix(managed):
    store, reload, _, manager = managed
    with store.transaction() as tx:
        assert host.owns_profile_name(tx, manager)
        tx.execute("DELETE FROM options WHERE name=?", "profile-suffix-" + manager["project"])
        assert not host.owns_profile_name(tx, manager)
    reload.assert_not_called()


@pytest.mark.parametrize("invalid", ["invalid/name", 42])
def test_staff_quota_ignores_invalid_profile_ownership_without_holding_up_other_profiles(managed, invalid):
    store, reload, repair, manager = managed
    with store.transaction() as tx:
        tx.set_option("profile-suffix-" + manager["project"], invalid)
        route = staff_models.quota_route(tx, manager["project"], manager["role"], "openai-codex")
        assert route.directory is None
        assert not host.owns_profile_name(tx, manager)
    assert staff_models.uses_codex(route) and not staff_models.codex_quota(route).windows
    profiles.refresh_idle(store)
    reload.assert_called_once()
    with store.transaction(read=True) as tx:
        assert tx.option("profile-build-" + repair["name"]) == BUILD
        assert tx.option("profile-build-" + manager["name"]) == OLD


@pytest.fixture
def reasoning(monkeypatch):
    monkeypatch.setattr(staff_models, "_resolve", resolve_reasoning)


def test_staff_models_scoped_live_and_filtered(reasoning, setup_profiles, monkeypatch, tmp_path):
    app = setup_profiles
    project = app.projects.create(project_config())
    gm = app.operator("profile", dict(project=project, role="GitHubManager"))
    pm = app.operator("profile", dict(project=project, role="ProjectManager"))
    repair = app.operator("profile", dict(role="RepairService"))
    reads = []

    def config(path):
        reads.append(path)
        if path == tmp_path:
            return dict(model="main-model")
        if path.name == pm:
            raise OSError("private diagnostic")
        return {
            "model": dict(provider="custom:lab", default="local/model:2", base_url="private endpoint"),
            "agent": dict(reasoning_effort="low", extra="private"),
            "providers": {"lab": {"api_key": "private", "models": ["local/model:2"]}},
        }

    monkeypatch.setattr(staff_models, "_config", config)
    monkeypatch.setattr(staff_models, "_catalog", Mock(side_effect=ImportError))
    monkeypatch.setitem(
        sys.modules,
        "hermes_cli.providers",
        SimpleNamespace(custom_provider_slug=lambda name, key: "custom:" + key),
    )
    monkeypatch.setitem(
        sys.modules,
        "hermes_cli.config",
        SimpleNamespace(
            get_compatible_custom_providers=lambda cfg: [
                dict(
                    provider_key="lab",
                    name="private",
                    model="local/model:2",
                    models=["local/model:2", "https://private", "extra"],
                )
            ]
        ),
    )
    data = app.read("staff_models", dict(project=project, profile=repair))
    assert data["main"]["model"] == "main-model" and not data["catalog"]
    assert data["profiles"] == {
        gm: dict(
            provider="custom:lab",
            model="local/model:2",
            effort="low",
            custom={"custom:lab": ["local/model:2", "extra"]},
        ),
        pm: None,
    }
    assert "private" not in json.dumps(data)
    assert tmp_path / "profiles" / repair not in reads
    assert set(app.read("staff_models", {})["profiles"]) == {repair}
    (tmp_path / "profiles" / gm / "config.yaml").symlink_to(tmp_path / "config.yaml")
    (tmp_path / "profiles" / pm / "plugins/galere").unlink()
    reads.clear()
    assert app.read("staff_models", dict(project=project))["profiles"] == {gm: None}
    assert reads == [tmp_path]


def test_staff_quota_uses_the_same_provider_precedence_as_hermes(managed, monkeypatch, tmp_path):
    store, _, _, manager = managed
    directory = tmp_path / "profiles" / manager["name"]
    scope = Mock(return_value=nullcontext())
    resolve = Mock(return_value="openai-codex")
    monkeypatch.setitem(sys.modules, "agent.runtime_scope", SimpleNamespace(bind_profile_scope=scope))
    env = Mock(return_value="")
    monkeypatch.setitem(sys.modules, "agent.secret_scope", SimpleNamespace(get_secret_str=env))
    monkeypatch.setitem(sys.modules, "hermes_cli.auth", SimpleNamespace(resolve_provider=resolve))
    routes = SimpleNamespace(load_config=Mock(return_value={"model": {"provider": "chatgpt"}}))
    monkeypatch.setitem(sys.modules, "hermes_cli.runtime_provider", routes)
    aliases = {"chatgpt": "openai-codex"}
    models = SimpleNamespace(normalize_provider=lambda name: aliases.get(name, name))
    monkeypatch.setitem(sys.modules, "hermes_cli.models", models)

    def paced(override):
        with store.transaction(read=True) as tx:
            route = staff_models.quota_route(tx, manager["project"], manager["role"], override)
        return staff_models.uses_codex(route)

    assert not paced("openai-api")
    scope.assert_not_called()
    assert paced("")
    scope.assert_called_once_with(directory)
    resolve.assert_not_called()
    local = {"base_url": "http://localhost:11434/v1"}
    routes.load_config.return_value = {"model": local}
    routes.uses_local_endpoint = Mock(return_value=True)
    assert not paced("")
    routes.uses_local_endpoint.assert_called_once_with(local)
    del routes.uses_local_endpoint
    routes._LOCAL_BYPASS_CLOUD_HOSTS = ("openai.com",)
    routes.base_url_host_matches = Mock(return_value=False)
    assert not paced("auto")
    resolve.assert_not_called()
    routes.load_config.return_value = {}
    assert paced("auto")
    resolve.assert_called_once_with("auto")
    env.return_value = "openai-api"
    assert not paced("")
    split = Mock(return_value=("model", "openai-codex"))
    monkeypatch.setitem(sys.modules, "hermes_cli.config", SimpleNamespace(split_model_config_default=split))
    structured = {"provider": "openai-codex", "model": "model"}
    routes.load_config.return_value = {"model": {"default": structured}}
    assert paced("")
    split.assert_called_once_with(structured)
    resolve.return_value = "openai-api"
    routes.load_config.return_value = {"model": {"default": structured, "provider": "auto"}}
    assert paced("")
    assert not paced("openai-api")
    assert not paced("auto")
    split.return_value = ("model", "openai-api")
    routes.load_config.return_value = {
        "model": {"default": {"provider": "openai-api", "model": "model"}, "provider": "openai-codex"}
    }
    assert not paced("")
    assert paced("openai-codex")
    routes.load_config.return_value = {"model": {"provider": "openai-api"}}
    assert not paced("")
    assert paced("openai-codex")
    routes.load_config.side_effect = ValueError("private profile data")
    assert not paced("")
    (directory / "plugins/galere").unlink()
    scope.reset_mock()
    assert not paced("")
    scope.assert_not_called()


def test_profile_seed_terminal_change_and_explicit_reconciliation(reasoning, managed, monkeypatch, tmp_path):
    store, _, repair, _ = managed
    name = repair["name"]
    root = dict(model=dict(provider="main", default="starter"))
    live = dict(model={}, agent={})

    def set_key(store, command, verb, key, value, *, profile):
        assert (command, verb, profile) == ("config", "set", name)
        section, field = key.split(".")
        live[section][field] = value

    monkeypatch.setattr(host, "hermes", Mock(side_effect=set_key))
    monkeypatch.setattr(staff_models, "_config", lambda path: root if path == tmp_path else live)
    host.configure_profile(store, name)
    assert live == dict(model=dict(provider="main", default="starter"), agent=dict(reasoning_effort="xhigh"))
    root["model"]["default"] = "new-main"
    live["model"].update(provider="local", default="terminal")
    host.hermes.reset_mock()
    host.configure_profile(store, name)
    host.hermes.assert_not_called()
    with store.transaction() as tx:
        cfg = settings(tx)
        cfg["staff"]["RepairService"].update(provider="custom:lab", model="chosen", effort="ultra")
        tx.set_option("settings", cfg)
    host.configure_profile(store, name)
    assert live == dict(
        model=dict(provider="custom:lab", default="chosen"), agent=dict(reasoning_effort="ultra")
    )
    live["model"]["default"] = "drift"
    host.hermes.reset_mock()
    host.configure_profile(store, name)
    host.hermes.assert_called_once_with(store, "config", "set", "model.default", "chosen", profile=name)


def test_staff_run_records_profile_without_changing_cli(reasoning, managed, monkeypatch):
    store, _, repair, _ = managed
    monkeypatch.setattr(profiles, "before_turn", Mock())
    monkeypatch.setattr(runtime.prompts, "staff", Mock(return_value="ask"))
    monkeypatch.setattr(
        staff_models, "_config", lambda path: dict(model=dict(provider="local", default="live-model"))
    )
    process = Mock(return_value=Mock(returncode=0))
    monkeypatch.setattr(runtime.subprocess, "Popen", process)
    monkeypatch.setattr(runtime, "_staff_output", Mock(return_value=(dict(exit_code=0, text="reply"), b"")))
    cfg = dict(model="", provider="", effort="high")
    run = dict(id="reserved", worker=repair["role"], project="", context={}, config=cfg, metrics={})
    runtime._staff(store, run, Mock(), Mock())
    argv = process.call_args.args[0]
    assert process.call_args.kwargs["env"]["GALERE_STAFF_RUN"] == run["id"]
    assert "--provider" not in argv and "--model" not in argv
    assert argv[-2:] == ["--reasoning", "high"]
    assert cfg == dict(provider="local", model="live-model", effort="high")


def test_unrelated_settings_do_not_reconcile_other_roles(setup_profiles):
    app = setup_profiles
    tech = app.operator("profile", dict(role="Technician"))
    app.operator("profile", dict(role="RepairService"))
    host.configure_profile.reset_mock()
    cfg = app.read("overview", {})["settings"]
    cfg["staff"]["RepairService"]["prompt"] = "Read the run log first."
    app.operator("settings", dict(settings=cfg))
    host.configure_profile.assert_not_called()
    cfg["staff"]["Technician"]["effort"] = "max"
    app.operator("settings", dict(settings=cfg))
    host.configure_profile.assert_called_once_with(app.store, tech)


def test_profile_ids_do_not_expand_environment_references(reasoning, tmp_path, monkeypatch):
    raw = {"model": {"provider": "custom", "default": "${PRIVATE_VALUE}"}}
    merged = {"model": {"provider": "custom", "default": "private-value"}}
    reader = Mock()
    reader.read.side_effect = [raw, merged]
    config_store = Mock()
    config_store.for_home.return_value = reader
    monkeypatch.setitem(sys.modules, "hermes_cli.config_store", SimpleNamespace(ConfigStore=config_store))
    assert staff_models.read_selection(tmp_path) == dict(provider="custom", model="", effort="")


def test_reasoning_switch_and_disabled_cli_value(managed, reasoning, monkeypatch):
    store, _, repair, _ = managed
    live = dict(
        model="old", agent=dict(reasoning_effort="high", reasoning_overrides={"old": False, "new.2": "high"})
    )
    monkeypatch.setattr(staff_models, "_config", lambda path: live)
    assert staff_models.selection(live)["effort"] == "none"
    with store.transaction() as tx:
        cfg = settings(tx)
        cfg["staff"]["RepairService"].update(model="new.2", effort="none")
        tx.set_option("settings", cfg)
    cli = Mock()
    monkeypatch.setattr(host, "hermes", cli)
    host.configure_profile(store, repair["name"])
    assert cli.call_args_list == [
        call(store, "config", "set", "model.default", "new.2", profile=repair["name"]),
        call(store, "config", "set", r"agent.reasoning_overrides.new\.2", "disabled", profile=repair["name"]),
    ]


def test_reasoning_cli_uses_the_destination_format(reasoning):
    mapping = {"enabled": True, "effort": "medium"}
    config = dict(agent=dict(reasoning_effort=mapping, reasoning_overrides={"scalar": "high"}))
    key, current, literal = staff_models.effort_setting(config, "other", "none")
    assert (key, current) == ("agent.reasoning_effort", "medium")
    assert json.loads(literal) == {"enabled": False}
    assert staff_models.effort_setting(config, "scalar", "none") == (
        "agent.reasoning_overrides.scalar",
        "high",
        "disabled",
    )

    config = dict(agent=dict(reasoning_effort="high", reasoning_overrides={"new.2": mapping}))
    key, current, literal = staff_models.effort_setting(config, "new.2", "low")
    assert (key, current) == (r"agent.reasoning_overrides.new\.2", "medium")
    assert json.loads(literal) == {"enabled": True, "effort": "low"}


def test_persistent_checks_inherited_route_and_rejects_an_invalid_save(managed, reasoning, monkeypatch):
    store, _, _, _ = managed
    service = Service(store)
    live = dict(model=dict(provider="openai-codex", default="gpt-6.3-astra"))
    monkeypatch.setattr(staff_models, "_config", lambda path: live)
    monkeypatch.setattr(
        staff_models,
        "_persistent",
        lambda cfg, p, m: (
            (p or cfg["model"]["provider"], m or cfg["model"]["default"]) == ("openai-codex", "gpt-6.3-astra")
        ),
    )
    monkeypatch.setattr(host, "configure_profile", Mock())
    assert service.read("staff_reasoning", dict(role="RepairService"))
    assert not service.read("staff_reasoning", dict(role="RepairService", provider="other"))
    with store.transaction(read=True) as tx:
        cfg = settings(tx)
    cfg["staff"]["RepairService"].update(effort="persistent")
    service.operator("settings", dict(settings=cfg))
    cfg["staff"]["RepairService"].update(model="gpt-5.4")
    with pytest.raises(Error, match="persistent"):
        service.operator("settings", dict(settings=cfg))
    with store.transaction(read=True) as tx:
        assert settings(tx)["staff"]["RepairService"]["model"] == ""


def test_manager_provider_change_checks_retained_endpoint(setup_profiles, reasoning, monkeypatch):
    app = setup_profiles
    project = app.projects.create(project_config())
    app.operator("profile", dict(project=project, role="GitHubManager"))
    model = dict(provider="custom", default="local", base_url="http://localhost:11434/v1", api_mode="chat")
    monkeypatch.setattr(staff_models, "_config", lambda path: {"model": model})
    check = Mock(side_effect=lambda provider, name, mode, url: not mode and not url)
    retain_route = Mock()
    for module, attrs in {
        "agent.reasoning_effort": dict(route_supports_persistent_reasoning=check),
        "hermes_cli.route_identity": dict(drop_stale_model_route=retain_route),
        "hermes_cli.config": dict(get_compatible_custom_providers=lambda cfg: []),
        "hermes_cli.providers": dict(custom_provider_aliases=Mock()),
        "hermes_cli.models": dict(normalize_provider=str),
        "hermes_constants": dict(VALID_REASONING_EFFORTS={"persistent"}),
    }.items():
        monkeypatch.setitem(sys.modules, module, SimpleNamespace(**attrs))

    route = dict(provider="openai-codex", model="gpt-6.3-astra")
    query = dict(project=project, role="GitHubManager", **route)
    assert not app.read("staff_reasoning", query)
    retain_route.assert_called_once_with(model, route["provider"], {"model": model})
    assert retain_route.call_args.args[0] is not model
    check.assert_called_once_with(route["provider"], route["model"], model["api_mode"], model["base_url"])
    with app.store.transaction(read=True) as tx:
        saved = tx.project(project)
    staff = saved["config"]["staff"]
    staff["GitHubManager"].update(**route, effort="persistent")
    with pytest.raises(Error, match="persistent"):
        app.configure(project, saved)
    # After terminal setup the same choice is valid and another role can be edited.
    model.clear()
    model.update(provider=route["provider"], default=route["model"])
    assert app.read("staff_reasoning", query)
    saved["revision"] = app.configure(project, saved)
    staff["ProjectManager"]["prompt"] = "Review the project priorities."
    app.configure(project, saved)
