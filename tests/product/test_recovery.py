"""M4.1: local preparation replay, hook veto, portable private recovery copy."""
import json
import shutil
import tempfile
from pathlib import Path
from test_init import fixture, snapshot
from test_verify import git, gp
from test_hardening import initialize, commit, NOTES
from test_sync import preview, paired, ref, exists
from test_publish import cmd, ok, fail, stage, STATE, assert_published, hook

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
if __name__=="__main__":main()
