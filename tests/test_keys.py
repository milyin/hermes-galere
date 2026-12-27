"""The import boundary is the only place a user supplies a file."""

import asyncio
import base64
import io
import json
import os
from types import SimpleNamespace

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI

from galere import api, host, keys
from galere.github import jwt
from galere.store import Error

from .fake import Lab
from .test_github import key


class Credentials:
    value = None
    writes = 0

    def get(self, name):
        assert name == "GALERE_GITHUB_KEYS"
        return self.value

    def set(self, name, value, *, level):
        assert name == "GALERE_GITHUB_KEYS" and level == "agent"
        self.value = value
        self.writes += 1


@pytest.fixture
def vault(tmp_path, monkeypatch):
    creds = Credentials()
    store = Lab(tmp_path).store
    monkeypatch.setattr(host, "installation", lambda: (store, None))
    monkeypatch.setattr(host, "credential_store", lambda: creds)
    return creds


def test_download_can_disappear_immediately_after_interactive_import(tmp_path, monkeypatch, capsys, vault):
    monkeypatch.setenv("HOME", str(tmp_path))
    path = tmp_path / "Downloads" / "example private-key.pem"
    path.parent.mkdir()
    original, expected = key()
    pem = original.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    )
    path.write_bytes(pem)
    monkeypatch.setattr(keys.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr(keys.getpass, "getpass", lambda _: "'~/Downloads/example private-key.pem'")
    keys.import_command(SimpleNamespace(app_id="1", replace=False))
    path.unlink()
    assert json.loads(vault.value) == {"1": base64.b64encode(pem).decode()}
    assert jwt(1, vault.value, 123) == jwt(1, json.dumps({1: expected}), 123)
    output = capsys.readouterr().out
    assert "Imported" in output and path.name not in output and pem.splitlines()[1].decode() not in output
    store, _ = host.installation()
    for file in store.root.rglob("*"):
        if file.is_file():
            assert path.name.encode() not in file.read_bytes()
            assert pem.splitlines()[1] not in file.read_bytes()


def test_runtime_never_reads_paths_and_importer_rejects_non_files(tmp_path, vault):
    path = tmp_path / "private-download.pem"
    path.write_bytes(base64.b64decode(key()[1]))
    for secret in (str(path), json.dumps({"1": str(path)})):
        with pytest.raises(Error, match="Import"):
            jwt(1, secret, 123)
    pipe = tmp_path / "not-a-key.pem"
    os.mkfifo(pipe)
    for invalid in [tmp_path, pipe, tmp_path / "missing.pem"]:
        with pytest.raises(Error, match="Cannot read") as failure:
            keys._read_file(str(invalid))
        assert str(tmp_path) not in str(failure.value)
    assert not vault.writes


def test_reimport_replaces_a_mistyped_path_only_after_confirmation(tmp_path, monkeypatch, capsys, vault):
    original = json.dumps({1: "~/Downloads/old location.pem"})
    vault.value = original
    _, value = key()
    path = tmp_path / "new key.pem"
    path.write_bytes(base64.b64decode(value))
    monkeypatch.setattr(keys.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr(keys.getpass, "getpass", lambda _: str(path))
    responses = iter(["1", "", "1", "yes"])
    monkeypatch.setattr("builtins.input", lambda _: next(responses))
    options = SimpleNamespace(app_id=None, replace=False)
    keys.import_command(options)
    assert vault.value == original and not vault.writes
    keys.import_command(options)
    assert vault.writes == 1 and json.loads(vault.value) == {"1": value}
    path.unlink()
    assert jwt(1, vault.value, 123) == jwt(1, json.dumps({1: value}), 123)
    output = capsys.readouterr().out
    assert original not in output and path.name not in output and value not in output


def test_piped_import_accepts_only_pem_bytes_and_requires_explicit_replacement(vault, monkeypatch, capsys):
    def run(raw, app_id="1", replace=False):
        source = SimpleNamespace(isatty=lambda: False, buffer=io.BytesIO(raw))
        monkeypatch.setattr(keys.sys, "stdin", source)
        keys.import_command(SimpleNamespace(app_id=app_id, replace=replace))

    raw = base64.b64decode(key()[1])
    with pytest.raises(SystemExit, match="--app-id"):
        run(raw, app_id=None)
    with pytest.raises(SystemExit, match="unencrypted RSA"):
        run(b"~/Downloads/GitHub-App.pem")
    assert not vault.writes
    run(raw)
    previous = vault.value
    replacement = base64.b64decode(key()[1])
    with pytest.raises(SystemExit, match="--replace"):
        run(replacement)
    assert previous == vault.value and vault.writes == 1
    run(replacement, replace=True)
    assert base64.b64decode(json.loads(vault.value)["1"]) == replacement
    output = capsys.readouterr().out
    assert "Downloads" not in output and replacement.splitlines()[1].decode() not in output


def test_add_and_replace_one_app_preserves_other_keys(vault):
    first, second, replacement = [key()[1] for _ in range(3)]
    vault.value = json.dumps({1: first})
    assert keys.import_key("2", base64.b64decode(second))
    assert json.loads(vault.value) == {"1": first, "2": second}
    assert not keys.import_key(1, base64.b64decode(replacement))
    assert vault.writes == 1
    assert keys.import_key(1, base64.b64decode(replacement), replace=True)
    assert json.loads(vault.value) == {"1": replacement, "2": second}
    for app, value in [(1, replacement), (2, second)]:
        assert jwt(app, vault.value, 123) == jwt(app, json.dumps({app: value}), 123)


def test_invalid_input_and_failed_writes_do_not_replace_or_expose_saved_keys(vault, monkeypatch):
    old_key = key()[1]
    vault.value = json.dumps({1: old_key})
    raw = base64.b64decode(old_key)
    encrypted = key()[0].private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(b"test"),
    )
    ec_key = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    for invalid in [b"", b"~/Downloads/private.pem", raw * 2, encrypted, ec_key, raw + b" " * keys.MAX_PEM]:
        with pytest.raises(Error) as failure:
            keys.import_key(1, invalid, replace=True)
        assert "Downloads" not in str(failure.value) and raw.splitlines()[1].decode() not in str(
            failure.value
        )
    for invalid_id in ("", "1.1", "001", "client-id", -1, True):
        with pytest.raises(Error, match="numeric"):
            keys.import_key(invalid_id, raw)
    assert not vault.writes

    def refuse(name, value, **kw):
        raise PermissionError("hidden " + value)

    monkeypatch.setattr(vault, "set", refuse)
    with pytest.raises(Error, match="could not save") as failure:
        keys.import_key(1, raw)
    assert "hidden" not in str(failure.value) and old_key not in str(failure.value)
    assert vault.value == json.dumps({1: old_key})
    monkeypatch.setattr(vault, "set", lambda *args, **kw: None)
    with pytest.raises(Error, match="Keep the .pem file"):
        keys.import_key(1, raw)


def test_bad_old_map_cannot_save_a_path_or_drop_another_app(vault):
    raw = base64.b64decode(key()[1])
    for prior in ('{"1":', '{"1":"~/Downloads/bot.pem"}', '{"not-an-ID":"old"}'):
        vault.value = prior
        with pytest.raises(Error):
            keys.import_key(2, raw, replace=True)
        assert vault.value == prior and not vault.writes


def test_browser_import_is_scoped_and_never_echoes_credentials(vault, monkeypatch):
    app = FastAPI()
    app.include_router(api.router)
    raw = base64.b64decode(key()[1]).decode()
    data = {"app_id": "1", "pem": raw, "replace": False, "build": api.LOADED_BUILD}

    async def post(payload):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post("/github-key", json=payload)
            assert raw.splitlines()[1] not in response.text and "Downloads" not in response.text
            return response.json()

    for invalid in [dict(data, path="~/Downloads/secret.pem"), dict(data, pem="~/Downloads/key.pem"), [data]]:
        assert not asyncio.run(post(invalid))["ok"]
    assert not vault.writes
    assert asyncio.run(post(data)) == {"ok": True, "saved": True}
    assert base64.b64decode(json.loads(vault.value)["1"]) == raw.encode()
    other = dict(data, pem=base64.b64decode(key()[1]).decode())
    assert asyncio.run(post(other)) == {"ok": True, "saved": False}
    assert vault.writes == 1
    assert asyncio.run(post(dict(other, replace=True))) == {"ok": True, "saved": True}
    store, _ = host.installation()
    monkeypatch.setattr(host, "installation", lambda: (store, {"role": "ProjectManager"}))
    assert "default Hermes profile" in asyncio.run(post(dict(data, replace=True)))["error"]
    assert vault.writes == 2


def test_catalog_and_key_removal_are_owner_only_and_preserve_other_apps(vault, monkeypatch):
    from galere.service import Service

    store, _ = host.installation()
    service = Service(store)
    monkeypatch.setattr(service.apps, "credentials", lambda: vault.value)
    first, second = key()[1], key()[1]
    vault.value = json.dumps({1: first, 2: second})
    with pytest.raises(Error, match="default"):
        service.read("github_apps", {}, {"role": "Technician"})
    assert service.read("github_apps", {}) == [
        dict(id=1, slug="example", used_by=["Test"]),
        dict(id=2, used_by=[]),
    ]
    with pytest.raises(Error, match="Test"):
        service.operator("remove_app", {"app_id": 1})
    service.operator("assign_app", dict(role="Technician", app_id=2, expected=None))
    with pytest.raises(Error, match="Technician"):
        service.operator("remove_app", {"app_id": 2})
    assert not vault.writes
    service.operator("assign_app", dict(role="Technician", app_id=None, expected=2))
    service.operator("remove_app", {"app_id": 2})
    assert json.loads(vault.value) == {"1": first}
    with pytest.raises(Error, match="no longer"):
        service.operator("remove_app", {"app_id": 2})
    assert vault.writes == 1


def test_removal_checks_assignments_across_paused_projects(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    cfg = lab.service.read("overview", {})["project"]["config"]
    cfg["name"] = "Second"
    for number, name in enumerate(("worker", "manager", "backup", "unused"), 2):
        cfg["apps"][name] = dict(id=number, slug=name, installation=number)
    cfg["workers"]["Developer"]["app"] = "worker"
    cfg["resources"][0]["identities"]["ProjectManager"] = "manager"
    cfg["backup"] = dict(name="demo/config", app="backup")
    lab.service.projects.create(cfg)
    monkeypatch.setattr(lab.service.apps, "credentials", lambda: '{"2":"a","3":"b","4":"c","5":"d"}')
    assert [app["used_by"] for app in lab.service.read("github_apps", {})] == [
        ["Second"],
        ["Second"],
        ["Second"],
        [],
    ]
    for number in (2, 3, 4):
        with pytest.raises(Error, match="Second"):
            lab.operator("remove_app", app_id=number)
