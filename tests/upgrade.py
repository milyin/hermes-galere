"""Exercise fresh installs and live upgrades through the installed Hermes WebApp on Linux."""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import time
from contextlib import chdir, contextmanager
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from .browser_engine import add_browser_options, browser_target, launch
from .local_model import codex_home, endpoint
from .native import Native, isolated
from .native_browser import open_galere, webapp_context

# Last build before check_prerequisites existed. Its mounted API reproduced
# "Unknown operator command" after a successful install and Plugin Doctor.
BASE = "605920f797f2bbe7768b947444b62e46698add0d"
PREREQUISITES = "37de479ae503e458d2d1195cbda765bdc6698d18"
REPO = "milyin/hermes-galere"
CASES = ("fresh", "force", "update", "unopened", "repair")


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args], text=True, timeout=60).strip()


@contextmanager
def document_requests(page):
    """Match only Galère requests that started in the new main document.

    The previous tab keeps polling during a CLI reinstall. Its queued overview
    response can be delivered during reload, after Chromium has discarded the
    body. A completion time or the main Frame alone cannot identify its document.
    """
    mounted = False
    observed = {}

    def navigated(frame):
        nonlocal mounted
        if frame == page.main_frame:
            mounted = True

    def sent(req):
        if not mounted or req.method != "POST":
            return
        path = urlsplit(req.url).path
        if "/api/plugins/galere/" in path:
            observed[req] = path.rsplit("/", 1)[-1], req.post_data_json.get("action")

    def request_for(route, action):
        return lambda response: observed.get(response.request) == (route, action)

    page.on("framenavigated", navigated)
    page.on("request", sent)
    try:
        yield request_for
    finally:
        page.remove_listener("request", sent)
        page.remove_listener("framenavigated", navigated)
        observed.clear()


def value(response):
    assert response.status == 200, f"Galère HTTP {response.status}"
    body = response.json()
    assert body.get("ok") is True, "Galère rejected the request: " + str(body.get("error"))[:180]
    return body["value"]


def observe_gateway(page):
    """Keep only the two setup requests. Other frames can contain private Hermes state."""
    results = {"overview": [], "check_prerequisites": []}

    def watch(socket):
        requests = {}

        def sent(data):
            if not isinstance(data, str) or "plugin.galere.webapp" not in data:
                return
            frame = json.loads(data)
            if frame.get("method") == "plugin.galere.webapp":
                body = frame["params"]["body"]
                if body.get("action") in results:
                    requests[frame["id"]] = body["action"], body["build"]

        def received(data):
            if not requests or not isinstance(data, str):
                return
            try:
                frame = json.loads(data)
            except ValueError:
                return
            if isinstance(frame, dict) and frame.get("id") in requests and "method" not in frame:
                name, build = requests.pop(frame["id"])
                results[name].append((build, frame.get("result")))

        socket.on("framesent", sent)
        socket.on("framereceived", received)

    page.on("websocket", watch)
    return results


def check_response(result):
    checks = result["checks"]
    assert set(checks) == {"git", "gh", "codex", "copilot", "github", "approval"}
    assert all(checks[k]["configured"] for k in ("git", "gh", "codex"))
    assert checks["approval"]["configured"], "Codex requested interactive command approvals"
    assert not checks["github"]["available"] and not result["ready"] and not result["can_restore"]


def live_process(native):
    """systemd-run and the actual gateway can have different PIDs."""
    data = json.loads((native.root / "agent/gateway.pid").read_text())
    return data["pid"], data["start_time"]


def capture(app, shots, label):
    if shots:
        # Keep the report limited to Galère's setup panel. The rest of
        # Hermes may contain profile names, transient banners or launch data.
        app.locator(".gl-panel:has(.gl-checklist)").screenshot(
            path=shots / (label + ".png"), animations="disabled"
        )


def check_page(native, page, build, label, shots, *, reload=False):
    """Check both the automatic request and the operator's Check again action."""
    with document_requests(page) as request_for:
        automatic = request_for("action", "check_prerequisites")
        http = []
        rpc = observe_gateway(page)

        def collect(response):
            if automatic(response):
                http.append(response)

        page.on("response", collect)
        try:
            with page.expect_response(request_for("view", "overview"), timeout=60000) as initial:
                app = open_galere(native, page, reload=reload)
            response = initial.value
            if response.status == 200 and response.json() == {
                "ok": False,
                "error": "This data needs a newer Galère. Restore the matching plugin version.",
            }:
                # The stale mount cannot open the migrated SQLite database.
                # Require the verified gateway to serve the overview and both checks.
                mounted = {}
                print("Observed the old HTTP reader after the database upgrade", flush=True)
            else:
                mounted = value(response)
            return verify_setup(native, app, page, build, label, shots, mounted, http, rpc)
        finally:
            page.remove_listener("response", collect)


def verify_setup(native, app, page, build, label, shots, mounted, http, rpc):
    direct = not (mounted.get("build") == mounted.get("installed_build") == build)
    if label.startswith("fresh-") or label.endswith("-restarted"):
        assert not direct, "The dashboard must be current on a clean start"

    def gateway_value(name, index):
        client, reply = rpc[name][index]
        assert client == build, "Browser bundle differs from disk"
        assert reply and reply.get("ok") is True, f"Gateway rejected {name}"
        return reply["value"]

    def verify_request(index):
        deadline = time.monotonic() + 100
        while len(http) + len(rpc["check_prerequisites"]) <= index:
            assert not app.locator(".gl-update, [role=alert]").count(), "Setup failed before checks completed"
            assert time.monotonic() < deadline, "Missing prerequisite response"
            page.wait_for_timeout(100)
        if direct:
            assert not http, "The stale dashboard received a command"
            overview = gateway_value("overview", 0)
            assert overview["build"] == overview["installed_build"] == build
            check_response(gateway_value("check_prerequisites", index))
        else:
            assert not rpc["check_prerequisites"]
            assert http[index].request.post_data_json.get("build") == build, (
                "Browser bundle differs from disk"
            )
            check_response(value(http[index]))

    def verify_table():
        table = app.get_by_role("table", name="Prerequisites")
        expect(table).to_have_attribute("aria-busy", "false")
        expect(table.get_by_role("rowheader")).to_have_text(
            ["Git", "GitHub CLI (gh)", "Codex CLI", "Copilot CLI", "GitHub App"]
        )
        expect(table).not_to_contain_text("—")
        expect(table.get_by_role("link", name="full access", exact=True)).to_be_visible()
        expect(table.get_by_text("No key", exact=True)).to_be_visible()
        expect(app.get_by_role("button", name="Connect a project")).to_be_disabled()
        expect(app.get_by_role("button", name="Restore backup")).to_be_disabled()
        expect(app.get_by_role("button", name="Set up GitHub App")).to_be_enabled()
        expect(app.get_by_role("alert")).to_have_count(0)

    verify_request(0)
    verify_table()
    app.get_by_role("button", name="Check again", exact=True).click()
    verify_request(1)
    verify_table()
    assert len(http) + len(rpc["check_prerequisites"]) == 2, "Unexpected duplicate checks"
    capture(app, shots, label)
    path = "gateway RPC" if direct else "HTTP"
    print(
        f"PASS {label} · PID {live_process(native)[0]} · {build} · {path} · five rows, Codex ready",
        flush=True,
    )
    return direct


def previous_release(native, page, shots):
    """Observe the original failed response, then repair this same live installation."""
    with document_requests(page) as request_for:
        with page.expect_response(request_for("action", "check_prerequisites"), timeout=95000) as first:
            app = open_galere(native, page, reload=True)
    response = first.value
    assert response.status == 200
    body = response.json()
    if body.get("ok") is True:
        # A future host may remount these older releases on its own.
        expect(app.get_by_text("No key", exact=True)).to_be_visible()
        print("Hermes refreshed the earlier API itself", flush=True)
    else:
        assert body.get("ok") is False and "Unknown operator command" in body["error"]
        expect(app.get_by_role("alert")).to_contain_text("Unknown operator command")
        expect(app.get_by_role("table", name="Prerequisites")).to_contain_text("—")
        print("Reproduced HTTP 200 with 'Unknown operator command' on 37de479", flush=True)
    capture(app, shots, "repair-before")


def exercise(root, source, hermes, dist, engine, case, base, shots, systemd, published=False):
    agent, home = isolated(root, hermes, systemd)
    os.environ.update(
        HERMES_WEBAPP_DIST=str(dist),
        GIT_ALLOW_PROTOCOL="file:https" if published else "file",
        GIT_TERMINAL_PROMPT="0",
    )
    native = Native(root, hermes, systemd)
    # Both CLI paths consume the same moving main branch. A pinned --ref would
    # silently keep the old revision, and a public repository would change over time.
    remote = root / "hermes-galere.git"
    git(root, "clone", "--bare", "--no-hardlinks", "--quiet", str(source), str(remote))
    target = git(remote, "rev-parse", "HEAD")
    git(remote, "symbolic-ref", "HEAD", "refs/heads/main")
    if published:
        head = git(root, "ls-remote", "--exit-code", f"https://github.com/{REPO}.git", "HEAD")
        assert head.split()[0] == target, "Public HEAD differs from the checked-out release"
    package = agent / "plugins/galere"

    def install(*flags, commit=target):
        if published and commit == target:
            origin = REPO
        else:
            # Keep the older builds unpinned even for a public release test.
            # A --ref pin would persist when the operator runs --force.
            git(remote, "update-ref", "refs/heads/main", commit)
            origin = remote.as_uri()
        native.command("plugins", "install", origin, "--enable", *flags, timeout=180)
        assert git(package, "rev-parse", "HEAD") == commit, "Wrong Git revision on disk"

    def verify_disk():
        assert git(package, "rev-parse", "HEAD") == target, "Wrong Git revision on disk"
        native.command("plugins", "doctor", "galere", "--ci")
        return json.loads((package / "dashboard/manifest.json").read_text())["build"]

    if case != "fresh":
        if case == "repair":
            base = BASE
        old = git(remote, "rev-parse", "--verify", "--end-of-options", base + "^{commit}")
        assert old != target, "Use a different base for a live upgrade"
        install("--yes-deps", commit=old)
    native.command("config", "set", "webapp.enabled", "true")
    with endpoint(lambda _: "unexpected turn") as (port, calls), sync_playwright() as pw:
        codex_home(home / ".codex", port)
        browser = launch(pw, engine)
        try:
            native.start()
            gateway = live_process(native)
            page = webapp_context(native, browser).new_page()
            opened = case in ("force", "update", "repair")
            if opened:
                # The old service must have processed a request before the files change.
                with document_requests(page) as request_for:
                    with page.expect_response(request_for("view", "overview"), timeout=60000) as before:
                        app = open_galere(native, page)
                value(before.value)
                expect(app.get_by_role("heading", name="Connect your first repository")).to_be_visible()
                if app.get_by_role("table", name="Prerequisites").count():
                    expect(app.get_by_text("No key", exact=True)).to_be_visible(timeout=90000)
            if case == "repair":
                install("--force", commit=PREREQUISITES)
                native.command("plugins", "doctor", "galere", "--ci")
                previous_release(native, page, shots)
            if case == "update":
                git(remote, "update-ref", "refs/heads/main", target)
                native.command("plugins", "update", "galere", timeout=180)
            elif case == "fresh":
                install()
            else:
                install("--force")
            build = verify_disk()
            if case == "fresh":
                # This also exercises verification immediately after installation,
                # before a browser has loaded the new build.
                assert "match the installed build" in native.command("galere-check", "--require-http")
            check_page(native, page, build, case + "-live", shots, reload=opened)
            if case == "fresh":
                install("--force")
                assert verify_disk() == build
                check_page(native, page, build, "fresh-reinstalled", shots, reload=True)
            page.context.close()
            # A fresh browser alone did not repair the original failure.
            page = webapp_context(native, browser).new_page()
            direct = check_page(native, page, build, case + "-new-browser", shots)
            page.context.close()
            report = native.command("galere-check", "--expect", target)
            assert "match the installed build" in report
            assert ("standalone HTTP API is older" in report) == direct
            if direct and case == "repair":
                strict = subprocess.run(
                    [hermes, "galere-check", "--require-http"],
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                assert strict.returncode and "standalone HTTP API is older" in strict.stdout + strict.stderr
                print("PASS strict HTTP verification refused the old API", flush=True)
                refreshed = native.command(
                    "galere-check", "--refresh-http", "--require-http", "--expect", target
                )
                assert "WebApp and HTTP API match" in refreshed, refreshed
                assert "WebApp and HTTP API match" in native.command("galere-check", "--require-http")
                page = webapp_context(native, browser).new_page()
                assert not check_page(native, page, build, "repair-refreshed", shots)
                page.context.close()
                print("PASS Hermes refreshed the standalone API on the same running gateway", flush=True)
            assert live_process(native) == gateway and native.gateway.poll() is None
            # Never mask a failed live upgrade with a successful restart.
            native.stop()
            native.start()
            page = webapp_context(native, browser).new_page()
            check_page(native, page, build, case + "-restarted", shots)
            assert "match the installed build" in native.command("galere-check", "--require-http")
            assert not calls, "Checking setup must not submit any model turns"
        finally:
            try:
                native.stop()
            finally:
                browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hermes", type=Path, default=shutil.which("hermes"))
    parser.add_argument("--webapp-dist", type=Path, required=True)
    parser.add_argument("--case", choices=CASES, help="Run only this scenario (default: all five)")
    parser.add_argument("--base", default=BASE, help="Local Git revision to replace")
    parser.add_argument(
        "--published",
        action="store_true",
        help="Download and run the public GitHub release. Select fresh, force or repair.",
    )
    parser.add_argument("--screenshots", type=Path, help="Save screenshots of the disposable setup page")
    parser.add_argument(
        "--systemd", action="store_true", help="Run the test gateway in a temporary user unit"
    )
    add_browser_options(parser, required=True)
    args = parser.parse_args()
    if args.published and args.case not in {"fresh", "force", "repair"}:
        parser.error("--published requires --case fresh, force or repair and public HEAD checked out.")
    if not args.hermes or not (args.webapp_dist / "index.html").is_file():
        parser.error("Provide the installed Hermes CLI and a built WebApp renderer.")
    target = browser_target(parser, args)
    if args.screenshots:
        args.screenshots = args.screenshots.resolve()
        args.screenshots.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).resolve().parents[1]
    hermes, dist = str(args.hermes.absolute()), args.webapp_dist.resolve()
    for case in [args.case] if args.case else CASES:
        print(f"Testing {case} from committed sources", flush=True)
        with tempfile.TemporaryDirectory(prefix="galere-upgrade-") as tmp, patch.dict(os.environ), chdir(tmp):
            exercise(
                Path(tmp),
                source,
                hermes,
                dist,
                target,
                case,
                args.base,
                args.screenshots,
                args.systemd,
                args.published,
            )


if __name__ == "__main__":
    main()
