"""Compare read-only examples with dispatch using identical safe facts."""

from copy import deepcopy

import pytest

from galere import cards, logs, prompts, protocol, staff
from galere import instruction_preview as samples
from galere import prompt_templates as templates
from galere.store import Error

from .fake import Lab, project
from .test_cards import change
from .test_steps import defaults

SCHEDULES = {
    "plan": {"assignment": "plan", "agent": "Architect", "cron": "0 0 * * *", "prompt": "Plan a release."},
    "routine": {"agent": "Developer", "cron": "0 0 * * *", "prompt": "Check the docs."},
    "staff": {"agent": "GitHubManager", "cron": "0 0 * * *", "prompt": "Scan the intake label."},
}


def preview(lab, mode, *, scope="saved", **data):
    return lab.service.read("instructions", {"project": lab.project, "scope": scope, "mode": mode, **data})


def show(lab, mode, **data):
    return preview(lab, mode, **data)["messages"][0]["content"]


def saved(lab):
    with lab.store.transaction(read=True) as tx:
        return tx.project(lab.project)


def captured(lab, card):
    with lab.store.transaction(read=True) as tx:
        return {"scope": "captured", "card": card, "capture": tx.card(card)["snapshot"]["revision"]}


def normalize_worker(run, *, revision=None):
    run = deepcopy(run)
    ctx = run["context"]
    cfg = run["config"]
    ctx["project"] = {**samples.PROJECT, "instructions": ctx["project"]["instructions"]}
    if revision:
        cfg["version"] = revision
    run["id"] = "sample-run"
    run["request"] = samples.REQUEST
    return run


def test_preview_draft_saved_and_captured_across_restart_and_plugin_update(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    change(lab, lambda cfg: cfg["prompt_templates"].update(role_developer="Captured goal."))
    change(lab, lambda cfg: cfg["workers"]["Developer"].update(prompt=""))
    old = saved(lab)
    draft = deepcopy(old["config"])
    draft["instructions"] = "Draft project policy."
    draft["prompt_templates"]["role_developer"] = "Draft goal. password=example-only"
    draft_args = {"scope": "draft", "revision": old["revision"], "config": draft}
    response = preview(lab, "step", **draft_args)
    assert "Draft project policy." in response["messages"][0]["content"]
    assert "Draft goal. [redacted]" in response["messages"][0]["content"]
    assert "example-only" not in str(response)
    assert response["templates"]["role_developer"] == "project"
    assert "Draft project policy." not in show(lab, "step")
    assert saved(lab)["revision"] == old["revision"] and not lab.board()

    card = lab.create()
    original = lab.engine.reserve_next(lab.project)
    capture = captured(lab, card)
    text = show(lab, "step", **capture)
    run = normalize_worker(original)
    run["context"].update(
        links={"task": "work:sample"},
        dependencies=[{"task": f"https://github.com/{samples.REPO}/issues/9"}],
        evidence="<sample acceptance evidence>",
    )
    assert text == prompts.worker(run, "<sample Worker memory>", samples.CHECKOUTS)
    assert "Captured goal." in text
    assert "work:X" not in text
    assert not lab.pending

    change(lab, lambda cfg: cfg["prompt_templates"].update(role_developer="New saved goal."))
    monkeypatch.setattr(prompts, "VERSION", "future-plugin")
    lab.boot()
    assert show(lab, "step", **capture) == text
    with pytest.raises(Error, match="project changed"):
        show(lab, "step", **draft_args)
    assert "New saved goal." in show(lab, "step")
    new_card = lab.create(priority=9)
    with lab.store.transaction() as tx:
        cards.bind(tx, tx.card(new_card), tx.project(lab.project))
    assert "New saved goal." in show(lab, "step", **captured(lab, new_card))
    other = lab.service.projects.create(project(name="Another project"))
    with pytest.raises(Error, match="from this project"):
        lab.service.read("instructions", {**capture, "project": other, "mode": "step"})
    assert not any(item["operation"] == "github.writes" for item in lab.trace)


@pytest.mark.parametrize(
    "mode,position,phrase",
    [
        ("conflict", "review", "keep_approval"),
        ("retry", "review", "Choose accept, decline, blocked."),
        ("fresh_review", "review", "fresh"),
        ("restart_review", "review", "restart"),
        ("recovery", "develop", "delivery_heads"),
        ("rework", "develop", "https://github.com/example/widget/actions/runs/50"),
        ("quiet_resume", "develop", "sample continuation"),
        ("dialogue", "review", "<sample operator message>"),
    ],
)
def test_worker_conditions_use_the_actual_renderer(tmp_path, mode, position, phrase):
    lab = Lab(tmp_path)
    card = lab.create()

    # Supply the same safe facts to actual reservations, selecting the existing
    # run shape before normalizing transient input in prompts.worker.
    with lab.store.transaction() as tx:
        row = tx.card(card)
        row["source"] = samples.ISSUE
        row["links"] = {"task": samples.ISSUE}
        cards.bind(tx, row, tx.project(lab.project))
        row["snapshot"]["state"] = position
        name = "Reviewer" if position == "review" else "Developer"
        run = lab.engine._reserve(tx, lab.project, name, card=row)
    run = normalize_worker(run)
    ctx = run["context"]
    ctx.update(
        dependencies=[{"task": f"https://github.com/{samples.REPO}/issues/9"}],
        evidence="<sample acceptance evidence>",
    )
    if position == "review":
        ctx["links"]["delivery"] = samples.PULL
    if mode == "conflict":
        ctx["conflict"] = {
            "url": samples.PULL,
            "base": "5" * 40,
            "preceding_heads": ["4" * 40],
            "evidence": {"pulls": {samples.PULL: {"head": "2" * 40, "approved_head": "1" * 40}}},
            "heads": {samples.PULL: "3" * 40},
        }
    elif mode == "retry":
        run["purpose"] = "resend"
        ctx["feedback"] = {
            "fault": protocol.failure_facts(protocol.InvalidReply("/status", "Rejected", code="status")),
            "findings": "<sample prior findings>",
        }
    elif mode == "fresh_review":
        ctx["fresh_review"] = True
    elif mode == "restart_review":
        ctx["restart_review"] = {"task": samples.ISSUE, "delivery": samples.PULL}
    elif mode == "recovery":
        ctx["recovery"] = {samples.PULL: {"recorded": "1" * 40, "observed": "2" * 40}}
    elif mode == "rework":
        ctx["feedback"] = {
            "rework": {
                "url": samples.PULL,
                "head": "2" * 40,
                "repository": samples.REPO,
                "branch": "main",
                "base": "1" * 40,
                "ci": {
                    "name": "Tests",
                    "state": "failed",
                    "url": f"https://github.com/{samples.REPO}/actions/runs/50",
                },
                "landed": [],
            }
        }
    elif mode == "quiet_resume":
        ctx["quiet_host"] = {"max_busy_cpus": 1}
        ctx["feedback"] = {"findings": "<sample continuation after a quiet host wait>"}
    elif mode == "dialogue":
        run["purpose"] = "dialogue"
        ctx.pop("step_prompt")
        ctx["input"] = "<sample operator message>"
    text = show(lab, mode, pipeline="develop", position=position)
    assert phrase.lower() in text.lower()
    assert text == prompts.worker(run, "<sample Worker memory>", samples.CHECKOUTS)


@pytest.mark.parametrize("job", ["plan", "routine"])
def test_worker_schedule_matches_reservation(tmp_path, job):
    lab = Lab(tmp_path, schedules=SCHEDULES)
    schedule = SCHEDULES[job]
    with lab.store.transaction() as tx:
        run = lab.engine._reserve(tx, lab.project, schedule["agent"], job=job, prompt=schedule["prompt"])
    expected = normalize_worker(run)
    if job == "plan":
        expected["context"]["planning"] = samples.PLANNING
    assert show(lab, "schedule", job=job) == prompts.worker(expected, "", samples.CHECKOUTS)


@pytest.mark.parametrize(
    "mode,role",
    [
        ("chat", "ProjectManager"),
        ("chat", "Technician"),
        ("mention", "GitHubManager"),
        ("mention", "RepairService"),
        ("staff_schedule", "GitHubManager"),
        ("staff_schedule", "Technician"),
        ("repair", "RepairService"),
        ("proposal", "RepairService"),
    ],
)
def test_staff_example_matches_chat_or_reservation(tmp_path, mode, role):
    lab = Lab(tmp_path, schedules=SCHEDULES)
    local = role in ("Technician", "RepairService")
    scope = "installation" if local else "saved"
    job = ("technician" if local else "staff") if mode == "staff_schedule" else None
    review = samples.REPAIR if mode == "repair" else None
    topic = {"topic": "sample-topic"} if mode == "mention" else None
    merge = None
    if mode == "proposal":
        merge = {
            "project": lab.project,
            "case": {
                "file": "workflow.yaml",
                "base": "prompt: A",
                "ours": "prompt: B",
                "installed": "prompt: C",
                "merged": "<<<<<<< draft\nprompt: B\n=======\nprompt: C\n>>>>>>> installed",
            },
        }
    texts = templates.installation(lab.store.root)
    choice = {"scope": scope, "role": role}
    if job:
        choice["job"] = job
    result = preview(lab, mode, **choice)
    if mode == "chat":
        cfg = saved(lab)["config"] if not local else {"staff": {role: {"prompt": ""}}}
        text = prompts.staff_chat(role, {**cfg, **samples.PROJECT}, installation=texts if local else None)
    else:
        with lab.store.transaction() as tx:
            run = lab.engine._reserve(
                tx,
                "" if local else lab.project,
                role,
                job=job,
                prompt=SCHEDULES[job]["prompt"] if job == "staff" else "",
                review=review,
                conversation=topic,
                merge=merge,
            )
        run["id"] = "sample-run"
        commands = None
        if not local:
            run["context"]["project"].update(samples.PROJECT)
        if role == "GitHubManager":
            commands = {samples.REPO: f"gh issue list --repo {samples.REPO}"}
        text = prompts.staff(run, github_commands=commands)
    assert result["messages"][0]["content"] == logs.redact(text)
    if mode == "proposal":
        assert "tools" not in result and result["restrictions"] == templates.installed(
            texts, "repair_merge_only"
        )
    else:
        assert result["tools"] == [staff.tool_schema(texts)]
        if review:
            assert result["first_read"] == {"action": "repairs", "data": {"id": review}}
            assert set(result["help"]) == {
                "help",
                "repairs",
                "health",
                "history",
                "prepare",
                "propose",
                "assess",
            }


def test_installation_edit_conflict_validation_and_independent_capture(tmp_path):
    lab = Lab(tmp_path)
    read = lab.service.read
    write = lab.service.operator
    with lab.store.transaction() as tx:
        old_staff = lab.engine._reserve(tx, "", "RepairService", review=samples.REPAIR)
    old_local = lab.engine.reserve_local("<sample local task>")
    unchanged = saved(lab)["revision"]

    staff_form = read("installation_instructions", {"kind": "staff"})
    args = {"kind": "staff", "name": "repair_review", "revision": staff_form["revision"]}
    with pytest.raises(Error, match="Expected slots"):
        write("installation_instructions", {**args, "text": "Missing slots."})
    assert read("installation_instructions", {"kind": "staff"}) == staff_form
    saved_staff = write(
        "installation_instructions", {**args, "text": "New review {{repair}} {{read_id}} {{replaces}}."}
    )
    with pytest.raises(Error, match="changed"):
        write("installation_instructions", {**args, "text": None})
    assert saved_staff["entries"]["repair_review"]["overridden"]
    assert "New review" not in prompts.staff(old_staff)
    assert "New review" in show(lab, "repair", scope="installation", role="RepairService")

    args = {"kind": "standalone", "name": "ollama", "revision": "absent"}
    write("installation_instructions", {**args, "text": "Standalone wording. Ask for the answer."})
    local = preview(lab, "standalone", scope="installation")
    assert local["messages"][0]["content"] == "Standalone wording. Ask for the answer."
    assert templates.local_system(old_local["context"]) != local["messages"][0]["content"]
    assert saved(lab)["revision"] == unchanged
    assert (
        not lab.board()
        and not lab.pending
        and not any(item["operation"] == "github.writes" for item in lab.trace)
    )
    with pytest.raises(Error, match="default Hermes"):
        read("instructions", {"scope": "installation", "mode": "standalone"}, lab.profile)
    restored = write(
        "installation_instructions",
        {**args, "kind": "staff", "name": "repair_review", "revision": saved_staff["revision"], "text": None},
    )
    assert not restored["entries"]["repair_review"]["overridden"]


@pytest.mark.parametrize(
    "mode,pipeline,position",
    [("approval_changed", "report", "propose"), ("reassess", "umbrella", "assess")],
)
def test_architect_feedback_matches_dispatched_turn_and_keeps_captured_wording(
    tmp_path, mode, pipeline, position
):
    from . import test_planning, test_reports
    from .fake import ISSUE

    wording = "Captured evidence changed."
    private_finding = "Private evidence from the edited publication."
    cfg = defaults()
    cfg["prompt_templates"][mode] = wording
    if mode == "approval_changed":
        lab = Lab(tmp_path, **cfg)
        card = test_reports.start(lab)
        lab.forge.issues[ISSUE]["comments_log"][0]["body"] += "\n" + private_finding
        test_reports.propose(lab)
    else:
        cfg.pop("schedules")
        lab, card, _, report = test_planning.candidate(tmp_path, **cfg)
        lab.t = 1010
        test_planning.approve(lab, card)
        lab.t = 1020
        report["body"] += "\n" + private_finding
        lab.reconcile_sources()
        lab.engine.tick(timers=False)
    actual = lab.active("Architect")
    assert actual["context"]["feedback"][mode] is True
    assert wording in lab.trace[-1]["prompt"]
    position_args = {"pipeline": pipeline, "position": position}
    capture = captured(lab, card)
    run = normalize_worker(actual)
    run["config"]["model"] = cfg["workers"]["Architect"]["model"]
    context = run["context"]
    context.update(
        links=dict(samples.LINKS),
        dependencies=[{"task": f"https://github.com/{samples.REPO}/issues/9"}],
        evidence="<sample acceptance evidence>",
    )
    if mode == "approval_changed":
        context["links"]["report"] = samples.ISSUE + "#issuecomment-1"
        context["leave_unchanged"] = [f"https://github.com/{samples.REPO}/issues/12"]
    else:
        context["assessment"] = samples.ASSESSMENT
    lab.boot()
    expected = prompts.worker(run, "<sample Worker memory>", samples.CHECKOUTS)
    result = preview(lab, mode, **position_args, **capture)
    assert result["messages"][0]["content"] == expected
    assert result["templates"][mode] == "project"
    assert private_finding not in str(result)

    current = saved(lab)
    draft = deepcopy(current["config"])
    draft["prompt_templates"][mode] = "Draft evidence changed."
    edited = preview(lab, mode, scope="draft", revision=current["revision"], config=draft, **position_args)
    assert "Draft evidence changed." in edited["messages"][0]["content"]
    assert edited["templates"][mode] == "project"
    assert show(lab, mode, **position_args) == expected
    assert preview(lab, mode, **position_args, **capture) == result
    assert saved(lab) == current


@pytest.mark.parametrize("external,code", [(False, "external"), (True, "signed_report")])
def test_report_retry_preview_uses_the_field_from_validation(tmp_path, external, code):
    from .fake import ISSUE
    from .test_manager import intake
    from .test_reports import REPORT, comment

    lab = Lab(tmp_path)
    if external:
        card = intake(lab)
        comment(lab, REPORT, "example[bot]", "Unsigned sample report.", 1)
        links = {"task": ISSUE, "report": REPORT}
    else:
        card = lab.create()
        lab.engine.dispatch()
        links = {"task": "work:X", "report": "work:report"}
    lab.act("Developer", "report", links=links)
    run = lab.active("Developer")
    fault = run["context"]["feedback"]["fault"]
    assert fault["code"] == code
    expected = protocol.correction(run["context"]["prompt_templates"], run["context"]["contract"], fault)
    current = saved(lab)
    scopes = (
        captured(lab, card),
        {"scope": "saved"},
        {"scope": "draft", "revision": current["revision"], "config": current["config"]},
    )
    assert expected in lab.trace[-1]["prompt"]
    for scope in scopes:
        result = preview(lab, "retry", correction=code, **scope)
        prompt = result["messages"][0]["content"]
        assert expected in prompt
        assert result["templates"]["reply_" + code] == "project"
        assert ('"task":"work:sample"' in prompt) == (not external)
        assert ('"task":"' + samples.ISSUE + '"' in prompt) == external
        delivery_requirement = "Required fields · links.delivery"
        assert (delivery_requirement in prompt) == external
        assert code in result["corrections"]


def test_required_retry_requires_a_configured_field(tmp_path):
    from .fake import ISSUE, PR
    from .test_manager import intake

    lab = Lab(tmp_path)
    position = {"pipeline": "develop", "position": "review"}
    with pytest.raises(Error, match="applicable"):
        preview(lab, "retry", correction="required", **position)
    result = preview(lab, "retry", **position)
    for code in ("required", "external", "signed_report", "draft_delivery", "objective"):
        assert code not in result["corrections"]

    change(
        lab, lambda config: config["steps"]["review"]["choices"]["accept"].update(require=["links.checks"])
    )
    card = intake(lab)
    lab.forge.publish(lab.active("Developer"))
    delivery = {"task": ISSUE, "delivery": PR}
    lab.act("Developer", "ready", links=delivery)
    lab.act("Reviewer", "accept", links=delivery)
    run = lab.active("Reviewer")
    fault = run["context"]["feedback"]["fault"]
    assert fault["code"] == "required" and fault["field"] == "/links/checks"
    expected = protocol.correction(run["context"]["prompt_templates"], run["context"]["contract"], fault)
    current = saved(lab)
    draft = deepcopy(current["config"])
    draft["steps"]["review"]["choices"]["accept"]["require"] = ["links.checks"]
    scopes = (
        {"scope": "saved"},
        captured(lab, card),
        {"scope": "draft", "revision": current["revision"], "config": draft},
    )
    for scope in scopes:
        result = preview(lab, "retry", correction="required", **position, **scope)
        assert expected in result["messages"][0]["content"]
        assert "required" in result["corrections"]
    draft["steps"]["review"]["choices"]["accept"]["require"] = []
    result = preview(lab, "retry", **position, **scopes[-1])
    assert "required" not in result["corrections"]
