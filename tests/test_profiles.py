"""Exercise profile-specific upgrade behavior with no live Hermes home."""

import json
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from galere import VERSION, activation, diagnostics, host, profiles, runtime
from galere.store import Error, Store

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
        name = host.profile_name(role, project)
        directory = tmp_path / "profiles" / name
        (directory / "plugins").mkdir(parents=True)
        (directory / "plugins/galere").symlink_to(host.PACKAGE, target_is_directory=True)
        with store.transaction() as tx:
            tx.execute("INSERT INTO profiles VALUES(?,?,?,1)", name, role, project)
            tx.set_option("profile-build-" + name, OLD)
            roles[role] = tx.one("SELECT * FROM profiles WHERE name=?", name)
    return store, reload, roles["RepairService"], roles["GitHubManager"]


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

    scheduler = Mock()
    scheduler.reconcile.side_effect = reconcile
    scheduler.timers.side_effect = lambda checked_at: events.append("timers")
    scheduler.deliver_forum.side_effect = lambda: events.append("repair")

    def refresh(*args):
        events.append("refresh")
        return True

    reload.side_effect = refresh
    monkeypatch.setattr(runtime, "engine", lambda store: scheduler)
    runtime.pulse(store)
    assert events == ["collect", "refresh", "refresh", "timers", "repair"]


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
