"""Opt-in operator walkthrough of the committed plugin in a real Hermes terminal."""

import argparse
import base64
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import pexpect

from .native import prepare_launcher
from .test_github import key


def run(root, hermes):
    source = Path(__file__).resolve().parents[1]
    home = root / "home"
    downloads = home / "Downloads"
    downloads.mkdir(parents=True)
    env = dict(
        PATH=os.environ["PATH"],
        HOME=str(home),
        HERMES_HOME=str(root / "agent"),
        TERM="xterm-256color",
        LANG="C.UTF-8",
        TMPDIR=str(root),
        PYTHONNOUSERSITE="1",
        PYTHONDONTWRITEBYTECODE="1",
        GIT_ALLOW_PROTOCOL="file",
        GIT_TERMINAL_PROMPT="0",
        AWS_EC2_METADATA_DISABLED="true",
        HERMES_DISABLE_LAZY_INSTALLS="1",
    )

    prepare_launcher(root, hermes, env)

    def start(*args):
        return pexpect.spawn(
            str(hermes),
            list(args),
            cwd=str(root),
            env=env,
            encoding="utf-8",
            timeout=120,
            dimensions=(30, 80),
        )

    def done(child, success=True):
        child.expect(pexpect.EOF)
        child.close()
        assert (child.exitstatus == 0) == success, child.exitstatus

    with start("plugins", "install", source.as_uri(), "--enable") as install:
        install.expect_exact("Edit these now?")
        assert ".pem in hermes webapp" in install.before
        install.sendline("")
        done(install)
    print("PASS installer offers WebApp import before the optional settings editor")
    with start("plugins", "config", "galere") as editor:
        editor.expect_exact("GitHub keys")
        editor.send("\r")
        editor.expect_exact("New value (Enter keeps the current one)")
        assert "Press Enter" in editor.before and "hermes galere-import-key" in editor.before
        assert "Prerequisites" in editor.before
        editor.sendline("")
        editor.expect_exact("unchanged")
        editor.send("\x1b")
        done(editor)
    print("PASS optional editor explains how to skip and where to import")

    for command, phrase in [
        ("galere-check", "--expect COMMIT"),
        ("galere-import-key", "--app-id 123456 < app.pem"),
        ("galere-pulse", "Internal scheduler command"),
        ("galere-session", "hermes galere-session Developer abc1234 --take"),
    ]:
        result = subprocess.run(
            [hermes, command, "--help"],
            cwd=root,
            env=env,
            check=True,
            capture_output=True,
            timeout=60,
            text=True,
        )
        assert phrase in result.stdout
        if command == "galere-check":
            assert "--refresh-staff" in result.stdout and "--refresh-http" in result.stdout
        if command == "galere-import-key":
            assert "https://milyin.github.io/hermes-galere/docs/keys/" in result.stdout
    print("PASS help is available before supplying any key")
    with start("galere-check") as check:
        check.expect_exact("No ready gateway")
        check.expect_exact("hermes gateway status")
        done(check, False)
    print("PASS installation check reports an offline gateway without starting it")

    name = "example local key.pem"
    app_key = key()[1]
    pem = downloads / name
    pem.write_bytes(base64.b64decode(app_key))
    path = "~/Downloads/" + name
    with start("galere-import-key") as importer:
        importer.expect_exact("GitHub App ID (numeric)")
        importer.sendline("Iv1_example")
        importer.expect_exact("Client and installation IDs are separate")
        importer.expect_exact("GitHub App ID (numeric)")
        importer.sendline("17")
        importer.expect_exact("Path to downloaded .pem file (hidden)")
        importer.sendline("~/Downloads/missing-key.pem")
        importer.expect_exact("Try again")
        assert "missing-key.pem" not in importer.before
        importer.expect_exact("Path to downloaded .pem file (hidden)")
        importer.sendline(path)
        importer.expect_exact("Imported the key for GitHub App 17")
        assert name not in importer.before and app_key not in importer.before
        importer.expect_exact("Prerequisites")
        importer.expect_exact("Verify access")
        done(importer)
    pem.unlink()
    print("PASS corrected the ID and path in one session, then removed the download")

    pem.write_bytes(base64.b64decode(key()[1]))
    with start("galere-import-key", "--app-id", "17") as replace:
        replace.expect_exact("Path to downloaded .pem file (hidden)")
        replace.sendline(path)
        replace.expect_exact("across all projects? [y/N]")
        replace.sendline("")
        replace.expect_exact("Key unchanged")
        done(replace)
    with start("galere-import-key") as cancel:
        cancel.expect_exact("GitHub App ID (numeric)")
        cancel.sendcontrol("c")
        cancel.expect_exact("Import cancelled")
        done(cancel, False)
    settings = subprocess.run(
        [hermes, "plugins", "config", "galere"],
        cwd=root,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert ": set" in settings.stdout
    saved = (root / "agent/.env").read_text()
    assert app_key in saved and name not in saved and app_key not in settings.stdout + settings.stderr
    print("PASS declined rotation, cancelled import, retained the key and masked its value")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hermes", type=Path, default=shutil.which("hermes"))
    args = parser.parse_args()
    if not args.hermes:
        parser.error("Provide --hermes with a Hermes executable")
    with TemporaryDirectory(prefix="galere-terminal-") as tmp:
        run(Path(tmp), args.hermes.absolute())


if __name__ == "__main__":
    main()
