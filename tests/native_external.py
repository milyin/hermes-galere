"""Test-only replacement for the external services in a disposable Git clone."""

import json
import os
import ssl
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from .galere import github, runtime, workspace


def run_fixture(store, run_id):
    root = store.root.parents[2]
    assert root.name.startswith("galere-native-") and Path(os.environ["HERMES_HOME"]) == root / "agent"
    data = json.loads((root / "fixture.json").read_text())
    assert urlsplit(data["api"]).hostname == "127.0.0.1"
    assert urlsplit(data["git"]).hostname == "127.0.0.1"
    github.API = data["api"]
    ctx = ssl.create_default_context(cafile=data["env"]["SSL_CERT_FILE"])
    with httpx.Client(verify=ctx, trust_env=False) as http:

        class Access:
            client = http

            def grants(self, cfg, worker):
                assert [r["name"] for r in cfg["repositories"]] == ["demo/project"]
                return {"demo/project": "fixture-manager" if worker == "GitHubManager" else "fixture-grant"}

        def checkout(store, run, grants):
            folder, env, repos = workspace.prepare(store, run, grants, remote=lambda name: data["git"])
            assert Path(env.get("CODEX_HOME", Path(env["HOME"]) / ".codex")).resolve() == root / "home/.codex"
            return folder, {**env, **data["env"]}, repos

        runtime.supervise(store, run_id, apps=Access(), prepare=checkout)
