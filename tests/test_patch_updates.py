"""Both update clients hand the next Git revision to the same repair notebook."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from galere import (
    activation,
    diagnostics,
    host,
    patches,
    profiles,
    prompt_templates,
    prompts,
    reassessment,
    repairs,
    staff,
    updates,
)
from galere.repairs import _git
from galere.store import Error, Tx

from .fake import Lab
from .test_operations import profile

ROLE = "RepairService"
SOURCE = "galere/prompts/Technician.md"
EVIDENCE = dict(
    diagnosis="A missing instruction",
    test="Check the installed prompt",
    before="The instruction is missing",
    after="The instruction is present",
    rollback="Restore the original prompt",
)


def stamp(root):
    build = activation.file_build(root)[1]
    bundle = root / "desktop/plugin.js"
    bundle.write_bytes(
        f'const GALERE_BUILD = "{build}";\n'.encode() + bundle.read_bytes().partition(b"\n")[2]
    )
    path = root / "dashboard/manifest.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "build": build}) + "\n")
    return build


class Installation:
    def __init__(self, path, monkeypatch):
        self.lab = Lab(path / "owner/plugin-data/galere")
        self.store = self.lab.store
        self.staff = profile(self.lab, ROLE)
        self.remote = path / "remote"
        self.root = path / "owner/plugins/galere"
        self.remote.mkdir()
        self.base = repairs._installed(self.remote)
        _git(path, "clone", "--depth=1", self.remote.as_uri(), str(self.root))
        monkeypatch.setattr(host, "PACKAGE", self.root)
        monkeypatch.setattr(host, "installation", lambda: (self.store, None))
        monkeypatch.setattr(activation, "ROOT", self.root)
        monkeypatch.setattr(profiles, "reload_owner", Mock())
        self.patch = monkeypatch
        with self.store.transaction() as tx:
            tx.set_option("cron", {"enabled": True})
        reassessment.observe(self.store)
        assert self.option("release")["revision"] == self.base

    def option(self, name):
        with self.store.transaction(read=True) as tx:
            return tx.option(name)

    def call(self, action, **data):
        return self.lab.service.staff(self.staff, action, data)

    def record(self, key):
        return self.call("repairs", id=key)

    def prepare(self, text="Remember the regression.\n", **params):
        item = self.call("prepare", title="Restore instruction", **params)
        path = Path(item["path"])
        (path / SOURCE).write_text(text)
        (path / "tests/test_profiles.py").write_text("# Regression test\n")
        stamp(path)
        return item["id"]

    def reload(self):
        self.patch.setattr(activation, "LOADED_BUILD", activation.installed_build())
        reassessment.observe(self.store)

    def apply(self, **params):
        key = self.prepare(**params)
        value = self.call("propose", id=key, install=True, **EVIDENCE)
        self.reload()
        assert activation.LOADED_BUILD == value["applied_build"]
        return key

    def upstream(self, text="New upstream instructions.\n"):
        if text is not None:
            (self.remote / SOURCE).write_text(text)
            stamp(self.remote)
        (self.remote / "tests/test_profiles.py").write_text("# Regression test\n# Another test\n")
        return repairs._commit(self.remote, "New upstream release")

    def update(self, latest, *, button=False):
        offer = {"current": patches.head(), "latest": latest}
        calls = []

        def hermes(store, *args, **kwargs):
            calls.append(args)
            if args == ("plugins", "check-updates", "--json"):
                row = {"name": "galere", "class": "git", "update_available": True, **offer}
                return SimpleNamespace(returncode=0, stdout=json.dumps([row]))
            assert args == ("plugins", "update", "galere")
            _git(self.root, "pull", "--ff-only")
            return SimpleNamespace(returncode=0, stdout="")

        if button:
            self.patch.setattr(host, "hermes", hermes)
            assert updates.install(self.store, offer)["revision"] == latest
            assert calls == [("plugins", "check-updates", "--json"), ("plugins", "update", "galere")]
        else:
            _git(self.root, "pull", "--ff-only")
        assert activation._commit() == latest
        assert not _git(self.root, "--no-replace-objects", "status", "--porcelain")
        assert activation._verify_files(activation.installed_build(), self.root)
        self.reload()
        self.reload()
        assert self.option("release")["revision"] == latest
        assert not self.option("local-patch")
        assert not patches.replacement(self.base)


@pytest.fixture
def installed(tmp_path, monkeypatch):
    return Installation(tmp_path, monkeypatch)


@pytest.mark.parametrize("button", [True, False])
def test_overlapping_release_with_live_work_then_correct_and_reapply(installed, button):
    app = installed
    lab = app.lab
    lab.create()
    lab.engine.tick()
    worker = lab.active("Developer")
    key = app.apply()
    before = app.record(key)
    assert before["status"] == "applied"
    assert not _git(app.root, "status", "--porcelain")
    assert activation._commit() == app.base
    assert _git(app.root, "log", "-1", "--format=%s").startswith("Local Galère repair " + key)
    assert _git(app.root, "--no-replace-objects", "show", "HEAD:" + SOURCE) != _git(
        app.root, "show", "HEAD:" + SOURCE
    )
    patch = Path(before["details"]["patch"])
    original = patch.read_bytes()
    latest = app.upstream()
    app.update(latest, button=button)
    assert lab.active("Developer") == worker
    assert app.record(key)["status"] == "reassessing"
    assert (app.root / SOURCE).read_text() == "New upstream instructions.\n"
    lab.engine.review_repairs()
    lab.engine.review_repairs()
    run = lab.active(ROLE)
    assert run["config"]["review"] == key and key in lab.trace[-1]["prompt"]
    new = app.prepare(text="New upstream instructions.\nRemember the regression.\n", replaces=key)
    app.call("propose", id=new, **EVIDENCE)
    lab.act(ROLE)
    app.reload()
    old = app.record(key)
    assert old["status"] == "superseded" and old["details"]["replaced_by"] == new
    assert [entry["status"] for entry in old["history"]] == [
        "proposed",
        "applied",
        "reassessing",
        "superseded",
    ]
    assert app.record(new)["status"] == "applied"
    assert original == patch.read_bytes()
    assert activation._commit() == latest
    assert app.option("local-patch")["repairs"] == [new]
    assert not _git(app.root, "status", "--porcelain")
    lab.act("Developer")
    assert lab.active("Reviewer")["card"] == worker["card"]


def test_upstream_fix_closes_automatically_even_when_tests_and_build_differ(installed):
    app = installed
    key = app.apply()
    app.upstream((app.root / SOURCE).read_text())
    (app.remote / "galere/prompts/RepairService.md").write_text("New instructions.\n")
    stamp(app.remote)
    latest = repairs._commit(app.remote, "Also change another runtime file")
    app.update(latest)
    assert app.record(key)["status"] == "closed"
    app.lab.engine.review_repairs()
    assert not app.lab.pending
    assert not app.lab.service.read("overview", {})["notices"]


def test_postponement_survives_updates_and_only_a_new_incident_can_revive_it(installed):
    app = installed
    key = app.apply()
    app.update(app.upstream())
    app.lab.engine.review_repairs()
    with pytest.raises(Error, match="decision"):
        app.call("assess", id=key, decision="applied", assessment="Unchecked")
    app.call("assess", id=key, decision="postponed", assessment="Could not reproduce on this release")
    app.lab.act(ROLE)
    app.update(app.upstream("Another release.\n"))
    app.lab.engine.review_repairs()
    assert not app.lab.pending and app.record(key)["status"] == "postponed"
    with pytest.raises(Error, match="newer open incident"):
        app.prepare(replaces=key)
    app.lab.t += 120
    topic = app.lab.service.operator(
        "forum.create", dict(title="Observed again", body="@RepairService Check")
    )
    new = app.apply(replaces=key, topic=topic)
    assert app.record(new)["details"]["incident"] == topic
    assert app.record(key)["status"] == "superseded"


def test_reassessment_is_bounded_and_respects_emergency_stop(installed):
    app = installed
    key = app.apply()
    app.update(app.upstream())
    stop = host.home(app.store) / "ESTOP"
    stop.touch()
    app.lab.engine.review_repairs()
    assert not app.lab.pending
    stop.unlink()
    path = app.store.root / prompt_templates.STAFF_FILE
    path.write_text("staff_mention: missing")
    app.lab.engine.review_repairs()
    assert not app.lab.pending and app.record(key)["details"]["review_attempts"] == 0
    assert "staff-v1.yaml" in str(app.lab.service.read("overview", {})["notices"])
    path.unlink()
    for attempt in range(1, 4):
        app.lab.engine.review_repairs()
        app.lab.act(ROLE)
        app.lab.engine.review_repairs()
        assert not app.lab.pending
        assert app.record(key)["details"]["review_attempts"] == attempt
        app.lab.t += 120
        app.reload()
    app.lab.engine.review_repairs()
    assert not app.lab.pending and app.record(key)["status"] == "postponed"
    assert not app.lab.service.read("overview", {})["notices"]


def test_a_failed_notebook_commit_restores_the_installed_tree(installed, monkeypatch):
    app = installed
    key = app.prepare()
    event = Tx.event

    def fail(tx, name, *args, **kwargs):
        if name == "repair.applied":
            raise Error("simulated failure")
        return event(tx, name, *args, **kwargs)

    monkeypatch.setattr(Tx, "event", fail)
    with pytest.raises(Error, match="simulated failure"):
        app.call("propose", id=key, install=True, **EVIDENCE)
    assert activation.installed_build() == activation.LOADED_BUILD
    assert not app.option("local-patch")
    assert not patches.replacement(app.base)
    assert not _git(app.root, "status", "--porcelain")
    assert Path(app.record(key)["details"]["patch"]).is_file()
    assert app.record(key)["status"] == "retained"
    assert "applied_build" not in app.record(key)["details"]


def test_stacked_repairs_and_same_build_revision_change(installed):
    app = installed
    first = app.apply()
    key = app.call("prepare", title="Add a check")
    path = Path(key["path"])
    (path / "galere/new_check.py").write_text("def check():\n    return True\n")
    stamp(path)
    app.call("propose", id=key["id"], install=True, **EVIDENCE)
    app.reload()
    assert app.option("local-patch")["repairs"] == [first, key["id"]]
    app.update(app.upstream(None))
    assert not (app.root / "galere/new_check.py").exists()
    assert {row["id"] for row in app.call("repairs", status="reassessing")} == {first, key["id"]}
    app.lab.engine.review_repairs()
    current = app.lab.active(ROLE)["config"]["review"]
    app.call("assess", id=current, decision="closed", assessment="Regression passes")
    app.lab.act(ROLE)
    app.lab.engine.review_repairs()
    assert app.lab.active(ROLE)["config"]["review"] != current


def test_update_never_adopts_an_unmanaged_patch(installed):
    app = installed
    key = app.prepare()
    details = app.call("propose", id=key, **EVIDENCE)
    _git(app.root, "apply", patch=Path(details["patch"]).read_bytes())
    original = _git(app.root, "diff")
    assert original
    app.patch.setattr(activation, "LOADED_BUILD", activation.installed_build())
    latest = app.upstream()
    with pytest.raises(Error, match="No edits were discarded"):
        with diagnostics.operation(app.store, "update_plugin", {}):
            app.update(latest, button=True)
    assert _git(app.root, "diff") == original
    assert not patches.replacement(app.base)
    report = app.lab.service.read("diagnostics", {})[0]
    assert report["state"] == "failed" and report["reason"] == updates.DIRTY


@pytest.mark.parametrize("stage", ["intent", "files", "ref"])
def test_crash_after_preparing_the_switch_restores_previous_active_repair(installed, stage):
    app = installed
    first = app.apply()
    previous = app.option("local-patch")
    before = previous["revision"]
    key = app.prepare(text="A second instruction\n")
    details = app.call("propose", id=key, **EVIDENCE)
    patch = Path(details["patch"]).read_bytes()
    _, after = patches._stage(app.base, before, patch, key)
    with app.store.transaction() as tx:
        tx.set_option("patch-switch", dict(key=key, base=app.base, before=before, after=after))
    if stage != "intent":
        _git(app.root, "read-tree", "-m", "-u", patches._tree(before), patches._tree(after))
    if stage == "ref":
        _git(app.root, "update-ref", "refs/replace/" + app.base, after, before)
    app.reload()
    app.reload()
    assert not app.option("patch-switch")
    assert app.option("local-patch") == previous
    assert app.record(first)["status"] == "applied"
    assert (app.root / SOURCE).read_text() == "Remember the regression.\n"
    assert not _git(app.root, "status", "--porcelain")
    assert patches.replacement(app.base) == before
    app.update(app.upstream(), button=True)


def test_native_activation_before_next_pulse_and_with_scheduling_off(installed):
    app = installed
    key = app.apply()
    with app.store.transaction() as tx:
        tx.set_option("cron", {"enabled": False})
    latest = app.upstream()
    _git(app.root, "pull", "--ff-only")
    # Old code must never retire a repair or spend a model turn on a new release.
    assert reassessment.observe(app.store) is False
    assert app.option("local-patch")
    app.patch.setattr(activation, "LOADED_BUILD", activation.installed_build())
    with patches.installer_lock(app.store):
        reassessment.on_open(app.store)
        assert app.option("local-patch")
    reassessment.on_open(app.store)
    assert app.option("release")["revision"] == latest
    assert not app.option("local-patch")
    assert app.record(key)["status"] == "reassessing"
    app.lab.engine.review_repairs()
    assert not app.lab.pending
    overview = app.lab.service.read("overview", {})
    assert overview["pending_reviews"] == 1 and not overview["cron"]["enabled"]


def test_review_role_is_limited_to_its_assigned_repair(installed):
    app = installed
    key = app.apply()
    app.update(app.upstream())
    policy = app.store.root / prompt_templates.STAFF_FILE
    policy.write_text(
        "repair_review: 'Verify {{repair}} read {{read_id}} replace {{replaces}}'\n"
        "repair_help_assess: Record test evidence\nforum: Installation forum\n"
    )
    app.lab.engine.review_repairs()
    run = app.lab.active(ROLE)
    app.patch.setenv("GALERE_STAFF_RUN", run["id"])
    policy.write_text("repair_help_assess: Different version\n")
    text = prompts.staff(run)
    assert f"Verify {key} read {key} replace {key}" in text
    assert "Installation forum" not in text
    help = app.call("help")
    assert help["actions"]["assess"] == "Record test evidence"
    assert key in help["actions"]["repairs"]
    assert app.call("repairs", id=key)["id"] == key
    for data in ({}, {"id": "other"}, {"status": "postponed"}):
        with pytest.raises(Error, match="assigned repair"):
            app.call("repairs", **data)
    assert help["first_read"] == dict(action="repairs", data={"id": key})
    assert set(help["actions"]) == reassessment.REVIEW_ACTIONS
    for action in ("state.apply", "upstream.publish", "forum.create", "retain", "documents", "configure"):
        with pytest.raises(Error, match="only for automatic reassessment"):
            app.call(action)
    with pytest.raises(Error, match="assigned repair"):
        app.call("prepare", title="Unrelated change")
    with pytest.raises(Error, match="assigned repair"):
        app.call("propose", id=key, install=True, **EVIDENCE)
    candidate = app.prepare(replaces=key)
    app.call("assess", id=key, decision="closed", assessment="Reproduced on the old build only")
    app.lab.act(ROLE)
    assert app.record(candidate)["status"] == "retained"
    assert app.record(key)["history"][-1]["revision"] == patches.head()
    assert not app.option("local-patch")
    with pytest.raises(Error):
        app.call("propose", id=candidate, **EVIDENCE)


def test_update_during_review_invalidates_the_old_decision_and_candidate(installed):
    app = installed
    key = app.apply()
    app.update(app.upstream())
    app.lab.engine.review_repairs()
    candidate = app.prepare(replaces=key)
    app.update(app.upstream("Another revision.\n"))
    with pytest.raises(Error, match="assigned repair"):
        app.call("assess", id=key, decision="closed", assessment="Tested earlier")
    app.lab.act(ROLE)
    app.lab.engine.review_repairs()
    with pytest.raises(Error, match="changed"):
        app.call("propose", id=candidate, **EVIDENCE)
    assert app.record(key)["details"]["review_attempts"] == 1
    assert (app.root / SOURCE).read_text() == "Another revision.\n"


def test_invalid_notebook_diff_cannot_block_a_new_version_or_be_applied(installed):
    app = installed
    key = app.apply()
    patch = Path(app.record(key)["details"]["patch"])
    patch.write_text("changed after review\n")
    app.update(app.upstream(), button=True)
    assert app.record(key)["status"] == "postponed"
    assert "Could not verify" in app.record(key)["details"]["assessment"]
    app.lab.engine.review_repairs()
    assert not app.lab.pending


def test_a_draft_is_never_installed_as_an_automatic_correction(installed):
    app = installed
    key = app.prepare()
    app.call("propose", id=key, **EVIDENCE)
    app.update(app.upstream())
    assert app.record(key)["status"] == "postponed"
    app.lab.engine.review_repairs()
    assert not app.lab.pending


def test_foreign_replacement_is_never_adopted_or_deleted(installed):
    app = installed
    other = app.upstream()
    _git(app.root, "fetch", "origin")
    _git(app.root, "replace", app.base, other)
    with pytest.raises(Error, match="No edits were discarded"):
        app.update(other, button=True)
    assert patches.replacement(app.base) == other
    assert not app.option("local-patch")


def test_active_fix_stays_publishable_after_its_build_changes(installed, monkeypatch):
    from galere import plugin_repair

    app = installed
    key = app.apply()
    record = app.record(key)
    identity = dict(id=19, slug="example")
    with app.store.transaction() as tx:
        tx.set_option("repair_app", identity)
    publish = Mock(return_value="https://github.com/milyin/hermes-galere/pull/42")
    monkeypatch.setattr(plugin_repair, "publish", publish)
    request = dict(id=key, revision=record["details"]["revision"], app=identity)
    assert app.lab.service.operator("repair_publish", request) == publish.return_value
    assert publish.call_args.args[-1] == Path(record["details"]["patch"]).read_bytes()
    with pytest.raises(Error, match="revision"):
        app.lab.service.operator("repair_publish", dict(request, revision="wrong"))
    assert publish.call_count == 1


@pytest.mark.parametrize(
    "reason, expected",
    [
        ("plugin is already being updated by another process", "Another Hermes update"),
        ("scan requires consent", "requires review"),
        ("not possible to fast-forward", "diverged"),
        ("Unable to access https://private.test", "network"),
    ],
)
def test_updater_diagnostics_classify_refusals_without_storing_command_output(
    tmp_path, monkeypatch, reason, expected
):
    lab = Lab(tmp_path)
    offer = dict(current="a" * 40, latest="b" * 40)
    monkeypatch.setattr(updates, "check", lambda store: dict(status="available", **offer))
    monkeypatch.setattr(activation, "_commit", lambda: offer["current"])
    monkeypatch.setattr(
        host, "hermes", Mock(return_value=SimpleNamespace(returncode=1, stdout="private data", stderr=reason))
    )
    with pytest.raises(Error, match=expected):
        with diagnostics.operation(lab.store, "update_plugin", offer):
            updates.install(lab.store, offer)
    item = lab.service.read("diagnostics", {})[0]
    assert item["state"] == "failed"
    assert expected in item["reason"] and "private" not in str(item)


@pytest.mark.parametrize("defect", ["syntax", "metadata", "unstamped"])
def test_failed_automatic_repair_keeps_the_release_and_its_evidence(installed, defect):
    app = installed
    item = app.call("prepare", title="Invalid fix")
    path = Path(item["path"])
    if defect == "metadata":
        (path / "plugin.yaml").write_text("name: unexpected\nversion: 0.9.0\n")
        stamp(path)
    else:
        (path / "galere/new_check.py").write_text("def check(:\n")
        if defect == "syntax":
            stamp(path)
    with pytest.raises(Error, match="compile|Rebuild"):
        app.call("propose", id=item["id"], install=True, **EVIDENCE)
    saved = app.record(item["id"])
    assert saved["status"] == "retained" and Path(saved["details"]["patch"]).is_file()
    assert "applied_build" not in saved["details"]
    assert not app.option("patch-switch") and not app.option("local-patch")
    assert not _git(app.root, "status", "--porcelain")
    assert activation._commit() == app.base


@pytest.mark.parametrize("failure", ["rebuild", "release", "changed"])
def test_registered_repair_recovery_uses_original_replacement(installed, failure):
    app = installed
    original = app.apply()
    app.update(app.upstream())
    policy = app.store.root / prompt_templates.STAFF_FILE
    policy.write_text(
        "repair_rebuild: Reserved rebuild " + "check " * 76 + "done\n"
        "repair_release: Reserved release\n"
        "repair_changed: Reserved changed\n"
        "repair_retry_replacement: Prepare another with replaces={{replaces}}\n"
    )
    app.lab.engine.review_repairs()
    app.patch.setenv("GALERE_STAFF_RUN", app.lab.active(ROLE)["id"])
    policy.write_text(f"repair_{failure}: New policy\nrepair_retry_replacement: New retry {{{{replaces}}}}\n")
    ctx = Mock()
    staff.register_tool(ctx, resolver=lambda: (app.lab.service, app.staff))
    handler = ctx.register_tool.call_args.kwargs["handler"]

    def call(action, **data):
        return json.loads(handler(dict(action=action, data=data)))

    def prepare(*, build):
        item = call("prepare", title="Restore the check", replaces=original)["result"]
        root = Path(item["path"])
        (root / "galere/new_check.py").write_text("def check():\n    return True\n")
        if build:
            stamp(root)
        return item["id"]

    failed = prepare(build=failure != "rebuild")
    with app.patch.context() as during:
        if failure == "release":
            during.setattr(patches, "managed", lambda *_: {"revision": "new release"})
        elif failure == "changed":
            stage = patches._stage

            def changed(*args):
                result = stage(*args)
                during.setattr(patches, "replacement", lambda _: "changed")
                return result

            during.setattr(patches, "_stage", changed)
        error = call("propose", id=failed, **EVIDENCE)["error"]
    assert "Reserved " + failure in error and "New policy" not in error
    if failure == "rebuild":
        assert "Reserved rebuild " + "check " * 76 + "done" in error
    assert error.endswith("Prepare another with replaces=" + original)
    assert failed in error and "retained" in error
    assert {
        "rebuild": "failed verification",
        "release": "release is being checked",
        "changed": "plugin changed",
    }[failure] in error
    assert not app.option("local-patch")
    with app.store.transaction(read=True) as tx:
        saved = tx.one("SELECT * FROM repairs WHERE id=?", failed)
    assert saved["status"] == "retained" and Path(saved["details"]["patch"]).is_file()
    assert not call("propose", id=failed, **EVIDENCE)["ok"]
    fresh = prepare(build=True)
    assert fresh != failed and call("propose", id=fresh, **EVIDENCE)["ok"]
    assert app.record(original)["details"]["replaced_by"] == fresh
    assert app.option("local-patch")["repairs"] == [fresh]
