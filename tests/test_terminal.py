"""CLI and WebApp must share one operator hold, even across processes."""

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
import pytest

from galere import github, host, logs, terminal, terminal_auth, workspace
from galere.scheduler import slots
from galere.store import Error

from .fake import Lab, project
from .test_codex import repo
from .test_github import key as app_key

THREAD = "018f13a9-9b83-7554-9f31-f7ce4bc12345"


def command(*args):
    parser = argparse.ArgumentParser()
    terminal.session_parser(parser)
    parsed = parser.parse_args(args)
    with patch.object(sys.stdout, "isatty", return_value=True):
        parsed.func(parsed)


def detail(lab, key):
    return lab.service.read("detail", {"card": key})


def saved(lab, *, active=False):
    key = lab.create()
    lab.engine.tick()
    run = lab.active("Developer")
    with lab.store.transaction() as tx:
        tx.execute("UPDATE sessions SET thread=? WHERE id=?", THREAD, run["session"])
    if not active:
        lab.reply(run["request"])
        lab.engine.reconcile()
    return key, run


@pytest.fixture
def lab(tmp_path, monkeypatch):
    state = Lab(tmp_path / "store")
    monkeypatch.setattr(host, "installation", lambda: (state.store, None))
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(terminal.shutil, "which", lambda _: "codex")
    return state


def test_parser_and_qualified_worker_prefix(lab, capsys):
    with pytest.raises(SystemExit) as result:
        command("--help")
    assert result.value.code == 0
    assert "galere-session Developer" in capsys.readouterr().out
    key, run = saved(lab)
    other = lab.service.projects.create(project(name="Another"), paused=False)
    lab.service.operator("card.create", dict(project=other, title="Two", links={"task": "work:t"}))
    for worker, prefix, reason in [
        ("Developer", "id00", "Several cards"),
        ("Developer", "%", "Worker name"),
        ("Developer", "unknown", "Card not found"),
        ("../../developer", key, "Worker name"),
        ("Reviewer", key, "current sessions"),
    ]:
        with pytest.raises(SystemExit, match=reason):
            command(worker, prefix, "--take")
    with patch.object(host, "installation", return_value=(lab.store, lab.profile)):
        for mode in [[], ["--take"], ["--release"]]:
            with pytest.raises(SystemExit, match="default Hermes profile"):
                command("Developer", key, *mode)
    assert not lab.board()[key]["hold"]
    log = logs.Log(lab.store, run, ("private-value",))
    log.write("assistant", "\x1b]52;hello\007Test output private-value")
    command("developer", key.upper())
    output = capsys.readouterr().out
    assert "Test output [redacted]" in output and "private-value" not in output and "\x1b" not in output
    assert not lab.board()[key]["hold"]


def test_view_follows_only_the_chosen_run_and_does_not_take_control(lab, capsys, monkeypatch):
    key, run = saved(lab, active=True)
    log = logs.Log(lab.store, run)
    log.write("progress", "Starting up")

    def complete(_):
        assert not lab.board()[key]["hold"]
        log.write("assistant", "Distinct last line")
        lab.reply(run["request"])
        lab.engine.reconcile()

    monkeypatch.setattr(terminal, "sleep", complete)
    command("Developer", "test-local-1")
    out = capsys.readouterr().out
    assert "TEST-local-1" in out and key not in out
    assert out.count("Starting up") == out.count("Distinct last line") == 1
    assert not lab.board()[key]["hold"] and not lab.pending


def test_take_keeps_current_thread_card_and_workflow_until_explicit_release(lab, monkeypatch):
    key, run = saved(lab)
    old = detail(lab, key)
    copied = old["sessions"][0]["command"]
    assert copied == f"hermes galere-session Developer {old['card']['name']} --take"
    assert not old["card"]["hold"] and not old["terminal"]
    second = lab.create(priority=200)
    lab.engine.tick()
    assert lab.active("Developer")["card"] == second

    def interact(store, reference, thread, descriptors):
        assert reference["id"] == run["id"] and thread == THREAD
        assert all(os.fstat(fd) for fd in descriptors)
        attached = detail(lab, key)
        assert attached["terminal"] == "Developer" and attached["card"]["hold"] == "controlled"
        assert "command" not in attached["sessions"][0]
        with store.transaction(read=True) as tx:
            assert slots(tx, lab.project) == 1
        with pytest.raises(SystemExit, match="terminal"):
            command("Developer", key, "--take")
        with pytest.raises(SystemExit, match="terminal"):
            command("Developer", key, "--release")
        for action in ("restart", "release", "park", "delete", "terminate"):
            with pytest.raises(Error, match="terminal"):
                lab.operator("card." + action, card=key)
        with pytest.raises(Error, match="terminal"):
            lab.operator("say", card=key, session=run["session"], text="no overlap")
        with pytest.raises(Error, match="terminal"):
            lab.service.remove(lab.project)
        assert not lab.service.read("overview", {})["project"]["paused"]
        assert lab.board()[key]["hold"] == "controlled"
        return 0

    monkeypatch.setattr(terminal, "_interactive", interact)
    command(*shlex.split(copied)[2:])
    lab.boot()
    after = detail(lab, key)
    assert after["terminal"] is None and after["sessions"] == old["sessions"]
    assert after["card"]["hold"] == "controlled"
    assert after["runs"] == old["runs"] and not after["queued"]
    assert [r["kind"] for r in after["events"][:3]] == ["session.detached", "session.terminal", "card.take"]
    command("Developer", key, "--release")
    row = lab.board()[key]
    assert not row["hold"] and row["node"] == old["card"]["node"]
    assert row["snapshot"] == old["card"]["snapshot"]


def test_turn_finishes_under_the_hold_before_terminal_opens(lab, monkeypatch):
    key, run = saved(lab, active=True)
    opened = []
    new_thread = "ee2142f8-6530-489c-a932-6e91c52205f2"

    def finish(_):
        assert not opened
        assert detail(lab, key)["terminal"] == "Developer"
        assert lab.board()[key]["hold"] == "controlled"
        with lab.store.transaction() as tx:
            tx.execute("UPDATE sessions SET thread=? WHERE id=?", new_thread, run["session"])
        lab.reply(run["request"])
        lab.engine.reconcile()

    def interact(store, ref, thread, descriptors):
        assert ref["handled"] and thread == new_thread
        opened.append(thread)
        return 0

    monkeypatch.setattr(terminal, "sleep", finish)
    monkeypatch.setattr(terminal, "_interactive", interact)
    command("Developer", key, "--take")
    assert opened == [new_thread]
    row = lab.board()[key]
    assert row["node"] == "develop" and row["hold"] == "controlled" and row["purpose"] == "resend"
    lab.operator("card.release", card=key)
    lab.engine.dispatch()
    assert lab.active("Developer")["session"] == run["session"]


def test_held_card_no_queue_races_and_reconnect_after_abrupt_exit(lab, monkeypatch):
    key, run = saved(lab)
    lab.operator("card.take", card=key)
    lab.operator("say", card=key, text="Discuss", session=run["session"])
    with pytest.raises(SystemExit, match="queued messages"):
        command("Developer", key, "--take")
    data = detail(lab, key)
    lab.operator("discard", card=key, message=data["queued"][0]["id"])
    interrupted = Mock(side_effect=[KeyboardInterrupt(), 0])
    monkeypatch.setattr(terminal, "_interactive", interrupted)
    with pytest.raises(SystemExit) as cancelled:
        command("Developer", key, "--take")
    assert cancelled.value.code == 130
    assert not detail(lab, key)["terminal"]
    assert lab.board()[key]["hold"] == "controlled"
    command("Developer", key, "--take")
    assert interrupted.call_count == 2
    lab.operator("card.release", card=key)
    assert not lab.board()[key]["hold"]


def test_only_real_current_sessions_are_connectable(lab, monkeypatch):
    key, run = saved(lab)
    with (
        patch.object(sys.stdin, "isatty", return_value=False),
        pytest.raises(SystemExit, match="interactive"),
    ):
        command("Developer", key, "--take")
    with (
        patch.object(terminal.shutil, "which", return_value=None),
        pytest.raises(SystemExit, match="Codex CLI"),
    ):
        command("Developer", key, "--take")
    monkeypatch.setattr(host, "paused", lambda store: True)
    with pytest.raises(SystemExit, match="paused"):
        command("Developer", key, "--take")
    monkeypatch.setattr(host, "paused", lambda store: False)
    assert not lab.board()[key]["hold"]
    with lab.store.transaction() as tx:
        tx.execute("UPDATE sessions SET thread='--last' WHERE id=?", run["session"])
    assert "command" not in detail(lab, key)["sessions"][0]
    with pytest.raises(SystemExit, match="No saved Codex thread"):
        command("Developer", key, "--take")
    assert not lab.board()[key]["hold"]
    lab.operator("card.park", card=key)
    assert "command" not in detail(lab, key)["sessions"][0]
    with pytest.raises(SystemExit, match="parked"):
        command("Developer", key, "--take")
    lab.operator("card.unpark", card=key)
    with pytest.raises(SystemExit, match="cleanup"):
        command("Developer", key, "--take")
    lab.operator("card.restart", card=key)
    with pytest.raises(SystemExit, match="current sessions"):
        command("Developer", key, "--take")
    assert not lab.board()[key]["hold"]


@pytest.mark.parametrize("harness", ["codex", "copilot"])
def test_local_checkout_preserved_worker_identity_and_environment(tmp_path, monkeypatch, harness):
    from .test_copilot import mixed

    workers = mixed()
    workers["Developer"].update(harness=harness, model="sample", effort="high")
    lab = Lab(tmp_path / "store", workers=workers, project_scratch_directory=str(tmp_path))
    key, run = saved(lab)
    original = repo(tmp_path / "remote")
    grants = {"demo/project": "fixture-grant"}
    prepare = workspace.prepare

    def local(store, run, access, **kw):
        return prepare(store, run, access, remote=lambda _: original, **kw)

    with github.cli_environment(grants, run["config"]["identity"]) as access:
        folder, _, _ = local(lab.store, run, access)
    assert folder == tmp_path / "cards" / key / "Developer"
    marker = folder / "demo--project" / "local-only"
    marker.write_text("untouched")
    monkeypatch.setattr(workspace, "prepare", local)
    monkeypatch.setattr(github.Apps, "grants", lambda self, cfg, worker: grants)
    monkeypatch.setenv("GH_TOKEN", "operator-value")
    monkeypatch.setenv("GALERE_GITHUB_KEYS", "private-key")
    monkeypatch.setenv("TERM", "xterm-256color")
    with lab.store.transaction(read=True) as tx:
        session = tx.one("SELECT * FROM sessions WHERE id=?", run["session"])
    launch, thread = run, session["thread"]
    process = Mock()
    process.__enter__ = Mock(return_value=process)
    process.__exit__ = Mock(return_value=False)
    process.wait = Mock(return_value=0)
    popen = subprocess.Popen

    temp = []

    def start(args, **kw):
        if args[0] != harness:
            return popen(args, **kw)
        assert all(kw["env"][key] == str(folder / ".tmp") for key in ("TMPDIR", "TMP", "TEMP"))
        assert "GH_TOKEN" not in kw["env"]
        assert "fixture-grant" not in str(kw)
        assert "operator-value" not in str(kw) and "private-key" not in str(kw)
        temp.append(Path(kw["env"]["GH_CONFIG_DIR"]))
        assert temp[-1].stat().st_mode & 0o777 == 0o700
        assert not (temp[-1] / "hosts.yml").exists()
        temp.append(Path(kw["env"]["PATH"].split(os.pathsep)[0]))
        assert (temp[-1] / "gh").is_file()
        if harness == "copilot":
            assert "--resume=" + THREAD in args and "--allow-all" in args
            assert "--sandbox" not in args and "--no-ask-user" not in args
            assert "--disable-builtin-mcps" in args and "--sync-session=off" in args
            assert args[args.index("--model") + 1] == "sample"
            assert args[args.index("--reasoning-effort") + 1] == "high"
            assert kw["cwd"] == folder and kw["pass_fds"] == (102, 103)
            assert kw["env"]["COPILOT_DISABLE_LOGIN_SHELL_ENV"] == "1"
            assert kw["env"]["COPILOT_ALLOW_ALL"] == "true"
            return process
        assert args[1:3] == ["resume", "--no-daemon"]
        assert args[-1] == THREAD and args[args.index("-C") + 1] == str(folder)
        assert args[args.index("--sandbox") + 1] == "danger-full-access"
        assert args[args.index("--ask-for-approval") + 1] == "never"
        assert kw["cwd"] == folder and kw["pass_fds"] == (102, 103)
        assert "allow_login_shell=false" in args
        assert kw["env"]["TERM"] == "xterm-256color"
        return process

    with patch.object(subprocess, "Popen", side_effect=start):
        assert terminal._interactive(lab.store, launch, thread, (102, 103)) == 0
    assert marker.read_text() == "untouched" and process.wait.call_count == 1
    assert all(not path.exists() for path in temp)


def test_cancel_wait_for_reviewer_leaves_card_under_control(lab, monkeypatch, capsys):
    key, _ = saved(lab)
    lab.engine.dispatch()
    other = lab.active("Reviewer")
    assert other["card"] == key
    monkeypatch.setattr(terminal, "sleep", Mock(side_effect=KeyboardInterrupt))
    monkeypatch.setattr(terminal, "_interactive", Mock(side_effect=AssertionError))
    with pytest.raises(SystemExit) as result:
        command("Developer", key, "--take")
    assert result.value.code == 130
    assert "--release" in capsys.readouterr().out
    assert lab.board()[key]["hold"] == "controlled" and not detail(lab, key)["terminal"]
    with pytest.raises(SystemExit, match="turn to finish"):
        command("Developer", key, "--release")
    lab.reply(other["request"], status="accept")
    lab.engine.reconcile()
    assert lab.board()[key]["hold"] == "controlled"
    command("Developer", key, "--release")
    assert not lab.board()[key]["hold"]


def test_disconnected_wrapper_cannot_release_an_active_terminal(lab, monkeypatch):
    key, _ = saved(lab)
    clients = []

    def lost_parent(store, run, thread, descriptors):
        # The CLI can exit before the foreground client. Its child still owns both locks.
        clients.append(
            subprocess.Popen(
                [sys.executable, "-c", "import sys; sys.stdin.read(1)"],
                stdin=subprocess.PIPE,
                pass_fds=descriptors,
            )
        )
        return 2

    monkeypatch.setattr(terminal, "_interactive", lost_parent)
    try:
        with pytest.raises(SystemExit) as failed:
            command("Developer", key, "--take")
        assert failed.value.code == 2
        lab.boot()
        assert detail(lab, key)["terminal"] == "Developer"
        with pytest.raises(Error, match="terminal"):
            lab.service.remove(lab.project)
        with pytest.raises(SystemExit, match="terminal"):
            command("Developer", key, "--release")
    finally:
        for child in clients:
            child.communicate(input=b"\n", timeout=10)
    assert not detail(lab, key)["terminal"] and lab.board()[key]["hold"] == "controlled"
    command("Developer", key, "--release")
    assert not lab.board()[key]["hold"]


def test_repaired_card_cannot_send_a_message_to_an_old_cli(lab, monkeypatch):
    monkeypatch.setattr("galere.prerequisites.require_tools", lambda *_: None)
    key, old = saved(lab)
    with lab.store.transaction() as tx:
        current = tx.project(lab.project)
        tx.execute("UPDATE cards SET phase='stalled' WHERE id=?", key)
    current["config"]["workers"]["Developer"]["harness"] = "copilot"
    lab.operator("configure", revision=current["revision"], config=current["config"])
    assert detail(lab, key)["sessions"][0]["harness"] == "codex"
    lab.operator("card.repair", card=key, pipeline="develop")
    assert not detail(lab, key)["sessions"]
    lab.engine.tick()
    new = lab.active("Developer")
    assert new["session"] != old["session"] and new["config"]["harness"] == "copilot"
    thread = "eca9359d-cecd-4f41-a19d-ef014286ca17"
    with lab.store.transaction() as tx:
        tx.execute("UPDATE sessions SET thread=? WHERE id=?", thread, new["session"])
    lab.reply(new["request"])
    lab.engine.reconcile()
    sessions = detail(lab, key)["sessions"]
    assert len(sessions) == 1 and sessions[0]["harness"] == "copilot"
    opened = Mock(return_value=0)
    monkeypatch.setattr(terminal, "_interactive", opened)
    command(*shlex.split(sessions[0]["command"])[2:])
    assert opened.call_args.args[2] == thread
    with pytest.raises(Error, match="unavailable"):
        lab.operator("say", card=key, session=old["session"], text="Wrong CLI")
    lab.operator("say", card=key, session=new["session"], text="Right CLI")
    lab.engine.tick()
    assert lab.active("Developer")["session"] == new["session"]


@pytest.mark.skipif(not shutil.which("gh"), reason="requires gh")
def test_terminal_renews_only_requested_installation_for_git_and_gh(tmp_path, monkeypatch):
    lab = Lab(
        tmp_path / "store",
        resources=[
            dict(type="github_repository", name="demo/project"),
            dict(type="github_repository", name="demo/docs"),
            dict(type="github_repository", name="demo/library", identities={"Developer": "library"}),
        ],
        apps=dict(
            default=dict(id=1, installation=10, slug="example"),
            library=dict(id=2, installation=20, slug="second"),
        ),
    )
    _, run = saved(lab)
    cfg = run["context"]["project"]
    now = [1767571200]
    requests = []
    failed = False

    def exchange(req):
        if req.url.path == "/app":
            from .test_github import unpack

            claims = unpack(req.headers["authorization"].removeprefix("Bearer "))[1]
            app = int(json.loads(claims)["iss"])
            return httpx.Response(200, json=dict(id=app, slug="example" if app == 1 else "second"))
        repos = json.loads(req.content)["repositories"]
        requests.append((req.url.path, repos))
        if failed:
            raise RuntimeError("private diagnostic")
        return httpx.Response(
            201,
            json=dict(
                token=f"fixture-{len(requests)}",
                repositories=[dict(full_name="demo/" + name) for name in repos],
            ),
        )

    secret = json.dumps({1: app_key()[1], 2: app_key()[1]})
    with httpx.Client(transport=httpx.MockTransport(exchange)) as client:
        apps = github.Apps(lambda: secret, client, clock=lambda: now[0])
        apps.grants(cfg, run["worker"])
        env = dict(
            HOME=str(tmp_path),
            PATH=os.environ["PATH"],
            GIT_CONFIG_GLOBAL="/dev/null",
            GIT_CONFIG_NOSYSTEM="1",
        )
        first = ("/app/installations/10/access_tokens", ["project", "docs"])
        second = ("/app/installations/20/access_tokens", ["library"])
        assert requests == [first, second]

        def check(expected, *, git=False, **selection):
            command = ["git", "credential", "fill"] if git else ["gh", "auth", "git-credential", "get"]
            result = subprocess.run(
                command,
                env={**env, **auth, **selection},
                cwd=tmp_path,
                text=True,
                input="protocol=https\nhost=github.com\n\n",
                capture_output=True,
                timeout=10,
            )
            if expected:
                assert result.returncode == 0
                assert "password=" + expected in result.stdout.splitlines()
            else:
                assert result.returncode and not result.stdout
                assert "GitHub App access unavailable" in result.stderr
                assert "private diagnostic" not in result.stderr

        with terminal_auth.credentials(lab.store, run, apps) as (auth, names):
            home = Path(auth["GH_CONFIG_DIR"])
            launcher = Path(shutil.which("gh", path=auth["PATH"]))
            assert "fixture-" not in str(auth) and "fixture-" not in launcher.read_text()
            other = auth[names["demo/library"]]
            check("fixture-1")
            check("fixture-2", git=True, GH_CONFIG_DIR=other)
            assert names["demo/docs"] == names["demo/project"] == "GH_CONFIG_DIR"
            assert names["demo/library"] == "GH_CONFIG_DIR_2"
            assert not (Path(other) / "hosts.yml").exists()
            assert "GH_TOKEN_2" not in auth
            check(None, GH_CONFIG_DIR="unknown")
            check(None, GH_TOKEN="unknown")
            assert requests == [first, second]
            now[0] += 3301
            check("fixture-3", git=True)
            check("fixture-3")
            assert requests == [first, second, first]
            now[0] += 3600
            failed = True
            check(None, GH_CONFIG_DIR=other)
            failed = False
            check("fixture-5", GH_CONFIG_DIR=other)
            check("fixture-6")
            assert requests == [first, second, first, second, second, first]
            monkeypatch.setattr(host, "paused", lambda store: True)
            check(None)
            monkeypatch.setattr(host, "paused", lambda store: False)
            with lab.store.transaction() as tx:
                changed = tx.project(run["project"])["config"]
                changed["apps"]["default"]["installation"] = 42
                tx.execute("UPDATE projects SET config=? WHERE id=?", json.dumps(changed), run["project"])
            now[0] += 3600
            check(None)
            assert len(requests) == 6
        assert not home.exists() and not launcher.exists()
