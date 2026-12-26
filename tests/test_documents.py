"""Replay a local template upgrade without any network or real agent credentials."""

import json

import pytest

from galere import documents, pipelines, steps
from galere.config import Project, Worker
from galere.projects import History
from galere.store import Error

from .fake import Lab, project
from .test_projects import config, setup


def edit(lab, op="open", **kw):
    return lab.service.read(
        "documents", dict(project=lab.project, revision=config(lab)["revision"], op=op, **kw)
    )


def save(lab, files, **kw):
    return lab.operator("configure", files=files, revision=config(lab)["revision"], **kw)


def test_every_worker_field_has_an_explicit_source():
    assert Worker.field_sources.keys() == Worker.model_fields.keys()
    assert set(Worker.field_sources.values()) == {"workflow", "project"}


def test_worker_workflow_settings_resolve_prompt_only_on_capture():
    cfg = Project.parse(project())
    worker = cfg["workers"]["Developer"]
    worker.update(harness="ollama", model="qwen2.5-coder:7b", ollama_shell=True, prompt="", app="default")
    cfg = Project.parse(cfg)
    pair = documents.separate(cfg)
    assert pair["project"]["worker_apps"] == {"Developer": "default"}
    portable = pair["workflow"]["workers"]["Developer"]
    assert portable == {k: v for k, v in cfg["workers"]["Developer"].items() if k != "app"}
    assert portable["prompt"] == ""
    assert "ollama_shell" not in pair["workflow"]["workers"]["Reviewer"]

    graph = pipelines.capture(cfg, cfg["default_pipeline"])
    snapshot = pipelines.prepare(cfg, graph, "demo", "v1")
    assert snapshot["workers"]["Developer"] == {**portable, "prompt": steps.ROLE_PROMPTS["Developer"]}


def test_choose_portable_workflow_before_first_commit(tmp_path):
    lab = Lab(tmp_path)
    custom = "# team policy\n" + documents.installed("workflow").replace("ready:", "deliver:", 1).replace(
        "        on:\n          ready:", "        on:\n          deliver:", 1
    )
    cfg = project(name="New", operator="pat", label="new")
    supplied = dict(config=cfg, workflow=custom)
    draft, files = documents.initial(**supplied)
    assert lab.service.read("template", supplied) == draft
    assert "deliver" in draft["steps"]["develop"]["choices"]
    assert draft["operator"] == "pat" and draft["label"] == "new"
    created = lab.service.projects.create(draft, files=files)
    h = History(lab.store, created)
    assert h.document() == draft
    assert h.files()["workflow"] == custom
    assert h.files(templates=True)["workflow"] == documents.installed("workflow")
    assert h.git("rev-list", "--count", "HEAD") == "1"
    with pytest.raises(Error, match="Unknown setting"):
        lab.service.operator("create", {**supplied, "workflow": custom + "operator: someone\n"})
    with lab.store.transaction(read=True) as tx:
        assert tx.project(created)["paused"]
        assert len(tx.all("SELECT id FROM projects")) == 2


def test_replace_unsupported_settings_in_both_files_and_template_bases(tmp_path):
    lab = Lab(tmp_path)
    history = History(lab.store, lab.project)
    current = history.files()
    cfg = config(lab)["config"]
    for name, key in (("project", "peers"), ("workflow", "routes")):
        cfg[key] = {}
        for template in (True, False):
            path = history._file(name, template)
            path.write_text(path.read_text() + f"\n{key}: {{}}\n")
    history.git("commit", "-qam", "Settings from an earlier installation")
    previous = history.git("rev-parse", "HEAD")
    with lab.store.transaction() as tx:
        tx.execute(
            "UPDATE projects SET config=?,revision=? WHERE id=?", json.dumps(cfg), previous, lab.project
        )

    opened = edit(lab)
    assert opened["revision"] == previous
    with pytest.raises(Error, match="Unknown setting"):
        edit(lab, "validate", files=opened["files"])
    accepted = {k: v["installed"] for k, v in opened["templates"].items()}
    validated = edit(lab, "validate", files=current)
    save(lab, current, merged=accepted)
    assert history.git("rev-parse", "HEAD^") == previous
    assert history.revision() == config(lab)["revision"]
    assert history.document() == validated["config"] == config(lab)["config"]
    assert edit(lab, "status")["pending"] == []


def test_same_workflow_independent_installations_and_exact_yaml(tmp_path):
    p = project()
    p.pop("schedules")
    lab = Lab(tmp_path, schedules=Project.parse(p)["schedules"])
    h = History(lab.store, lab.project)
    files = edit(lab)["files"]
    assert files["workflow"] == documents.installed("workflow")
    assert h.git("ls-files").splitlines() == [
        ".galere/templates/project.yaml",
        ".galere/templates/workflow.yaml",
        "project.yaml",
        "workflow.yaml",
    ]
    assert "operation: develop" in files["workflow"] and "publish: delivery" in files["workflow"]
    assert "apps:" not in files["workflow"] and "worker_apps:" in files["project"]
    assert "operations:" not in files["project"]
    other = lab.service.projects.create(
        {
            **p,
            "name": "Other",
            "label": "beta",
            "operator": "sam",
            "resources": [dict(type="github_repository", name="org/other")],
        }
    )
    assert History(lab.store, other).files()["workflow"] == files["workflow"]

    original = files["project"]
    files["workflow"] = "# my note\n" + files["workflow"].replace("high", "medium", 1)
    cfg = edit(lab, "validate", files=files)["config"]
    assert cfg["workers"]["Developer"]["effort"] == "medium"
    assert config(lab)["config"]["workers"]["Developer"]["effort"] == "high"
    save(lab, files)
    assert h.files() == files and cfg == config(lab)["config"]
    cfg["workers"]["Developer"]["prompt"] = "First line\nSecond line.\n"
    cfg["workers"]["Developer"]["app"] = "default"
    text = edit(lab, "format", files=files, config=cfg)["files"]
    assert text["workflow"].startswith("# my note\n")
    assert "First line\n      Second line." in text["workflow"]
    assert "Developer: default" in text["project"] != original
    assert "app:" not in text["workflow"]
    rev = config(lab)["revision"]
    lab.operator("configure", config=cfg, revision=rev)
    assert h.git("rev-parse", "HEAD^") == rev
    assert h.files() == text and h.document() == cfg
    with pytest.raises(Error, match="Reload"):
        lab.operator("configure", files=text, revision=rev)


@pytest.mark.parametrize(
    ("file", "value", "why"),
    [
        ("project", "version: 1\nname: a\nname: b", "Duplicate key"),
        ("project", "version: 1\nlabel: [", "Invalid YAML"),
        ("project", "version: 1\nworkers: {}", "Unknown setting"),
        ("workflow", "version: 1\nsteps: {}", "Unknown setting"),
        ("workflow", "version: 1\n", "Define workers"),
        ("workflow", "version: 1\npipelines: null\n", "Define workers"),
        ("workflow", "version: 1\nworkers: &w [a]\nstaff: *w", "aliases"),
        ("project", "version: 1\nname: !!str x", "tags"),
        ("project", "version: 1\nname: 2026-01-01", "Quote dates"),
        ("project", "version: 1\n---\nname: new", "Invalid YAML"),
        ("project", "version: 1\n# ghs_" + "x" * 35, "credential"),
        ("workflow", "version: 1\n<<<<<<< Project\nname: a\n=======\nname: b\n>>>>>>> Installed", "conflict"),
        ("workflow", "version: 1\n=======\n", "conflict"),
        ("project", "version: 1\nlabel: " + "[" * 50 + "]" * 50, "nesting"),
    ],
)
def test_bad_files_never_replace_saved_pair(tmp_path, file, value, why):
    lab = Lab(tmp_path)
    row = config(lab)
    h = History(lab.store, lab.project)
    pair = h.files()
    draft = {**pair, file: value}
    with pytest.raises(Error, match=why):
        edit(lab, "validate", files=draft)
    with pytest.raises(Error, match=why):
        save(lab, draft)
    assert config(lab) == row and h.files() == pair and not h.git("status", "--short")


def test_atomic_outcome_changes_and_cross_file_validation(tmp_path):
    lab = Lab(tmp_path)
    before = config(lab)
    files = edit(lab)["files"]
    bad = files["workflow"].replace("Developer", "X", 1)
    with pytest.raises(Error, match="unknown Worker"):
        save(lab, {**files, "workflow": bad})
    with pytest.raises(Error, match="worker_apps"):
        save(
            lab,
            {
                **files,
                "project": files["project"].replace("worker_apps: {}", "worker_apps: {Stranger: default}"),
            },
        )
    bad = files["workflow"].replace("ready:", "deliver:", 1)
    with pytest.raises(Error, match="workflow.yaml"):
        edit(lab, "validate", files={**files, "workflow": bad})
    with pytest.raises(Error, match="workflow.yaml"):
        save(lab, {**files, "workflow": bad})
    with pytest.raises(Error, match="project.yaml · Line .*slots"):
        edit(lab, "validate", files={**files, "project": files["project"].replace("slots: 1", "slots: 999")})
    assert config(lab) == before
    files["workflow"] = bad.replace("        on:\n          ready:", "        on:\n          deliver:", 1)
    preview = edit(lab, "validate", files=files)["config"]
    save(lab, files)
    assert "deliver" in preview["steps"]["develop"]["choices"]
    assert config(lab)["config"] == preview


def new_templates(monkeypatch, changes):
    originals = {k: documents.installed(k) for k in documents.FILES}
    templates = {**originals, **changes}
    monkeypatch.setattr(documents, "installed", templates.__getitem__)


@pytest.mark.parametrize("file", documents.FILES)
def test_independent_three_way_bases_committed_only_on_save(tmp_path, monkeypatch, file):
    lab, _, _ = setup(tmp_path)
    before = edit(lab)
    orig = before["files"]
    draft = {**orig, file: "# local note\n" + orig[file]}
    change = documents.installed(file)
    change = (
        change.replace("slots: 1", "slots: 3")
        if file == "project"
        else change.replace("loop_limit: 3", "loop_limit: 6")
    )
    new_templates(monkeypatch, {file: change})
    compare = edit(lab, "compare", file=file, files=draft)
    assert "local note" in compare["changes"] and "local note" not in compare["template"]
    result = edit(lab, "merge", file=file, files=draft)
    assert not result["conflicts"] and result["text"].startswith("# local note\n")
    assert ("slots: 3" if file == "project" else "loop_limit: 6") in result["text"]
    assert edit(lab)["files"] == orig
    assert edit(lab)["templates"][file]["base"] != result["template"]
    pair = {**orig, file: result["text"]}
    with pytest.raises(Error, match="template changed"):
        save(lab, pair, merged={file: "expired"})
    assert edit(lab)["files"] == orig
    save(lab, pair, merged={file: result["template"]})
    after = edit(lab)
    assert after["files"] == pair and after["templates"][file]["base"] == result["template"]
    assert edit(lab, "merge", file=file, files=pair)["text"] == result["text"]
    assert not lab.operator("sync")
    restored = lab.service.projects.restore(
        {"apps": config(lab)["config"]["apps"], "backup": {"name": "demo/config"}}
    )
    assert History(lab.store, restored).files(templates=True)[file] == change


def conflict(lab, monkeypatch):
    prior = edit(lab)
    ours = prior["files"]["project"].replace("slots: 1", "slots: 2")
    chosen = documents.installed("project").replace("slots: 1", "slots: 3")
    new_templates(monkeypatch, {"project": chosen})
    result = edit(lab, "merge", files={**prior["files"], "project": ours}, file="project")
    assert result.pop("conflicts") == 1
    assert "<<<<<<< Project\nslots: 2\n=======\nslots: 3\n>>>>>>> Installed Galère" in result["text"]
    return dict(revision=prior["revision"], file="project", ours=ours, **result)


def repair_profile(lab):
    with lab.store.transaction() as tx:
        tx.set_option("cron", {"enabled": True})
        tx.execute("INSERT INTO profiles VALUES('service','RepairService','',1)")


def test_repair_service_can_only_propose_conflict_blocks(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    original = edit(lab)
    case = conflict(lab, monkeypatch)
    with pytest.raises(Error, match="scheduler"):
        lab.operator("request_merge", **case)
    repair_profile(lab)
    run = lab.operator("request_merge", **case)
    request = dict(run=run, project=lab.project, text=case["text"])
    assert "slots: 2" in lab.trace[-1]["prompt"] and "resolutions" in lab.trace[-1]["prompt"]
    assert lab.service.read("merge_proposal", request) == {"status": "running"}
    profile = dict(name="service", role="RepairService", project="")
    with pytest.raises(Error, match="merge proposal directly"):
        lab.service.staff(profile, "prepare", {"title": "Unexpected repair"})
    for action in ("state.inspect", "state.propose", "state.apply", "propose"):
        with pytest.raises(Error, match="merge proposal directly"):
            lab.service.staff(profile, action, {})
    with pytest.raises(Error, match="busy"):
        lab.operator("request_merge", **case)
    lab.act("RepairService", raw=json.dumps({"resolutions": ["slots: 4"], "reason": "Use four slots."}))
    assert lab.service.staff(profile, "repairs", {}) == []
    proposed = lab.service.read("merge_proposal", request)
    assert proposed["text"] == original["files"]["project"].replace("slots: 1", "slots: 4")
    assert proposed["status"] == "ready" and proposed["reason"] == "Use four slots."
    assert edit(lab)["files"] == original["files"]
    with pytest.raises(Error, match="draft changed"):
        lab.service.read("merge_proposal", {**request, "text": "edited"})
    save(lab, {**original["files"], "project": proposed["text"]}, merged={"project": case["template"]})
    assert config(lab)["config"]["slots"] == 4
    with pytest.raises(Error, match="draft changed"):
        lab.service.read("merge_proposal", request)


def test_invalid_proposal_preserves_draft(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    repair_profile(lab)
    case = conflict(lab, monkeypatch)
    run = lab.operator("request_merge", **case)
    lab.act("RepairService", raw='{"resolutions": [], "reason": "oops"}')
    with pytest.raises(Error, match="one replacement"):
        lab.service.read("merge_proposal", dict(run=run, project=lab.project, text=case["text"]))
    assert config(lab)["config"]["slots"] == 1


@pytest.mark.parametrize("target", ["workflow", "project"])
def test_visual_edit_does_not_expand_other_file_or_omitted_defaults(tmp_path, target):
    lab = Lab(tmp_path)
    files = edit(lab)["files"]
    files["workflow"] = "# local defaults\n" + files["workflow"].replace("    model: ''\n", "").replace(
        "loop_limit: 3\n", ""
    )
    files["project"] = "# local branch\n" + files["project"].replace("slots: 1\n", "").replace(
        "    branch: main\n", ""
    )
    rev = save(lab, files)
    cfg = config(lab)["config"]
    if target == "workflow":
        cfg["workers"]["Developer"]["effort"] = "low"
        expected = files["workflow"].replace("effort: high", "effort: low", 1)
    else:
        cfg["name"] = "Different"
        expected = files["project"].replace("name: 'Test'", "name: 'Different'")
    draft = edit(lab, "format", config=cfg, files=files)["files"]
    assert draft == {**files, target: expected}
    lab.operator("configure", revision=rev, config=cfg)
    assert edit(lab)["files"] == draft


def test_reject_older_yaml_directive(tmp_path):
    lab = Lab(tmp_path)
    files = edit(lab)["files"]
    files["workflow"] = "%YAML 1.1\n---\n" + files["workflow"]
    with pytest.raises(Error, match="YAML 1.2|text keys"):
        save(lab, files)


def test_simpler_template_only_reaches_cards_that_have_not_started(tmp_path, monkeypatch):
    old = Project.parse(project())
    old["steps"]["develop"]["prompt"] = "Earlier instructions. {{choices}}"
    old["pipelines"]["develop"]["states"]["develop"]["stackable"] = False
    template = documents.render({**old, "schedules": documents.seed()["schedules"]})["workflow"]
    with monkeypatch.context() as m:
        new_templates(m, {"workflow": template})
        lab = Lab(tmp_path, **old)
        pair = edit(lab)["files"]
        pair["workflow"] = "# Our instructions\n" + pair["workflow"].replace("effort: high", "effort: low", 1)
        save(lab, pair)
        first = lab.create()
        second = lab.create(links={"task": "work:waiting"})
        lab.engine.tick()
        pinned = lab.board()[first]["snapshot"]
        assert pinned and not lab.board()[second]["snapshot"]
        assert "Earlier instructions." in lab.active("Developer")["context"]["step_prompt"]
    before = config(lab)["config"]
    merged = edit(lab, "merge", file="workflow", files=pair)
    assert not merged["conflicts"] and merged["text"].startswith("# Our instructions\n")
    saved = {**pair, "workflow": merged["text"]}
    save(lab, saved, merged={"workflow": merged["template"]})
    after = config(lab)["config"]
    assert {k for k in before if before[k] != after[k]} == {"steps", "pipelines"}
    assert after["workers"]["Developer"]["effort"] == "low"
    assert edit(lab, "merge", file="workflow", files=saved)["text"] == saved["workflow"]
    assert lab.board()[first]["snapshot"] == pinned
    lab.act("Developer")
    assert lab.active("Reviewer")["card"] == first
    lab.act("Reviewer", "accept")
    new = lab.active("Developer")
    assert new["card"] == second and "checks" not in new["config"]
    assert new["config"]["publications"] == {"ready": "delivery", "report": "report"}
    assert lab.board()[second]["snapshot"]["steps"]["develop"] == after["steps"]["develop"]


def test_shared_prompt_and_pipeline_update_is_explicit_and_preserves_local_settings(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    assert edit(lab, "updates") is None
    local = ["schedules.intake.prompt", "schedules.plan.prompt"]  # Lab disables schedules.
    assert edit(lab, "status") == {"pending": [], "different": local}
    original = edit(lab)["files"]
    custom = original["workflow"].replace("effort: high", "effort: low", 1)
    save(lab, {**original, "workflow": custom})
    installed = (
        documents.installed("workflow")
        .replace("You are a project Worker.", "Follow the revised checklist.")
        .replace("stackable: true", "stackable: false", 1)
    )
    new_templates(monkeypatch, {"workflow": installed})
    assert edit(lab, "updates") == {"changed": ["base_prompts.common", "pipelines.develop"], "edited": []}
    assert edit(lab, "status") == {
        "pending": ["workflow"],
        "different": ["base_prompts.common", "pipelines.develop", *local],
    }
    first = lab.create()
    second = lab.create(links={"task": "work:second"})
    lab.engine.tick()
    assert "You are a project Worker." in lab.trace[-1]["prompt"]
    preview = edit(lab, "merge", file="workflow")
    assert preview["conflicts"] == 0
    assert preview["text"] == custom.replace(
        "You are a project Worker.", "Follow the revised checklist."
    ).replace("stackable: true", "stackable: false", 1)
    assert edit(lab)["files"]["workflow"] == custom
    save(lab, {**original, "workflow": preview["text"]}, merged={"workflow": preview["template"]})
    assert edit(lab, "updates") is None
    assert edit(lab, "status") == {"pending": [], "different": local}
    assert "You are a project Worker." in lab.board()[first]["snapshot"]["base_prompts"]["common"]
    lab.act("Developer")
    assert "You are a project Worker." in lab.trace[-1]["prompt"]
    lab.act("Reviewer", "accept")
    assert lab.active("Developer")["card"] == second
    assert "Follow the revised checklist." in lab.trace[-1]["prompt"]


def test_edited_prompt_gets_review_even_for_disjoint_lines(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    repair_profile(lab)
    files = edit(lab)["files"]
    ours = files["workflow"].replace("You are a project Worker.", "Check our project checklist.")
    rev = save(lab, {**files, "workflow": ours})
    assert "base_prompts.common" in edit(lab, "status")["different"]
    updated = documents.installed("workflow").replace(
        "Project instructions refine", "Our instructions refine"
    )
    new_templates(monkeypatch, {"workflow": updated})
    assert edit(lab, "updates")["edited"] == ["base_prompts.common"]
    result = edit(lab, "merge", file="workflow")
    assert result.pop("conflicts") == 1
    conflict = documents.CONFLICT.search(result["text"])
    assert "Check our project checklist." in conflict[1] and "Our instructions refine" in conflict[2]
    assert "github:" not in conflict[2]
    run = lab.operator("request_merge", file="workflow", revision=rev, ours=ours, **result)
    lab.act("RepairService", raw=json.dumps({"resolutions": [conflict[2]], "reason": "Keep both changes."}))
    proposal = lab.service.read("merge_proposal", dict(run=run, project=lab.project, text=result["text"]))
    assert proposal["text"] == ours.replace("Project instructions refine", "Our instructions refine")
    assert edit(lab)["files"]["workflow"] == ours


def test_workflow_requires_its_own_complete_base_prompts():
    cfg = Project.parse(project())
    files = documents.render(cfg)
    files["workflow"] = files["workflow"].split("\nbase_prompts:")[0]
    with pytest.raises(Error, match="Base prompts"):
        documents.parse(files)
    for invalid in ("", " " * 12, "a" * 32001):
        with pytest.raises(Error):
            Project.parse({**cfg, "base_prompts": {**cfg["base_prompts"], "common": invalid}})
    with pytest.raises(Error):
        Project.parse({**cfg, "base_prompts": {**cfg["base_prompts"], "RepairService": "New rules"}})


def test_review_changes_to_a_custom_pipeline_without_replacing_other_routes():
    base = documents.installed("workflow")
    ours = base.replace("stackable: true", "stackable: false", 1)
    incoming = base.replace(
        "        operation: develop\n", "        operation: develop\n        stackable: true\n", 1
    )
    assert documents.workflow_updates(ours, base, incoming) == {("pipelines", "develop"): True}
    draft = documents.merge("workflow", ours, base, incoming)
    [(local, combined)] = documents.CONFLICT.findall(draft)
    assert "stackable: false" in local and "stackable: false" in combined
    assert "  report:\n    input:" not in combined
    pair = documents.render(Project.parse(project()))
    for index in (1, 2):
        text = documents.CONFLICT.sub(lambda match: match[index], draft)
        cfg = documents.parse({**pair, "workflow": text})
        states = cfg["pipelines"]["develop"]["states"]
        assert not states["decision"]["stackable"]
        assert bool(states["develop"].get("stackable")) == (index == 2)


def test_project_priority_defaults_and_validation(tmp_path):
    lab = Lab(tmp_path)
    files = edit(lab)["files"]
    assert "priority: 1" in files["project"]
    old = {**files, "project": files["project"].replace("priority: 1\n", "")}
    documents.validate_base("project", old["project"])
    cfg = documents.parse(old)
    assert cfg["priority"] == 1
    assert documents.render(cfg, old) == old
    cfg["priority"] = 9999
    save(lab, documents.render(cfg, old))
    assert config(lab)["config"]["priority"] == 9999
    for invalid in (0, -1, 10000, 1.5, True, "9"):
        with pytest.raises(Error, match="project priority"):
            Project.parse({**cfg, "priority": invalid})


def test_legacy_template_without_optional_project_settings():
    template = documents.installed("project")
    for key in ("project_scratch_directory", "priority", "card_prefix", "github_card_name"):
        template = "".join(line for line in template.splitlines(True) if not line.startswith(key + ":"))
    documents.validate_base("project", template)


def test_saved_project_before_workspace_setting(tmp_path, monkeypatch):
    old = documents.installed("project").replace("project_scratch_directory: ''\n", "")
    with monkeypatch.context() as m:
        new_templates(m, {"project": old})
        files = documents.render(Project.parse(project()))
        files["project"] = files["project"].replace("project_scratch_directory: ''\n", "")
        lab = Lab(tmp_path)
        key = lab.service.projects.create(documents.parse(files), files=files)
    history = History(lab.store, key)
    cfg = history.document()
    assert cfg["project_scratch_directory"] == ""
    assert history.revision() == history.git("rev-parse", "HEAD")
    assert documents.render(cfg, files) == files
    cfg["project_scratch_directory"] = str(tmp_path)
    assert documents.parse(documents.render(cfg, files)) == cfg


def test_typed_resources_and_old_project_files(tmp_path):
    cfg = Project.parse(
        project(
            resources=[
                dict(type="github_repository", name="demo/project", branch="stable"),
                dict(
                    type="github_repository",
                    name="demo/docs",
                    branch="release/2",
                    identities={"Reviewer": "default"},
                ),
            ],
            project_scratch_directory="/scratch",
            backup=dict(name="demo/config"),
        )
    )
    pair = documents.render(cfg)
    assert documents.parse(pair) == cfg
    assert "type" not in cfg["backup"]
    assert "resources:" not in pair["workflow"]

    def legacy(text):
        return (
            text.replace("resources:", "repositories:")
            .replace("project_scratch_directory:", "workspace_root:")
            .replace("    type: github_repository\n", "")
            .replace("# Project scratch directory.", "# Cards scratch directory.")
            .replace(
                "# Project resources. Example entry: {type: github_repository, name: owner/repo, branch: main}",
                "# Work repositories, registered App aliases and per-Worker defaults. Keep keys in Hermes.",
            )
        )

    base = legacy(documents.installed("project"))
    documents.validate_base("project", base)
    old = {
        **pair,
        "project": legacy(pair["project"]).replace("branch: stable", "branch: stable  # production"),
    }
    assert documents.parse(old) == cfg
    assert documents.render(cfg, old) == old

    # Restore a real Git backup with both the original file and old template base.
    lab, _, remote = setup(tmp_path)
    history = History(lab.store, lab.project)
    history.commit("project.yaml", old["project"], "Old resource list")
    history.commit(".galere/templates/project.yaml", base, "Previous template")
    history.commit("workflow.yaml", old["workflow"], "Saved workflow")
    history.git("push", str(remote), "HEAD:refs/heads/galere/active")
    restored = lab.service.projects.restore({"apps": cfg["apps"], "backup": {"name": "demo/config"}})
    with lab.store.transaction(read=True) as tx:
        assert tx.project(restored)["config"] == cfg
    assert History(lab.store, restored).files() == old

    merged = documents.merge("project", old["project"], base, documents.installed("project"))
    assert documents.parse({**pair, "project": merged}) == cfg
    changed = documents.render({**cfg, "slots": 2}, old)
    assert documents.parse(changed) == {**cfg, "slots": 2}
    for text in (merged, changed["project"]):
        assert "# production" in text and "workspace_root:" not in text and "repositories:" not in text
        assert "Cards scratch directory" not in text
        assert text.count("type: github_repository\n") == 2


def test_reject_ambiguous_or_unsupported_resources():
    pair = documents.render(Project.parse(project()))
    with pytest.raises(Error, match="Use only resources"):
        documents.parse({**pair, "project": pair["project"] + "\nrepositories: []\n"})
    with pytest.raises(Error, match="resources.0.type"):
        documents.parse({**pair, "project": pair["project"].replace("    type: github_repository\n", "", 1)})
    with pytest.raises(Error, match="resources.0.type"):
        documents.parse({**pair, "project": pair["project"].replace("type: github_repository", "type: wiki")})


def test_legacy_config_and_reserved_worker_keep_their_resources(tmp_path):
    from galere import workspace

    def downgrade(data):
        data["repositories"] = data.pop("resources")
        for r in data["repositories"]:
            del r["type"]

    lab = Lab(
        tmp_path / "data",
        repositories=[dict(name="demo/project"), dict(name="demo/docs", branch="release")],
        workspace_root=str(tmp_path),
    )
    cfg = config(lab)["config"]
    expected = [dict(r) for r in cfg["resources"]]
    downgrade(cfg)
    cfg["workspace_root"] = cfg.pop("project_scratch_directory")
    with lab.store.transaction() as tx:
        tx.execute("UPDATE projects SET config=? WHERE id=?", json.dumps(cfg), lab.project)
    card = lab.create()
    lab.engine.tick()
    run = lab.active("Developer")
    assert workspace.directory(lab.store, run) == tmp_path / "cards" / card / "Developer"
    assert run["context"]["project"]["resources"] == expected
    downgrade(run["context"]["project"])
    with lab.store.transaction() as tx:
        tx.execute("UPDATE runs SET context=? WHERE id=?", json.dumps(run["context"]), run["id"])
    lab.boot()
    with lab.store.transaction(read=True) as tx:
        assert tx.run(run["id"])["context"]["project"]["resources"] == expected
        assert tx.project(lab.project)["config"]["resources"] == expected
