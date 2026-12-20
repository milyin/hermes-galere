"""Installation checks that need neither a running gateway nor a private Hermes home."""

import argparse
import json
import shutil
import subprocess
import sys
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
import yaml

from galere import VERSION, activation, diagnostics, host, profiles
from galere.store import NEWER_DATABASE, Error, Store

BUILD = activation.LOADED_BUILD


def test_shipped_components_agree():
    root = activation.ROOT
    manifest = json.loads((root / "dashboard/manifest.json").read_text())
    assert manifest["version"] == yaml.safe_load((root / "plugin.yaml").read_text())["version"] == VERSION
    assert BUILD and manifest["build"] == BUILD
    assert (root / "desktop/plugin.js").read_text().startswith(f'const GALERE_BUILD = "{BUILD}";\n')


def test_git_verification_detects_an_incomplete_replacement(monkeypatch, tmp_path):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init")
    (tmp_path / "galere").mkdir()
    runtime = tmp_path / "galere/api.py"
    runtime.write_text("# current")
    git("add", "galere")
    git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-m", "original")
    monkeypatch.setattr(activation, "ROOT", tmp_path)
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "different"))
    assert activation._commit()
    runtime.write_text("# stale")
    with pytest.raises(SystemExit, match="differ from their Git commit"):
        activation._commit()


CURRENT = dict(version=VERSION, build=BUILD, installed_build=BUILD)


def check(*args):
    parser = argparse.ArgumentParser()
    activation.check_parser(parser)
    parsed = parser.parse_args(args)
    parsed.func(parsed)


@pytest.fixture
def gateway(monkeypatch):
    # Never inspect the developer's (possibly uncommitted) checkout from a simulated CLI.
    monkeypatch.setattr(activation, "_commit", lambda: "abc1234" + "0" * 33)
    monkeypatch.setattr(profiles, "check", Mock())
    running = Mock(return_value=(CURRENT, CURRENT))
    monkeypatch.setattr(activation, "_running", running)
    return running


def test_running_check_uses_both_channels_and_checks_the_commit(gateway, capsys):
    check("--expect", "ABC1234", "--require-http")
    assert "WebApp and HTTP API match the installed build" in capsys.readouterr().out
    for ref, message in [("1111111", "expected commit"), ("main", "hexadecimal"), ("", "hexadecimal")]:
        with pytest.raises(SystemExit, match=message):
            check("--expect", ref)
    gateway.assert_called_once_with(refresh_http=False)


@pytest.mark.parametrize("old", [dict(version="0.1.0"), {**CURRENT, "build": "earlier"}])
def test_report_stale_rest_even_when_webapp_can_use_gateway(gateway, capsys, old):
    gateway.return_value = CURRENT, old
    check()
    message = capsys.readouterr().out
    assert "WebApp uses the gateway directly" in message and "hermes galere-check --refresh-http" in message
    with pytest.raises(SystemExit, match="standalone HTTP API is older"):
        check("--require-http")


@pytest.mark.parametrize(
    "reply,message",
    [
        (None, "gateway status"),
        ((CURRENT, []), "gateway status"),
        (({}, CURRENT), "gateway restart"),
        (({**CURRENT, "installed_build": "new"}, CURRENT), "gateway restart"),
        (({**CURRENT, "build": "old"}, CURRENT), "gateway restart"),
        ((CURRENT, {}), "Open Galère"),
    ],
)
def test_running_check_refuses_partial_success(gateway, reply, message):
    gateway.return_value = reply
    with pytest.raises(SystemExit, match=message):
        check()


def test_gateway_connection_error_never_prints_transport_details(gateway, capsys):
    gateway.side_effect = ValueError("private endpoint")
    with pytest.raises(SystemExit, match="gateway status") as exc:
        check()
    output = capsys.readouterr()
    assert "private endpoint" not in str(exc.value) + output.out + output.err


def test_damaged_installation_fails_before_contacting_gateway(gateway, monkeypatch, tmp_path):
    monkeypatch.setattr(activation, "ROOT", tmp_path)
    manifest = tmp_path / "dashboard/manifest.json"
    manifest.parent.mkdir()
    for contents in ("{}", "null", "{", '{"build": 1}', json.dumps(dict(build=BUILD))):
        manifest.write_text(contents)
        with pytest.raises(SystemExit, match="incomplete"):
            check()
    gateway.assert_not_called()


def test_even_an_archive_with_matching_headers_needs_complete_files(monkeypatch, tmp_path):
    original = activation.ROOT
    for name in ("plugin.yaml", "__init__.py"):
        shutil.copyfile(original / name, tmp_path / name)
    for name in ("desktop", "dashboard", "galere"):
        shutil.copytree(original / name, tmp_path / name)
    monkeypatch.setattr(activation, "ROOT", tmp_path)
    assert not activation._commit() and activation._verify_files(BUILD)
    for name in ("galere/api.py", "desktop/plugin.js", "dashboard/plugin_api.py"):
        path = tmp_path / name
        contents = path.read_bytes()
        path.write_bytes(contents[:-10])
        with pytest.raises(SystemExit, match="incomplete"):
            check()
        path.write_bytes(contents)


@pytest.mark.parametrize("published", [True, False])
def test_attach_is_read_only_and_credentials_do_not_escape(monkeypatch, capsys, tmp_path, published):
    executable = tmp_path / "hermes"
    if published:
        executable.touch()
    launcher = SimpleNamespace(hermes_command=lambda args: [str(executable), *args])
    monkeypatch.setitem(sys.modules, "hermes_cli.chat_launch", launcher)
    command = Mock(return_value=SimpleNamespace(returncode=1, stdout="sensitive", stderr="sensitive"))
    monkeypatch.setattr(subprocess, "run", command)
    with pytest.raises(SystemExit, match="No ready gateway") as exc:
        activation._gateway("attach")
    expected = str(executable) if published else "hermes"
    assert command.call_args.args[0] == [expected, "gateway", "attach", "--json"]
    output = capsys.readouterr()
    assert "sensitive" not in str(exc.value) + output.out + output.err


@pytest.fixture
def transport(monkeypatch):
    endpoint = dict(instance_id="one", api_origin="http://127.0.0.1:1234")
    connection = dict(
        protocol="v1", protocols=["v1", "single-use"], url="ws://127.0.0.1:1234", endpoint=endpoint
    )
    hello = dict(endpoint=endpoint)
    rpc = Mock(subprotocol="v1")
    rpc.recv.side_effect = [
        json.dumps(dict(method="event")),
        json.dumps(dict(id=1, result=CURRENT)),
    ]
    connect = Mock(return_value=nullcontext(rpc))
    monkeypatch.setitem(sys.modules, "websockets.sync.client", SimpleNamespace(connect=connect))
    gateway = Mock(side_effect=[[connection], [hello, dict(ticket="one-use")]])
    monkeypatch.setattr(activation, "_gateway", gateway)
    get = Mock()
    get.return_value.json.return_value = CURRENT
    monkeypatch.setattr(httpx, "get", get)
    return SimpleNamespace(connect=connect, rpc=rpc, get=get, gateway=gateway, hello=hello)


def test_running_probe_uses_same_gateway_without_starting_a_session(transport):
    assert activation._running() == (CURRENT, CURRENT)
    assert transport.connect.call_args.kwargs["proxy"] is None
    frame = json.loads(transport.rpc.send.call_args.args[0])
    assert frame["method"] == "plugin.galere.webapp" and frame["params"] == {"route": "status"}
    assert transport.gateway.call_args_list[0].args == ("attach",)
    tickets = transport.gateway.call_args_list[1]
    assert (
        tickets.args == ("tickets", "--serve")
        and json.loads(tickets.kwargs["request"])["purpose"] == "native-http"
    )
    assert transport.get.call_args.args == ("http://127.0.0.1:1234/api/plugins/galere/status",)
    assert not transport.get.call_args.kwargs["trust_env"]
    assert transport.get.call_args.kwargs["headers"] == {"X-Hermes-Gateway-Ticket": "one-use"}


def test_mixed_gateway_instances_are_inconclusive(transport):
    transport.hello["endpoint"] = dict(instance_id="two")
    with pytest.raises(SystemExit, match="gateway changed"):
        activation._running()
    transport.get.assert_not_called()


def test_old_gateway_without_rpc_reports_recovery(transport):
    transport.rpc.recv.side_effect = [json.dumps(dict(id=1, error=dict(code=-32601)))]
    with pytest.raises(SystemExit, match="hermes gateway restart"):
        activation._running()
    transport.get.assert_not_called()


@pytest.fixture
def reload_api(tmp_path, monkeypatch):
    store = Store(tmp_path / "plugin-data" / "galere")
    monkeypatch.setattr(host, "installation", lambda: (store, None))
    monkeypatch.setattr(activation, "_commit", lambda: "abc1234" + "0" * 33)
    endpoint = dict(instance_id="one", api_origin="http://127.0.0.1:1234")
    replies = [
        [dict(endpoint=endpoint)],
        [dict(endpoint=endpoint), dict(ticket="first-ticket")],
        [dict(endpoint=endpoint), dict(ticket="reload-ticket")],
        [dict(endpoint=endpoint)],
        [dict(endpoint=endpoint), dict(ticket="last-ticket")],
    ]
    monkeypatch.setattr(activation, "_gateway", Mock(side_effect=replies))
    rpc = Mock(return_value=CURRENT)
    monkeypatch.setattr(activation, "_plugin_status", rpc)
    get = Mock()
    states = [dict(version="0.1.0"), CURRENT]
    get.return_value.json.side_effect = lambda: states.pop(0)
    monkeypatch.setattr(httpx, "get", get)
    post = Mock()
    post.return_value.json.return_value = {"ok": True}
    monkeypatch.setattr(httpx, "post", post)

    def logs():
        with store.transaction(read=True) as tx:
            return diagnostics.recent(tx)

    return SimpleNamespace(
        store=store, rpc=rpc, states=states, replies=replies, get=get, post=post, logs=logs
    )


def test_database_migration_can_refresh_an_older_http_reader(reload_api):
    reload_api.get.side_effect = [
        httpx.Response(
            400, json={"detail": NEWER_DATABASE}, request=httpx.Request("GET", "http://localhost")
        ),
        httpx.Response(200, json=CURRENT, request=httpx.Request("GET", "http://localhost")),
    ]
    check("--refresh-http", "--require-http")
    reload_api.post.assert_called_once()
    assert reload_api.get.call_count == 2


@pytest.mark.parametrize("case", ["downgrade", "unrelated", "authorization", "old-gateway"])
def test_schema_recovery_refuses_unrelated_failures_and_a_real_downgrade(reload_api, monkeypatch, case):
    if case == "downgrade":
        monkeypatch.setattr(host, "installation", Mock(side_effect=Error(NEWER_DATABASE)))
    if case == "old-gateway":
        reload_api.rpc.return_value = {"version": "0.1.0"}
    reload_api.get.return_value = httpx.Response(
        403 if case == "authorization" else 400,
        json={"detail": "another failure" if case == "unrelated" else NEWER_DATABASE},
        request=httpx.Request("GET", "http://localhost"),
    )
    with pytest.raises(SystemExit, match="needs a newer" if case == "downgrade" else "Cannot reach"):
        check("--refresh-http")
    reload_api.post.assert_not_called()


def test_refresh_http_remounts_only_galere_and_checks_both_clients_again(reload_api, capsys, tmp_path):
    fixture = reload_api
    check("--refresh-http", "--require-http", "--expect", "abc1234")
    fixture.post.assert_called_once_with(
        "http://127.0.0.1:1234/api/dashboard/agent-plugins/activate",
        headers={"X-Hermes-Gateway-Ticket": "reload-ticket"},
        json={"name": "galere", "home": str(tmp_path)},
        timeout=60,
        trust_env=False,
    )
    assert fixture.rpc.call_count == 2
    assert [call.kwargs["headers"]["X-Hermes-Gateway-Ticket"] for call in fixture.get.call_args_list] == [
        "first-ticket",
        "last-ticket",
    ]
    (row,) = fixture.logs()
    assert row["action"] == "refresh_http" and row["state"] == "done" and len(row["steps"]) == 2
    out = capsys.readouterr().out
    assert "WebApp and HTTP API match" in out and "ticket" not in out + json.dumps(row)


@pytest.mark.parametrize(
    "case",
    [
        "current",
        "read-only",
        "stale-gateway",
        "other-profile",
        "mixed-home",
        "other-instance",
        "wrong-commit",
    ],
)
def test_refresh_http_only_modifies_a_confirmed_stale_owner_api(reload_api, monkeypatch, case):
    fixture = reload_api
    if case == "current":
        fixture.states[0] = CURRENT
        check("--refresh-http")
    elif case == "read-only":
        check()
    else:
        if case == "other-profile":
            monkeypatch.setattr(host, "installation", lambda: (fixture.store, {"role": "Technician"}))
        if case == "stale-gateway":
            fixture.rpc.return_value = {"version": "0.1.0"}
        if case == "mixed-home":
            fixture.states[0]["installed_build"] = "other"
        if case == "other-instance":
            fixture.replies[2][0]["endpoint"] = {"instance_id": "new"}
        with pytest.raises(SystemExit):
            check("--refresh-http", "--expect", "abcdef0" if case == "wrong-commit" else "abc1234")
    fixture.post.assert_not_called()
    assert all(row["state"] == "failed" for row in fixture.logs())


@pytest.mark.parametrize("case", ["refused", "unconfirmed", "another-gateway", "transport"])
def test_refresh_http_refuses_partial_success_and_keeps_diagnostics_private(reload_api, capsys, case):
    fixture = reload_api
    if case == "refused":
        fixture.post.return_value.json.return_value = {"ok": False, "error": "private"}
    if case == "transport":
        fixture.post.side_effect = RuntimeError("private")
    if case == "unconfirmed":
        fixture.states[1] = {"version": "0.1.0"}
    if case == "another-gateway":
        fixture.replies[3][0]["endpoint"] = {"instance_id": "other"}
    with pytest.raises(SystemExit, match="View API reloads") as exc:
        check("--refresh-http")
    (row,) = fixture.logs()
    assert row["state"] == "failed" and fixture.post.call_count == 1
    out = str(exc.value) + capsys.readouterr().out + json.dumps(row)
    assert "private" not in out and "ticket" not in out
