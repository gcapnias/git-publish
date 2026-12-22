"""Opt-in GitHub Actions provider probe. Synthetic objects and unique disposable refs only."""
import os
import subprocess
from pathlib import Path

def run(*args,code=0,input=None):
    p=subprocess.run(["git",*args],capture_output=True,text=True,input=input,timeout=90)
    if code==0 and p.returncode!=0:
        # Never echo credential-bearing Git output. Stage labels identify the failed check.
        raise RuntimeError(f"Git failed ({args[0]}, exit {p.returncode})")
    if code!=0 and p.returncode==0:raise RuntimeError("Unexpected successful stale lease")
    return p.stdout.strip()

def main():
    if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GITPUBLISH_PRIVATE_PROBE")!="true":
        raise RuntimeError("This probe is restricted to the explicitly private GitHub Actions job.")
    runid=os.environ["GITHUB_RUN_ID"]+"-"+os.environ["GITHUB_RUN_ATTEMPT"]
    if not all(c.isdigit() or c=="-" for c in runid):raise RuntimeError("Invalid run ID")
    prefix="gitpublish-provider-test/"+runid
    state="refs/heads/"+prefix+"/state"
    branch="refs/heads/"+prefix+"/branch"
    notes="refs/notes/"+prefix
    def probe(ref):
        rows=run("ls-remote","--refs","origin",ref).splitlines()
        if not rows:return None
        if len(rows)!=1 or rows[0].split("\t")[-1]!=ref:raise RuntimeError("Unexpected remote ref")
        return rows[0].split("\t")[0]
    def push(*updates,reject=False):
        args=["push","--atomic","--no-follow-tags","--recurse-submodules=no","--no-signed"]
        for name,old,new in updates:args.append("--force-with-lease="+name+":"+(old or ""))
        args.append("origin")
        for name,old,new in updates:args.append(new+":"+name)
        run(*args,code=1 if reject else 0)
    if any(probe(r) is not None for r in (state,branch,notes)):raise RuntimeError("Unique test refs already exist.")
    tree=run("mktree",input="")
    def commit(message,parent=None):
        args=["-c","user.name=GitPublish provider probe","-c","user.email=provider@gitpublish.invalid","commit-tree",tree,"--no-gpg-sign","-m",message]
        if parent:args.extend(["-p",parent])
        return run(*args)
    a=commit("Synthetic claim "+runid);b=commit("Synthetic private phase "+runid,a);c=commit("Synthetic next phase "+runid,b)
    own={a,b,c}
    try:
        push((state,None,a))
        assert probe(state)==a
        push((state,a,b),(branch,None,b),(notes,None,b))
        assert all(probe(r)==b for r in (state,branch,notes))
        print("GitHub provider: atomic state + branch + notes creation/update PASS",flush=True)
        push((state,a,c),(branch,b,c),(notes,b,c),reject=True)
        assert all(probe(r)==b for r in (state,branch,notes))
        print("GitHub provider: rejected stale explicit lease; no partial ref updates PASS",flush=True)
        push((state,b,c),(branch,b,c),(notes,b,c))
        assert all(probe(r)==c for r in (state,branch,notes))
        print("GitHub provider: fast-forward CAS PASS",flush=True)
    finally:
        # Delete only the unique synthetic refs, and only if still at a probe-produced SHA.
        # This is test cleanup, never part of GitPublish's publication protocol.
        updates=[]
        for r in (state,branch,notes):
            old=probe(r)
            if old is not None:
                if old not in own:raise RuntimeError("Unexpected fixture ref; refusing cleanup")
                updates.append((r,old,""))
        if updates:push(*updates)
        assert all(probe(r) is None for r in (state,branch,notes))
        print("GitHub provider: synthetic refs cleaned up",flush=True)
if __name__=="__main__":main()
