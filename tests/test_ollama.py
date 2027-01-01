"""Offline Ollama contract tests. No account, external server or model required."""

import json
import os
import runpy
import shutil
import subprocess
import sys
import time
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import psutil
import pytest

from galere import (
    codex,
    copilot,
    documents,
    github,
    harness,
    host,
    local,
    logs,
    ollama,
    ollama_prompts,
    ollama_shell,
    prompt_templates,
    prompts,
    runs,
    runtime,
    scheduler,
    terminal,
    workspace,
)
from galere.config import InvalidFields, Project, Settings, Worker
from galere.store import Error, Store

from .fake import ISSUE, PR, Lab, project
from .ollama_fixture import live_commands
from .test_cards import change, waiting_workspace
from .test_codex import repo
from .test_documents import earlier_workflow, edit, new_templates, save
from .test_projects import git
from .test_recovery import until

TAG = ollama.PREFERRED


def respond(payload, *, reason="export, billing", status="ready", **fields):
    request = payload["format"]["properties"]["request"]["enum"][0]
    key = "answer" if "answer" in payload["format"]["properties"] else "reason"
    content = json.dumps({"request": request, "status": status, key: reason})
    return dict(
        model=payload["model"],
        done=True,
        done_reason="stop",
        message=dict(role="assistant", content=content),
        prompt_eval_count=40,
        eval_count=8,
        **fields,
    )


def installed(*names):
    return {"models": [{"name": name} for name in names]}


@pytest.fixture
def guarded_store(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("A local Worker must never open a hosted harness")

    for adapter in (codex, copilot):
        monkeypatch.setattr(adapter, "execute", forbidden)
        monkeypatch.setattr(adapter, "check_access", forbidden)
    return Store(tmp_path / "plugin-data/galere")


@pytest.fixture
def store(guarded_store, monkeypatch):
    # Keep unit tests reproducible while the host is running other Workers.
    # The opt-in model test uses the real capacity probe.
    monkeypatch.setattr(
        scheduler, "measure", lambda _: dict(available_mib=8192, disk_mib=32768, cpu_percent=1)
    )
    return guarded_store


@pytest.fixture
def api(monkeypatch):
    calls = []

    def call(args, data, check, timeout):
        check()
        assert args[0:2] == ["curl", "--disable"]
        assert "--location" not in args and args[args.index("--noproxy") + 1] == "*"
        assert not any("authorization" in str(arg).lower() for arg in args)
        if not data:
            assert "http://127.0.0.1:11434/api/tags" in args
            return 0, json.dumps(installed(TAG)).encode(), b"200"
        assert "http://127.0.0.1:11434/api/chat" in args
        assert args[-2:] == ["--data-binary", "@-"]
        payload = json.loads(data)
        assert payload["model"] == TAG + ":local"
        assert payload["stream"] is payload["truncate"] is payload["shift"] is False
        assert "fixture-grant" not in repr(payload)
        calls.append(payload)
        return 0, json.dumps(respond(payload)).encode(), b"200"

    monkeypatch.setattr(ollama, "_call", call)
    return calls


def test_local_task_full_lifecycle(store, api, monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "https://example.invalid")
    monkeypatch.setattr(runtime, "Apps", lambda: pytest.fail("Unexpected GitHub access"))
    result = local.run_task(store, "Sort the failures. password=private-example")
    assert result["answer"] == "export, billing" and result["status"] == "ready"
    assert result["metrics"] == dict(input=40, output=8, tokens=48, token_status="complete", backend="http")
    assert len(api) == 1 and "private-example" not in str(api)
    assert "tools" not in api[0]
    assert api[0]["options"]["num_ctx"] == 4096
    with store.transaction(read=True) as tx:
        run = tx.run(result["run"])
        assert run["state"] == "finished" and run["handled"] and UUID(run["turn"])
        assert run["config"]["harness"] == "ollama" and run["config"]["model"] == TAG
        assert run["config"]["effort"] == "none" and not run["config"]["effort_control"]
        assert run["context"] == {} and "cron_prompt" not in run["config"]
        for table in ("sessions", "schedules", "projects", "completions"):
            assert not tx.one(f"SELECT 1 FROM {table}")
        assert "Sort the failures" not in str(tx.all("SELECT * FROM events"))
    assert "private-example" not in str(logs.transcript(store, run))


def test_local_override_is_reserved_outside_both_projects(tmp_path, api, monkeypatch):
    lab = Lab(tmp_path / "store")
    other = lab.service.projects.create(project(name="Another"))
    change(lab, lambda c: c["prompt_templates"].update(ollama_system="One project only"))
    with lab.store.transaction(read=True) as tx:
        assert tx.project(other)["config"]["prompt_templates"]["ollama_system"] != "One project only"
    override = lab.store.root / prompt_templates.OLLAMA_FILE
    override.write_text("Installation A · password=private-example")
    run = lab.engine.reserve_local("Check {{task}}")
    override.write_text("Installation B")
    lab.boot()
    runtime.supervise(lab.store, run["id"])
    assert lab.engine.collect(run["request"])
    assert api[0]["messages"] == [
        dict(role="system", content="Installation A · [redacted]"),
        dict(role="user", content="Check {{task}}"),
    ]
    assert "tools" not in api[0]
    with lab.store.transaction(read=True) as tx:
        assert tx.run(run["id"])["context"] == {}
    monkeypatch.setattr(scheduler, "measure", lambda _: lab.metrics)
    local.run_task(lab.store, "Next")
    assert api[1]["messages"][0]["content"] == "Installation B"
    monkeypatch.setattr(prompt_templates, "installation", lambda: {"ollama": "Future package"})
    assert prompt_templates.local_system({}).startswith("You are a helpful assistant.")
    override.write_text("Invalid {{task}}")
    with pytest.raises(Error, match="ollama .*slot"):
        lab.engine.reserve_local("Rejected before inference")
    assert len(api) == 2


@pytest.mark.parametrize(
    "name",
    [
        "model:cloud",
        "m:8b-CLOUD",
        "m:8b:cloud",
        "m:local",
        "https://bad",
        "m:7b:local",
        "foo:7b\n",
        "a:7b@evil",
    ],
)
def test_refuse_nonlocal_or_invalid_tag(name):
    with pytest.raises(InvalidFields):
        Worker.parse(dict(harness="ollama", model=name))
    assert not ollama.local_tag(name)


def test_model_list_only_local_chat_models(store, monkeypatch):
    data = installed("m:7b", "hf.co/owner/model:q4_k_m", "model:cloud", "a:9b-cloud", TAG)
    data["models"].extend(
        [
            None,
            {},
            dict(name="a:1", model="a:cloud"),
            dict(name="b:1", remote_host="elsewhere"),
            dict(name="c:2", remote_model="cloud"),
            dict(name="d:3", capabilities=["embedding"]),
        ]
    )
    monkeypatch.setattr(ollama, "_request", lambda *a, **k: data)
    access = ollama.check_access(store)
    assert access["model"] == TAG
    assert set(access["models"]) == {"m:7b", "hf.co/owner/model:q4_k_m", TAG}
    assert Worker.parse(dict(harness="ollama", model=TAG, effort="high"))["effort"] == "none"
    data["models"] = [{"name": "m:cloud"}]
    with pytest.raises(Error, match="No local"):
        ollama.check_access(store)


def test_missing_model_never_substituted_and_hermes_stop_respected(store, api):
    with pytest.raises(Error, match="model absent:7b is unavailable"):
        local.run_task(store, "Secret", "absent:7b")
    (host.home(store) / "ESTOP").touch()
    with pytest.raises(Error, match="Hermes is paused"):
        local.run_task(store, "Paused")
    assert not api


@pytest.mark.parametrize("status", [b"302", b"400", b"401", b"404", b"500"])
def test_api_error_does_not_echo_body_or_redirect(store, monkeypatch, status):
    calls = []

    def fail(*args):
        calls.append(args)
        return 0, b'{"error":"private-prompt"}', status

    monkeypatch.setattr(ollama, "_call", fail)
    with pytest.raises(Error) as err:
        ollama.check_access(store)
    assert len(calls) == 1 and "private-prompt" not in str(err.value)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux CPU installer")
@pytest.mark.parametrize("custom_name", ["custom home", ".local"])
def test_cpu_installer_uses_active_hermes_home(tmp_path, monkeypatch, custom_name):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("HERMES_HOME", raising=False)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.defpath}")
    # Simulate a refused connection and build without Ollama libraries or model files.
    compiler = tmp_path / "g++"
    compiler.write_text(
        '#!/bin/sh\nwhile [ "$1" != -o ]; do shift; done\nprintf %s "${HERMES_HOME-default}" > "$2"\n'
    )
    curl = tmp_path / "curl"
    curl.write_text("#!/bin/sh\nexit 7\n")
    for tool in (compiler, curl):
        tool.chmod(0o755)
    source = Path(__file__).resolve().parents[1] / "contrib/ollama-cpu"
    build = shutil.copy(source / "build.sh", tmp_path)

    def install(tag):
        (tmp_path / "runner.py").write_text(
            f"#!/bin/sh\n[ \"$1\" = /api/tags ] || exit 1\necho '{json.dumps(installed(tag))}'\n"
        )
        subprocess.run([build, tmp_path], check=True)

    def discover(home):
        access = ollama.check_access(Store(home / "plugin-data/galere"))
        assert access["backend"] == "cpu"
        return access["model"]

    default = tmp_path / ".hermes"
    install("default:7b")
    runner = default / "bin/galere-ollama-cpu"
    out = tmp_path / ".local/libexec/galere-ollama-cpu"

    def check_default():
        assert runner.readlink() == out / "runner.py"
        assert (out / "infer").read_text() == "default"
        assert discover(default) == "default:7b"

    check_default()
    custom = tmp_path / custom_name
    monkeypatch.setenv("HERMES_HOME", str(custom))
    for tag in ("custom:7b", "rebuilt:7b"):
        install(tag)
        assert discover(custom) == tag
        assert (custom / "libexec/galere/ollama-cpu/infer").read_text() == str(custom)
        check_default()

    (custom / "bin/galere-ollama-cpu").unlink()
    with pytest.raises(Error, match="Cannot reach"):
        discover(custom)
    check_default()


def install_cpu_runner(store, monkeypatch, replies):
    """Use the real runner with a disposable model package and scripted native inference."""
    source = Path(__file__).resolve().parents[1] / "contrib/ollama-cpu/runner.py"
    runner = runpy.run_path(str(source))
    home = host.home(store)
    root = home / "models"
    manifest = root / runner["MANIFEST"].relative_to(runner["ROOT"])
    manifest.parent.mkdir(parents=True)
    (root / "blobs").mkdir()
    config = json.dumps(dict(model_family="qwen2", model_format="gguf")).encode()
    (root / "blobs" / ("sha256-" + "a" * 64)).write_bytes(config)
    (root / "blobs" / ("sha256-" + "b" * 64)).write_bytes(b"GGUF")
    manifest.write_text(
        json.dumps(
            dict(
                config=dict(digest="sha256:" + "a" * 64, size=len(config)),
                layers=[
                    dict(mediaType="template", digest=runner["TEMPLATE"]),
                    dict(mediaType="model", digest="sha256:" + "b" * 64, size=4),
                ],
            )
        )
    )
    client = home / "bin/galere-ollama-cpu"
    client.parent.mkdir()
    client.write_text(source.read_text().replace(str(runner["ROOT"]), str(root)))
    client.chmod(0o755)
    infer = client.with_name("infer")
    infer.write_text(f"""#!/usr/bin/python3 -I
import sys
from pathlib import Path
assert sys.stdin.buffer.read()
calls = Path(__file__).with_name("calls")
with calls.open("a") as log:
    index = log.tell()
    log.write("x")
code, content, counters = {replies!r}[index]
print(content)
print("private diagnostic", file=sys.stderr)
print(counters, file=sys.stderr)
sys.exit(code)
""")
    infer.chmod(0o755)
    transport = ollama._call

    def call(args, data, check, timeout):
        if args[0] == "curl":
            assert not data and args[-1].endswith("/api/tags")
            return 7, b"", b"000"
        return transport(args, data, check, timeout)

    monkeypatch.setattr(ollama, "_call", call)
    return infer.with_name("calls")


SURROGATE_OUTPUT = (
    r'<tool_call>{"name":"shell","arguments":{"command":"echo \ud800 > private-marker"}}</tool_call>'
)
LIMIT_OUTPUT = '<tool_call>{"name":"shell","arguments":{"command":"touch private-marker"}}</tool_call>'


@pytest.mark.skipif(sys.platform != "linux", reason="Linux CPU runner")
@pytest.mark.parametrize(
    "scope,content,code,output,expected",
    [
        ("checklist", "private invalid JSON", 0, 8, dict(input=50, output=13, tokens=63)),
        ("checklist", "<tool_call>{broken}</tool_call>", 0, 8, dict(input=50, output=13, tokens=63)),
        ("checklist", SURROGATE_OUTPUT, 0, 8, dict(input=50, output=13, tokens=63)),
        ("checklist", LIMIT_OUTPUT, 10, 1024, dict(input=50, output=1029, tokens=1079)),
        ("card", LIMIT_OUTPUT, 10, 1024, dict(input=40, output=1024, tokens=1064)),
        ("standalone", LIMIT_OUTPUT, 10, 1024, dict(input=40, output=1024, tokens=1064)),
    ],
    ids=[
        "invalid-final",
        "invalid-tool",
        "unpaired-surrogate",
        "limit-after-command",
        "limit-card",
        "limit-standalone",
    ],
)
def test_cpu_failure_usage(tmp_path, monkeypatch, scope, content, code, output, expected):
    standalone = scope == "standalone"
    command = scope == "checklist"
    workers = Project.parse(project())["workers"]
    workers["Developer"] = dict(role="Developer", harness="ollama", model=TAG, ollama_shell=True)
    lab = Lab(tmp_path / "plugin-data/galere", workers=workers)
    if standalone:
        turn = lab.engine.reserve_local("Read the checklist.")
    else:
        lab.create()
        turn = lab.engine.reserve_next(lab.project)

    replies = []
    if command:
        (tmp_path / "checklist").write_text("Q57 complete\n")
        replies.append(
            (0, f"<tool_call>{checklist(None)}</tool_call>", '{"prompt_eval_count":10,"eval_count":5}')
        )
    counters = json.dumps(dict(prompt_eval_count=40, eval_count=output))
    replies.append((code, content, counters))
    calls = install_cpu_runner(lab.store, monkeypatch, replies)
    apps = SimpleNamespace(grants=lambda *_: {"demo/project": "fixture-grant"})
    runtime.supervise(
        lab.store, turn["id"], apps=apps, prepare=lambda *_: (tmp_path, dict(PATH=os.defpath), [])
    )
    assert lab.engine.collect(turn["request"])
    lab.t += 1
    metrics = dict(backend="cpu", token_status="complete", **expected)
    if command:
        metrics["commands"] = 1
    for restart in (False, True):
        if restart:
            lab.boot()
        assert not lab.engine.collect(turn["request"])
        lab.engine.reconcile()
        with lab.store.transaction(read=True) as tx:
            (run,) = tx.all("SELECT * FROM runs")
        assert run["state"] == "failed" and run["handled"]
        assert run["metrics"] == metrics
        items = logs.transcript(lab.store, run)["items"]
        assert sum(item["kind"] == "command" for item in items) == int(command)
        assert not (tmp_path / "private-marker").exists()
        assert calls.read_text() == "x" * len(replies)
        for marker in ("private diagnostic", content, "private-marker"):
            assert marker not in str(run) + str(items)
        for filters in ({}, dict(project=lab.project)):
            stats = lab.service.read("stats", filters)
            entries = [row for row in stats["timeline"] if row["kind"] == "run"]
            if standalone and filters:
                assert not entries and not stats["usage"]
                continue
            (entry,) = entries
            assert entry["run"] == turn["id"] and entry["metrics"] == metrics
            (total,) = stats["usage"]
            assert total["runs"] == 1 and total["tokens"] == expected["tokens"]
            assert total["token_status"] == "complete"


@pytest.mark.skipif(sys.platform != "linux", reason="Linux CPU runner")
@pytest.mark.parametrize(
    "code,counters,expected",
    [
        (9, '{"prompt_eval_count":40,"eval_count":8}', dict(token_status="missing")),
        (10, '{"prompt_eval_count":40,"eval_count":1024', dict(token_status="missing")),
        (10, '{"prompt_eval_count":-1,"eval_count":false}', dict(token_status="missing")),
        (10, '{"prompt_eval_count":"40","eval_count":1024}', dict(output=1024, token_status="partial")),
        (10, '{"prompt_eval_count":40,"eval_count":1.5}', dict(input=40, token_status="partial")),
    ],
)
def test_cpu_unreliable_counts(store, monkeypatch, code, counters, expected):
    calls = install_cpu_runner(store, monkeypatch, [(code, LIMIT_OUTPUT, counters)])
    with pytest.raises(Error, match="Ollama"):
        local.run_task(store, "Report")
    assert local.status(store)["metrics"] == dict(backend="cpu", **expected)
    assert calls.read_text() == "x"


def test_opt_in_offline_runner_is_only_selected_during_discovery(store, monkeypatch):
    calls = []

    def transport(args, data, *other):
        calls.append(args[0])
        if args[0] == "curl":
            return 7, b"", b"000"
        if data:
            payload = json.loads(data)
            assert payload["messages"][0]["content"] == "CPU installation"
            assert "tools" not in payload
        out = installed(TAG) if not data else respond(json.loads(data))
        return 0, json.dumps(out).encode(), b""

    monkeypatch.setattr(ollama, "_call", transport)
    with pytest.raises(Error, match="Cannot reach"):
        ollama.check_access(store)
    runner = host.home(store) / "bin/galere-ollama-cpu"
    runner.parent.mkdir()
    runner.touch(mode=0o700)
    with pytest.raises(Error, match="Cannot reach"):
        ollama.check_access(store, http_only=True)
    (store.root / prompt_templates.OLLAMA_FILE).write_text("CPU installation")
    assert local.run_task(store, "Test")["metrics"]["backend"] == "cpu"
    assert calls == ["curl", "curl", "curl", runner, runner]


@pytest.mark.parametrize(
    "bad",
    [
        {"model": "other:7b"},
        {"done": False},
        {"done_reason": "length"},
        {"remote_host": "elsewhere"},
        {"message": {"role": "assistant", "content": "not JSON"}},
        {"message": {"role": "assistant", "content": '{"request":"old","status":"ready","answer":"ok"}'}},
        {"message": {"role": "assistant", "tool_calls": [{"function": {"name": "shell"}}]}},
        {"message": {"role": "assistant", "content": ""}},
    ],
)
def test_bad_reply_never_completes(store, monkeypatch, bad):
    def request(*args, payload=None, **kwargs):
        return installed(TAG) if payload is None else {**respond(payload), **bad}

    monkeypatch.setattr(ollama, "_request", request)
    with pytest.raises(Error):
        local.run_task(store, "Testing")
    with store.transaction(read=True) as tx:
        row = tx.one("SELECT * FROM runs")
        assert row["state"] == "failed" and row["result"] is None
        assert not tx.one("SELECT 1 FROM sessions")


def test_call_cancellation_keeps_heartbeats(monkeypatch):
    beats = []

    def check():
        beats.append(time.monotonic())
        if len(beats) == 3:
            raise harness.Interrupted("stop")

    monkeypatch.setenv("OLLAMA_API_KEY", "example")
    script = "import os,time; assert 'OLLAMA_API_KEY' not in os.environ; time.sleep(20)"
    with pytest.raises(harness.Interrupted):
        ollama._call([sys.executable, "-c", script], b"", check, 15)
    assert len(beats) == 3 and beats[-1] - beats[0] >= 0.4


def test_project_routine_real_checkout_no_credentials_in_request(tmp_path, api, monkeypatch):
    workers = Project.parse(project())["workers"]
    workers["Digest"] = dict(harness="ollama", model=TAG, role="Custom")
    job = dict(agent="Digest", cron="0 9 * * *", enabled=False, prompt="Summarize recent commits.")
    lab = Lab(tmp_path / "store", workers=workers, schedules=dict(digest=job))
    change(
        lab,
        lambda c: c["prompt_templates"].update(
            git_history="Read data · {{history}} · tip of the configured target branch fetched from origin",
            ollama_read_only="Read-only fixture",
            ollama_reply="Answer {{request}}",
        ),
    )
    original = repo(tmp_path / "repo")
    apps = SimpleNamespace(grants=lambda *_: {"demo/project": "fixture-grant"})

    def prepare(store, run, access):
        return workspace.prepare(store, run, access, remote=lambda _: original)

    def start(run):
        runtime.supervise(lab.store, run["id"], apps=apps, prepare=prepare)

    monkeypatch.setattr(lab, "start", start)
    ident = lab.engine.now(lab.project, "digest")
    lab.engine.reconcile()
    with lab.store.transaction(read=True) as tx:
        run = tx.run(ident)
        assert run["result"] == "ready" and run["state"] == "finished"
        assert not tx.one("SELECT 1 FROM sessions WHERE id=?", run["session"])
    assert "Summarize recent commits." in str(api)
    assert "Start fixture" in str(api) and "tools" not in api[0]
    system, task = api[0]["messages"]
    assert "Start fixture" not in system["content"] and "Read-only fixture" in system["content"]
    assert "Read data · " in task["content"] and task["content"].endswith("Answer " + run["request"])
    assert "tip of the configured target branch fetched from origin" in task["content"]
    assert task["content"].index("newest_commit") < task["content"].index("Summarize recent commits.")
    assert "fixture-grant" not in str(logs.transcript(lab.store, run))


def test_read_only_history_follows_fetched_target_in_reused_checkout(tmp_path):
    original = repo(tmp_path / "remote")
    git(original, "branch", "release")
    workers = Project.parse(project())["workers"]
    workers["Developer"].update(harness="ollama", model=TAG)
    lab = Lab(
        tmp_path / "store",
        workers=workers,
        resources=[dict(type="github_repository", name="demo/project", branch="release")],
    )
    lab.create()
    lab.engine.tick()
    run = lab.active("Developer")
    log = logs.Log(lab.store, run)

    def refresh():
        with github.cli_environment({"demo/project": "fixture"}, run["config"]["identity"]) as access:
            checkout = workspace.prepare(lab.store, run, access, remote=lambda _: original)
        _, message = ollama._turn(lab.store, run, checkout, log, "http").messages
        history = next(line for line in message["content"].splitlines() if '"newest_commit"' in line)
        folder, _, (directory,) = checkout
        return folder / directory["directory"], json.loads(history)[0]

    work, initial = refresh()
    head = git(work, "rev-parse", "HEAD")
    assert initial["newest_commit"]["subject"] == "Start fixture"
    draft = work / "draft"
    draft.write_text("staged")
    git(work, "add", draft.name)
    draft.write_text("unfinished")

    git(original, "switch", "release")
    git(original, "commit", "--allow-empty", "-m", "Release update")
    tip = git(original, "rev-parse", "--short", "HEAD")
    reused, current = refresh()
    assert reused == work
    assert current["newest_commit"] == dict(hash=tip, subject="Release update")
    assert current["older_commits"] == [initial["newest_commit"]]
    assert git(work, "rev-parse", "HEAD") == head
    assert git(work, "branch", "--show-current") == "release"
    assert git(work, "show", ":draft") == "staged"
    assert draft.read_text() == "unfinished"


def test_read_only_history_identifies_target_tip_and_bounds_older_subjects(tmp_path):
    root = repo(tmp_path / "source")
    env = {"PATH": os.defpath, "HOME": str(tmp_path), "GIT_CONFIG_NOSYSTEM": "1"}
    for title in ["Old", "One", "Two", "Three", "Four", 'Report "done" password=private-example']:
        git(root, "commit", "--allow-empty", "-m", title)
    git(tmp_path, "clone", root, "checkout")
    head = git(root, "rev-parse", "--short", "HEAD")
    directory = dict(name="org/repo", branch="main", directory="checkout")
    (history,) = ollama._commits((tmp_path, env, [directory]))
    assert history["repository"] == "org/repo" and history["newest_commit"]["hash"] == head
    assert history["newest_commit"]["subject"] == 'Report "done" [redacted]'
    assert [item["subject"] for item in history["older_commits"]] == ["Four", "Three", "Two", "One"]


def test_ollama_no_terminal_fallthrough(store):
    session = dict(worker="Check", harness="ollama", project="demo", card="example", thread="thread")
    assert terminal.resume_command(session) is None
    with pytest.raises(Error, match="does not support direct terminal"):
        terminal._take(store, session)


@pytest.mark.parametrize("shell", ["bash", "dash"])
def test_shell_commands_cannot_read_later_script_lines(shell, tmp_path, monkeypatch):
    executable = shutil.which(shell)
    if not executable:
        pytest.skip(f"requires {shell}")
    # Exercise both implementations of /bin/sh with the production arguments.
    monkeypatch.setattr(subprocess, "Popen", partial(subprocess.Popen, executable=executable))
    workspace = (tmp_path, dict(PATH=os.defpath), [])
    script = "cat\necho ran >> marker; echo out; echo err >&2; exit 7\n"
    code, output = ollama_shell._command(script, workspace, lambda: None)
    assert output == "out\nerr\n"
    assert (tmp_path / "marker").read_text() == "ran\n"
    assert code == 7


def test_shell_only_accepts_named_tool_and_redacts_grants(tmp_path, store):
    log = logs.Log(store, {"id": "test"}, ["fixture-grant"])
    messages = []
    workspace = (tmp_path, dict(PATH=os.defpath, TEST_VALUE="fixture-grant"), [])

    def call(name):
        return {"tool_calls": [{"function": {"name": name, "arguments": {"command": 'echo "$TEST_VALUE"'}}}]}

    with pytest.raises(Error, match="Unsupported"):
        ollama_shell.apply(call("unknown"), messages, workspace, log, lambda: None)
    ollama_shell.apply(call("shell"), messages, workspace, log, lambda: None)
    assert messages[-1]["role"] == "tool"
    assert "Exit code 0" in str(messages) and "[redacted]" in str(messages)
    assert "fixture-grant" not in str(messages) + log.path.read_text()


@pytest.mark.parametrize("interrupt", ["cancel", "timeout"])
@pytest.mark.parametrize("redirect", [False, True], ids=["pipe-open", "final-eof"])
def test_shell_stops_descendant_after_parent_exits(tmp_path, monkeypatch, interrupt, redirect):
    command = """
        echo $$ > parent
        sh -c '
            trap "" TERM
            echo $$ > descendant
            : > ready
            while [ ! -f release ]; do sleep 0.01; done
            if [ -f redirect ]; then exec >/dev/null 2>&1; fi
            sleep 1
            echo late > marker
        ' &
        exit 0
    """
    if redirect:
        (tmp_path / "redirect").touch()

    def running(name):
        pid = int((tmp_path / name).read_text())
        try:
            return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:
            return False

    interrupted = False

    class InterruptingSelector(ollama_shell.selectors.DefaultSelector):
        def select(self, timeout=None):
            nonlocal interrupted
            if not (tmp_path / "ready").exists() or running("parent"):
                return super().select(timeout)
            assert running("descendant")
            interrupted = True
            (tmp_path / "release").touch()
            if redirect:
                # Return the real EOF in this wait, without an intervening poll.
                events = super().select(5)
                assert events
                return events
            return super().select(timeout)

    def check():
        if interrupted and interrupt == "cancel":
            raise harness.Interrupted("cancelled")

    def monotonic():
        return time.monotonic() + (121 if interrupted and interrupt == "timeout" else 0)

    monkeypatch.setattr(ollama_shell, "time", SimpleNamespace(monotonic=monotonic, sleep=time.sleep))
    monkeypatch.setattr(ollama_shell.selectors, "DefaultSelector", InterruptingSelector)
    error, message = (harness.Interrupted, "cancelled") if interrupt == "cancel" else (Error, "timed out")
    try:
        with pytest.raises(error, match=message):
            ollama_shell._command(command, (tmp_path, dict(PATH=os.defpath), []), check)
    finally:
        (tmp_path / "release").touch()
    assert not running("descendant")
    time.sleep(1.1)
    assert not (tmp_path / "marker").exists()


@pytest.mark.parametrize("interrupt", ["cancel", "timeout"])
@pytest.mark.parametrize("phase", ["model", "shell", "verification"])
def test_shell_stops_previous_group_on_later_interruption(tmp_path, monkeypatch, interrupt, phase):
    workers = Project.parse(project())["workers"]
    workers["Developer"].update(harness="ollama", model=TAG, ollama_shell=True)
    lab = Lab(tmp_path / "store", workers=workers)
    if phase == "verification":
        lab.forge.open()
        lab.tool("intake", issue=ISSUE)
    else:
        lab.create()
    turn = lab.engine.reserve_next(lab.project)
    engine = runtime.engine(lab.store)
    args = [sys.executable, "-m", "tests.ollama_fixture", str(tmp_path), turn["id"], phase]
    with (
        subprocess.Popen(["sleep", "30"], start_new_session=True) as unrelated,
        subprocess.Popen(args) as owner,
    ):
        try:
            until(lambda: (tmp_path / "ready").exists() or owner.poll() is not None, seconds=10)
            assert owner.poll() is None
            parent = int((tmp_path / "parent").read_text())
            writer = int((tmp_path / "pid").read_text())
            assert not psutil.pid_exists(parent)
            assert os.getpgid(writer) == parent and psutil.Process(writer).status() != psutil.STATUS_ZOMBIE
            if phase == "shell":
                second = int((tmp_path / "second").read_text())
                assert os.getpgid(second) == second
            if interrupt == "cancel":
                with lab.store.transaction() as tx:
                    tx.execute("UPDATE runs SET cancel='terminate' WHERE id=?", turn["id"])
                engine.reconcile()
            else:
                (tmp_path / "expire").touch()
            assert owner.wait(timeout=10) == 0
            assert unrelated.poll() is None
        finally:
            unrelated.terminate()
            if owner.poll() is None:
                owner.terminate()

    engine.reconcile()
    with lab.store.transaction(read=True) as tx:
        run = tx.run(turn["id"])
    items = logs.transcript(lab.store, run)["items"]
    if phase == "verification":
        assert any("Waiting for the PR read" in item["text"] and "in 1s" in item["text"] for item in items)
        assert any("Verification interrupted after the Worker replied" in item["text"] for item in items)
        if interrupt == "cancel":
            assert run["state"] == "cancelled"
            lab.operator("card.retry", card=run["card"])
            retry = lab.engine.reserve_next(lab.project)
            assert retry["card"] == run["card"] and retry["worker"] == run["worker"]
        else:
            assert run["state"] == "verifying"
            resume_saved_delivery(lab, run, monkeypatch)
    else:
        assert run["state"] == ("cancelled" if interrupt == "cancel" else "failed")
        assert [item["text"] for item in items if item["kind"] == "error"] == [
            "Turn interrupted or timed out"
        ]
    time.sleep(2)
    assert (tmp_path / "survivors").read_text() == "[]"
    assert not (tmp_path / "marker").exists()
    assert not (tmp_path / "second-marker").exists()
    if phase == "verification":
        assert (tmp_path / "before-defer").read_text() == "[]"


def resume_saved_delivery(lab, run, monkeypatch):
    pending = run["context"]["pending_check"]
    assert json.loads(pending["raw"]) == dict(
        request=run["request"], status="ready", links=dict(task=ISSUE, delivery=PR)
    )
    lab.forge.publish(run)
    monkeypatch.setattr(runtime, "GitHub", lambda *_: lab.forge)
    monkeypatch.setattr(ollama, "execute", lambda *_a, **_kw: pytest.fail("Worker ran twice"))
    apps = SimpleNamespace(client=None, grants=lambda *_: {"demo/project": "fixture-grant"})
    monkeypatch.setattr(lab, "start", lambda r: runtime.supervise(lab.store, r["id"], apps=apps))
    lab.t = pending["after"] - lab.epoch
    lab.engine.reconcile()
    lab.engine.reconcile()
    with lab.store.transaction(read=True) as tx:
        assert tx.run(run["id"])["result"] == "ready"


@pytest.mark.parametrize("interrupt", ["cancel", "timeout"])
def test_shell_stops_writer_during_blocked_pr_read(tmp_path, monkeypatch, interrupt):
    workers = Project.parse(project())["workers"]
    workers["Developer"].update(harness="ollama", model=TAG, ollama_shell=True)
    lab = Lab(tmp_path / "store", workers=workers)
    lab.forge.open()
    lab.tool("intake", issue=ISSUE)
    turn = lab.engine.reserve_next(lab.project)
    engine = runtime.engine(lab.store)
    args = [sys.executable, "-m", "tests.ollama_fixture", str(tmp_path), turn["id"], "read"]
    with (
        subprocess.Popen(["sleep", "30"], start_new_session=True) as unrelated,
        subprocess.Popen(args, env=dict(os.environ, TMPDIR=str(tmp_path))) as owner,
    ):
        try:
            until(lambda: (tmp_path / "reading").exists() or owner.poll() is not None, seconds=10)
            assert owner.poll() is None
            writer = int((tmp_path / "pid").read_text())
            assert writer in live_commands(tmp_path)
            if interrupt == "cancel":
                with lab.store.transaction() as tx:
                    tx.execute("UPDATE runs SET cancel='terminate' WHERE id=?", turn["id"])
                engine.reconcile()
                survivors = live_commands(tmp_path)
                with lab.store.transaction(read=True) as tx:
                    assert tx.run(turn["id"])["state"] == "cancelled"
                lab.operator("card.retry", card=turn["card"])
                retry = lab.engine.reserve_next(lab.project)
                assert (retry["card"], retry["worker"]) == (turn["card"], turn["worker"])
            else:
                (tmp_path / "expire").touch()
                # Stop the writer while the HTTP response is still outstanding.
                until(lambda: not live_commands(tmp_path), seconds=3)
                assert owner.wait(timeout=15) == 0
                with lab.store.transaction(read=True) as tx:
                    run = tx.run(turn["id"])
                assert run["state"] == "verifying"
                survivors = live_commands(tmp_path)
                resume_saved_delivery(lab, run, monkeypatch)
            assert unrelated.poll() is None
        finally:
            (tmp_path / "release").touch()
            unrelated.terminate()
            if owner.poll() is None:
                owner.terminate()
    time.sleep(0.5)
    assert not survivors
    assert not (tmp_path / "marker").exists()


@pytest.fixture
def shell_action(tmp_path, action):
    workers = Project.parse(project())["workers"]
    workers["Developer"].update(harness="ollama", model=TAG, ollama_shell=True)
    lab = Lab(tmp_path / "store", workers=workers, slots=2 if action == "remove" else 1)
    if action == "remove":
        # Reserve another run first so a later saved reply must protect both.
        lab.create(title="Still running")
        lab.start(lab.engine.reserve_next(lab.project))
    card = lab.create()
    turn = lab.engine.reserve_next(lab.project)
    if action == "remove":
        stop = partial(lab.operator, "remove")
    elif action == "technician":
        with lab.store.transaction() as tx:
            tx.execute("INSERT INTO profiles VALUES('tech','Technician','',1)")
            tech = tx.one("SELECT * FROM profiles WHERE name='tech'")
        stop = partial(lab.service.staff, tech, "terminate", {"run": turn["id"]})
    else:
        stop = partial(lab.operator, "card." + action, card=card)
    return lab, turn, stop


@pytest.mark.parametrize("action", ["technician", "terminate"])
@pytest.mark.parametrize("phase", ["reply", "commit", "contention"])
def test_termination_before_shell_completion(tmp_path, monkeypatch, shell_action, phase):
    lab, turn, terminate = shell_action
    card = turn["card"]
    args = [sys.executable, "-m", "tests.ollama_fixture", str(tmp_path), turn["id"], phase]
    with subprocess.Popen(args) as owner:
        try:
            until(lambda: (tmp_path / "ready").exists() or owner.poll() is not None, seconds=10)
            assert owner.poll() is None
            parent = int((tmp_path / "parent").read_text())
            writer = int((tmp_path / "pid").read_text())
            assert not psutil.pid_exists(parent)
            assert os.getpgid(writer) == parent and writer in live_commands(tmp_path)
            terminate()
            with lab.store.transaction(read=True) as tx:
                assert tx.run(turn["id"])["cancel"] == "terminate"
                assert not tx.one("SELECT 1 FROM completions WHERE request=?", turn["request"])
            engine = runtime.engine(lab.store)
            if phase == "contention":
                stop = engine.transport.stop

                def stop_during_save(run):
                    # The scheduler has checked for a completion. Block the supervisor's
                    # BEGIN IMMEDIATE until the real stop has exhausted its grace period.
                    with lab.store.transaction() as tx:
                        tx.event("fixture.busy")
                        (tmp_path / "resume").touch()
                        until(lambda: (tmp_path / "saving").exists(), seconds=5)
                        assert writer in live_commands(tmp_path)
                        stop(run)

                monkeypatch.setattr(engine.transport, "stop", stop_during_save)
                engine.reconcile()
                owner.wait(timeout=10)
            else:
                (tmp_path / "resume").touch()
                assert owner.wait(timeout=10) == 0
                with lab.store.transaction(read=True) as tx:
                    saved = tx.one("SELECT raw FROM completions WHERE request=?", turn["request"])
                    assert json.loads(saved["raw"]) == dict(request=turn["request"], status="ready")

                # Reconcile only after exit. No scheduler signal can help the supervisor.
                engine.reconcile()
            with lab.store.transaction(read=True) as tx:
                assert tx.run(turn["id"])["state"] == "cancelled"
            lab.operator("card.retry", card=card)
            retry = lab.engine.reserve_next(lab.project)
            assert (retry["card"], retry["worker"]) == (card, turn["worker"])
            survivors = live_commands(tmp_path)
        finally:
            (tmp_path / "resume").touch()
            (tmp_path / "release").touch()
            if owner.poll() is None:
                owner.terminate()

    run_twelve_commands(lab, tmp_path, monkeypatch, retry, "retry")
    change(lab, lambda cfg: cfg["workers"]["Developer"].update(ollama_shell=False))
    lab.boot()
    lab.operator("card.take", card=card)
    lab.operator("say", card=card, session=retry["session"], text="Run the check again.")
    dialogue = lab.engine.reserve_next(lab.project)
    assert dialogue["session"] == retry["session"]
    run_twelve_commands(lab, tmp_path, monkeypatch, dialogue, "dialogue")
    assert (tmp_path / "marker").read_text().splitlines() == [
        f"{label}-{i}" for label in ("retry", "dialogue") for i in range(1, 13)
    ]
    assert not survivors
    if phase != "contention":
        assert (tmp_path / "at-save").read_text() == "[]"


def run_twelve_commands(lab, tmp_path, monkeypatch, run, label):
    def request(store, check, timeout, *, backend="http", payload=None):
        if payload is None:
            return installed(TAG)
        results = [m["content"] for m in payload["messages"] if m["role"] == "tool"]
        assert all(result == "Exit code 0\n" for result in results)
        if len(results) == 12:
            assert "tools" not in payload
            reply = (
                "Done" if label == "dialogue" else json.dumps(dict(request=run["request"], status="ready"))
            )
            return dict(model=TAG, done=True, message=dict(role="assistant", content=reply))
        assert "tools" in payload
        command = f"cat\necho {label}-{len(results) + 1} >> marker"
        call = dict(function=dict(name="shell", arguments=dict(command=command)))
        return dict(model=TAG, done=True, message=dict(role="assistant", tool_calls=[call]))

    monkeypatch.setattr(ollama, "_request", request)
    apps = SimpleNamespace(grants=lambda *_: {"demo/project": "fixture-grant"})
    runtime.supervise(
        lab.store, run["id"], apps=apps, prepare=lambda *_: (tmp_path, dict(PATH=os.defpath), [])
    )
    lab.engine.reconcile()
    with lab.store.transaction(read=True) as tx:
        result = tx.run(run["id"])
        assert result["result"] == ("dialogue" if label == "dialogue" else "ready"), result["message"]
        assert result["metrics"]["commands"] == 12


@pytest.fixture
def workspace_writer(tmp_path, shell_action):
    """Pause just before the supervisor attempts to save a valid reply."""
    lab, turn, _ = shell_action
    folder = workspace.directory(lab.store, turn)
    folder.mkdir(parents=True)
    (folder / "edit").write_text("unpublished")
    args = [sys.executable, "-m", "tests.ollama_fixture", str(tmp_path), turn["id"], "workspace"]
    with (
        subprocess.Popen(["sleep", "30"], start_new_session=True) as unrelated,
        subprocess.Popen(args) as owner,
    ):
        try:
            until(lambda: (tmp_path / "ready").exists() or owner.poll() is not None, seconds=10)
            assert owner.poll() is None
            writer = int((tmp_path / "pid").read_text())
            assert writer in live_commands(tmp_path)
            assert not psutil.pid_exists(int((tmp_path / "parent").read_text()))
            yield folder, owner, writer
            assert unrelated.poll() is None
        finally:
            (tmp_path / "resume").touch()
            (tmp_path / "release").touch()
            unrelated.terminate()
            if owner.poll() is None:
                owner.terminate()


@pytest.mark.parametrize("action", ["park", "restart", "delete"])
def test_card_action_before_shell_completion(tmp_path, action, shell_action, workspace_writer):
    lab, turn, stop = shell_action
    folder, owner, writer = workspace_writer
    card = turn["card"]
    stop()
    with lab.store.transaction(read=True) as tx:
        assert tx.run(turn["id"])["cancel"] == action
        assert not tx.one("SELECT 1 FROM completions WHERE request=?", turn["request"])
    workspace.clean(lab.store)
    assert (folder / "edit").exists()
    (tmp_path / "resume").touch()
    assert owner.wait(timeout=10) == 0
    assert (tmp_path / "at-save").read_text() == "[]"
    lab.engine.reconcile()
    with lab.store.transaction(read=True) as tx:
        assert tx.run(turn["id"])["state"] == "cancelled"
        assert not tx.one("SELECT 1 FROM events WHERE run=? AND kind='result.applied'", turn["id"])
        assert tx.one("SELECT 1 FROM cleanup WHERE card=?", card)
    assert not live_commands(tmp_path)
    workspace.clean(lab.store)
    assert not folder.parent.exists()
    with lab.store.transaction(read=True) as tx:
        assert not tx.one("SELECT 1 FROM cleanup WHERE card=?", card)

    if action == "park":
        lab.operator("card.unpark", card=card)
    if action == "delete":
        assert not lab.board()
    else:
        fresh = lab.engine.reserve_next(lab.project)
        assert fresh["card"] == card and fresh["worker"] == turn["worker"]
        if action == "park":
            assert fresh["session"] == turn["session"] and fresh["generation"] == turn["generation"]
        else:
            assert fresh["session"] != turn["session"] and fresh["generation"] == turn["generation"] + 1
            saved = folder.parent.with_name(f"{card}.restart-{turn['generation']}") / turn["worker"]
            assert (saved / "edit").read_text() == "unpublished"
        assert workspace.directory(lab.store, fresh) == folder
        folder.mkdir(parents=True)
        (folder / "marker").write_text("new\n")

    (tmp_path / "release").touch()
    assert writer not in live_commands(tmp_path)
    if action == "delete":
        assert not folder.parent.exists()
    else:
        assert (folder / "marker").read_text() == "new\n"


def collect_shell_reply(tmp_path, shell_action, workspace_writer, *, retry=True):
    lab, turn, stop = shell_action
    _, owner, writer = workspace_writer
    (tmp_path / "resume").touch()
    assert owner.wait(timeout=10) == 0
    assert writer in live_commands(tmp_path)
    if retry:
        check_deferred_action(lab, turn, stop)

    lab.engine.reconcile()
    lab.engine.reconcile()
    workspace.clean(lab.store)
    with lab.store.transaction(read=True) as tx:
        run = tx.run(turn["id"])
        assert run["handled"] and run["state"] == "finished" and run["result"] == "ready"
        assert not tx.one("SELECT 1 FROM completions WHERE request=?", turn["request"])
        assert len(tx.all("SELECT 1 FROM events WHERE run=? AND kind='result.applied'", turn["id"])) == 1


def check_deferred_action(lab, turn, stop):
    card = turn["card"]
    with lab.store.transaction(read=True) as tx:
        saved = tx.one("SELECT * FROM completions WHERE request=?", turn["request"])
        assert not saved["error"]
        assert json.loads(saved["raw"]) == dict(request=turn["request"], status="ready")
        assert not tx.run(turn["id"])["handled"]
        before = tx.project(lab.project)
        active = tx.all("SELECT id, card FROM runs WHERE project=? AND handled=0", lab.project)
        cards = [tx.card(r["card"]) for r in active]

    with pytest.raises(Error, match="already saved"):
        stop()
    with lab.store.transaction(read=True) as tx:
        assert tx.project(lab.project) == before
        assert [tx.card(r["card"]) for r in active] == cards
        for row in active:
            current = tx.run(row["id"])
            assert not current["cancel"] and not current["handled"]
        assert tx.one("SELECT * FROM completions WHERE request=?", turn["request"]) == saved
        assert not tx.one("SELECT 1 FROM cleanup")
        assert not tx.option("restart-" + card)
        assert not tx.one(
            "SELECT 1 FROM events WHERE kind IN ('run.terminate','card.terminate','card.park',"
            "'card.restart','card.delete')"
        )


@pytest.mark.parametrize("action", ["technician", "terminate", "park", "restart", "delete"])
def test_termination_after_shell_completion(tmp_path, shell_action, workspace_writer):
    lab, turn, _ = shell_action
    folder, _, writer = workspace_writer
    card = turn["card"]
    collect_shell_reply(tmp_path, shell_action, workspace_writer)
    with pytest.raises(Error, match="not waiting for a retry"):
        lab.operator("card.retry", card=card)
    following = lab.engine.reserve_next(lab.project)
    assert following["card"] == card and following["worker"] == "Reviewer"
    assert (folder / "edit").read_text() == "unpublished"
    assert writer in live_commands(tmp_path)
    (tmp_path / "release").touch()
    until(lambda: (folder / "marker").exists() and (folder / "marker").read_text() == "late\n")


@pytest.mark.parametrize("action", ["park", "restart", "delete"])
@pytest.mark.parametrize("retry", [False, True], ids=["first", "retry"])
@pytest.mark.parametrize("reboot", [False, True], ids=["same-scheduler", "after-reboot"])
def test_card_action_after_collection(tmp_path, action, retry, reboot, shell_action, workspace_writer):
    lab, turn, stop = shell_action
    folder, _, writer = workspace_writer
    card = turn["card"]
    collect_shell_reply(tmp_path, shell_action, workspace_writer, retry=retry)
    if reboot:
        lab.boot()
    with lab.store.transaction(read=True) as tx:
        before = tx.card(card)
        sessions = tx.all("SELECT * FROM sessions WHERE card=?", card)
    with pytest.raises(Error, match="background command"):
        stop()
    workspace.clean(lab.store)
    with lab.store.transaction(read=True) as tx:
        assert tx.card(card) == before
        assert tx.all("SELECT * FROM sessions WHERE card=?", card) == sessions
        assert not tx.one("SELECT 1 FROM cleanup WHERE card=?", card)
        assert not tx.option("restart-" + card)
    assert (folder / "edit").read_text() == "unpublished"
    assert writer in live_commands(tmp_path)

    (tmp_path / "release").touch()
    until(lambda: not live_commands(tmp_path))
    assert (folder / "marker").read_text() == "late\n"
    stop()
    workspace.clean(lab.store)
    assert not folder.parent.exists()
    if action == "park":
        lab.operator("card.unpark", card=card)
        review = lab.engine.reserve_next(lab.project)
        assert review["card"] == card and review["worker"] == "Reviewer"
        assert review["generation"] == turn["generation"]
    elif action == "restart":
        saved = folder.parent.with_name(f"{card}.restart-{turn['generation']}") / turn["worker"]
        assert (saved / "edit").read_text() == "unpublished"
        assert (saved / "marker").read_text() == "late\n"
        fresh = lab.engine.reserve_next(lab.project)
        assert fresh["card"] == card and fresh["worker"] == turn["worker"]
        assert fresh["generation"] == turn["generation"] + 1 and fresh["session"] != turn["session"]
        assert workspace.directory(lab.store, fresh) == folder
        folder.mkdir(parents=True)
        (folder / "marker").write_text("new\n")
    else:
        assert not lab.board()

    (tmp_path / "release").touch()
    workspace.clean(lab.store)
    if action == "restart":
        assert (folder / "marker").read_text() == "new\n"
    else:
        assert not folder.parent.exists()
    with lab.store.transaction(read=True) as tx:
        run = tx.run(turn["id"])
        assert run["result"] == "ready" and not run["cancel"]
        assert len(tx.all("SELECT 1 FROM events WHERE run=? AND kind='result.applied'", turn["id"])) == 1
        assert not tx.one("SELECT 1 FROM cleanup WHERE card=?", card)


@pytest.mark.parametrize("action", ["park", "restart", "delete"])
def test_deferred_card_action_preserves_following_run(tmp_path, shell_action, workspace_writer):
    lab, turn, stop = shell_action
    collect_shell_reply(tmp_path, shell_action, workspace_writer, retry=False)
    lab.engine.tick()
    review = lab.active("Reviewer")
    assert review["card"] == turn["card"]
    with pytest.raises(Error, match="background command"):
        stop()
    with lab.store.transaction(read=True) as tx:
        assert not tx.run(review["id"])["cancel"]
        assert not tx.one("SELECT 1 FROM cleanup WHERE card=?", turn["card"])
    (tmp_path / "release").touch()
    until(lambda: not live_commands(tmp_path))


@pytest.mark.parametrize("action", ["close"])
@pytest.mark.parametrize("case", ["same-scheduler", "after-reboot", "already-exited"])
def test_closed_card_waits_for_background_command(tmp_path, case, shell_action, workspace_writer):
    lab, turn, close = shell_action
    folder, _, writer = workspace_writer
    card = turn["card"]
    collect_shell_reply(tmp_path, shell_action, workspace_writer, retry=False)
    if case == "after-reboot":
        lab.boot()

    # A surviving command must neither bypass review nor prevent a clean retry.
    lab.engine.tick()
    review = lab.act("Reviewer", "accept")
    assert lab.active("Reviewer")["session"] == review["session"]
    assert "outside the card checkouts" in lab.board()[card]["reason"]
    (folder / "edit").unlink()
    lab.act("Reviewer", "accept")
    assert lab.board()[card]["phase"] == "approval"
    assert writer in live_commands(tmp_path)

    def release():
        (tmp_path / "release").touch()
        until(lambda: not live_commands(tmp_path))
        assert (folder / "marker").read_text() == "late\n"

    lab.operator("card.accept", card=card)
    if case == "already-exited":
        release()
    close()
    assert lab.board()[card]["phase"] == "closed"

    # The same pass can still release another card in this project.
    other, other_folder = waiting_workspace(lab)
    lab.operator("card.accept", card=other)
    lab.operator("card.close", card=other)
    active = lab.create()
    lab.engine.tick()
    run = lab.active("Developer")
    assert run["card"] == active
    live = workspace.directory(lab.store, run)
    live.mkdir(parents=True)
    (live / "edit").write_text("keep")
    workspace.clean(lab.store)
    assert not other_folder.parent.exists()

    if case != "already-exited":
        if case == "after-reboot":
            lab.boot()
        lab.engine.reconcile()
        workspace.clean(lab.store)
        with lab.store.transaction(read=True) as tx:
            assert tx.one("SELECT 1 FROM cleanup WHERE card=?", card)
            assert not tx.one("SELECT 1 FROM events WHERE card=? AND kind='workspace.cleaned'", card)
        assert folder.is_dir() and writer in live_commands(tmp_path)
        release()
        workspace.clean(lab.store)

    assert not folder.parent.exists()
    lab.engine.reconcile()
    workspace.clean(lab.store)
    assert not folder.parent.exists()
    assert lab.active("Developer")["id"] == run["id"]
    assert (live / "edit").read_text() == "keep"
    with lab.store.transaction(read=True) as tx:
        assert tx.card(card)["phase"] == "closed"
        assert not tx.one("SELECT 1 FROM cleanup WHERE card=?", card)
        assert len(tx.all("SELECT 1 FROM events WHERE run=? AND kind='result.applied'", turn["id"])) == 1
        for kind in ("card.close", "workspace.cleaned"):
            assert len(tx.all("SELECT 1 FROM events WHERE card=? AND kind=?", card, kind)) == 1
        assert not tx.one("SELECT 1 FROM events WHERE card=? AND kind='workspace.cleanup_failed'", card)


@pytest.mark.parametrize("action", ["park"])
def test_automatic_park_skips_only_card_with_background_command(tmp_path, shell_action, workspace_writer):
    lab, turn, _ = shell_action
    folder, _, writer = workspace_writer
    collect_shell_reply(tmp_path, shell_action, workspace_writer, retry=False)
    card = turn["card"]
    (folder / "edit").unlink()
    lab.engine.tick()
    lab.act("Reviewer", "accept")
    (folder / "artifact").write_text("temporary")
    lab.t += 60
    other, other_folder = waiting_workspace(lab)
    lab.boot()
    with lab.store.transaction() as tx:
        tx.set_option("settings", Settings(disk_mib=100).model_dump())
    lab.t += 7 * 86400
    lab.metrics["disk_mib"] = 99
    lab.engine.tick()
    assert lab.board()[other]["hold"] == "parked" and not other_folder.parent.exists()
    lab.engine.tick()  # No other eligible card remains.
    assert lab.board()[card]["phase"] == "approval" and not lab.board()[card]["hold"]
    with lab.store.transaction(read=True) as tx:
        assert not tx.one("SELECT 1 FROM events WHERE card=? AND kind='workspace.cleaned'", card)
        assert not tx.one("SELECT 1 FROM notices WHERE id=?", "disk-" + card)
        assert not tx.one("SELECT 1 FROM cleanup WHERE card=?", card)
    assert (folder / "artifact").read_text() == "temporary"
    assert writer in live_commands(tmp_path)
    (tmp_path / "release").touch()
    until(lambda: not live_commands(tmp_path))
    assert (folder / "marker").read_text() == "late\n"
    lab.engine.tick()
    assert lab.board()[card]["hold"] == "parked" and not folder.parent.exists()
    with lab.store.transaction(read=True) as tx:
        assert tx.one("SELECT 1 FROM events WHERE card=? AND kind='workspace.cleaned'", card)
        assert tx.one("SELECT 1 FROM notices WHERE id=?", "disk-" + card)


def test_card_cleanup_retains_other_cards_and_project_jobs(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    first, second = lab.create(), lab.create()
    key = "ollama-groups-" + lab.project
    live = {102, 103, 104, 105}
    monkeypatch.setattr(psutil, "pid_exists", lambda pid: False)
    monkeypatch.setattr(ollama_shell, "_group_exists", live.__contains__)
    monkeypatch.setattr(ollama_shell, "_group_running", live.__contains__)
    with lab.store.transaction() as tx:
        ollama_shell.remember_groups(tx, lab.project, first, [102])
        ollama_shell.remember_groups(tx, lab.project, second, [103])
        ollama_shell.remember_groups(tx, lab.project, first, [104])
        ollama_shell.remember_groups(tx, lab.project, None, [105])

    with pytest.raises(Error, match="background command"):
        lab.operator("card.delete", card=second)
    live.remove(103)
    lab.operator("card.delete", card=second)
    lab.boot()
    live.remove(104)
    with pytest.raises(Error, match="background command"):
        lab.operator("card.restart", card=first)
    live.remove(102)
    lab.operator("card.restart", card=first)
    monkeypatch.setattr(host, "unregister", lambda *_: None)
    with pytest.raises(Error, match="background command"):
        lab.operator("remove")
    live.remove(105)
    assert lab.operator("remove")
    with lab.store.transaction(read=True) as tx:
        assert tx.option(key) is None


def handoff_during_scan(tmp_path, writer, monkeypatch):
    """Fork a replacement after enumeration but before checking the original writer."""
    pids = psutil.pids
    group = os.getpgid(writer)
    child = tmp_path / "child"

    def snapshot():
        before = pids()
        monkeypatch.setattr(psutil, "pids", pids)
        assert writer in before
        (tmp_path / "handoff").touch()
        until(lambda: child.exists() and child.read_text() and writer not in live_commands(tmp_path))
        replacement = int(child.read_text())
        assert replacement not in before and os.getpgid(replacement) == group
        return before

    monkeypatch.setattr(psutil, "pids", snapshot)


@pytest.mark.parametrize("action", ["remove"])
@pytest.mark.parametrize(
    "order",
    ["saved-first", "retry-live", "retry-after-reboot", "handoff", "handoff-after-reboot", "removal-first"],
)
def test_project_removal_during_shell_completion(
    tmp_path, monkeypatch, shell_action, workspace_writer, order
):
    lab, turn, remove = shell_action
    folder, owner, writer = workspace_writer
    sibling = lab.active("Developer")
    other = lab.service.projects.create(project(name="Other"), paused=False)
    lab.service.operator("card.create", dict(project=other, title="Independent", links={"task": "work:Y"}))
    independent = lab.engine.reserve_next(other)
    lab.start(independent)
    untouched = workspace.directory(lab.store, independent)
    untouched.mkdir(parents=True)
    (untouched / "edit").write_text("keep")
    unregistered = []
    monkeypatch.setattr(host, "unregister", lambda store, project: unregistered.append(project))
    with lab.store.transaction(read=True) as tx:
        other_run = tx.run(independent["id"])
        other_card = tx.card(independent["card"])

    saved_first = order != "removal-first"
    if saved_first:
        collect_shell_reply(tmp_path, shell_action, workspace_writer)
        assert not unregistered
        assert sibling["request"] in lab.pending
        assert writer in live_commands(tmp_path)
        if order.endswith("after-reboot"):
            lab.boot()
        if order != "saved-first":
            if order.startswith("handoff"):
                handoff_during_scan(tmp_path, writer, monkeypatch)
            with pytest.raises(Error, match="background command"):
                remove()
            if order.startswith("handoff"):
                writer = int((tmp_path / "child").read_text())
                # The deferred request must retain protection for another retry.
                with pytest.raises(Error, match="background command"):
                    remove()
            assert not unregistered
            with lab.store.transaction(read=True) as tx:
                assert not tx.project(lab.project)["paused"]
                assert not tx.run(sibling["id"])["cancel"]
                assert tx.card(turn["card"]) and tx.card(sibling["card"])
                assert not tx.one("SELECT 1 FROM cleanup")
            workspace.clean(lab.store)
            assert (folder / "edit").read_text() == "unpublished"
            assert writer in live_commands(tmp_path)
        (tmp_path / "release").touch()
        until(lambda: not live_commands(tmp_path))
        assert (folder / "marker").read_text() == "late\n"
    else:
        reconcile = lab.engine.reconcile

        def resume_after_cancellation():
            # Let the supervisor finish before the scheduler can signal it.
            with lab.store.transaction(read=True) as tx:
                assert tx.project(lab.project)["paused"]
                assert all(tx.run(r["id"])["cancel"] == "remove" for r in (sibling, turn))
                assert not tx.one("SELECT 1 FROM completions WHERE request=?", turn["request"])
            (tmp_path / "resume").touch()
            assert owner.wait(timeout=10) == 0
            assert (tmp_path / "at-save").read_text() == "[]"
            reconcile()

        monkeypatch.setattr(lab.engine, "reconcile", resume_after_cancellation)

    assert remove()
    assert unregistered == [lab.project]
    with lab.store.transaction(read=True) as tx:
        assert tx.one("SELECT removed FROM projects WHERE id=?", lab.project)["removed"] is not None
        assert not tx.one("SELECT 1 FROM cards WHERE project=? AND deleted IS NULL", lab.project)
        assert tx.run(sibling["id"])["state"] == "cancelled"
        result = tx.run(turn["id"])
        assert result["state"] == ("finished" if saved_first else "cancelled")
        if saved_first:
            assert result["result"] == "ready" and not result["cancel"]
        applied = tx.all("SELECT 1 FROM events WHERE run=? AND kind='result.applied'", turn["id"])
        assert len(applied) == int(saved_first)
        assert tx.one("SELECT 1 FROM cleanup WHERE card=?", turn["card"])
        assert not tx.project(other)["paused"]
        assert tx.run(independent["id"]) == other_run
        assert tx.card(independent["card"]) == other_card
    assert not live_commands(tmp_path)
    workspace.clean(lab.store)
    assert not folder.parent.exists()
    (tmp_path / "release").touch()
    workspace.clean(lab.store)
    assert not folder.parent.exists()
    assert (untouched / "edit").read_text() == "keep"
    with lab.store.transaction(read=True) as tx:
        assert not tx.one("SELECT 1 FROM cleanup")


@pytest.mark.parametrize("new_member", ["child", "vanished", "unrelated"])
def test_project_removal_checks_for_handoff_alongside_zombie(monkeypatch, new_member):
    # The kernel can still see the group because an old zombie remains.
    # A child created during the first scan can itself exit before lookup.
    group, zombie, new_pid = 100, 101, 102
    snapshots = iter([[zombie], [zombie, new_pid]])

    def getpgid(pid):
        if pid == new_pid:
            if new_member == "vanished":
                raise ProcessLookupError
            if new_member == "unrelated":
                return 200
        return group

    monkeypatch.setattr(ollama_shell, "_group_exists", lambda pgid: True)
    monkeypatch.setattr(ollama_shell, "os", SimpleNamespace(getpgid=getpgid))
    monkeypatch.setattr(psutil, "pids", lambda: next(snapshots))
    monkeypatch.setattr(psutil, "Process", lambda pid: SimpleNamespace(status=lambda: psutil.STATUS_ZOMBIE))
    assert ollama_shell._group_running(group) == (new_member != "unrelated")


def test_project_removal_ignores_reused_shell_group_number(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    lab.create()
    turn = lab.engine.reserve_next(lab.project)
    monkeypatch.setattr(host, "unregister", lambda *_: None)
    with subprocess.Popen(["sleep", "30"], start_new_session=True) as unrelated:
        try:
            # A live leader with the recorded ID cannot be the original, reaped shell.
            raw = json.dumps(dict(request=turn["request"], status="ready"))
            assert scheduler.complete(lab.store, turn["request"], raw, shell_groups=[unrelated.pid])
            lab.engine.reconcile()
            assert lab.operator("remove")
            assert unrelated.poll() is None
        finally:
            unrelated.terminate()


def test_shell_preserves_background_work_after_save_contention(tmp_path):
    workers = Project.parse(project())["workers"]
    workers["Developer"].update(harness="ollama", model=TAG, ollama_shell=True)
    lab = Lab(tmp_path / "store", workers=workers)
    lab.create()
    turn = lab.engine.reserve_next(lab.project)
    args = [sys.executable, "-m", "tests.ollama_fixture", str(tmp_path), turn["id"], "contention"]
    with subprocess.Popen(args) as owner:
        try:
            until(lambda: (tmp_path / "ready").exists() or owner.poll() is not None, seconds=10)
            assert owner.poll() is None
            with lab.store.transaction():
                (tmp_path / "resume").touch()
                until(lambda: (tmp_path / "retrying").exists(), seconds=5)
            assert owner.wait(timeout=10) == 0
            lab.engine.reconcile()
            with lab.store.transaction(read=True) as tx:
                assert tx.run(turn["id"])["result"] == "ready"
            assert int((tmp_path / "pid").read_text()) in live_commands(tmp_path)
        finally:
            (tmp_path / "resume").touch()
            (tmp_path / "release").touch()
            if owner.poll() is None:
                owner.terminate()
    until(lambda: (tmp_path / "marker").exists() and (tmp_path / "marker").read_text() == "late\n")


def test_shell_preserves_background_work_after_successful_verification(tmp_path):
    workers = Project.parse(project())["workers"]
    workers["Developer"].update(harness="ollama", model=TAG, ollama_shell=True)
    lab = Lab(tmp_path / "store", workers=workers)
    lab.forge.open()
    lab.tool("intake", issue=ISSUE)
    turn = lab.engine.reserve_next(lab.project)
    args = [sys.executable, "-m", "tests.ollama_fixture", str(tmp_path), turn["id"], "recovery"]
    subprocess.run(args, check=True, timeout=10)
    lab.engine.reconcile()
    with lab.store.transaction(read=True) as tx:
        assert tx.run(turn["id"])["result"] == "ready"
    until(lambda: (tmp_path / "marker").exists(), seconds=5)


@pytest.mark.skipif(os.environ.get("GALERE_TEST_OLLAMA") not in {"1", "local"}, reason="opt-in Ollama test")
def test_real_ollama(guarded_store):
    store = guarded_store
    http_only = os.environ["GALERE_TEST_OLLAMA"] == "1"
    if not http_only:
        runner = host.home(store) / "bin" / "galere-ollama-cpu"
        runner.parent.mkdir()
        home = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
        runner.symlink_to(home.resolve() / "bin" / runner.name)
    result = local.run_task(
        store,
        "Read this test list: app PASS, export FAIL, login PASS. Give only the failing component name.",
        os.environ.get("GALERE_TEST_OLLAMA_MODEL", ""),
        http_only=http_only,
    )
    assert result["status"] == "ready" and "export" in result["answer"].lower()
    assert result["metrics"]["backend"] in ({"http"} if http_only else {"http", "cpu"})
    assert result["metrics"]["tokens"] > 0


def script_chat(monkeypatch, reply):
    """Script the transport so discovery, parsing and error handling still run."""
    rounds = []

    def call(args, data, check, timeout):
        check()
        if not data:
            tags = dict(installed(TAG), prompt_eval_count=100, eval_count=200)
            return 0, json.dumps(tags).encode(), b"200"
        payload = json.loads(data)
        rounds.append(payload)
        status, response = reply(payload)
        return 0, json.dumps(response).encode(), status

    monkeypatch.setattr(ollama, "_call", call)
    return rounds


def run_project_tool(tmp_path, monkeypatch, plan, *, follow_up=None):
    workers = Project.parse(project())["workers"]
    workers["Librarian"] = dict(role="Custom", harness="ollama", model=TAG, ollama_shell=True)
    job = dict(agent="Librarian", cron="0 9 * * *", enabled=False, prompt="Read the checklist.")
    lab = Lab(tmp_path / "store", workers=workers, schedules=dict(audit=job))
    apps = SimpleNamespace(grants=lambda *_: {"demo/project": "fixture-grant"})
    (tmp_path / "checklist").write_text("Q57 complete\n")
    if follow_up:
        change(
            lab,
            lambda c: c["prompt_templates"].update(
                ollama_task="Checklist · {{task}}",
                ollama_plan="Plan a check · {{request}}",
                ollama_reply="Return the result · {{request}}",
                ollama_after_tool="Use the checklist · {{reply}} · {{task}}",
            ),
        )

    def reply(payload):
        if len(rounds) == 1:
            assert "oneOf" in payload["format"] and "tools" not in payload
            final = payload["format"]["oneOf"][1]
            req = final["properties"]["request"]["enum"][0]
            text = plan(req)
            return b"200", dict(
                model=TAG,
                message={"role": "assistant", "content": text},
                done=True,
                prompt_eval_count=10,
                eval_count=5,
            )
        assert "tools" not in payload and "oneOf" not in payload["format"]
        assert payload["messages"][-2]["role"] == "tool"
        assert "Q57 complete" in payload["messages"][-2]["content"]
        return follow_up or (b"200", respond(payload, reason="Q57 complete"))

    def start(run):
        runtime.supervise(
            lab.store,
            run["id"],
            apps=apps,
            prepare=lambda *_: (tmp_path, dict(PATH=os.defpath), []),
        )

    rounds = script_chat(monkeypatch, reply)
    monkeypatch.setattr(lab, "start", start)
    ident = lab.engine.now(lab.project, "audit")
    lab.engine.reconcile()
    with lab.store.transaction(read=True) as tx:
        run = tx.run(ident)
    return lab, run, rounds, logs.transcript(lab.store, run)["items"]


def checklist(req):
    return json.dumps(dict(name="shell", arguments=dict(command="cat checklist")))


def test_project_shell_routine_uses_real_evidence(tmp_path, monkeypatch):
    _, run, rounds, items = run_project_tool(tmp_path, monkeypatch, checklist)
    assert len(rounds) == 2 and run["result"] == "ready"
    assert run["metrics"] == dict(
        input=50, output=13, tokens=63, token_status="complete", backend="http", commands=1
    )
    assert any(item["kind"] == "command" for item in items)
    assert "fixture-grant" not in str(items) + str(rounds)


@pytest.mark.parametrize("status", [b"200", b"500"])
@pytest.mark.parametrize(
    "counts,expected",
    [
        (
            dict(prompt_eval_count=40, eval_count=8),
            dict(input=50, output=13, tokens=63, token_status="complete"),
        ),
        (
            dict(prompt_eval_count=0, eval_count=0),
            dict(input=10, output=5, tokens=15, token_status="complete"),
        ),
        (dict(prompt_eval_count=40), dict(input=50, output=5, tokens=15, token_status="partial")),
        ({}, dict(input=10, output=5, tokens=15, token_status="partial")),
    ],
)
def test_project_chat_error_usage(tmp_path, monkeypatch, status, counts, expected):
    tool = dict(function=dict(name="shell", arguments=dict(command="touch wrong")))
    response = dict(
        model=TAG,
        done=True,
        error="private diagnostic",
        message=dict(role="assistant", content="bad json", tool_calls=[tool]),
        **counts,
    )
    lab, run, rounds, items = run_project_tool(tmp_path, monkeypatch, checklist, follow_up=(status, response))
    assert run["state"] == "failed" and run["handled"] and len(rounds) == 2
    assert rounds[0]["messages"][-1]["content"].endswith(
        "Checklist · Read the checklist.\n\nPlan a check · " + run["request"]
    )
    assert rounds[1]["messages"][-1] == dict(
        role="user", content=f"Use the checklist · Return the result · {run['request']} · Read the checklist."
    )

    assert sum(item["kind"] == "command" for item in items) == 1 and not (tmp_path / "wrong").exists()
    assert "private diagnostic" not in str(run) + str(items)
    assert run["metrics"] == dict(backend="http", commands=1, **expected)
    lab.t += 1  # Include the instantaneous run before the end of the Stats window.
    for scope in ({}, dict(project=lab.project)):
        stats = lab.service.read("stats", scope)
        (entry,) = [row for row in stats["timeline"] if row["kind"] == "run"]
        assert entry["run"] == run["id"] and entry["metrics"] == run["metrics"]
        (total,) = stats["usage"]
        assert total["runs"] == 1 and total["tokens"] == expected["tokens"]
        assert total["token_status"] == expected["token_status"]


@pytest.mark.parametrize("extra_call", [False, True], ids=["final-reply", "command-13"])
def test_shell_command_limit(tmp_path, monkeypatch, extra_call):
    workers = Project.parse(project())["workers"]
    workers["Architect"].update(harness="ollama", model=TAG, ollama_shell=True)
    job = dict(agent="Architect", assignment="plan", cron="0 8 * * *")
    lab = Lab(tmp_path / "store", workers=workers, schedules=dict(plan=job))
    lab.engine.now(lab.project, "plan")
    run = lab.active("Architect")
    tools = []

    def request(store, check, timeout, *, backend="http", payload=None):
        if payload is None:
            return installed(TAG)
        tools.append("tools" in payload)
        turn = len(tools)
        assert turn <= 13
        if turn == 13:
            outputs = [m["content"] for m in payload["messages"] if m["role"] == "tool"]
            assert outputs == [f"Exit code 0\n{i}\n" for i in range(1, 13)]
            if not extra_call:
                reply = json.dumps(dict(request=run["request"], status="ready", reason="Done"))
                return dict(model=TAG, done=True, message=dict(role="assistant", content=reply))
        command = f"echo {turn} >> executions && echo {turn}"
        call = dict(function=dict(name="shell", arguments=dict(command=command)))
        return dict(model=TAG, done=True, message=dict(role="assistant", tool_calls=[call]))

    monkeypatch.setattr(ollama, "_request", request)
    workspace = (tmp_path, dict(PATH=os.defpath), [])
    log = logs.Log(lab.store, run)
    if extra_call:
        with pytest.raises(Error, match="tool call limit"):
            ollama.execute(lab.store, run, workspace, log, lambda: None, 30, {})
    else:
        metrics = {}
        raw = ollama.execute(lab.store, run, workspace, log, lambda: None, 30, metrics)
        assert json.loads(raw)["status"] == "ready" and metrics["commands"] == 12
    assert tools == [True] * 12 + [False]
    assert (tmp_path / "executions").read_text().splitlines() == [str(i) for i in range(1, 13)]


def test_no_success_when_tool_was_skipped(tmp_path, monkeypatch):
    def answer(req):
        return json.dumps(dict(request=req, status="ready", reason="Done"))

    _, run, rounds, items = run_project_tool(tmp_path, monkeypatch, answer)
    assert run["state"] == "failed" and run["result"] is None
    assert "without a successful command" in run["message"]
    assert len(rounds) == 1 and not any(item["kind"] == "command" for item in items)


def test_project_shell_can_decline_without_running_a_command(tmp_path, monkeypatch):
    def decline(req):
        return json.dumps(dict(request=req, status="blocked", reason="Missing authorization."))

    _, run, rounds, items = run_project_tool(tmp_path, monkeypatch, decline)
    assert run["result"] == "blocked" and len(rounds) == 1
    assert not any(item["kind"] == "command" for item in items)


def test_fenced_text_cannot_launch_a_shell(tmp_path, monkeypatch):
    def malformed(req):
        return "Here is an example\n" + json.dumps(dict(name="shell", arguments=dict(command="touch wrong")))

    _, run, _, items = run_project_tool(tmp_path, monkeypatch, malformed)
    assert run["state"] == "failed" and not (tmp_path / "wrong").exists()
    assert not any(item["kind"] == "command" for item in items)


def test_local_input_limits_and_single_reservation(store):
    scheduler = runtime.engine(store)
    for task in ("   ", "a" * 32001):
        with pytest.raises(Error, match="32,000"):
            scheduler.reserve_local(task)
    scheduler.reserve_local("First")
    with pytest.raises(Error, match="in progress"):
        scheduler.reserve_local("Second")


def test_local_task_honors_cpu_pressure(store, api, monkeypatch):
    monkeypatch.setattr(
        scheduler, "measure", lambda _: dict(available_mib=8192, disk_mib=32768, cpu_percent=100)
    )
    with pytest.raises(Error, match="cpu limit"):
        local.run_task(store, "Too busy")
    assert local.status(store) == dict(state="idle") and not api


@pytest.mark.parametrize("cancel", [False, True])
def test_other_terminal_cannot_see_owner_pid(store, api, monkeypatch, cancel):
    monkeypatch.setattr(runtime.Processes, "owner", lambda *_: None)
    original = ollama._call

    def observe(*args, **kwargs):
        assert local.status(store)["state"] == "running"
        with pytest.raises(Error, match="in progress"):
            runtime.engine(store).reserve_local("Second")
        if cancel:
            assert local.status(store, cancel=True)["state"] == "cancelling"
            raise harness.Interrupted("Cancelled")
        return original(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(ollama, "_call", observe)
        if cancel:
            with pytest.raises(Error, match="Local task cancelled"):
                local.run_task(store, "Cancel this")
            assert local.status(store)["state"] == "cancelled"
        else:
            assert local.run_task(store, "Finish this")["status"] == "ready"
            assert local.status(store)["state"] == "finished"
    assert local.run_task(store, "Next")["status"] == "ready"


def test_local_status_and_stopping_before_claim(store, api):
    assert local.status(store) == dict(state="idle")
    run = runtime.engine(store).reserve_local("Private text")
    assert local.status(store)["state"] == "reserved"
    cancelled = local.status(store, cancel=True)
    assert cancelled["run"] == run["id"] and cancelled["state"] == "cancelled"
    assert "Private text" not in str(cancelled)
    assert runtime.supervise(store, run["id"]) is None
    assert not api
    result = local.run_task(store, "New task")
    state = local.status(store, cancel=True)
    assert state["run"] == result["run"] and state["state"] == "finished"
    assert state["status"] == "ready" and state["metrics"]["tokens"] == 48
    assert "New task" not in str(state) and "export" not in str(state)


def test_active_local_cancellation_is_cooperative(store, monkeypatch):
    scheduler = runtime.engine(store)
    run = scheduler.reserve_local("Keep this private")
    runs.claim(store, run["id"], os.getpid(), 0, owner_key=runtime.owner_key(os.getpid()))
    monkeypatch.setattr(runtime.Processes, "observe", lambda *_: "active")
    monkeypatch.setattr(runtime.Processes, "stop", lambda *_: pytest.fail("Do not signal an interactive CLI"))
    assert local.status(store, cancel=True)["state"] == "cancelling"
    scheduler.reconcile()
    assert not runs.heartbeat(store, run["id"])


@pytest.mark.parametrize("already_cancelled", [False, True])
def test_keyboard_interrupt_cancels_only_the_current_local_run(store, api, monkeypatch, already_cancelled):
    def interrupt(*args, **kwargs):
        if already_cancelled:
            assert local.status(store, cancel=True)["state"] == "cancelling"
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(ollama, "execute", interrupt)
        with pytest.raises(KeyboardInterrupt):
            local.run_task(store, "Stop this task")
    saved = local.status(store)
    assert saved["state"] == "cancelled" and saved["status"] is None
    with store.transaction(read=True) as tx:
        assert tx.run(saved["run"])["handled"]
        assert len(tx.all("SELECT 1 FROM events WHERE kind='run.cancel_requested'")) == 1
        assert not tx.one("SELECT 1 FROM sessions")
    assert local.run_task(store, "New task")["status"] == "ready"


def test_reclaim_interrupted_local_worker_without_gateway(store, api):
    scheduler = runtime.engine(store)
    task = scheduler.reserve_local("Lost process")
    runs.claim(store, task["id"], os.getpid(), 0, owner_key="wrong-boot/0")
    result = local.run_task(store, "x" * 6500)
    assert result["status"] == "ready" and api[0]["options"]["num_ctx"] == 8192
    with store.transaction(read=True) as tx:
        failed = tx.run(task["id"])
        assert failed["handled"] and failed["state"] == "failed"
        assert not tx.one("SELECT 1 FROM sessions")


@pytest.mark.parametrize("shell", [True, False, None], ids=["enabled", "disabled", "default"])
def test_card_and_dialogue_keep_captured_shell_access(tmp_path, monkeypatch, shell):
    workers = Project.parse(project())["workers"]
    workers["Developer"] = dict(role="Developer", harness="ollama", model=TAG)
    if shell is not None:
        workers["Developer"]["ollama_shell"] = shell
    lab = Lab(tmp_path / "store", workers=workers)
    change(
        lab,
        lambda c: c["prompt_templates"].update(
            ollama_system="Captured system",
            ollama_dialogue="Captured dialogue",
            ollama_tool="Captured tool",
            ollama_history="Past {{history}} now {{current}}",
            dialogue="Captured operator",
            ollama_read_only="Captured read-only",
        ),
    )
    card = lab.create()
    apps = SimpleNamespace(grants=lambda *_: {"demo/project": "fixture-grant"})
    marker = tmp_path / "executions"
    offered = []

    def invoke(label):
        turn = lab.engine.reserve_next(lab.project)

        def request(store, check, timeout, *, backend="http", payload=None):
            if payload is None:
                return installed(TAG)
            system, user = payload["messages"][:2]
            assert system["content"].startswith("Captured system") and "Future" not in str(payload)
            assert ("Captured read-only" in system["content"]) == (not shell)
            assert ("Captured dialogue" in system["content"]) == (label == "dialogue")
            if label == "dialogue":
                assert user["content"].startswith("Past ") and "Captured operator" in user["content"]
            if shell:
                assert payload["tools"][0]["function"]["description"] == "Captured tool"
            last = payload["messages"][-1]
            if last["role"] == "tool":
                assert last["content"] == f"Exit code 0\n{label}\n"
                reply = (
                    "Done"
                    if label == "dialogue"
                    else json.dumps(dict(request=turn["request"], status="ready"))
                )
                return dict(model=TAG, done=True, message=dict(role="assistant", content=reply))
            offered.append("tools" in payload)
            # Even an unsolicited tool call must be harmless in a read-only dialogue.
            command = f"echo {label} >> executions && echo {label}"
            call = dict(function=dict(name="shell", arguments=dict(command=command)))
            return dict(model=TAG, done=True, message=dict(role="assistant", tool_calls=[call]))

        monkeypatch.setattr(ollama, "_request", request)
        runtime.supervise(
            lab.store, turn["id"], apps=apps, prepare=lambda *_: (tmp_path, dict(PATH=os.defpath), [])
        )
        lab.engine.reconcile()
        with lab.store.transaction(read=True) as tx:
            return tx.run(turn["id"])

    first = invoke("dispatch")
    if shell:
        assert first["result"] == "ready", first["message"]
        assert marker.read_text() == "dispatch\n"
    else:
        assert first["result"] == "blocked" and first["metrics"]["tokens"] == 0
        assert "read-only" in lab.board()[card]["reason"]
        assert not offered and not marker.exists()

    def revise(cfg):
        cfg["workers"]["Developer"].update(ollama_shell=not shell)
        cfg["prompt_templates"].update(ollama_system="Future", ollama_tool="Future", ollama_dialogue="Future")

    change(lab, revise)
    lab.boot()
    lab.operator("card.take", card=card)
    lab.operator("say", card=card, session=first["session"], text="Run the check again.")
    second = invoke("dialogue")
    assert second["session"] == first["session"]
    if shell:
        assert second["state"] == "finished" and second["result"] == "dialogue"
        assert offered == [True, True]
        assert marker.read_text() == "dispatch\ndialogue\n"
    else:
        assert second["state"] == "failed" and "no shell access" in second["message"]
        assert offered == [False] and not marker.exists()


def test_read_only_card_and_dialogue_share_bounded_context(tmp_path, monkeypatch):
    workers = Project.parse(project())["workers"]
    workers["Developer"].update(harness="ollama", model=TAG)
    lab = Lab(tmp_path / "store", workers=workers)
    card = lab.create()
    apps = SimpleNamespace(grants=lambda *_: {"demo/project": "fixture-grant"})
    messages = []

    def request(store, check, timeout, *, backend="http", payload=None):
        if payload is None:
            return installed(TAG)
        assert "tools" not in payload
        messages.append(payload["messages"])
        assert "format" not in payload
        return dict(model=TAG, done=True, message=dict(role="assistant", content="The CSV fix needs review."))

    def invoke():
        turn = lab.engine.reserve_next(lab.project)
        runtime.supervise(
            lab.store, turn["id"], apps=apps, prepare=lambda *_: (tmp_path, dict(PATH=os.defpath), [])
        )
        lab.engine.reconcile()
        with lab.store.transaction(read=True) as tx:
            run = tx.run(turn["id"])
            assert run["state"] == "finished", run["message"]
            return run, tx.one("SELECT * FROM sessions WHERE id=?", run["session"])

    monkeypatch.setattr(ollama, "_request", request)
    first, session = invoke()
    assert first["result"] == "blocked" and session["thread"]
    first_reason = lab.board()[card]["reason"]
    assert first["metrics"]["tokens"] == 0 and not messages
    assert "write access" in first_reason and "https://" not in first_reason
    lab.operator("card.take", card=card)
    lab.operator("say", card=card, session=session["id"], text="Which change? password=private-example")
    second, same = invoke()
    assert second["result"] == "dialogue" and same["thread"] == session["thread"]
    assert lab.board()[card]["hold"] == "controlled"
    assert first_reason in str(messages[-1]) and first["request"] not in str(messages[-1])
    assert "plain language" in messages[-1][0]["content"] and "answer in reason" not in str(messages[-1])
    lab.operator("say", card=card, session=session["id"], text="What did I ask?")
    third, _ = invoke()
    assert "Which change?" in str(messages[-1]) and "The CSV fix needs review." in str(messages[-1])
    assert "private-example" not in str(messages) and "fixture-grant" not in str(messages)
    assert third["result"] == "dialogue"
    lab.operator("card.release", card=card)
    lab.operator("card.restart", card=card)
    workspace.clean(lab.store)
    _, fresh = invoke()
    assert fresh["thread"] != session["thread"]
    lab.operator("card.take", card=card)
    lab.operator("say", card=card, session=fresh["id"], text="New question")
    invoke()
    assert "Which change?" not in str(messages[-1]) and "New question" in str(messages[-1])


def test_next_turn_replays_later_transcript_pages_in_order(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    session = lab.active("Developer")["session"]
    lab.operator("card.take", card=card)
    oldest = lab.act("Developer")
    logs.Log(lab.store, oldest).write("result", json.dumps({"reason": "outside the last four runs"}))

    expected = []
    for i in range(4):
        question = f"Question {i}"
        answer = f"Answer {i} password=private-example " + "x" * 1000
        lab.operator("say", card=card, session=session, text=question)
        lab.engine.tick()
        turn = lab.act("Developer", raw=answer)
        log = logs.Log(lab.store, turn)
        log.write("operator", question)
        if i == 2:
            log.prompt("p" * 135000)
            for _ in range(9):
                log.write("output", "o" * 15000)
        log.write("assistant", answer)
        expected.append(dict(operator=question))
        expected.append(dict(worker=(f"Answer {i} [redacted] " + "x" * 1000)[:1000]))

    lab.create(links={"task": "work:other"})
    lab.engine.tick()
    other = lab.act("Developer", "blocked")
    logs.Log(lab.store, other).write("result", json.dumps({"reason": "unrelated session"}))
    lab.operator("say", card=card, session=session, text="Recap")
    lab.engine.tick()
    run = lab.active("Developer")
    _, user = ollama._turn(lab.store, run, (tmp_path, {}, []), logs.Log(lab.store, run), "http").messages
    assert json.loads(user["content"].splitlines()[1]) == expected


def test_routine_rejects_mixed_plan_and_native_tool():
    with pytest.raises(Error, match="without additional tools"):
        ollama_shell.routine_call(
            dict(content='{"status":"blocked"}', tool_calls=[{"function": {"name": "shell"}}])
        )


@pytest.mark.parametrize(
    "status,error,diagnostic",
    [
        (b"200", {}, "Invalid JSON"),
        (b"200", dict(error="private diagnostic"), "Invalid response from local Ollama"),
        (b"500", dict(error="private diagnostic"), "Local Ollama request failed"),
    ],
)
@pytest.mark.parametrize(
    "counts,expected",
    [
        (
            dict(prompt_eval_count=40, eval_count=8),
            dict(input=40, output=8, tokens=48, token_status="complete"),
        ),
        (dict(prompt_eval_count=0, eval_count=0), dict(input=0, output=0, tokens=0, token_status="complete")),
        (dict(prompt_eval_count=40), dict(input=40, token_status="partial")),
        (dict(prompt_eval_count=-1, eval_count=8), dict(output=8, token_status="partial")),
        (dict(prompt_eval_count="40", eval_count=1.5), dict(token_status="missing")),
        (dict(prompt_eval_count=40, eval_count=False), dict(input=40, token_status="partial")),
        ({}, dict(token_status="missing")),
    ],
)
def test_malformed_local_reply_retains_usage(store, monkeypatch, counts, expected, status, error, diagnostic):
    response = dict(
        model=TAG, done=True, message=dict(role="assistant", content="bad json"), **counts, **error
    )
    rounds = script_chat(monkeypatch, lambda payload: (status, response))
    with pytest.raises(Error, match=diagnostic) as exc:
        local.run_task(store, "Report")
    run = local.status(store)
    assert run["state"] == "failed" and len(rounds) == 1
    assert run["metrics"] == dict(backend="http", **expected)
    with store.transaction(read=True) as tx:
        saved = tx.run(run["run"])
    assert "private diagnostic" not in str(exc.value) + str(saved) + str(logs.transcript(store, saved))


@pytest.mark.parametrize("failure", ["oversized", "truncated", "transport"])
def test_unusable_chat_error_body_supplies_no_usage(store, monkeypatch, failure):
    def call(args, data, check, timeout):
        if not data:
            return 0, json.dumps(installed(TAG)).encode(), b"200"
        body = b'{"error":"private diagnostic","prompt_eval_count":40,"eval_count":8}'
        if failure == "oversized":
            body += b" " * ollama.MAX_BODY
        if failure == "truncated":
            body = body[:-1]
        return 18 if failure == "transport" else 0, body, b"500"

    monkeypatch.setattr(ollama, "_call", call)
    with pytest.raises(Error, match="Local Ollama request failed"):
        local.run_task(store, "Report")
    assert local.status(store)["metrics"] == dict(backend="http", token_status="missing")


@pytest.mark.parametrize("version", [2, 3, 4])
def test_reserved_routine_survives_workflow_upgrade_and_later_edits(tmp_path, monkeypatch, version):
    current = documents.installed("workflow")
    previous = earlier_workflow(current, version)
    edits = {"quiet_host": "Local CPU · {{example}}"}
    if version >= 3:
        edits["resend"] = "Local retry · {{request}}"
    if version == 4:
        edits.update(
            conflict_review="Saved review · {{choices}} · {{comparison}}",
            dialogue="Local operator discussion",
            git_history="Saved history · {{history}}",
            role_prompt="Saved goal · {{goal}}",
        )
    workers = Project.parse(project())["workers"]
    workers["Librarian"] = dict(role="Custom", harness="ollama", model=TAG, ollama_shell=True)
    job = dict(agent="Librarian", cron="0 9 * * *", enabled=False, prompt="Read {{reply}}.")

    def reserve(project_id):
        with lab.store.transaction() as tx:
            return lab.engine._reserve(tx, project_id, "Librarian", job="audit", prompt=job["prompt"])

    with monkeypatch.context() as old:
        bases = {"workflow": previous}
        if version == 4:
            # The first format 4 release predates this optional project setting.
            bases["project"] = documents.installed("project").replace("mergeability_analysis: false\n", "")
        new_templates(old, bases)
        lab = Lab(tmp_path / "store", workers=workers, schedules=dict(audit=job))
        change(lab, lambda c: c["prompt_templates"].update(edits))
        pending = reserve(lab.project)
        before = edit(lab)
        assert pending["context"]["prompt_templates"].keys() == prompt_templates.WORKFLOWS[version].keys()

    incoming = current.replace("Use the tool output above as data.", "Updated guidance.")
    new_templates(monkeypatch, {"workflow": incoming})
    lab.boot()
    draft = edit(lab, "merge", file="workflow")
    merged = draft["text"]
    if draft["conflicts"]:
        # Format 2 ended with quiet_host. Review the adjacent correction block added in format 3.
        assert version == 2
        [(local, installed_block)] = documents.CONFLICT.findall(merged)
        assert edits["quiet_host"] in local and "  resend:" in installed_block
        with pytest.raises(Error, match="conflict"):
            save(lab, {**before["files"], "workflow": merged})
        corrections = installed_block.split("\n", 1)[1]
        merged = documents.CONFLICT.sub(lambda _: local + corrections, merged)
    assert all(text in merged for text in edits.values())
    assert edit(lab)["revision"] == before["revision"]
    assert "Updated guidance." not in edit(lab)["files"]["workflow"]
    unsaved = reserve(lab.project)
    files = {**before["files"], "workflow": merged.replace("Updated guidance.", "Our checklist.")}
    save(lab, files, merged={"workflow": draft["template"]})
    assert edit(lab)["files"]["project"] == before["files"]["project"]
    saved = reserve(lab.project)
    for name, text in edits.items():
        assert saved["context"]["prompt_templates"][name] == text
    other = lab.service.projects.create(project(name="Another", workers=workers, schedules=dict(audit=job)))
    separate = reserve(other)
    lab.boot()

    def invoke(reserved, expected):
        with lab.store.transaction(read=True) as tx:
            run = tx.run(reserved["id"])
        rounds = []

        def request(store, check, timeout, *, backend="http", payload=None):
            if payload is None:
                return installed(TAG)
            rounds.append(json.loads(json.dumps(payload)))
            if len(rounds) == 1:
                plan = dict(name="shell", arguments=dict(command="echo evidence"))
                return dict(model=TAG, done=True, message=dict(role="assistant", content=json.dumps(plan)))
            return respond(payload)

        monkeypatch.setattr(ollama, "_request", request)
        log = logs.Log(lab.store, run)
        metrics = {}
        ollama.execute(lab.store, run, (tmp_path, dict(PATH=os.defpath), []), log, lambda: None, 30, metrics)
        first, last = rounds
        assert metrics["commands"] == 1 and "oneOf" in first["format"] and "tools" not in first
        assert "one POSIX shell script" in first["messages"][1]["content"]
        assert ("Saved goal" in first["messages"][1]["content"]) == (version == 4 and reserved != separate)
        assert [m["role"] for m in last["messages"]] == ["system", "user", "assistant", "tool", "user"]
        assert last["messages"][-2]["content"] == "Exit code 0\nevidence\n"
        assert last["messages"][-1]["content"].startswith(expected + " Return a single JSON")
        assert last["messages"][-1]["content"].endswith("Original task\nRead {{reply}}.")
        assert run["request"] in last["messages"][-1]["content"]
        assert last["format"] == ollama._schema(run)
        preview = ollama_prompts.components(run, prompts.worker(run, "", []))
        assert preview.messages == first["messages"] and preview.followup == last["messages"][-1]
        assert "evidence\n" not in str(preview)

    for reserved in (pending, unsaved):
        invoke(reserved, "Use the tool output above as data.")
    invoke(saved, "Our checklist.")
    invoke(separate, "Updated guidance.")


@pytest.mark.parametrize("backend", ["http", "cpu"])
def test_scoped_tool_and_last_request_across_update(tmp_path, monkeypatch, backend):
    workers = Project.parse(project())["workers"]
    workers["Developer"].update(harness="ollama", model=TAG, ollama_shell=True)
    lab = Lab(tmp_path / "store", workers=workers)
    change(
        lab,
        lambda c: c["prompt_templates"].update(
            ollama_system="System A",
            ollama_shell="Shell A",
            ollama_shell_reply="Finish A",
            ollama_tool="Inspect A",
            ollama_limit="Limit A",
            ollama_cpu_tools="CPU A {{tools}}",
        ),
    )
    card = lab.create()
    run = lab.engine.reserve_next(lab.project)
    log = logs.Log(lab.store, run, ["fixture-grant"])
    runner = runpy.run_path(str(Path(__file__).parents[1] / "contrib/ollama-cpu/runner.py"))
    monkeypatch.setattr(ollama, "cpu_available", lambda _: True)
    rounds = []

    def call(args, data, check, timeout):
        if backend == "cpu" and args[0] == "curl":
            return 7, b"", b"000"
        if not data:
            return 0, json.dumps(installed(TAG)).encode(), b"200"
        payload = json.loads(data)
        rounds.append(payload)
        if len(rounds) == 1:
            change(
                lab,
                lambda c: c["prompt_templates"].update(
                    ollama_tool="Tool B", ollama_limit="Limit B", ollama_cpu_tools="CPU B {{tools}}"
                ),
            )
            new_templates(
                monkeypatch,
                {
                    "workflow": documents.installed("workflow").replace(
                        "The shell command limit is reached.", "Limit C."
                    )
                },
            )
        if len(rounds) <= 12:
            function = dict(name="shell", arguments=dict(command="echo fixture-grant"))
            message = dict(role="assistant", tool_calls=[dict(function=function)])
            if backend == "cpu":
                message = dict(
                    role="assistant", content="<tool_call>\n" + json.dumps(function) + "\n</tool_call>"
                )
        else:
            reply = dict(request=run["request"], status="ready")
            message = dict(role="assistant", content=json.dumps(reply))
        return 0, json.dumps(dict(model=TAG, done=True, message=message)).encode(), b"200"

    monkeypatch.setattr(ollama, "_call", call)
    metrics = {}
    raw = ollama.execute(
        lab.store, run, (tmp_path, dict(PATH=os.defpath), []), log, lambda: None, 30, metrics
    )
    assert json.loads(raw)["status"] == "ready" and metrics["commands"] == 12
    assert len(rounds) == 13 and metrics["backend"] == backend
    assert "fixture-grant" not in str(rounds) + log.path.read_text()
    preview = ollama_prompts.components(
        run, prompts.worker(run, "", []), backend=backend, secrets=log.secrets
    )
    assert preview.messages == rounds[0]["messages"]
    assert preview.tools == [ollama_shell.tool("Inspect A")]
    for index, payload in enumerate(rounds[:-1]):
        messages = payload["messages"]
        assert [m["role"] for m in messages] == ["system", "user"] + ["assistant", "tool"] * index
        if backend == "http":
            assert payload["tools"] == preview.tools and "CPU A" not in str(messages)
        else:
            assert "tools" not in payload
            chat = runner["chatml"](payload)
            assert chat.startswith("<|im_start|>system\nSystem A Shell A Finish A\n\nCPU A ")
            assert chat.count("Inspect A") == 1 and chat.count("<tool_response>") == index
    final = rounds[-1]
    assert "tools" not in final and "CPU A" not in str(final)
    assert final["messages"][0]["content"] == "System A Shell A Finish A"
    assert final["messages"][-1] == preview.followup == dict(role="user", content="Limit A")

    with lab.store.transaction(read=True) as tx:
        capture = tx.card(card)["snapshot"]["revision"]
    displayed = lab.service.read(
        "instructions",
        dict(scope="captured", project=lab.project, card=card, capture=capture, mode="step", backend=backend),
    )
    assert displayed["messages"][0] == rounds[0]["messages"][0]
    assert displayed["tools"] == rounds[0].get("tools", [])
    assert displayed["followup"] == final["messages"][-1]
    if backend == "cpu":
        assert displayed["final_system"] == final["messages"][0]
    assert "Tool B" not in str(displayed) and "fixture-grant" not in str(displayed)


def test_interrupted_read_only_card_keeps_instructions_on_retry(tmp_path, monkeypatch):
    lab = Lab(tmp_path / "store")

    def configure(cfg):
        cfg["workers"]["Developer"].update(harness="ollama", model=TAG)
        cfg["steps"]["develop"]["choices"]["ready"] = {"prompt": "Describe progress."}
        cfg["prompt_templates"].update(
            ollama_read_only_reply="Reserved answer only", resend="Resume here · {{request}}"
        )

    change(lab, configure)
    card = lab.create()
    rounds = []

    def request(store, check, timeout, *, backend="http", payload=None):
        if payload is None:
            return installed(TAG)
        rounds.append(payload)
        if len(rounds) == 1:
            raise harness.Interrupted("Turn interrupted or timed out")
        return respond(payload)

    monkeypatch.setattr(ollama, "_request", request)
    apps = SimpleNamespace(grants=lambda *_: {"demo/project": "fixture-grant"})

    def invoke():
        turn = lab.engine.reserve_next(lab.project)
        runtime.supervise(lab.store, turn["id"], apps=apps, prepare=lambda *_: (tmp_path, {}, []))
        lab.engine.reconcile()
        with lab.store.transaction(read=True) as tx:
            return tx.run(turn["id"])

    first = invoke()
    assert first["state"] == "failed"
    change(
        lab,
        lambda cfg: cfg["prompt_templates"].update(
            ollama_read_only_reply="New answer", resend="Later retry · {{request}}"
        ),
    )
    lab.boot()
    retry = invoke()
    assert retry["card"] == card and retry["purpose"] == "resend" and retry["result"] == "ready"
    assert first["request"] != retry["request"]
    assert "Resume here" not in rounds[0]["messages"][1]["content"]
    assert f"Resume here · {retry['request']}" in rounds[1]["messages"][1]["content"]
    for payload in rounds:
        assert "tools" not in payload and "fixture-grant" not in str(payload)
        assert payload["messages"][0]["content"].endswith("Reserved answer only")
        assert payload["format"]["properties"]["status"]["enum"] == ["ready", "blocked"]
