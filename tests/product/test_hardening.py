"""M2.1 integration tests. Only disposable repositories; real Gitleaks optional via argument."""
import os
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
    commit(corp,"main.txt",b"main second\n","Public main second")
    git(corp,"merge","--no-ff","feature","-m","Clean merge")
    merge=git(corp,"rev-parse","HEAD");notes(corp,merge)
    verify=gp(corp,"verify")
    assert verify["ok"] and verify["commits"][-1]["classification"]=="private-merge"
    # Direct public push refused from a linked worktree too.
    git(work,"push",str(public),"HEAD:main",ok=False)
    assert snapshot(public)==before
    gp(work,"hooks","uninstall")
    assert hook.read_bytes()==user and not (corp/".git/hooks/pre-commit.gitpublish-user").exists()
    print("M2.1 worktrees, hook chaining, amend, rebase and clean merge: PASS",flush=True)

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

def scanning(root,scanner):
    corp,private,public=fixture(root,"shared")
    initialize(corp,public);gp(corp,"hooks","install")
    gp(corp,"scanner","configure","--executable",str(scanner))
    assert gp(corp,"verify")["scannerConfigured"]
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
        worktrees(root/"worktrees")
        independent(root/"developers")
        if len(sys.argv)>1:scanning(root/"scanner",Path(sys.argv[1]).resolve())
        else: print("Real scanner test skipped: specify executable.",flush=True)
if __name__=="__main__":main()
