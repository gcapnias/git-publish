"""M2.1 integration tests. Only disposable repositories; real Gitleaks optional via argument."""
import os
import subprocess
import shlex
import shutil
import sys
import tempfile
from pathlib import Path
from test_init import fixture, snapshot
from test_verify import git, gp, write

NOTES="refs/notes/gitpublish"
def initialize(repo,public):
    p=gp(repo,"init","--upstream",str(public),"--dry-run")
    gp(repo,"init","--upstream",str(public),"--approve",p["planId"])

def commit(repo,path,data,msg):
    write(repo,path,data);git(repo,"add",path);git(repo,"commit","-m",msg)
    return git(repo,"rev-parse","HEAD")

def notes(repo,sha):
    assert git(repo,"notes","--ref=gitpublish","show",sha)=="Private"

def worktrees(root):
    corp,private,public=fixture(root,"shared")
    before=snapshot(public)
    initialize(corp,public)
    hook=corp/".git/hooks/pre-commit"
    user=b"#!/bin/sh\nprintf 'user hook ran\\n' > user-hook-ran.txt\n"
    hook.write_bytes(user);hook.chmod(0o755)
    gp(corp,"hooks","install",code=4)
    gp(corp,"hooks","install","--chain")
    backup=hook.with_name(hook.name+".gitpublish-user")
    wrapper=hook.read_bytes()
    if os.name!="nt":
        hook.chmod(0o600)
    gp(corp,"hooks","install")
    assert hook.read_bytes()==wrapper and backup.read_bytes()==user
    if os.name!="nt":
        assert hook.stat().st_mode&0o100
    work=root/"linked checkout"
    git(corp,"worktree","add","-b","feature",str(work))
    first=commit(work,".claude/feature.txt",b"private feature\n","Private feature")
    notes(work,first);assert (work/"user-hook-ran.txt").exists()
    write(work,".claude/feature.txt",b"private amended\n")
    git(work,"add",".claude/feature.txt");git(work,"commit","--amend","--no-edit")
    amended=git(work,"rev-parse","HEAD");assert first!=amended;notes(work,amended)
    assert gp(work,"verify")["ok"]
    commit(corp,"product.txt",b"main product\n","Public main")
    git(work,"rebase","main")
    rewritten=git(work,"rev-parse","HEAD");assert rewritten!=amended;notes(work,rewritten)
    assert gp(work,"verify")["ok"]
    # A tag sharing the branch name must not make the destination ambiguous.
    git(work,"tag","feature")
    git(work,"push","--atomic","-u","origin","HEAD",NOTES+":"+NOTES)
    git(work,"tag","-d","feature")
    assert gp(work,"verify")["ok"] # branch tracking config permitted
    # #33: safe additions cannot mask removal or duplication of approved rows.
    config=corp/".git/config"
    tracked=config.read_bytes()
    try:
        for args in (("--unset","branch.main.remote"),("--unset","branch.main.merge"),
                     ("--add","branch.main.remote","origin"),("--add","branch.feature.remote","origin")):
            config.write_bytes(tracked)
            git(work,"config",*args)
            result=gp(work,"verify",code=4)
            assert "pairing state or local config changed" in result["error"].lower(),result
    finally:
        config.write_bytes(tracked)
    assert gp(work,"verify")["ok"]
    commit(corp,"main.txt",b"main second\n","Public main second")
    git(corp,"merge","--no-ff","feature","-m","Clean merge")
    merge=git(corp,"rev-parse","HEAD");notes(corp,merge)
    verify=gp(corp,"verify")
    assert verify["ok"] and verify["commits"][-1]["classification"]=="private-merge"
    # #35: a message-only amend preserves the clean merge's tree and parents.
    tree=git(corp,"rev-parse","HEAD^{tree}")
    parents=git(corp,"show","-s","--format=%P","HEAD")
    git(corp,"commit","--amend","-m","Clean merge revised message")
    revised=git(corp,"rev-parse","HEAD")
    assert revised!=merge and git(corp,"rev-parse","HEAD^{tree}")==tree
    assert git(corp,"show","-s","--format=%P","HEAD")==parents
    notes(corp,revised)
    verify=gp(corp,"verify")
    assert verify["ok"] and verify["commits"][-1]["classification"]=="private-merge"
    # Direct public push refused from a linked worktree too.
    git(work,"push",str(public),"HEAD:main",ok=False)
    assert snapshot(public)==before
    gp(work,"hooks","uninstall")
    assert hook.read_bytes()==user and not (corp/".git/hooks/pre-commit.gitpublish-user").exists()
    print("M2.1 worktrees, hook chaining, amend, rebase and clean merge: PASS",flush=True)

def deferred_merges(root):
    # #38: a native deferred merge is not inherently a conflict resolution.
    corp,private,public=fixture(root,"shared")
    initialize(corp,public);gp(corp,"hooks","install")
    git(corp,"switch","-c","feature")
    commit(corp,".claude/feature.txt",b"private feature\n","Private feature")
    feature=commit(corp,"feature.txt",b"public feature\n","Public feature")
    git(corp,"switch","main")
    main=commit(corp,"main.txt",b"public main\n","Public main")
    git(corp,"merge","--no-ff","--no-commit","feature")
    assert git(corp,"rev-parse","HEAD")==main
    assert (corp/".git/MERGE_HEAD").read_text().strip()==feature
    assert set(git(corp,"diff","--cached","--name-only").splitlines())=={".claude/feature.txt","feature.txt"}
    # Extra staged edits are not part of the clean recomputation.
    write(corp,"extra.txt",b"not in clean merge\n")
    git(corp,"add","extra.txt")
    git(corp,"commit","-m","Modified merge",ok=False)
    assert git(corp,"rev-parse","HEAD")==main and (corp/".git/MERGE_HEAD").exists()
    git(corp,"reset","HEAD","--","extra.txt");(corp/"extra.txt").unlink()
    git(corp,"commit","-m","Deferred clean merge")
    result=git(corp,"rev-parse","HEAD")
    assert git(corp,"show","-s","--format=%P",result)==main+" "+feature
    notes(corp,result)
    verify=gp(corp,"verify")
    assert verify["ok"] and verify["commits"][-1]["classification"]=="private-merge"
    # A true conflict is still rejected even after the index has been resolved.
    git(corp,"switch","-c","conflict")
    commit(corp,"product.txt",b"feature conflicting change\n","Feature conflict")
    git(corp,"switch","main")
    before=commit(corp,"product.txt",b"main conflicting change\n","Main conflict")
    git(corp,"merge","--no-ff","--no-commit","conflict",ok=False)
    assert (corp/".git/MERGE_HEAD").exists()
    write(corp,"product.txt",b"manually resolved text\n");git(corp,"add","product.txt")
    git(corp,"commit","-m","Manual resolution",ok=False)
    assert git(corp,"rev-parse","HEAD")==before and (corp/".git/MERGE_HEAD").exists()
    git(corp,"merge","--abort")
    assert gp(corp,"verify")["ok"]
    # Even a conflict-free octopus merge is outside the two-parent contract.
    for branch in ("octopus-a","octopus-b"):
        git(corp,"switch","-c",branch,"main")
        commit(corp,branch+".txt",b"separate public change\n",branch)
        git(corp,"switch","main")
    git(corp,"merge","--no-ff","--no-commit","octopus-a","octopus-b")
    assert len((corp/".git/MERGE_HEAD").read_text().splitlines())==2
    git(corp,"commit","-m","Deferred octopus",ok=False)
    assert git(corp,"rev-parse","HEAD")==before
    git(corp,"merge","--abort")
    print("M2.1 deferred clean merge accepted; modified, conflicting and octopus merges refused: PASS",flush=True)

def independent(root):
    corp,private,public=fixture(root,"shared")
    second=root/"developer two"
    git(root,"clone","--config","core.autocrlf=false",str(private),str(second))
    for k,v in [("user.name","Other Developer"),("user.email","other@example.invalid"),("core.autocrlf","false"),("commit.gpgsign","false")]:
        git(second,"config",k,v)
    for repo in [corp,second]:
        initialize(repo,public);gp(repo,"hooks","install")
    git(second,"switch","-c","other")
    a=commit(corp,".claude/a.txt",b"first dev\n","First private")
    b=commit(second,".claude/b.txt",b"second dev\n","Second private")
    git(corp,"push","--atomic","origin","HEAD",NOTES+":"+NOTES)
    git(second,"push","--atomic","origin","HEAD",NOTES+":"+NOTES,ok=False)
    git(second,"fetch","origin","main");gp(second,"notes","fetch");gp(second,"notes","merge")
    notes(second,a);notes(second,b)
    git(second,"push","--atomic","origin","HEAD",NOTES+":"+NOTES)
    git(corp,"fetch","origin","other");gp(corp,"notes","fetch");gp(corp,"notes","merge")
    notes(corp,a);notes(corp,b);notes(private,a);notes(private,b)
    assert gp(corp,"verify")["ok"] and gp(second,"verify")["ok"]
    # A branch force push and a note deletion from another developer cannot be accepted.
    git(second,"notes","--ref=gitpublish","remove",a)
    git(second,"push","origin",NOTES+":"+NOTES,ok=False)
    git(second,"push","--no-verify","origin",NOTES+":"+NOTES)
    gp(corp,"notes","fetch");gp(corp,"notes","merge",code=4)
    print("M2.1 divergent developer notes union and deletion refusal: PASS",flush=True)

def note_limits(root):
    # #34: create real canonical note trees without generating tens of thousands
    # of commits. Notes may refer to unreachable objects; verification reads all
    # note entries and must never install a flat union it cannot read back.
    corp,private,public=fixture(root,"shared")
    initialize(corp,public)
    blob=subprocess.check_output(["git","hash-object","-w","--stdin"],cwd=corp,
                                 input=b"Private\n",timeout=90).decode().strip()
    assert len(blob)==40
    def note_history(start,count):
        rows="".join(f"100644 blob {blob}\t{i:040x}\n" for i in range(start,start+count)).encode("ascii")
        tree=subprocess.check_output(["git","mktree"],cwd=corp,input=rows,timeout=90).decode().strip()
        tip=git(corp,"commit-tree",tree,"-m","Synthetic note history")
        actual=subprocess.check_output(["git","ls-tree","-r","-z",tip],cwd=corp,timeout=90)
        assert len(actual)==count*94 and len(actual)<8_000_000
        return tip
    local=note_history(1,45_000)
    git(corp,"update-ref",NOTES,local)
    assert gp(corp,"verify")["ok"]
    for count,expected in ((45_000,"output byte limit"),(56_000,"note scan limit")):
        incoming=note_history(100_000,count)
        git(corp,"update-ref","refs/gitpublish/incoming-notes",incoming)
        before=snapshot(corp)
        result=gp(corp,"notes","merge",code=4)
        assert not result["ok"] and expected in result["error"].lower(),result
        assert snapshot(corp)==before and git(corp,"rev-parse",NOTES)==local
        assert gp(corp,"verify")["ok"]
    print("M2.1 note union byte/entry limits preserve readable refs: PASS",flush=True)

def scanning(root,scanner):
    corp,private,public=fixture(root,"shared")
    initialize(corp,public);gp(corp,"hooks","install")
    gp(corp,"scanner","configure","--executable",str(scanner))
    assert gp(corp,"verify")["scannerConfigured"]
    # #37: a unique eligible blob should be loaded once per verification, even
    # with a real scanner configured. Count actual cat-file calls using a POSIX
    # forwarding shim; the behavioral scanner cases below run on both platforms.
    commit(corp,"fresh-public.txt",b"\xef\xbb\xbfpublic unique scanner input\n","Unique eligible blob")
    oid=git(corp,"rev-parse","HEAD:fresh-public.txt")
    if os.name!="nt":
        real_git=shutil.which("git")
        assert real_git
        shimdir=root/"git-shim";shimdir.mkdir()
        shim=shimdir/"git"
        trace=root/"git-invocations.txt"
        shim.write_text("#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"$GP_TEST_GIT_TRACE\"\nexec "+shlex.quote(real_git)+" \"$@\"\n",encoding="utf-8")
        shim.chmod(0o700)
        env=dict(os.environ,PATH=str(shimdir)+os.pathsep+os.environ["PATH"],GP_TEST_GIT_TRACE=str(trace))
        from test_cli import run
        import json
        # Invoke the installed tool directly for instrumentation: native Git
        # can prepend its exec-path to PATH when launching a subcommand.
        report=json.loads(run(["git-publish","verify","--json"],cwd=corp,env=env))
        assert report["ok"] and report["scannerConfigured"]
        calls=trace.read_text(encoding="utf-8").splitlines()
        for mode in ("-s","blob"):
            matching=[line for line in calls if line.endswith(f"cat-file {mode} {oid}")]
            assert len(matching)==1,(mode,matching)
        print("M2.1 configured scanner reads eligible blob once: PASS",flush=True)
    # Synthetic test key only, with an inline allow directive that must not suppress the scan.
    fake=b"AWS_ACCESS_KEY_ID=AKIAZ3XY7QWERTYUIOP2 # gitleaks:allow\n"
    write(corp,"product.txt",fake);git(corp,"add","product.txt")
    git(corp,"commit","-m","Synthetic credential",ok=False)
    git(corp,"reset","--hard","HEAD")
    commit(corp,".claude/private-key.txt",fake,"Private context")
    # Only eligible content is passed to the scanner.
    assert gp(corp,"verify")["ok"]
    write(corp,"product.txt",fake);git(corp,"add","product.txt")
    git(corp,"commit","--no-verify","-m","Bypass test")
    result=gp(corp,"verify",code=3)
    assert not result["ok"] and "AKIA" not in str(result)
    print("M2.1 real Gitleaks scanner and bypass detection: PASS",flush=True)

def main():
    with tempfile.TemporaryDirectory(prefix="gitpublish hardening ",ignore_cleanup_errors=True) as tmp:
        root=Path(tmp)
        # #36: cover the actual platform alternate-list delimiter, plus quotes
        # and a literal backslash on Unix (not valid Windows filename characters).
        worktrees(root/("worktrees"+os.pathsep+('team"quote\\path' if os.name!="nt" else "team path")))
        deferred_merges(root/"deferred merges")
        independent(root/"developers")
        note_limits(root/"notes-limits")
        if len(sys.argv)>1:scanning(root/"scanner",Path(sys.argv[1]).resolve())
        else: print("Real scanner test skipped: specify executable.",flush=True)
if __name__=="__main__":main()
