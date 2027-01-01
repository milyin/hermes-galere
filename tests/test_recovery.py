import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path
from unittest.mock import Mock

import pytest

from galere import cards, codex, runtime, workspace
from galere.config import Project
from galere.github import InvalidAgreement, Unavailable
from galere.manager import Manager
from galere.projects import Projects
from galere.runtime import engine
from galere.scheduler import complete, slots
from galere.service import Service
from galere.store import Error, Store, encode

from .copilot_provider import install, share_package
from .fake import HEAD, ISSUE, PR, Lab, project
from .local_model import codex_home, endpoint
from .queue_fixture import REPO, Repo
from .test_codex import repo
from .test_conflict_approval import return_conflict
from .test_decisions import delivery_replay
from .test_decisions import route as route_decision
from .test_manager import agreement, deliver, intake
from .test_operations import status_marks
from .test_steps import defaults


def until(probe, *, seconds=25):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if result := probe():
            return result
        time.sleep(0.1)
    raise AssertionError("Process readiness timeout")


@pytest.mark.parametrize("harness", ["codex", "copilot"])
@pytest.mark.parametrize("interrupt", [None, "park", "restart"])
def test_independent_invocation(tmp_path, monkeypatch, interrupt, harness):
    if not shutil.which(harness):
        pytest.skip(f"Requires {harness}")
    s = Store(tmp_path / "store")
    # These process tests need a real dispatch even on a busy CI runner.
    # The admission tests exercise CPU refusal with a deterministic probe.
    Service(s).operator("settings", {"settings": {"cpu_percent": 0}})
    cfg = Project.parse(project())
    cfg["workers"]["Developer"]["harness"] = harness
    p = Projects(s).create(cfg, paused=False)
    card = Service(s).operator("card.create", dict(title="Recover", project=p, links={"task": "work:X"}))
    repo(tmp_path / "repo")
    folder = tmp_path / "bin"
    folder.mkdir()
    launcher = folder / "hermes"
    script = Path(__file__).with_name("process_fixture.py").resolve()
    # Use the invoking interpreter's import roots, without inheriting account variables.
    root = script.parents[1]
    modules = os.pathsep.join([str(root)] + [x for x in sys.path if x and Path(x).is_absolute()])
    launcher.write_text(
        "#!/bin/sh\nexport PYTHONPATH="
        + shlex.quote(modules)
        + "\nexec "
        + shlex.join([sys.executable, "-B", str(script), str(s.root)])
        + ' "$@"\n'
    )
    launcher.chmod(0o700)
    env = dict(
        PATH=str(folder) + ":" + os.environ["PATH"],
        HOME=str(tmp_path),
        CODEX_HOME=str(tmp_path / "codex"),
        TMPDIR=str(tmp_path),
    )
    if os.environ.get("GALERE_TEST_SYSTEMD") == "1":
        env.update({k: os.environ[k] for k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")})
    first = threading.Event()
    release = threading.Event()

    def respond(body):
        with s.transaction(read=True) as tx:
            r = tx.one("SELECT * FROM runs WHERE card=? AND handled=0", card)
        first.set()
        assert release.wait(25)
        return json.dumps(dict(status="ready", request=r["request"]))

    def saved():
        with s.transaction(read=True) as tx:
            return tx.one("SELECT * FROM completions")

    with endpoint(respond) as (port, calls):
        codex_home(tmp_path / "codex", port)
        if harness == "copilot":
            share_package(tmp_path)
            install(folder, port)
        subprocess.run([str(launcher), "dispatch"], env=env, cwd=tmp_path, check=True, timeout=15)
        try:
            assert first.wait(25), saved()
            replacement = Store(s.root)
            scheduler = engine(replacement)
            scheduler.reconcile()
            with replacement.transaction(read=True) as tx:
                r = tx.one("SELECT * FROM runs WHERE card=?", card)
                assert r["state"] == "running" and slots(tx, p) == 1
                assert tx.one("SELECT thread FROM sessions WHERE id=?", r["session"])["thread"]
                assert tx.one("SELECT count(*) AS n FROM runs")["n"] == 1
            if interrupt:
                work = workspace.directory(s, r)
                assert work.is_dir()
                Service(replacement).operator("card." + interrupt, dict(project=p, card=card))
                scheduler.reconcile()
                workspace.clean(replacement)
                assert scheduler.transport.owner(r) is None
                assert not work.exists()
                with replacement.transaction(read=True) as tx:
                    assert slots(tx, p) == 0 and tx.run(r["id"])["state"] == "cancelled"
                    assert bool(tx.one("SELECT thread FROM sessions WHERE id=?", r["session"])) == (
                        interrupt == "park"
                    )
                    row = tx.card(card)
                    assert (row["snapshot"] or row["selection"])["state"] == "develop"
                    assert row["generation"] == (2 if interrupt == "restart" else 1)
                    assert not tx.one("SELECT 1 FROM events WHERE kind='result.applied'")
                return
            del scheduler, replacement
        finally:
            release.set()
        reply = until(saved)
        assert not reply["error"]
        replacement = Store(s.root)
        scheduler = engine(replacement)
        scheduler.reconcile()
        scheduler.reconcile()
        with replacement.transaction(read=True) as tx:
            assert slots(tx, p) == 0
            assert tx.card(card)["snapshot"]["state"] == "review"
            assert len(tx.all("SELECT * FROM events WHERE kind='result.applied'")) == 1
            assert tx.run(r["id"])["finish"] == reply["finish"]
            assert len(calls) == 1


def reserved(store):
    p = Projects(store).create(project(), paused=False)
    Service(store).operator("card.create", dict(title="Recover", project=p, links={"task": "work:X"}))
    scheduler = engine(store)
    scheduler.probe = lambda: dict(available_mib=8192, disk_mib=32768, cpu_percent=1)
    run = scheduler.reserve_next(p)
    assert run, "Recovery fixture requires a reserved run"
    return run


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux kernel process identity")
def test_owner_survives_clock_step_and_detects_reuse(tmp_path):
    from galere.runs import claim
    from galere.runtime import Processes, owner_key

    store = Store(tmp_path)
    r = reserved(store)
    pid = os.getpid()
    # Simulate the kernel's wall-clock boot time changing between two checks.
    proc = Processes(store)
    r = claim(store, r["id"], pid, time.time() - 20000, owner_key=owner_key(pid))
    assert proc.observe(r) == "active"
    assert proc.owner(r).pid == pid
    assert proc.observe(dict(r, owner_key="other-boot/1")) == "lost"


def test_recovery_racing_claim_or_heartbeat(tmp_path):
    from galere.runs import claim, heartbeat
    from galere.scheduler import complete

    store = Store(tmp_path)
    r = reserved(store)
    started = claim(store, r["id"], 42, 0)
    assert not complete(store, r["request"], error="lost", observed=r)
    store.now = lambda: started["heartbeat"] + 1
    assert heartbeat(store, r["id"])
    assert not complete(store, r["request"], error="lost", observed=started)
    with store.transaction(read=True) as tx:
        assert not tx.one("SELECT 1 FROM completions")
        assert tx.run(r["id"])["state"] == "running"


def test_late_claim_after_lost_reservation(tmp_path):
    from galere.runs import claim
    from galere.scheduler import complete

    store = Store(tmp_path)
    r = reserved(store)
    assert complete(store, r["request"], error="lost", observed=r)
    assert claim(store, r["id"], 42, 0) is None


@pytest.mark.parametrize("version", [1, 2, 3, 4])
def test_unsupported_store_is_left_intact(tmp_path, version):
    import sqlite3

    store = Store(tmp_path)
    run = reserved(store)
    with sqlite3.connect(store.path) as conn:
        conn.execute(f"PRAGMA user_version={version}")
    with pytest.raises(Error, match="Unsupported"):
        Store(tmp_path)
    with store.transaction(read=True) as tx:
        assert tx.one("PRAGMA user_version")["user_version"] == version
        assert tx.run(run["id"]) == run


PUSH = "b" * 40
LINKS = dict(task=ISSUE, delivery=PR)


def rejected_rework(lab, monkeypatch, *, unavailable=False):
    lab.epoch = 1000
    card = intake(lab)
    lab.forge.publish(lab.active("Developer"))
    lab.act("Developer", links=LINKS)
    lab.forge.report(lab.active("Reviewer"))
    lab.reply(lab.active("Reviewer")["request"], "decline", reason="Fix the release build.")
    lab.engine.reconcile()
    run = lab.engine.reserve_next(lab.project)
    assert run["worker"] == "Developer"

    lab.forge.pulls[PR]["head"]["sha"] = PUSH
    failure = dict(message="Sensitive server output", codexErrorInfo="misalignmentPolicyViolation")
    turn = dict(id="turn", status="failed", error=failure)
    usage = dict(total=dict(totalTokens=1048), last=dict(inputTokens=40, outputTokens=8, totalTokens=48))
    params = dict(threadId="thread", turnId="turn", tokenUsage=usage)
    update = dict(method="thread/tokenUsage/updated", params=params)
    events = [update, update, dict(method="turn/completed", params=dict(turn=turn))]
    client = Mock(pending=deque(events))
    client.thread.return_value = dict(
        thread=dict(id="thread"),
        model="test",
        sandbox=codex.TURN_ACCESS["sandboxPolicy"],
        approvalPolicy="never",
    )
    client.rpc.return_value = dict(turn=turn)
    answer = codex.Client.answer

    def reject(*args):
        lab.t += 10
        return answer(client, *args)

    client.answer = reject
    apps = Mock()
    apps.grants.return_value = {"demo/project": "fixture"}
    monkeypatch.setattr(runtime, "GitHub", lambda *_: lab.forge)
    with monkeypatch.context() as scripted:
        if unavailable:
            # The supervisor first checks draft state, then compares heads after rejection.
            scripted.setattr(
                lab.forge,
                "pull_record",
                Mock(side_effect=[lab.forge.pull(PR), Unavailable("private failure")]),
            )
        scripted.setattr(codex, "Client", lambda *_: client)
        scripted.setattr(codex, "_models", lambda *_: {"test": ["high"]})
        scripted.setattr(codex, "subprocess", Mock())
        scripted.setattr(codex, "shutdown", lambda *_: None)
        runtime.supervise(lab.store, run["id"], apps=apps, prepare=lambda *_: (lab.path, {}, []))
    lab.boot()
    for _ in range(3):
        lab.engine.tick()
    assert not lab.pending
    row = lab.board()[card]
    assert row["phase"] == "stalled" and row["node"] == "develop"
    assert row["failures"] == 0 and row["purpose"] == "task" and row["links"] == LINKS
    assert "Developer handoff" in row["reason"] and "independent review" in row["reason"]
    with lab.store.transaction(read=True) as tx:
        saved = tx.run(run["id"])
        assert saved["state"] == "failed" and saved["result"] is None
        assert saved["metrics"]["provider_rejection"] == "misalignmentPolicyViolation"
        assert (saved["metrics"]["input"], saved["metrics"]["output"]) == (40, 8)
        assert saved["metrics"]["tokens"] == 48 and saved["metrics"]["token_status"] == "complete"
        (stall,) = tx.all("SELECT * FROM events WHERE kind='pipeline.stalled' AND card=?", card)
        assert stall["run"] == run["id"] and stall["at"] == saved["finish"] == 1010
        assert stall["details"]["cause"] == "Provider rejection"
        assert "published" not in saved["metrics"] and "delivery_heads" not in saved["metrics"]
        assert not tx.one("SELECT 1 FROM events WHERE kind='result.retry' AND card=?", card)
        (post,) = tx.all(
            """SELECT body,mentions FROM forum_posts p JOIN forum_topics t ON t.id=p.topic
               WHERE t.run=?""",
            run["id"],
        )
        assert post["mentions"] == ["Operator"] and post["body"] == row["reason"]
        assert "Sensitive" not in str(saved) + post["body"]
    return card


@pytest.mark.parametrize("restart", [False, True])
def test_recover_pushed_head_through_new_handoff_review_and_approval(tmp_path, monkeypatch, restart):
    lab = Lab(tmp_path)
    card = rejected_rework(lab, monkeypatch)
    reason = lab.board()[card]["reason"]
    assert all(value in reason for value in (PR, HEAD, PUSH))
    for action in ("repair", "retry"):
        with lab.store.transaction("Technician") as tx, pytest.raises(Error, match="operator"):
            cards.command(tx, lab.project, card, action)
    if restart:
        lab.operator("card.restart", card=card, step="develop")
        workspace.clean(lab.store)
    else:
        lab.t += 10
        lab.operator("card.retry", card=card)
        for scope in ({}, {"project": lab.project}):
            stats = lab.service.read("stats", scope)
            assert sum(r["tokens"] or 0 for r in stats["usage"]) == 48
            changes = [r for r in status_marks(stats) if r["event"] in {"pipeline.stalled", "card.retry"}]
            assert [(r["event"], r["at"]) for r in changes] == [
                ("pipeline.stalled", 1010),
                ("card.retry", 1020),
            ]
    lab.engine.tick()
    developer = lab.active("Developer")
    assert developer["purpose"] == "task"
    assert developer["context"]["recovery"] == {PR: dict(recorded=HEAD, observed=PUSH)}
    assert "provider rejection" in lab.trace[-1]["prompt"]
    assert "delivery_heads" in lab.trace[-1]["prompt"]
    if not restart:
        assert "Fix the release build." in lab.trace[-1]["prompt"]
    lab.forge.pulls[PR]["body"] += "\nTested " + PUSH
    lab.act("Developer", links=LINKS, delivery_heads={PR: PUSH})
    with lab.store.transaction(read=True) as tx:
        assert tx.run(developer["id"])["metrics"]["delivery_heads"] == {PR: PUSH}
    assert lab.active("Reviewer")["context"]["fresh_review"]
    lab.act("Reviewer", "accept")
    review = lab.active("Reviewer")
    assert "signed Reviewer" in review["context"]["previous_error"]
    pull = lab.forge.pulls[PR]
    pull["head"]["sha"] = "c" * 40
    lab.forge.report(review, head="c" * 40)
    lab.act("Reviewer", "accept")
    review = lab.active("Reviewer")
    assert "The recovered PR changed." in review["context"]["previous_error"]
    pull["head"]["sha"] = PUSH
    lab.forge.report(review, head=PUSH)
    lab.act("Reviewer", "accept")
    assert lab.board()[card]["phase"] == "approval"
    pull["head"]["sha"] = "c" * 40
    lab.forge.approve(head="c" * 40)
    with pytest.raises(InvalidAgreement, match="The recovered PR changed"):
        lab.tool("confirm", card=card)
    assert_moved_recovery_uses_reserved_manager_guidance(lab, card, monkeypatch)
    pull["head"]["sha"] = PUSH
    lab.forge.approve(head=PUSH)
    assert lab.tool("confirm", card=card)["pulls"][PR]["head"] == PUSH
    Manager(lab.store, lab.project, lab.forge).preflight(lab.board()[card])


def assert_moved_recovery_uses_reserved_manager_guidance(lab, card, monkeypatch):
    from galere import channel

    from .test_cards import change
    from .test_forum import registered_error

    def save(wording):
        change(lab, lambda cfg: cfg["prompt_templates"].update(github_review_again=wording))

    save("Saved recovery guidance.")
    error = registered_error(lab, lab.profile)
    for wording in ("Saved recovery guidance.", "Next recovery guidance."):
        topic = lab.operator("forum.create", body="@GitHubManager verify the recovered head. " + wording)
        lab.engine.deliver_forum(topic)
        run = lab.active("GitHubManager")
        if wording.startswith("Saved"):
            save("Next recovery guidance.")
        start = len(lab.trace)
        with monkeypatch.context() as invocation:
            invocation.setenv("GALERE_STAFF_RUN", run["id"])
            invocation.setattr(lab.service, "github", None)
            manager = Manager(lab.store, lab.project, lab.forge)
            with channel.serve(lab.store, run, manager):
                assert error("confirm", card=card) == f"The recovered PR changed. {wording}"
        row = lab.board()[card]
        assert row["phase"] == "approval" and not row["acceptance"]
        assert lab.forge.issues[ISSUE]["state"] == "open"
        assert not any(event["operation"] == "github.writes" for event in lab.trace[start:])
        lab.act("GitHubManager")


def test_rejection_survives_github_outage_and_review_only_restart(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    card = rejected_rework(lab, monkeypatch, unavailable=True)
    assert "comparison unavailable" in lab.board()[card]["reason"]
    with pytest.raises(Error, match="new Developer handoff"):
        lab.operator("card.restart", card=card, step="review")
    assert lab.board()[card]["phase"] == "stalled"
    lab.operator("card.retry", card=card)
    lab.engine.tick()
    assert lab.active("Developer")["context"]["recovery"] == {}


def conflicting_head(lab, tmp_path, monkeypatch):
    pull = lab.forge.pulls[PR]
    origin = Repo(tmp_path / "origin", conflict="src.txt")
    monkeypatch.setattr(workspace, "repository", lambda _: origin.url)
    lab.forge.grants = {REPO: "fixture"}
    pull["base"]["sha"] = lab.forge.targets[REPO] = origin.tip()
    pull["head"]["sha"] = origin.head
    pull["body"] += "\nTested " + origin.head
    return origin.head


@pytest.mark.parametrize("moved", [True, False])
@pytest.mark.parametrize("conflict", [True, False])
def test_deferred_recovery_cannot_attest_to_a_later_push(tmp_path, monkeypatch, moved, conflict):
    lab = Lab(tmp_path)
    card = rejected_rework(lab, monkeypatch)
    lab.operator("card.retry", card=card)
    pull = lab.forge.pulls[PR]
    if conflict:
        # Git discovers a second conflict after the recovery review, before approval.
        head = conflicting_head(lab, tmp_path, monkeypatch)
        lab.engine.tick()
        lab.act("Developer", links=LINKS, delivery_heads={PR: head})
        lab.forge.report(lab.active("Reviewer"), head=head)
        pull["mergeable"] = False
        lab.reply(lab.active("Reviewer")["request"], "accept")
        lab.engine.reconcile()
        assert "src.txt" in lab.board()[card]["reason"]
        pull["mergeable"] = True
        pull["head"]["sha"] = PUSH
    turn = lab.engine.reserve_next(lab.project)
    assert "recovery" in turn["context"]
    apps = Mock()
    apps.grants.return_value = {"demo/project": "fixture"}

    def execute(store, run, *_):
        runtime.runs.identify(store, run, "test")
        outage.setattr(lab.forge, "pull", Mock(side_effect=Unavailable("offline")))
        pull["body"] += "\nTested " + PUSH
        reply = dict(request=run["request"], status="ready", links=LINKS, delivery_heads={PR: PUSH})
        return encode(reply)

    def launch(run):
        runtime.supervise(lab.store, run["id"], apps=apps, prepare=lambda *_: None)

    worker = Mock(side_effect=execute)
    monkeypatch.setattr(codex, "execute", worker)
    with monkeypatch.context() as outage:
        outage.setattr(runtime.time, "sleep", lambda _: None)
        launch(turn)
    assert lab.board()[card]["run_state"] == "verifying"
    lab.boot()
    lab.t += 3600
    if moved:
        pull["head"]["sha"] = "c" * 40
    with monkeypatch.context() as resume:
        resume.setattr(lab, "start", launch)
        lab.engine.reconcile()
    lab.engine.tick()
    worker.assert_called_once()
    with lab.store.transaction(read=True) as tx:
        saved = tx.run(turn["id"])
        if moved:
            assert "delivery_heads" not in saved["metrics"]
            retry = lab.active("Developer")
            assert retry["purpose"] == "resend"
            assert "new Developer handoff" in retry["context"]["previous_error"]
            assert not lab.board()[card]["acceptance"]
            return
        assert saved["metrics"]["delivery_heads"] == {PR: PUSH}
    lab.forge.report(lab.active("Reviewer"), head=PUSH)
    lab.act("Reviewer", "accept")
    lab.forge.approve(head=PUSH)
    assert lab.tool("confirm", card=card)["pulls"][PR]["head"] == PUSH


def test_draft_correction_preserves_recovery_until_independent_review(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    card = rejected_rework(lab, monkeypatch)
    pull = lab.forge.pulls[PR]
    pull["body"] = f"Tested {PUSH}\n{pull['body']}"
    pull["draft"] = False
    lab.operator("card.retry", card=card)
    lab.engine.tick()
    lab.act("Developer", links=LINKS, delivery_heads={PR: PUSH})
    assert "gh pr ready URL --undo" in lab.trace[-1]["prompt"]
    assert "recovery" in lab.active("Developer")["context"]

    pull["draft"] = True
    lab.act("Developer", links=LINKS)
    assert "/delivery_heads" in lab.active("Developer")["context"]["previous_error"]
    lab.act("Developer", links=LINKS, delivery_heads={PR: PUSH})
    lab.reconcile_sources()
    assert pull["draft"] and lab.active("Reviewer")["context"]["fresh_review"]
    lab.forge.report(lab.active("Reviewer"), head=PUSH)
    lab.act("Reviewer", "accept")
    assert not pull["draft"] and lab.board()[card]["phase"] == "approval"
    lab.forge.approve(head=PUSH)
    replay = delivery_replay(lab)
    assert route_decision(replay) == "confirm"
    row = lab.board()[card]
    assert row["acceptance"]["pulls"][PR]["head"] == PUSH
    replay.manager.preflight(row)


def test_recovery_requires_exact_attestation_and_signed_revision(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    card = rejected_rework(lab, monkeypatch)
    lab.operator("card.retry", card=card)
    lab.engine.tick()
    developer = lab.active("Developer")
    manager = Manager(lab.store, lab.project, lab.forge)
    reply = dict(request=developer["request"], status="ready", links=LINKS)

    def verify(**fields):
        return runtime.verify_worker(manager, developer, encode({**reply, **fields}))

    with pytest.raises(Error, match="/delivery_heads"):
        verify()
    with pytest.raises(Error, match="/delivery_heads"):
        verify(delivery_heads={PR: PUSH[:7]})
    with pytest.raises(Error, match="signed Developer"):
        verify(delivery_heads={PR: PUSH})
    lab.forge.pulls[PR]["body"] += "\nTested " + PUSH
    other = PR + "1"
    lab.forge.publish(developer, url=other)
    lab.forge.pulls[other]["body"] += "\nTested " + HEAD
    links = {**LINKS, "delivery-2": other}
    heads = {PR: PUSH, other: HEAD}
    with pytest.raises(Error, match="only those PRs"):
        verify(delivery_heads=heads)
    with pytest.raises(Error, match="every delivered PR"):
        verify(links=links, delivery_heads={PR: PUSH})
    assert verify(links=links, delivery_heads=heads)["delivery_heads"] == heads
    lab.forge.pulls[other]["head"] = None
    with pytest.raises(Error, match="new Developer handoff"):
        verify(links=links, delivery_heads=heads)


def test_compare_only_current_links_with_verified_delivery_heads(tmp_path):
    lab = Lab(tmp_path)
    intake(lab)
    lab.forge.publish(lab.active("Developer"))
    other = PR + "1"
    lab.forge.publish(lab.active("Developer"), url=other)
    lab.act("Developer", links={**LINKS, "delivery-2": other})
    lab.act("Reviewer", "decline", reason="Please revise.")
    run = lab.active("Developer")
    manager = Manager(lab.store, lab.project, lab.forge)
    run["context"]["links"].update(feedback=PR + "9#issuecomment-1")
    assert manager.changed_heads(run, lambda: None) == {}
    for pull in lab.forge.pulls.values():
        pull["head"]["sha"] = PUSH
    lab.forge.pulls[other]["body"] = ISSUE + "9"
    assert manager.changed_heads(run, lambda: None) == {PR: dict(recorded=HEAD, observed=PUSH)}
    assert manager.changed_heads(dict(run, generation=2), lambda: None) == {}
    lab.forge.pulls[PR]["state"] = "closed"
    assert manager.changed_heads(run, lambda: None) == {}


@pytest.mark.parametrize("route", ["review", "restart", "conflict"])
def test_rejected_conflict_rework_requires_fresh_review_and_consent(tmp_path, monkeypatch, route):
    with_review = route == "review"
    cfg = defaults()
    if not with_review:
        states = cfg["pipelines"]["develop"]["states"]
        del states["review"]
        states["develop"]["on"]["ready"] = {"to": "decision"}
    lab = Lab(tmp_path, **cfg)
    if with_review:
        card = deliver(lab)
    else:
        card = intake(lab)
        lab.forge.publish(lab.active("Developer"))
        lab.act("Developer", links=LINKS)
    agreement(lab, card)
    return_conflict(lab)
    request = lab.active("Developer")["request"]
    lab.pending.pop(request)
    complete(lab.store, request, error="Rejected", metrics=dict(provider_rejection="policy"))
    lab.engine.tick()
    lab.operator("card.retry", card=card)
    lab.engine.tick()
    pull = lab.forge.pulls[PR]
    if route == "conflict":
        head = conflicting_head(lab, tmp_path, monkeypatch)
    else:
        head = pull["head"]["sha"] = PUSH
        pull["body"] += "\nTested " + head
    if route == "restart":
        pull["draft"] = True
    lab.act("Developer", links=LINKS, delivery_heads={PR: head})
    if route == "restart":
        lab.reconcile_sources()
        assert pull["draft"]
    if not with_review:
        lab.forge.approve(head=head)
        with pytest.raises(InvalidAgreement, match="independent review"):
            lab.tool("confirm", card=card)
        if route == "restart":
            lab.operator("card.restart", card=card, step="develop")
            workspace.clean(lab.store)
        else:
            pull["mergeable"] = False
            lab.reconcile_sources()
            assert "src.txt" in lab.board()[card]["reason"]
            pull["mergeable"] = True
            pull["head"]["sha"] = PUSH
            pull["body"] += "\nTested " + PUSH
        lab.boot()
        lab.engine.tick()
        lab.act("Developer", links=LINKS)
        assert "/delivery_heads" in lab.active("Developer")["context"]["previous_error"]
        lab.act("Developer", links=LINKS, delivery_heads={PR: PUSH})
        lab.forge.approve(head=PUSH)
        with pytest.raises(InvalidAgreement, match="independent review"):
            lab.tool("confirm", card=card)
        return
    review = lab.active("Reviewer")
    assert "conflict" not in review["context"]
    lab.forge.report(review, head=PUSH)
    lab.act("Reviewer", "accept")
    assert lab.board()[card]["phase"] == "approval"
    with pytest.raises(InvalidAgreement):
        lab.tool("confirm", card=card)
    lab.forge.approve(head=PUSH)
    assert lab.tool("confirm", card=card)["pulls"][PR]["head"] == PUSH
    # A later queue conflict follows the ordinary approval rules again.
    lab.engine.tick()
    return_conflict(lab)
    assert "recovery" not in lab.active("Developer")["context"]
