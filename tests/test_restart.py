"""Card restart keeps local Git state even when the last push never happened."""

import os
import subprocess

import pytest

from galere import github, workspace

from .fake import Lab
from .test_cards import change
from .test_codex import repo


def git(folder, *args):
    return subprocess.run(
        ["git", *args],
        cwd=folder,
        env={"PATH": os.environ["PATH"], "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"},
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.mark.parametrize(
    "case", ["ahead", "local", "staged", "unstaged", "untracked", "offline", "published"]
)
def test_restart_checkout(tmp_path, case):
    lab = Lab(tmp_path / "store")
    card = lab.create()
    lab.engine.tick()
    run = lab.active("Developer")
    remote = repo(tmp_path / "remote")

    def checkout(worker):
        grants = {"demo/project": "fixture"}
        with github.cli_environment(grants, worker["config"]["identity"]) as access:
            folder, _, _ = workspace.prepare(lab.store, worker, access, remote=lambda _: remote)
        return folder / "demo--project"

    work = checkout(run)
    git(work, "switch", "-c", "feature")
    source = work / "feature.py"
    source.write_text("published")
    git(work, "add", source.name)
    git(work, "commit", "-m", "Published")
    git(work, "push", "-u", "origin", "feature")
    published = git(work, "rev-parse", "HEAD")
    if case == "local":
        git(work, "switch", "-c", "local")
    if case in {"ahead", "local", "staged", "unstaged"}:
        source.write_text("local")
        if case != "unstaged":
            git(work, "add", source.name)
        if case in {"ahead", "local"}:
            git(work, "commit", "-m", "Unpublished")
            if case == "local":
                git(work, "switch", "main")
    elif case == "untracked":
        (work / "new.py").write_text("new source")
    elif case == "offline":
        git(work, "remote", "set-url", "origin", str(tmp_path / "missing"))

    def state(folder):
        return [
            git(folder, *args)
            for args in (
                ("show-ref", "--heads"),
                ("reflog", "--all"),
                ("status", "--porcelain"),
                ("diff",),
                ("diff", "--cached"),
            )
        ]

    before = state(work)
    if case in {"ahead", "published"}:
        assert not before[2]
        assert git(work, "rev-list", "--count", "@{u}..HEAD") == ("1" if case == "ahead" else "0")
    lab.act("Developer", "blocked")
    lab.operator("card.restart", card=card)
    lab.boot()
    workspace.clean(lab.store)
    assert not work.exists()
    detail = lab.service.read("detail", {"card": card})
    assert not detail["cleanup_pending"] and not detail["sessions"]
    saved = work.parents[2] / (card + ".restart-1")
    messages = [e["details"]["message"] for e in detail["events"] if e["kind"] == "workspace.saved"]
    assert len(messages) == 1 and saved.name in messages[0] and "Developer (demo/project)" in messages[0]
    recovered = saved / "Developer" / work.name
    assert state(recovered) == before
    if case == "untracked":
        assert (recovered / "new.py").read_text() == "new source"
    assert git(remote, "rev-parse", "feature") == published
    assert not git(remote, "branch", "--list", "local")
    lab.engine.tick()
    fresh = lab.active("Developer")
    assert fresh["generation"] == 2 and fresh["session"] != run["session"]
    assert git(checkout(fresh), "rev-parse", "HEAD") == git(remote, "rev-parse", "main")
    assert state(recovered) == before


def test_restart_after_cancellation_and_interrupted_rename(tmp_path, monkeypatch):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    lab = Lab(tmp_path / "store", project_scratch_directory=str(first))
    card = lab.create()
    lab.engine.tick()
    folder = workspace.directory(lab.store, lab.active("Developer"))
    folder.mkdir(parents=True)
    change(lab, lambda cfg: cfg.update(project_scratch_directory=str(second)))
    lab.operator("card.restart", card=card)
    workspace.clean(lab.store)
    (folder / "late").write_text("last edit")
    lab.engine.reconcile()
    saved = first / "cards" / (card + ".restart-1")
    saved.mkdir()
    (saved / "existing").touch()
    workspace.clean(lab.store)
    assert (saved / "existing").exists() and (folder / "late").exists()
    assert lab.service.read("detail", {"card": card})["cleanup_pending"]
    saved.rename(first / "older")
    original = workspace._preserve

    def interrupt(*args):
        original(*args)
        raise OSError("interrupted after rename")

    with monkeypatch.context() as patch:
        patch.setattr(workspace, "_preserve", interrupt)
        workspace.clean(lab.store)
    assert not folder.exists() and (saved / "Developer/late").read_text() == "last edit"
    lab.boot()
    workspace.clean(lab.store)
    workspace.clean(lab.store)
    detail = lab.service.read("detail", {"card": card})
    assert not detail["cleanup_pending"]
    assert sum(e["kind"] == "workspace.saved" for e in detail["events"]) == 1
    lab.engine.tick()
    assert workspace.directory(lab.store, lab.active("Developer")).is_relative_to(second)


def test_repeated_restart_keeps_separate_workspaces_and_recovery_history(tmp_path):
    lab = Lab(
        tmp_path,
        resources=[
            dict(type="github_repository", name="demo/project"),
            dict(type="github_repository", name="demo/tools"),
        ],
    )
    card = lab.create()
    root = lab.store.root / "work/cards"
    for generation in (1, 3):
        for worker in ("Developer", "Reviewer"):
            for name in ("demo--project", "demo--tools"):
                checkout = root / card / worker / name
                checkout.mkdir(parents=True)
                (checkout / "edit").write_text(str(generation))
        lab.operator("card.restart", card=card)
        lab.operator("card.restart", card=card)
        workspace.clean(lab.store)

    with lab.store.transaction() as tx:
        for _ in range(500):
            tx.event("card.edit", lab.project, card=card)
    detail = lab.service.read("detail", {"card": card})
    assert not any(e["kind"] == "workspace.saved" for e in detail["events"])
    assert len(detail["saved_workspaces"]) == 2
    for generation, entry in zip((3, 1), detail["saved_workspaces"]):
        saved = root / f"{card}.restart-{generation}"
        assert saved.name in entry["message"]
        for worker in ("Developer", "Reviewer"):
            assert f"{worker} (demo/project, demo/tools)" in entry["message"]
            assert (saved / worker / "demo--tools/edit").read_text() == str(generation)
