"""Opt-in native installation and gateway restart test.

Use the Python environment of a Hermes source checkout. Every invocation gets a
disposable HOME, HERMES_HOME, plugin source, Git remote and Codex configuration.
No account, paid model or live repository is needed. See docs/TESTING.md.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import yaml

from .browser_engine import add_browser_options, browser_target


def until(probe, *, seconds=90):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = probe()
        if result:
            return result
        time.sleep(0.2)
    raise AssertionError("Native test timed out waiting for " + probe.__name__)


def prepare_launcher(root, hermes, env):
    """Provision a managed Hermes launcher's dependencies only in the new disposable home."""
    for key, name in (("HERMES_HOME", "agent"), ("HOME", "home")):
        if Path(env[key]).resolve() != root.resolve() / name:
            raise RuntimeError("The test launcher needs its own isolated home.")
    client = dict(env=env, cwd=root, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    probe = subprocess.run([hermes, "--help"], **client, timeout=90)
    if not probe.returncode:
        return
    if "no dependency environment is committed" not in probe.stderr + probe.stdout:
        raise RuntimeError("Cannot start Hermes with an empty HOME. Check the --hermes executable.")
    print("Preparing the Hermes runtime in the disposable test home", flush=True)
    subprocess.run([hermes, "pm", "repair"], **client, check=True, timeout=300)


def isolated(root, hermes, systemd=False):
    """Only subprocesses in this disposable test use the external doubles."""
    folder = root / "bin"
    folder.mkdir()
    temp = root / "tmp"
    temp.mkdir()
    agent = root / "agent"
    home = root / "home"
    for path in (agent, home):
        path.mkdir(mode=0o700)
    env = dict(
        PATH=str(folder) + os.pathsep + os.environ["PATH"],
        HOME=str(home),
        TMPDIR=str(temp),
        HERMES_HOME=str(agent),
        CODEX_HOME=str(home / ".codex"),
        COPILOT_HOME=str(home / ".copilot"),
        PYTHONNOUSERSITE="1",
        PYTHONDONTWRITEBYTECODE="1",
        AWS_EC2_METADATA_DISABLED="true",
        HERMES_DISABLE_LAZY_INSTALLS="1",
        LANG="C.UTF-8",
    )
    if systemd:
        env["XDG_RUNTIME_DIR"] = os.environ["XDG_RUNTIME_DIR"]
        if os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            env["DBUS_SESSION_BUS_ADDRESS"] = os.environ["DBUS_SESSION_BUS_ADDRESS"]
    (folder / "hermes").symlink_to(hermes)
    prepare_launcher(root, hermes, env)
    os.environ.clear()
    os.environ.update(env)
    os.chdir(root)
    return agent, home


class Native:
    def __init__(self, root, hermes, systemd=False):
        self.root = root
        self.hermes = hermes
        self.gateway = None
        self.unit = root.name + ".service" if systemd else None
        # Snapshot just the isolated environment, before fixture keys exist.
        self.gateway_env = dict(os.environ)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]

    def command(self, *args, timeout=120, message=None):
        result = subprocess.run(
            [self.hermes, *args],
            cwd=self.root,
            capture_output=True,
            stdin=subprocess.DEVNULL if message is None else None,
            input=message,
            text=True,
            timeout=timeout,
        )
        if result.returncode:
            (self.root / "command.log").write_text(result.stdout + "\n" + result.stderr)
            raise RuntimeError(f"Hermes command {args[0]} exited {result.returncode}")
        return result.stdout

    def start(self):
        argv = [self.hermes, "gateway", "run", "--listen", f"127.0.0.1:{self.port}"]
        if self.unit:
            argv = [
                "systemd-run",
                "--user",
                "--quiet",
                "--collect",
                "--pipe",
                "--wait",
                "--property=KillMode=mixed",
                "--property=TimeoutStopSec=15s",
                "--property=RuntimeMaxSec=900s",
                "--unit=" + self.unit,
                "--working-directory=" + str(self.root),
                "--",
                "/usr/bin/env",
                "-i",
                *(k + "=" + v for k, v in self.gateway_env.items()),
                *argv,
            ]
        with (self.root / "gateway.log").open("a") as log:
            self.gateway = subprocess.Popen(
                argv,
                env=self.gateway_env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

        def ready():
            if self.gateway.poll() is not None:
                raise RuntimeError("The disposable gateway exited. See gateway.log")
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=1):
                    return True
            except OSError:
                return False

        until(ready)
        print("Gateway ready", self.gateway.pid)

    def stop(self):
        if self.gateway and self.gateway.poll() is None:
            if self.unit:
                subprocess.run(["systemctl", "--user", "stop", self.unit], check=True, timeout=40)
            else:
                self.gateway.send_signal(signal.SIGTERM)
            try:
                self.gateway.wait(45)
            except subprocess.TimeoutExpired:
                self.gateway.kill()
                self.gateway.wait(10)
                raise
            print("Gateway stopped", self.gateway.pid)


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args], text=True, timeout=60).strip()


def commit_fixture(work, message):
    """Give each instrumented build its own identity without importing it into this process."""
    digest = subprocess.check_output(
        [sys.executable, "-c", "from galere.activation import file_build; print(file_build()[1])"],
        cwd=work,
        text=True,
    ).strip()
    manifest = work / "dashboard/manifest.json"
    data = json.loads(manifest.read_text())
    bundle = work / "desktop/plugin.js"
    header, source = bundle.read_text().split("\n", 1)
    assert header == f'const GALERE_BUILD = "{data["build"]}";'
    bundle.write_text(f'const GALERE_BUILD = "{digest}";\n' + source)
    manifest.write_text(json.dumps({**data, "build": digest}, indent=2) + "\n")
    subprocess.run(["git", "add", "__init__.py", "galere", "desktop", "dashboard"], cwd=work, check=True)
    subprocess.run(
        ["git", "-c", "user.name=Tester", "-c", "user.email=test@example.org", "commit", "-qm", message],
        cwd=work,
        check=True,
    )
    return git(work, "rev-parse", "HEAD")


def fixture_clone(root, source, live_upgrade):
    """Redirect the external HTTP and Git transports in an unshared test build only.

    The native launcher, cron script and supervisor are unmodified. Hermes can
    prioritize its own executable over PATH, so an external command shim would
    silently stop isolating the test.
    """
    local = root / "hermes-galere.git"
    work = root / "fixture-build"
    subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(source), str(work)], check=True)
    entry = work / "__init__.py"
    original = entry.read_text()
    assert original.count("supervise(store, args.run)") == 1
    entry.write_text(
        original.replace(
            "supervise(store, args.run)",
            "from .galere.fixture_external import run_fixture\n        run_fixture(store, args.run)",
        )
    )
    github = work / "galere/github.py"
    original = github.read_text()
    assert original.count("response = client.request(") == 1
    github.write_text(
        original.replace(
            "response = client.request(",
            "from .fixture_external import send\n        response = send(client,",
        )
    )
    # The interactive terminal reuses the same checkout without going through a supervisor.
    workspace = work / "galere/workspace.py"
    original = workspace.read_text()
    remote = 'return "https://github.com/" + name + ".git"'
    assert original.count(remote) == 1
    workspace.write_text(
        original.replace(remote, 'from .fixture_external import fixture\n    return fixture()[1]["git"]')
    )
    shutil.copyfile(source / "tests/native_external.py", work / "galere/fixture_external.py")
    first = commit_fixture(work, "Inject loopback services into disposable test build")
    if live_upgrade:
        # A Python-only update on the same release number must still be detected.
        with entry.open("a") as out:
            out.write("\n# Second disposable build\n")
        commit_fixture(work, "Change only Python while the gateway is running")
    subprocess.run(["git", "clone", "-q", "--bare", "--no-hardlinks", str(work), str(local)], check=True)
    return local, first


def update_during_turn(native, store, package, local, entry):
    """Use the managed Repair Service's investigation while a real Worker waits on its model."""
    from galere import repairs

    candidate = Path(entry["details"]["path"])
    upstream = native.root / "fixture-build"
    for path in (candidate, upstream):
        with (path / "galere/prompts/Technician.md").open("a") as out:
            out.write("\nLocal test instruction.\n")
    commit_fixture(candidate, "Restore Technician instruction")
    with (upstream / "__init__.py").open("a") as out:
        out.write("\n# Additional upstream change\n")
    target = commit_fixture(upstream, "Include the repair and another change")
    before = git(package, "rev-parse", "HEAD")
    repair = repairs.repair(
        store,
        "propose",
        dict(
            id=entry["id"],
            diagnosis="Missing instruction",
            test="Read the Technician prompt",
            before="Missing",
            after="Present",
            rollback="Restore the prompt",
            install=True,
        ),
    )
    assert repair["applied_build"] and git(package, "rev-parse", "HEAD") == before
    assert not git(package, "status", "--porcelain")
    git(local, "fetch", "--quiet", str(upstream), "HEAD:refs/heads/main")
    native.command("plugins", "update", "galere", timeout=180)
    assert git(package, "rev-parse", "HEAD") == target != before
    assert not git(package, "--no-replace-objects", "status", "--porcelain")
    native.command("galere-pulse")
    with store.transaction(read=True) as tx:
        assert tx.one("SELECT status FROM repairs WHERE id=?", entry["id"])["status"] == "closed"
        assert tx.option("release")["revision"] == target and not tx.option("local-patch")


def run(root, source, hermes, browser=None, dist=None, systemd=False, live_upgrade=False, copilot=False):
    agent, home = isolated(root, hermes, systemd)
    if dist:
        os.environ["HERMES_WEBAPP_DIST"] = str(dist)
    during_turn = live_upgrade and not browser
    local, first = fixture_clone(root, source, live_upgrade and not during_turn)
    if during_turn:
        # A detached test checkout still needs a moving, unpinned installation source.
        git(local, "update-ref", "refs/heads/main", first)
        git(local, "symbolic-ref", "HEAD", "refs/heads/main")
    native = Native(root, hermes, systemd)
    pin = ["--ref", first] if live_upgrade and not during_turn else []
    native.command("plugins", "install", local.as_uri(), "--enable", "--yes-deps", *pin)
    if browser:
        native.command("config", "set", "webapp.enabled", "true")
    package = agent / "plugins/galere"
    assert (package / "plugin.yaml").is_file()
    sys.path.insert(0, str(package))
    from galere import documents, host, logs, runtime, workspace
    from galere.projects import History
    from galere.scheduler import slots
    from galere.service import Service

    from .fake import ISSUE, project
    from .local_github import local_github
    from .local_model import codex_home, endpoint
    from .staff_provider import provider
    from .test_delivery import Script

    assert host.PACKAGE == package
    store, _ = host.installation()
    assert store.root == agent / "plugin-data/galere"
    app = Service(store)
    # Other builds can saturate the runner during a 100 ms CPU sample.
    # Test CPU admission separately with a controlled probe. Keep disk and memory limits.
    app.operator("settings", dict(settings=dict(cpu_percent=0)))
    # Seed the first project before the local GitHub and model servers start.
    # The browser connects a second one through the public creation endpoint.
    workers = documents.seed()["workers"]
    if copilot:
        workers["Reviewer"]["harness"] = "copilot"
    project_id = app.projects.create(
        project(
            name="Port test",
            workers=workers,
            schedules={
                "intake": dict(agent="GitHubManager", cron="*/10 * * * *", enabled=False),
                "plan": dict(
                    agent="Architect", assignment="plan", cron="0 9 * * *", enabled=False, prompt="Plan test"
                ),
                "quality": dict(agent="Reviewer", cron="0 21 * * *", enabled=False, prompt="Reviewer test"),
            },
        )
    )
    print("Installed Galère into an empty home. Project", project_id)
    profiles = {}
    for role in ("GitHubManager", "ProjectManager", "Technician", "RepairService"):
        profiles[role] = app.operator("profile", dict(role=role, project=project_id))
        print("Managed profile", role)
    entered = threading.Event()
    release = threading.Event()
    script = Script(store)
    scheduled = []
    memory = "Use make check-fixture for this particular project."
    replacement = "Apply these instructions to newly dispatched cards."

    def worker(request):
        if not entered.is_set():
            entered.set()
            assert release.wait(240 if during_turn else 140)
        live = state("SELECT * FROM runs WHERE handled=0 AND kind='worker'")
        if live is None:
            from .native_session import interactive_reply

            return interactive_reply(request)
        if live["purpose"] == "schedule":
            thread = state("SELECT thread FROM sessions WHERE id=?", live["session"])["thread"]
            scheduled.append((live["worker"], thread, str(request["input"])))
            return json.dumps(dict(request=live["request"], status="ready", memory=memory))
        if live["context"]["links"].get("task") == "work:session-test":
            if live["purpose"] == "dialogue":
                assert "Explain your result" in str(request["input"])
                return "I checked the same workspace and reproduced the problem."
            assert replacement in str(request["input"])
            return json.dumps(
                dict(request=live["request"], status="blocked", reason="Waiting for operator input.")
            )
        assert replacement not in str(request["input"])
        return script(request)

    tools = []
    errors = []

    def staff(request):
        last = request["messages"][-1]
        if "Operator request to reconcile a YAML template merge" in str(last):
            return json.dumps(dict(reason="Respect the project capacity.", resolutions=["slots: 2"]))
        if last["role"] == "tool":
            try:
                result = json.loads(last["content"])
                if not result.get("ok"):
                    errors.append(result.get("error"))
            except (TypeError, ValueError):
                errors.append("Unexpected tool output")
        if tools:
            return tools.pop(0)
        return "Administrative pass complete."

    def state(query, *p):
        with store.transaction(read=True) as tx:
            return tx.one(query, *p)

    def saved(run):
        return state("SELECT * FROM completions WHERE request=?", run["request"])

    def successful(run):
        def finished():
            if errors:
                raise AssertionError(errors)
            result = state("SELECT * FROM runs WHERE id=?", run["id"])
            if result["handled"]:
                assert result["state"] == "finished", logs.transcript(store, result)
                return True
            completion = saved(run)
            if completion:
                assert not completion["error"], logs.transcript(store, result)
            return completion

        until(finished)

    def pulse():
        native.command("-p", "default", host.PULSE)

    def owner(action, **data):
        # This process predates the key import. Both startup checks need the same
        # isolated profile scope as a new Hermes request.
        from agent.secret_scope import build_profile_secret_scope, reset_secret_scope, set_secret_scope

        scope = set_secret_scope(build_profile_secret_scope(agent))
        try:
            return app.operator(action, data)
        finally:
            reset_secret_scope(scope)

    def manager(action, data):
        tools.extend([dict(action="help"), dict(action="cards"), dict(action=action, data=data)])
        key = app.operator("run", dict(project=project_id, job="intake"))
        assert key, state("SELECT outcome,reason FROM occurrences WHERE job='intake' ORDER BY due DESC")
        successful(state("SELECT * FROM runs WHERE id=?", key))
        assert not tools and not errors
        print("Manager completed", action)

    try:
        with (
            local_github(root) as api,
            endpoint(worker) as (port, calls),
            provider(staff) as (model, dialogs),
        ):
            assert os.environ["HERMES_HOME"] == str(agent)
            pem = home / "Downloads" / "fixture app.pem"
            pem.parent.mkdir(mode=0o700)
            pem.write_bytes(api.app_pem())
            pem.chmod(0o600)
            imported = native.command("galere-import-key", "--app-id", "1", message=pem.read_text())
            pem.unlink()
            assert "Imported" in imported and api.app_secret() not in imported
            credentials = host.credential_store()
            assert json.loads(credentials.get(host.KEYS)) == {"1": api.app_secret()}
            print("PASS Hermes saved the key and read it back after deleting the download.")
            refused = subprocess.run(
                [hermes, "-p", profiles["Technician"], "galere-import-key", "--app-id", "1", "--replace"],
                input=api.app_pem(),
                capture_output=True,
                timeout=60,
            )
            assert refused.returncode and b"default Hermes profile" in refused.stderr + refused.stdout
            assert api.app_secret().encode() not in refused.stderr + refused.stdout
            assert api.app_pem().splitlines()[1] not in refused.stderr + refused.stdout
            print("PASS managed Staff cannot import GitHub keys")
            script.api = api
            (root / "fixture.json").write_text(json.dumps(dict(api=api.base, env=api.env, git=api.git.url)))
            codex_home(home / ".codex", port)
            if copilot:
                from .copilot_provider import install

                install(root / "bin", port)
                assert (
                    app.operator("check_tools", {"project": project_id})["harnesses"]["copilot"]["model"]
                    == "gpt-5.4"
                )
                print("PASS checked both CLIs without a model turn")
            for name in profiles.values():
                path = agent / "profiles" / name / "config.yaml"
                cfg = yaml.safe_load(path.read_text())
                cfg.update(model=model, model_catalog={"enabled": False})
                path.write_text(yaml.safe_dump(cfg))
            access = app.operator("check_tools", {})
            assert access.pop("models")
            assert access == dict(model="local-transport-only", access="dangerFullAccess", approval="never")
            print("PASS unattended Codex access without personal permission settings")
            native.start()
            # Use an operator request without the Staff prompt assembled for cron.
            # The interactive hook must supply the role and project context.
            current = state("SELECT config,revision FROM projects WHERE id=?", project_id)
            instruction = "Use the isolated smoke test."
            current["config"]["instructions"] = instruction
            tools.extend(
                [
                    dict(action="help"),
                    dict(action="configuration"),
                    dict(action="configure", data=current),
                    dict(action="history"),
                ]
            )
            native.command(
                "-p",
                profiles["ProjectManager"],
                "chat",
                "--query-file",
                "-",
                "--oneshot",
                "--format",
                "stream-json",
                "--toolsets",
                "galere,memory,terminal",
                message=f"Add this project instruction to the configuration and check its history. {instruction}",
            )
            assert not tools and not errors, (tools, errors)
            assert documents.defaults("workflow")["base_prompts"]["ProjectManager"].splitlines()[0][
                :64
            ] in str(dialogs[0]["messages"])
            assert "Assigned project Port test" in str(dialogs[0]["messages"])
            changed = state("SELECT config,revision FROM projects WHERE id=?", project_id)
            assert changed["revision"] != current["revision"]
            assert History(store, project_id).document() == changed["config"] == current["config"]
            assert not state("SELECT id FROM runs WHERE worker='ProjectManager'")
            print("PASS interactive Project Manager updated shared settings in Git without a scheduled turn")
            # Run the real CLI, including Staff tools and the owner profile.
            tools.extend(
                [
                    dict(action="health"),
                    dict(
                        action="forum.create",
                        data=dict(title="Fixture incident", body="@RepairService Investigate this fixture."),
                    ),
                ]
            )
            with store.transaction() as tx:
                tech = app.engine()._reserve(tx, "", "Technician", job="technician", due=tx.at, prompt="test")
            native.command("-p", "default", host.PULSE, "--run", tech["id"])
            successful(tech)
            assert not tools and not errors
            app.engine().reconcile()
            topic = state("SELECT id FROM forum_topics WHERE title='Fixture incident'")["id"]
            resources = changed["config"]["resources"]
            resources[0]["merge"] = dict(checks=[["test", "-s", "feature.txt"]], generators={})
            tools.extend(
                [
                    dict(action="forum.read", data=dict(topic=topic)),
                    dict(action="health"),
                    dict(action="configuration", data=dict(project=project_id)),
                    dict(
                        action="configure",
                        data=dict(
                            project=project_id,
                            revision=changed["revision"],
                            changes=dict(resources=resources),
                        ),
                    ),
                    dict(action="repairs"),
                    dict(action="prepare", data=dict(title="Fixture investigation")),
                    dict(
                        action="forum.reply", data=dict(topic=topic, body="@Operator Ready for inspection.")
                    ),
                ]
            )
            app.engine().deliver_forum()
            repair = state("SELECT * FROM runs WHERE worker='RepairService'")
            successful(repair)
            assert not tools and not errors
            app.engine().reconcile()
            thread = app.read("forum.read", {"topic": topic})
            assert thread["posts"][-1]["author"] == "RepairService"
            assert thread["posts"][0]["deliveries"][0]["state"] == "finished"
            app.operator("forum.close", dict(topic=topic))
            saved_project = state("SELECT config,revision FROM projects WHERE id=?", project_id)
            assert saved_project["revision"] != changed["revision"]
            assert History(store, project_id).document() == saved_project["config"] == changed["config"]
            changed = saved_project
            print("PASS Repair Service saved the merge check through the managed Hermes profile")
            entry = state("SELECT id,details FROM repairs WHERE title='Fixture investigation'")
            candidate = Path(entry["details"]["path"])
            assert candidate.is_relative_to(store.root / "repairs")
            assert (candidate / "plugin.yaml").read_bytes() == (package / "plugin.yaml").read_bytes()
            print("PASS Technician escalated to Repair Service and prepared an isolated local checkout")
            owner("scheduler", enabled=True)
            # An installed template changes the same field as our local draft.
            # Only the installation-side template is substituted. Run a real managed
            # Hermes profile against the isolated provider and collect its text.
            history = History(store, project_id)
            pair = history.files()
            templates = history.files(templates=True)
            templates["project"] = templates["project"].replace("slots: 1", "slots: 3")
            info = dict(project=project_id, revision=changed["revision"], file="project")
            ours = pair["project"].replace("slots: 1", "slots: 2")
            with patch.object(documents, "installed", templates.__getitem__):
                merged = app.read("documents", {**info, "op": "merge", "files": {**pair, "project": ours}})
                assert merged.pop("conflicts") == 1
                request = app.operator("request_merge", {**info, **merged, "ours": ours})
            successful(state("SELECT * FROM runs WHERE id=?", request))
            app.engine().reconcile()
            proposal = app.read("merge_proposal", dict(project=project_id, run=request, text=merged["text"]))
            assert proposal["status"] == "ready" and proposal["text"] == ours
            assert history.files() == pair and history.git("rev-parse", "HEAD") == changed["revision"]
            print("PASS Repair Service proposed a YAML conflict resolution without writing either file")
            owner("resume", project=project_id)
            manager("intake", dict(issue=ISSUE))
            # The real gateway cron drives the initial dispatch. No open browser or manual pulse.
            # Registration can fall just after a tick. The first due minute can in
            # turn fall just after the following tick. Allow a full extra interval.
            assert entered.wait(180), "No Codex turn from the gateway scheduler"
            dev = state("SELECT * FROM runs WHERE worker='Developer'")
            card = dev["card"]
            thread = state("SELECT thread FROM sessions WHERE id=?", dev["session"])["thread"]
            assert dev["owner"] and thread
            print("Gateway cron dispatched Developer", dev["id"])
            if browser:
                test_card = app.operator(
                    "card.create",
                    dict(project=project_id, title="Session check", links={"task": "work:session-test"}),
                )
                app.operator("card.park", dict(project=project_id, card=test_card))
                assert not state("SELECT snapshot FROM cards WHERE id=?", test_card)["snapshot"]
            current = state("SELECT revision,config FROM projects WHERE id=?", project_id)
            for name in ("Developer", "Reviewer"):
                current["config"]["workers"][name]["prompt"] = replacement
            if copilot:
                current["config"]["workers"]["Developer"]["harness"] = "copilot"
            revision = app.operator("configure", dict(project=project_id, **current))
            assert revision != dev["config"]["version"]
            assert (
                state("SELECT snapshot FROM cards WHERE id=?", card)["snapshot"]["version"]
                == dev["config"]["version"]
            )
            print("Changed the team prompts during the Developer's turn")
            if systemd:
                cgroup = Path(f"/proc/{dev['owner']}/cgroup").read_text()
                assert "galere-" + dev["id"] + ".scope" in cgroup, cgroup
                print("Verified independent systemd user scope")
            if during_turn:
                update_during_turn(native, store, package, local, entry)
                assert runtime.Processes(store).owner(dev) and not saved(dev)
                print("PASS local repair, native update and automatic closure during the Developer turn")
            native.stop()
            native.start()
            pulse()
            with store.transaction(read=True) as tx:
                assert slots(tx, project_id) == 1
                assert len(tx.all("SELECT * FROM runs WHERE worker='Developer'")) == 1
                assert tx.run(dev["id"])["owner"] == dev["owner"] and not tx.run(dev["id"])["handled"]
                assert tx.one("SELECT thread FROM sessions WHERE id=?", dev["session"])["thread"] == thread
            print("Restart preserved the active process, session and occupied slot")
            native.stop()
            release.set()
            successful(dev)
            offline = saved(dev)
            assert offline
            native.start()
            pulse()
            current = state("SELECT * FROM runs WHERE id=?", dev["id"])
            assert current["finish"] == offline["finish"] and current["result"] == "ready"
            print("Offline result collected once")
            review = state("SELECT * FROM runs WHERE worker='Reviewer'")
            assert review["config"]["harness"] == ("copilot" if copilot else "codex")
            assert review["config"]["version"] == dev["config"]["version"]
            assert review["config"]["graph_revision"] == dev["config"]["graph_revision"]
            successful(review)
            pulse()
            assert state("SELECT phase FROM cards WHERE id=?", card)["phase"] == "approval"
            assert not state("SELECT id FROM runs WHERE kind='merge'")
            manager(
                "forum.create",
                {
                    "card": card,
                    "title": "Check release target",
                    "body": "@Operator Which branch is expected?",
                },
            )
            app.engine().reconcile()
            question = state("SELECT id FROM forum_topics WHERE title='Check release target'")["id"]
            tools.extend(
                [
                    dict(action="help"),
                    dict(action="forum.read", data={"topic": question}),
                    dict(
                        action="forum.close",
                        data={"topic": question, "body": "Understood. Awaiting approval."},
                    ),
                ]
            )
            app.operator(
                "forum.reply",
                {"topic": question, "body": "@GitHubManager The expected branch is main."},
            )
            app.engine().deliver_forum(question)
            answer = state("SELECT * FROM runs WHERE json_extract(config,'$.topic')=?", question)
            successful(answer)
            assert not tools and not errors
            app.engine().reconcile()
            posts = app.read("forum.read", {"topic": question})["posts"]
            assert [p["author"] for p in posts] == ["GitHubManager", "Operator", "GitHubManager"]
            assert posts[-1]["closing"] and posts[1]["deliveries"][0]["state"] == "finished"
            assert state("SELECT phase FROM cards WHERE id=?", card)["phase"] == "approval"
            assert not state("SELECT id FROM runs WHERE kind='merge'")
            print("PASS GitHub Manager received a Forum answer without changing approval or merging")
            api.forge.approve(head=api.head)
            manager("confirm", {"card": card})
            pulse()
            merge = state("SELECT * FROM runs WHERE kind='merge'")
            successful(merge)
            pulse()
            merged = state("SELECT * FROM runs WHERE id=?", merge["id"])
            assert merged["result"] == "ready" and merged["session"] is None
            assert "tokens" not in merged["metrics"]
            assert merged["metrics"]["landings"][0]["commit"] == api.git.head("main")
            manager("close", {"card": card})
            pulse()
            assert state("SELECT phase FROM cards WHERE id=?", card)["phase"] == "closed"
            assert (
                api.forge.issues[ISSUE]["state"] == "closed"
                and api.merged == [api.git.head("main")]
                and not api.unexpected
            )
            assert len(calls) == 4 and len(script.results) == 2
            traffic = str(calls) + str(dialogs)
            # Six delivery runs, two Manager discussion turns, startup and the
            # independent origin check on the way to operator approval.
            assert api.issued == 10, api.issued
            assert api.app_secret() not in traffic
            assert pem.name not in traffic and api.app_pem().decode().splitlines()[1] not in traffic
            assert not (workspace.directory(store, dev)).exists()
            print(
                "PASS one delivery via installed profiles, Codex,"
                + (" Copilot," if copilot else "")
                + " gh and a local HTTPS origin"
            )
            for name in ("plan", "plan", "quality"):
                key = app.operator("run", dict(project=project_id, job=name))
                run = state("SELECT * FROM runs WHERE id=?", key)
                successful(run)
                pulse()
                assert not state("SELECT id FROM sessions WHERE id=?", run["session"])
                assert not workspace.directory(store, run).exists()
            assert [x[0] for x in scheduled] == ["Architect", "Architect", "Reviewer"]
            assert all(x[1] for x in scheduled) and len({x[1] for x in scheduled}) == 3
            assert [memory in x[2] for x in scheduled] == [False, True, False]
            assert "Reviewer test" in scheduled[2][2] and "Plan test" in scheduled[0][2]
            assert replacement in scheduled[2][2]
            history = History(store, project_id)
            assert history.memory("Architect").strip() == history.memory("Reviewer").strip() == memory
            assert len(calls) == 7 and api.issued == 13, (len(calls), api.issued)
            print("PASS separate fresh scheduled threads, cleanup and per-Worker project memory")
            if browser:
                from .native_browser import check
                from .native_session import check_session

                app.operator("card.unpark", dict(project=project_id, card=test_card))
                pulse()
                initial = state("SELECT * FROM runs WHERE card=?", test_card)
                assert initial["config"]["version"] == revision
                assert initial["config"]["harness"] == ("copilot" if copilot else "codex")
                successful(initial)
                print("PASS a waiting card picked up the edit while an active card kept its workflow")
                pulse()
                initial_thread = state("SELECT thread FROM sessions WHERE id=?", initial["session"])["thread"]
                assert initial_thread

                def check_answer():
                    reply = until(
                        lambda: state("SELECT * FROM runs WHERE card=? AND purpose='dialogue'", test_card)
                    )
                    successful(reply)
                    pulse()
                    assert initial["session"] == reply["session"]
                    assert (
                        state("SELECT thread FROM sessions WHERE id=?", reply["session"])["thread"]
                        == initial_thread
                    )
                    assert state("SELECT hold FROM cards WHERE id=?", test_card)["hold"] == "controlled"

                def upgrade():
                    native.command("galere-check", "--expect", first, "--require-http")
                    head = git(local, "rev-parse", "HEAD")
                    assert head != first
                    # A successful forced reinstall of a pinned source can keep
                    # the original commit. A consistency check alone cannot tell.
                    force = ("plugins", "install", local.as_uri(), "--enable", "--force")
                    native.command(*force, timeout=180)
                    mismatch = subprocess.run(
                        [hermes, "galere-check", "--expect", head],
                        capture_output=True,
                        text=True,
                        timeout=90,
                    )
                    assert mismatch.returncode and "expected commit" in mismatch.stdout + mismatch.stderr
                    print("PASS detected the unchanged pin after a successful forced reinstall")
                    native.command(*force, "--ref", head, timeout=180)
                    pulse()
                    report = native.command("galere-check", "--expect", head)
                    assert "in 4 managed Staff profiles" in report, report
                    print(report.strip())
                    print("PASS managed profiles received the new build before the next Staff turn")

                # The wizard connects a second project and checks its intake label.
                check(native, browser, api, check_answer, upgrade=upgrade if live_upgrade else None)
                assert json.loads(credentials.get(host.KEYS)) == {"1": api.app_secret()}
                for log in [root / "gateway.log", *(agent / "logs").rglob("*.log")]:
                    contents = log.read_bytes()
                    assert api.app_secret().encode() not in contents
                    assert api.app_pem().splitlines()[1] not in contents
                resumed = state("SELECT phase,hold FROM cards WHERE id=?", test_card)
                assert resumed == {"phase": "blocked", "hold": ""}
                assert len(calls) == 9 and api.issued >= 16 and not api.unexpected
                assert state("SELECT count(*) AS n FROM projects WHERE removed is NULL")["n"] == 1
                assert state("SELECT count(*) AS n FROM profiles WHERE managed=1")["n"] == 4
                print("PASS operator conversation in the same Worker thread with explicit release")
                check_session(native, app, test_card, initial_thread, calls)
                assert not api.unexpected
            app.operator("scheduler", dict(enabled=False))
            assert not (agent / "scripts" / (host.PULSE + ".py")).exists()
            # A forced reinstall must keep live project data, including its
            # history and the Hermes credentials used by the next run.
            project_row = "SELECT revision,paused,config FROM projects WHERE id=? AND removed IS NULL"
            before = state(project_row, project_id)
            assert before
            native.command("plugins", "install", local.as_uri(), "--enable", "--force", timeout=180)
            assert state(project_row, project_id) == before
            archived = app.read("forum.read", {"topic": topic})
            assert archived["closed"] is not None
            assert archived["posts"][0]["deliveries"][0]["run"] == repair["id"]
            assert archived["posts"][1]["body"] == "@Operator Ready for inspection."
            assert History(store, project_id).document() == before["config"]
            assert state("SELECT phase FROM cards WHERE id=?", card)["phase"] == "closed"
            assert state("SELECT count(*) AS n FROM profiles WHERE managed=1")["n"] == 4
            assert history.memory("Architect").strip() == memory
            assert json.loads(host.credential_store().get(host.KEYS)) == {"1": api.app_secret()}
            settings = native.command("plugins", "config", "galere")
            assert host.KEYS not in settings and api.app_secret() not in settings
            if browser:
                native.command("galere-check")
            print(
                "PASS forced reinstall kept the project, Git history, cards, Forum posts, profiles, memory and App key"
            )
            app.operator("remove", dict(project=project_id))
            assert not state("SELECT name FROM profiles WHERE project=?", project_id)
            print("Project removed. Installation profiles retained.")
    finally:
        release.set()
        native.stop()
        with store.transaction(read=True) as tx:
            pending = tx.all("SELECT * FROM runs WHERE handled=0")
        for r in pending:
            runtime.Processes(store).stop(r)
    native.command("plugins", "remove", "galere")
    assert not package.exists() and store.path.is_file()
    native.command("plugins", "install", local.as_uri(), "--enable", "--yes-deps")
    assert api.merged == [api.git.head("main")] and store.path.is_file()
    assert api.git.git("-C", api.git.name, "rev-parse", "main^2") == api.head
    assert state("SELECT count(*) AS n FROM profiles WHERE managed=1")["n"] == 2
    print("PASS plugin removed and reinstalled with installation data preserved")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hermes", type=Path, default=shutil.which("hermes"))
    add_browser_options(parser, required=False)
    parser.add_argument("--webapp-dist", type=Path)
    parser.add_argument(
        "--live-upgrade",
        action="store_true",
        help="Exercise a native update during a Worker turn or a pinned reinstall with a browser",
    )
    parser.add_argument(
        "--systemd", action="store_true", help="Use a disposable systemd user service with KillMode=mixed"
    )
    parser.add_argument(
        "--copilot",
        action="store_true",
        help="Run the Reviewer and the later Developer session in real Copilot CLI with a loopback model",
    )
    parser.add_argument("--keep", action="store_true", help="Keep the private disposable home for diagnosis")
    args = parser.parse_args()
    if args.copilot and not shutil.which("copilot"):
        parser.error("Add copilot to PATH")
    if not args.hermes:
        parser.error("Add hermes to PATH or use --hermes")
    target = browser_target(parser, args)
    source = Path(__file__).resolve().parents[1]
    root = Path(tempfile.mkdtemp(prefix="galere-native-")).resolve()
    print("Test root", root)
    try:
        run(
            root,
            source,
            str(args.hermes.absolute()),
            target,
            args.webapp_dist,
            args.systemd,
            args.live_upgrade,
            args.copilot,
        )
    finally:
        if not args.keep:
            shutil.rmtree(root)


if __name__ == "__main__":
    main()
