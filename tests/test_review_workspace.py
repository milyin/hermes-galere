"""Approval requires a clean card across every Worker, including after a retry."""

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from galere import runtime, workspace
from galere.scheduler import complete
from galere.store import Error, encode

from .fake import ISSUE, PR, Lab
from .test_cards import change
from .test_codex import repo
from .test_manager import intake
from .test_planning import PLAN, REVIEW, candidate
from .test_restart import git
from .test_steps import defaults, rename_choice


@pytest.mark.parametrize(
    "case",
    [
        "clean",
        "measurements",
        "staged",
        "unstaged",
        "untracked",
        "case-variant",
        "late",
        "ignored",
        "hidden",
        "ahead",
        "inactive",
        "stash",
        "local-tag",
        "detached",
        "deleted",
        "wrong-branch",
        "published-ancestor",
        "offline",
        "wrong-origin",
        "root",
        "tmp",
        "link",
        "metadata",
    ],
)
def test_review_checks_whole_card_and_preserves_work(tmp_path, monkeypatch, case):
    volume = tmp_path / "volume"
    volume.mkdir()
    names = ["demo/one", "demo/two"]
    origins = {name: repo(tmp_path / name.split("/")[1]) for name in names}
    monkeypatch.setattr(workspace, "repository", origins.__getitem__)
    lab = Lab(
        tmp_path / "store",
        project_scratch_directory=str(volume),
        resources=[dict(type="github_repository", name=name) for name in names],
    )
    card = lab.create()
    # Use the supervisor with real Git and two installation grants, but no external service.
    apps = SimpleNamespace(grants=lambda *_: {name: "fixture-" + name for name in names})
    lab.engine.apps = apps

    def prepare(store, run, access):
        return workspace.prepare(store, run, access, remote=origins.__getitem__)

    def turn(store, run, checkout, *args):
        status = "ready" if run["worker"] == "Developer" else "accept"
        if case == "measurements" and status == "accept":
            selection = workspace.directory(store, run) / workspace.evidence_name(run)
            selection.mkdir()
            for item in (folder / ".tmp").iterdir():
                item.rename(selection / item.name)
        if case == "offline" and status == "accept":
            (tmp_path / "two").rename(tmp_path / "unavailable")
        return encode(dict(request=run["request"], status=status))

    def invoke():
        run = lab.engine.reserve_next(lab.project)
        runtime.supervise(lab.store, run["id"], apps=apps, prepare=prepare)
        if case == "late" and run["worker"] == "Reviewer" and run["purpose"] != "resend":
            (folder / ".tmp" / "late").write_text("keep")
        assert lab.engine.collect(run["request"])
        return run

    monkeypatch.setattr(runtime, "worker_turn", turn)
    dev = invoke()
    folder = workspace.directory(lab.store, dev)
    change(lab, lambda c: c.update(project_scratch_directory=""))
    assert folder.parent == volume / "cards" / card
    work = folder / "demo--two"
    git(work, "switch", "-c", "feature")
    (work / ".gitignore").write_text("build/\n")
    source = work / "file"
    source.write_text("published")
    git(work, "add", ".")
    git(work, "commit", "-m", "Published")
    git(work, "push", "origin", "feature")
    if case in {"staged", "unstaged", "hidden"}:
        if case == "hidden":
            git(work, "update-index", "--assume-unchanged", "file")
        source.write_text("unpublished")
        if case == "staged":
            git(work, "add", "file")
    elif case == "case-variant":
        extra = work / "FILE"
        if extra.exists():
            pytest.skip("Case-sensitive filesystem required")
        git(work, "config", "core.ignoreCase", "true")
        extra.write_text("keep")
    elif case == "untracked":
        (work / "draft").touch()
    elif case == "ignored":
        (work / "build").mkdir()
        (work / "build" / "output").touch()
    elif case == "stash":
        source.write_text("unpublished")
        git(work, "stash", "push")
    elif case == "local-tag":
        git(work, "switch", "--detach")
        git(work, "commit", "--allow-empty", "-m", "Unpublished")
        git(work, "tag", "local")
        git(work, "switch", "feature")
    elif case in {"ahead", "inactive", "detached"}:
        if case == "detached":
            git(work, "switch", "--detach")
        git(work, "commit", "--allow-empty", "-m", "Unpublished")
        if case == "inactive":
            git(work, "switch", "main")
    elif case == "deleted":
        git(origins[names[1]], "branch", "-D", "feature")
    elif case == "wrong-branch":
        git(work, "branch", "-m", "unpublished")
    elif case == "published-ancestor":
        git(work, "branch", "older")
        git(work, "commit", "--allow-empty", "-m", "Also published")
        git(work, "push", "origin", "feature")
    elif case == "wrong-origin":
        git(work, "remote", "set-url", "origin", origins[names[0]])
    elif case == "root":
        (folder.parent / "notes").touch()
    elif case == "tmp":
        (folder / ".tmp" / "output").touch()
    elif case == "measurements":
        samples = {
            "timings.csv": b"42,0.301\n" * 1404,
            "allocations.csv": b"256\n" * 78,
            "notes": b"earlier benchmark",
            "raw": bytes(range(256)),
        }
        for name, data in samples.items():
            (folder / ".tmp" / name).write_bytes(data)
    elif case == "link":
        (folder / "link").symlink_to(tmp_path, target_is_directory=True)
    elif case == "metadata":
        (work / ".git").rename(tmp_path / "saved")
        (work / ".git").symlink_to(tmp_path / "saved", target_is_directory=True)
    else:
        git(work, "switch", "--detach")
        (work / ".git" / "local-note").touch()

    def state():
        return (
            source.read_bytes() if source.exists() else None,
            git(work, "show-ref"),
            git(work, "status", "--porcelain", "--ignored"),
        )

    before = state()
    review = invoke()
    assert state() == before
    row = lab.board()[card]
    if case == "measurements":
        assert row["phase"] == "approval"
        for project_id in ("", lab.project):
            stats = lab.service.read("stats", dict(project=project_id))
            moves = [e for e in stats["timeline"] if e["kind"] == "status"]
            assert [e["details"]["result"] for e in moves] == ["ready", "accept"]
        assert not list((folder / ".tmp").iterdir())
        lab.operator("card.accept", card=card)
        lab.operator("card.close", card=card)
        workspace.clean(lab.store)
        assert not folder.parent.exists()
        with lab.store.transaction() as tx:
            for _ in range(500):
                tx.event("card.edit", lab.project, card=card)
        detail = lab.service.read("detail", {"card": card})
        assert not any(e["kind"] == "workspace.evidence" for e in detail["events"])
        [receipt] = detail["saved_evidence"]
        assert receipt["run"] == review["id"]
        info = receipt["details"]
        assert info["files"] == 4 and info["size"] == sum(map(len, samples.values()))
        assert str(volume) not in str(info) and "timings.csv" not in str(info)
        saved = volume / info["folder"]
        assert saved.parent == volume / "cards" and saved.stat().st_mode & 0o777 == 0o700
        assert {f.name: f.read_bytes() for f in saved.iterdir()} == samples
        return
    if case in {"clean", "published-ancestor"}:
        assert row["phase"] == "approval"
        return
    assert row["phase"] == "work" and row["node"] == "review" and row["purpose"] == "resend"
    assert row["reason"].startswith("/status") and str(tmp_path) not in row["reason"]
    if case in {"late", "case-variant"}:
        leftover = folder / ".tmp" / "late" if case == "late" else work / "FILE"
        assert leftover.read_text() == "keep" and source.read_text() == "published"
        leftover.unlink()
        retry = invoke()
        assert lab.board()[card]["phase"] == "approval"
    else:
        retry = lab.engine.reserve_next(lab.project)
    assert retry["session"] == review["session"] and retry["context"]["previous_error"] == row["reason"]


def test_renamed_review_retries_without_another_publication(tmp_path):
    cfg = defaults()
    rename_choice(cfg, "develop", "review", "accept", "passed")
    lab = Lab(tmp_path, **cfg)
    card = intake(lab)
    dev = lab.active("Developer")
    lab.forge.publish(dev)
    lab.act("Developer", links=dict(task=ISSUE, delivery=PR))
    review = lab.active("Reviewer")
    assert "Private review evidence for passed" in lab.trace[-1]["prompt"]
    assert workspace.evidence_name(review) in lab.trace[-1]["prompt"]
    lab.forge.report(review)
    scratch = workspace.directory(lab.store, dev)
    scratch.mkdir(parents=True)
    artifact = scratch / "evidence"
    artifact.write_text("keep")
    lab.act("Reviewer", "passed")
    assert artifact.read_text() == "keep"
    assert lab.active("Reviewer")["session"] == review["session"]
    assert "outside the card checkouts" in lab.trace[-1]["prompt"]
    with lab.store.transaction(read=True) as tx:
        assert (
            tx.one("SELECT details FROM events WHERE kind='result.invalid'")["details"]["field"] == "/status"
        )
        assert not tx.one("SELECT 1 FROM events WHERE kind='result.applied' AND run=?", review["id"])
    artifact.unlink()
    lab.act("Reviewer", "passed")
    assert lab.board()[card]["phase"] == "approval"


def test_umbrella_checks_scratch_before_saving_findings(tmp_path):
    lab, card, _, _ = candidate(tmp_path)
    review = lab.active("Reviewer")
    root = workspace.directory(lab.store, review).parent
    root.mkdir(parents=True)
    (root / "artifact").touch()
    selected = workspace.directory(lab.store, review) / workspace.evidence_name(review)
    selected.mkdir(parents=True)
    (selected / "timings").write_text("earlier results")
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
    assert lab.active("Reviewer")["purpose"] == "resend"
    with lab.store.transaction(read=True) as tx:
        assert not tx.option("review-" + card)
    [receipt] = lab.service.read("detail", {"card": card})["saved_evidence"]
    assert (root.parents[1] / receipt["details"]["folder"] / "timings").read_text() == "earlier results"
    (root / "artifact").unlink()
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
    assert lab.board()[card]["phase"] == "approval"


def test_unverified_completion_cannot_advance(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    lab.act("Developer")
    run = lab.active("Reviewer")
    selected = workspace.directory(lab.store, run) / workspace.evidence_name(run)
    selected.mkdir(parents=True)
    (selected / "notes").touch()
    raw = encode(dict(request=run["request"], status="accept"))
    complete(lab.store, run["request"], raw)
    lab.engine.collect(run["request"])
    assert (selected / "notes").exists()
    assert not lab.service.read("detail", {"card": card})["saved_evidence"]
    assert "Missing the publication receipt" in lab.board()[card]["reason"]
    assert lab.board()[card]["purpose"] == "resend"
    for project_id in ("", lab.project):
        stats = lab.service.read("stats", dict(project=project_id))
        (move,) = [e for e in stats["timeline"] if e["kind"] == "status"]
        assert move["details"]["result"] == "ready"


def intervening_worker(tmp_path, automatic=False):
    cfg = defaults()
    cfg["workers"]["Tester"] = {"role": "Custom", "prompt": "Run the benchmark."}
    cfg["steps"]["test"] = {
        "worker": "Tester",
        "prompt": "Test. {{choices}}",
        "choices": {"ready": {"prompt": "Tests passed."}, "revise": {"prompt": "Fix the delivery."}},
    }
    states = cfg["pipelines"]["develop"]["states"]
    states["review"]["on"]["accept"] = {"to": "test"}
    states["test"] = {"step": "test", "on": {"ready": {"to": "decision"}, "revise": {"to": "develop"}}}
    if automatic:
        states["test"]["on"]["ready"] = {"to": "check"}
        states["check"] = {
            "operation": "prerequisites",
            "on": {"satisfied": {"to": "decision"}, "pending": {"wait": "event"}},
        }
    lab = Lab(tmp_path, **cfg)
    card = lab.create()
    lab.engine.tick()
    findings = "Inspect the separate measurement {{choices}}."
    lab.act("Developer", reason=findings)
    assert lab.trace[-1]["prompt"].count(findings) == 1
    reviewer = lab.active("Reviewer")
    lab.act("Reviewer", "accept")
    return lab, card, reviewer, findings


@pytest.mark.parametrize("restart", [False, True])
def test_replacement_drops_pending_review_findings(tmp_path, restart):
    lab, card, reviewer, findings = intervening_worker(tmp_path)
    with lab.store.transaction(read=True) as tx:
        assert tx.run(reviewer["id"])["context"] == {}
        assert tx.option("review-findings-" + card) == dict(run=reviewer["id"], findings=findings)
    if restart:
        lab.operator("card.restart", card=card)
        lab.engine.reconcile()
        workspace.clean(lab.store)
    else:
        lab.reply(lab.active("Tester")["request"], "revise")
        lab.engine.reconcile()
    with lab.store.transaction(read=True) as tx:
        assert not tx.option("review-findings-" + card)
    lab.boot()
    lab.engine.tick()
    lab.act("Developer", reason="Replacement delivery")
    assert findings not in lab.trace[-1]["prompt"] and "Replacement delivery" in lab.trace[-1]["prompt"]
    lab.act("Reviewer", "accept")
    directory = workspace.directory(lab.store, lab.active("Tester"))
    directory.mkdir(exist_ok=True)
    (directory / "output").touch()
    lab.act("Tester")
    assert lab.active("Reviewer")["purpose"] == "resend"
    prompt = lab.trace[-1]["prompt"]
    assert prompt.count("Replacement delivery") == 1 and findings not in prompt


@pytest.mark.parametrize("automatic", [False, True])
def test_intervening_worker_returns_dirty_card_to_original_review(tmp_path, automatic):
    lab, card, reviewer, findings = intervening_worker(tmp_path, automatic)
    tester = lab.active("Tester")
    folder = workspace.directory(lab.store, tester)
    folder.mkdir()
    artifact = folder / "output"
    if automatic:
        # Later approval checks must never consume a selection for an old review.
        stale = workspace.directory(lab.store, reviewer) / workspace.evidence_name(reviewer)
        stale.mkdir(parents=True)
        artifact = stale / "output"
        lab.reply(tester["request"])
        lab.engine.reconcile()
        assert lab.board()[card]["node"] == "check"
        lab.boot()
    lab.t = 1040
    artifact.write_text("keep")
    if automatic:
        lab.engine.tick()
    else:
        lab.act("Tester")
    row = lab.board()[card]
    assert row["phase"] == "work" and row["node"] == "review"
    retry = lab.active("Reviewer")
    assert retry["purpose"] == "resend" and retry["session"] == reviewer["session"]
    assert "outside the card checkouts" in retry["context"]["previous_error"]
    prompt = lab.trace[-1]["prompt"]
    assert prompt.count(findings) == 1 and prompt.count("Files remain outside") == 1
    assert artifact.read_text() == "keep"
    assert not lab.service.read("detail", {"card": card})["saved_evidence"]
    lab.t = 1050
    artifact.unlink()
    lab.act("Reviewer", "accept")
    assert findings not in lab.trace[-1]["prompt"]
    lab.act("Tester")
    assert lab.board()[card]["phase"] == "approval"
    with lab.store.transaction(read=True) as tx:
        assert not tx.option("review-findings-" + card)
    for project_id in ("", lab.project):
        stats = lab.service.read(
            "stats", dict(project=project_id, start=lab.epoch + 1039, end=lab.epoch + 1041)
        )
        assert stats["lanes"][0]["node"] == "decision"
        (move,) = [e for e in stats["timeline"] if e["kind"] == "status"]
        assert move["card"] == card and move["at"] == lab.epoch + 1040
        assert move["initiator"] == "scheduler"
        assert move["details"] == dict(
            pipeline="develop",
            step="check" if automatic else "test",
            destination="develop",
            state="review",
            generation=1,
            **(dict(from_status="Prerequisites", to_status="Work") if automatic else {}),
        )


def test_saved_clean_receipt_does_not_survive_new_files(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    lab.act("Developer")
    reviewer = lab.active("Reviewer")
    raw = encode(dict(request=reviewer["request"], status="accept"))
    complete(lab.store, reviewer["request"], raw, metrics={"published": "review", "scratch_clean": True})
    lab.boot()
    folder = workspace.directory(lab.store, reviewer)
    folder.mkdir(parents=True)
    (folder / "new").touch()
    assert lab.engine.collect(reviewer["request"])
    assert lab.board()[card]["purpose"] == "resend"
    assert "outside the card checkouts" in lab.board()[card]["reason"]


def test_restart_during_scratch_check_waits_for_collection(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    lab.act("Developer")
    run = lab.active("Reviewer")
    lab.reply(run["request"], "accept")

    verify = workspace.verify_review

    def restart(*args):
        # The origin check runs outside SQLite, but the reply is already saved.
        with pytest.raises(Error, match="already saved"):
            lab.operator("card.restart", card=card)

        # A second collector finishes before the first check returns.
        monkeypatch.setattr(workspace, "verify_review", verify)
        assert lab.engine.collect(run["request"])
        assert lab.board()[card]["phase"] == "approval"
        lab.operator("card.restart", card=card)

    monkeypatch.setattr(workspace, "verify_review", restart)
    assert not lab.engine.collect(run["request"])
    row = lab.board()[card]
    assert row["generation"] == 2 and row["phase"] != "approval"
    with lab.store.transaction(read=True) as tx:
        assert tx.run(run["id"])["result"] == "accept"
        assert len(tx.all("SELECT 1 FROM events WHERE run=? AND kind='result.applied'", run["id"])) == 1


def evidence_review(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    lab.act("Developer")
    review = lab.active("Reviewer")
    selection = workspace.directory(lab.store, review) / workspace.evidence_name(review)
    selection.mkdir(parents=True)
    (selection / "measurements").write_text("keep")
    return lab, card, review, selection


@pytest.mark.parametrize(
    "case",
    [
        "symlink",
        "folder-link",
        "hardlink",
        "fifo",
        "directory",
        "git",
        "conflict",
        "other-worker",
        "old-request",
    ],
)
def test_unsafe_or_unselected_evidence_stays_in_place(tmp_path, case):
    lab, card, review, selection = evidence_review(tmp_path)
    other = tmp_path / "outside"
    other.write_text("untouched")
    entry = selection / "extra"
    if case == "symlink":
        entry.symlink_to(other)
    elif case == "folder-link":
        original = selection
        selection = selection.rename(tmp_path / "outside-folder")
        original.symlink_to(selection)
    elif case == "hardlink":
        entry.hardlink_to(other)
    elif case == "fifo":
        os.mkfifo(entry)
    elif case == "directory":
        entry.mkdir()
    elif case == "git":
        (selection / ".git").touch()
    elif case == "conflict":
        destination = selection.parents[2] / (card + ".evidence-" + review["request"])
        destination.mkdir()
        other = other.rename(destination / "existing")
    elif case == "other-worker":
        worker = selection.parents[1] / "Developer"
        worker.mkdir()
        selection = selection.rename(worker / selection.name)
    elif case == "old-request":
        selection = selection.rename(selection.with_name(".review-evidence-previous"))
    lab.act("Reviewer", "accept")
    assert lab.active("Reviewer")["purpose"] == "resend"
    assert not lab.service.read("detail", {"card": card})["saved_evidence"]
    assert (selection / "measurements").read_text() == "keep"
    assert other.read_text() == "untouched"
    assert str(tmp_path) not in lab.board()[card]["reason"]


def test_recover_evidence_receipt_after_interrupted_collection(tmp_path, monkeypatch):
    lab, card, review, selection = evidence_review(tmp_path)
    lab.reply(review["request"], "accept")
    rename = Path.rename

    def interrupt(path, target):
        rename(path, target)
        raise RuntimeError("interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", interrupt)
        with pytest.raises(RuntimeError, match="interrupted"):
            lab.engine.collect(review["request"])
    assert not selection.exists()
    lab.boot()
    assert lab.engine.collect(review["request"])
    assert not lab.engine.collect(review["request"])
    assert lab.board()[card]["phase"] == "approval"
    [receipt] = lab.service.read("detail", {"card": card})["saved_evidence"]
    assert (tmp_path / "work" / receipt["details"]["folder"] / "measurements").read_text() == "keep"


def test_failed_evidence_move_can_be_retried_without_loss(tmp_path, monkeypatch):
    lab, card, review, selection = evidence_review(tmp_path)

    def refuse(path, target):
        raise PermissionError(str(path))

    lab.reply(review["request"], "accept")
    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", refuse)
        assert lab.engine.collect(review["request"])
    assert not lab.service.read("detail", {"card": card})["saved_evidence"]
    assert (selection / "measurements").read_text() == "keep"
    lab.engine.tick()
    retry = lab.active("Reviewer")
    reason = retry["context"]["previous_error"]
    assert "Could not save review evidence" in reason and str(tmp_path) not in reason
    selection.rename(selection.with_name(workspace.evidence_name(retry)))
    lab.act("Reviewer", "accept")
    assert lab.board()[card]["phase"] == "approval"
    [receipt] = lab.service.read("detail", {"card": card})["saved_evidence"]
    assert receipt["run"] == retry["id"]
