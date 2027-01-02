import json
import os
import shlex
import shutil
import subprocess
import sys
from collections import deque
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from galere import codex, github, harness, runs, runtime, scheduler, staff_models, workspace
from galere.config import Project
from galere.logs import Log, transcript
from galere.scheduler import complete

from .fake import Lab, project
from .local_model import codex_home, endpoint
from .test_cards import change


@pytest.mark.parametrize("prior", [None, "saved", "expired"])
def test_thread_access_is_explicit_including_expired_resume(tmp_path, prior):
    client = Mock()
    bound = {"thread": {"id": "test", "status": {"type": "idle"}}}
    client.rpc.side_effect = [None, bound] if prior == "expired" else [bound]
    assert codex.Client.thread(client, tmp_path, "", prior) == bound
    methods = ["thread/resume" if prior else "thread/start"]
    if prior == "expired":
        methods.append("thread/start")
    client.initialize.assert_called_once_with()
    threads = [call.args for call in client.rpc.call_args_list]
    assert [name for name, _ in threads] == methods
    for _, params in threads:
        assert params["sandbox"] == "danger-full-access" and params["approvalPolicy"] == "never"


def repo(root):
    root.mkdir()
    for args in (["init", "-b", "main"], ["commit", "--allow-empty", "-m", "Start fixture"]):
        subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=t@example.org", *args],
            cwd=root,
            capture_output=True,
            check=True,
            env={"PATH": os.environ["PATH"], "HOME": str(root), "GIT_CONFIG_NOSYSTEM": "1"},
        )
    return str(root)


def decline_review(lab, card):
    lab.engine.dispatch()
    review = lab.active("Reviewer")
    assert review["card"] == card
    lab.reply(review["request"], "decline", reason="Please revise.")
    lab.engine.reconcile()


@pytest.mark.skipif(not shutil.which("codex"), reason="requires Codex CLI")
@pytest.mark.parametrize(
    "reports,parallel",
    [
        ([(1, 1), (1, 1)], False),
        ([(3, 1), None], False),
        ([None, (3, 1)], False),
        ([(3, 1), (3, 1)], True),
        ([(3, 1)] * 3, False),
    ]
    + [([None if i == missing else (3, 1) for i in range(3)], False) for missing in range(3)],
)
def test_real_codex_thread(tmp_path, monkeypatch, reports, parallel):
    """A read-only personal profile stays intact across a probe and two real turns."""
    lab = Lab(tmp_path / "store")
    original = repo(tmp_path / "repo")
    monkeypatch.setenv("HOME", str(tmp_path))
    home = tmp_path / "test-codex"
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    card = lab.create()
    threads = []
    replies = []
    marker = tmp_path / "outside-checkout"

    def respond(request):
        if len(calls) < len(reports) or len(calls) == len(reports) + 1:
            # Only touch our temporary home and loopback server. A worker
            # restricted to the checkout or denied networking cannot do both.
            code = (
                "import os,socket,pathlib,tempfile; "
                "assert pathlib.Path(tempfile.gettempdir()) == pathlib.Path.cwd() / '.tmp'; "
                f"socket.create_connection(('127.0.0.1',{port}),timeout=3).close(); "
                f"pathlib.Path({str(marker)!r}).write_text(str(os.getuid()))"
            )
            command = dict(
                type="function_call",
                id=f"fc_{len(calls)}",
                name="exec_command",
                status="completed",
                call_id=f"ct_{len(calls)}",
                arguments=json.dumps(dict(cmd=shlex.join([sys.executable, "-c", code]), login=False)),
            )
            if parallel and len(calls) == 1:
                return [command, dict(command, id="fc_other", call_id="ct_other")]
            return command
        return json.dumps(dict(status="ready", request=replies.pop(0)))

    with endpoint(respond, reports=[*reports, (1, 1), (1, 1)]) as (port, calls):
        codex_home(home, port)
        config = home / "config.toml"
        personal = 'approval_policy = "on-request"\nsandbox_mode = "read-only"\n' + config.read_text()
        config.write_text(personal)
        access = codex.check_access(lab.store)
        assert access.pop("models")
        assert access == dict(model="local-transport-only", access="dangerFullAccess", approval="never")
        assert not calls and config.read_text() == personal
        for i in range(2):
            r = lab.engine.reserve_next(lab.project)
            run = runs.claim(lab.store, r["id"], os.getpid(), 0)
            replies.append(run["request"])
            grants = {"demo/project": "fixture-grant"}
            with github.cli_environment(grants, run["config"]["identity"]) as access:
                checkout = workspace.prepare(lab.store, run, access, remote=lambda name: original)
                log = Log(lab.store, run, grants.values())
                try:
                    metrics = {}
                    raw = codex.execute(lab.store, run, checkout, log, lambda: None, 25, metrics)
                except Exception:
                    print(transcript(lab.store, run))
                    raise
            assert json.loads(raw)["request"] == run["request"]
            assert marker.read_text() == str(os.getuid())
            marker.unlink()
            assert config.read_text() == personal
            assert run["config"]["model"] == "local-transport-only"
            assert metrics["tokens"] == (4 if i else sum(sum(r) for r in reports if r))
            assert metrics["token_status"] == ("partial" if i == 0 and None in reports else "complete")
            assert "fixture-grant" not in repr(calls)
            with lab.store.transaction(read=True) as tx:
                threads.append(tx.one("SELECT thread FROM sessions WHERE id=?", run["session"])["thread"])
            complete(lab.store, run["request"], raw, metrics=metrics)
            lab.engine.reconcile()
            if i == 0:
                decline_review(lab, card)
        assert threads[0] and threads[0] == threads[1] and len(calls) == len(reports) + 2


@pytest.mark.skipif(not shutil.which("codex"), reason="requires Codex CLI")
@pytest.mark.parametrize("second_report, expected", [(None, (None, "missing")), ((0, 0), (0, "complete"))])
def test_operator_conversation_uses_same_thread_and_park_rebuilds(
    tmp_path, monkeypatch, second_report, expected
):
    lab = Lab(tmp_path / "store")
    original = repo(tmp_path / "repo")
    monkeypatch.setenv("HOME", str(tmp_path))
    home = tmp_path / "test-codex"
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    card = lab.create()
    turns = []
    readings = []

    def respond(body):
        if turns[-1]["purpose"] == "dialogue":
            return "The tests exercise the public API."
        return json.dumps(dict(status="ready", request=turns[-1]["request"]))

    def invoke():
        r = lab.engine.reserve_next(lab.project)
        run = runs.claim(lab.store, r["id"], os.getpid(), 0)
        turns.append(run)
        with github.cli_environment({"demo/project": "fixture"}, run["config"]["identity"]) as access:
            checkout = workspace.prepare(lab.store, run, access, remote=lambda _: original)
            log = Log(lab.store, run)
            metrics = {}
            raw = codex.execute(lab.store, run, checkout, log, lambda: None, 25, metrics)
        complete(lab.store, run["request"], raw, metrics=metrics)
        lab.engine.reconcile()
        with lab.store.transaction(read=True) as tx:
            saved = tx.run(run["id"])["metrics"]
            readings.append((saved.get("tokens"), saved["token_status"]))
            return tx.one("SELECT * FROM sessions WHERE id=?", run["session"])

    with endpoint(respond, reports=[(40, 8), second_report, (8, 3), (1, 1)]) as (port, calls):
        codex_home(home, port)
        assert codex.check_access(lab.store)["model"] == "local-transport-only" and not calls
        first = invoke()
        folder = workspace.directory(lab.store, turns[0])
        (folder / "retained").touch()
        lab.operator("card.take", card=card)
        lab.operator("say", card=card, session=first["id"], text="What do the tests exercise?")
        second = invoke()
        assert second["thread"] == first["thread"] and (folder / "retained").is_file()
        assert "What do the tests exercise?" in str(calls[-1])
        assert lab.board()[card]["hold"] == "controlled" and lab.board()[card]["node"] == "review"
        with lab.store.transaction(read=True) as tx:
            dialogue = tx.run(turns[-1]["id"])
            assert not dialogue["context"]
        assert transcript(lab.store, dialogue)["items"][-1]["text"] == "The tests exercise the public API."
        lab.operator("card.release", card=card)
        decline_review(lab, card)
        lab.operator("card.park", card=card)
        workspace.clean(lab.store)
        assert not folder.exists()
        lab.operator("card.unpark", card=card)
        third = invoke()
        assert third["thread"] == first["thread"] and not (folder / "retained").exists()
        lab.operator("card.restart", card=card)
        workspace.clean(lab.store)
        last = invoke()
        assert last["thread"] != first["thread"] and last["id"] != first["id"]
        assert len(calls) == 4
        assert readings == [(48, "complete"), expected, (11, "complete"), (2, "complete")]


def test_unavailable_model_has_a_safe_actionable_failure():
    failure = dict(message="Sensitive server output", codexErrorInfo="modelNotFound")
    turn = dict(id="turn", status="failed", error=failure)
    event = dict(method="turn/completed", params=dict(turn=turn))
    client = Mock(pending=deque([event]))
    with pytest.raises(codex.Error, match="In Team") as exc:
        codex.Client.answer(client, "thread", "turn", 0, {})
    assert "Sensitive" not in str(exc.value)
    client.log.write.assert_called_once_with("error", failure)


@pytest.mark.parametrize(
    "code", ["cyberPolicy", "bioPolicy", "misalignmentPolicyViolation", "inferenceHookDenied"]
)
def test_codex_rejection_is_terminal_and_does_not_expose_provider_text(code):
    failure = dict(message="Sensitive server output", codexErrorInfo=code)
    turn = dict(id="turn", status="failed", error=failure)
    client = Mock(pending=deque([dict(method="turn/completed", params=dict(turn=turn))]))
    with pytest.raises(codex.Rejected) as exc:
        codex.Client.answer(client, "thread", "turn", 0, {})
    assert exc.value.code == code
    assert "Sensitive" not in str(exc.value)
    client.log.write.assert_not_called()


def test_codex_rejection_only_for_current_turn_and_terminal_events():
    def event(turn, retry):
        error = dict(message="Your request was rejected as a result of our safety system.")
        return dict(method="error", params=dict(turnId=turn, error=error, willRetry=retry))

    text = "Your request was rejected as a result of our safety system."
    message = dict(method="item/completed", params=dict(item=dict(type="agentMessage", text=text)))
    done = dict(method="turn/completed", params=dict(turn=dict(id="turn", status="completed")))
    client = Mock(pending=deque([event("old", False), event("turn", True), message, done]))
    assert codex.Client.answer(client, "thread", "turn", 0, {}) == text
    client.pending.extend([event("turn", False), done])
    with pytest.raises(codex.Rejected):
        codex.Client.answer(client, "thread", "turn", 0, {})


def test_codex_rejection_before_turn_or_on_moderated_output():
    client = Mock(seq=0)
    error = dict(message="Sensitive server output", data=dict(codexErrorInfo="inferenceHookDenied"))
    client.receive.return_value = dict(id=1, error=error)
    with pytest.raises(codex.Rejected, match="inferenceHookDenied"):
        codex.Client.rpc(client, "turn/start", {})
    item = dict(type="agentMessage", text="Sensitive answer", moderation=dict(display=dict(mode="block")))
    client.pending = deque([dict(method="item/completed", params=dict(item=item))])
    with pytest.raises(codex.Rejected, match="moderation"):
        codex.Client.answer(client, "thread", "turn", 0, {})
    client.log.write.assert_not_called()


@pytest.mark.parametrize(
    "code", ["badRequest", "serverOverloaded", {"httpConnectionFailed": {"httpStatusCode": 503}}]
)
def test_codex_other_failures_keep_the_normal_retry_path(code):
    failure = dict(message="Connection failed", codexErrorInfo=code)
    turn = dict(id="turn", status="failed", error=failure)
    client = Mock(pending=deque([dict(method="turn/completed", params=dict(turn=turn))]))
    with pytest.raises(codex.Error, match="did not complete"):
        codex.Client.answer(client, "thread", "turn", 0, {})


def test_visible_codex_models_use_invocation_names_and_supported_levels_across_pages():
    client = Mock()
    first = dict(
        id="picker-id",
        model="worker-model",
        supportedReasoningEfforts=[{"reasoningEffort": "high"}, {"reasoningEffort": "future"}],
    )
    second = dict(model="automatic", supportedReasoningEfforts=[])
    client.rpc.side_effect = [
        dict(data=[first, dict(first, model="private", hidden=True)], nextCursor="next"),
        dict(data=[second], nextCursor=None),
    ]
    models = codex._models(client, {"model": "worker-model"})
    assert client.rpc.call_args_list == [call("model/list", {}), call("model/list", {"cursor": "next"})]
    assert models == {"worker-model": ["high"], "automatic": []}
    config = dict(harness="codex", model="automatic", effort="high")
    assert harness.selection(config, dict(models=models)) == ("automatic", None)
    args = codex.resume_arguments(".", dict(config, effort_control=False), "saved")
    assert not any(arg.startswith("model_reasoning_effort=") for arg in args)


@pytest.mark.parametrize(
    "data",
    [
        [],
        {},
        [{"model": "private", "supportedReasoningEfforts": ["high"]}],
        [{"model": "private", "supportedReasoningEfforts": [{"reasoningEffort": 1}]}],
        [{"model": "private", "supportedReasoningEfforts": []}],
    ],
)
def test_bad_codex_catalog_or_unknown_default_fails_safely(data):
    client = Mock()
    client.rpc.return_value = dict(data=data)
    with pytest.raises(codex.Error) as error:
        codex._models(client, {"model": "missing", "modelProvider": "openai"})
    assert "private" not in str(error.value)


def test_codex_repeated_cursor_stops_the_probe():
    client = Mock()
    client.rpc.return_value = dict(data=[], nextCursor="again")
    with pytest.raises(codex.Error, match="Update Codex CLI"):
        codex._models(client, {"model": "missing"})
    assert client.rpc.call_count == 2


@pytest.mark.skipif(not shutil.which("codex"), reason="requires Codex CLI")
def test_codex_rechecks_explicit_worker_model_before_sending_a_prompt(tmp_path, monkeypatch):
    lab = Lab(tmp_path / "store")
    original = repo(tmp_path / "repo")
    monkeypatch.setenv("HOME", str(tmp_path))
    home = tmp_path / "test-codex"
    monkeypatch.setenv("CODEX_HOME", str(home))
    lab.create()
    reservation = lab.engine.reserve_next(lab.project)
    run = runs.claim(lab.store, reservation["id"], os.getpid(), 0)
    run["config"]["model"] = "retired-worker-model"
    with github.cli_environment({"demo/project": "fixture"}, run["config"]["identity"]) as access:
        checkout = workspace.prepare(lab.store, run, access, remote=lambda _: original)
        with endpoint(lambda _: "unexpected") as (port, calls):
            codex_home(home, port)
            with pytest.raises(codex.Error, match="Codex model retired-worker-model is unavailable"):
                codex.execute(lab.store, run, checkout, Log(lab.store, run), lambda: None, 25, {})
            assert not calls


def quota_lab(tmp_path, monkeypatch, *, scan="", plan=False):
    schedules = {}
    if scan:
        schedules["scan"] = dict(agent="GitHubManager", cron=scan)
    if plan:
        schedules["plan"] = dict(agent="Architect", cron="* * * * *")
    lab = Lab(
        tmp_path / "plugin-data/galere",
        schedules=schedules,
        staff={"GitHubManager": {"provider": "openai-codex"}, "ProjectManager": {}},
    )
    lab.operator("settings", settings=dict(codex_allowance_percent=100))
    with lab.store.transaction() as tx:
        tx.set_option("cron", {"enabled": True, "minutes": 1})
    lab.t = 60
    monkeypatch.setattr(runtime, "engine", lambda store: lab.engine)
    monkeypatch.setattr(runtime.profiles, "refresh_idle", lambda store: None)
    poll = Mock()
    monkeypatch.setattr(codex, "quota", poll)
    return lab, poll


def test_recheck_updates_pickup_and_keeps_real_machine_samples(tmp_path, monkeypatch):
    lab, poll = quota_lab(tmp_path, monkeypatch)
    card = lab.create()
    start = lab.now()

    # Ten minutes into a 100-minute window. A later check catches external use.
    def report(used):
        return codex.Quota({"primary": dict(remaining=100 - used, minutes=100, resets_at=start + 5400)})

    poll.side_effect = [report(26), report(38), report(38)]
    runtime.pulse(lab.store)

    def stats():
        return lab.service.read("stats", {})

    assert stats()["codex_schedule"] == dict(
        sampled_at=start, next_check_at=start + 900, pickup_at=start + 961, quota_window="primary"
    )
    assert stats()["samples"][-1]["poll_seconds"] == 900
    for i in range(1, 15):
        lab.t += 60
        lab.metrics["cpu_percent"] = i
        if i == 7:
            lab.boot()
        runtime.pulse(lab.store)
    assert poll.call_count == 1 and not lab.pending
    data = stats()
    assert len(data["samples"]) == 15
    assert [r["cpu_percent"] for r in data["samples"][1:]] == list(range(1, 15))
    assert sum("quotas" in row for row in data["samples"]) == 1
    assert len([r for r in data["timeline"] if r["kind"] == "refusal"]) == 1
    assert not lab.board()[card]["snapshot"]
    lab.t += 60
    runtime.pulse(lab.store)
    assert stats()["codex_schedule"] == dict(
        sampled_at=start + 900, next_check_at=start + 1681, pickup_at=start + 1681, quota_window="primary"
    )
    lab.t += 780
    runtime.pulse(lab.store)
    assert poll.call_count == 2 and not lab.pending  # equality is still blocked
    lab.t += 60
    runtime.pulse(lab.store)
    assert poll.call_count == 3 and lab.active("Developer")["card"] == card
    assert stats()["codex_schedule"]["pickup_at"] is None
    assert lab.service.read("stats", {"span": 900, "step": 1})["codex_schedule"] is None


def test_use_latest_blocking_window_and_recheck_at_reset(tmp_path, monkeypatch):
    lab, poll = quota_lab(tmp_path, monkeypatch)
    start = lab.now()
    card = lab.create()
    poll.side_effect = [
        codex.Quota(
            dict(
                primary=dict(remaining=49, minutes=100, resets_at=start + 3000),
                secondary=dict(remaining=0, minutes=10080, resets_at=start + 300),
            )
        ),
        codex.Quota(dict(primary=dict(remaining=48, minutes=100, resets_at=start + 3000))),
    ]
    runtime.pulse(lab.store)
    status = lab.service.read("stats", {})["codex_schedule"]
    assert status["pickup_at"] == status["next_check_at"] == start + 300
    assert status["quota_window"] == "secondary"
    lab.t += 120
    runtime.pulse(lab.store)
    assert poll.call_count == 1 and not lab.pending
    lab.t += 180
    runtime.pulse(lab.store)
    assert poll.call_count == 2 and lab.active("Developer")["card"] == card


def test_failed_rechecks_neither_release_work_early_nor_extend_the_hold(tmp_path, monkeypatch):
    lab, poll = quota_lab(tmp_path, monkeypatch)
    card = lab.create()
    start = lab.now()
    denied = codex.Quota({"primary": dict(remaining=0, minutes=100, resets_at=start + 2100)})
    poll.side_effect = [denied, codex.Quota({}), codex.Quota({}), codex.Quota({})]
    for offset, next_check in [(0, 900), (900, 1800), (960, 1800), (1800, 2100), (2040, 2100)]:
        lab.t = start - lab.epoch + offset
        runtime.pulse(lab.store)
        assert not lab.pending
        data = lab.service.read("stats", {})
        assert data["codex_schedule"] == dict(
            sampled_at=start, next_check_at=start + next_check, pickup_at=start + 2100, quota_window="primary"
        )
    assert data["samples"][0]["quotas"]["codex"]["primary"]["remaining"] == 0
    assert [s["quotas"]["codex"] for s in data["samples"][1:] if "quotas" in s] == [{}, {}]
    lab.t += 60
    runtime.pulse(lab.store)
    assert poll.call_count == 4 and lab.active("Developer")["card"] == card
    assert lab.service.read("stats", {})["codex_schedule"]["pickup_at"] is None


def test_waiting_worker_schedule_skips_repeated_admission_between_checks(tmp_path, monkeypatch):
    lab, poll = quota_lab(tmp_path, monkeypatch, plan=True)
    poll.return_value = codex.Quota({"primary": dict(remaining=0, minutes=100, resets_at=lab.now() + 3000)})
    for _ in range(3):
        runtime.pulse(lab.store)
        lab.t += 60
    data = lab.service.read("stats", {})
    assert poll.call_count == 1 and not lab.pending
    assert [r["reason"] for r in data["occurrences"]] == ["codex_quota"] * 3
    assert len([r for r in data["timeline"] if r["kind"] == "refusal"]) == 1


def test_unconfigured_codex_clears_the_previous_schedule(tmp_path, monkeypatch):
    lab, poll = quota_lab(tmp_path, monkeypatch)
    poll.return_value = codex.Quota({"primary": dict(remaining=0, minutes=100, resets_at=lab.now() + 3000)})
    runtime.pulse(lab.store)
    assert lab.service.read("stats", {})["codex_schedule"]["pickup_at"]
    lab.t += 900
    monkeypatch.setattr(runtime, "_codex_quota", lambda store: None)
    runtime.pulse(lab.store)
    assert lab.service.read("stats", {})["codex_schedule"] is None


def test_recheck_setting_changes_and_unpaced_telemetry(tmp_path, monkeypatch):
    lab, poll = quota_lab(tmp_path, monkeypatch)
    assert lab.service.read("overview", {})["settings"]["codex_recheck_minutes"] == 15
    with pytest.raises(ValueError):
        lab.operator("settings", settings=dict(codex_recheck_minutes=0))
    start = lab.now()
    poll.return_value = codex.Quota({"primary": dict(remaining=1, minutes=300, resets_at=start + 3600)})
    runtime.pulse(lab.store)
    lab.t += 180
    lab.operator("settings", settings=dict(codex_recheck_minutes=3))
    assert lab.service.read("stats", {})["codex_schedule"]["pickup_at"] is None
    lab.create()
    runtime.pulse(lab.store)
    assert lab.active("Developer") and poll.call_count == 2
    lab.t += 60
    runtime.pulse(lab.store)
    assert poll.call_count == 2
    lab.t += 120
    runtime.pulse(lab.store)
    assert poll.call_count == 3


def test_scheduled_profile_defers_blocked_polls_until_pickup(tmp_path, monkeypatch):
    lab, poll = quota_lab(tmp_path, monkeypatch, scan="* * * * *")
    start = lab.now()
    # A separate profile has an earlier pickup than the CLI.
    poll.return_value = codex.Quota(
        {"primary": dict(remaining=1, minutes=300, resets_at=start + 3600)}, "cli"
    )
    profile = Mock(
        return_value=codex.Quota(
            {"primary": dict(remaining=88, minutes=100, resets_at=start + 5400)}, "other"
        )
    )
    monkeypatch.setattr(staff_models, "codex_quota", profile)
    for _ in range(3):
        runtime.pulse(lab.store)
        lab.t += 60
    assert profile.call_count == 1 and poll.call_count == 1 and not lab.pending
    runtime.pulse(lab.store)
    assert profile.call_count == 2 and lab.active("GitHubManager")
    data = lab.service.read("stats", {})
    assert "other" not in repr(data["codex_schedule"])
    assert [e["reason"] for e in data["occurrences"]] == ["codex_quota"] * 3 + [""]
    assert len([e for e in data["timeline"] if e["kind"] == "refusal"]) == 1


@pytest.mark.parametrize("account", ["cli", "other"])
def test_offset_intake_keeps_its_own_recheck_interval(tmp_path, monkeypatch, account):
    lab, poll = quota_lab(tmp_path, monkeypatch, scan="*/10 * * * *")
    window = {"primary": dict(remaining=0, minutes=300, resets_at=lab.epoch + 7200)}
    poll.return_value = codex.Quota(window, "cli")
    checks = []

    def profile(route):
        checks.append(lab.t // 60)
        return codex.Quota(window, account)

    monkeypatch.setattr(staff_models, "codex_quota", profile)
    # CLI reads at :05, :20, :35 and :50 fall between or on intake ticks.
    for minute in (5, 10, 20, 30, 35, 40, 50, 60):
        lab.t = minute * 60
        runtime.pulse(lab.store)
    assert checks == [10, 30, 50]
    assert poll.call_count == 4 and not lab.pending
    data = lab.service.read("stats", {})
    assert [r["reason"] for r in data["occurrences"]] == ["codex_quota"] * 6
    assert len([r for r in data["timeline"] if r["kind"] == "refusal"]) == 3


@pytest.mark.parametrize("inherited", [True, False])
def test_login_refresh_preserves_only_the_automatic_quota_wait(tmp_path, monkeypatch, inherited):
    lab, poll = quota_lab(tmp_path, monkeypatch, scan="* * * * *")
    folder = tmp_path / "profiles" / lab.profile["name"]
    folder.mkdir(parents=True)
    monkeypatch.setattr(staff_models.profiles, "is_managed", lambda *args: True)
    login = (tmp_path if inherited else folder) / "auth.json"
    login.write_text("{}")
    poll.return_value = codex.Quota({"primary": dict(remaining=0, minutes=300, resets_at=lab.now() + 3600)})
    profile = Mock(return_value=poll.return_value)
    monkeypatch.setattr(staff_models, "codex_quota", profile)
    runtime.pulse(lab.store)
    assert profile.call_count == 1

    # Hermes can replace the login file without a profile or provider edit.
    replacement = login.with_suffix(".tmp")
    replacement.write_text("{}")
    replacement.replace(login)
    lab.t += 60
    runtime.pulse(lab.store)
    assert profile.call_count == 1
    lab.t += 1
    assert not lab.engine.now(lab.project, "scan")
    assert profile.call_count == 2
    (folder / "config.yaml").write_text("{}")
    lab.t += 59
    runtime.pulse(lab.store)
    assert profile.call_count == 3
    login.unlink()
    lab.t += 60
    runtime.pulse(lab.store)
    assert profile.call_count == 4 and not lab.pending


def test_sparse_polls_keep_profile_and_cli_limits_together(tmp_path, monkeypatch):
    lab, poll = quota_lab(tmp_path, monkeypatch, scan="* * * * *")
    short = dict(remaining=99, minutes=100, resets_at=lab.now() + 5400)
    long = dict(remaining=1, minutes=10080, resets_at=lab.now() + 3600 * 24 * 5)
    poll.return_value = codex.Quota(dict(primary=short, secondary=long), "private-account")
    profile = Mock(return_value=codex.Quota(dict(primary=short), "private-account"))
    monkeypatch.setattr(staff_models, "codex_quota", profile)
    runtime.pulse(lab.store)
    for _ in range(4):
        lab.t += 60
        runtime.pulse(lab.store)
    assert not lab.pending and profile.call_count == poll.call_count == 1
    # A manual request always revalidates the profile and both CLI windows.
    lab.t += 1
    assert not lab.engine.now(lab.project, "scan")
    assert profile.call_count == poll.call_count == 2
    with lab.store.transaction(read=True) as tx:
        assert "private-account" not in repr(tx.all("SELECT * FROM options"))
    lab.operator("settings", settings=dict(codex_allowance_percent=400))
    lab.t += 59
    runtime.pulse(lab.store)
    assert lab.active("GitHubManager") and profile.call_count == 3


def test_shared_quota_samples_are_optional_and_numeric_only(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    lab.operator("settings", settings=dict(codex_recheck_minutes=1))
    lab.service.projects.create(project(name="Another"))
    client = Mock()
    monkeypatch.setattr(codex, "_probe", lambda store, timeout: nullcontext((client, None)))
    client.rpc.side_effect = [
        dict(
            accountId="private",
            rateLimits=dict(primary=dict(usedPercent=99)),
            rateLimitsByLimitId=dict(
                codex=dict(
                    primary=dict(usedPercent=24.5, windowDurationMins=300, resetsAt=lab.now() + 3600),
                    secondary=dict(usedPercent=100, windowDurationMins=10080, resetsAt=True),
                    credits=dict(balance="private"),
                )
            ),
        ),
        TimeoutError(),
        dict(rateLimits=dict(primary=dict(usedPercent=0), secondary=dict(usedPercent=True))),
    ]
    for lab.t in (0, 60, 120):
        runtime._sample(lab.engine)
    assert (
        client.method_calls
        == [call.initialize(), call.rpc("account/rateLimits/read", {"excludeResetCreditDetails": True})] * 3
    )
    samples = lab.service.read("stats", dict(project=lab.project))["samples"]
    assert samples == lab.service.read("stats", {})["samples"]
    assert [row["quotas"] for row in samples] == [
        {
            "codex": {
                "primary": {"remaining": 75.5, "minutes": 300, "resets_at": lab.epoch + 3600},
                "secondary": {"remaining": 0, "minutes": 10080},
            }
        },
        {"codex": {}},
        {"codex": {"primary": {"remaining": 100}}},
    ]
    assert all(row["cpu_percent"] == 1 for row in samples)
    assert "private" not in repr(samples)
    with lab.store.transaction() as tx:
        tx.execute("UPDATE projects SET removed=?", tx.at)
    workers = Project.parse(project())["workers"]
    for worker in workers.values():
        worker["harness"] = "copilot"
    lab.service.projects.create(project(name="Copilot only", workers=workers))
    assert runtime._codex_quota(lab.store) is None
    assert client.rpc.call_count == 3


def test_pulse_paces_cards_and_schedules_before_any_codex_launch(tmp_path, monkeypatch):
    lab = Lab(
        tmp_path / "plugin-data/galere",
        schedules={
            "job": dict(agent="Architect", cron="* * * * *"),
            "intake": dict(agent="GitHubManager", cron="* * * * *"),
        },
        staff={"GitHubManager": {"provider": "openai-codex"}, "ProjectManager": {}},
    )
    card = lab.create()
    assert lab.service.read("overview", {})["settings"]["codex_allowance_percent"] == 0
    lab.operator("settings", settings=dict(codex_allowance_percent=50, miss_limit=2))
    with lab.store.transaction() as tx:
        tx.set_option("cron", {"enabled": True})
    lab.t = 60
    # One day into a week, 10% used. The shorter window has ample capacity.
    poll = Mock(
        return_value=codex.Quota(
            dict(
                primary=dict(remaining=95, minutes=300, resets_at=lab.now() + 3600),
                secondary=dict(remaining=90, minutes=10080, resets_at=lab.now() + 6 * 86400),
            )
        )
    )
    monkeypatch.setattr(codex, "quota", poll)
    monkeypatch.setattr(runtime, "engine", lambda store: lab.engine)
    monkeypatch.setattr(runtime.profiles, "refresh_idle", lambda store: None)
    runtime.pulse(lab.store)
    poll.assert_called_once_with(lab.store)
    assert not lab.pending and lab.board()[card]["eligible"] and not lab.board()[card]["snapshot"]
    stats = lab.service.read("stats", {})
    assert stats["samples"][-1]["quotas"]["codex"]["secondary"]["threshold"] == pytest.approx(50 / 7)
    assert {(r["job"], r["reason"]) for r in stats["occurrences"]} == {
        ("job", "codex_quota"),
        ("intake", "codex_quota"),
    }
    refusals = [r for r in stats["timeline"] if r["kind"] == "refusal"]
    assert len(refusals) == 3
    for event in refusals:
        assert event["reason"] == "codex_quota" and event["quota_window"] == "secondary"
        assert event["used_percent"] == 10 and event["threshold_percent"] == 7.1429
    lab.t += 1
    assert not lab.engine.now(lab.project, "job")
    assert not lab.engine.now(lab.project, "intake")
    lab.engine.health()
    with lab.store.transaction(read=True) as tx:
        assert not tx.option("counted-through")
    lab.operator("settings", settings=dict(codex_allowance_percent=100))
    previous = lab.service.read("stats", {})["samples"][-1]["quotas"]["codex"]
    assert previous["secondary"]["threshold"] == pytest.approx(100 / 7)
    lab.engine.dispatch()
    assert lab.active("Developer")["card"] == card
    # Staff share the reading, but still do not need a free Worker slot.
    lab.t += 1
    assert lab.engine.now(lab.project, "intake")
    assert lab.active("GitHubManager")["config"]["harness"] == "hermes"


def test_paced_scans_yield_to_worker_dispatch_across_projects(tmp_path, monkeypatch):
    lab = Lab(
        tmp_path / "plugin-data/galere",
        schedules={"scan": dict(agent="GitHubManager", cron="* * * * *")},
        staff={"GitHubManager": {"provider": "openai-codex"}, "ProjectManager": {}},
    )
    other = lab.service.projects.create(project(name="Other"), paused=False)
    card = lab.service.operator("card.create", dict(project=other, title="Waiting", links={"task": "X"}))
    lab.operator("settings", settings=dict(codex_allowance_percent=100, miss_limit=2, global_slots=1))
    with lab.store.transaction() as tx:
        tx.set_option("cron", {"enabled": True})
    window = dict(remaining=50, minutes=300, resets_at=lab.now() + 9060)
    monkeypatch.setattr(codex, "quota", lambda store: codex.Quota({"primary": window}))
    monkeypatch.setattr(runtime, "engine", lambda store: lab.engine)
    monkeypatch.setattr(runtime.profiles, "refresh_idle", lambda store: None)
    lab.t = 60
    runtime.pulse(lab.store)
    assert not lab.pending  # exactly at the limit
    lab.t += 60
    runtime.pulse(lab.store)
    assert lab.active("Developer")["card"] == card and len(lab.pending) == 1
    # A fresh reading can admit a scan alongside an active Worker, but
    # another eligible Codex turn is still waiting for a slot.
    waiting = lab.create()
    lab.t += 60
    runtime.pulse(lab.store)
    assert len(lab.pending) == 1 and lab.board()[waiting]["eligible"]
    lab.operator("card.park", card=waiting)
    lab.t += 60
    runtime.pulse(lab.store)
    assert lab.active("GitHubManager")["due"] == lab.now()
    with lab.store.transaction(read=True) as tx:
        assert [r["reason"] for r in tx.all("SELECT reason FROM occurrences ORDER BY at")] == [
            "codex_quota",
            "codex_priority",
            "codex_priority",
            "",
        ]
        assert not tx.option("counted-through")


@pytest.mark.parametrize(
    "pace,measured,harness,provider",
    [
        (0, True, "codex", "openai-codex"),
        (100, False, "codex", "openai-codex"),
        (100, True, "copilot", "openai-codex"),
        (100, True, "codex", "openai"),
    ],
)
def test_priority_requires_a_shared_paced_reading(tmp_path, pace, measured, harness, provider):
    workers = Project.parse(project())["workers"]
    workers["Developer"]["harness"] = harness
    lab = Lab(
        tmp_path,
        workers=workers,
        schedules={"scan": dict(agent="GitHubManager", cron="* * * * *")},
        staff={"GitHubManager": {"provider": provider}, "ProjectManager": {}},
    )
    lab.operator("settings", settings=dict(codex_allowance_percent=pace))
    lab.create()
    lab.create()
    lab.t = 60
    window = dict(remaining=95, minutes=300, resets_at=lab.now() + 9000)
    lab.engine.sample(quotas={"codex": {"primary": window} if measured else {}})
    lab.engine.tick()
    assert lab.active("Developer") and lab.active("GitHubManager")


def test_paced_scheduled_workers_have_priority_over_earlier_staff_timers(tmp_path):
    lab = Lab(
        tmp_path,
        schedules={
            "a-scan": dict(agent="GitHubManager", cron="* * * * *"),
            "z-job": dict(agent="Architect", cron="* * * * *"),
        },
        staff={"GitHubManager": {"provider": "openai-codex"}, "ProjectManager": {}},
    )
    lab.operator("settings", settings=dict(codex_allowance_percent=100))
    lab.t = 60
    window = dict(remaining=95, minutes=300, resets_at=lab.now() + 9000)
    lab.engine.sample(quotas={"codex": {"primary": window}})
    lab.engine.tick()
    assert lab.active("Architect")["job"] == "z-job" and len(lab.pending) == 1
    with lab.store.transaction(read=True) as tx:
        assert tx.one("SELECT reason FROM occurrences WHERE job='a-scan'")["reason"] == "codex_priority"


def test_allowance_opening_mid_pulse_cannot_skip_a_waiting_worker(tmp_path, monkeypatch):
    lab = Lab(
        tmp_path,
        schedules={"scan": dict(agent="GitHubManager", cron="* * * * *")},
        staff={"GitHubManager": {"provider": "openai-codex"}, "ProjectManager": {}},
    )
    lab.operator("settings", settings=dict(codex_allowance_percent=100))
    lab.create()
    lab.t = 60
    window = dict(remaining=50, minutes=300, resets_at=lab.now() + 9000)
    lab.engine.sample(quotas={"codex": {"primary": window}})
    dispatch = lab.engine.dispatch

    def cross_boundary():
        dispatch()
        lab.t += 1

    monkeypatch.setattr(lab.engine, "dispatch", cross_boundary)
    lab.engine.tick()
    assert not lab.pending
    assert lab.service.read("stats", {})["occurrences"][-1]["reason"] == "codex_priority"
    lab.engine.tick()
    assert lab.active("Developer") and len(lab.pending) == 1


def paced_lab(tmp_path, *, jobs=None, **config):
    lab = Lab(
        tmp_path / "plugin-data/galere",
        schedules={"scan": dict(agent="GitHubManager", cron="* * * * *"), **(jobs or {})},
        staff={"GitHubManager": {"provider": "openai-codex"}, "ProjectManager": {}},
        **config,
    )
    lab.operator("settings", settings=dict(codex_allowance_percent=100))
    with lab.store.transaction() as tx:
        tx.set_option("cron", {"enabled": True})
    lab.t = 60
    lab.engine.sample(
        quotas={"codex": {"primary": dict(remaining=95, minutes=300, resets_at=lab.now() + 9000)}}
    )
    return lab


@pytest.mark.parametrize("during_poll", [False, True])
def test_priority_survives_a_fast_worker_finishing_or_starting_during_poll(
    tmp_path, monkeypatch, during_poll
):
    lab = paced_lab(tmp_path, jobs={"work": dict(agent="Reviewer", enabled=False, cron="0 8 * * *")})

    def poll(store):
        lab.t += 1
        assert lab.engine.now(lab.project, "work")
        if not during_poll:
            lab.reply(lab.active("Reviewer")["request"])
            lab.engine.reconcile()
            assert not lab.pending
        else:
            lab.t += 1
        return codex.Quota({"primary": dict(remaining=95, minutes=300, resets_at=lab.now() + 9000)})

    monkeypatch.setattr(codex, "quota", poll)
    monkeypatch.setattr(runtime, "engine", lambda store: lab.engine)
    monkeypatch.setattr(runtime.profiles, "refresh_idle", lambda store: None)
    runtime.pulse(lab.store)
    assert not any(run["worker"] == "GitHubManager" for run in lab.pending.values())
    with lab.store.transaction(read=True) as tx:
        assert tx.one("SELECT reason FROM occurrences WHERE job='scan'")["reason"] == "codex_priority"


def test_priority_excludes_cards_waiting_for_their_scratch_disk(tmp_path, monkeypatch):
    disk = tmp_path / "disk"
    disk.mkdir()
    lab = paced_lab(tmp_path, project_scratch_directory=str(disk))
    device = lab.store.root.stat().st_dev + 1
    monkeypatch.setattr(scheduler, "workspace_device", lambda root: (disk, device))
    monkeypatch.setattr(scheduler, "disk_free", lambda path: 100)
    lab.create()
    lab.engine.tick()
    assert lab.active("GitHubManager") and len(lab.pending) == 1
    with lab.store.transaction(read=True) as tx:
        assert (
            tx.one("SELECT details FROM events WHERE kind='admission.refused'")["details"]["reason"]
            == "workspace_disk"
        )


def test_priority_includes_reactive_planning_waiting_on_another_provider(tmp_path):
    from .test_manager import deliver
    from .test_planning import PLAN_JOB

    lab = paced_lab(tmp_path, jobs=PLAN_JOB)
    lab.operator("settings", settings=dict(codex_allowance_percent=100, global_slots=1))
    deliver(lab)
    lab.t += 60
    window = dict(remaining=95, minutes=300, resets_at=lab.now() + 9000)
    lab.engine.sample(quotas={"codex": {"primary": window}})
    workers = Project.parse(project())["workers"]
    workers["Reviewer"]["harness"] = "copilot"
    other = lab.service.projects.create(
        project(name="Other", workers=workers, schedules={"check": dict(agent="Reviewer", cron="0 8 * * *")}),
        paused=False,
    )
    assert lab.engine.now(other, "check")
    lab.engine.tick()
    assert len(lab.pending) == 1
    with lab.store.transaction(read=True) as tx:
        assert (
            tx.one("SELECT reason FROM occurrences WHERE job='scan' AND at=?", lab.now())["reason"]
            == "codex_priority"
        )
    lab.reply(lab.active("Reviewer")["request"])
    lab.t += 1
    lab.engine.tick()
    assert lab.active("Architect")["config"]["trigger"] == "idle"


@pytest.mark.parametrize("delay", [0, 65])
def test_paced_timers_count_real_misses_within_a_one_minute_window(tmp_path, monkeypatch, delay):
    lab = paced_lab(tmp_path, jobs={"second": dict(agent="GitHubManager", cron="* * * * *")})
    lab.operator("settings", settings=dict(codex_allowance_percent=100, miss_minutes=1, miss_limit=2))
    lab.metrics["available_mib"] = 0
    monkeypatch.setattr(lab.engine, "dispatch", lambda: setattr(lab, "t", lab.t + delay))
    lab.engine.tick()
    with lab.store.transaction(read=True) as tx:
        assert tx.option("counted-through") == lab.now()


@pytest.mark.parametrize("second,escalate", [(119, True), (120, False), (180, False)])
def test_paced_timers_keep_the_configured_miss_window_during_slow_checks(tmp_path, second, escalate):
    lab = paced_lab(tmp_path)
    lab.operator("settings", settings=dict(codex_allowance_percent=100, miss_minutes=1, miss_limit=2))
    with lab.store.transaction() as tx:
        for at in (60, second):
            tx.execute(
                "INSERT INTO occurrences VALUES(?,?,?,?,?,?)",
                lab.project,
                "scan",
                lab.epoch + at,
                "skipped",
                "memory",
                None,
            )
    lab.t = 185
    lab.engine.health(checked_at=lab.epoch + 119)
    with lab.store.transaction(read=True) as tx:
        assert bool(tx.option("counted-through")) == escalate


def test_priority_lapses_after_an_unclaimed_worker_fails_to_launch(tmp_path, monkeypatch):
    lab = paced_lab(tmp_path, jobs={"work": dict(agent="Reviewer", cron="* * * * *")})
    launch = lab.start

    def fail_worker(run):
        if run["worker"] == "Reviewer":
            raise OSError("no supervisor")
        launch(run)

    monkeypatch.setattr(lab, "start", fail_worker)
    lab.engine.tick()
    assert lab.active("GitHubManager")["job"] == "scan"
    with lab.store.transaction(read=True) as tx:
        assert tx.one("SELECT heartbeat,state FROM runs WHERE worker='Reviewer'") == dict(
            heartbeat=None, state="failed"
        )


@pytest.mark.parametrize("cancel", ["", "terminate"])
def test_priority_includes_an_older_worker_still_waiting_for_its_supervisor(tmp_path, monkeypatch, cancel):
    lab = paced_lab(tmp_path, jobs={"work": dict(agent="Reviewer", enabled=False, cron="0 8 * * *")})
    with monkeypatch.context() as patch:
        patch.setattr(lab, "start", lambda run: None)
        worker = lab.engine.now(lab.project, "work")
    with lab.store.transaction() as tx:
        assert tx.run(worker)["heartbeat"] is None
        tx.execute("UPDATE runs SET cancel=? WHERE id=?", cancel, worker)
    lab.t += 1
    window = dict(remaining=95, minutes=300, resets_at=lab.now() + 9000)
    lab.engine.sample(quotas={"codex": {"primary": window}})
    lab.engine.start_work()
    assert bool(lab.pending) == bool(cancel)


@pytest.mark.parametrize("account", ["cli-account", "another-account", None])
def test_priority_only_competes_for_the_same_quota(tmp_path, monkeypatch, account):
    lab = paced_lab(tmp_path)
    card = lab.create()
    primary = dict(usedPercent=95, windowDurationMins=300, resetsAt=lab.now() + 9000)
    client = Mock()
    client.rpc.return_value = dict(accountId="cli-account", rateLimits=dict(primary=primary))
    monkeypatch.setattr(codex, "_probe", lambda store, timeout: nullcontext((client, None)))
    monkeypatch.setattr(runtime, "engine", lambda store: lab.engine)
    monkeypatch.setattr(runtime.profiles, "refresh_idle", lambda store: None)
    monkeypatch.setattr(staff_models.profiles, "is_managed", lambda tx, folder, row: row == lab.profile)
    monkeypatch.setitem(
        sys.modules,
        "agent.runtime_scope",
        SimpleNamespace(bind_profile_scope=lambda directory: nullcontext()),
    )
    raw = dict(
        account_id=account,
        rate_limit=dict(
            primary_window=dict(used_percent=5, limit_window_seconds=18000, reset_at=primary["resetsAt"])
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "agent.account_usage",
        SimpleNamespace(fetch_account_usage=Mock(return_value=SimpleNamespace(raw=raw))),
    )
    runtime.pulse(lab.store)
    assert lab.board()[card]["eligible"]
    assert bool(lab.pending) == (account == "another-account")
    stats = lab.service.read("stats", {})
    assert "cli-account" not in repr(stats) and "another-account" not in repr(stats)
    if not lab.pending:
        expected = "codex_quota" if account == "cli-account" else "codex_priority"
        assert stats["occurrences"][-1]["reason"] == expected


@pytest.mark.parametrize("account", ["same", "other", None])
@pytest.mark.parametrize("weekly", ["missing", "expired", "unknown_duration"])
@pytest.mark.parametrize("mode", ["schedule", "manual", "before_first_poll"])
def test_paced_staff_keep_all_windows_for_a_confirmed_shared_account(
    tmp_path, monkeypatch, account, weekly, mode
):
    lab = paced_lab(tmp_path)
    short = dict(remaining=95, minutes=300, resets_at=lab.now() + 9000)
    long = dict(remaining=10, minutes=10080, resets_at=lab.now() + 302400)
    cli = codex.Quota(dict(primary=short, secondary=long), "same")
    if mode == "before_first_poll":
        with lab.store.transaction() as tx:
            tx.execute("DELETE FROM samples")
    else:
        lab.engine.sample(quotas={"codex": cli.windows})
    windows = {"primary": short}
    if weekly == "expired":
        windows["secondary"] = dict(long, resets_at=lab.now())
    if weekly == "unknown_duration":
        windows["secondary"] = dict(remaining=10, resets_at=long["resets_at"])
    monkeypatch.setattr(staff_models, "codex_quota", lambda route: codex.Quota(windows, account))
    probe = Mock(return_value=cli)
    monkeypatch.setattr(codex, "quota", probe)
    if mode == "schedule":
        lab.engine.start_work(worker_quota=cli)
    else:
        lab.engine.now(lab.project, "scan")
    assert bool(lab.pending) == (account != "same")
    assert probe.call_count == int(mode != "schedule" and account is not None)
    if account == "same":
        with lab.store.transaction(read=True) as tx:
            details = tx.one("SELECT details FROM events WHERE kind='admission.refused'")["details"]
            assert details["reason"] == "codex_quota" and details["quota_window"] == "secondary"


@pytest.mark.parametrize("late", [0, 60])
def test_priority_includes_worker_schedule_edited_while_dispatching(tmp_path, monkeypatch, late):
    lab = paced_lab(tmp_path, jobs={"second": dict(agent="GitHubManager", cron="* * * * *")})
    lab.t += late
    monkeypatch.setattr(
        lab.engine,
        "dispatch",
        lambda: change(lab, lambda cfg: cfg["schedules"]["second"].update(agent="Reviewer")),
    )
    lab.engine.start_work()
    assert lab.active("Reviewer") and len(lab.pending) == 1
    with lab.store.transaction(read=True) as tx:
        assert (
            tx.one("SELECT reason FROM occurrences WHERE job='scan' AND at=?", tx.at)["reason"]
            == "codex_priority"
        )
        if late:
            assert tx.one("SELECT count(*) n FROM occurrences WHERE reason='missed'")["n"] == 2


def test_paced_scan_yields_to_a_forum_reply_queued_during_the_reading(tmp_path, monkeypatch):
    lab = paced_lab(tmp_path)

    def read(route):
        lab.operator("forum.create", title="Waiting for a reply", body="@GitHubManager Please check")
        return codex.Quota({})

    monkeypatch.setattr(staff_models, "codex_quota", read)
    lab.engine.start_work()
    assert lab.active("GitHubManager")["config"]["trigger"] == "forum"
    assert lab.service.read("stats", {})["occurrences"][-1]["reason"] == "running"


@pytest.mark.parametrize("global_limit", [False, True])
def test_priority_excludes_planning_that_cannot_fit_beside_an_urgent_turn(
    tmp_path, monkeypatch, global_limit
):
    from .test_planning import PLAN_JOB, objective

    disk = tmp_path / "disk"
    disk.mkdir()
    lab = paced_lab(
        tmp_path, jobs=PLAN_JOB, slots=2 if global_limit else 1, project_scratch_directory=str(disk)
    )
    if global_limit:
        lab.operator("settings", settings=dict(codex_allowance_percent=100, global_slots=1))
    card = objective(lab)
    device = lab.store.root.stat().st_dev + 1
    monkeypatch.setattr(scheduler, "workspace_device", lambda root: (disk, device))
    monkeypatch.setattr(scheduler, "disk_free", lambda path: 100)
    lab.engine.dispatch()
    assert lab.board()[card]["eligible"]
    with lab.store.transaction() as tx:
        tx.event("plan.evidence", lab.project)
    lab.engine.tick()
    assert lab.board()[card]["eligible"]
    assert lab.active("GitHubManager") and len(lab.pending) == 1


def test_paced_scan_yields_to_pending_forum_and_skips_redundant_polls(tmp_path, monkeypatch):
    lab = paced_lab(tmp_path)
    topic = lab.operator("forum.create", title="Question", body="@GitHubManager Please check")
    read = Mock(return_value=codex.Quota({}))
    monkeypatch.setattr(staff_models, "codex_quota", read)
    lab.engine.tick()
    assert lab.active("GitHubManager")["context"]["forum"]["topic"] == topic
    lab.t += 60
    lab.engine.tick()
    read.assert_not_called()
    with lab.store.transaction(read=True) as tx:
        assert [x["reason"] for x in tx.all("SELECT reason FROM occurrences")] == ["running", "running"]


@pytest.mark.parametrize("already", [False, True])
def test_paced_profile_not_polled_for_a_missed_or_consumed_timer(tmp_path, monkeypatch, already):
    lab = paced_lab(tmp_path)
    read = Mock(return_value=codex.Quota({}))
    monkeypatch.setattr(staff_models, "codex_quota", read)
    if already:
        with lab.store.transaction() as tx:
            tx.execute(
                "INSERT INTO occurrences VALUES(?,?,?,?,?,?)",
                lab.project,
                "scan",
                tx.at,
                "skipped",
                "paused",
                None,
            )
    lab.engine.start_work(checked_at=lab.now() if already else lab.now() + 100)
    read.assert_not_called()
    assert not lab.pending


def test_paced_slow_profile_polls_leave_unread_timers_due_and_reach_health(tmp_path, monkeypatch):
    # All eight profiles have an eligible occurrence in this pulse. Simulate
    # slow independent reads without making any network requests.
    config = dict(
        schedules={"scan": dict(agent="GitHubManager", cron="* * * * *")},
        staff={"GitHubManager": {"provider": "openai-codex"}, "ProjectManager": {}},
    )
    lab = Lab(tmp_path, **config)
    for i in range(7):
        lab.service.projects.create(project(name=f"Project {i}", **config), paused=False)
    lab.operator("settings", settings=dict(codex_allowance_percent=100))
    lab.t = 60
    due = lab.now()
    window = dict(remaining=10, minutes=300, resets_at=due + 9000)
    lab.engine.sample(quotas={"codex": {"primary": window}})

    def slow(route):
        lab.t += 15
        return codex.Quota({})

    monkeypatch.setattr(staff_models, "codex_quota", slow)
    health = Mock(wraps=lab.engine.health)
    monkeypatch.setattr(lab.engine, "health", health)
    lab.engine.start_work(checked_at=due - 15)
    health.assert_called_once()
    assert lab.now() - (due - 15) <= 60
    with lab.store.transaction(read=True) as tx:
        waiting = {r["project"] for r in tx.all("SELECT project FROM schedules WHERE due=?", due)}
        decided = {r["project"] for r in tx.all("SELECT project FROM occurrences WHERE at=?", due)}
        assert waiting and decided and waiting.isdisjoint(decided) and len(waiting | decided) == 8
    monkeypatch.setattr(staff_models, "codex_quota", lambda route: codex.Quota({}))
    lab.engine.start_work()
    with lab.store.transaction(read=True) as tx:
        assert not tx.one("SELECT 1 FROM schedules WHERE due=?", due)
        assert tx.one("SELECT count(*) n FROM occurrences WHERE at=? AND reason='codex_quota'", due)["n"] == 8


def test_priority_leaves_unrelated_providers_on_time_during_slow_dispatch(tmp_path, monkeypatch):
    lab = paced_lab(tmp_path)
    change(lab, lambda cfg: cfg["staff"]["GitHubManager"].update(provider="openai"))
    due = lab.now()
    monkeypatch.setattr(lab.engine, "dispatch", lambda: setattr(lab, "t", lab.t + 65))
    lab.engine.start_work()
    assert lab.active("GitHubManager")["due"] == due


def test_priority_survives_timer_switching_from_worker_to_scan(tmp_path, monkeypatch):
    lab = paced_lab(tmp_path, jobs={"work": dict(agent="Architect", cron="* * * * *")})
    change(lab, lambda cfg: cfg["schedules"]["scan"].update(agent="Reviewer"))
    probe = lab.engine.probe

    def edit_once():
        lab.engine.probe = probe
        change(lab, lambda cfg: cfg["schedules"]["scan"].update(agent="GitHubManager"))
        return probe()

    monkeypatch.setattr(lab.engine, "probe", edit_once)
    lab.engine.start_work()
    assert lab.active("Architect") and len(lab.pending) == 1
    with lab.store.transaction(read=True) as tx:
        assert tx.one("SELECT reason FROM occurrences WHERE job='scan'")["reason"] == "codex_priority"


def test_paced_unreadable_profile_keeps_explicit_provider_and_shared_limit(tmp_path, monkeypatch):
    lab = paced_lab(tmp_path)
    monkeypatch.setattr(staff_models.profiles, "is_managed", Mock(side_effect=PermissionError()))
    window = dict(remaining=10, minutes=300, resets_at=lab.now() + 9000)
    lab.engine.sample(quotas={"codex": {"primary": window}})
    lab.engine.tick()
    assert not lab.pending
    assert lab.service.read("stats", {})["occurrences"][-1]["reason"] == "codex_quota"


@pytest.mark.parametrize("changed", ["config.yaml", ".env", "auth.json"])
def test_paced_profile_change_invalidates_the_prepared_reading(tmp_path, monkeypatch, changed):
    lab = paced_lab(tmp_path)
    folder = tmp_path / "profiles" / lab.profile["name"]
    folder.mkdir(parents=True)
    change(lab, lambda cfg: cfg["staff"]["GitHubManager"].update(provider=""))
    monkeypatch.setattr(staff_models.profiles, "is_managed", lambda *args: True)
    monkeypatch.setattr(staff_models, "_profile_uses_codex", lambda *args: True)
    calls = []

    def read(route):
        calls.append(route)
        if len(calls) == 1:
            (folder / changed).write_text("{}")
        return codex.Quota(
            dict(
                primary=dict(remaining=95 if len(calls) == 1 else 10, minutes=300, resets_at=lab.now() + 9000)
            )
        )

    monkeypatch.setattr(staff_models, "codex_quota", read)
    assert not lab.engine.now(lab.project, "scan")
    assert len(calls) == 2
    assert lab.service.read("stats", {})["occurrences"][-1]["reason"] == "codex_quota"


@pytest.mark.parametrize("manual", [False, True])
def test_staff_provider_change_during_admission_rechecks_the_current_route(tmp_path, monkeypatch, manual):
    lab = paced_lab(tmp_path)

    def select(provider):
        change(lab, lambda cfg: cfg["staff"]["GitHubManager"].update(provider=provider))

    select("openai")
    window = dict(remaining=10, minutes=300, resets_at=lab.now() + 9000)
    lab.engine.sample(quotas={"codex": {"primary": window}})
    calls = []
    resolve = staff_models.uses_codex

    def concurrent_change(*args):
        calls.append(resolve(*args))
        if len(calls) == 1:
            select("openai-codex")
        return calls[-1]

    monkeypatch.setattr(staff_models, "uses_codex", concurrent_change)
    if manual:
        lab.engine.now(lab.project, "scan")
    else:
        lab.engine.start_work()
    assert not lab.pending
    assert calls == [False, True]
    assert lab.service.read("stats", {})["occurrences"][-1]["reason"] == "codex_quota"


@pytest.mark.parametrize("during_dispatch", [False, True])
def test_removed_project_in_due_list_does_not_abort_other_schedules(tmp_path, monkeypatch, during_dispatch):
    workers = Project.parse(project())["workers"]
    workers["Reviewer"]["harness"] = "copilot"
    jobs = {} if during_dispatch else {"early": dict(agent="Reviewer", cron="* * * * *")}
    lab = paced_lab(tmp_path, jobs=jobs, workers=workers)
    other = lab.service.projects.create(
        project(name="Removed", schedules={"scan": dict(agent="GitHubManager", cron="* * * * *")}),
        paused=False,
    )
    lab.t += 60
    probe = lab.engine.probe

    def remove_once():
        lab.engine.probe = probe
        with lab.store.transaction() as tx:
            tx.execute("DELETE FROM schedules WHERE project=?", other)
            tx.execute("UPDATE projects SET removed=? WHERE id=?", tx.at, other)
        return probe()

    monkeypatch.setattr(lab.engine, "probe", remove_once)
    lab.engine.start_work()
    assert lab.active("GitHubManager")["project"] == lab.project


@pytest.mark.parametrize("manual", [False, True])
@pytest.mark.parametrize(
    "cli_remaining,profile_used,expected",
    [
        (None, 95, False),
        (5, 10, True),
        (95, 90, False),
        (5, None, False),
    ],
)
def test_staff_pacing_reads_hermes_login_with_no_cli_or_a_different_login(
    tmp_path, monkeypatch, manual, cli_remaining, profile_used, expected
):
    lab = paced_lab(tmp_path)
    window = dict(remaining=cli_remaining, minutes=300, resets_at=lab.now() + 9000)
    lab.engine.sample(quotas={"codex": {"primary": window} if cli_remaining is not None else {}})
    cli = codex.Quota({"primary": window}, "other") if cli_remaining is not None else codex.Quota({})
    monkeypatch.setattr(codex, "quota", lambda store: cli)
    monkeypatch.setattr(staff_models.profiles, "is_managed", lambda tx, folder, row: row == lab.profile)
    scope = Mock(return_value=nullcontext())
    monkeypatch.setitem(sys.modules, "agent.runtime_scope", SimpleNamespace(bind_profile_scope=scope))
    data = dict(
        account_id="never record this",
        email="never record this",
        rate_limit={
            "primary_window": dict(
                used_percent=profile_used, limit_window_seconds=18000, reset_at=window["resets_at"]
            ),
            "secondary_window": dict(used_percent=True),
        },
    )
    read = Mock(return_value=SimpleNamespace(raw=data) if profile_used is not None else None)
    monkeypatch.setitem(sys.modules, "agent.account_usage", SimpleNamespace(fetch_account_usage=read))
    if manual:
        lab.engine.now(lab.project, "scan")
    else:
        lab.engine.tick()
    scope.assert_called_once_with(tmp_path / "profiles" / lab.profile["name"])
    read.assert_called_once_with("openai-codex", read_only=True)
    assert bool(lab.pending) == expected
    stats = lab.service.read("stats", {})
    assert "never record this" not in repr(stats)
    if not expected:
        assert stats["occurrences"][-1]["reason"] == "codex_quota"
        refusal = next(e for e in stats["timeline"] if e["kind"] == "refusal")
        assert refusal["used_percent"] == (profile_used if profile_used is not None else 100 - cli_remaining)


@pytest.mark.parametrize("missing", ["minutes", "resets_at", "expired"])
def test_paced_staff_fall_back_to_cli_for_an_unusable_hermes_reading(tmp_path, monkeypatch, missing):
    lab = paced_lab(tmp_path)
    window = dict(remaining=10, minutes=300, resets_at=lab.now() + 9000)
    lab.engine.sample(quotas={"codex": {"primary": window}})
    profile = dict(window, remaining=95)
    if missing == "expired":
        profile["resets_at"] = lab.now()
    else:
        del profile[missing]
    monkeypatch.setattr(staff_models, "codex_quota", lambda route: codex.Quota({"primary": profile}))
    lab.engine.tick()
    assert not lab.pending
    with lab.store.transaction(read=True) as tx:
        event = tx.one("SELECT details FROM events WHERE kind='admission.refused'")["details"]
        assert event["reason"] == "codex_quota" and event["used_percent"] == 90


def test_scheduled_staff_follow_the_managed_provider_even_without_codex_workers(tmp_path, monkeypatch):
    workers = Project.parse(project())["workers"]
    for worker in workers.values():
        worker["harness"] = "copilot"
    lab = Lab(
        tmp_path / "plugin-data/galere",
        workers=workers,
        schedules={"scan": dict(agent="GitHubManager", cron="* * * * *")},
    )
    lab.operator("settings", settings=dict(codex_allowance_percent=100))
    monkeypatch.setattr(staff_models.profiles, "is_managed", lambda tx, path, row: row == lab.profile)
    profile = Mock(return_value=True)
    monkeypatch.setattr(staff_models, "_profile_uses_codex", profile)
    window = dict(remaining=20, minutes=300, resets_at=lab.now() + 9000)
    poll = Mock(return_value=codex.Quota({"primary": window}))
    monkeypatch.setattr(codex, "quota", poll)
    runtime._sample(lab.engine)
    poll.assert_called_once_with(lab.store)
    lab.t = 60
    lab.engine.start_work()
    assert not lab.pending
    profile.assert_called_with(tmp_path / "profiles" / lab.profile["name"], "")
    # A CLI provider change takes effect at the next occurrence, even on the same quota sample.
    profile.return_value = False
    lab.t += 60
    lab.engine.start_work()
    assert lab.active("GitHubManager")["job"] == "scan"
    assert runtime._codex_quota(lab.store) is None
    poll.assert_called_once_with(lab.store)


def test_technician_schedule_shares_quota_but_recovery_can_still_start(tmp_path, monkeypatch):
    lab = Lab(
        tmp_path,
        workers={
            name: dict(worker, harness="copilot")
            for name, worker in Project.parse(project())["workers"].items()
        },
    )
    lab.operator(
        "settings",
        settings=dict(
            codex_allowance_percent=100,
            staff={"Technician": {"provider": "openai-codex"}, "RepairService": {}},
            technician=dict(agent="Technician", cron="* * * * *"),
        ),
    )
    with lab.store.transaction() as tx:
        tx.execute("INSERT INTO profiles VALUES('galere-technician','Technician','',1)")
    window = dict(remaining=10, minutes=300, resets_at=lab.now() + 9000)
    monkeypatch.setattr(codex, "quota", lambda store: codex.Quota({"primary": window}))
    runtime._sample(lab.engine)
    lab.t = 60
    lab.engine.start_work()
    assert not lab.pending
    assert lab.service.read("stats", {})["occurrences"][-1]["reason"] == "codex_quota"
    lab.operator("forum.create", title="Review a blocked merge", body="@Technician investigate")
    lab.engine.deliver_forum()
    assert lab.active("Technician")["config"]["trigger"] == "forum"


def test_skipped_intake_resumes_on_its_next_due_time_without_replaying(tmp_path):
    lab = Lab(
        tmp_path,
        schedules={"intake": dict(agent="GitHubManager", cron="* * * * *")},
        staff={"GitHubManager": {"provider": "openai-codex"}, "ProjectManager": {}},
    )
    lab.operator("settings", settings=dict(codex_allowance_percent=100, miss_limit=2))
    window = dict(remaining=50, minutes=300, resets_at=lab.now() + 9120)
    lab.engine.sample(quotas={"codex": {"primary": window}})
    # At t=120 usage exactly matches the threshold. Only the next scan can start.
    for lab.t in (60, 120, 121):
        lab.engine.tick()
        assert not lab.pending
    lab.t = 180
    lab.engine.tick()
    assert lab.active("GitHubManager")["due"] == lab.now()
    with lab.store.transaction(read=True) as tx:
        assert [r["reason"] for r in tx.all("SELECT reason FROM occurrences ORDER BY at")] == [
            "codex_quota",
            "codex_quota",
            "",
        ]
        assert not tx.option("counted-through")


@pytest.mark.parametrize(
    "allowance, delay, allowed", [(0, 0, True), (100, 0, False), (100, 1, True), (150, 0, True)]
)
def test_codex_requires_usage_strictly_below_current_threshold(tmp_path, allowance, delay, allowed):
    lab = Lab(tmp_path)
    lab.operator("settings", settings=dict(codex_allowance_percent=allowance))
    lab.create()
    window = dict(remaining=50, minutes=300, resets_at=lab.now() + 9000)
    lab.engine.sample(quotas={"codex": {"primary": window}})
    lab.t += delay
    lab.engine.dispatch()
    assert bool(lab.pending) == allowed


@pytest.mark.parametrize("missing", ["poll", "reset", "duration", "expired", "future"])
def test_unusable_codex_windows_do_not_hold_work(tmp_path, missing):
    lab = Lab(tmp_path)
    lab.operator("settings", settings=dict(codex_allowance_percent=50))
    lab.create()
    window = dict(remaining=0, minutes=300, resets_at=lab.now() + 1)
    lab.engine.sample(quotas={"codex": {"primary": window}})
    assert not lab.engine.reserve_next(lab.project)
    lab.t += 1
    if missing != "expired":
        window["resets_at"] = lab.now() + 30
        if missing == "reset":
            del window["resets_at"]
        if missing == "duration":
            del window["minutes"]
        if missing == "future":
            window["resets_at"] += 86400
        lab.engine.sample(quotas={"codex": {} if missing == "poll" else {"primary": window}})
    assert lab.engine.reserve_next(lab.project)


def test_codex_wait_uses_captured_harness_and_allows_other_workers(tmp_path, monkeypatch):
    lab = Lab(tmp_path, schedules={"intake": dict(agent="GitHubManager", cron="* * * * *")})
    first = lab.create(priority=9)
    lab.engine.dispatch()
    lab.operator("settings", settings=dict(codex_allowance_percent=50))

    def switch(cfg):
        for worker in cfg["workers"].values():
            worker["harness"] = "copilot"

    change(lab, switch)
    second = lab.create()
    window = dict(remaining=20, minutes=300, resets_at=lab.now() + 9000)
    monkeypatch.setattr(codex, "quota", lambda store: codex.Quota({"primary": window}))
    runtime._sample(lab.engine)
    lab.act("Developer")
    assert lab.board()[first]["eligible"] and lab.board()[first]["snapshot"]
    assert lab.active("Developer")["card"] == second
    assert lab.active("Developer")["config"]["harness"] == "copilot"
    assert lab.engine.now(lab.project, "intake")


@pytest.mark.parametrize("outcome", ["failed", "invalid", "ready"])
def test_supervised_codex_usage_excludes_history_and_replays(tmp_path, monkeypatch, outcome):
    lab = Lab(tmp_path)
    lab.create()
    run = lab.engine.reserve_next(lab.project)
    apps = Mock()
    apps.grants.return_value = {"demo/project": "fixture"}
    reply = "bad" if outcome == "invalid" else json.dumps(dict(request=run["request"], status="ready"))

    def report(turn, total, **last):
        usage = dict(total=dict(totalTokens=total), last=last)
        params = dict(threadId="thread", turnId=turn, tokenUsage=usage)
        return dict(method="thread/tokenUsage/updated", params=params)

    first = report("new", 1020, inputTokens=12, outputTokens=4, totalTokens=20)
    turn = dict(id="new", status="failed" if outcome == "failed" else "completed")
    events = [
        report("direct", 1000, totalTokens=500),
        report("new", 1000, totalTokens=500),
        first,
        report("new", 1048, inputTokens=24, outputTokens=4),
        first,
        dict(method="item/completed", params=dict(item=dict(type="agentMessage", text=reply))),
        dict(method="turn/completed", params=dict(turn=turn)),
    ]
    answer = codex.Client.answer
    client = Mock(pending=deque(events))
    client.thread.return_value = dict(
        thread=dict(id="thread"),
        model="test",
        sandbox=codex.TURN_ACCESS["sandboxPolicy"],
        approvalPolicy="never",
    )
    client.rpc.return_value = dict(turn=turn)
    client.answer = lambda *args: answer(client, *args)
    monkeypatch.setattr(codex, "Client", lambda *_: client)
    monkeypatch.setattr(codex, "_models", lambda *_: {"test": []})
    monkeypatch.setattr(codex, "subprocess", Mock())
    monkeypatch.setattr(codex, "shutdown", lambda *_: None)
    runtime.supervise(lab.store, run["id"], apps=apps, prepare=lambda *_: (tmp_path, {}, []))
    assert lab.engine.collect(run["request"])
    with lab.store.transaction(read=True) as tx:
        saved = tx.run(run["id"])
    assert saved["state"] == ("finished" if outcome == "ready" else "failed")
    assert ("validation" in saved["metrics"]) == (outcome == "invalid")
    if outcome == "failed":
        assert "Codex did not complete" in saved["message"]
    assert saved["metrics"]["tokens"] == 48
    assert saved["metrics"]["token_status"] == "complete"


@pytest.mark.parametrize("reply, status", [(False, "complete"), (True, "partial")])
def test_codex_duplicate_notifications_do_not_establish_a_second_call(reply, status):
    def completed(kind):
        return dict(method="item/completed", params=dict(item=dict(type=kind, text="done")))

    update = dict(
        method="thread/tokenUsage/updated",
        params=dict(
            threadId="thread",
            turnId="turn",
            tokenUsage=dict(total=dict(totalTokens=4), last=dict(totalTokens=4)),
        ),
    )
    # Two tools may belong to a single model response. Only the subsequent
    # answer needs a fresh report, even when interrupted before turn/completed.
    events = [completed("commandExecution"), completed("mcpToolCall"), update, update]
    if reply:
        events.extend([completed("agentMessage"), update])
    client = Mock(pending=deque(events))
    client.receive.side_effect = codex.Error("interrupted")
    metrics = {}
    with pytest.raises(codex.Error, match="interrupted"):
        codex.Client.answer(client, "thread", "turn", 0, metrics)
    assert metrics == dict(tokens=4, token_status=status)
