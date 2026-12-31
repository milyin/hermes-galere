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
from .native import Native, commit_fixture, git, isolated, until
from .native_browser import open_galere, webapp_context

REPO = "milyin/hermes-galere"
PATCHED = ("patched", "patched-cli")
CASES = ("fresh", "force", "update", "unopened", "repair", *PATCHED)
PREREQUISITES = {
    "git": "Git",
    "gh": "GitHub CLI (gh)",
    "codex": "Codex CLI",
    "copilot": "Copilot CLI",
    "ollama": "Ollama",
    "github": "GitHub App",
}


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
    assert PREREQUISITES.keys() <= checks.keys()
    assert all(checks[k]["configured"] for k in ("git", "gh", "codex"))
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
        statuses = []
        rpc = observe_gateway(page)

        def collect(response):
            if automatic(response):
                http.append(response)
            if urlsplit(response.url).path.endswith("/api/plugins/galere/status"):
                statuses.append(response)

        page.on("response", collect)
        try:
            with page.expect_response(request_for("view", "overview"), timeout=60000) as initial:
                app = open_galere(native, page, reload=reload)
            if label == "repair-new-browser" and initial.value.json().get("ok") is False:
                assert initial.value.status == 200 and initial.value.json().get("fields")
                expect(app.get_by_role("table", name="Prerequisites")).to_be_visible(timeout=60000)
                (probe,) = statuses
                assert probe.request.method == "GET" and probe.status == 200
                mounted = probe.json()
                assert mounted["build"] != mounted["installed_build"] == build
                print("PASS old HTTP overview refused settings, status confirmed stale build", flush=True)
            else:
                mounted = value(initial.value)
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
        expect(table.get_by_role("rowheader")).to_have_text(list(PREREQUISITES.values()))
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
        f"PASS {label} · PID {live_process(native)[0]} · {build} · {path} · "
        f"{len(PREREQUISITES)} rows, Codex ready",
        flush=True,
    )
    return direct


def install_local_patch(agent, package):
    """Activate a repair before opening a fresh gateway on this disposable install."""
    from galere import activation, host, profiles, repairs
    from galere.store import Store

    store = Store(agent / "plugin-data/galere")
    with (
        patch.object(host, "PACKAGE", package),
        patch.object(activation, "ROOT", package),
        patch.object(profiles, "reload_owner"),
    ):
        item = repairs.prepare(store, dict(title="Check technician instructions"))
        candidate = Path(item["path"])
        with (candidate / "galere/prompts/Technician.md").open("a") as out:
            out.write("\nLocal test instruction.\n")
        commit_fixture(candidate, "Local instruction")
        repairs.repair(
            store,
            "propose",
            dict(
                id=item["id"],
                diagnosis="Missing instruction",
                test="Read the technician prompt",
                before="Missing",
                after="Present",
                rollback="Restore the prompt",
                install=True,
            ),
        )
    assert not git(package, "status", "--porcelain")
    return store, item["id"]


def retest_local_patch(native, store, package, key):
    """Run the actual scheduler and managed Repair Service against a loopback model."""
    import yaml

    from galere import host
    from galere.config import Settings

    from .staff_provider import provider

    # Do not import the owner's model settings. Configure just the test provider.
    with patch.object(host, "PACKAGE", package), patch.object(host, "configure_profile"):
        name = host.provision(store, "RepairService")
    config = host.home(store) / "profiles" / name / "config.yaml"
    calls = [
        dict(action="help"),
        dict(action="repairs", data=dict(id=key)),
        dict(action="prepare", data=dict(title="Restore the instruction", replaces=key)),
    ]
    errors = []

    def staff(request):
        last = request["messages"][-1]
        if last["role"] == "tool":
            result = json.loads(last["content"])
            if not result["ok"]:
                errors.append(result["error"])
                return "Stopped after tool error."
            value = result["result"]
            if "path" in value and "id" in value:
                # The fixture stands in for the model's terminal editing its own checkout.
                path = Path(value["path"])
                assert path.resolve() == store.root / "repairs" / value["id"] / "candidate"
                prompt = path / "galere/prompts/Technician.md"
                original = prompt.read_text()
                assert "Overlapping upstream instruction." in original
                assert "Local test instruction." not in original
                prompt.write_text(original + "\nLocal test instruction.\n")
                assert "Local test instruction." in prompt.read_text()
                commit_fixture(path, "Keep upstream and restore the local instruction")
                return dict(
                    action="propose",
                    data=dict(
                        id=value["id"],
                        diagnosis="Local instruction is still required",
                        test="Check both prompt lines",
                        before="Only the upstream line",
                        after="Both instructions are present",
                        rollback="Restore the upstream prompt",
                    ),
                )
        return calls.pop(0) if calls else "Finished the correction."

    def completed():
        with store.transaction(read=True) as tx:
            return tx.one(
                """SELECT c.error FROM runs r JOIN completions c USING(request)
                WHERE r.worker='RepairService' AND json_extract(r.config,'$.review')=?""",
                key,
            )

    with provider(staff) as (model, dialogs):
        cfg = yaml.safe_load(config.read_text())
        cfg.update(model=model, model_catalog={"enabled": False})
        config.write_text(yaml.safe_dump(cfg))
        with store.transaction() as tx:
            tx.set_option("settings", Settings(cpu_percent=0, memory_mib=0).model_dump())
            tx.set_option("cron", dict(enabled=True))
        # Invoke two checks directly. Never install a persistent cron job.
        native.command("galere-pulse")
        result = until(completed, seconds=150)
        assert not result["error"] and not errors and not calls, (result, errors, calls)
        assert key in str(dialogs[0]["messages"])
        native.command("galere-pulse")
    with store.transaction(read=True) as tx:
        old = tx.one("SELECT * FROM repairs WHERE id=?", key)
        assert old["status"] == "superseded"
        assert tx.option("local-patch")["repairs"] == [old["details"]["replaced_by"]]
        assert not tx.one("SELECT 1 FROM runs WHERE handled=0")
    assert not git(package, "status", "--porcelain")
    assert "Local test instruction." in (package / "galere/prompts/Technician.md").read_text()
    print("PASS automatic reassessment installed a tested correction through the managed profile", flush=True)


def exercise(root, source, hermes, dist, engine, case, base, shots, systemd, published=False):
    agent, home = isolated(root, hermes, systemd)
    os.environ.update(
        HERMES_WEBAPP_DIST=str(dist),
        GIT_ALLOW_PROTOCOL="file:https" if published else "file",
        GIT_TERMINAL_PROMPT="0",
    )
    native = Native(root, hermes, systemd)
    if case in PATCHED or (case != "fresh" and not base):
        work = root / "next"
        git(root, "clone", "--no-hardlinks", "--quiet", str(source), str(work))
        prompt = work / "galere/prompts/Technician.md"
        original = prompt.read_text()
        if case in PATCHED:
            base = git(work, "rev-parse", "HEAD")
            prompt.write_text(original + "\nOverlapping upstream instruction.\n")
            commit_fixture(work, "Change the repaired file on the same version")
        else:
            # Exercise a fast-forward between two builds of the current format.
            prompt.write_text(original + "\nTemporary test instruction.\n")
            base = commit_fixture(work, "Create a different build for the installed gateway")
            prompt.write_text(original)
            commit_fixture(work, "Restore the release under test")
            assert git(work, "rev-parse", "HEAD^{tree}") == git(source, "rev-parse", "HEAD^{tree}")
        source = work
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

    prompt_resources = [
        path.relative_to(source)
        for directory in ("galere/prompts", "galere/templates")
        for path in (source / directory).rglob("*")
        if path.is_file()
    ]

    def verify_disk():
        assert git(package, "rev-parse", "HEAD") == target, "Wrong Git revision on disk"
        native.command("plugins", "doctor", "galere", "--ci")
        for resource in sorted(prompt_resources):
            assert (package / resource).read_bytes() == (source / resource).read_bytes(), resource
        return json.loads((package / "dashboard/manifest.json").read_text())["build"]

    if case != "fresh":
        old = git(remote, "rev-parse", "--verify", "--end-of-options", base + "^{commit}")
        assert old != target, "Use a different base for a live upgrade"
        install("--yes-deps", commit=old)
        if case in PATCHED:
            store, key = install_local_patch(agent, package)
        if case == "patched-cli":
            # A blanket Hermes update can also visit an already-current plugin.
            ref = "refs/replace/" + old
            active = git(package, "rev-parse", ref)
            native.command("plugins", "update", "galere", timeout=180)
            assert git(package, "rev-parse", "HEAD") == old
            assert git(package, "rev-parse", ref) == active
            assert not git(package, "status", "--porcelain")
            print("PASS same-revision update kept the repair active", flush=True)
    native.command("config", "set", "webapp.enabled", "true")
    with endpoint(lambda _: "unexpected turn") as (port, calls), sync_playwright() as pw:
        codex_home(home / ".codex", port)
        browser = launch(pw, engine)
        try:
            native.start()
            gateway = live_process(native)
            page = webapp_context(native, browser).new_page()
            opened = case in ("force", "update", "repair", *PATCHED)
            if opened:
                # The old service must have processed a request before the files change.
                with document_requests(page) as request_for:
                    with page.expect_response(request_for("view", "overview"), timeout=60000) as before:
                        app = open_galere(native, page)
                value(before.value)
                expect(app.get_by_role("heading", name="Connect your first repository")).to_be_visible()
                expect(app.get_by_text("No key", exact=True)).to_be_visible(timeout=90000)
                capture(app, shots, case + "-before")
            if case == "patched":
                git(remote, "update-ref", "refs/heads/main", target)
                app.get_by_role("button", name="Settings", exact=True).click()
                app.get_by_role("tab", name="Updates", exact=True).click()
                expect(app.get_by_text("1 active", exact=True)).to_be_visible()
                app.get_by_role("button", name="Check for updates").click()
                app.get_by_role("button", name="Update Galère").click(timeout=60000)
                with page.expect_response(
                    lambda r: (
                        urlsplit(r.url).path.endswith("/api/plugins/galere/action")
                        and r.request.post_data_json.get("action") == "update_plugin"
                    ),
                    timeout=250000,
                ) as response:
                    app.get_by_role("dialog", name="Update Galère").get_by_role(
                        "button", name="Update Galère"
                    ).click()
                assert value(response.value)["revision"] == target
            elif case in ("update", "patched-cli"):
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
            if case in PATCHED:
                assert not git(package, "--no-replace-objects", "status", "--porcelain")
                assert not git(package, "replace", "-l")
                with store.transaction(read=True) as tx:
                    assert not tx.option("local-patch")
                    assert tx.one("SELECT status FROM repairs WHERE id=?", key)["status"] == "reassessing"
                    assert tx.option("release")["revision"] == target
                print("PASS clean upstream release and durable automatic review", flush=True)
            if case == "fresh":
                install("--force")
                assert verify_disk() == build
                check_page(native, page, build, "fresh-reinstalled", shots, reload=True)
            page.context.close()
            if case == "repair":
                # A pre-allowance API can still serve status but rejects the new settings.
                from galere.store import Store

                with Store(agent / "plugin-data/galere").transaction() as tx:
                    tx.set_option("settings", {**tx.option("settings", {}), "codex_allowance_percent": 75})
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
            if case == "patched-cli":
                retest_local_patch(native, store, package, key)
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
    parser.add_argument("--case", choices=CASES, help="Run only this scenario (default: all)")
    parser.add_argument("--base", help="Local revision with the same database format to replace")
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
    if args.published and args.case != "fresh" and not args.base:
        parser.error("Provide a compatible --base for a published upgrade.")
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
