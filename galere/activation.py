"""Verify the shipped browser bundle and both Hermes WebApp connections."""

import hashlib
import json
import logging
import os
import re
import subprocess
import time
from pathlib import Path

from . import VERSION
from .store import NEWER_DATABASE, Error

ROOT = Path(__file__).resolve().parents[1]
RESTART = "Run hermes gateway restart, then reload the Galère tab."


def installed_build():
    """The dashboard manifest is shipped with the bundle, including for non-Git installs."""
    try:
        manifest = json.loads((ROOT / "dashboard/manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    build = manifest.get("build") if isinstance(manifest, dict) else None
    return build if isinstance(build, str) and re.fullmatch("[0-9a-f]{16}", build) else None


# A mounted router still points at the same path after a CLI replacement.
# Capture its own identity once while the package is being imported.
LOADED_BUILD = installed_build()


def file_build(root=None):
    """Recreate ui/build.mjs's fingerprint, including for installs without Git."""
    root = root or ROOT
    bundle = (root / "desktop/plugin.js").read_bytes()
    header, _, source = bundle.partition(b"\n")
    digest = hashlib.sha256(source)
    runtime = sorted(
        path.relative_to(root).as_posix()
        for path in (root / "galere").rglob("*")
        if path.suffix in {".md", ".py", ".yaml"} and path.is_file()
    )
    for name in ("plugin.yaml", "__init__.py", "dashboard/plugin_api.py", *runtime):
        digest.update(f"\0{name}\0".encode())
        digest.update((root / name).read_bytes())
    return header, digest.hexdigest()[:16]


def _verify_files(build, root=None):
    root = root or ROOT
    try:
        manifest = json.loads((root / "dashboard/manifest.json").read_bytes())
        if manifest["version"] != VERSION or manifest["build"] != build:
            return False
        return file_build(root) == (f'const GALERE_BUILD = "{build}";'.encode(), build)
    except (OSError, KeyError, TypeError, ValueError):
        return False


def _commit():
    if not (ROOT / ".git").exists():
        return ""
    options = dict(
        cwd=ROOT,
        timeout=5,
        text=True,
        stderr=subprocess.DEVNULL,
        env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
    )
    try:
        revision = subprocess.check_output(["git", "rev-parse", "--verify", "HEAD"], **options).strip()
        # A matching HEAD alone cannot rule out a partial file replacement.
        files = ("plugin.yaml", "__init__.py", "dashboard", "desktop", "galere")
        delta = subprocess.run(
            ["git", "diff", "--no-ext-diff", "--no-textconv", "--quiet", revision, "--", *files],
            **options,
        )
        if delta.returncode == 1:
            raise SystemExit(
                "Installed Galère files differ from their Git commit. "
                "Review local changes before reinstalling."
            )
        return revision if not delta.returncode else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _gateway(*args, request=""):
    """Read one-use credentials from Hermes. Never echo the output or start a gateway."""
    from hermes_cli.chat_launch import hermes_command

    arguments = ["gateway", *args, "--json"]
    command = hermes_command(arguments)
    if not Path(command[0]).is_file():
        # A source checkout can have a working venv entry point without
        # publishing the managed launcher. Use the same CLI as the scheduler.
        command = ["hermes", *arguments]
    reply = subprocess.run(
        command,
        capture_output=True,
        input=request,
        text=True,
        timeout=30,
    )
    if reply.returncode:
        raise SystemExit("No ready gateway. Check hermes gateway status and open Galère in hermes webapp.")
    return [json.loads(line) for line in reply.stdout.splitlines() if line.strip()]


def _plugin_status(attachment):
    """Ask the profile serving this one-use connection for its in-memory build."""
    from websockets.sync.client import connect

    with connect(
        attachment["url"],
        subprotocols=attachment["protocols"],
        proxy=None,
        open_timeout=10,
        close_timeout=2,
        logger=logging.Logger("galere.check", logging.CRITICAL + 1),
    ) as socket:
        if socket.subprotocol != attachment["protocol"]:
            raise ValueError
        socket.send(
            json.dumps(dict(jsonrpc="2.0", id=1, method="plugin.galere.webapp", params={"route": "status"}))
        )
        deadline = time.monotonic() + 10
        while (remaining := deadline - time.monotonic()) > 0:
            frame = json.loads(socket.recv(timeout=remaining))
            if frame.get("id") == 1 and "method" not in frame:
                break
        else:
            raise TimeoutError
        if frame.get("error", {}).get("code") == -32601:
            raise SystemExit("The gateway has no Galère check. Verify the plugin is enabled. " + RESTART)
        return frame["result"]


def _http_access(attachment):
    """Each native HTTP request needs a new, single-use Hermes ticket."""
    hello, ticket = _gateway("tickets", "--serve", request='{"id":1,"purpose":"native-http"}\n')
    endpoint = hello["endpoint"]
    if endpoint["instance_id"] != attachment["endpoint"]["instance_id"]:
        raise SystemExit("The gateway changed during the check. Run hermes galere-check again.")
    return endpoint["api_origin"], {"X-Hermes-Gateway-Ticket": ticket["ticket"]}


def _probe(attachment):
    import httpx

    plugin = _plugin_status(attachment)
    origin, headers = _http_access(attachment)
    response = httpx.get(
        origin + "/api/plugins/galere/status",
        headers=headers,
        timeout=10,
        trust_env=False,
    )
    if (
        response.status_code == 400
        and response.json() == {"detail": NEWER_DATABASE}
        and matches(plugin, LOADED_BUILD)
    ):
        # An older mount opens SQLite before returning its build. A genuine
        # downgrade must still fail, even if both loaded builds are identical.
        from . import host

        try:
            host.installation()
        except Error as exc:
            raise SystemExit(str(exc)) from exc
        return plugin, {"older_reader": True}
    response.raise_for_status()
    return plugin, response.json()


def _running(*, refresh_http=False):
    """Check both connections. Only an explicit request can change a stale HTTP mount."""
    (attachment,) = _gateway("attach")
    plugin, http = _probe(attachment)
    if (
        refresh_http
        and matches(plugin, LOADED_BUILD)
        and isinstance(http, dict)
        and (http.get("version") or http.get("older_reader"))
        and not matches(http, LOADED_BUILD)
    ):
        if http.get("installed_build") not in (None, LOADED_BUILD):
            raise SystemExit(
                "The HTTP API sees different files. Check the default profile and run the check again."
            )
        return _refresh_http(attachment)
    return plugin, http


def _refresh_http(attachment):
    """Use Hermes' plugin activation endpoint, then independently verify both connections."""
    import httpx

    from . import diagnostics, host

    store, staff = host.installation()
    if staff:
        raise SystemExit("Run hermes galere-check in the default Hermes profile.")
    try:
        with diagnostics.operation(store, "refresh_http", {}):
            print("Asking Hermes to reload the Galère HTTP API…", flush=True)
            diagnostics.step("Request Galère activation in the default Hermes profile")
            origin, headers = _http_access(attachment)
            if installed_build() != LOADED_BUILD or not _verify_files(LOADED_BUILD):
                diagnostics.step("The files changed during the check. Wait for installation to finish.")
                raise ValueError
            response = httpx.post(
                origin + "/api/dashboard/agent-plugins/activate",
                headers=headers,
                json={"name": "galere", "home": str(host.home(store))},
                timeout=60,
                trust_env=False,
            )
            if not response.is_success or response.json().get("ok") is not True:
                diagnostics.step("Hermes declined the reload. Check the default profile and Hermes version.")
                raise ValueError
            print("Checking the gateway and HTTP API again…", flush=True)
            diagnostics.step("Verify both builds on the same running gateway")
            (current,) = _gateway("attach")
            if current["endpoint"]["instance_id"] != attachment["endpoint"]["instance_id"]:
                diagnostics.step("The gateway changed. Run the installation check again.")
                raise ValueError
            plugin, http = _probe(current)
            if not matches(plugin, LOADED_BUILD) or not matches(http, LOADED_BUILD):
                diagnostics.step("The builds still differ. Restart the gateway when safe.")
                raise ValueError
            return plugin, http
    except Exception:
        raise SystemExit(
            "Could not confirm the HTTP API update. See Service → Installation → Verify a Galère update "
            "→ View API reloads. If necessary, run hermes gateway restart when safe."
        ) from None


def matches(report, disk):
    return (
        isinstance(report, dict)
        and report.get("version") == VERSION
        and report.get("build") == report.get("installed_build") == disk
    )


def check_parser(parser):
    parser.description = (
        "Compare the installed Galère build with the running Hermes gateway and WebApp API. "
        "Use the default profile. This check never starts or restarts Hermes."
    )
    parser.add_argument(
        "--expect", metavar="COMMIT", help="Also check the installed Git commit (7–40 hex digits)."
    )
    parser.add_argument(
        "--require-http",
        action="store_true",
        help="Fail if the standalone HTTP API is older, even when the WebApp can use the current plugin directly.",
    )
    parser.add_argument(
        "--refresh-http",
        action="store_true",
        help="If only the HTTP API is older, ask Hermes to reload it and verify both connections again.",
    )
    parser.add_argument(
        "--refresh-staff",
        action="store_true",
        help="Reload Galère in outdated, idle managed profiles and check them again. Leave active turns alone.",
    )
    parser.set_defaults(func=check_command)


def check_command(args):
    expected = args.expect
    if expected is not None and not re.fullmatch("[a-fA-F0-9]{7,40}", expected):
        raise SystemExit("Supply 7 to 40 hexadecimal digits from the intended Git commit.")
    disk = installed_build()
    if not disk or disk != LOADED_BUILD or not _verify_files(disk):
        raise SystemExit(
            "Galère files are incomplete or inconsistent. Check the installation source and reinstall."
        )
    commit = _commit()
    print(f"Galère {VERSION} · build {disk}" + (f" · commit {commit[:12]}" if commit else ""))
    if expected and not commit.lower().startswith(expected.lower()):
        raise SystemExit(
            "The expected commit could not be verified. Check the source and any pinned revision."
        )
    try:
        plugin, http = _running(refresh_http=args.refresh_http)
        if not isinstance(plugin, dict) or not isinstance(http, dict):
            raise ValueError
    except Exception:
        # Even a transport exception can include private connection information.
        raise SystemExit(
            "Cannot reach Galère. Check the default profile and hermes gateway status."
        ) from None

    if not matches(plugin, disk):
        raise SystemExit("The gateway is running a different Galère build. " + RESTART)
    if not (http.get("version") or http.get("older_reader")):
        raise SystemExit("Open Galère in hermes webapp and run this check again.")
    if not matches(http, disk):
        notice = "The standalone HTTP API is older. For direct HTTP access, run hermes galere-check --refresh-http."
        if args.require_http:
            raise SystemExit(notice)
        print("The gateway and WebApp match the installed build. The WebApp uses the gateway directly.")
        print(notice)
    else:
        print("The gateway, WebApp and HTTP API match the installed build.")
    from . import profiles

    profiles.check(disk, refresh=args.refresh_staff)
    print("Reload any Galère tab opened before the update.")
