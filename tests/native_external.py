"""Test-only replacement for external HTTP and Git endpoints in a disposable clone."""

import json
import os
import ssl
from pathlib import Path
from urllib.parse import urlsplit

import httpx


def fixture():
    root = Path(__file__).resolve().parents[4]
    assert root.name.startswith("galere-native-")
    data = json.loads((root / "fixture.json").read_text())
    assert urlsplit(data["api"]).hostname == "127.0.0.1"
    assert urlsplit(data["git"]).hostname == "127.0.0.1"
    return root, data


def send(client, method, url, **kwargs):
    """Keep App auth, secret scope, permission checks and response validation real."""
    _, data = fixture()
    assert client is httpx
    assert url.startswith("https://api.github.com/")
    ctx = ssl.create_default_context(cafile=data["env"]["SSL_CERT_FILE"])
    with httpx.Client(verify=ctx, trust_env=False) as http:
        return http.request(method, data["api"] + url.removeprefix("https://api.github.com"), **kwargs)


def local_login(env, host):
    """Use the same synthetic App login on the loopback Enterprise host."""
    assert host.startswith("127.0.0.1:")
    hosts = Path(env["GH_CONFIG_DIR"]) / "hosts.yml"
    config = hosts.read_text()
    # gh 2.98 looks up the host with its port, while 2.107 uses just the hostname.
    hostname = host.partition(":")[0]
    hosts.write_text(
        config + config.replace("github.com:", host + ":") + config.replace("github.com:", hostname + ":")
    )


def run_fixture(store, run_id):
    from . import runtime, workspace

    root, data = fixture()
    assert store.root.parents[2] == root and Path(os.environ["HERMES_HOME"]) == root / "agent"

    def checkout(store, run, access):
        folder, env, repos = workspace.prepare(store, run, access, remote=lambda name: data["git"])
        assert Path(env.get("CODEX_HOME", Path(env["HOME"]) / ".codex")).resolve() == root / "home/.codex"
        local_login(env, data["env"]["GH_HOST"])
        return folder, {**env, **data["env"]}, repos

    runtime.supervise(store, run_id, prepare=checkout)
