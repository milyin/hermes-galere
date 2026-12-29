"""Approval notices and hosted runner retries against a scripted GitHub API."""

from urllib.parse import parse_qs, urlsplit

import pytest

from galere.github import GitHub, GitHubResponseError, Unavailable
from galere.manager import Manager

from .fake import HEAD, PR, Lab
from .queue_fixture import REPO, SECOND, resource
from .test_manager import OTHER, deliver


def action(job=100, name="Build on macos-latest", conclusion="cancelled", repo=REPO):
    return dict(
        id=job,
        head_sha=HEAD,
        app={"id": 15368},
        details_url=f"https://github.com/{repo}/actions/runs/50/job/{job}",
        status="completed" if conclusion else "queued",
        conclusion=conclusion,
        name=name,
    )


class Actions:
    def __init__(self, forge):
        forge.pages = GitHub.pages.__get__(self)
        forge.api = self.api
        self.checks = {REPO: [action()], SECOND: []}
        self.statuses = {REPO: [], SECOND: []}
        self.run = dict(
            id=50,
            head_sha=HEAD,
            status="completed",
            run_attempt=1,
            event="pull_request",
            head_repository=dict(full_name=REPO),
            pull_requests=[dict(number=2, head=dict(sha=HEAD), base=dict(ref="main"))],
        )
        self.annotation = dict(
            path=".github",
            annotation_level="failure",
            message="The job was not acquired by Runner of type hosted even after multiple attempts",
        )
        self.job = dict(run_id=50, runner_id=0, runner_name="", steps=[])
        self.posts = []
        self.failure = None
        self.on_jobs = lambda: None

    def api(self, repo, path, method="GET", body=None):
        endpoint = urlsplit(path)
        query = parse_qs(endpoint.query)
        if method == "POST":
            self.posts.append((repo, path))
            if self.failure:
                raise self.failure
            return {}
        assert method == "GET"
        if path == "actions/runs/50":
            return self.run
        page = int(query["page"][0])
        assert query["per_page"] == ["100"]
        if endpoint.path == f"commits/{self.run['head_sha']}/check-runs":
            assert query["filter"] == ["latest"]
            rows, key = self.checks[repo], "check_runs"
        elif endpoint.path == f"commits/{self.run['head_sha']}/status":
            rows, key = self.statuses[repo], "statuses"
        elif endpoint.path.endswith("/annotations"):
            return [self.annotation] if endpoint.path.split("/")[1] in {"100", "101", "102"} else []
        else:
            assert endpoint.path == "actions/runs/50/jobs" and query["filter"] == ["latest"]
            self.on_jobs()
            rows, key = [dict(c, **self.job) for c in self.checks[repo]], "jobs"
        if isinstance(rows, Exception):
            raise rows
        return {"total_count": len(rows), key: rows[(page - 1) * 100 : page * 100]}


def notice(lab):
    return next(
        n.get("ci", []) for n in lab.service.read("overview", {})["notices"] if n["kind"] == "approval"
    )


def test_coordinated_approval_retry_recovery_and_unchanged_review(tmp_path):
    lab = Lab(tmp_path, resources=[resource(), resource(SECOND)])
    api = Actions(lab.forge)
    api.checks[REPO] += [
        action(101, "Test on macos-latest"),
        action(110, "CI status checks", "failure"),
        action(111, "Publish", "skipped"),
    ]
    api.checks[SECOND] = [action(i, "OK", "success", SECOND) for i in range(1000, 1100)] + [
        action(112, "Integration tests", "failure", SECOND),
        action(113, "Lint", None, SECOND),
    ]
    api.statuses[SECOND] = [dict(context="Coverage", state="error")]
    card = deliver(lab, (PR, OTHER))
    first, second = notice(lab)
    assert first["url"] == PR and second["url"] == OTHER and first["head"] == second["head"] == HEAD
    assert [p["state"] for p in first["problems"]] == ["No hosted runner", "No hosted runner", "failure"]
    assert [p["state"] for p in second["problems"]] == ["failure", "queued", "error"]
    assert first["problems"][0]["url"] == action()["details_url"]
    assert not api.posts
    lab.reconcile_sources()
    assert "retry requested" in notice(lab)[0]["problems"][0]["message"]
    lab.boot()
    lab.reconcile_sources()
    assert api.posts == [(REPO, "actions/jobs/100/rerun")]
    api.run["run_attempt"] += 1
    api.checks[REPO][0] = action(102)  # GitHub assigns a new ID when the retry also fails.
    lab.reconcile_sources()
    assert "limit reached" in notice(lab)[0]["problems"][0]["message"]
    assert api.posts == [(REPO, "actions/jobs/100/rerun"), (REPO, "actions/jobs/101/rerun")]
    for repo in api.checks:
        api.checks[repo] = [action(125, "Test", "success", repo)]
        api.statuses[repo] = []
    lab.reconcile_sources()
    assert notice(lab) == []
    assert lab.board()[card]["phase"] == "approval" and not lab.pending
    lab.forge.approve()
    lab.forge.approve(url=OTHER)
    proof = lab.tool("confirm", card=card)
    assert {url: p["head"] for url, p in proof["pulls"].items()} == {PR: HEAD, OTHER: HEAD}


@pytest.mark.parametrize(
    "failure,reason",
    [(GitHubResponseError(403, "POST", "job"), "Actions write"), (Unavailable("lost"), "unconfirmed")],
)
def test_retry_failure_is_durable_and_an_unreadable_pr_does_not_hide_another(tmp_path, failure, reason):
    lab = Lab(tmp_path, resources=[resource(), resource(SECOND)])
    api = Actions(lab.forge)
    api.failure = failure
    api.checks[SECOND] = Unavailable("private error")
    deliver(lab, (OTHER, PR))
    lab.reconcile_sources()
    lab.boot()
    lab.reconcile_sources()
    other, first = notice(lab)
    assert other["problems"][0]["name"] == "Checks unavailable"
    assert reason in first["problems"][0]["message"]
    assert api.posts == [(REPO, "actions/jobs/100/rerun")]


@pytest.mark.parametrize(
    "reason",
    [
        "test",
        "cancel",
        "notice",
        "other_app",
        "assigned",
        "steps",
        "fork",
        "other_pr",
        "running",
        "stale",
        "park",
        "push",
    ],
)
def test_unconfirmed_or_stale_jobs_are_never_retried(tmp_path, reason):
    lab = Lab(tmp_path)
    api = Actions(lab.forge)
    if reason == "test":
        api.checks[REPO] = [action(114, "Unit tests", "failure")]
    elif reason == "cancel":
        api.annotation["message"] = "The operation was canceled."
    elif reason == "notice":
        api.annotation["annotation_level"] = "notice"
    elif reason == "other_app":
        api.checks[REPO][0]["app"]["id"] = 1
    elif reason == "assigned":
        api.job["runner_id"] = 123
    elif reason == "steps":
        api.job["steps"] = [dict(name="Test", conclusion="failure")]
    elif reason == "fork":
        api.run["head_repository"]["full_name"] = "external/project"
    elif reason == "other_pr":
        api.run["pull_requests"][0]["number"] = 5
    elif reason == "running":
        api.run["status"] = "in_progress"
    card = deliver(lab)
    if reason == "stale":
        api.checks[REPO][0]["head_sha"] = lab.forge.pulls[PR]["head"]["sha"] = "2" * 40
        api.run["head_sha"] = api.run["pull_requests"][0]["head"]["sha"] = "2" * 40
    elif reason == "park":
        api.on_jobs = lambda: lab.operator("card.park", card=card)
    elif reason == "push":
        api.on_jobs = lambda: lab.forge.pulls[PR]["head"].update(sha="3" * 40)
    lab.reconcile_sources()
    assert not api.posts
    assert lab.board()[card]["phase"] == "approval"
    if reason in {"test", "cancel", "notice", "other_app", "assigned", "steps"}:
        assert notice(lab)[0]["problems"][0]["state"] in {"failure", "cancelled"}
    if reason == "stale":
        assert "recorded review" in notice(lab)[0]["problems"][0]["message"]


def test_scheduled_manager_uses_its_scoped_settings_and_respects_new_holds(tmp_path):
    lab = Lab(tmp_path, schedules={"intake": {"agent": "GitHubManager", "cron": "* * * * *"}})
    api = Actions(lab.forge)
    api.run["status"] = "in_progress"
    card = deliver(lab)
    lab.engine.now(lab.project, "intake")
    cfg = lab.active("GitHubManager")["context"]["project"]
    manager = Manager(lab.store, lab.project, lab.forge, cfg)
    api.run["status"] = "completed"
    api.on_jobs = lambda: lab.operator("card.park", card=card)
    manager.reconcile()
    assert lab.board()[card]["hold"] and not api.posts
    api.on_jobs = lambda: None
    lab.operator("card.unpark", card=card)
    manager.reconcile()
    assert api.posts == [(REPO, "actions/jobs/100/rerun")]
