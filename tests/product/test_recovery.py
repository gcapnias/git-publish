"""M4.1: local preparation replay, hook veto, portable private recovery copy."""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from test_init import fixture, snapshot
from test_verify import git, gp
from test_hardening import initialize, commit, NOTES
from test_sync import preview, paired, ref, exists, client_clone, read
from test_publish import cmd, ok, fail, stage, STATE, assert_published, hook, prepare

def executable(path,content):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(("#!/bin/sh\n"+content+"\n").encode())
    path.chmod(0o755)
    return path

def transaction(repo,refname):
    return executable(repo/"hooks/reference-transaction",
        'if [ "$1" = prepared ]; then while read old new ref; do [ "$ref" != "'+refname+'" ] || exit 1; done; fi\nexit 0')

def local_replay(root,at):
    corp,private,public=fixture(root,"shared")
    initialize(corp,public);gp(corp,"hooks","install")
    secret=commit(corp,".claude/secret.txt",b"PRIVATE_SENTINEL updated\n","Private change")
    product=commit(corp,"product.txt",b"release product\n","Eligible change")
    before=(snapshot(private),snapshot(public))
    p=preview(corp,"release")
    blocker=transaction(corp/".git",NOTES) if at=="integrated" else transaction(paired(corp)/".git","refs/heads/main")
    fail(corp,"release","--approve",p["planId"])
    path=corp/".git/gitpublish/sync.pending.json"
    assert path.exists()
    record=json.loads(path.read_text(encoding="utf-8"))
    assert ok(corp,"recover")["stage"]==at
    assert (snapshot(private),snapshot(public))==before
    fail(corp,"verify")
    # Changed worktree and modified journal must refuse recovery without overwrites.
    tracked=corp/"product.txt"
    original=tracked.read_bytes();tracked.write_bytes(b"unexpected local change\n")
    fail(corp,"recover","--resume")
    assert tracked.read_bytes()==b"unexpected local change\n"
    tracked.write_bytes(original)
    saved=path.read_bytes()
    record_bad=dict(record);record_bad["canonical"]=secret
    path.write_text(json.dumps(record_bad),encoding="utf-8")
    fail(corp,"recover","--resume")
    assert path.exists() and (snapshot(private),snapshot(public))==before
    path.write_bytes(saved)
    blocker.unlink()
    r=ok(corp,"recover","--resume")
    assert r["canonicalCommit"]==record["canonical"] and ref(corp)==record["integration"]
    assert git(corp,"rev-parse",NOTES)==record["nextNotes"] and ref(paired(corp))==record["canonical"]
    assert not path.exists() and gp(corp,"verify")["ok"]
    assert (snapshot(private),snapshot(public))==before
    plan=ok(corp,"push","--dry-run");ok(corp,"push","--approve",plan["planId"])
    assert_published(corp,private,public,{"canonicalCommit":record["canonical"],"integrationCommit":record["integration"]},secret,product)
    print(f"M4.1 local preparation replay at {at}, dirty/tampered refusal: PASS",flush=True)

def native_and_journal_guard(root):
    corp,private,public=fixture(root,"shared")
    result,secret,product=prepare(corp,public)
    # Do not begin publication without the managed native veto in place.
    gp(corp,"hooks","uninstall")
    no_guard=fail(corp,"push","--dry-run")
    assert "pre-push hook" in no_guard["error"].lower()
    assert not (corp/".git/gitpublish/publication.json").exists()
    gp(corp,"hooks","install")
    plan=ok(corp,"push","--dry-run")
    initial=(snapshot(private),snapshot(public))
    # A rejected claim leaves an attempted journal but no remote state ref.
    blocker=hook(private,"exit 1")
    fail(corp,"push","--approve",plan["planId"])
    blocker.unlink()
    path=corp/".git/gitpublish/publication.json"
    original=path.read_bytes();j=json.loads(original)
    assert j["claimAttempted"] is True and ok(corp,"recover")["stage"]=="before-claim"
    pin="refs/gitpublish/publication/"+j["complete"]
    assert git(corp,"rev-parse",pin)==j["complete"]
    def native(*updates):
        # A normal push must not authorize even an exact valid transition.
        args=["git","push","--no-atomic"]
        for name,old,new in updates:args.append("--force-with-lease="+name+":"+(old or ""))
        args.append("origin")
        args.extend(new+":"+name for name,old,new in updates)
        p=subprocess.run(args,cwd=corp,capture_output=True,text=True,timeout=90)
        assert p.returncode!=0 and "native push cannot establish atomicity" in p.stderr.lower(),p.stderr
    native((STATE,None,j["claim"]))
    bad=dict(j,claim=j["plan"]["corporate"])
    path.write_text(json.dumps(bad),encoding="utf-8")
    native((STATE,None,bad["claim"]))
    fail(corp,"recover","--resume")
    assert (snapshot(private),snapshot(public))==initial and git(corp,"rev-parse",pin)==j["complete"]
    path.write_bytes(original)

    # Unlike pre-receive, update can reject one ref while accepting its peers
    # in a non-atomic push. Force that precise server failure mode.
    update=executable(private/"hooks/update",
        'if [ "$1" = refs/notes/gitpublish ]; then touch notes-rejected; exit 1; fi\nexit 0')
    fail(corp,"recover","--resume")
    assert stage(private)=="claimed"
    assert ref(private)==j["plan"]["before"]["corporate"] and snapshot(public)==initial[1]
    git(private,"rev-parse",NOTES,ok=False)
    assert (private/"notes-rejected").exists()
    (private/"notes-rejected").unlink()
    claimed=(snapshot(private),snapshot(public))
    p=j["plan"];before=p["before"]
    native(("refs/heads/main",before["corporate"],p["corporate"]),
           (NOTES,before["notes"],p["notes"]),(STATE,j["claim"],j["privatePushed"]))
    assert (snapshot(private),snapshot(public))==claimed and not (private/"notes-rejected").exists()

    # Even controlled recovery must refuse a substitution that would skip
    # private-pushed and incorrectly mark the claim complete.
    bad=dict(j,privatePushed=j["complete"])
    path.write_text(json.dumps(bad),encoding="utf-8")
    native(("refs/heads/main",before["corporate"],p["corporate"]),
           (NOTES,before["notes"],p["notes"]),(STATE,j["claim"],bad["privatePushed"]))
    fail(corp,"recover","--resume")
    assert (snapshot(private),snapshot(public))==claimed and not (private/"notes-rejected").exists()
    assert git(corp,"rev-parse",pin)==j["complete"]
    path.write_bytes(original)
    update.unlink()
    ok(corp,"recover","--resume")
    assert_published(corp,private,public,result,secret,product)
    print("M4.1 modified state objects and non-atomic native pushes refused; exact atomic recovery: PASS",flush=True)

def interrupted_import(root):
    corp,private,public=fixture(root,"shared")
    result,secret,product=prepare(corp,public,b"line one\nline two\nline three\n")
    plan=ok(corp,"push","--dry-run")
    ok(corp,"push","--approve",plan["planId"])
    assert_published(corp,private,public,result,secret,product)
    client=client_clone(root,public)
    external=commit(client,"product.txt",b"CLIENT one\nline two\nline three\n","Client contribution")
    git(client,"push","origin","main")
    local=commit(corp,"product.txt",b"line one\nline two\nCORP three\n","Corporate contribution")
    before=(snapshot(private),snapshot(public))
    old_notes=git(corp,"rev-parse",NOTES)
    plan=preview(corp,"import")
    assert plan["changedPaths"]==["product.txt"]
    blocker=transaction(paired(corp)/".git","refs/heads/main")
    fail(corp,"import","--approve",plan["planId"])
    path=corp/".git/gitpublish/sync.pending.json"
    j=json.loads(path.read_bytes())
    assert j["operation"]=="import" and j["canonical"]==external and j["privateHead"]==local
    assert j["notes"]==old_notes and ok(corp,"recover")["stage"]=="noted"
    prefix="refs/gitpublish/preparation/"+j["integration"]+"/"
    assert git(corp,"rev-parse",prefix+"integration")==j["integration"]
    assert git(corp,"rev-parse",prefix+"notes")==j["nextNotes"]
    assert git(paired(corp),"rev-parse",prefix+"public")==external
    assert (snapshot(private),snapshot(public))==before
    blocker.unlink()
    recovered=ok(corp,"recover","--resume")
    assert recovered["canonicalCommit"]==external and recovered["integrationCommit"]==j["integration"]
    assert ref(corp)==j["integration"] and ref(paired(corp))==external
    assert git(corp,"rev-list","--parents","-n","1",ref(corp)).split()==[j["integration"],local,external]
    assert (corp/"product.txt").read_bytes()==b"CLIENT one\nline two\nCORP three\n"
    assert read(paired(corp),external,"product.txt")=="CLIENT one\nline two\nline three"
    assert git(corp,"rev-parse",NOTES)==j["nextNotes"]
    assert git(corp,"notes","--ref=gitpublish","show",secret)=="Private"
    assert git(corp,"notes","--ref=gitpublish","show",result["integrationCommit"])=="Private"
    assert git(corp,"notes","--ref=gitpublish","show",j["integration"])=="Private"
    assert not exists(paired(corp),local) and not exists(paired(corp),j["integration"])
    assert not path.exists() and gp(corp,"verify")["ok"]
    assert (snapshot(private),snapshot(public))==before
    assert not git(corp,"for-each-ref",prefix) and not git(paired(corp),"for-each-ref",prefix)
    print("M4.1 interrupted reconciled import replay preserves pinned integration, notes and remotes: PASS",flush=True)

def recovery_copy(root):
    corp,private,public=fixture(root,"shared")
    # User's existing pre-push hook receives the actual Git ref stream. Reject only the corporate phase.
    pre=executable(corp/".git/hooks/pre-push",'''gitdir=$(git rev-parse --git-dir) || exit 1
while read local sha remote old; do
  printf '%s %s %s %s\\n' "$local" "$sha" "$remote" "$old" >> "$gitdir/m41-hook-events"
  if [ "$remote" = refs/heads/main ] && [ -f "$gitdir/m41-veto" ]; then exit 1; fi
done
exit 0''')
    initialize(corp,public);gp(corp,"hooks","install","--chain")
    secret=commit(corp,".claude/secret.txt",b"PRIVATE_SENTINEL copy\n","Private change")
    product=commit(corp,"product.txt",b"recovery copy release\n","Public product")
    p=preview(corp,"release");result=ok(corp,"release","--approve",p["planId"])
    (corp/".git/m41-veto").touch()
    plan=ok(corp,"push","--dry-run")
    # Never place private recovery files inside a different Git checkout or bare remote.
    bad=public/"private recovery copy"
    fail(corp,"push","--approve",plan["planId"],"--backup",str(bad))
    assert not bad.exists() and not git(private,"for-each-ref",STATE)
    original_journal=corp/".git/gitpublish/publication.json"
    unattempted=json.loads(original_journal.read_bytes())
    assert unattempted["claimAttempted"] is False
    # Native push must not submit an exact journal claim before its durable
    # attempt marker. This preserves the explicit unattempted abandonment proof.
    git(corp,"push","--force-with-lease="+STATE+":","origin",unattempted["claim"]+":"+STATE,ok=False)
    assert not git(private,"for-each-ref",STATE)
    ok(corp,"recover","--abandon")
    copy=root/"private recovery copy"
    fail(corp,"push","--approve",plan["planId"],"--backup",str(copy))
    assert stage(private)=="claimed", "user veto must preserve the claim without branch/notes push"
    assert ref(private)==plan["plan"]["before"]["corporate"] and ref(public)==plan["plan"]["before"]["public"]
    assert "refs/heads/main" in (corp/".git/m41-hook-events").read_text()
    copied_journal=copy/".git/gitpublish/publication.json"
    assert copied_journal.exists()
    assert json.loads(copied_journal.read_bytes())["claimAttempted"] is True
    assert json.loads(original_journal.read_bytes())["claimAttempted"] is True
    assert copied_journal.read_bytes()==original_journal.read_bytes()
    assert ok(copy,"recover")["stage"]=="claimed"
    # The original workstation is no longer available. Restore the private copy and revise the user veto.
    shutil.move(str(corp),str(root/"offline original"))
    (copy/".git/m41-veto").unlink()
    ok(copy,"recover","--resume")
    assert_published(copy,private,public,result,secret,product)
    assert STATE in (copy/".git/m41-hook-events").read_text() and NOTES in (copy/".git/m41-hook-events").read_text()
    print("M4.1 chained pre-push veto, separate private recovery copy and resumed publication: PASS",flush=True)

def main():
    with tempfile.TemporaryDirectory(prefix="gitpublish m41 ",ignore_cleanup_errors=True) as temp:
        root=Path(temp)
        local_replay(root/"notes","integrated")
        local_replay(root/"pair","noted")
        recovery_copy(root/"backup")
        native_and_journal_guard(root/"atomic-guard")
        interrupted_import(root/"import")
if __name__=="__main__":main()
