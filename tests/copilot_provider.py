"""Test-only login and catalog. Native Copilot receives only a loopback model provider."""

import json
import os
import shlex
import shutil
import sys
from pathlib import Path


def install_for_home(home, port, monkeypatch):
    """Share only the unpacked CLI package among homes in this pytest base."""
    package = home.parent / "copilot-pkg"
    package.mkdir(mode=0o700, exist_ok=True)
    cache = home / ".cache" / "copilot"
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "pkg").symlink_to(package, target_is_directory=True)
    install(home / "bin", port)
    monkeypatch.setenv("PATH", str(home / "bin") + os.pathsep + os.environ["PATH"])


def install(folder, port, *, login=True):
    """Place in the test PATH, resolving the genuine CLI before creating the launcher."""
    binary = shutil.which("copilot")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "copilot"
    command = [sys.executable, "-IB", str(Path(__file__).resolve()), str(port), binary or "", str(int(login))]
    path.write_text("#!/bin/sh\nexec " + shlex.join(command) + ' "$@"\n')
    path.chmod(0o700)


def catalog(login):
    # Exercise framing, notifications and non-ASCII byte counts. An account
    # name and a synthetic secret must never appear in readiness results.
    responses = {
        "auth.getStatus": {"isAuthenticated": login, "login": "private-fixture-account"},
        "user.settings.get": {"settings": {"model": {"value": "gpt-5.4"}}},
        "models.list": {
            "models": [
                {"id": "auto"},
                {"id": "no-effort"},
                {"id": "gpt-5.4", "supportedReasoningEfforts": ["low", "medium", "high"]},
            ]
        },
    }

    def send(row):
        data = json.dumps({"jsonrpc": "2.0", **row}, ensure_ascii=False).encode()
        sys.stdout.buffer.write(f"Content-Length: {len(data)}\r\n\r\n".encode() + data)
        sys.stdout.buffer.flush()

    while header := sys.stdin.buffer.readline():
        assert header.startswith(b"Content-Length: ")
        size = int(header.split(b":")[1])
        assert sys.stdin.buffer.readline() == b"\r\n"
        call = json.loads(sys.stdin.buffer.read(size))
        send({"method": "notice", "params": {"name": "Privé"}})
        send({"id": call["id"], "result": responses[call["method"]]})


def run():
    port, binary, login, *args = sys.argv[1:]
    assert 0 < int(port) < 65536
    assert "--allow-all" in args and "--sandbox" not in args
    assert "--sync-session=off" in args and "--disable-builtin-mcps" in args
    assert all(
        not os.environ.get(k)
        for k in ("GH_TOKEN", "GITHUB_TOKEN", "COPILOT_GITHUB_TOKEN", "GALERE_GITHUB_KEYS")
    )
    if "--headless" in args:
        assert "--stdio" in args and not any(a.startswith("--session-id") for a in args)
        assert not (Path(os.environ["GH_CONFIG_DIR"]) / "hosts.yml").exists()
        return catalog(login == "1")
    assert binary and str(Path(binary).resolve()) != str(Path(__file__).resolve())
    assert os.environ["COPILOT_ALLOW_ALL"] == "true"
    assert os.environ["COPILOT_DISABLE_LOGIN_SHELL_ENV"] == "1"
    if "--output-format" in args:
        assert (Path(os.environ["GH_CONFIG_DIR"]) / "hosts.yml").stat().st_mode & 0o777 == 0o600
        assert "--no-ask-user" in args
        assert "-p" not in args and "--prompt" not in args
    else:
        assert not (Path(os.environ["GH_CONFIG_DIR"]) / "hosts.yml").exists()
        assert any(a.startswith("--resume=") for a in args)
    os.environ.update(
        COPILOT_OFFLINE="true",
        COPILOT_PROVIDER_TYPE="openai",
        COPILOT_PROVIDER_WIRE_API="responses",
        COPILOT_PROVIDER_BASE_URL=f"http://127.0.0.1:{port}/v1",
        COPILOT_MODEL="gpt-5.4",
    )
    os.execv(binary, [binary, *args])


if __name__ == "__main__":
    run()
