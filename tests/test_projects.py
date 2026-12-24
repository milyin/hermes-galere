import os
import subprocess
from contextlib import nullcontext

import pytest

from galere import documents
from galere.config import InvalidFields
from galere.projects import History
from galere.store import Error

from .fake import Lab, project


def git(path, *args):
    env = {"PATH": os.environ["PATH"], "HOME": str(path), "GIT_CONFIG_NOSYSTEM": "1"}
    result = subprocess.run(
        [
            "git",
            "-c",
            "user.name=Tester",
            "-c",
            "user.email=test@example.org",
            "-c",
            "core.hooksPath=/dev/null",
            *args,
        ],
        cwd=path,
        env=env,
        capture_output=True,
        check=True,
        timeout=10,
        text=True,
    )
    return result.stdout.strip()


def config(lab):
    with lab.store.transaction(read=True) as tx:
        return tx.project(lab.project)


def setup(tmp_path):
    seed = tmp_path / "upstream"
    seed.mkdir()
    git(seed, "init", "-b", "main")
    (seed / "README.md").write_text("Private configuration\n")
    git(seed, "add", "README.md")
    git(seed, "commit", "-m", "Upstream defaults")
    remote = tmp_path / "origin.git"
    git(tmp_path, "clone", "--bare", str(seed), str(remote))
    git(seed, "remote", "add", "origin", str(remote))
    lab = Lab(tmp_path / "data", backup={"name": "demo/config"})
    lab.service.projects.remote = lambda cfg, backup: nullcontext((str(remote), {}))
    return lab, seed, remote


def upstream(seed, *, key="slots", value=7):
    files = {name: (seed / documents.file_name(name)).read_text() for name in documents.FILES}
    cfg = documents.parse(files)
    cfg[key] = value
    for name, text in documents.render(cfg, files).items():
        (seed / documents.file_name(name)).write_text(text)
    git(seed, "commit", "-am", "Upstream edit")
    git(seed, "push", "origin", "main")


def test_git_save_validation_concurrency_and_memory(tmp_path):
    lab = Lab(tmp_path)
    row = config(lab)
    local = History(lab.store, lab.project)
    assert row["revision"] == local.git("rev-parse", "HEAD")
    assert row["config"] == local.document()
    changed = {**row["config"], "instructions": "First override"}
    revision = lab.operator("configure", revision=row["revision"], config=changed)
    assert revision != row["revision"]
    with pytest.raises(Error, match="Reload"):
        lab.operator("configure", revision=row["revision"], config=row["config"])
    assert local.document() == changed
    lab.service.projects.remember(lab.project, "Developer", "Test with make.")
    lab.service.projects.remember(lab.project, "Developer", "Test with make.")
    assert local.memory("Developer") == "Test with make.\n" and local.memory("Reviewer") == ""
    assert len(local.git("log", "--oneline").splitlines()) == 3
    assert config(lab)["revision"] == revision
    other = lab.service.projects.create(project(name="Another"))
    assert not History(lab.store, other).memory("Developer")
    assert config(lab)["config"] == local.document()
    lab.operator("memory", worker="Developer", text="Edit notes.")
    assert local.memory("Developer") == "Edit notes."
    with pytest.raises(Error, match="Worker name"):
        lab.operator("memory", worker="../Developer", text="x")
    with pytest.raises(Error, match="256 KB"):
        lab.operator("memory", worker="Developer", text="x" * 256001)


@pytest.mark.parametrize(
    "secret", ["ghs_" + "abc" * 32, "-----BEGIN RSA PRIVATE KEY-----", "https://user:secret@example.net"]
)
def test_secrets_never_committed(tmp_path, secret):
    lab = Lab(tmp_path)
    row = config(lab)
    with pytest.raises(Error, match="credential"):
        lab.operator("configure", revision=row["revision"], config={**row["config"], "instructions": secret})
    with pytest.raises(Error, match="credential"):
        lab.operator("memory", worker="Developer", text=secret)
    assert History(lab.store, lab.project).git("status", "--short") == ""


def test_impossible_schedule_cannot_diverge_git_and_active_config(tmp_path):
    lab = Lab(tmp_path)
    row = config(lab)
    history = History(lab.store, lab.project)
    cfg = row["config"]
    timer = {"agent": "Reviewer", "cron": "0 0 31 2 *"}
    cfg["schedules"] = {"verify": timer}
    with pytest.raises(Error, match="reachable date"):
        lab.operator("configure", revision=row["revision"], config=cfg)
    assert history.git("rev-parse", "HEAD") == config(lab)["revision"] == row["revision"]
    assert history.document() == config(lab)["config"]
    timer["cron"] = "0 0 29 2 *"
    assert lab.operator("configure", revision=row["revision"], config=cfg) != row["revision"]
    assert history.document() == config(lab)["config"]


def test_malformed_codex_model_cannot_change_active_config(tmp_path):
    lab = Lab(tmp_path)
    row = config(lab)
    history = History(lab.store, lab.project)
    cfg = row["config"]
    reviewer = cfg["workers"]["Reviewer"]
    reviewer["model"] = "example-6..3-review"

    with pytest.raises(InvalidFields, match="consecutive dots") as error:
        lab.operator("configure", revision=row["revision"], config=cfg)
    assert set(error.value.fields) == {"workers.Reviewer.model"}
    assert reviewer["model"] not in str(error.value)
    assert history.git("rev-parse", "HEAD") == config(lab)["revision"] == row["revision"]
    assert history.document() == config(lab)["config"]

    for model in ("example-6.3-review", "custom..local-model", ""):
        reviewer["model"] = model
        current = config(lab)
        revision = lab.operator("configure", revision=current["revision"], config=cfg)
        assert revision != current["revision"]
        assert history.document() == config(lab)["config"] == cfg


def test_oversize_document_cannot_create_an_unrestorable_backup(tmp_path):
    lab = Lab(tmp_path)
    history = History(lab.store, lab.project)
    row = config(lab)
    cfg = row["config"]
    for i in range(32):
        cfg["workers"][f"Helper{i}"] = {"prompt": "界" * 25000}
    for action in ("create", "configure"):
        with pytest.raises(Error, match="2 MB"):
            lab.operator(action, config=cfg, revision=row["revision"])
    assert history.git("rev-parse", "HEAD") == row["revision"]
    assert list((lab.store.root / "projects").iterdir()) == [history.path.parent]


def test_remote_conflict_keeps_local_and_restores_backup(tmp_path):
    lab, seed, origin = setup(tmp_path)
    history = History(lab.store, lab.project)
    first_main = git(origin, "rev-parse", "main")
    lab.operator("memory", worker="Reviewer", text="Smoke test after deployment.")
    assert lab.operator("sync") == ""
    assert git(origin, "rev-parse", "main") == first_main
    assert git(origin, "rev-parse", "galere/active") == history.git("rev-parse", "HEAD")
    # The upstream project author adopts the initial version and publishes new defaults.
    git(seed, "pull", "--ff-only", "origin", "galere/active")
    upstream(seed)
    assert lab.operator("sync") == "" and config(lab)["config"]["slots"] == 7
    row = config(lab)
    lab.operator("configure", config={**row["config"], "slots": 4}, revision=row["revision"])
    before = history.git("rev-parse", "HEAD")
    upstream(seed, value=9)
    message = lab.operator("sync")
    assert "conflict" in message and config(lab)["config"]["slots"] == 4
    assert history.git("status", "--porcelain") == "" and history.git("rev-parse", "HEAD") == before
    assert git(origin, "rev-parse", "galere/active") == before
    assert lab.service.read("overview", {})["notices"][0]["kind"] == "configuration"
    lab.create()
    lab.engine.tick()
    assert lab.active("Developer")
    # The owner resolves the conflict upstream. The warning clears on sync.
    upstream(seed, value=4)
    assert lab.operator("sync") == "" and not lab.service.read("overview", {})["notices"]
    restored = lab.service.projects.restore(
        {"apps": config(lab)["config"]["apps"], "backup": {"name": "demo/config"}}
    )
    with lab.store.transaction(read=True) as tx:
        new = tx.project(restored)
        assert new["paused"] and not tx.one("SELECT id FROM cards WHERE project=?", restored)
    assert new["config"]["slots"] == 4 and restored != lab.project
    assert History(lab.store, restored).memory("Reviewer") == "Smoke test after deployment."


def test_invalid_upstream_cannot_replace_active_project(tmp_path):
    lab, seed, origin = setup(tmp_path)
    assert lab.operator("sync") == ""
    git(seed, "pull", "--ff-only", "origin", "galere/active")
    before = config(lab)
    upstream(seed, value=-1)
    assert "Invalid project.yaml" in lab.operator("sync")
    assert config(lab)["config"] == before["config"]
    (seed / "memory").mkdir(exist_ok=True)
    (seed / "memory" / "Reviewer.md").symlink_to("../project.yaml")
    git(seed, "add", "memory/Reviewer.md")
    git(seed, "commit", "-m", "Invalid link")
    git(seed, "push", "origin", "main")
    assert "dedicated" in lab.operator("sync")
    assert not History(lab.store, lab.project).memory("Reviewer")
    assert config(lab)["revision"] == before["revision"]


def test_divergent_backup_is_never_merged_or_overwritten(tmp_path):
    lab, seed, origin = setup(tmp_path)
    assert lab.operator("sync") == ""
    git(seed, "fetch", "origin")
    git(seed, "checkout", "-b", "other", "origin/galere/active")
    (seed / "README.md").write_text("Unexpected external edit")
    git(seed, "commit", "-am", "External edit")
    git(seed, "push", "origin", "HEAD:galere/active")
    bad = git(origin, "rev-parse", "galere/active")
    assert "push" in lab.operator("sync")
    assert git(origin, "rev-parse", "galere/active") == bad
    assert History(lab.store, lab.project).git("rev-parse", "HEAD") != bad


def test_git_changes_apply_staff_model_to_managed_profiles(tmp_path, monkeypatch):
    lab, seed, _ = setup(tmp_path)
    calls = []
    monkeypatch.setattr("galere.host.configure_profile", lambda store, name: calls.append(name))
    assert lab.operator("sync") == "" and not calls
    git(seed, "pull", "--ff-only", "origin", "galere/active")
    staff = config(lab)["config"]["staff"]
    staff["GitHubManager"]["model"] = "better-model"
    upstream(seed, key="staff", value=staff)
    assert lab.operator("sync") == ""
    assert lab.operator("sync") == ""
    assert calls == ["galere-gm"]


@pytest.mark.parametrize("kind", ["RSA PRIVATE KEY", "PRIVATE KEY"])
def test_encoded_pem_stays_out_of_git_and_detail_logs(tmp_path, kind):
    import base64

    from galere.logs import redact

    private = base64.b64encode(
        f"-----BEGIN {kind}-----\nsynthetic-fixture\n-----END {kind}-----\n".encode()
    ).decode()
    lab = Lab(tmp_path)
    with pytest.raises(Error, match="credential"):
        lab.operator("memory", worker="Developer", text=private)
    assert redact("The secret was " + private) == "The secret was [redacted]"
    branch = "task-implement-an-additional-widget"
    assert redact(branch) == branch
    lab.operator("memory", worker="Developer", text=branch)
