"""Approval requires a clean card across every Worker, including after a retry."""

from types import SimpleNamespace

import pytest

from galere import runtime, workspace
from galere.scheduler import complete
from galere.store import encode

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
    lab = Lab(tmp_path / "store", workspace_root=str(volume), repositories=[dict(name=n) for n in names])
    card = lab.create()
    # Use the supervisor with real Git and two installation grants, but no external service.
    apps = SimpleNamespace(grants=lambda *_: {name: "fixture-" + name for name in names})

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
        assert lab.engine.collect(run["request"])
        return run

    monkeypatch.setattr(runtime, "worker_turn", turn)
    dev = invoke()
    folder = workspace.directory(lab.store, dev)
    change(lab, lambda c: c.update(workspace_root=""))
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
    complete(lab.store, run["request"], raw, metrics={"published": "review"})
    lab.engine.collect(run["request"])
    assert "Missing verification" in lab.board()[card]["reason"]
    assert lab.board()[card]["purpose"] == "resend"
