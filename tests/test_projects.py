import json
import os
import subprocess

import pytest

from galere.config import Project
from galere.projects import History, Projects
from galere.store import Error
from .fake import Lab, project


def git(path,*args):
    env={"PATH":os.environ["PATH"],"HOME":str(path),"GIT_CONFIG_NOSYSTEM":"1"}
    result=subprocess.run(["git","-c","user.name=Tester","-c","user.email=test@example.org",
                           "-c","core.hooksPath=/dev/null",*args],
                          cwd=path,env=env,capture_output=True,check=True,timeout=10,text=True)
    return result.stdout.strip()


def config(l):
    with l.store.transaction(read=True) as tx:
        return tx.project(l.project)


def setup(tmp_path):
    seed=tmp_path/"upstream"
    seed.mkdir()
    git(seed,"init","-b","main")
    (seed/"README.md").write_text("Private configuration\n")
    git(seed,"add","README.md")
    git(seed,"commit","-m","Upstream defaults")
    remote=tmp_path/"origin.git"
    git(tmp_path,"clone","--bare",str(seed),str(remote))
    git(seed,"remote","add","origin",str(remote))
    l=Lab(tmp_path/"data", backup={"name":"demo/config"})
    l.service.projects.remote=lambda cfg,backup:(str(remote),{})
    return l,seed,remote


def upstream(seed, *, key="slots", value=7):
    file=seed/"project.json"
    cfg=json.loads(file.read_text())
    cfg[key]=value
    file.write_text(json.dumps(cfg,indent=2,ensure_ascii=False)+"\n")
    git(seed,"commit","-am","Upstream edit")
    git(seed,"push","origin","main")


def test_git_save_validation_concurrency_and_memory(tmp_path):
    l=Lab(tmp_path)
    row=config(l)
    local=History(l.store,l.project)
    assert row["revision"]==local.git("rev-parse","HEAD")
    assert row["config"]==local.document()
    changed={**row["config"],"instructions":"First override"}
    revision=l.operator("configure",revision=row["revision"],config=changed)
    assert revision!=row["revision"]
    with pytest.raises(Error,match="Reload"):
        l.operator("configure",revision=row["revision"],config=row["config"])
    assert local.document()==changed
    l.service.projects.remember(l.project,"Developer","Test with make.")
    l.service.projects.remember(l.project,"Developer","Test with make.")
    assert local.memory("Developer")=="Test with make.\n" and local.memory("Reviewer")==""
    assert len(local.git("log","--oneline").splitlines())==3
    assert config(l)["revision"]==revision
    other=l.service.projects.create(project(name="Another"))
    assert not History(l.store, other).memory("Developer")
    assert config(l)["config"]==local.document()
    l.operator("memory",worker="Developer",text="Edit notes.")
    assert local.memory("Developer")=="Edit notes."
    with pytest.raises(Error, match="Worker name"):
        l.operator("memory",worker="../Developer",text="x")
    with pytest.raises(Error, match="256 KB"):
        l.operator("memory",worker="Developer",text="x"*256001)


@pytest.mark.parametrize("secret",["ghs_"+"abc"*32,"-----BEGIN RSA PRIVATE KEY-----","https://user:secret@example.net"])
def test_secrets_never_committed(tmp_path,secret):
    l=Lab(tmp_path)
    row=config(l)
    with pytest.raises(Error,match="credential"):
        l.operator("configure",revision=row["revision"],config={**row["config"],"instructions":secret})
    with pytest.raises(Error,match="credential"):
        l.operator("memory",worker="Developer",text=secret)
    assert History(l.store,l.project).git("status","--short")==""


def test_remote_conflict_keeps_local_and_restores_backup(tmp_path):
    l,seed,origin=setup(tmp_path)
    history=History(l.store,l.project)
    first_main=git(origin,"rev-parse","main")
    l.operator("memory",worker="QA",text="Smoke test after deployment.")
    assert l.operator("sync")==""
    assert git(origin,"rev-parse","main")==first_main
    assert git(origin,"rev-parse","galere/active")==history.git("rev-parse","HEAD")
    # The upstream project author adopts the initial version and publishes new defaults.
    git(seed,"pull","--ff-only","origin","galere/active")
    upstream(seed)
    assert l.operator("sync")=="" and config(l)["config"]["slots"]==7
    row=config(l)
    l.operator("configure",config={**row["config"],"slots":4},revision=row["revision"])
    before=history.git("rev-parse","HEAD")
    upstream(seed,value=9)
    message=l.operator("sync")
    assert "conflict" in message and config(l)["config"]["slots"]==4
    assert history.git("status","--porcelain")=="" and history.git("rev-parse","HEAD")==before
    assert git(origin,"rev-parse","galere/active")==before
    assert l.service.read("overview",{})["notices"][0]["kind"]=="configuration"
    l.create()
    l.engine.tick()
    assert l.active("Developer")
    # The owner resolves the conflict upstream. The warning clears on sync.
    upstream(seed,value=4)
    assert l.operator("sync")=="" and not l.service.read("overview",{})["notices"]
    restored=l.operator("restore",config={"apps":config(l)["config"]["apps"],
                                          "backup":{"name":"demo/config"}})
    with l.store.transaction(read=True) as tx:
        new=tx.project(restored)
        assert new["paused"] and not tx.one("SELECT id FROM cards WHERE project=?",restored)
    assert new["config"]["slots"]==4 and restored!=l.project
    assert History(l.store,restored).memory("QA")=="Smoke test after deployment."


def test_invalid_upstream_cannot_replace_active_project(tmp_path):
    l,seed,origin=setup(tmp_path)
    assert l.operator("sync")==""
    git(seed,"pull","--ff-only","origin","galere/active")
    before=config(l)
    upstream(seed,value=-1)
    assert "Invalid project.json" in l.operator("sync")
    assert config(l)["config"]==before["config"]
    (seed/"memory").mkdir(exist_ok=True)
    (seed/"memory"/"QA.md").symlink_to("../project.json")
    git(seed,"add","memory/QA.md")
    git(seed,"commit","-m","Invalid link")
    git(seed,"push","origin","main")
    assert "dedicated" in l.operator("sync")
    assert not History(l.store,l.project).memory("QA")
    assert config(l)["revision"]==before["revision"]


def test_divergent_backup_is_never_merged_or_overwritten(tmp_path):
    l,seed,origin=setup(tmp_path)
    assert l.operator("sync")==""
    git(seed,"fetch","origin")
    git(seed,"checkout","-b","other","origin/galere/active")
    (seed/"README.md").write_text("Unexpected external edit")
    git(seed,"commit","-am","External edit")
    git(seed,"push","origin","HEAD:galere/active")
    bad=git(origin,"rev-parse","galere/active")
    assert "push" in l.operator("sync")
    assert git(origin,"rev-parse","galere/active")==bad
    assert History(l.store,l.project).git("rev-parse","HEAD")!=bad
