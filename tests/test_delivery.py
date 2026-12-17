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

from .fake import HEAD, ISSUE, PR, Lab
from .local_github import local_github
from .local_model import codex_home, endpoint
from .test_codex import repo


def gh_command(role, signature):
    def call(*args):
        return 'GH_ENTERPRISE_TOKEN="$GH_TOKEN" '+shlex.join(["gh","api","repos/demo/project/"+args[0],*args[1:]])

    if role=="Developer":
        return call("pulls","--method","POST","-f","title=Update","-f","base=main","-f","head=feature",
                    "-f","body=Refs "+ISSUE+"\n"+signature)
    if role=="Reviewer":
        return call("issues/2/comments","--method","POST","-f","body=Approved "+HEAD+"\n"+signature)
    assert role=="Merger"
    return call("pulls/2/merge","--method","PUT","-f","sha="+HEAD)


class Script:
    """Issue a single, role-specific gh call and acknowledge only its real response."""
    def __init__(self, store):
        self.store=store
        self.commands={}
        self.results=[]

    def __call__(self, body):
        with self.store.transaction(read=True) as tx:
            run=tx.one("SELECT * FROM runs WHERE kind='worker' AND handled=0")
        request=run["request"]
        role=run["worker"]
        if request not in self.commands:
            signature=prompts.signature(run)
            assert signature in str(body["input"]) and request in str(body["input"])
            command=gh_command(role,signature)
            self.commands[request]=command
            return dict(id="fc_"+request,type="function_call",name="exec_command",status="completed",
                       call_id="ct_"+request,arguments=json.dumps(dict(cmd=command,login=False)))
        output=[x["output"] for x in body["input"] if x.get("type")=="function_call_output"][-1]
        self.results.append(output)
        if "code 0" not in output or (role=="Merger" and "true" not in output):
            return json.dumps(dict(status="blocked",request=request,reason="gh command failed"))
        return json.dumps(dict(status="approved" if role=="Reviewer" else "ready",
                               request=request,links={"task":ISSUE,"delivery":PR}))


@pytest.mark.skipif(not shutil.which("gh") or not shutil.which("codex"),reason="requires gh and Codex")
def test_real_gh_worker_delivery(tmp_path, monkeypatch):
    l=Lab(tmp_path/"store")
    original=repo(tmp_path/"repo")
    monkeypatch.setenv("HOME",str(tmp_path))
    home=tmp_path/"codex"
    monkeypatch.setenv("CODEX_HOME",str(home))
    script=Script(l.store)

    with local_github(tmp_path) as api,endpoint(script) as (port,calls):
        monkeypatch.setattr(github,"API",api.base)
        codex_home(home,port)
        with httpx.Client(verify=ssl.create_default_context(cafile=api.env["SSL_CERT_FILE"]),
                          trust_env=False) as http:
            class Apps:
                client=http
                def grants(self,cfg,worker):
                    return {"demo/project":"fixture-grant"}

            def checkout(store,run,grants):
                directory, env, names=workspace.prepare(store,run,grants,remote=lambda name:original)
                return directory, {**env,**api.env}, names

            l.service.github=GitHub(l.tool("configuration")["config"],{"demo/project":"fixture-manager"},http)
            assert l.tool("scan")["issues"][0]["url"]==ISSUE
            card=l.tool("intake",issue=ISSUE)
            for role in ("Developer","Reviewer","Merger"):
                r=l.engine.reserve_next(l.project)
                assert r and r["worker"]==role
                runtime.supervise(l.store,r["id"],apps=Apps(),prepare=checkout)
                assert l.engine.collect(r["request"])
                with l.store.transaction(read=True) as tx:
                    run=tx.run(r["id"])
                    expect="approved" if role=="Reviewer" else "ready"
                    assert run["result"]==expect,(logs.transcript(l.store,run),script.results,api.unexpected)
                    assert "fixture-grant" not in str(logs.transcript(l.store,run))
                if role=="Reviewer":
                    assert not l.engine.reserve_next(l.project)
                    api.forge.approve()
                    l.tool("confirm",card=card)
            l.tool("close",card=card)
        assert l.board()[card]["closed"] and api.forge.issues[ISSUE]["state"]=="closed"
        assert api.merged==[HEAD] and not api.unexpected and len(calls)==6 and len(script.results)==3
        assert "fixture-grant" not in str(calls) and "fixture-manager" not in str(calls)
        assert [x[0] for x in api.requests if x[0]!="GET"]==["POST","POST","PUT","PATCH"]
        # Also exercise the usual high-level gh commands and their GraphQL read paths.
        for kind,n,state in (("issue","1","CLOSED"),("pr","2","CLOSED")):
            proc=subprocess.run(["gh",kind,"view",n,"--repo",api.host+"/demo/project","--json","number,state"],
                                cwd=tmp_path, env={**api.env,"GH_ENTERPRISE_TOKEN":"fixture-grant",
                                "GH_NO_UPDATE_NOTIFIER":"1","HOME":str(tmp_path),"PATH":os.environ["PATH"]},
                                text=True,capture_output=True,timeout=10)
            assert proc.returncode==0,proc.stderr
            assert json.loads(proc.stdout)==dict(number=int(n),state=state)
        assert not api.unexpected
