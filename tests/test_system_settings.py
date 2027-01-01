"""System startup, scratch storage and operator-only Galère repair decisions."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from galere import activation, api, github, host, plugin_repair, prerequisites, repairs
from galere.store import Error

from .fake import Lab, item, project
from .test_cards import change


def test_scratch_draft_save_and_start(tmp_path, monkeypatch):
    lab = Lab(tmp_path / "store")
    root = tmp_path / "mount"
    root.mkdir()
    link = tmp_path / "link"
    link.symlink_to(root)
    (root / "cards").touch()
    for value in (str(link), str(root), str(root / "missing"), "../work"):
        assert lab.service.read("check_scratch", {"project_scratch_directory": value})["error"]
        with pytest.raises(Error):
            change(lab, lambda cfg: cfg.update(project_scratch_directory=value))
    assert not lab.service.read("overview", {})["project"]["paused"]
    (root / "cards").unlink()
    assert lab.service.read("check_scratch", {"project_scratch_directory": str(root)}) == {"ok": True}
    revision = change(lab, lambda cfg: cfg.update(project_scratch_directory=str(root)))
    root.rmdir()
    lab.engine.start_work()
    with pytest.raises(Error, match="mounted"):
        lab.operator("resume", revision=revision)
    assert lab.service.read("overview", {})["project"]["paused"]
    root.mkdir()
    monkeypatch.setattr(prerequisites, "require_tools", Mock())
    monkeypatch.setattr(lab.service, "verify_project", Mock(return_value=[]))
    monkeypatch.setattr("galere.service.require_access", Mock())
    lab.operator("resume", revision=revision)
    result = lab.service.read("overview", {})
    assert not result["notices"] and not result["project"]["paused"]


def test_system_respects_pauses_and_rechecks_running_projects(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    other = lab.service.projects.create(project(name="Paused"))
    lab.create()

    def scheduler(store, enabled, minutes):
        with store.transaction() as tx:
            tx.set_option("cron", dict(enabled=enabled, minutes=minutes))

    monkeypatch.setattr(host, "scheduler", scheduler)
    lab.operator("scheduler", enabled=False)
    lab.engine.tick()
    assert not lab.pending
    with pytest.raises(Error, match="Start Galère"):
        lab.operator("run", job="example")
    check = Mock(side_effect=Error("Missing tool"))
    monkeypatch.setattr(lab.service, "check_project", check)
    with pytest.raises(Error, match="Missing tool"):
        lab.operator("scheduler", enabled=True)
    assert not lab.service.read("overview", {})["cron"]["enabled"]
    check.side_effect = None
    lab.operator("scheduler", enabled=True)
    assert [args[0][0] for args in check.call_args_list] == [lab.project, lab.project]
    lab.engine.tick()
    assert lab.pending
    assert lab.service.read("overview", {"project": other})["project"]["paused"]


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    lab = Lab(tmp_path / "store")
    package = tmp_path / "plugin"
    package.mkdir()
    repairs._installed(package)
    monkeypatch.setattr(host, "PACKAGE", package)
    source = repairs.prepare(lab.store, dict(title="Improve documentation"))
    path = Path(source["path"])
    (path / "docs/example.md").write_text("Tested change\n")
    details = repairs.repair(
        lab.store,
        "propose",
        dict(
            id=source["id"],
            diagnosis="Missing documentation",
            test="Read the example",
            before="Missing",
            after="Present",
            rollback="Private rollback plan",
        ),
    )
    (path / "docs/example.md").write_text("Unreviewed change\n")
    return lab, dict(id=source["id"], revision=details["revision"]), details


def test_local_patch_requires_review_and_idle_build(candidate, monkeypatch):
    lab, request, details = candidate
    target = host.PACKAGE / "docs/example.md"
    with pytest.raises(Error, match="revision"):
        lab.operator("repair_apply", **dict(request, revision="stale"))
    lab.create()
    lab.engine.tick()
    with pytest.raises(Error, match="outstanding"):
        lab.operator("repair_apply", **request)
    assert not target.exists()
    monkeypatch.setattr(host, "installation", lambda: (lab.store, lab.profile))
    for action in ("repair_apply", "repair_publish", "repair_access", "assign_app", "remove_app"):
        result = api.action(dict(action=action, data=request, build=activation.LOADED_BUILD))
        assert not result["ok"] and "default" in result["error"]
    patch = Path(details["patch"])
    patch.write_text("changed")
    with pytest.raises(Error, match="changed"):
        lab.operator("repair_apply", **request)


def test_local_patch_uses_exact_reviewed_bytes_once(candidate):
    lab, request, _ = candidate
    assert lab.operator("repair_apply", **request) == activation.LOADED_BUILD
    assert (host.PACKAGE / "docs/example.md").read_text() == "Tested change\n"
    with pytest.raises(Error, match="already"):
        lab.operator("repair_apply", **request)


def test_publication_requires_verified_app_and_recovers_lost_response(candidate, monkeypatch):
    lab, request, details = candidate
    repo = plugin_repair.REPOSITORY
    repairs._git(host.PACKAGE, "branch", "main")
    monkeypatch.setattr(plugin_repair, "REMOTE", host.PACKAGE.as_uri())
    app = dict(id=1, installation=2, slug="example")
    permissions = dict(issues="write", contents="write", pull_requests="write")

    def grant(identity, repos, *, fresh):
        assert fresh and repos == [repo] and identity == app
        return "fixture", permissions

    monkeypatch.setattr(lab.service.apps, "discover", Mock(return_value=app))
    monkeypatch.setattr(lab.service.apps, "_grant", grant)

    def publish():
        return lab.operator("repair_publish", **request, app=app)

    with pytest.raises(Error, match="Enable publication"):
        publish()
    with pytest.raises(Error, match="Assign"):
        lab.operator("repair_access", enabled=True, app_id=1)
    monkeypatch.setattr(lab.service.apps, "credentials", lambda: '{"1":"fixture"}')
    lab.operator("assign_app", role="RepairService", app_id=1, expected=None)
    for invalid in (2, True, 1.0, "1", None):
        with pytest.raises(Error, match="Assign"):
            lab.operator("repair_access", enabled=True, app_id=invalid)
    for name in permissions:
        permissions[name] = "read"
        with pytest.raises(Error, match="write access"):
            lab.operator("repair_access", enabled=True, app_id=1)
        assert not lab.service.read("overview", {})["repair_app"]
        permissions[name] = "write"
    lab.operator("repair_access", enabled=True, app_id=1)
    permissions["issues"] = "read"
    with pytest.raises(Error, match="write access"):
        publish()
    permissions["issues"] = "write"
    base = repairs._git(host.PACKAGE, "rev-parse", "HEAD")
    tree = repairs._git(Path(details["path"]), "rev-parse", "HEAD^{tree}")
    head, sha = "galere-repair-" + request["revision"], "f" * 40
    url = "https://github.com/" + repo
    issues, pulls, writes = [], [], []

    def remote(client, method, route, token, body):
        assert route.startswith("/repos/" + repo + "/") and token == "fixture"
        endpoint = route.removeprefix("/repos/" + repo)
        if method == "POST":
            writes.append(endpoint)
            assert all(x not in json.dumps(body) for x in ("Private", "Unreviewed", details["path"]))
            if endpoint == "/issues":
                issues.append(item("example[bot]", url + "/issues/3", number=3, **body))
                raise Error("Lost issue response")
            if endpoint == "/git/trees":
                assert body["tree"] == [
                    dict(type="blob", path="docs/example.md", mode="100644", content="Tested change\n")
                ]
                return dict(sha=tree)
            if endpoint == "/git/commits":
                return dict(sha=sha)
            if endpoint == "/git/refs":
                return body
            assert endpoint == "/pulls" and url + "/issues/3" in body["body"]
            pulls.append(
                item(
                    "example[bot]",
                    url + "/pull/4",
                    number=4,
                    title=body["title"],
                    body=body["body"],
                    base=dict(ref="main"),
                    head=dict(sha=sha, ref=head, repo=dict(full_name=repo)),
                )
            )
            raise Error("Lost PR response")
        if endpoint.startswith("/issues?"):
            return issues
        if endpoint == "/issues/3":
            return issues[0]
        if endpoint.startswith("/pulls?"):
            return pulls
        if endpoint == "/git/ref/heads/main":
            return dict(object=dict(sha=base))
        if endpoint == "/git/ref/heads/" + head:
            if "/git/refs" not in writes:
                raise github.GitHubResponseError(404, method, route)
            return dict(object=dict(sha=sha))
        if endpoint == "/git/commits/" + sha:
            return dict(tree=dict(sha=tree), parents=[dict(sha=base)], message="Improve documentation")
        assert endpoint == "/pulls/4"
        return pulls[0]

    monkeypatch.setattr(github, "request", remote)
    for reason in ("Lost issue", "Lost PR"):
        with pytest.raises(Error, match=reason):
            publish()
    assert publish() == publish() == url + "/pull/4"
    assert writes == ["/issues", "/git/trees", "/git/commits", "/git/refs", "/pulls"]
    assert lab.service.read("overview", {})["repairs"][0]["details"]["upstream_head"] == sha
    lab.operator("repair_access", enabled=False, expected=app)
    assert lab.service.read("overview", {})["repair_app"] is None
    assert lab.service.read("overview", {})["service_apps"] == {"RepairService": 1}


def test_install_requires_matching_runtime_fingerprint(candidate):
    lab, _, _ = candidate
    entry = repairs.prepare(lab.store, dict(title="Change prompt"))
    path = Path(entry["path"])
    relative = "galere/prompts/Technician.md"
    original = (host.PACKAGE / relative).read_bytes()
    (path / relative).write_bytes(original + b"\nRun the test.\n")
    proof = dict(
        id=entry["id"],
        diagnosis="Test",
        test="Read prompt",
        before="missing",
        after="present",
        rollback="restore",
    )
    proposal = repairs.repair(lab.store, "propose", proof)
    with pytest.raises(Error, match="Rebuild"):
        lab.operator("repair_apply", id=entry["id"], revision=proposal["revision"])
    assert (host.PACKAGE / relative).read_bytes() == original

    fresh = repairs.prepare(lab.store, dict(title="Change prompt and rebuild"))
    path = Path(fresh["path"])
    (path / relative).write_bytes(original + b"\nRun the test.\n")
    build = activation.file_build(path)[1]
    manifest = path / "dashboard/manifest.json"
    bundle = path / "desktop/plugin.js"
    for file in (bundle, manifest):
        file.write_text(file.read_text().replace(activation.LOADED_BUILD, build, 1))
    proposal = repairs.repair(lab.store, "propose", dict(proof, id=fresh["id"]))
    assert lab.operator("repair_apply", id=fresh["id"], revision=proposal["revision"]) == build
    assert activation._verify_files(build, host.PACKAGE)
    assert (host.PACKAGE / relative).read_bytes() == original + b"\nRun the test.\n"


def test_enabled_technician_needs_a_managed_profile(tmp_path):
    lab = Lab(tmp_path)
    cfg = lab.service.read("overview", {})["settings"]
    cfg["technician"]["enabled"] = True
    lab.operator("settings", settings=cfg)
    with pytest.raises(Error, match="Technician profile"):
        lab.operator("scheduler", enabled=True)
    with lab.store.transaction() as tx:
        tx.set_option("cron", {"enabled": True})
    with pytest.raises(Error, match="Technician profile"):
        lab.operator("settings", settings=cfg)
    cfg["technician"]["enabled"] = False
    lab.operator("settings", settings=cfg)


def test_lost_previous_directory_only_blocks_its_own_card(tmp_path):
    old = tmp_path / "previous"
    old.mkdir()
    lab = Lab(tmp_path / "store", project_scratch_directory=str(old))
    first = lab.create()
    lab.engine.tick()
    change(lab, lambda cfg: cfg.update(project_scratch_directory=""))
    old.rmdir()
    second = lab.create()
    lab.act("Developer")
    assert lab.active("Developer")["card"] == second
    assert not lab.service.read("overview", {})["project"]["paused"]
    assert not lab.board()[first]["run"]
    assert any(
        r.get("reason") == "workspace_unavailable"
        for r in lab.service.read("stats", dict(project=lab.project))["timeline"]
    )


def test_existing_repair_app_survives_disable_and_reassignment_revokes_access(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    verified = dict(id=1, installation=3, slug="example")
    with lab.store.transaction() as tx:
        tx.set_option("repair_app", verified)
    monkeypatch.setattr(lab.service.apps, "credentials", lambda: '{"1":"a","2":"b"}')
    assert lab.service.read("overview", {})["service_apps"] == {"RepairService": 1}
    lab.operator("repair_access", enabled=False, expected=verified)
    assert lab.service.read("overview", {})["service_apps"] == {"RepairService": 1}
    with lab.store.transaction() as tx:
        tx.set_option("repair_app", verified)
    lab.operator("assign_app", role="Technician", app_id=2, expected=None)
    assert lab.service.read("overview", {})["repair_app"] == verified
    lab.operator("assign_app", role="RepairService", app_id=2, expected=1)
    assert not lab.service.read("overview", {})["repair_app"]
    with pytest.raises(Error, match="changed"):
        lab.operator("assign_app", role="RepairService", app_id=None, expected=1)
    with pytest.raises(Error, match="saved"):
        lab.operator("assign_app", role="RepairService", app_id=3, expected=2)

    def switch_during_check(*args):
        lab.operator("assign_app", role="RepairService", app_id=None, expected=2)

    monkeypatch.setattr(lab.service.apps, "discover", lambda *args: dict(verified, id=2))
    monkeypatch.setattr(plugin_repair, "grant", switch_during_check)
    with pytest.raises(Error, match="changed"):
        lab.operator("repair_access", enabled=True, app_id=2)
    overview = lab.service.read("overview", {})
    assert overview["service_apps"] == {"Technician": 2} and not overview["repair_app"]


def test_manager_choices_use_verified_project_assignments(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    app = dict(id=2, installation=3, slug="manager")
    monkeypatch.setattr(lab.service.apps, "credentials", lambda: '{"2":"fixture"}')
    discover = Mock(return_value=app)
    monkeypatch.setattr(lab.service.apps, "discover", discover)
    verify = Mock(side_effect=Error("No access"))
    monkeypatch.setattr(lab.service, "verify_project", verify)

    def project_state():
        return lab.service.read("overview", {})["project"]

    def assign(role, number, revision):
        return lab.operator(
            "assign_app", role=role, app_id=number, revision=revision, repository="demo/project"
        )

    before = project_state()
    rev = before["revision"]
    with pytest.raises(Error, match="No access"):
        assign("GitHubManager", 2, rev)
    assert project_state()["revision"] == rev
    discover.assert_called_once_with(2, "demo/project")
    verify.side_effect = None
    monkeypatch.setattr("galere.service.require_access", Mock())
    updated = assign("GitHubManager", 2, rev)
    with pytest.raises(Error, match="changed"):
        assign("ProjectManager", 2, rev)
    updated = assign("ProjectManager", 2, updated)
    cfg = project_state()["config"]
    repo = cfg["resources"][0]
    assert len(cfg["apps"]) == 2 and repo["app"] == "default"
    for role in ("GitHubManager", "ProjectManager"):
        assert github.selected_app(cfg, repo, role) == app
    assign("GitHubManager", None, updated)
    assert project_state()["config"]["resources"][0]["identities"] == {"ProjectManager": "app-2"}
