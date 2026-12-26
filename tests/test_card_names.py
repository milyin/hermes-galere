"""Names are operator references. All durable relationships use immutable IDs."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from galere import documents
from galere.projects import History
from galere.store import Error, Store

from .fake import ISSUE, Lab, project


def test_manager_and_manual_creation_use_project_rules_once(tmp_path):
    lab = Lab(tmp_path, card_prefix="PR", repositories=[dict(name="demo/project"), dict(name="demo/tools")])
    other = ISSUE.replace("project", "tools")
    for url in (ISSUE, other, ISSUE + "2"):
        lab.forge.open(url)
    first = lab.tool("intake", issue=ISSUE)
    second = lab.tool("intake", issue=other)
    third = lab.tool("intake", issue=ISSUE + "2", name="1")
    assert [lab.board()[k]["name"] for k in (first, second, third)] == ["PR-1", "PR-1_1", "PR-1_2"]
    assert lab.operator("card.edit", card="pr-1", name="PR-release") == first
    assert lab.tool("intake", issue=ISSUE, name="unused") == first
    assert lab.create(links={"task": ISSUE}) == first
    lab.operator("card.restart", card="PR-release")
    assert lab.board()[first]["name"] == "PR-release"

    saved = lab.service.read("overview", {})["project"]
    cfg = {**saved["config"], "card_prefix": "OPS", "github_card_name": "repository-issue"}
    lab.operator("configure", revision=saved["revision"], config=cfg)
    assert documents.parse(History(lab.store, lab.project).files()) == cfg
    manual = lab.create(links={"task": ISSUE + "3"})
    assert lab.board()[manual]["name"] == "OPS-project-13"
    assert lab.board()[first]["name"] == "PR-release"


def test_references_are_resolved_before_mutation_and_history_follows_renames(tmp_path):
    lab = Lab(tmp_path)
    parent = lab.create(name="library")
    child = lab.create(name="build", dependencies=["TEST-library", parent], require_closed=["test-library"])
    lab.tool("priority", card="TEST-build", priority=3)
    lab.tool("dependencies", card="TEST-build", dependencies=["test-library"], require_closed=[parent])
    lab.engine.tick()
    before = lab.service.read("detail", {"card": "TEST-library"})
    assert before["runs"][0]["card"] == parent
    assert lab.operator("card.edit", card="TEST-library", name="shared") == parent
    with pytest.raises(Error, match="Card not found"):
        lab.service.read("detail", {"card": "TEST-library"})
    after = lab.service.read("detail", {"card": "test-SHARED"})
    assert after["runs"][0]["id"] == before["runs"][0]["id"]
    assert after["card"]["id"] == parent
    assert lab.service.read("runs", dict(project=lab.project, query="TEST-shared"))["rows"] == [
        lab.service.read("runs", dict(project=lab.project, query=parent))["rows"][0]
    ]
    assert lab.service.read("activity", {"card": "test-shared"}) == after["events"]
    assert lab.service.read("workspace_usage", {"card": "TEST-shared"}) == {parent: 0}
    assert lab.board()[child]["dependencies"] == lab.board()[child]["require_closed"] == [parent]
    assert lab.board()[child]["priority"] == 3
    with pytest.raises(Error, match="cycle"):
        lab.operator("card.dependencies", card="TEST-shared", dependencies=["TEST-build"])


def test_card_names_are_unique_across_projects_and_concurrent_creations(tmp_path):
    lab = Lab(tmp_path)
    with ThreadPoolExecutor(max_workers=4) as pool:
        keys = list(pool.map(lambda _: lab.create(name="demo"), range(4)))
    assert {lab.board()[key]["name"] for key in keys} == {
        "TEST-demo",
        "TEST-demo_1",
        "TEST-demo_2",
        "TEST-demo_3",
    }
    other = lab.service.projects.create(project())
    key = lab.service.operator(
        "card.create", dict(project=other, title="Other", name="DEMO", links={"task": "X"})
    )
    assert lab.service.read("detail", {"card": key})["card"]["name"] == "TEST-DEMO_4"
    with pytest.raises(Error, match="in this project"):
        lab.operator("card.park", card="TEST-DEMO_4")
    with pytest.raises(Error, match="already in use"):
        lab.operator("card.edit", card="TEST-demo", name="demo_1", title="Rejected")
    assert all(row["title"] == "Task" for row in lab.board().values())
    for bad in (None, "", "a/b", "--take", "two words", "a" * 65):
        with pytest.raises(Error, match="card name"):
            lab.create(name=bad)


def test_forum_and_history_of_deleted_cards_keep_their_names(tmp_path):
    lab = Lab(tmp_path)
    key = lab.create(name="notes")
    topic = lab.tool("forum.create", card="TEST-notes", body="@Operator Review notes")
    assert lab.service.read("forum.read", {"topic": topic})["card"] == key
    lab.operator("card.edit", card=key, name="draft")
    assert lab.tool("forum.list", query="TEST-draft")["rows"][0]["card_name"] == "TEST-draft"
    lab.operator("card.delete", card="TEST-draft")
    assert lab.tool("forum.list", card="TEST-draft", status="all")["rows"][0]["card"] == key
    assert lab.service.read("activity", {"card": "TEST-draft"})[0]["card"] == key
    new = lab.create(name="draft")
    assert lab.board()[new]["name"] == "TEST-draft_1"


def test_renaming_a_closed_card_preserves_its_end_time(tmp_path):
    lab = Lab(tmp_path)
    card = lab.create(name="original")
    lab.engine.tick()
    lab.act("Developer")
    lab.act("Reviewer", "accept")
    lab.t = 10
    lab.operator("card.accept", card=card)
    lab.operator("card.close", card=card)
    lab.t += 86400
    lab.operator("card.edit", card="TEST-original", name="renamed")
    assert not lab.service.read("stats", dict(start=lab.epoch + 20, end=lab.now()))["lanes"]
    (lane,) = lab.service.read("stats", dict(start=lab.epoch, end=lab.now()))["lanes"]
    assert lane["name"] == "TEST-renamed" and lane["to"] == lab.epoch + 10


def test_upgrade_assigns_names_once_without_changing_existing_work(tmp_path):
    lab = Lab(tmp_path)
    first = lab.create(links={"task": ISSUE})
    second = lab.create(dependencies=[first])
    lab.engine.tick()
    run = lab.active("Developer")
    oversized = ISSUE + "0" * 64
    third = lab.create(links={"task": oversized})
    with lab.store.transaction() as tx:
        tx.execute("DROP INDEX card_name")
        tx.execute("ALTER TABLE cards DROP COLUMN name")
        tx.execute("UPDATE projects SET config=json_remove(config,'$.card_prefix','$.github_card_name')")
        tx.execute("PRAGMA user_version=5")
    for _ in range(2):
        with Store(lab.store.root).transaction(read=True) as tx:
            assert tx.card("TEST-1")["id"] == tx.run(run["id"])["card"] == first
            assert tx.card("TEST-local-2")["id"] == second
            legacy = tx.card("TEST-local-3")
            assert legacy["id"] == third and legacy["source"] == oversized
            assert tx.one("SELECT * FROM dependencies") == dict(card=second, prerequisite=first)
            assert tx.project(lab.project)["config"]["github_card_name"] == "issue"
