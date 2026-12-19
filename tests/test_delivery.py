"""Execute the full delivery using real Codex, Git, gh and a loopback GitHub origin."""

import json
import os
import shlex
import shutil
import ssl
import subprocess
from contextlib import contextmanager

import httpx
import pytest

from galere import github, logs, prompts, runtime, workspace
from galere.config import default_workers
from galere.github import GitHub

from .fake import ISSUE, PR, Lab, item
from .local_github import local_github
from .local_model import codex_home, endpoint


def gh_command(role, signature, head):
    def call(*args):
        return 'GH_ENTERPRISE_TOKEN="$GH_TOKEN" ' + shlex.join(
            ["gh", "api", "repos/demo/project/" + args[0], *args[1:]]
        )

    if role in {"Architect", "QA"}:
        note = (
            f"Galère plan / build\nPriority: 900\nStatus: verify\n"
            f"- [x] {ISSUE}1 Completed work\nTarget: demo/project@{head}"
            if role == "Architect"
            else f"Checked {ISSUE}#issuecomment-1 against {head}. The expected file is present."
        )
        return f'cd demo--project && test "$(git rev-parse HEAD)" = {head} && ' + call(
            "issues/1/comments", "--method", "POST", "-f", "body=" + note + "\n" + signature
        )
    if role == "Developer":
        return (
            "cd demo--project && git switch -c feature && echo tested > feature.txt && "
            "git add feature.txt && git commit -m 'Test feature' && git push origin feature && "
            + call(
                "pulls",
                "--method",
                "POST",
                "-f",
                "title=Update",
                "-f",
                "base=main",
                "-f",
                "head=feature",
                "-f",
                "body=Refs " + ISSUE + "\n" + signature,
            )
        )
    verify = (
        'cd demo--project && test "$(git rev-parse origin/feature)" = '
        + head
        + ' && test "$(git show origin/feature:feature.txt)" = tested && '
    )
    if role == "Reviewer":
        return verify + call(
            "issues/2/comments", "--method", "POST", "-f", "body=Approved " + head + "\n" + signature
        )
    assert role == "Merger"
    return (
        verify
        + "git merge --ff-only origin/feature && "
        + call("pulls/2/merge", "--method", "PUT", "-f", "sha=" + head)
    )


class Script:
    """Issue a single, role-specific gh call and acknowledge only its real response."""

    def __init__(self, store):
        self.store = store
        self.commands = {}
        self.results = []
        self.discussion = False
        self.links = {}

    def report_command(self, run, signature):
        refs = run["context"]["links"].copy()
        stage = run["config"].get("report_stage")
        n = len(self.api.forge.issues[ISSUE]["comments_log"]) + 1
        issue = "1"
        if stage == "apply":
            issue = "11"
            note = (
                f"Galère plan / build\nPriority: 876\nStatus: tracking\n"
                f"Decision {refs['approval']} on {refs['report']}. Preserve API."
            )
            refs["plan"] = ISSUE + "1#issuecomment-1"
        elif stage == "review":
            note = f"Finding {refs['report']}\nUmbrella: {ISSUE}1\nKeep compatibility. Approve this plan?"
            refs["proposal"] = ISSUE + f"#issuecomment-{n}"
        else:
            assert run["worker"] == "Developer"
            note = "Measured a regression in the current release."
            refs["report"] = ISSUE + f"#issuecomment-{n}"
        self.links[run["request"]] = refs
        return 'GH_ENTERPRISE_TOKEN="$GH_TOKEN" ' + shlex.join(
            [
                "gh",
                "api",
                f"repos/demo/project/issues/{issue}/comments",
                "--method",
                "POST",
                "-f",
                "body=" + note + "\n" + signature,
            ]
        )

    def __call__(self, body):
        with self.store.transaction(read=True) as tx:
            run = tx.one("SELECT * FROM runs WHERE kind='worker' AND handled=0")
        request = run["request"]
        role = run["worker"]
        if request not in self.commands:
            signature = prompts.signature(run)
            assert signature in str(body["input"]) and request in str(body["input"])
            command = (
                self.report_command(run, signature)
                if self.discussion
                else gh_command(role, signature, self.api.head)
            )
            self.commands[request] = command
            return dict(
                id="fc_" + request,
                type="function_call",
                name="exec_command",
                status="completed",
                call_id="ct_" + request,
                arguments=json.dumps(dict(cmd=command, login=False)),
            )
        output = [x["output"] for x in body["input"] if x.get("type") == "function_call_output"][-1]
        self.results.append(output)
        if "code 0" not in output or (role == "Merger" and "true" not in output):
            return json.dumps(dict(status="blocked", request=request, reason="gh command failed"))
        if self.discussion:
            return json.dumps(dict(status="ready", request=request, links=self.links[request]))
        if role == "Architect":
            return json.dumps(dict(status="ready", request=request, reason="Checked all requirements."))
        if role == "QA":
            return json.dumps(
                dict(
                    status="ready",
                    request=request,
                    links=dict(task=ISSUE, plan=ISSUE + "#issuecomment-1", report=ISSUE + "#issuecomment-2"),
                )
            )
        return json.dumps(
            dict(
                status="approved" if role == "Reviewer" else "ready",
                request=request,
                links={"task": ISSUE, "delivery": PR},
            )
        )


pytestmark = pytest.mark.skipif(
    not shutil.which("gh") or not shutil.which("codex"), reason="requires gh and Codex"
)


@contextmanager
def worker_origin(tmp_path, monkeypatch, **config):
    lab = Lab(tmp_path / "store", **config)
    monkeypatch.setenv("HOME", str(tmp_path))
    home = tmp_path / "codex"
    monkeypatch.setenv("CODEX_HOME", str(home))
    script = Script(lab.store)

    with local_github(tmp_path) as api, endpoint(script) as (port, calls):
        script.api = api
        original = api.git.url
        monkeypatch.setattr(github, "API", api.base)
        codex_home(home, port)
        with httpx.Client(
            verify=ssl.create_default_context(cafile=api.env["SSL_CERT_FILE"]), trust_env=False
        ) as http:

            class Apps:
                client = http

                def grants(self, cfg, worker):
                    if script.discussion and worker == "Architect":
                        return {"demo/project": "fixture-architect"}
                    return {"demo/project": "fixture-grant"}

            def checkout(store, run, grants):
                directory, env, names = workspace.prepare(store, run, grants, remote=lambda name: original)
                return directory, {**env, **api.env}, names

            lab.service.github = GitHub(
                lab.tool("configuration")["config"], {"demo/project": "fixture-manager"}, http
            )
            yield lab, api, script, calls, Apps(), checkout


def test_real_gh_worker_delivery(tmp_path, monkeypatch):
    with worker_origin(tmp_path, monkeypatch) as (lab, api, script, calls, apps, checkout):
        assert lab.tool("scan")["issues"][0]["url"] == ISSUE
        card = lab.tool("intake", issue=ISSUE)
        for role in ("Developer", "Reviewer", "Merger"):
            r = lab.engine.reserve_next(lab.project)
            assert r and r["worker"] == role
            runtime.supervise(lab.store, r["id"], apps=apps, prepare=checkout)
            assert lab.engine.collect(r["request"])
            with lab.store.transaction(read=True) as tx:
                run = tx.run(r["id"])
                expect = "approved" if role == "Reviewer" else "ready"
                assert run["result"] == expect, (
                    logs.transcript(lab.store, run),
                    script.results,
                    api.unexpected,
                )
                assert "fixture-grant" not in str(logs.transcript(lab.store, run))
                # The tool call and its follow-up each used two synthetic tokens.
                assert run["metrics"]["tokens"] == 4
            if role == "Reviewer":
                assert not lab.engine.reserve_next(lab.project)
                api.forge.approve(head=api.head)
                lab.tool("confirm", card=card)
        lab.tool("close", card=card)
        assert lab.board()[card]["closed"] and api.forge.issues[ISSUE]["state"] == "closed"
        assert api.merged == [api.git.head("main")] == [api.git.head("feature")]
        assert api.git.git("-C", api.git.name, "show", "main:feature.txt") == "tested"
        assert api.git.git("-C", api.git.name, "log", "-1", "--format=%an") == "example[bot]"
        assert not api.unexpected and len(calls) == 6 and len(script.results) == 3
        assert "fixture-grant" not in str(calls) and "fixture-manager" not in str(calls)
        assert [x[0] for x in api.requests if x[0] != "GET"] == ["POST", "POST", "PUT", "PATCH"]
        # Also exercise the usual high-level gh commands and their GraphQL read paths.
        for kind, n, state in (("issue", "1", "CLOSED"), ("pr", "2", "CLOSED")):
            proc = subprocess.run(
                ["gh", kind, "view", n, "--repo", api.host + "/demo/project", "--json", "number,state"],
                cwd=tmp_path,
                env={
                    **api.env,
                    "GH_ENTERPRISE_TOKEN": "fixture-grant",
                    "GH_NO_UPDATE_NOTIFIER": "1",
                    "HOME": str(tmp_path),
                    "PATH": os.environ["PATH"],
                },
                text=True,
                capture_output=True,
                timeout=10,
            )
            assert proc.returncode == 0, proc.stderr
            assert json.loads(proc.stdout) == dict(number=int(n), state=state)
        assert not api.unexpected


def test_real_gh_architect_and_independent_check(tmp_path, monkeypatch):
    schedules = {"plan": {"agent": "Architect", "cron": "0 8 * * *"}}
    with worker_origin(tmp_path, monkeypatch, schedules=schedules) as (
        lab,
        api,
        script,
        calls,
        apps,
        checkout,
    ):
        api.head = api.git.head("main")
        api.forge.label(ISSUE, "umbrella")
        api.forge.open(ISSUE + "1")
        api.forge.issues[ISSUE + "1"]["state"] = "closed"
        card = lab.tool("intake", issue=ISSUE)
        active = []
        monkeypatch.setattr(lab, "start", active.append)
        lab.engine.tick()
        for role in ("Architect", "QA"):
            assert len(active) == 1
            r = active.pop()
            assert r["worker"] == role
            assert r["card"] == (None if role == "Architect" else card)
            runtime.supervise(lab.store, r["id"], apps=apps, prepare=checkout)
            assert lab.engine.collect(r["request"])
            with lab.store.transaction(read=True) as tx:
                result = tx.run(r["id"])
                assert result["result"] == "ready", (
                    logs.transcript(lab.store, result),
                    script.results,
                    api.unexpected,
                )
            lab.tool("scan")
            lab.engine.tick()
        row = lab.board()[card]
        assert row["phase"] == "approval" and row["effective"] == 900
        assert api.forge.issues[ISSUE]["state"] == "open" and not active
        assert not api.merged and not api.unexpected
        decision = item(
            "operator",
            ISSUE + "#issuecomment-3",
            "I agree to close this whole objective.",
            updated_at="2026-01-01T04:05:00Z",
        )
        api.forge.issues[ISSUE]["comments_log"].append(decision)
        lab.tool("confirm", card=card, comment=decision["html_url"])
        lab.tool("close", card=card)
        assert lab.board()[card]["closed"] and api.forge.issues[ISSUE]["state"] == "closed"
        assert not api.unexpected and len(calls) == 4
        assert [x[0] for x in api.requests if x[0] != "GET"] == ["POST", "POST", "PATCH"]


def test_real_gh_report_revision_and_architect_close(tmp_path, monkeypatch):
    workers = {k: v.model_dump() for k, v in default_workers().items()}
    workers["Architect"]["app"] = "planner"
    apps = dict(
        default=dict(id=1, installation=1, slug="example"),
        planner=dict(id=2, installation=2, slug="architect"),
    )
    with worker_origin(tmp_path, monkeypatch, workers=workers, apps=apps) as (
        lab,
        api,
        script,
        calls,
        auth,
        checkout,
    ):
        script.discussion = True
        api.forge.open(ISSUE + "1")
        api.forge.label(ISSUE + "1", "umbrella")
        card = lab.tool("intake", issue=ISSUE)
        root = lab.tool("intake", issue=ISSUE + "1")
        threads = set()
        for stage in (None, "review", "review", "apply"):
            run = lab.engine.reserve_next(lab.project)
            assert run["worker"] == ("Architect" if stage else "Developer") and run["card"] == card
            assert run["config"].get("report_stage") == stage
            runtime.supervise(lab.store, run["id"], apps=auth, prepare=checkout)
            assert lab.engine.collect(run["request"])
            with lab.store.transaction(read=True) as tx:
                result = tx.run(run["id"])
                assert result["result"] == "ready", (
                    logs.transcript(lab.store, result),
                    script.results,
                    api.unexpected,
                )
                if stage:
                    threads.add(tx.one("SELECT thread FROM sessions WHERE id=?", run["session"])["thread"])
            if stage != "review":
                continue
            assert lab.board()[card]["phase"] == "report_decision"
            assert lab.engine.reserve_next(lab.project) is None
            assert api.forge.issues[ISSUE]["state"] == "open"
            assert not api.forge.issues[ISSUE + "1"]["comments_log"]
            comments = api.forge.issues[ISSUE]["comments_log"]
            n = len(comments) + 1
            url = ISSUE + f"#issuecomment-{n}"
            comments.append(
                item(
                    "operator",
                    url,
                    "Preserve the API." if n == 3 else "I approve the revised plan.",
                    created_at=f"2026-01-01T04:0{n}:00Z",
                )
            )
            if n == 3:
                lab.tool("feedback", card=card, evidence=url)
            else:
                lab.tool("confirm", card=card, comment=url)
        assert len(threads) == 1 and None not in threads
        lab.tool("scan")
        assert lab.board()[card]["closed"] and lab.board()[root]["plan"]["priority"] == 876
        assert (
            api.forge.issues[ISSUE]["state"] == "closed" and api.forge.issues[ISSUE + "1"]["state"] == "open"
        )
        assert not api.merged and not api.unexpected
        assert [
            (verb, path.split("/project/")[-1], actor) for verb, path, actor in api.requests if verb != "GET"
        ] == [
            ("POST", "issues/1/comments", "example[bot]"),
            ("POST", "issues/1/comments", "architect[bot]"),
            ("POST", "issues/1/comments", "architect[bot]"),
            ("POST", "issues/11/comments", "architect[bot]"),
            ("PATCH", "issues/1", "architect[bot]"),
        ]
