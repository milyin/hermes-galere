"""Execute the full delivery using real Codex, Git, gh and a loopback GitHub origin."""

import json
import os
import shlex
import shutil
import ssl
import subprocess

import httpx
import pytest

from galere import github, logs, prompts, runtime, workspace
from galere.github import GitHub

from .fake import ISSUE, PR, Lab
from .local_github import local_github
from .local_model import codex_home, endpoint


def gh_command(role, signature, head):
    def call(*args):
        return 'GH_ENTERPRISE_TOKEN="$GH_TOKEN" ' + shlex.join(
            ["gh", "api", "repos/demo/project/" + args[0], *args[1:]]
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

    def __call__(self, body):
        with self.store.transaction(read=True) as tx:
            run = tx.one("SELECT * FROM runs WHERE kind='worker' AND handled=0")
        request = run["request"]
        role = run["worker"]
        if request not in self.commands:
            signature = prompts.signature(run)
            assert signature in str(body["input"]) and request in str(body["input"])
            command = gh_command(role, signature, self.api.head)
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
        return json.dumps(
            dict(
                status="approved" if role == "Reviewer" else "ready",
                request=request,
                links={"task": ISSUE, "delivery": PR},
            )
        )


@pytest.mark.skipif(not shutil.which("gh") or not shutil.which("codex"), reason="requires gh and Codex")
def test_real_gh_worker_delivery(tmp_path, monkeypatch):
    lab = Lab(tmp_path / "store")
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
                    return {"demo/project": "fixture-grant"}

            def checkout(store, run, grants):
                directory, env, names = workspace.prepare(store, run, grants, remote=lambda name: original)
                return directory, {**env, **api.env}, names

            lab.service.github = GitHub(
                lab.tool("configuration")["config"], {"demo/project": "fixture-manager"}, http
            )
            assert lab.tool("scan")["issues"][0]["url"] == ISSUE
            card = lab.tool("intake", issue=ISSUE)
            for role in ("Developer", "Reviewer", "Merger"):
                r = lab.engine.reserve_next(lab.project)
                assert r and r["worker"] == role
                runtime.supervise(lab.store, r["id"], apps=Apps(), prepare=checkout)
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
