"""Read the same publications as a Worker and the GitHub simulator."""

import json
import re
from copy import deepcopy
from pathlib import Path

import pytest

from galere import documents, publications, roadmap
from galere.github import digest
from galere.manager import Manager
from galere.store import Error

from .fake import HEAD, ISSUE, PR, Lab, item, project
from .test_cards import change
from .test_documents import edit, new_templates, save
from .test_manager import OTHER, intake

CLIENT = "https://github.com/acme/client/issues/42"
API = "https://github.com/acme/api/issues/37"
BUILD = "https://github.com/acme/build/issues/37"
BOT = "example[bot]"
AUTHOR = dict(identity={"demo/project": BOT}, signature="Architect 0.9.0+12345678, codex, test, high")


def signed_issue(body, user=BOT):
    return item(user, ISSUE, body + "\n\n" + AUTHOR["signature"], comments_log=[])


def test_rendered_publications_round_trip(tmp_path):
    lab = Lab(
        tmp_path,
        resources=[
            dict(type="github_repository", name="acme/" + name) for name in ("client", "api", "build")
        ],
    )
    lab.forge.open(CLIENT)
    card = lab.tool("intake", issue=CLIENT)
    lab.engine.tick()
    prompt = lab.trace[-1]["prompt"]
    cfg = lab.active("Developer")["context"]["project"]
    author = lab.active("Developer")["config"]
    mixed, empty, update = re.findall(r"```markdown\n(## Prerequisites.*?)\n```", prompt, re.S)
    guide = (Path(__file__).parents[1] / "docs" / "CARDS.md").read_text()
    for example in (mixed, empty, update):
        assert example in guide
    signature = "\n\n" + author["signature"]
    parent = CLIENT + "0"
    issue = item(BOT, CLIENT, f"For {parent}\n\n{mixed}" + signature, comments_log=[])

    def read():
        result = publications.prerequisites(cfg, issue, [author])
        assert result["status"] == "explicit"
        return result

    facts = read()
    assert facts["source"] == CLIENT and facts["digest"] == digest(issue)
    assert facts["requirements"] == {
        API: dict(merge=False, reason="The client needs the new API."),
        BUILD: dict(merge=True, reason="Only the target build signs packages."),
    }
    note = item(BOT, CLIENT + "#issuecomment-9", f"No longer need {API}.\n\n{update}" + signature)
    issue["comments_log"].append(note)
    assert read()["requirements"] == {BUILD: facts["requirements"][BUILD]}
    assert read()["source"] == note["html_url"]
    issue["comments_log"].append(
        item(
            BOT,
            CLIENT + "#issuecomment-10",
            empty.replace("Prerequisites", "Prerequisites update") + signature,
        )
    )
    assert read()["requirements"] == {}
    note.update(updated_at="2026-12-28T15:00:00Z")
    issue["comments_log"].reverse()
    assert read()["requirements"] == {} and read()["source"].endswith("-10")
    issue.update(body=empty + signature, comments_log=[])
    assert read()["requirements"] == {}
    assert lab.board()[card]["dependencies"] == []

    ref = re.search(r"^Refs .*", prompt, re.M)[0]
    example = guide.split("### Publish prerequisites and delivery references")[1]
    links = json.loads(re.search(r"```json\n(.*?)\n```", example, re.S)[1])
    urls = (links["delivery"], links["delivery-2"])
    pulls = {url: item(BOT, url, ref + signature, head=dict(sha=HEAD), base=dict(ref="main")) for url in urls}
    assert publications.delivery_references(cfg, CLIENT, links, pulls, author, dict.fromkeys(urls, HEAD)) == {
        url: dict(head=HEAD, base="main", target="main") for url in urls
    }


NONE = "## Prerequisites\n- None"
EDGE = f"- Blocked by {ISSUE}0 — Wait for merge — Only the merged build gets signed."
MIXED = "## Prerequisites\n" + EDGE


@pytest.mark.parametrize(
    "body",
    [
        "Ordinary operator request",
        f"Blocked by {ISSUE}0. Wait for merge.",
        f"For {ISSUE}0\n- [ ] {ISSUE}2",
        "> " + MIXED.replace("\n", "\n> "),
        "    " + MIXED.replace("\n", "\n    "),
        f"```markdown\n{MIXED}\n```",
        f"~~~~\n{MIXED}\n~~~\n{NONE}\n~~~~",
        f"<!--\n{MIXED}",
        f"<blockquote>\n{MIXED}",
    ],
)
def test_no_declaration_is_never_an_explicit_empty_set(body):
    for user in ("operator", BOT):
        result = publications.prerequisites(project(), signed_issue(body, user), [AUTHOR])
        assert result == dict(status="legacy", source=ISSUE)


@pytest.mark.parametrize(
    "body",
    [
        NONE + "\n" + EDGE,
        NONE + "\n" + MIXED,
        "## Prerequisites",
        MIXED.split(" — Only")[0],
        MIXED.replace(ISSUE + "0", ISSUE),
        MIXED.replace(ISSUE, API),
        pytest.param(MIXED.replace(ISSUE, ISSUE + "0" * 5000), id="oversized number"),
        MIXED.replace(ISSUE + "0", PR),
        MIXED.replace(ISSUE + "0", ISSUE + "0#issuecomment-8"),
        MIXED + "\n" + EDGE.replace("Wait for merge", "After review").replace("demo", "DEMO"),
        MIXED + " Wait for merge on another issue.",
        MIXED + " — After review",
        MIXED + "\n    Obsolete",
        MIXED + "\n```",
        f"Blocked by {ISSUE}0\n{NONE}",
    ],
)
def test_no_partial_facts_from_ambiguous_sections(body):
    result = publications.prerequisites(project(), signed_issue(body), [AUTHOR])
    assert result["status"] == "conflict" and "requirements" not in result


LIST_COMMAND = "- ```sh\n  make sign\n  ```\n\n"


@pytest.mark.parametrize(
    "command",
    [
        LIST_COMMAND,
        "1. ~~~sh\n   make sign\n   ~~~\n\n",
        "- Install\n  - ```sh\n    make sign\n    ```\n\n",
        "- Run\n  ```sh\n  make sign\n\n",  # Dedenting ends the item and its fence.
    ],
)
def test_signed_update_after_list_command_supersedes_empty_declaration(command):
    issue = signed_issue(NONE)
    body = command + f"## Prerequisites update\n{EDGE}\n\n{AUTHOR['signature']}"
    note = item(BOT, ISSUE + "#issuecomment-2", body)
    issue["comments_log"] = [note]
    result = publications.prerequisites(project(), issue, [AUTHOR])
    assert result["source"] == note["html_url"]
    assert result["status"] == "explicit" and result["requirements"][ISSUE + "0"]["merge"]


def test_new_code_example_after_list_command_cannot_clear_a_merge_wait():
    issue = signed_issue(MIXED)
    body = LIST_COMMAND + f"```\n## Prerequisites update\n- None\n\n{AUTHOR['signature']}"
    issue["comments_log"] = [item(BOT, ISSUE + "#issuecomment-2", body)]
    result = publications.prerequisites(project(), issue, [AUTHOR])
    assert result["source"] == ISSUE and result["requirements"][ISSUE + "0"]["merge"]


@pytest.mark.parametrize("bullet", ["- ", "* ", "1. ", "  - "])
def test_operator_list_interrupts_quoted_paragraph(bullet):
    issue = signed_issue(NONE)
    note = item("operator", ISSUE + "#issuecomment-2", "> Can we stack?\n" + bullet + EDGE.removeprefix("- "))
    issue["comments_log"] = [note]
    result = publications.prerequisites(project(), issue, [AUTHOR])
    assert result == dict(status="conflict", source=note["html_url"])


def test_inline_html_before_update_does_not_restore_an_older_empty_list():
    issue = signed_issue(NONE)
    note = item(
        BOT,
        ISSUE + "#issuecomment-2",
        f"The package needs <code>sign</code>.\n\n## Prerequisites update\n{EDGE}\n\n{AUTHOR['signature']}",
    )
    issue["comments_log"] = [note]
    result = publications.prerequisites(project(), issue, [AUTHOR])
    assert result["source"] == note["html_url"]
    assert result["status"] == "explicit" and result["requirements"][ISSUE + "0"]["merge"]


@pytest.mark.parametrize(
    "body",
    [
        f"<pre>\n## Prerequisites update\n{EDGE}",
        "<!--\n" + EDGE,
        f"<div>\n```\n## Prerequisites update\n{EDGE}",
        "> " * 30 + "nested\n\n## Prerequisites update\n" + EDGE,
    ],
)
def test_uncertain_scope_cannot_reinstate_an_earlier_declaration(body):
    issue = signed_issue(NONE)
    note = item(BOT, ISSUE + "#issuecomment-3", body + "\n" + AUTHOR["signature"])
    issue["comments_log"] = [note]
    result = publications.prerequisites(project(), issue, [AUTHOR])
    assert result == dict(status="conflict", source=note["html_url"])


def test_forgery_conflicting_comment_and_unrelated_update():
    issue = signed_issue(MIXED, "stranger")
    assert publications.prerequisites(project(), issue, [AUTHOR])["status"] == "conflict"
    issue = signed_issue(MIXED)
    assert (
        publications.prerequisites(project(), issue, [dict(AUTHOR, signature="Other")])["status"]
        == "conflict"
    )
    clear = NONE.replace("Prerequisites", "Prerequisites update") + "\n" + AUTHOR["signature"]
    unrelated = item(BOT, ISSUE + "0#issuecomment-3", clear)
    issue["comments_log"] = [unrelated]
    assert publications.prerequisites(project(), issue, [AUTHOR])["requirements"][ISSUE + "0"]["merge"]
    issue["comments_log"] = [
        item(BOT, ISSUE + "#issuecomment-4", clear),
        item(BOT, ISSUE + "#issuecomment-4", clear.replace("- None", EDGE)),
    ]
    assert publications.prerequisites(project(), issue, [AUTHOR])["status"] == "conflict"
    for actor, body in [(BOT, NONE), ("other", clear), (BOT, "Blocked by " + ISSUE + "2")]:
        issue["comments_log"] = [item(actor, ISSUE + "#issuecomment-4", body)]
        assert publications.prerequisites(project(), issue, [AUTHOR])["status"] == "conflict"


def test_existing_plan_order_is_separate_from_dependencies():
    cfg = project()
    body = f"{roadmap.marker(cfg['label'])}\nPriority: 42\n- [ ] {ISSUE}2\n- [x] {ISSUE}3"
    note = item(BOT, ISSUE + "#issuecomment-1", body + "\n" + AUTHOR["signature"])
    issue = signed_issue(NONE)
    issue["comments_log"].append(note)
    assert roadmap.parse(cfg, ISSUE, issue, note)["remaining"] == [ISSUE + "2"]
    assert publications.prerequisites(cfg, issue, [AUTHOR])["requirements"] == {}


def test_delivery_notes_are_context_in_the_worker_result_and_the_reader(tmp_path):
    lab = Lab(tmp_path)
    intake(lab)
    developer = lab.active("Developer")
    lab.forge.publish(developer)
    links = {"task": ISSUE, "delivery": PR, "delivery-notes": ISSUE + "#issuecomment-7"}
    lab.act("Developer", links=links)
    reviewer = lab.active("Reviewer")
    with lab.store.transaction(read=True) as tx:
        heads = tx.run(developer["id"])["metrics"]["delivery_heads"]
    assert heads == {PR: HEAD}
    assert reviewer["context"]["links"] == links

    def read(refs):
        return publications.delivery_references(
            reviewer["context"]["project"], ISSUE, refs, lab.forge.pulls, developer["config"], heads
        )

    assert read(links) == {PR: dict(head=HEAD, base="main", target="main")}
    with pytest.raises(Error, match="delivery names"):
        read({**links, "delivery-3": PR + "0"})
    with pytest.raises(Error, match="delivery set"):
        read({**links, "delivery-2": PR + "0"})


@pytest.mark.parametrize("kind", ["task", "review"])
@pytest.mark.parametrize(
    "prefix, boundary",
    [
        ("> Example from another discussion", "\n"),
        ("  > A quote\ncontinued", "\n"),
        ("- > Example", "\n"),
        ("1. > Example", "\n"),
        (LIST_COMMAND + "```", "```\n"),
    ],
)
def test_only_publications_outside_examples_count(kind, prefix, boundary):
    developer = dict(AUTHOR, signature="Developer signature", publications={"ready": "delivery"})
    reviewer = dict(AUTHOR, signature="Reviewer signature", publications={"accept": "review"})
    pull = item(BOT, PR, head=dict(sha=HEAD), base=dict(ref="main"), reviews=[])

    def read(separator):
        lead = prefix + "\n" + separator
        if kind == "task":
            pull["body"] = lead + f"Refs {ISSUE}\n\n{developer['signature']}"
            return publications.delivery_references(
                project(), ISSUE, dict(task=ISSUE, delivery=PR), {PR: pull}, developer, {PR: HEAD}
            )[PR]
        note = item(BOT, PR + "#issuecomment-1", lead + HEAD + "\n" + reviewer["signature"])
        pull["comments_log"] = [note]
        return publications.review_reference(project(), pull, note, reviewer)

    with pytest.raises(Error):
        read("")
    assert read(boundary)["head"] == HEAD


def test_current_delivery_set_and_independent_review_with_shared_app(tmp_path):
    lab = Lab(
        tmp_path,
        resources=[
            dict(type="github_repository", name="demo/project"),
            dict(type="github_repository", name="demo/consumer", branch="stable"),
        ],
    )
    lab.forge.targets["demo/consumer"] = HEAD
    card = intake(lab)
    developer = lab.active("Developer")
    lab.forge.publish(developer)
    lab.forge.publish(developer, OTHER, head="b" * 40, base="parent")
    old = PR + "0"
    links = {"task": ISSUE, "delivery": PR, "delivery-2": OTHER, "feedback": old + "#issuecomment-9"}
    lab.act("Developer", links=links)
    with lab.store.transaction(read=True) as tx:
        heads = tx.run(developer["id"])["metrics"]["delivery_heads"]
    reviewer = lab.active("Reviewer")
    for url, head in heads.items():
        lab.forge.report(reviewer, url, head)
    manager = Manager(lab.store, lab.project, lab.forge)
    receipts = manager.check_review(reviewer, links, original=reviewer["original"])
    pulls = deepcopy(lab.forge.pulls)
    pulls[old] = dict(pulls[PR], html_url=old)
    cfg = manager.cfg

    def read(refs=links):
        return publications.delivery_references(
            cfg, ISSUE, refs, pulls, developer["config"], heads, stack_bases={OTHER: "parent"}
        )

    assert read() == {
        PR: dict(head=HEAD, base="main", target="main"),
        OTHER: dict(head="b" * 40, base="parent", target="stable"),
    }
    for refs in (
        dict(links, delivery=old),
        dict(links, delivery=OTHER),
        dict(links, task=ISSUE + "0"),
        dict(links, delivery=API),
        dict(links, delivery=PR + "#issuecomment-4"),
        dict(links, **{"delivery-3": old}),
        dict(task=ISSUE, delivery=PR),
    ):
        with pytest.raises(Error):
            read(refs)
    pull = pulls[PR]
    original = deepcopy(pull)
    for fields in (
        dict(head=dict(sha="c" * 40)),
        dict(base=dict(ref="unknown")),
        dict(base=dict(ref="main", repo=dict(full_name="another/project"))),
        dict(user=dict(login="other")),
        dict(html_url=old),
        dict(body="> " + original["body"]),
        dict(body="<div>\n" + original["body"]),
        dict(body="> " * 30 + "nested\n\n" + original["body"]),
        dict(body=f"```\nRefs {ISSUE}\n```\n" + developer["config"]["signature"]),
        dict(body=f"Refs {ISSUE}0\n" + original["body"]),
        dict(body=original["body"].replace(ISSUE, ISSUE + "0")),
    ):
        pulls[PR] = dict(original, **fields)
        with pytest.raises(Error):
            read()
    note = pull["comments_log"][0]
    assert note["user"] == pull["user"]
    with pytest.raises(Error):
        publications.review_reference(cfg, pull, note, developer["config"])
    assert receipts[PR] == dict(
        **publications.review_reference(cfg, pull, note, reviewer["config"]),
        author=BOT,
        base="main",
        target="main",
        description=roadmap.scope_revision(pull),
        prior_decisions=[],
        pushed_at=None,
        published=True,
        task_revision=roadmap.scope_revision(lab.forge.issues[ISSUE]),
    )
    for body in (
        "> " + note["body"],
        "<div>\n" + note["body"],
        "> " * 30 + "nested\n\n" + note["body"],
        "c" * 40 + "\n" + note["body"],
        "```\n" + note["body"],
        HEAD + "\n" + developer["config"]["signature"],
        "b" * 40 + "\n" + reviewer["config"]["signature"],
        HEAD + "\n```\n" + reviewer["config"]["signature"] + "\n```",
    ):
        fake = dict(note, body=body)
        with pytest.raises(Error):
            publications.review_reference(cfg, dict(pull, comments_log=[fake]), fake, reviewer["config"])
    formal = item(
        BOT, PR + "#pullrequestreview-1", reviewer["config"]["signature"], state="COMMENTED", commit_id=HEAD
    )
    pull["reviews"].append(formal)
    assert publications.review_reference(cfg, pull, formal, reviewer["config"])["head"] == HEAD
    for changes in (dict(state="DISMISSED"), dict(commit_id="b" * 40), dict(user=dict(login="other"))):
        bad = dict(formal, **changes)
        with pytest.raises(Error):
            publications.review_reference(cfg, dict(pull, reviews=[bad]), bad, reviewer["config"])
    lab.act("Reviewer", "accept")
    assert lab.board()[card]["phase"] == "approval" and not lab.board()[card]["acceptance"]


def test_saved_github_guidance_and_reserved_work_survive_upgrade(tmp_path, monkeypatch):
    workflow = documents.installed("workflow")
    old = re.sub(r"(?ms)^  github: .*?(?=^  Developer:)", "  github: Legacy guidance\n", workflow)
    with monkeypatch.context() as earlier:
        new_templates(earlier, {"workflow": old})
        lab = Lab(tmp_path)
        change(lab, lambda cfg: cfg["base_prompts"].update(github="Local rule. Legacy guidance"))
        first = lab.create()
        second = lab.create(links=dict(task="work:second"))
        lab.engine.tick()
        assert "Legacy guidance" in lab.trace[-1]["prompt"]
    draft = edit(lab, "merge", file="workflow")
    [(local, upstream)] = documents.CONFLICT.findall(draft["text"])
    assert "Local rule" in local and "## Prerequisites" in upstream
    assert "Legacy guidance" in edit(lab)["files"]["workflow"]
    resolved = documents.CONFLICT.sub(
        lambda _: upstream.replace("Use Git and gh", "Local rule. Use Git and gh"), draft["text"]
    )
    save(lab, {**edit(lab)["files"], "workflow": resolved}, merged={"workflow": draft["template"]})
    lab.boot()
    lab.act("Developer")
    assert lab.active("Reviewer")["card"] == first and "Legacy guidance" in lab.trace[-1]["prompt"]
    lab.act("Reviewer", "accept")
    assert lab.active("Developer")["card"] == second
    assert "Local rule" in lab.trace[-1]["prompt"] and "## Prerequisites" in lab.trace[-1]["prompt"]
