"""Real Git against disposable origins. No credentials, models or network services."""

import os
import subprocess
import sys

import pytest

from galere import logs, runtime, workspace

from .fake import ISSUE, PR, Lab
from .test_manager import OTHER, intake

REPO = "demo/project"
TARGET = "github.com/demo/project:main"
SECOND = "demo/consumer"


def resource(name=REPO, branch="main", **policy):
    return dict(type="github_repository", name=name, branch=branch, merge=policy or None)


class Repo:
    def __init__(self, path, *, conflict=None, attributes=True):
        self.home = path
        path.mkdir()
        self.env = dict(
            PATH=os.environ["PATH"],
            HOME=str(path),
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_TERMINAL_PROMPT="0",
        )
        self.git("init", "-b", "main", "src")
        self.git("-C", "src", "config", "user.name", "Test")
        self.git("-C", "src", "config", "user.email", "test@example.org")
        self.commit(
            {
                "src.txt": "original",
                "output.txt": "original",
                **(
                    {".gitattributes": "output.txt linguist-generated galere-generator=build"}
                    if attributes
                    else {}
                ),
            }
        )
        self.git("-C", "src", "switch", "-c", "feature")
        updates = {"feature.txt": "feature", **({conflict: "right"} if conflict else {})}
        if not attributes:
            updates[".gitattributes"] = "src.txt linguist-generated galere-generator=build"
        self.head = self.commit(updates)
        self.git("-C", "src", "switch", "main")
        self.base = self.commit({"base.txt": "base", **({conflict: "left"} if conflict else {})})
        self.git("clone", "--bare", "src", "origin.git")
        self.url = str(path / "origin.git")

    def git(self, *args):
        return subprocess.run(
            ["git", *args],
            cwd=self.home,
            env=self.env,
            timeout=10,
            text=True,
            capture_output=True,
            check=True,
        ).stdout.strip()

    def commit(self, files):
        for name, content in files.items():
            (self.home / "src" / name).write_text(content + "\n")
        self.git("-C", "src", "add", ".")
        self.git("-C", "src", "commit", "-m", "fixture")
        return self.git("-C", "src", "rev-parse", "HEAD")

    def tip(self):
        return self.git("-C", "origin.git", "rev-parse", "main")

    def landed(self, head):
        return self.git("-C", "origin.git", "merge-base", head, "main") == head


def integration_lab(tmp_path, monkeypatch, repo, *, policy=None, second=None, parent=None, child=None):
    remotes = {REPO: repo}
    if second:
        remotes[SECOND] = second
    resources = [resource(n, **(policy or {})) for n in remotes]
    lab = Lab(tmp_path / "lab", resources=resources)
    card = intake(lab)
    dev = lab.active("Developer")
    mapping = {PR: (repo, repo.head)}
    if second:
        mapping[OTHER] = (second, second.head)
    if child:
        # Put the child first. The queue must infer dependency order from Git.
        mapping = {PR + "1": (repo, child), **mapping}
    refs = dict(task=ISSUE)
    for i, (url, (_, head)) in enumerate(mapping.items()):
        lab.forge.publish(dev, url=url, head=head)
        refs["delivery" if i == 0 else f"delivery-{i + 1}"] = url
    lab.act("Developer", links=refs)
    for url, (_, head) in mapping.items():
        lab.forge.report(lab.active("Reviewer"), url=url, head=head)
        lab.forge.approve(url=url, head=head)
    lab.act("Reviewer", "accept")
    if parent:
        lab.forge.pulls[PR]["base"].update(ref="parent", sha=parent)
    if child:
        lab.forge.pulls[PR + "1"]["base"].update(ref="feature", sha=repo.head)
    lab.tool("confirm", card=card)
    forge = lab.forge
    # This fixture only supplies queue access. The Manager reads real Git tips
    # when the test explicitly checks closure through its separate interface.
    forge.target = lambda repo: remotes[repo["name"]].tip()
    forge.advanced = lambda name, base, head, *, require_comparison=False: remotes[name].landed(base)
    forge.protected = False
    forge.writes = []
    original = forge.pull

    def pull(url, *, verify_counts=False):
        remote, head = mapping[url]
        if remote.landed(head) and not forge.pulls[url]["merged"]:
            forge.pulls[url].update(merged=True, state="closed", merge_commit_sha=remote.tip())
        return original(url, verify_counts=verify_counts)

    def api(name, path, method="GET", body=None):
        remote = remotes[name]
        if method == "PATCH":
            suffix = "1" if child else ""
            assert path == "pulls/2" + suffix and body == {"base": "main"}
            forge.pulls[PR + suffix]["base"].update(ref="main", sha=remote.tip())
            return {}
        if method == "GET" and path == "branches/main":
            return {"protected": forge.protected, "commit": {"sha": remote.tip()}}
        if method == "GET" and path == "git/commits/" + remote.tip():
            return {
                "tree": {"sha": remote.git("-C", "origin.git", "rev-parse", "main^{tree}")},
                "parents": [
                    {"sha": remote.git("-C", "origin.git", "rev-parse", "main^" + i)} for i in ("1", "2")
                ],
            }
        assert method == "PUT" and path.endswith("/merge")
        assert body == {"sha": remote.head, "merge_method": "merge"}
        assert not remote.landed(remote.head)
        forge.writes.append(name)
        remote.git("-C", "src", "merge", "--no-ff", "--no-edit", "feature")
        remote.git("-C", "src", "push", remote.url, "main")
        return {"sha": remote.tip(), "merged": True}

    forge.pull, forge.api = pull, api
    monkeypatch.setattr(runtime, "GitHub", lambda *_: forge)
    monkeypatch.setattr(runtime, "worker_turn", lambda *_: pytest.fail("No Worker or model may run"))

    class Apps:
        client = None

        @staticmethod
        def grants(cfg, name):
            assert name == "MergeQueue"
            return forge.grants

    def checkout(store, run, auth):
        return workspace.prepare(store, run, auth, remote=lambda name: remotes[name].url)

    def run(r=None):
        r = r or lab.engine.reserve_next(lab.project)
        assert r and r["kind"] == "merge" and r["session"] is None
        with monkeypatch.context() as queue:
            queue.setattr(forge, "grants", {n: "fixture-grant" for n in remotes})
            runtime.supervise(lab.store, r["id"], apps=Apps(), prepare=checkout)
        assert lab.engine.collect(r["request"])
        with lab.store.transaction(read=True) as tx:
            result = tx.run(r["id"])
        detail = logs.transcript(lab.store, result)
        assert "fixture-grant" not in str(detail)
        return result, detail

    return lab, card, run


def command(code):
    return [sys.executable, "-c", "from pathlib import Path as P; import os; " + code]


GENERATOR = command("P('output.txt').write_text(P('base.txt').read_text()+P('feature.txt').read_text())")
