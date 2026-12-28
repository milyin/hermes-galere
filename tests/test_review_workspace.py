"""Approval requires a clean card across every Worker, including after a retry."""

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
        if case == "offline" and status == "accept":
            (tmp_path / "two").rename(tmp_path / "unavailable")
        return encode(dict(request=run["request"], status=status)), {}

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
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
    assert lab.active("Reviewer")["purpose"] == "resend"
    with lab.store.transaction(read=True) as tx:
        assert not tx.option("review-" + card)
    (root / "artifact").unlink()
    lab.act("Reviewer", "accept", links=dict(task=ISSUE, plan=PLAN, report=REVIEW))
    assert lab.board()[card]["phase"] == "approval"


def test_unverified_completion_cannot_advance(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create()
    lab.engine.tick()
    lab.act("Developer")
    run = lab.active("Reviewer")
    raw = encode(dict(request=run["request"], status="accept"))
    complete(lab.store, run["request"], raw)
    lab.engine.collect(run["request"])
    assert "Missing the publication receipt" in lab.board()[card]["reason"]
    assert lab.board()[card]["purpose"] == "resend"
    for project_id in ("", lab.project):
        stats = lab.service.read("stats", dict(project=project_id))
        (move,) = [e for e in stats["timeline"] if e["kind"] == "status"]
        assert move["details"]["result"] == "ready"


@pytest.mark.parametrize("automatic", [False, True])
def test_intervening_worker_returns_dirty_card_to_original_review(tmp_path, automatic):
    cfg = defaults()
    cfg["workers"]["Tester"] = {"role": "Custom", "prompt": "Run the benchmark."}
    cfg["steps"]["test"] = {
        "worker": "Tester",
        "prompt": "Test. {{choices}}",
        "choices": {"ready": {"prompt": "Tests passed."}},
    }
    states = cfg["pipelines"]["develop"]["states"]
    states["review"]["on"]["accept"] = {"to": "test"}
    states["test"] = {"step": "test", "on": {"ready": {"to": "decision"}}}
    if automatic:
        states["test"]["on"]["ready"] = {"to": "check"}
        states["check"] = {
            "operation": "prerequisites",
            "on": {"satisfied": {"to": "decision"}, "pending": {"wait": "event"}},
        }
    lab = Lab(tmp_path, **cfg)
    card = lab.create()
    lab.engine.tick()
    lab.act("Developer")
    reviewer = lab.active("Reviewer")
    lab.act("Reviewer", "accept")
    tester = lab.active("Tester")
    folder = workspace.directory(lab.store, tester)
    folder.mkdir()
    artifact = folder / "output"
    if automatic:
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
    assert artifact.read_text() == "keep"
    lab.t = 1050
    artifact.unlink()
    lab.act("Reviewer", "accept")
    lab.act("Tester")
    assert lab.board()[card]["phase"] == "approval"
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
