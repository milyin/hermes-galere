"""Model instruction provenance and negative examples for the PR check."""

import pytest

from galere import cards, prompts
from galere.instruction_preview import PULL
from galere.manager import Manager
from galere.store import Error

from .fake import ISSUE, PR, Lab
from .prompt_boundaries import ROOT, problems
from .test_cards import change
from .test_instruction_preview import captured, preview, show
from .test_manager import intake


def test_reviewed_boundaries():
    changed = list(problems())
    assert not changed, (
        "Model instruction routes changed. Put authored text in galere/templates/workflow.yaml "
        "or a versioned resource in galere/prompts/. See docs/TESTING.md.\n" + "\n".join(changed)
    )


@pytest.mark.parametrize(
    ("path", "before", "after", "route"),
    [
        (
            "galere/ollama_prompts.py",
            'followup = render("ollama_limit")',
            'followup = render("ollama_limit") + " Sum up now."',
            "components",
        ),
        (
            "galere/ollama.py",
            "messages.append(turn.followup)",
            'messages.append(dict(role="user", content="Use " + "the short form."))',
            "_execute",
        ),
        (
            "galere/prompts.py",
            "feedback = protocol.turn_feedback(ctx)",
            "feedback = protocol.turn_feedback(ctx)\n    blocks.append(f\"Notify {p['operator']} first.\")",
            "worker",
        ),
        (
            "galere/prompt_templates.py",
            'texts = {"recovery_example_head": text}',
            'texts = {"recovery_example_head": text or "Put the revision here."}',
            "recovery_example_head",
        ),
        (
            "galere/staff.py",
            'installed(texts, "tool_data")',
            'installed(texts, "tool_data") + " Check the latest report."',
            "tool_schema",
        ),
        (
            "galere/prompt_templates.py",
            "return installed(texts, self.key)",
            'return installed(texts, self.key) + (" Retry with ten results." if self.key == "forum_limit" else "")',
            "FollowUp.installation_instruction",
        ),
        (
            "galere/forum.py",
            'raise FollowUp("forum_limit")',
            'raise FollowUp("forum_limit", "Retry with ten results.")',
            "Staff follow-up",
        ),
        (
            "galere/manager.py",
            'RetryLater("github_verify", "GitHub could not confirm a prerequisite.")',
            'RetryLater("github_verify", "GitHub could not confirm a prerequisite. Try closing the issue again now.")',
            "Staff follow-up",
        ),
        (
            "galere/manager.py",
            'raise AgreementFollowUp("github_review_again", "The recovered PR changed.")',
            'raise InvalidAgreement("The recovered PR changed. Start over immediately.")',
            "Agreement refusal",
        ),
        (
            "galere/manager.py",
            'raise AgreementFollowUp("github_review_again", "The recovered PR changed.")',
            'raise AgreementFollowUp("github_review_again", "The recovered PR changed. Start over immediately.")',
            "Staff follow-up",
        ),
        (
            "galere/manager.py",
            '"github_independent", "The accepted review was superseded by newer signed Reviewer feedback."',
            '"github_independent", "The accepted review was superseded by newer signed Reviewer feedback. Check the feedback now."',
            "Staff follow-up",
        ),
        (
            "galere/repairs.py",
            'return self.cause.installation_instruction(texts) + " " + retry',
            'return "Restart the gateway now. " + self.cause.installation_instruction(texts) + " " + retry',
            "RetainedRepair.installation_instruction",
        ),
        (
            "galere/scheduler.py",
            'feedback = dict(protocol.turn_feedback(run["context"]), fault=fault)',
            'feedback = dict(protocol.turn_feedback(run["context"]), fault=fault, findings=reason)',
            "_retry",
        ),
        (
            "galere/scheduler.py",
            "return _last_review(tx, row)",
            'review = _last_review(tx, row)\n    review["context"]["feedback"] = {"findings": reason}\n    return review',
            "classified feedback",
        ),
        (
            "ui/configuration.jsx",
            "?? catalog.role_prompts[role]",
            "?? ('File ' + 'a summary.')",
            "role default",
        ),
    ],
)
def test_new_instruction_route_fails(path, before, after, route):
    source = (ROOT / path).read_text(encoding="utf-8")
    assert before in source
    changes = list(problems(overrides={path: source.replace(before, after, 1)}))
    assert any(line.startswith(path + ":") and line.endswith(" · " + route) for line in changes)


def test_follow_up_discovery_tracks_transitive_subclasses_and_import_aliases():
    producer = "galere/github.py"
    caller = "galere/manager.py"
    overrides = {
        producer: (ROOT / producer).read_text(encoding="utf-8")
        + """
class DeferredClosure(RetryLater):
    def installation_instruction(self, texts):
        return "Try again now."
""",
        caller: (ROOT / caller).read_text(encoding="utf-8")
        + """
def retry_closure(fact):
    from .github import DeferredClosure as Deferred

    raise Deferred("github_verify", fact)
""",
    }
    changes = list(problems(overrides=overrides))
    assert any(line.startswith(caller + ":") and line.endswith(" · Staff follow-up") for line in changes)
    assert any(
        line.startswith(producer + ":")
        and line.endswith(" · literal in DeferredClosure.installation_instruction")
        for line in changes
    )


def test_resource_edits_ui_text_and_operator_diagnostics_do_not_change_routes():
    path = "galere/manager.py"
    source = (ROOT / path).read_text(encoding="utf-8")
    assert 'raise Error("The card is held or busy.")' in source
    assert not list(
        problems(
            overrides={
                path: source.replace("The card is held or busy.", "The card is already busy."),
                "galere/templates/workflow.yaml": "a prompt edit belongs here",
                "ui/configuration.jsx": (ROOT / "ui/configuration.jsx")
                .read_text(encoding="utf-8")
                .replace("Apply to draft", "Apply these edits"),
            }
        )
    )


def test_registered_staff_forum_limits_use_scoped_resources_and_keep_facts(tmp_path, monkeypatch):
    import json

    from .test_forum import install_overrides, registered_handler

    lab = Lab(tmp_path)
    install_overrides(lab, forum_limit="Reviewed limit.", forum_type="Reviewed type.")
    lab.operator("forum.create", body="@GitHubManager review this test")
    lab.engine.tick()
    reserved = lab.active("GitHubManager")
    install_overrides(lab, forum_limit="Updated limit.", forum_type="Updated type.")
    handler = registered_handler(lab, lab.profile)

    def list_forum(**data):
        return json.loads(handler(dict(action="forum.list", data=data)))

    monkeypatch.setenv("GALERE_STAFF_RUN", reserved["id"])
    for limit, guidance in (("Reviewed limit.", "Reviewed type."), ("Updated limit.", "Updated type.")):
        assert list_forum(limit=101) == {"ok": False, "error": limit}
        assert list_forum(limit=100)["ok"]
        assert list_forum(query=1) == {"ok": False, "error": f"query requires text. {guidance}"}
        monkeypatch.delenv("GALERE_STAFF_RUN", raising=False)


def test_recovery_example_uses_saved_draft_and_captured_resources(tmp_path):
    lab = Lab(tmp_path)
    card = intake(lab)
    capture = captured(lab, card)
    with lab.store.transaction(read=True) as tx:
        saved = tx.project(lab.project)
    cfg = saved["config"]
    cfg["prompt_templates"]["recovery_example_head"] = "<locally reviewed SHA example>"
    data = {"pipeline": "develop", "position": "develop"}
    edited = show(lab, "recovery", scope="draft", revision=saved["revision"], config=cfg, **data)
    assert '"<locally reviewed SHA example>"' in edited
    assert "<tested commit SHA>" in show(lab, "recovery", **capture, **data)

    lab.operator("configure", revision=saved["revision"], config=cfg)
    lab.boot()
    assert "<tested commit SHA>" in show(lab, "recovery", **capture, **data)
    published = preview(lab, "recovery", **data)
    assert '"<locally reviewed SHA example>"' in published["messages"][0]["content"]
    assert published["templates"]["recovery_example_head"] == "project"

    reserved = lab.active("Developer")
    reserved["context"]["recovery"] = {PULL: {"observed": "b" * 40}}
    assert "<tested commit SHA>" in prompts.worker(reserved, "", [])

    issue = ISSUE.replace("/1", "/3")
    lab.forge.open(url=issue)
    later = lab.tool("intake", issue=issue)
    with lab.store.transaction() as tx:
        cards.bind(tx, tx.card(later), tx.project(lab.project))
        tx.set_option("delivery-recovery-" + later, {"observations": {PULL: {"observed": "b" * 40}}})
        later_run = lab.engine._reserve(tx, lab.project, "Developer", card=tx.card(later))
    assert "<locally reviewed SHA example>" in prompts.worker(later_run, "", [])


def test_retry_keeps_observations_and_uses_capture_for_instructions(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    change(lab, lambda cfg: cfg["prompt_templates"].update(reply_signed_review="Captured review correction."))
    card = intake(lab)
    lab.forge.publish(lab.active("Developer"))
    links = {"task": ISSUE, "delivery": PR}
    lab.act("Developer", links=links)
    change(lab, lambda cfg: cfg["prompt_templates"].update(reply_signed_review="New review correction."))

    # Simulate the verifier producing different operator diagnostics for the same
    # class of failure. Neither one should enter the Worker instruction slots.
    errors = iter(
        ("Disposition missing. Post a new finding line.", "Finding edited. Replace the signed line.")
    )

    def reject(*args, **kwargs):
        raise Error(next(errors))

    monkeypatch.setattr(Manager, "check_review", reject)
    for expected in ("Disposition missing", "Finding edited"):
        run = lab.active("Reviewer")
        lab.act("Reviewer", "accept", links=links)
        retry = lab.active("Reviewer")
        assert retry["session"] == run["session"]
        assert retry["purpose"] == "resend"
        assert expected in lab.board()[card]["reason"]
        prompt = lab.trace[-1]["prompt"]
        assert "Captured review correction." in prompt
        assert PR in prompt and ISSUE in prompt
        assert "New review correction." not in prompt
        assert "Post a new finding line" not in prompt and "Replace the signed line" not in prompt
    assert "New review correction." in show(
        lab, "retry", pipeline="develop", position="review", correction="signed_review"
    )


def test_quiet_wait_does_not_promote_untagged_diagnostic(tmp_path, monkeypatch):
    from .test_dispatch import QUIET, fake_load

    lab = Lab(tmp_path)
    card = intake(lab)
    lab.act("Developer", "blocked", quiet_host=QUIET, reason="Eight pairs remain.")
    with lab.store.transaction() as tx:
        row = tx.card(card)
        cards.change(tx, row, reason="Provider retry failed. Post a new finding line.", feedback={})
    fake_load(monkeypatch, lambda: [0] * 6)
    lab.t += 60
    lab.engine.dispatch()
    resumed = lab.active("Developer")
    assert resumed["context"]["quiet_host"] == QUIET
    assert "Post a new finding line" not in lab.trace[-1]["prompt"]
