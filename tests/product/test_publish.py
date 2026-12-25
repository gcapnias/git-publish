"""M4: actual two-remote pushes, atomic failure, kill/restart, claim contention."""
import concurrent.futures
import json
import os
import signal
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from test_init import fixture, snapshot
from test_verify import git, gp
from test_hardening import initialize, commit, NOTES
from test_sync import preview, approve, ref, paired, exists, client_clone

STATE = "refs/heads/gitpublish-state"

def stage(private):
    return json.loads(git(private,"show",STATE+":state.json"))["stage"]

def cmd(corp,*args):
    p=subprocess.run(["git","publish",*args,"--json"],cwd=corp,capture_output=True,text=True,timeout=240)
    result=json.loads(p.stdout)
    assert type(result["schemaVersion"]) is int and result["schemaVersion"]==1,result
    return p.returncode,result

def ok(corp,*args):
    code,result=cmd(corp,*args)
    assert code==0,(args,code,result)
    return result

def fail(corp,*args):
    code,result=cmd(corp,*args)
    assert code!=0,(args,code,result)
    return result

def hook(repo,body):
    p=repo/"hooks/pre-receive"
    p.write_bytes(("#!/bin/sh\n"+body+"\n").encode())
    p.chmod(0o755)
    return p

def prepare(corp,public,content=b"published product\n"):
    initialize(corp,public);gp(corp,"hooks","install")
    secret=commit(corp,".claude/secret.txt",b"PRIVATE_SENTINEL updated\n","Private context")
    product=commit(corp,"product.txt",content,"Public product delta")
    result=approve(corp,"release",preview(corp,"release"))
    return result,secret,product

def assert_published(corp,private,public,result,secret,product):
    canonical=result["canonicalCommit"]
    assert ref(public)==canonical and ref(private)==result["integrationCommit"]
    assert git(private,"rev-parse",NOTES)==git(corp,"rev-parse",NOTES)
    assert stage(private)=="complete"
    assert git(public,"show-ref")==canonical+" refs/heads/main"
    assert not exists(public,secret) and not exists(public,product) and not exists(public,ref(private))
    assert not exists(public,git(private,"rev-parse",STATE))
    assert not exists(public,git(corp,"rev-parse",secret+":.claude/secret.txt"))
    assert not (corp/".git/gitpublish/publication.json").exists()
    assert not ok(corp,"recover")["incomplete"]

def atomic_and_retry(root):
    corp,private,public=fixture(root,"shared")
    result,secret,product=prepare(corp,public)
    before=(snapshot(private),snapshot(public),snapshot(corp),snapshot(paired(corp)))
    p=ok(corp,"push","--dry-run")
    assert before==(snapshot(private),snapshot(public),snapshot(corp),snapshot(paired(corp)))
    fail(corp,"push","--approve","bad")
    assert before==(snapshot(private),snapshot(public),snapshot(corp),snapshot(paired(corp)))
    # Reject the entire private atomic transaction, not the initial claim.
    blocker=hook(private,'while read old new ref; do [ "$ref" != "refs/notes/gitpublish" ] || exit 1; done\nexit 0')
    fail(corp,"push","--approve",p["planId"])
    assert stage(private)=="claimed"
    assert ref(private)==p["plan"]["before"]["corporate"] and snapshot(public)==before[1]
    git(private,"rev-parse",NOTES,ok=False)
    assert ok(corp,"recover")["stage"]=="claimed"
    fail(corp,"recover","--abandon");fail(corp,"verify")
    blocker.unlink()
    # Reject public push after private branch and notes are committed atomically.
    blocker=hook(public,"exit 1")
    fail(corp,"recover","--resume")
    assert stage(private)=="private-pushed" and ref(private)==result["integrationCommit"]
    assert snapshot(public)==before[1] and ok(corp,"recover")["stage"]=="private-pushed"
    blocker.unlink()
    # Reject completion after public succeeds.
    blocker=hook(private,'exit 1')
    fail(corp,"recover","--resume")
    assert ref(public)==result["canonicalCommit"] and ok(corp,"recover")["stage"]=="public-pushed"
    blocker.unlink()
    ok(corp,"recover","--resume")
    assert_published(corp,private,public,result,secret,product)
    print("M4 atomic rejection, upstream rejection and completion recovery: PASS",flush=True)
    # Subsequent client import, followed by another publication under completed claim.
    client=client_clone(root,public)
    external=commit(client,"client.txt",b"client contribution\n","Client contribution")
    git(client,"push","origin","main")
    approve(corp,"import",preview(corp,"import"))
    product=commit(corp,"next.txt",b"next release\n","Product release two")
    result=approve(corp,"release",preview(corp,"release"))
    p=ok(corp,"push","--dry-run")
    ok(corp,"push","--approve",p["planId"])
    assert_published(corp,private,public,result,secret,product)
    assert exists(public,external)
    print("M4 repeated publication after client import: PASS",flush=True)

def kill_restart(root):
    corp,private,public=fixture(root,"shared")
    result,secret,product=prepare(corp,public)
    p=ok(corp,"push","--dry-run")
    blocker=hook(public,'touch m4-entered\nfor i in $(seq 1 60); do [ ! -f m4-release ] || break; sleep 1; done\ntouch m4-finished\nexit 1')
    # Start the actual installed apphost, not Git's Windows launcher process.
    executable=shutil.which("git-publish")
    assert executable is not None
    proc=subprocess.Popen([executable,"push","--approve",p["planId"],"--json"],cwd=corp,
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=os.name!="nt")
    try:
        until=time.monotonic()+180
        while not (public/"m4-entered").exists() and proc.poll() is None and time.monotonic()<until:
            time.sleep(.1)
        assert (public/"m4-entered").exists(),"publication never entered blocked upstream receive"
        if os.name=="nt":
            # Windows TerminateProcess on the actual .NET apphost. Its already-running
            # receive-pack child may survive, so explicitly let the rejecting hook finish.
            proc.kill()
            proc.wait(timeout=30)
            assert proc.returncode!=0
            (public/"m4-release").touch()
            until=time.monotonic()+70
            while not (public/"m4-finished").exists() and time.monotonic()<until:
                time.sleep(.1)
            assert (public/"m4-finished").exists(),"rejecting hook did not finish"
        else:
            os.killpg(proc.pid,signal.SIGKILL)
        proc.wait(timeout=30)
    finally:
        if proc.poll() is None:proc.kill();proc.wait(timeout=30)
        (public/"m4-release").touch()
        proc.stdout.close();proc.stderr.close()
    blocker.unlink()
    assert stage(private)=="private-pushed" and ok(corp,"recover")["stage"]=="private-pushed"
    # No public updates occurred; restart the exact same operation.
    ok(corp,"recover","--resume")
    assert_published(corp,private,public,result,secret,product)
    print("M4 actual publisher termination and restart: PASS",flush=True)

def race(root):
    corp,private,public=fixture(root,"shared")
    other=root/"other"
    git(root,"clone","--config","core.autocrlf=false",str(private),str(other))
    git(other,"config","user.name","Other developer");git(other,"config","user.email","other@example.invalid")
    git(other,"config","commit.gpgsign","false")
    a=prepare(corp,public,b"release A\n")
    b=prepare(other,public,b"release B\n")
    pa=ok(corp,"push","--dry-run");pb=ok(other,"push","--dry-run")
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(cmd,r,"push","--approve",p["planId"]) for r,p in [(corp,pa),(other,pb)]]
        results=[f.result() for f in futures]
    assert sum(code==0 for code,_ in results)==1,results
    winner,loser,data=(corp,other,a) if results[0][0]==0 else (other,corp,b)
    assert_published(winner,private,public,*data)
    assert not exists(public,ref(loser))
    if (loser/".git/gitpublish/publication.json").exists():
        assert ok(loser,"recover")["stage"]=="unexpected"
        ok(loser,"recover","--abandon")
    print("M4 concurrent developers: exactly one publication, no loser objects: PASS",flush=True)

def external_conflict(root):
    corp,private,public=fixture(root,"shared")
    client=client_clone(root,public)
    result,secret,product=prepare(corp,public)
    p=ok(corp,"push","--dry-run")
    blocker=hook(public,"exit 1")
    fail(corp,"push","--approve",p["planId"])
    blocker.unlink()
    external=commit(client,"client.txt",b"external advance\n","Client advance")
    git(client,"push","origin","main")
    assert ok(corp,"recover")["stage"]=="unexpected"
    fail(corp,"recover","--resume");fail(corp,"recover","--abandon")
    assert ref(public)==external and ref(private)==result["integrationCommit"]
    assert stage(private)=="private-pushed" and not exists(public,secret)
    print("M4 concurrent client advance: no overwrite or claim theft: PASS",flush=True)

def reviewed_m3_boundary(root):
    corp,private,public=fixture(root,"shared")
    result,secret,product=prepare(corp,public)
    receipt=corp/".git/gitpublish/sync.json"
    original=receipt.read_bytes()
    before=(snapshot(corp),snapshot(private),snapshot(public),snapshot(paired(corp)))
    try:
        # Legacy alpha.5 receipts remain verifiable but cannot authorize publication.
        old=json.loads(original)
        old["receipts"][-1].pop("operation")
        receipt.write_text(json.dumps(old),encoding="utf-8")
        assert gp(corp,"verify")["ok"]
        fail(corp,"push","--dry-run")
        assert before==(snapshot(corp),snapshot(private),snapshot(public),snapshot(paired(corp)))
        bad=json.loads(original)
        bad["receipts"][-1]["operation"]="unknown"
        receipt.write_text(json.dumps(bad),encoding="utf-8")
        fail(corp,"push","--dry-run")
        assert before==(snapshot(corp),snapshot(private),snapshot(public),snapshot(paired(corp)))
    finally:
        receipt.write_bytes(original)
    # A configured push option in the paired checkout must not be sent over
    # the public transport. The fresh isolated clone ignores it.
    git(paired(corp),"config","push.pushOption","synthetic-private-option")
    git(public,"config","receive.advertisePushOptions","true")
    blocker=hook(public,'[ "${GIT_PUSH_OPTION_COUNT:-0}" = 0 ] || exit 1')
    try:
        plan=ok(corp,"push","--dry-run")
        ok(corp,"push","--approve",plan["planId"])
        assert_published(corp,private,public,result,secret,product)
    finally:
        blocker.unlink()
    print("M4 retains reviewed M3 receipt and public transport boundaries: PASS",flush=True)

def main():
    with tempfile.TemporaryDirectory(prefix="gitpublish durable ",ignore_cleanup_errors=True) as temp:
        root=Path(temp)
        atomic_and_retry(root/"atomic")
        kill_restart(root/"kill")
        race(root/"race")
        external_conflict(root/"client")
        reviewed_m3_boundary(root/"reviewed-m3")
if __name__=="__main__":main()
