"""Execute the full delivery using real coding CLIs, Git, gh and a loopback GitHub origin."""

import json
import os
import shlex
import shutil
import ssl
import subprocess
from contextlib import contextmanager
from types import SimpleNamespace

import httpx
import pytest

from galere import documents, github, logs, permission_notices, prompts, runtime, workspace
from galere.github import GitHub, Unavailable
from galere.merge_git import Candidate
from galere.projects import History

from .copilot_provider import install, share_package
from .fake import ISSUE, PR, Lab, item
from .local_git import local_git
from .local_github import local_github
from .local_model import codex_home, endpoint
from .native_external import local_login
from .queue_fixture import GENERATOR, REPO, SECOND, TARGET, Repo, command, integration_lab
from .test_manager import OTHER
from .test_operations import profile


def gh_command(role, signature, head, *, objective=False):
    def call(*args):
        return shlex.join(["gh", "api", "repos/demo/project/" + args[0], *args[1:]])

    if role == "Architect" or objective:
        note = (
            f"Galère plan / build\nPriority: 900\nThe requested file landed.\n- [x] {ISSUE}1 Completed work"
            if role == "Architect"
            else "I checked the integrated branch. The expected file is present."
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
                "-F",
                "draft=true",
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
    raise AssertionError(f"Unexpected coding model for {role}")


class Script:
    """Issue a single, role-specific gh call and acknowledge only its real response."""

    def __init__(self, store):
        self.store = store
        self.commands = {}
        self.results = []
        self.discussion = False
        self.links = {}
        self.origins = {}

    def report_command(self, run, signature):
        refs = run["context"]["links"].copy()
        stage = run["config"].get("report_stage")
        n = len(self.api.forge.issues[ISSUE]["comments_log"]) + 1
        issue = "1"
        if stage == "apply":
            issue = "11"
            note = "Galère plan / build\nPriority: 876\nWe agreed to keep the public API stable."
            refs["plan"] = ISSUE + "1#issuecomment-1"
        elif stage == "review":
            note = (
                "I suggest changing the API to address the regression. Can I update the release plan?"
                if n == 2
                else "I can optimize this internally and preserve the API. Do you approve?"
            )
            refs["proposal"] = ISSUE + f"#issuecomment-{n}"
        else:
            assert run["worker"] == "Developer"
            note = "Measured a regression in the current release."
            refs["report"] = ISSUE + f"#issuecomment-{n}"
        self.links[run["request"]] = refs
        return shlex.join(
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
        copilot = run["config"]["harness"] == "copilot"
        if request not in self.commands:
            signature = prompts.signature(run)
            assert signature in str(body["input"]) and request in str(body["input"])
            if "planning" in run["context"]:
                assert str(body["input"]).count("github_repository") >= 2
                assert "release/2" in str(body["input"])
                assert "partial deliveries" in str(body["input"]) and "open or reuse" in str(body["input"])
            command = (
                self.plan_command(signature)
                if "planning" in run["context"]
                else self.report_command(run, signature)
                if self.discussion
                else gh_command(role, signature, self.api.head, objective="verification" in run["context"])
            )
            if copilot:
                command += " && echo GALERE_SUCCESS"
            self.commands[request] = command
            return dict(
                id="fc_" + request,
                type="function_call",
                name="bash" if copilot else "exec_command",
                status="completed",
                call_id="ct_" + request,
                arguments=json.dumps(
                    dict(command=command, description="Test delivery")
                    if copilot
                    else dict(cmd=command, login=False)
                ),
            )
        output = [x["output"] for x in body["input"] if x.get("type") == "function_call_output"][-1]
        self.results.append(output)
        success = "GALERE_SUCCESS" if copilot else "code 0"
        if success not in output:
            return json.dumps(dict(status="blocked", request=request, reason="gh command failed"))
        if "planning" in run["context"]:
            return json.dumps(
                dict(status="ready", request=request, reason="Checked both integrated targets.")
            )
        if self.discussion:
            return json.dumps(
                dict(
                    status="report" if role == "Developer" else "ready",
                    request=request,
                    links=self.links[request],
                )
            )
        if role == "Architect":
            return json.dumps(
                dict(
                    status="ready",
                    request=request,
                    links=dict(task=ISSUE, plan=ISSUE + "#issuecomment-1"),
                    reason="Checked all requirements.",
                )
            )
        if "verification" in run["context"]:
            return json.dumps(
                dict(
                    status="accept",
                    request=request,
                    links=dict(task=ISSUE, plan=ISSUE + "#issuecomment-1", report=ISSUE + "#issuecomment-2"),
                )
            )
        return json.dumps(
            dict(
                status="accept" if role == "Reviewer" else "ready",
                request=request,
                links={"task": ISSUE, "delivery": PR},
            )
        )


pytestmark = pytest.mark.skipif(not shutil.which("gh"), reason="requires gh")


@contextmanager
def worker_origin(tmp_path, monkeypatch, **config):
    tools = {w.get("harness", "codex") for w in config.get("workers", {}).values()} or {"codex"}
    for tool in tools:
        if not shutil.which(tool):
            pytest.skip(f"requires {tool}")
    lab = Lab(tmp_path / "store", **config)
    monkeypatch.setenv("HOME", str(tmp_path))
    home = tmp_path / "codex"
    monkeypatch.setenv("CODEX_HOME", str(home))
    script = Script(lab.store)

    with local_github(tmp_path) as api, endpoint(script) as (port, calls):
        script.api = api
        original = api.git.url
        monkeypatch.setattr(workspace, "repository", lambda name: script.origins.get(name, original))
        monkeypatch.setattr(github, "API", api.base)
        if "codex" in tools:
            codex_home(home, port)
        if "copilot" in tools:
            share_package(tmp_path)
            install(tmp_path / "bin", port)
            monkeypatch.setenv("PATH", str(tmp_path / "bin") + os.pathsep + os.environ["PATH"])
            monkeypatch.setenv("COPILOT_HOME", str(tmp_path / "copilot"))
        with httpx.Client(
            verify=ssl.create_default_context(cafile=api.env["SSL_CERT_FILE"]), trust_env=False
        ) as http:

            class Apps:
                client = http

                def grants(self, cfg, worker):
                    token = (
                        "fixture-architect"
                        if (script.discussion or hasattr(script, "plan_command")) and worker == "Architect"
                        else "fixture-grant"
                    )
                    if worker == "GitHubManager":
                        token = "fixture-manager"
                    return {repo["name"]: token for repo in cfg["resources"]}

            def checkout(store, run, access):
                directory, env, names = workspace.prepare(
                    store, run, access, remote=lambda name: script.origins.get(name, original)
                )
                local_login(env, api.host)
                return directory, {**env, **api.env}, names

            lab.service.github = GitHub(
                lab.tool("configuration")["config"], {"demo/project": "fixture-manager"}, http
            )
            lab.engine.github = lab.service.github
            lab.engine.apps = Apps()
            yield lab, api, script, calls, lab.engine.apps, checkout


@pytest.mark.parametrize(
    "copilots", [(), ("Reviewer",), tuple(documents.seed()["workers"])], ids=["codex", "mixed", "copilot"]
)
def test_real_gh_worker_delivery(tmp_path, monkeypatch, copilots):
    workflow = documents.seed()
    workers = workflow["workers"]
    texts = workflow["prompt_templates"]
    texts["attribution"] = "Project signature · {{signature}}"
    texts["private_evidence"] = "Review archive for {{choices}} in {{folder}}"
    texts["choices"] = "Project outcomes\n{{choices}}"
    for key in copilots:
        workers[key]["harness"] = "copilot"
    with worker_origin(tmp_path, monkeypatch, workers=workers, prompt_templates=texts) as (
        lab,
        api,
        script,
        calls,
        apps,
        checkout,
    ):
        card = lab.tool("intake", issue=ISSUE)
        for role in ("Developer", "Reviewer", "Merge queue"):
            r = lab.engine.reserve_next(lab.project)
            assert r and r["worker"] == role
            if role == "Reviewer":
                # Simulate premature promotion between Worker turns.
                api.forge.pulls[PR]["draft"] = False
            runtime.supervise(lab.store, r["id"], apps=apps, prepare=checkout)
            assert lab.engine.collect(r["request"])
            with lab.store.transaction(read=True) as tx:
                run = tx.run(r["id"])
                if run["kind"] == "merge":
                    assert run["result"] == "ready", (run, logs.transcript(lab.store, run))
                    assert run["session"] is None and "tokens" not in run["metrics"]
                    assert run["metrics"]["landings"][0]["head"] == api.head
                    continue
                assert run["config"]["harness"] == ("copilot" if role in copilots else "codex")
                expect = "accept" if role == "Reviewer" else "ready"
                assert run["result"] == expect, (
                    logs.transcript(lab.store, run),
                    script.results,
                    api.unexpected,
                )
                assert "fixture-grant" not in str(logs.transcript(lab.store, run))
                # The tool call and its follow-up each used two synthetic tokens.
                assert run["metrics"]["tokens"] == 4
            assert api.forge.pulls[PR]["draft"] == (role == "Developer")
            if role == "Reviewer":
                assert not lab.engine.reserve_next(lab.project)
                api.forge.approve(head=api.head)
                lab.tool("confirm", card=card)
        assert lab.board()[card]["closed"] and api.forge.issues[ISSUE]["state"] == "closed"
        assert api.merged == [api.git.head("main")]
        assert api.git.git("-C", api.git.name, "rev-parse", "main^2") == api.git.head("feature")
        assert api.git.git("-C", api.git.name, "show", "main:feature.txt") == "tested"
        assert api.git.git("-C", api.git.name, "log", "-1", "--format=%an", "feature") == "example[bot]"
        assert not api.unexpected and len(calls) == 4 and len(script.results) == 2
        for role, turn in zip(("Developer", "Reviewer"), calls[::2]):
            sent = str(turn["input"])
            assert f"Project signature · {role}" in sent and "Project outcomes" in sent
            assert ("Review archive for accept" in sent) == (role == "Reviewer")
            assert "keep_approval" not in sent
        assert "fixture-grant" not in str(calls) and "fixture-manager" not in str(calls)
        assert [x[0] for x in api.requests if x[0] != "GET"] == [
            "POST",
            "POST",
            "POST",
            "POST",
            "PUT",
            "PATCH",
        ]

        # Run the Manager's native gh commands against the same delivery.
        repo = "demo/project"
        with github.cli_environment({repo: "fixture-manager"}, {repo: "manager[bot]"}) as access:
            local_login(access[0], api.host)
            prefix = github.manager_commands(*access)[repo].replace("github.com", api.host)
            for kind, n in (("issue", "1"), ("pr", "2")):
                proc = subprocess.run(
                    ["sh", "-c", prefix + f" {kind} view {n} --json number,state"],
                    cwd=tmp_path,
                    env={**api.env, "HOME": str(tmp_path), "PATH": os.environ["PATH"]},
                    text=True,
                    capture_output=True,
                    timeout=10,
                )
                assert proc.returncode == 0, proc.stderr
                assert json.loads(proc.stdout) == dict(number=int(n), state="CLOSED")
                assert api.requests[-1] == ("POST", "/api/graphql", "manager[bot]")
        assert not api.unexpected


@pytest.mark.parametrize("consent", ["comment", "closure"])
def test_real_gh_architect_and_independent_check(tmp_path, monkeypatch, consent):
    schedules = {"plan": {"agent": "Architect", "assignment": "plan", "cron": "0 8 * * *"}}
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
        lab.engine.tick(timers=False)
        for role in ("Architect", "Reviewer"):
            assert len(active) == 1
            r = active.pop()
            assert r["worker"] == role
            assert r["card"] == card
            runtime.supervise(lab.store, r["id"], apps=apps, prepare=checkout)
            assert lab.engine.collect(r["request"])
            with lab.store.transaction(read=True) as tx:
                result = tx.run(r["id"])
                assert result["result"] == ("accept" if role == "Reviewer" else "ready"), (
                    logs.transcript(lab.store, result),
                    script.results,
                    api.unexpected,
                )
            lab.reconcile_sources()
            lab.engine.tick(timers=False)
        row = lab.board()[card]
        assert row["phase"] == "approval" and row["effective"] == 900
        assert row["plan"]["targets"] == {"demo/project": api.head}
        assert api.forge.issues[ISSUE]["state"] == "open" and not active
        assert not api.merged and not api.unexpected
        if consent == "closure":
            api.forge.issues[ISSUE].update(
                state="closed",
                state_reason="completed",
                closed_by={"login": "operator"},
                closed_at="2026-01-01T04:05:00Z",
            )
            # Advance main before the first scan of the completed issue.
            reviewed = api.head
            api.head = api.git.integrate(reviewed)
            lab.reconcile_sources()
            lab.tool("confirm", card=card)
            assert lab.board()[card]["plan"]["targets"] == {"demo/project": reviewed}
        else:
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
        expected = ["POST", "POST"] + (["PATCH"] if consent == "comment" else [])
        assert [x[0] for x in api.requests if x[0] != "GET"] == expected


@pytest.mark.parametrize("architect", ["codex", "copilot"])
def test_real_gh_report_revision_and_architect_close(tmp_path, monkeypatch, architect):
    workers = documents.seed()["workers"]
    workers["Architect"].update(app="planner", harness=architect)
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
                assert result["result"] == ("ready" if stage else "report"), (
                    logs.transcript(lab.store, result),
                    script.results,
                    api.unexpected,
                )
                if stage:
                    threads.add(tx.one("SELECT thread FROM sessions WHERE id=?", run["session"])["thread"])
                assert (
                    result["metrics"]["published"]
                    == {None: "report", "review": "proposal", "apply": "plan"}[stage]
                )
            if stage != "review":
                continue
            assert lab.board()[card]["phase"] == "report_decision"
            assert not lab.board()[card]["eligible"]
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
        lab.reconcile_sources()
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


def test_scheduled_architect_reproduces_a_partial_merge_and_reuses_one_repair(tmp_path, monkeypatch):
    """Two real remotes diverged when an integration stopped after its first push."""
    from galere.config import Project

    from .fake import project

    cfg = Project.parse(
        project(
            resources=[
                dict(type="github_repository", name="demo/project", branch="main"),
                dict(type="github_repository", name="demo/consumer", branch="release/2"),
            ],
            schedules={"check": {"agent": "Architect", "assignment": "plan", "cron": "* * * * *"}},
        )
    )
    cfg["apps"]["planner"] = dict(id=2, installation=2, slug="architect")
    cfg["workers"]["Architect"]["app"] = "planner"
    consumer_dir = tmp_path / "consumer"
    consumer_dir.mkdir()
    with (
        local_git(consumer_dir) as consumer,
        worker_origin(tmp_path, monkeypatch, **cfg) as (lab, api, script, calls, apps, checkout),
    ):
        script.origins["demo/consumer"] = consumer.url

        def publish(repo, version, branch):
            (repo.home / "seed" / "API").write_text(version)
            repo.git("-C", "seed", "add", "API")
            repo.git(
                "-C",
                "seed",
                "-c",
                "user.name=Tester",
                "-c",
                "user.email=test@example.org",
                "commit",
                "-m",
                version,
            )
            repo.git("-C", "seed", "push", str(repo.home / repo.name), "HEAD:" + branch)

        publish(api.git, "v1", "main")
        publish(consumer, "v1", "release/2")
        publish(api.git, "v2", "main")
        publish(consumer, "v2", "proposed")
        heads = [api.git.head("main"), consumer.head("release/2")]
        assert heads[0] != heads[1] and consumer.head("proposed") != heads[1]

        def plan(signature):
            # Script the model at the same process boundary as the delivery tests.
            # Its first action reproduces the failure using the actual target checkouts.
            return (
                "set -eu\n"
                'test "$(git -C demo--project branch --show-current)" = main\n'
                'test "$(git -C demo--consumer branch --show-current)" = release/2\n'
                "test -s demo--project/API && test -s demo--consumer/API\n"
                "if cmp -s demo--project/API demo--consumer/API; then exit 1; fi\n"
                'title="Coordinated API mismatch"\n'
                "found=$(gh api repos/demo/project/issues --jq '[.[] | select(.title==\"Coordinated API mismatch\")] | length')\n"
                'if [ "$found" = 0 ]; then\n'
                'details=$(printf "Run cmp demo--project/API demo--consumer/API at %s and %s\\n%s" '
                '"$(git -C demo--project rev-parse HEAD)" "$(git -C demo--consumer rev-parse HEAD)" '
                + shlex.quote(signature)
                + ")\n"
                "python3 -c 'import json,sys; print(json.dumps(dict(title=sys.argv[1],body=sys.argv[2],labels=[\"build\"])))' "
                '"$title" "$details" > repair.json && gh api repos/demo/project/issues --method POST --input repair.json\n'
                'else test "$found" = 1; fi'
            )

        script.plan_command = plan
        launches = []
        monkeypatch.setattr(lab, "start", launches.append)
        sessions = []
        for _ in range(2):
            lab.t += 60
            lab.engine.tick()
            assert len(launches) == 1
            r = launches.pop()
            assert r["job"] == "check" and not r["card"] and r["config"]["assignment"] == "plan"
            sessions.append(r["session"])
            runtime.supervise(lab.store, r["id"], apps=apps, prepare=checkout)
            assert lab.engine.collect(r["request"])
            with lab.store.transaction(read=True) as tx:
                result = tx.run(r["id"])
                assert result["result"] == "ready", (
                    logs.transcript(lab.store, result),
                    script.results,
                    api.unexpected,
                )
            records = [i for i in api.forge.issues.values() if i["title"] == "Coordinated API mismatch"]
            assert len(records) == 1 and all(sha in records[0]["body"] for sha in heads)
            assert records[0]["user"]["login"] == "architect[bot]"
            assert "cmp demo--project/API demo--consumer/API" in records[0]["body"]
            workspace.clean(lab.store)
            assert not (lab.store.root / "work" / "jobs" / r["id"]).exists()
        assert sessions[0] != sessions[1]
        assert [method for method, path, _ in api.requests if path.endswith("/issues")] == [
            "GET",
            "POST",
            "GET",
        ]
        assert [api.git.head("main"), consumer.head("release/2")] == heads
        assert not api.unexpected


def test_manager_lists_only_open_labeled_issues_across_pages(tmp_path):
    label = "Needs review & docs/CLI"
    lab = Lab(
        tmp_path / "store", label=label, schedules={"intake": dict(agent="GitHubManager", cron="* * * * *")}
    )
    lab.t = 60
    lab.engine.tick()
    run = lab.active("GitHubManager")
    repo = "demo/project"
    with (
        local_github(tmp_path) as api,
        github.cli_environment({repo: "fixture-manager"}, run["config"]["identity"]) as access,
    ):
        local_login(access[0], api.host)
        # The default issue lacks this project's label. The first matching result is a PR.
        api.forge.open(ISSUE + "0", label=label)
        api.forge.issues[ISSUE + "0"]["pull_request"] = {"html_url": PR}
        urls = [ISSUE + str(i) for i in range(1, 101)]
        for url in urls:
            api.forge.open(url, label=label)
        commands = github.manager_commands(*access)
        prompt = prompts.staff(run, github_commands=commands)
        assert '"resources":[' in prompt and '"type":"github_repository"' in prompt
        suffix = next(line for line in prompt.splitlines() if line.startswith("api --paginate"))
        command = commands[repo].replace("github.com", api.host) + " " + suffix
        result = subprocess.run(
            ["sh", "-c", command],
            cwd=tmp_path,
            env={**api.env, "HOME": str(tmp_path), "PATH": os.environ["PATH"]},
            text=True,
            capture_output=True,
            timeout=10,
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.splitlines() == urls
        assert api.requests == [("GET", "/api/v3/repos/demo/project/issues", "manager[bot]")] * 2


def test_real_git_merge_executes_checks_without_app_login(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo")
    policy = {
        "checks": [
            command(
                "assert P('feature.txt').exists() and P('base.txt').exists(); "
                "assert 'GH_CONFIG_DIR' not in os.environ and not P('.git').exists()"
            )
        ]
    }
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo, policy=policy)
    result, detail = run()
    assert result["result"] == "ready", detail
    assert lab.forge.writes == [REPO] and repo.landed(repo.head)
    assert lab.board()[card]["phase"] == "verify" and lab.forge.issue(ISSUE)["state"] == "open"
    assert lab.tool("close", card=card) == card
    assert lab.service.read("merge.queues", {})["queues"][0]["recent"][0]["details"]["commit"] == repo.tip()


def test_regenerate_only_declared_files_and_publish_exact_two_parent_commit(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo", conflict="output.txt")
    policy = {
        "generators": {"build": GENERATOR},
        "checks": [command("assert P('output.txt').read_text()=='base\\nfeature\\n'")],
    }
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo, policy=policy)
    result, detail = run()
    assert result["result"] == "ready", detail
    assert not lab.forge.writes and repo.tip() != repo.base
    assert repo.git("-C", "origin.git", "show", "main:output.txt") == "base\nfeature"
    assert repo.git("-C", "origin.git", "rev-parse", "main^1") == repo.base
    assert repo.git("-C", "origin.git", "rev-parse", "main^2") == repo.head
    assert repo.git("-C", "origin.git", "rev-parse", "feature") == repo.head
    assert result["metrics"]["landings"][0]["generators"] == ["build"]
    assert lab.tool("close", card=card)


def test_generator_can_refresh_a_declared_tree_without_staging_build_debris(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo", conflict="output.txt")
    (repo.home / "src/generated").mkdir()
    repo.base = repo.commit(
        {
            ".gitattributes": "output.txt linguist-generated galere-generator=build\n"
            "generated/** linguist-generated galere-generator=build",
            "generated/old.kt": "obsolete",
        }
    )
    repo.git("-C", "src", "push", repo.url, "main")
    generator = command(
        "P('output.txt').write_text('rebuilt'); P('generated/old.kt').unlink(); "
        "P('generated/new.kt').write_text('new binding'); P('build.log').write_text('temporary')"
    )
    policy = {"generators": {"build": generator}}
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo, policy=policy)
    result, detail = run()
    assert result["result"] == "ready", detail
    files = repo.git("-C", "origin.git", "ls-tree", "-r", "--name-only", "main").splitlines()
    assert "generated/new.kt" in files
    assert "build.log" not in files and "generated/old.kt" not in files
    assert lab.tool("close", card=card)


@pytest.mark.parametrize(
    "case", ["source", "attributes-in-pr", "check", "missing", "mutate", "protected", "noop", "symlink"]
)
def test_failed_integration_does_not_publish(tmp_path, monkeypatch, case):
    repo = Repo(
        tmp_path / "repo",
        conflict="src.txt" if case in {"source", "attributes-in-pr"} else "output.txt",
        attributes=case != "attributes-in-pr",
    )
    policy = {
        "generators": {"build": GENERATOR},
        "checks": [command("assert False")] if case == "check" else [],
    }
    if case == "missing":
        policy = {}
    if case == "mutate":
        policy["generators"] = {
            "build": command("P('src.txt').write_text('oops'); P('output.txt').write_text('ok')")
        }
    if case == "symlink":
        policy["generators"] = {"build": command("P('output.txt').symlink_to('src.txt')")}
    if case == "noop":
        policy["generators"] = {"build": command("pass")}
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo, policy=policy)
    lab.forge.protected = case == "protected"
    result, detail = run()
    row = lab.board()[card]
    assert repo.tip() == repo.base and not lab.forge.writes
    if case in {"missing", "protected"}:
        assert row["phase"] == "blocked" and row["acceptance"], detail
    else:
        assert row["node"] == "develop" and not row["acceptance"], detail
        assert repo.head in row["reason"] and repo.base in row["reason"]
        if case in {"source", "attributes-in-pr"}:
            assert "src.txt" in row["reason"]
        lab.engine.dispatch()
        assert row["reason"] in lab.active("Developer")["context"]["reason"]
        prompt = lab.trace[-1]["prompt"]
        assert (
            repo.head in prompt and repo.base in prompt and "Reproduce against the destination" not in prompt
        )
        if case == "check":
            assert "AssertionError" in prompt and '"exit_code":1' in prompt


@pytest.mark.parametrize("recorded", [True, False])
def test_technician_escalates_missing_generator_and_repair_unblocks_approved_head(
    tmp_path, monkeypatch, recorded
):
    repo = Repo(tmp_path / "origin", conflict="output.txt")
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo)
    tech = profile(lab, "Technician")
    service = profile(lab, "RepairService")
    approved = lab.board()[card]["acceptance"]
    stopped, log = run()
    assert stopped["result"] == "blocked" and stopped["metrics"]["missing_generators"] == ["build"], log
    assert repo.tip() == repo.base
    if not recorded:
        # A diagnostic alone can alert the Technician, never authorize a retry.
        with lab.store.transaction() as tx:
            tx.execute(
                "UPDATE runs SET metrics=json_remove(metrics,'$.missing_generators') WHERE id=?",
                stopped["id"],
            )

    # No scheduled Technician pass, intake, or operator action is necessary.
    lab.boot()
    lab.engine.health()
    lab.engine.health()
    lab.engine.deliver_forum()
    key = lab.active("Technician")["context"]["forum"]["topic"]
    topic = lab.service.staff(tech, "forum.read", dict(topic=key))
    assert topic["card"] == card and topic["run"] == stopped["id"]
    assert "No configured generator for build" in topic["posts"][0]["body"]
    lab.service.staff(tech, "forum.reply", dict(topic=key, body="@RepairService fix the generator."))
    lab.act("Technician")
    lab.engine.deliver_forum()
    assert lab.active("RepairService")["context"]["forum"]["topic"] == key
    lab.service.staff(service, "forum.read", dict(topic=key))

    current = lab.service.staff(service, "configuration", dict(project=lab.project))
    resources = current["config"]["resources"]
    resources[0]["merge"] = dict(
        generators={"build": GENERATOR},
        checks=[command("assert P('output.txt').read_text()=='base\\nfeature\\n'")],
    )
    revision = lab.service.staff(
        service,
        "configure",
        dict(project=lab.project, revision=current["revision"], changes={"resources": resources}),
    )
    lab.service.staff(
        service, "forum.reply", dict(topic=key, body=f"Saved the tested command in {revision}.")
    )
    lab.act("RepairService")
    assert repo.tip() == repo.base and not lab.forge.writes
    assert History(lab.store, lab.project).revision() == revision
    lab.boot()
    lab.engine.health()
    lab.engine.health()
    if not recorded:
        assert lab.board()[card]["phase"] == "blocked"
        lab.service.staff(tech, "retry", dict(project=lab.project, card=card))
    row = lab.board()[card]
    assert row["phase"] == "delivery" and row["acceptance"] == approved
    with lab.store.transaction(read=True) as tx:
        assert len(tx.all("SELECT 1 FROM forum_topics WHERE card=?", card)) == 1
        assert len(tx.all("SELECT 1 FROM events WHERE kind='card.retry' AND card=?", card)) == 1
    result, log = run()
    assert result["result"] == "ready" and result["config"]["version"] == revision, log
    assert repo.git("-C", "origin.git", "rev-parse", "main^2") == repo.head
    assert lab.tool("close", card=card) == card


def test_all_missing_generators_must_be_available_before_retry(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo", conflict="output.txt")
    repo.git("-C", "src", "switch", "feature")
    repo.head = repo.commit({"src.txt": "right"})
    repo.git("-C", "src", "switch", "main")
    repo.base = repo.commit(
        {
            "src.txt": "left",
            ".gitattributes": "output.txt linguist-generated galere-generator=build\n"
            "src.txt linguist-generated galere-generator=bindings",
        }
    )
    repo.git("-C", "src", "push", repo.url, "main", "feature")
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo)
    result, log = run()
    assert result["metrics"]["missing_generators"] == ["bindings", "build"], log
    edit = lab.tool("configuration")
    edit["config"]["resources"][0]["merge"] = {"generators": {"build": GENERATOR}}
    edit["revision"] = lab.operator("configure", **edit)
    lab.engine.health()
    assert lab.board()[card]["phase"] == "blocked"
    edit["config"]["resources"][0]["merge"]["generators"]["bindings"] = command(
        "P('src.txt').write_text('built')"
    )
    lab.operator("configure", **edit)
    lab.engine.health()
    result, log = run()
    assert result["result"] == "ready", log
    assert result["metrics"]["landings"][0]["generators"] == ["bindings", "build"]


def test_retry_requires_the_right_destination_and_respects_approval_and_pauses(tmp_path, monkeypatch):
    first = Repo(tmp_path / "main", conflict="output.txt")
    second = Repo(tmp_path / "other")
    lab, card, run = integration_lab(tmp_path, monkeypatch, first, second=second)
    repair = profile(lab, "RepairService")
    result, log = run()
    assert result["result"] == "blocked", log
    resources = lab.tool("configuration")["config"]["resources"]

    def save():
        revision = lab.tool("configuration")["revision"]
        lab.service.staff(
            repair,
            "configure",
            dict(project=lab.project, revision=revision, changes={"resources": resources}),
        )

    def waiting():
        lab.engine.health()
        assert lab.board()[card]["phase"] == "blocked"
        assert not lab.forge.writes

    resources[1]["merge"] = {"generators": {"build": GENERATOR}}
    save()
    waiting()
    resources[0]["merge"] = {"generators": {"different": GENERATOR}}
    save()
    waiting()
    lab.operator("card.take", card=card)
    resources[0]["merge"]["generators"]["build"] = GENERATOR
    save()
    waiting()
    lab.operator("card.release", card=card)
    lab.operator("merge.pause", destination=TARGET, paused=True)
    waiting()
    lab.operator("merge.pause", destination=TARGET, paused=False)
    lab.service.projects.pause(lab.project, True)
    waiting()
    lab.service.projects.pause(lab.project, False)
    first_pr = next(iter(lab.forge.pulls.values()))
    first_pr["reviews"][0]["state"] = "DISMISSED"
    lab.engine.health()
    result, log = run()
    assert result["result"] == "stale", log
    assert lab.board()[card]["phase"] == "approval" and not lab.board()[card]["acceptance"]
    assert not lab.forge.writes and first.tip() == first.base and second.tip() == second.base


def test_protected_destination_does_not_keep_retrying_or_reopen_closed_topics(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo", conflict="output.txt")
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo, policy={"generators": {"build": GENERATOR}})
    lab.forge.protected = True
    tech = profile(lab, "Technician")
    result, log = run()
    assert result["result"] == "blocked" and "missing_generators" not in result["metrics"], log
    lab.engine.health()
    (topic,) = lab.service.staff(tech, "forum.list", {"card": card})["rows"]
    lab.service.staff(tech, "forum.close", {"topic": topic["id"]})
    lab.engine.health()
    lab.engine.health()
    assert lab.board()[card]["phase"] == "blocked" and repo.tip() == repo.base
    with lab.store.transaction(read=True) as tx:
        assert len(tx.all("SELECT id FROM forum_topics WHERE card=?", card)) == 1
        assert not tx.one("SELECT 1 FROM events WHERE kind='card.retry' AND card=?", card)


def test_validate_all_destinations_before_first_remote_write(tmp_path, monkeypatch):
    first = Repo(tmp_path / "first")
    second = Repo(tmp_path / "second", conflict="src.txt")
    lab, card, run = integration_lab(tmp_path, monkeypatch, first, second=second)
    result, detail = run()
    assert result["result"] == "decline", detail
    assert first.tip() == first.base and second.tip() == second.base
    assert not lab.forge.writes and OTHER in lab.board()[card]["reason"]


@pytest.mark.parametrize("case", ["resume", "conflict", "landed-permission-gap"])
def test_crash_between_two_writes_reconciles_exactly_once(tmp_path, monkeypatch, case):
    first, second = Repo(tmp_path / "first"), Repo(tmp_path / "second")
    lab, card, run = integration_lab(tmp_path, monkeypatch, first, second=second)
    original = lab.forge.api

    def interrupted(*args):
        original(*args)
        raise Unavailable("Lost acknowledgement")

    lab.forge.api = interrupted
    result, detail = run()
    assert result["result"] == "retry" and lab.forge.writes == [REPO], detail
    assert not lab.engine.reserve_next(lab.project)
    lab.boot()
    lab.t += 31
    lab.forge.api = original
    if case == "conflict":
        second.commit({"feature.txt": "competing update after the partial delivery"})
        second.git("-C", "src", "push", second.url, "main")
    elif case == "landed-permission-gap":

        def permissions(app, name, *, deadline):
            grant = dict(contents="write", issues="write", pull_requests="write")
            if name == SECOND:
                grant.update(checks="read", statuses="read")
            return grant

        def outstanding_ci(name, path, *, key):
            assert name == SECOND and second.head in path
            return [{"context": "Build", "state": "success"}] if key == "statuses" else []

        permission_notices.check(
            lab.store, SimpleNamespace(repository_permissions=permissions), runtime.activation.LOADED_BUILD
        )
        lab.forge.pages = outstanding_ci
    result, detail = run()
    if case == "conflict":
        assert result["result"] == "decline" and lab.forge.writes == [REPO], detail
        lab.engine.dispatch()
        reason = lab.active("Developer")["context"]["reason"]
        assert "Already merged " + PR in reason and OTHER in reason and "feature.txt" in reason
        return
    assert result["result"] == "ready" and lab.forge.writes == [REPO, SECOND], detail
    if case == "landed-permission-gap":
        assert [(ci["url"], ci["state"]) for ci in result["metrics"]["ci"]] == [(OTHER, "Passed")]
        assert [(landing["url"], landing["commit"]) for landing in result["metrics"]["landings"]] == [
            (PR, first.tip()),
            (OTHER, second.tip()),
        ]
    assert lab.tool("close", card=card)


@pytest.mark.parametrize("case", ["head", "withdrawn", "pause", "target"])
def test_change_after_checks_stops_publication(tmp_path, monkeypatch, case):
    repo = Repo(tmp_path / "repo")
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo)
    original = Candidate.prepare

    def change(*args):
        result = original(*args)
        if case == "head":
            lab.forge.pulls[PR]["head"]["sha"] = "a" * 40
        elif case == "withdrawn":
            lab.forge.pulls[PR]["reviews"][0]["state"] = "DISMISSED"
        elif case == "pause":
            lab.operator("merge.pause", destination=TARGET, paused=True)
        else:
            repo.commit({"unrelated": "new"})
            repo.git("-C", "src", "push", repo.url, "main")
        return result

    monkeypatch.setattr(Candidate, "prepare", change)
    result, detail = run()
    assert not lab.forge.writes and not repo.landed(repo.head)
    assert result["result"] == {"target": "retry", "pause": "paused"}.get(case, "stale"), detail
    assert lab.board()[card]["phase"] == ("delivery" if case in {"target", "pause"} else "approval")


def test_validate_protection_on_all_destinations_before_first_remote_write(tmp_path, monkeypatch):
    first = Repo(tmp_path / "first")
    second = Repo(tmp_path / "second", conflict="output.txt")
    lab, card, run = integration_lab(
        tmp_path, monkeypatch, first, second=second, policy={"generators": {"build": GENERATOR}}
    )
    lab.forge.protected = True
    revision = lab.service.read("detail", dict(card=card))["decision_revision"]
    lab.operator("card.ci", card=card, generation=1, decision_revision=revision, ignore_failed_ci=True)
    result, detail = run()
    assert result["result"] == "blocked" and lab.board()[card]["acceptance"], detail
    assert first.tip() == first.base and second.tip() == second.base
    assert not lab.forge.writes


def test_reconcile_requires_the_checked_tree_after_a_concurrent_merge(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo")
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo)
    original = lab.forge.api

    def advance_before_put(name, path, method="GET", body=None):
        if method == "PUT":
            repo.commit({"unrelated.txt": "other publish"})
        return original(name, path, method, body)

    lab.forge.api = advance_before_put
    result, detail = run()
    assert result["result"] == "blocked" and repo.landed(repo.head), detail
    lab.boot()
    lab.operator("card.retry", card=card)
    result, detail = run()
    assert result["result"] == "blocked" and "landed tree" in lab.board()[card]["reason"], detail
    assert lab.forge.writes == [REPO] and lab.forge.issues[ISSUE]["state"] == "open"


def test_generated_publication_cannot_overwrite_a_concurrent_push(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo", conflict="output.txt")
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo, policy={"generators": {"build": GENERATOR}})
    original = Candidate.git

    def race(candidate, *args, **kwargs):
        if args[0] == "push":
            repo.commit({"unrelated.txt": "other publish"})
            repo.git("-C", "src", "push", repo.url, "main")
        return original(candidate, *args, **kwargs)

    monkeypatch.setattr(Candidate, "git", race)
    result, detail = run()
    assert result["result"] == "retry" and lab.board()[card]["acceptance"], detail
    assert repo.tip() != repo.base and not repo.landed(repo.head)
    assert repo.git("-C", "origin.git", "show", "main:unrelated.txt") == "other publish"
    monkeypatch.setattr(Candidate, "git", original)
    lab.t += 31
    result, detail = run()
    assert result["result"] == "ready" and repo.landed(repo.head), detail
    assert repo.git("-C", "origin.git", "show", "main:unrelated.txt") == "other publish"


@pytest.mark.parametrize("landed", [True, False])
def test_stacked_delivery_requires_the_parent_on_the_destination(tmp_path, monkeypatch, landed):
    repo = Repo(tmp_path / "repo")
    parent = repo.base if landed else repo.head
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo, parent=parent)
    result, detail = run()
    if landed:
        assert result["result"] == "ready" and repo.landed(repo.head), detail
        assert lab.forge.pulls[PR]["base"]["ref"] == "main"
    else:
        assert result["result"] == "blocked" and lab.board()[card]["acceptance"], detail
        assert repo.tip() == repo.base and not lab.forge.writes


def test_one_card_can_land_a_stack_and_regenerate_the_child_on_the_published_parent(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo")
    repo.base = repo.commit({"output.txt": "target"})
    repo.git("-C", "src", "switch", "-c", "child", "feature")
    child = repo.commit({"output.txt": "child", "child.txt": "from child"})
    repo.git("-C", "src", "push", repo.url, "main", "child")
    repo.git("-C", "src", "switch", "main")
    generator = command("P('output.txt').write_text(P('child.txt').read_text()+P('feature.txt').read_text())")
    policy = {"generators": {"build": generator}}
    lab, card, run = integration_lab(tmp_path, monkeypatch, repo, child=child, policy=policy)
    result, detail = run()
    assert result["result"] == "ready", detail
    first, second = result["metrics"]["landings"]
    assert first["head"] == repo.head and first["base"] == repo.base
    assert second["head"] == child and second["base"] == first["commit"]
    assert second["generators"] == ["build"] and second["commit"] == repo.tip()
    assert repo.git("-C", "origin.git", "rev-parse", "main^1") == first["commit"]
    assert repo.git("-C", "origin.git", "show", "main:output.txt") == "from child\nfeature"
    assert lab.tool("close", card=card)


def test_retry_stalled_return_preserves_delivery(tmp_path, monkeypatch):
    repo = Repo(tmp_path / "repo", conflict="src.txt")
    lab, card, integrate = integration_lab(tmp_path, monkeypatch, repo)
    integrate()
    attempts = []

    def fail(run):
        attempts.append(run)
        raise OSError("private launch diagnostic")

    with monkeypatch.context() as broken:
        broken.setattr(lab, "start", fail)
        lab.engine.dispatch()
        lab.engine.dispatch()
    assert [r["config"]["attempt"] for r in attempts] == [1, 2, 3]
    assert lab.board()[card]["phase"] == "stalled"
    lab.operator("card.retry", card=card)
    lab.boot()
    lab.engine.dispatch()
    retry = lab.active("Developer")
    assert retry["session"] == attempts[0]["session"] and retry["config"]["attempt"] == 1
    assert len({r["request"] for r in [*attempts, retry]}) == 4
    prompt = lab.trace[-1]["prompt"]
    assert all(value in prompt for value in (repo.head, repo.base, "src.txt", "Reproduce the problem"))
    assert "The previous turn did not produce a verified reply" in prompt
    assert "private launch diagnostic" not in prompt and not lab.forge.writes
