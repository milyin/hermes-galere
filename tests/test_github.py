import base64
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from galere.config import Project
from galere.github import Apps, GitHub, Unavailable, cli_environment, jwt, request
from galere.store import Error

from .fake import ISSUE, PR, project


def key():
    value = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    raw = value.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    return value, base64.b64encode(raw).decode()


def unpack(assertion):
    return [base64.urlsafe_b64decode(i + "=" * (-len(i) % 4)) for i in assertion.split(".")]


def test_app_exchange_repository_scope_and_short_lived_grants():
    first, second = key(), key()
    keys = {1: first, 2: second}
    now = [1767571200]

    def secret():
        return json.dumps({i: k[1] for i, k in keys.items()})

    cfg = Project.parse(
        project(
            resources=[
                dict(type="github_repository", name="demo/project"),
                dict(type="github_repository", name="demo/wiki"),
                dict(type="github_repository", name="demo/red", identities={"Reviewer": "review"}),
            ],
            apps=dict(
                default=dict(id=1, installation=10, slug="demoapp"),
                review=dict(id=2, installation=20, slug="demo2"),
            ),
        )
    )
    grants = {}
    calls = []

    def github(req):
        calls.append(req.url.path)
        assert req.url.host == "api.github.com"
        auth = req.headers["authorization"].removeprefix("Bearer ")
        if req.url.path.startswith("/app"):
            header, claims, signature = unpack(auth)
            c = json.loads(claims)
            appid = int(c["iss"])
            assert c["iat"] == now[0] - 60 and c["exp"] == now[0] + 540
            assert json.loads(header)["alg"] == "RS256"
            keys[appid][0].public_key().verify(
                signature, auth.rsplit(".", 1)[0].encode(), padding.PKCS1v15(), hashes.SHA256()
            )
            if req.url.path == "/app":
                assert req.method == "GET"
                return httpx.Response(200, json=dict(id=appid, slug="demoapp" if appid == 1 else "demo2"))
            assert req.url.path == f"/app/installations/{appid * 10}/access_tokens" and req.method == "POST"
            assert set(json.loads(req.content)) == {"repositories"}
            repos = ["demo/" + r for r in json.loads(req.content)["repositories"]]
            token = "fixture" + str(len(grants))
            grants[token] = repos
            return httpx.Response(
                201, json=dict(token=token, repositories=[dict(full_name=r) for r in repos])
            )
        assert req.method == "GET" and auth in grants
        if req.url.path == "/users/operator":
            return httpx.Response(200, json=dict(type="User", login="Operator"))
        if req.url.path == "/repos/" + grants[auth][0] + "/labels/build":
            return httpx.Response(200, json={"name": "build"})
        if req.url.path == "/repos/" + grants[auth][0] + "/labels/umbrella":
            return httpx.Response(200, json={"name": "umbrella"})
        assert req.url.path == "/repos/" + grants[auth][0] + "/branches/main"
        return httpx.Response(200, json={"name": "main"})

    apps = Apps(secret, httpx.Client(transport=httpx.MockTransport(github)), clock=lambda: now[0])
    manager = apps.grants(cfg, "GitHubManager")
    assert len(set(manager.values())) == 1
    assert apps.grants(cfg, "Developer") == manager and len(calls) == 2
    review = apps.grants(cfg, "Reviewer")
    assert review["demo/project"] == review["demo/wiki"] != review["demo/red"]
    assert grants[review["demo/project"]] == ["demo/project", "demo/wiki"]
    assert grants[review["demo/red"]] == ["demo/red"]
    with cli_environment(review, dict.fromkeys(review, "test[bot]")) as (env, mapping):
        assert mapping["demo/project"] == mapping["demo/wiki"] == "GH_CONFIG_DIR"
        assert mapping["demo/red"] == "GH_CONFIG_DIR_2"
        assert not any(token in json.dumps(env) for token in review.values())
        assert first[1] not in json.dumps(env) and second[1] not in json.dumps(env)
    now[0] += 3301
    assert apps.grants(cfg, "GitHubManager") != manager
    report = apps.verify(cfg)
    assert len(report) == 4
    assert [r["repository"] for r in report if "label_status" in r] == [
        "demo/project",
        "demo/wiki",
        "demo/red",
    ]
    assert report[-1]["identity"] == "demo2[bot]" and "label" not in report[-1]["checks"]
    with pytest.raises(Error, match="one repository owner"):
        apps.token(cfg["apps"]["default"], ["demo/project", "other/red"])


def test_installation_can_cover_a_repository_outside_the_project():
    private = json.dumps({1: key()[1]})
    calls = []

    def github(req):
        calls.append(req.url.path)
        if req.url.path == "/app":
            return httpx.Response(200, json=dict(id=1, slug="example"))
        if req.url.path == "/repos/demo/workspace/installation":
            return httpx.Response(200, json=dict(app_id=1, id=1))
        assert req.url.path == "/app/installations/1/access_tokens"
        assert json.loads(req.content) == {"repositories": ["project"]}
        return httpx.Response(201, json=dict(token="fixture", repositories=[dict(full_name="demo/project")]))

    cfg = Project.parse(project())
    with httpx.Client(transport=httpx.MockTransport(github)) as client:
        apps = Apps(lambda: private, client)
        for role in ("Architect", "GitHubManager"):
            grants = apps.grants(cfg, role)
            assert list(grants) == ["demo/project"]
            with pytest.raises(Error, match="demo/workspace.*Project resources") as exc:
                GitHub(cfg, grants, client).issue("https://github.com/demo/workspace/issues/1")
            assert "unverified" in str(exc.value) and "Find installation" in str(exc.value)
        assert calls == ["/app", "/app/installations/1/access_tokens"]
        # Only the operator's separate lookup checks the workspace.
        assert apps.discover(1, "demo/workspace") == cfg["apps"]["default"]
        assert list(apps.grants(cfg, "Architect")) == ["demo/project"]
        assert calls[2:] == ["/app", "/repos/demo/workspace/installation"]


@pytest.mark.parametrize("status", ["ahead", "behind", "diverged", "missing", "pending"])
def test_reviewed_commit_must_remain_in_target_history(status):
    base, head = "1" * 40, "2" * 40

    def compare(req):
        assert req.method == "GET"
        assert req.url.path == f"/repos/demo/project/compare/{base}...{head}"
        if status == "missing":
            return httpx.Response(404)
        if status == "pending":
            return httpx.Response(202)
        return httpx.Response(200, json={"status": status})

    with httpx.Client(transport=httpx.MockTransport(compare)) as client:
        gh = GitHub(project(), {"demo/project": "fixture"}, client)
        if status == "pending":
            with pytest.raises(Unavailable):
                gh.advanced("demo/project", base, head)
        else:
            assert gh.advanced("demo/project", base, head) == (status == "ahead")


def test_wrong_git_app_rejected_before_use():
    _, private = key()
    private = json.dumps({1: private})
    assert unpack(jwt(1, private, 1234567))[1]
    for secret in ("", '{"3":true}', "bad-key", "not-base-64", '{"1":null}'):
        with pytest.raises(Error, match=r"Import a \.pem for GitHub App 1"):
            jwt(1, secret, 1234567)

    def github(req):
        if req.url.path == "/app":
            return httpx.Response(200, json=dict(id=1, slug="demo"))
        return httpx.Response(201, json=dict(token="test", repositories=[dict(full_name="wrong/repo")]))

    apps = Apps(lambda: private, httpx.Client(transport=httpx.MockTransport(github)))
    with pytest.raises(Error, match="slug"):
        apps.token(dict(id=1, installation=7, slug="bad"), ["demo/project"])
    with pytest.raises(Error, match="scope"):
        apps.token(dict(id=1, installation=7, slug="demo"), ["demo/project"])


def test_head_push_time_requires_latest_activity_on_exact_branch_and_commit():
    head = dict(repo={"full_name": "Demo/Project"}, ref="dev/topic&other", sha="f" * 40)
    event = dict(ref="refs/heads/dev/topic&other", after=head["sha"], timestamp="2026-03-01T10:00:00Z")
    events = [event]

    def api(req):
        assert req.url.path == "/repos/demo/project/activity"
        assert dict(req.url.params) == dict(ref="refs/heads/dev/topic&other", direction="desc", per_page="1")
        return httpx.Response(200, json=events)

    client = httpx.Client(transport=httpx.MockTransport(api))
    gh = GitHub(Project.parse(project()), {"demo/project": "fixture"}, client)
    assert gh.head_pushed_at(dict(head=head)) == event["timestamp"]
    event["after"] = "b" * 40
    assert gh.head_pushed_at(dict(head=head)) is None
    event.update(after=head["sha"], ref="refs/heads/another")
    assert gh.head_pushed_at(dict(head=head)) is None
    events.clear()
    assert gh.head_pushed_at(dict(head=head)) is None
    head["repo"] = {"full_name": "elsewhere/fork"}
    assert gh.head_pushed_at(dict(head=head)) is None


def test_manager_rest_paging_review_threads_and_lost_write():
    writes = []
    issue = dict(state="open")
    seen = []

    def api(req):
        assert req.headers["authorization"] == "Bearer fixture" and req.url.host == "api.github.com"
        path = req.url.path.removeprefix("/repos/demo/project/")
        seen.append(path)
        if path == "issues/1" and req.method == "PATCH":
            assert json.loads(req.content) == {"state": "closed"}
            issue.update(state="closed")
            writes.append(path)
            raise httpx.ReadTimeout("Lost response with sensitive details")
        assert req.method == "GET"
        if path == "issues/1":
            return httpx.Response(200, json=issue)
        if path == "pulls/2":
            return httpx.Response(200, json={"number": 2})
        if path in ("issues/1/comments", "pulls/2/reviews", "issues/2/comments", "pulls/2/comments"):
            return httpx.Response(200, json=[dict(body=path)])
        raise AssertionError(path)

    config = Project.parse(project(label="Needs work"))
    client = httpx.Client(transport=httpx.MockTransport(api))
    gh = GitHub(config, {"demo/project": "fixture"}, client)
    assert not seen
    assert len(gh.pull(PR)["comments_log"]) == 2
    assert "issues/1/timeline" not in seen
    assert gh.issue(ISSUE)["state"] == "open"
    gh.close(ISSUE)
    gh.close(ISSUE)
    assert writes == ["issues/1"] and issue["state"] == "closed"


@pytest.mark.parametrize("status", [301, 401, 403, 404, 429, 500])
def test_github_errors_and_redirects_do_not_leak_secrets(status):
    def api(req):
        assert req.url.host == "api.github.com"
        return httpx.Response(
            status, headers={"Location": "https://external.invalid"}, json={"message": "sensitive details"}
        )

    with pytest.raises(Error) as exc:
        request(httpx.Client(transport=httpx.MockTransport(api)), "GET", "/test?value=hidden", "private")
    assert str(status) in str(exc.value)
    for secret in ("sensitive", "hidden", "private"):
        assert secret not in str(exc.value)


def test_scoped_app_on_local_https_origin(tmp_path, monkeypatch):
    import ssl

    from galere import github

    from .local_github import local_github

    with local_github(tmp_path) as api:
        monkeypatch.setattr(github, "API", api.base)
        ctx = ssl.create_default_context(cafile=api.env["SSL_CERT_FILE"])
        with httpx.Client(verify=ctx, trust_env=False) as http:
            apps = Apps(lambda: json.dumps({1: api.app_secret()}), http)
            cfg = Project.parse(project())
            (group,) = apps.verify(cfg)
            assert (
                group["ready"] and group["identity"] == "example[bot]" and group["label_status"] == "present"
            )
            assert apps.grants(cfg, "GitHubManager") == {"demo/project": "fixture-grant"}
            assert api.issued == 1 and not api.unexpected
            api.permissions = dict(contents="read", issues="write", pull_requests="read")
            check = Apps(lambda: json.dumps({1: api.app_secret()}), http).verify(cfg)
            assert check[0]["checks"]["permissions"]["status"] == "missing"
            assert (
                check[0]["warning"]
                == "Check permissions for contents (write), pull requests (write), checks (read), commit statuses (read)"
            )
            assert "fixture-grant" not in json.dumps(check)


def test_dedicated_app_check_uses_assigned_roles():
    from galere.github import permission_gaps

    read = dict(contents="read", issues="write", pull_requests="read")
    ci = ["checks (read)", "commit statuses (read)"]
    assert permission_gaps({"GitHubManager"}, read) == ["pull requests (write)", *ci]
    manager = dict(read, pull_requests="write", checks="read", statuses="read")
    assert not permission_gaps({"GitHubManager", "Reviewer"}, manager)
    assert not permission_gaps({"Architect", "Reviewer", "ProjectManager"}, read)
    assert permission_gaps({"Developer"}, read) == ["contents (write)", "pull requests (write)"]
    assert permission_gaps({"Reviewer"}, dict(read, issues="read")) == ["issues (write)"]
    publisher = dict(contents="write", pull_requests="write")
    assert permission_gaps({"MergeQueue"}, publisher) == ["issues (read)", *ci]
    assert permission_gaps({"MergeQueue"}, dict(publisher, issues="read")) == ci
    assert not permission_gaps({"MergeQueue"}, dict(publisher, issues="read", checks="read", statuses="read"))
    assert not permission_gaps({"Custom"}, {})


@pytest.mark.skipif(not shutil.which("gh"), reason="requires gh")
def test_cli_app_selection_across_manager_and_worker_shells(tmp_path, monkeypatch):
    from galere.github import manager_commands

    # A multiplexed terminal can have a different environment from its launcher.
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "with spaces"))
    Path(tempfile.tempdir).mkdir()
    grants = {"demo/repo": "first-fixture", "demo/other": "second-fixture"}
    actors = {"demo/repo": "first[bot]", "demo/other": "second[bot]"}
    base = dict(HOME=str(tmp_path), PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1")
    with pytest.raises(RuntimeError, match="interrupt"):
        with cli_environment(grants, actors) as (env, names):
            commands = manager_commands(env, names)
            assert not any(token in str((commands, env)) for token in grants.values())
            folders = [Path(env[name]) for name in names.values()]
            for repo, expected in grants.items():
                folder = Path(env[names[repo]])
                assert folder.stat().st_mode & 0o777 == 0o700
                assert (folder / "hosts.yml").stat().st_mode & 0o777 == 0o600
                assert f"GH_REPO={repo}" in commands[repo]
                manager = {**base, "GH_TOKEN": "unrelated", "GITHUB_TOKEN": "unrelated"}
                worker = {**base, **env, "GH_CONFIG_DIR": str(folder)}
                for args, session in (
                    (["sh", "-c", commands[repo] + " auth git-credential get"], manager),
                    (["git", "credential", "fill"], worker),
                ):
                    output = subprocess.run(
                        args,
                        input="protocol=https\nhost=github.com\n\n",
                        capture_output=True,
                        text=True,
                        env=session,
                        check=True,
                        timeout=10,
                    ).stdout
                    assert "password=" + expected in output.splitlines()
            raise RuntimeError("interrupt")
    assert all(not folder.exists() for folder in folders)
