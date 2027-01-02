"""Replay intake through the real paginated GitHub client and the simulator's project store."""

from collections import Counter
from unittest.mock import patch

import httpx
import pytest

from galere import conflicts, intake
from galere.github import GitHub
from galere.manager import Manager
from galere.merge_git import MergeConflict

from . import test_planning, test_reports
from .fake import HEAD, ISSUE, PR, Lab, item, project
from .test_cards import change
from .test_manager import DELIVERY, OTHER, PAST, adoption, deliver, deliver_pair, land

SECOND = "https://github.com/demo/consumer/issues/1"
RESOURCES = [
    dict(type="github_repository", name="demo/project", branch="main"),
    dict(type="github_repository", name="demo/consumer", branch="release/v2"),
]
WHEN = "2026-03-01T10:00:00Z"


class Replay:
    def __init__(self, lab, project_id=None):
        self.lab = lab
        with lab.store.transaction(read=True) as tx:
            cfg = tx.project(project_id or lab.project)["config"]
        self.routes = {}
        self.reads = Counter()
        self.fail = {}
        self.interrupt = None
        self.label = cfg["label"]
        self.listings = {}
        grants = {}
        for repo in cfg["resources"]:
            name = repo["name"]
            grants[name] = "fixture-" + name
            self.listings[name] = []
            self.routes[name + "/issues"] = self.listings[name]
            self.routes[name + "/branches/" + repo["branch"]] = {"commit": {"sha": HEAD}}
        for url, issue in lab.forge.issues.items():
            path = url.removeprefix("https://github.com/")
            name = path.split("/issues/")[0]
            if name not in grants:
                continue
            if issue["state"] == "open" and self.label in [tag["name"] for tag in issue["labels"]]:
                self.listings[name].append(issue.copy())
            self.routes[path] = issue
            self.routes[path + "/comments"] = issue["comments_log"]
        for url, pull in lab.forge.pulls.items():
            name, number = url.removeprefix("https://github.com/").split("/pull/")
            path = name + "/pulls/" + number
            self.routes[path] = pull
            # A stale agreement can return the delivery to an operator decision.
            # That handoff refreshes CI through the same paginated GitHub client.
            if head := pull.get("head", {}).get("sha"):
                commit = f"{name}/commits/{head}"
                self.routes[commit + "/check-suites"] = dict(total_count=0, check_suites=[])
                self.routes[commit + "/check-runs"] = dict(total_count=0, check_runs=[])
                self.routes[commit + "/status"] = dict(total_count=0, statuses=[])
            self.routes[path + "/reviews"] = pull.get("reviews", [])
            self.routes[path + "/comments"] = []
            self.routes[name + "/issues/" + number + "/comments"] = pull.get("comments_log", [])
        gh = GitHub(cfg, grants, httpx.Client(transport=httpx.MockTransport(self.request)))
        self.manager = Manager(lab.store, project_id or lab.project, gh, cfg)

    def request(self, req):
        assert req.method == "GET"
        path = req.url.path.removeprefix("/repos/")
        name = "/".join(path.split("/")[:2])
        assert req.headers["authorization"] == "Bearer fixture-" + name
        query = req.url.params
        if path == name + "/issues":
            assert query["state"] == "open" and query["labels"] == self.label
        page = int(query.get("page", 1))
        self.reads[path, page] += 1
        if self.interrupt:
            callback, self.interrupt = self.interrupt, None
            callback()
        if status := self.fail.get((path, page)):
            return httpx.Response(status)
        data = self.routes[path]
        if "page" in query:
            assert query["per_page"] == "100"
            if isinstance(data, list):
                data = data[(page - 1) * 100 : page * 100]
        return httpx.Response(200, json=data)

    def scan(self):
        self.reads.clear()
        before = list(self.lab.trace)
        interrupt = self.interrupt
        with patch.object(self.lab.store, "transaction", wraps=self.lab.store.transaction) as tx:
            result = intake.collect(self.manager)
            if not interrupt:
                assert all(call.kwargs.get("read") for call in tx.call_args_list)
        assert before == self.lab.trace
        return result


def test_two_empty_scans_then_a_new_issue_without_a_staff_turn(tmp_path):
    lab = Lab(tmp_path)
    replay = Replay(lab)
    first = replay.scan()
    assert first["status"] == "complete" and intake.preview(first) == {}
    assert replay.reads.total() == 2
    assert replay.scan() == first and replay.reads.total() == 2
    lab.forge.open()
    replay = Replay(lab)
    assert intake.preview(replay.scan()) == {ISSUE: "intake"}
    assert replay.reads.total() == 4 and not lab.board() and not lab.pending
    replay.manager.gh.grants.clear()
    missing = replay.scan()
    assert missing["status"] == "partial" and not replay.reads
    reason = missing["problems"]["demo/project/issues"]["reason"]
    assert "no scoped grant for demo/project" in reason and "Verify access" in reason
    assert set(intake.preview(missing).values()) == {"unavailable"}


def test_discovery_is_project_scoped_paginated_and_repeatable(tmp_path):
    lab = Lab(tmp_path, resources=RESOURCES)
    lab.forge.open()
    lab.forge.open(SECOND, author="example[bot]")
    lab.forge.label(SECOND, "Umbrella")
    lab.forge.open(ISSUE + "2", author="outside")
    lab.forge.open(ISSUE + "3", label="umbrella")
    lab.forge.open(ISSUE + "4", label="second")
    other = lab.service.projects.create(project(name="Second", label="second"), paused=False)
    lab.forge.label(ISSUE, "second")
    replay = Replay(lab)
    replay.listings["demo/project"][:0] = [
        dict(html_url=PR + str(i), pull_request={}, labels=[dict(name="build")], state="open")
        for i in range(100)
    ]
    scan = replay.scan()
    assert scan["status"] == "complete"
    assert scan["branches"] == {"demo/project": "main", "demo/consumer": "release/v2"}
    assert scan["heads"] == dict.fromkeys(scan["branches"], HEAD)
    expected = {ISSUE: "intake", SECOND: "intake", ISSUE + "2": "check_authorization"}
    assert not intake.compare(intake.preview(scan), expected)
    assert scan["cases"][SECOND]["umbrella"] and not scan["cases"][ISSUE]["umbrella"]
    assert replay.reads.total() == 11 and max(replay.reads.values()) == 1
    assert replay.scan() == scan and replay.reads.total() == 11
    other_scan = Replay(lab, other).scan()
    assert other_scan["project"] != scan["project"]
    assert intake.preview(other_scan) == {ISSUE: "intake", ISSUE + "4": "intake"}
    assert not lab.board()
    replay.fail["demo/project/issues", 2] = 503
    partial = replay.scan()
    assert partial["status"] == "partial"
    assert intake.preview(partial)["demo/project/issues"] == "retry"
    assert intake.compare(intake.preview(partial), expected)[ISSUE] == dict(proposed=None, expected="intake")
    replay.fail.clear()
    lab.forge.issues[ISSUE]["labels"] = []
    assert intake.preview(replay.scan())[ISSUE] == "stale"


def test_reopened_source_has_no_prior_delivery_or_consent(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    land(lab, card)
    lab.tool("close", card=card)
    assert not Replay(lab).scan()["cases"]
    lab.forge.issues[ISSUE].update(state="open", state_reason="reopened")
    case = Replay(lab).scan()["cases"][ISSUE]
    assert (case["action"], case["card"], case["generation"]) == ("reopen", card, 1)
    assert "pulls" not in case and "acceptance" not in case
    assert lab.board()[card]["closed"]


def test_current_deliveries_operator_edits_push_withdrawal_and_partial_read(tmp_path):
    lab = Lab(tmp_path, resources=RESOURCES)
    lab.forge.targets["demo/consumer"] = HEAD
    card, links = deliver_pair(lab)
    lab.forge.approve()
    lab.forge.issues[ISSUE]["labels"] = []
    lab.forge.pulls[OTHER]["base"]["ref"] = "release/v2"
    pull = lab.forge.pulls[PR]
    pull["head"].update(repo=dict(full_name="demo/project"), ref="topic")
    replay = Replay(lab)
    replay.routes["demo/project/activity"] = [dict(ref="refs/heads/topic", after=HEAD, timestamp=WHEN)]
    notes = replay.routes["demo/project/pulls/2/comments"]
    notes.extend(item("other", PR + f"#discussion_r{i}") for i in range(100))
    notes.append(item("Operator", PR + "#discussion_r101", "Hold", path="test.py", updated_at=WHEN))
    scan = replay.scan()
    case = scan["cases"][ISSUE]
    assert case["action"] == "inspect" and case["links"] == links and case["generation"] == 1
    assert case["card"] == card and set(case["pulls"]) == {PR, OTHER}
    first = case["pulls"][PR]
    assert first["pushed_at"] == WHEN and first["head"]["sha"] == HEAD
    assert first["comments_log"][-1]["html_url"] == notes[-1]["html_url"]
    assert first["reviews"][-1]["state"] == "APPROVED"
    assert case["pulls"][OTHER]["target"] == "release/v2"
    assert replay.reads.total() == 16 and max(replay.reads.values()) == 1
    assert replay.scan() == scan
    notes[-1]["body"] = "New direction"
    edited = replay.scan()["cases"][ISSUE]["pulls"][PR]
    assert first["operator_activity"] != edited["operator_activity"]
    assert first["comments_log"][-1]["digest"] != edited["comments_log"][-1]["digest"]
    pull["reviews"][-1]["state"] = "DISMISSED"
    withdrawn = replay.scan()["cases"][ISSUE]["pulls"][PR]
    assert edited["operator_activity"] != withdrawn["operator_activity"]
    pull["head"]["sha"] = "f" * 40
    assert replay.scan()["cases"][ISSUE]["pulls"][PR]["pushed_at"] is None
    replay.fail["demo/project/pulls/2/comments", 2] = 502
    failure = replay.scan()
    assert failure["status"] == "partial" and intake.preview(failure) == {ISSUE: "retry"}
    partial = failure["cases"][ISSUE]
    assert partial["links"] == links and set(partial["pulls"]) == {OTHER}
    assert partial["problems"][PR]["status"] == "retry"
    assert lab.board()[card]["phase"] == "approval" and not lab.board()[card]["acceptance"]
    replay.fail.clear()
    pull["body"] = "Another task"
    assert intake.preview(replay.scan()) == {ISSUE: "inconsistent"}


@pytest.mark.parametrize("event", ["pause", "settings", "restart"])
def test_changes_during_network_read_invalidate_the_scan(tmp_path, event):
    # Changing the configured operator in a fixture must not probe real App access.
    lab = Lab(tmp_path)
    lab.forge.open()
    card = lab.tool("intake", issue=ISSUE)
    replay = Replay(lab)
    lab.service.projects.verify = None
    replay.interrupt = {
        "pause": lambda: lab.operator("pause"),
        "settings": lambda: change(lab, lambda cfg: cfg.update(operator="another")),
        "restart": lambda: lab.operator("card.restart", card=card),
    }[event]
    scan = replay.scan()
    assert scan["status"] == "stale" and intake.preview(scan) == {lab.project: "stale"}
    if event != "restart":
        assert replay.scan()["status"] == "stale" and not replay.reads


def test_prerequisite_check_is_shared_without_refreshing_the_card(tmp_path):
    lab = adoption(tmp_path)
    lab.forge.open(ISSUE + "2")
    for url in (ISSUE, ISSUE + "2"):
        lab.tool(
            "intake", issue=url, dependencies=[PAST], require_closed=[PAST], merge_evidence={PAST: [DELIVERY]}
        )
    before = lab.board()
    replay = Replay(lab)
    scan = replay.scan()
    assert all(c["prerequisites"][PAST]["verified"] for c in scan["cases"].values())
    # Issue comments and the three PR discussion streams are shared too.
    assert replay.reads.total() == 12 and max(replay.reads.values()) == 1
    lab.forge.pulls[DELIVERY]["merged"] = False
    wait = replay.scan()
    assert wait["status"] == "complete" and set(intake.preview(wait).values()) == {"wait"}
    assert all("Waiting for merge" in c["prerequisites"][PAST]["status"] for c in wait["cases"].values())
    replay.fail["demo/project/issues/926", 1] = 404
    assert set(intake.preview(replay.scan()).values()) == {"unavailable"}
    assert replay.reads["demo/project/issues/926", 1] == 1 and lab.board() == before


def test_conflict_rechecks_are_fresh_and_never_saved(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    card = deliver(lab)
    pull = lab.forge.pulls[PR]
    pull.update(mergeable=False, base=dict(ref="main", sha=HEAD))
    replay = Replay(lab)
    monkeypatch.setattr(conflicts, "_inspect", lambda *args: None)
    assert intake.preview(replay.scan()) == {ISSUE: "inspect"}
    assert replay.reads["demo/project/pulls/2", 1] == replay.reads["demo/project/branches/main", 1] == 2
    monkeypatch.setattr(conflicts, "_inspect", lambda *args: MergeConflict("source conflict"))
    case = replay.scan()["cases"][ISSUE]
    assert case["action"] == "conflict" and case["pulls"][PR]["conflict"]["rework"]["head"] == HEAD
    assert lab.board()[card]["phase"] == "approval"


def test_report_and_umbrella_checks_are_observations_only(tmp_path):
    lab = Lab(tmp_path / "report")
    card = test_reports.start(lab)
    proposal = test_reports.propose(lab)
    replay = Replay(lab)
    assert replay.scan()["cases"][ISSUE]["proposal"]["proposal"]["url"] == proposal["html_url"]
    proposal["body"] += " Changed."
    assert intake.preview(replay.scan())[ISSUE] == "inconsistent"
    assert lab.board()[card]["phase"] == "report_decision"

    lab, parent, _, report = test_planning.candidate(tmp_path / "objective")
    test_planning.approve(lab, parent)
    lab.forge.issues[ISSUE].update(
        state="closed",
        state_reason="completed",
        closed_by=dict(login="operator"),
        closed_at="2026-01-02T10:00:00Z",
    )
    objective = Replay(lab).scan()["cases"][ISSUE]["objective"]
    assert objective["report"]["html_url"] == report["html_url"]
    assert objective["closure"]["closed_by"] == "operator"
    assert objective["subtasks"] == {test_planning.CHILD: "closed"}
    report["body"] += " Correction."
    assert intake.preview(Replay(lab).scan())[ISSUE] == "inconsistent"
    assert lab.board()[parent]["phase"] == "approval"


def test_active_source_survives_failed_listing_and_missing_discussion(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    card = lab.tool("intake", issue=ISSUE)
    lab.forge.label(ISSUE, "umbrella")
    issue = lab.forge.issues[ISSUE]
    note = item("operator", ISSUE + "#issuecomment-1", "Pause until Friday", updated_at=WHEN)
    issue.update(comments=1, comments_log=[note])
    replay = Replay(lab)
    replay.fail["demo/project/issues", 1] = 503
    scan = replay.scan()
    assert scan["status"] == "partial"
    assert intake.preview(scan) == {"demo/project/issues": "retry", ISSUE: "manual_conversion"}
    case = scan["cases"][ISSUE]
    assert case["card"] == card and case["issue"]["comments_log"][0]["body"] == note["body"]
    replay.fail.clear()
    issue["comments_log"].clear()
    missing = replay.scan()
    assert missing["status"] == "partial" and intake.preview(missing) == {ISSUE: "retry"}
    issue["comments"] = 0
    latest = replay.scan()["cases"][ISSUE]
    assert latest["issue"]["operator_activity"] != case["issue"]["operator_activity"]
    assert lab.board()[card]["phase"] == "work"


def test_landing_evidence_is_tied_to_the_configured_destination(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    land(lab, card)
    pull = lab.forge.pulls[PR]
    pull.update(merge_commit_sha="2" * 40, merged_at=WHEN)
    replay = Replay(lab)
    comparison = f"demo/project/compare/{pull['merge_commit_sha']}...{HEAD}"
    for malformed in ([], {}):
        replay.routes[comparison] = malformed
        scan = replay.scan()
        assert scan["status"] == "partial" and intake.preview(scan) == {ISSUE: "retry"}
    replay.routes[comparison] = dict(status="ahead")
    case = replay.scan()["cases"][ISSUE]
    assert case["pulls"][PR]["integrated"] and case["acceptance"]["pulls"][PR]["head"] == HEAD
    replay.routes[comparison] = dict(status="diverged")
    assert not replay.scan()["cases"][ISSUE]["pulls"][PR]["integrated"]
    replay.fail[comparison, 1] = 404
    assert intake.preview(replay.scan()) == {ISSUE: "retry"}
    replay.fail["demo/project/branches/main", 1] = 503
    failure = replay.scan()
    assert failure["status"] == "partial"
    assert intake.preview(failure) == {"demo/project/target": "retry", ISSUE: "retry"}
    assert lab.board()[card]["phase"] == "verify" and lab.forge.issues[ISSUE]["state"] == "open"


def test_extra_conversation_comment_cannot_mask_a_missing_inline_hold(tmp_path):
    lab = Lab(tmp_path)
    deliver(lab)
    lab.forge.approve()
    pull = lab.forge.pulls[PR]
    pull.update(comments=1, review_comments=1)
    replay = Replay(lab)
    conversation = replay.routes["demo/project/issues/2/comments"]
    inline = replay.routes["demo/project/pulls/2/comments"]
    conversation.append(item("other", PR + "#issuecomment-2", "Update"))
    scan = replay.scan()
    assert scan["status"] == "partial" and intake.preview(scan) == {ISSUE: "retry"}
    assert PR not in scan["cases"][ISSUE]["pulls"]
    conversation.pop()
    inline.append(item("operator", PR + "#discussion_r1", "Hold"))
    recovered = replay.scan()["cases"][ISSUE]["pulls"][PR]
    assert recovered["comments_log"][-1]["body"] == "Hold"
    assert recovered["reviews"][-1]["state"] == "APPROVED"
    # Either counter on its own must be respected too.
    del pull["comments"]
    inline.clear()
    assert intake.preview(replay.scan())[ISSUE] == "retry"
    del pull["review_comments"]
    pull["comments"] = 2
    assert intake.preview(replay.scan())[ISSUE] == "retry"


def test_unavailable_target_does_not_change_the_objective(tmp_path):
    lab, parent, _, _ = test_planning.candidate(tmp_path)
    test_planning.approve(lab, parent)
    replay = Replay(lab)
    replay.fail["demo/project/branches/main", 1] = 503
    scan = replay.scan()
    assert intake.preview(scan) == {"demo/project/target": "retry", ISSUE: "retry"}
    assert "objective" not in scan["cases"][ISSUE]
    assert replay.reads["demo/project/branches/main", 1] == 1
    replay.fail.clear()
    assert not replay.scan()["cases"][ISSUE]["objective"]["reason"]


def test_unavailable_stack_comparison_retries_before_git_and_rechecks_after(tmp_path):
    lab = Lab(tmp_path)
    deliver(lab)
    parent = "b" * 40
    lab.forge.pulls[PR]["base"] = dict(ref="parent", sha=parent)
    replay = Replay(lab)
    comparison = f"demo/project/compare/{parent}...{HEAD}"
    replay.fail[comparison, 1] = 404
    with patch.object(conflicts, "_inspect", return_value=None) as inspect:
        failed = replay.scan()
        assert failed["status"] == "partial" and intake.preview(failed) == {ISSUE: "retry"}
        inspect.assert_not_called()
        assert replay.reads["demo/project/branches/main", 1] == 1
        replay.fail.clear()
        replay.routes[comparison] = dict(status="ahead")
        assert intake.preview(replay.scan()) == {ISSUE: "inspect"}
        inspect.assert_called_once()
        assert replay.reads["demo/project/branches/main", 1] == replay.reads["demo/project/pulls/2", 1] == 2


@pytest.mark.parametrize(
    "change,action",
    [
        ({"body": ISSUE}, "inconsistent"),
        ({"base": None}, "retry"),
        ({"merge_commit_sha": None}, "retry"),
        ({"merged": False}, "wait"),
    ],
)
def test_prerequisite_evidence_is_not_always_a_wait(tmp_path, change, action):
    lab = adoption(tmp_path)
    lab.tool(
        "intake", issue=ISSUE, dependencies=[PAST], require_closed=[PAST], merge_evidence={PAST: [DELIVERY]}
    )
    lab.forge.pulls[DELIVERY].update(change)
    scan = Replay(lab).scan()
    assert intake.preview(scan) == {ISSUE: action}
    assert scan["cases"][ISSUE]["prerequisites"][PAST]["obstacle"] == DELIVERY


def test_invalid_delivery_keeps_the_source_and_valid_delivery(tmp_path):
    lab = Lab(tmp_path)
    card = deliver(lab)
    issue = lab.forge.issues[ISSUE]
    issue["labels"] = []
    issue["comments_log"].append(item("operator", ISSUE + "#issuecomment-1", "Wait"))
    lab.operator("card.edit", card=card, links={"task": ISSUE, "delivery": PR, "delivery-2": OTHER})
    replay = Replay(lab)
    scan = replay.scan()
    case = scan["cases"][ISSUE]
    assert case["problems"][OTHER]["status"] == "inconsistent"
    assert case["issue"]["comments_log"][0]["body"] == "Wait"
    assert case["pulls"][PR]["head"]["sha"] == HEAD
    assert replay.reads.total() == 8 and all(path.startswith("demo/project/") for path, _ in replay.reads)
    replay.routes["demo/project/pulls/2"] = []
    partial = replay.scan()["cases"][ISSUE]
    assert partial["problems"][PR]["status"] == "retry"
    assert partial["issue"] == case["issue"]


def test_malformed_record_does_not_abort_other_reads(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    lab.forge.open(ISSUE + "2")
    replay = Replay(lab)
    replay.listings["demo/project"].insert(
        0, dict(html_url=ISSUE + "3", labels=[dict(name=None)], state="open")
    )
    replay.routes["demo/project/issues/1"] = []
    scan = replay.scan()
    assert scan["status"] == "partial"
    assert intake.preview(scan) == {"demo/project/issues": "retry", ISSUE: "retry", ISSUE + "2": "intake"}


def test_pause_then_resume_invalidates_only_the_interrupted_scan(tmp_path):
    lab = Lab(tmp_path)
    lab.forge.open()
    replay = Replay(lab)

    def pause_then_resume():
        lab.service.projects.pause(lab.project, True)
        lab.service.projects.pause(lab.project, False)

    replay.interrupt = pause_then_resume
    interrupted = replay.scan()
    assert interrupted["status"] == "stale" and not interrupted["cases"]
    assert intake.preview(replay.scan()) == {ISSUE: "intake"}


@pytest.mark.parametrize("advance", [False, True])
def test_conflict_scan_with_lagging_pr_base(tmp_path, monkeypatch, advance):
    lab = Lab(tmp_path)
    card = deliver(lab)
    pull = lab.forge.pulls[PR]
    pull.update(mergeable=False, base=dict(ref="main", sha="a" * 40))
    replay = Replay(lab)
    live = replay.routes["demo/project/branches/main"]["commit"]
    live["sha"] = "b" * 40

    def inspect(manager, repo, base, head):
        assert base == live["sha"] and head == HEAD
        # The PR snapshot catches up in both cases. Only a branch move invalidates the trial.
        pull["base"]["sha"] = base
        if advance:
            live["sha"] = "c" * 40
        return MergeConflict("source conflict")

    monkeypatch.setattr(conflicts, "_inspect", inspect)
    scan = replay.scan()
    assert replay.reads["demo/project/pulls/2", 1] == replay.reads["demo/project/branches/main", 1] == 2
    if advance:
        assert scan["status"] == "partial" and intake.preview(scan) == {ISSUE: "retry"}
    else:
        assert intake.preview(scan) == {ISSUE: "conflict"}
        assert scan["cases"][ISSUE]["pulls"][PR]["conflict"]["rework"]["base"] == live["sha"]
    assert lab.board()[card]["phase"] == "approval"
