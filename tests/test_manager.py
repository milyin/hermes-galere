from copy import deepcopy

import pytest

from galere import prompts, runtime
from galere.github import canonical, reference
from galere.manager import InvalidAgreement, Manager
from galere.store import Error

from .fake import HEAD, ISSUE, PR, Lab, item

A = dict(id=1, installation=1, slug="example")
B = dict(id=2, installation=2, slug="review")
C = dict(id=3, installation=3, slug="admin")
OTHER = "https://github.com/demo/consumer/pull/42"


def intake(l):
    l.forge.open()
    card = l.tool("intake", issue=ISSUE)
    l.engine.tick()
    return card


def deliver(l, urls=(PR,)):
    card = intake(l)
    run = l.active("Developer")
    refs = dict(task=ISSUE)
    for i, url in enumerate(urls):
        l.forge.publish(run, url=url)
        refs["delivery" if i == 0 else f"delivery-{i+1}"] = url
    l.act("Developer", links=refs)
    for url in urls:
        l.forge.report(l.active("Reviewer"), url=url)
    l.act("Reviewer", "approved")
    return card


def agreement(l, card):
    l.forge.approve()
    l.tool("confirm", card=card)
    l.engine.tick()
    return l.active("Merger")


def land(l, card):
    run = agreement(l, card)
    l.forge.merge(run)
    l.act("Merger")
    assert l.board()[card]["phase"] == "verify"


def test_intake_existing_and_deletion(tmp_path):
    l = Lab(tmp_path, routes={"urgent": "fast"},
            pipelines={"standard": {}, "fast": {"steps": ["Developer", "Reviewer"]}})
    l.forge.open(label="irrelevant")
    issue = l.forge.issues[ISSUE]
    with pytest.raises(Error, match="open issues"):
        l.tool("intake", issue=ISSUE)
    issue.update(state="closed", labels=[dict(name="BUILD"),dict(name="Urgent")])
    with pytest.raises(Error, match="open issues"):
        l.tool("intake", issue=ISSUE)
    issue["state"] = "open"
    key = l.tool("intake", issue=ISSUE, priority=5)
    assert l.board()[key]["pipeline"] == "fast" and l.board()[key]["priority"] == 5
    l.operator("card.park", card=key)
    issue["labels"] = []
    assert l.tool("intake", issue=ISSUE.replace("/demo/", "/DEMO/") + "#issuecomment-2") == key
    assert l.board()[key]["hold"] == "parked"
    l.operator("card.delete", card=key)
    issue["labels"] = [dict(name="build")]
    assert l.tool("intake", issue=ISSUE) != key and len(l.board()) == 1


def test_external_intake_and_operator_feedback(tmp_path):
    l = Lab(tmp_path)
    l.forge.open(author="outsider")
    issue = l.forge.issues[ISSUE]
    issue["comments_log"] = [item(name, ISSUE + f"#issuecomment-{i}", "@operator: take this")
                             for i, name in enumerate(("bystander", "OPERATOR"), 10)]
    for link in (None, issue["comments_log"][0]["html_url"]):
        with pytest.raises(Error):
            l.tool("intake", issue=ISSUE, authorization=link)
    key = l.tool("intake", issue=ISSUE, authorization=issue["comments_log"][1]["html_url"])
    l.engine.tick()
    l.act("Developer","blocked")
    with pytest.raises(Error, match="configured operator"):
        l.tool("feedback", card=key, evidence=issue["comments_log"][0]["html_url"])
    feedback = item("operator", ISSUE + "#issuecomment-23", "Please review")
    issue["comments_log"].append(feedback)
    assert l.tool("feedback", card=key, evidence=feedback["html_url"], worker="Reviewer") == "routed"
    l.engine.tick()
    assert l.active("Reviewer")
    assert l.tool("feedback", card=key, evidence=feedback["html_url"]) == "already routed"
    assert l.board()[key]["step"] == 1


def test_contributor_policy_and_worker_issue(tmp_path):
    for policy, author in (("allow", "someone"), ("authorize", "example[bot]")):
        l = Lab(tmp_path / policy, external_issues=policy)
        l.forge.open(author=author)
        assert l.tool("intake", issue=ISSUE)
    cfg = l.tool("configuration")["config"]
    for url in (ISSUE + "/../../other", ISSUE + "?access=x", ISSUE.replace("/demo/", "/other/"),
                "https://github.com.attacker.invalid/demo/project/issues/1", "http://localhost/"):
        with pytest.raises(Error):
            reference(cfg, url, "issues")
    assert canonical(cfg, ISSUE + "#issuecomment-100", "issues") == ISSUE


@pytest.mark.parametrize("problem", ["no_developer", "review_actor", "old_review", "another_task",
                                     "stale", "changes", "draft", "withdrawn", "closed", "no_agreement"])
def test_delivery_never_uses_stale_or_unattributed_work(tmp_path, problem):
    l = Lab(tmp_path)
    card = deliver(l)
    pr = l.forge.pulls[PR]
    l.forge.approve(actor="somebody" if problem == "no_agreement" else "operator")
    if problem == "no_developer":
        pr["body"] = ISSUE
    if problem == "review_actor":
        pr["comments_log"][0]["user"]["login"] = "other"
    if problem == "old_review":
        pr["comments_log"][0]["body"] = pr["comments_log"][0]["body"].replace(HEAD,"0"*40)
    if problem == "another_task":
        pr["body"] = pr["body"].replace(ISSUE, ISSUE + "1")
    if problem == "stale":
        pr["reviews"][0]["commit_id"] = "2"*40
    if problem == "changes":
        pr["reviews"].append(item("operator", PR+"#no",state="CHANGES_REQUESTED",commit_id=HEAD))
    if problem == "draft":
        pr["draft"] = True
    if problem == "withdrawn":
        pr["reviews"][0].update(state="DISMISSED")
    if problem == "closed":
        pr["state"] = "closed"
    with pytest.raises(Error):
        l.tool("confirm", card=card)
    l.engine.tick()
    assert not l.pending and l.board()[card]["phase"] == "approval"
    assert l.forge.issues[ISSUE]["state"] == "open"


def test_stale_after_wait_returns_to_approval_without_invoking_codex(tmp_path, monkeypatch):
    l = Lab(tmp_path)
    card = deliver(l)
    l.forge.approve()
    l.tool("confirm", card=card)
    r = l.engine.reserve_next(l.project)
    l.forge.pulls[PR]["head"]["sha"] = "3"*40
    monkeypatch.setattr(runtime, "GitHub", lambda *_: l.forge)
    monkeypatch.setattr(runtime.codex,"execute",lambda *_: pytest.fail("No Merger allowed"))

    class Apps:
        client = None
        def grants(self,*_):
            return {"demo/project":"fixture"}

    runtime.supervise(l.store, r["id"], apps=Apps(), prepare=lambda *_: ())
    assert l.engine.collect(r["request"])
    assert l.board()[card]["phase"] == "approval" and not l.board()[card]["acceptance"]
    assert l.service.read("overview", {})["notices"][0]["kind"] == "approval"
    assert "approval.invalidated" in [e["kind"] for e in l.service.read("activity", {})]


def test_coordinated_repositories_and_mechanical_change(tmp_path):
    l = Lab(tmp_path, apps=dict(default=A,review=B,integration=C),
            repositories=[dict(name=name, identities={"Reviewer":"review","Merger":"integration"})
                          for name in ("demo/project","demo/consumer")])
    card = deliver(l, (PR,OTHER))
    l.forge.approve()
    with pytest.raises(Error, match="current head"):
        l.tool("confirm",card=card)
    l.forge.approve(url=OTHER)
    l.tool("confirm",card=card)
    l.engine.tick()
    run = l.active("Merger")
    assert list(run["context"]["evidence"]["pulls"]) == [PR, OTHER]
    l.forge.merge(run)
    Manager(l.store,l.project,l.forge).preflight(l.board()[card])
    l.forge.merge(run, url=OTHER)
    second = l.forge.pulls[OTHER]
    second["head"]["sha"] = "b"*40
    l.act("Merger")
    with pytest.raises(Error, match="Merger"):
        l.tool("close",card=card)
    second["comments_log"].append(item("admin[bot]",OTHER+"#issuecomment-44",
        "Retargeted consumer ref from "+HEAD+" to "+"b"*40+"\n"+prompts.signature(run)))
    assert l.tool("close",card=card)
    assert [r["actor"] for r in l.trace if r["operation"] == "github.writes"] == [
        "example[bot]","example[bot]","review[bot]","review[bot]","admin[bot]","admin[bot]","example[bot]"]
    assert l.board()[card]["closed"] and not l.service.read("overview", {})["notices"]


def test_rejected_integration_returns_to_development(tmp_path):
    l = Lab(tmp_path)
    card = deliver(l)
    agreement(l,card)
    l.act("Merger","changes_requested",reason="Substantive work needed")
    assert l.active("Developer")["context"]["links"]["delivery"] == PR
    assert not l.board()[card]["acceptance"]
    assert l.forge.issues[ISSUE]["state"] == "open"


def test_report_needs_review_and_current_operator_agreement(tmp_path):
    l = Lab(tmp_path)
    card = intake(l)
    report = ISSUE+"#issuecomment-1"
    notes = l.forge.issues[ISSUE]["comments_log"]
    notes.append(item("example[bot]",report,"Report\n"+prompts.signature(l.active("Developer"))))
    l.act("Developer",links={"task":ISSUE,"report":report})
    review = l.act("Reviewer","approved")
    with pytest.raises(Error,match="agreement"):
        l.tool("confirm",card=card)
    consent = ISSUE+"#issuecomment-3"
    notes.append(item("operator",consent,"I accept this report"))
    with pytest.raises(Error,match="Reviewer"):
        l.tool("confirm",card=card,comment=consent)
    notes.append(item("example[bot]",ISSUE+"#issuecomment-2","Approved "+report+"\n"+prompts.signature(review)))
    l.tool("confirm",card=card,comment=consent)
    l.engine.tick()
    assert l.board()[card]["phase"] == "verify" and not l.pending
    notes[1]["body"] = "Wait"
    with pytest.raises(InvalidAgreement,match="agreement changed"):
        l.tool("close",card=card)
    notes[1]["body"] = "I accept this report"
    notes[0]["body"] += " New conclusion"
    with pytest.raises(InvalidAgreement,match="report changed"):
        l.tool("close",card=card)
    notes[0]["body"] = notes[0]["body"].removesuffix(" New conclusion")
    l.tool("close",card=card)
    assert l.forge.issues[ISSUE]["state"] == "closed"


@pytest.mark.parametrize("remove", [False, True])
def test_other_installation_and_lost_closure_ack(tmp_path, remove):
    l = Lab(tmp_path,peers={"release":"stable"})
    card = deliver(l)
    issue = l.forge.issues[ISSUE]
    issue["labels"].append(dict(name="release"))
    land(l,card)
    peer = PR+"1"
    l.forge.pulls[peer] = deepcopy(l.forge.pulls[PR])
    l.forge.pulls[peer].update(html_url=peer,merged=False,state="open",base={"ref":"stable"})
    pulls = l.tool("inspect",card=card)["pulls"]
    assert {p["url"] for p in pulls} == {PR,peer}
    with pytest.raises(Error, match="other participating"):
        l.tool("close",card=card,peers=[])
    if remove:
        issue["labels"].clear()
    else:
        l.forge.pulls[peer].update(merged=True,state="closed")
    l.forge.lose_close = True
    with pytest.raises(Error,match="acknowledgement"):
        l.tool("close",card=card)
    assert issue["state"] == "closed" and not l.board()[card]["closed"]
    l.tool("close",card=card)
    assert l.board()[card]["closed"]
    assert len([r for r in l.trace if r.get("action")=="close"]) == 1
