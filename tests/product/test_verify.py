"""M2 acceptance: actual installed Git subcommand, native hooks and disposable remotes."""
import json
import os
import stat
import subprocess
import tempfile
from pathlib import Path
from test_init import fixture, snapshot
from test_cli import run

def git(repo,*args,ok=True):
    p=subprocess.run(["git",*args],cwd=repo,capture_output=True,text=True,timeout=90)
    assert (p.returncode==0)==ok,(args,p.returncode,p.stdout,p.stderr)
    return p.stdout.strip()

def gp(repo,*args,code=0):
    result=json.loads(run(["git","publish",*args,"--json"],cwd=repo,code=code))
    assert type(result["schemaVersion"]) is int and result["schemaVersion"]==1,result
    return result

def write(repo,path,content):
    p=repo/path
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_bytes(content)

def reviewed_m1_regressions(root):
    corp,private,public=fixture(root,"empty")
    # BOM handling is text-only; the M2 policy fingerprint must match reviewed M1.
    policy=corp/".gitpublishignore"
    policy.write_bytes(b"\xef\xbb\xbf"+policy.read_bytes())
    git(corp,"add",".gitpublishignore");git(corp,"commit","-m","UTF-8 BOM policy")
    git(corp,"tag","main")
    plan=gp(corp,"init","--upstream",str(public),"--dry-run")
    assert plan["branch"]=="main"
    gp(corp,"init","--upstream",str(public),"--approve",plan["planId"])
    assert gp(corp,"verify")["ok"]
    for args in (("verify","--repo","--json"),("hooks","install","--repo","--json"),
                 ("notes","fetch","--repo","--repair")):
        run(["git","publish",*args],cwd=corp,code=2)
    # A replacement ref introduced after initialization must also block M2.
    oid=git(corp,"rev-parse","HEAD:product.txt")
    replacement=subprocess.check_output(["git","hash-object","-w","--stdin"],cwd=corp,input=b"replacement\n").decode().strip()
    git(corp,"replace",oid,replacement)
    before=snapshot(corp)
    result=gp(corp,"verify",code=4)
    assert "replacement refs" in result["error"].lower() and snapshot(corp)==before
    git(corp,"replace","-d",oid)
    assert gp(corp,"verify")["ok"]
    gp(corp,"init","--rollback")
    print("M2 retains reviewed M1 branch, BOM, JSON and replacement-ref safeguards: PASS",flush=True)

def main():
    with tempfile.TemporaryDirectory(prefix="gitpublish safety ",ignore_cleanup_errors=True) as tmp:
        reviewed_m1_regressions(Path(tmp)/"reviewed-m1")
        corp,private,public=fixture(Path(tmp)/"safety","shared")
        public_before=snapshot(public)
        p=gp(corp,"init","--upstream",str(public),"--dry-run")
        gp(corp,"init","--upstream",str(public),"--approve",p["planId"])
        hooks=corp/".git/hooks"
        hooks.mkdir(exist_ok=True)
        existing=hooks/"post-commit"
        existing.write_bytes(b"#!/bin/sh\n# user hook\n")
        assert not gp(corp,"hooks","install",code=4)["ok"]
        assert existing.read_bytes()==b"#!/bin/sh\n# user hook\n" and not (hooks/"pre-commit").exists()
        existing.unlink()
        # Upgrade an exact M2 v1 managed wrapper, rather than treating it as a user hook.
        legacy=hooks/"pre-commit"
        legacy.write_bytes(b'#!/bin/sh\n# GitPublish managed hook v1\nexec git publish hook pre-commit "$@"\n')
        gp(corp,"hooks","install")
        assert b"# GitPublish managed hook v2" in legacy.read_bytes()
        # #29: reinstall must repair permissions without modifying managed hook bytes.
        managed=[hooks/name for name in ("pre-commit","post-commit","pre-push","post-rewrite","pre-merge-commit","post-merge")]
        contents=[path.read_bytes() for path in managed]
        if os.name!="nt":
            for path in managed:
                path.chmod(stat.S_IMODE(path.stat().st_mode)&~(stat.S_IXUSR|stat.S_IXGRP|stat.S_IXOTH))
        gp(corp,"hooks","install")
        assert [path.read_bytes() for path in managed]==contents
        if os.name!="nt":
            assert all(path.stat().st_mode&stat.S_IXUSR for path in managed)
        assert gp(corp,"verify")["commits"]==[]
        # #31: valid JSON with missing/null required OIDs fails with the normal schema.
        state=corp/".git/gitpublish/state.json"
        original=state.read_bytes()
        try:
            for damaged in ({},dict(json.loads(original),privateHead=None)):
                state.write_text(json.dumps(damaged),encoding="utf-8")
                result=gp(corp,"verify",code=4)
                assert not result["ok"] and not result["publicationReady"],result
                assert "pairing state" in result["error"].lower(),result
        finally:
            state.write_bytes(original)
        assert gp(corp,"verify")["ok"]
        # #30: prefixes, not just whole path names, must be case-consistent.
        # Use the index directly so this regression also works on case-insensitive
        # filesystems without needing two differently cased working directories.
        baseline=git(corp,"rev-parse","HEAD")
        blob=git(corp,"rev-parse","HEAD:product.txt")
        try:
            for path in ("Foo/a.txt","foo/b.txt"):
                git(corp,"-c","core.ignoreCase=false","update-index","--add","--cacheinfo",
                    f"100644,{blob},{path}")
            result=subprocess.run(["git","commit","-m","Case collision"],cwd=corp,
                                  capture_output=True,text=True,timeout=90)
            assert result.returncode!=0 and "case-insensitive path collision" in result.stderr.lower(),result
            assert git(corp,"rev-parse","HEAD")==baseline
        finally:
            git(corp,"reset","--hard","HEAD")
        assert gp(corp,"verify")["ok"]
        write(corp,".claude/secret.txt",b"PRIVATE_SENTINEL changed\n")
        git(corp,"add",".claude");git(corp,"commit","-m","Private only")
        private_commit=git(corp,"rev-parse","HEAD")
        assert git(corp,"notes","--ref=gitpublish","show",private_commit)=="Private"
        write(corp,"product.txt",b"updated public product\n")
        git(corp,"add","product.txt");git(corp,"commit","-m","Public only")
        public_commit=git(corp,"rev-parse","HEAD")
        git(corp,"notes","--ref=gitpublish","show",public_commit,ok=False)
        r=gp(corp,"verify")
        assert r["ok"] and not r["publicationReady"] and [f["classification"] for f in r["commits"]]==["private","public"]
        # Read-only verification preserves refs, config, index and working-tree status.
        before=(snapshot(corp),(corp/".git/config").read_bytes(),(corp/".git/index").read_bytes(),git(corp,"status","--porcelain"))
        gp(corp,"verify")
        assert before==(snapshot(corp),(corp/".git/config").read_bytes(),(corp/".git/index").read_bytes(),git(corp,"status","--porcelain"))
        write(corp,"product.txt",b"next product\n")
        write(corp,".claude/secret.txt",b"PRIVATE_SENTINEL next\n")
        git(corp,"add","-A");git(corp,"commit","-m","Mixed",ok=False)
        assert git(corp,"rev-parse","HEAD")==public_commit
        # --only must use the temporary index, not classify the unrelated staged private file.
        git(corp,"commit","--only","product.txt","-m","Public only path")
        assert "secret.txt" in git(corp,"diff","--cached","--name-only")
        git(corp,"commit","-m","Remaining private")
        assert gp(corp,"verify")["ok"]
        git(corp,"mv",".claude/secret.txt","moved.txt")
        git(corp,"commit","-m","Cross boundary rename",ok=False)
        git(corp,"reset","--hard","HEAD")
        # A bypassed private commit is blocked until explicitly repaired.
        write(corp,".claude/extra.txt",b"private extra\n")
        git(corp,"add","-A");git(corp,"commit","--no-verify","-m","Bypass pre-commit")
        missing=git(corp,"rev-parse","HEAD")
        git(corp,"notes","--ref=gitpublish","remove",missing)
        assert gp(corp,"verify",code=4)["commits"][-1]["error"]=="missing-private-note"
        assert gp(corp,"verify","--repair")["repaired"]==1
        # A BOM is content in a classification note, not a removable text convention.
        note=Path(tmp)/"note.txt";note.write_bytes(b"\xef\xbb\xbfPrivate\n")
        git(corp,"notes","--ref=gitpublish","add","-f","-F",str(note),missing)
        assert gp(corp,"verify",code=4)["commits"][-1]["error"]=="inconsistent-note"
        git(corp,"notes","--ref=gitpublish","add","-f","-m","Private",missing)
        git(corp,"notes","--ref=gitpublish","add","-m","Private",public_commit)
        assert gp(corp,"verify","--repair",code=4)["repaired"]==0
        git(corp,"notes","--ref=gitpublish","remove",public_commit)
        # Native origin push cannot omit locally changed notes. Public destination untouched.
        git(corp,"push","origin","HEAD",ok=False)
        git(corp,"push",str(public),"HEAD:main",ok=False)
        assert snapshot(public)==public_before
        git(corp,"push","--atomic","origin","HEAD","refs/notes/gitpublish:refs/notes/gitpublish")
        assert git(private,"rev-parse","main")==missing
        assert git(private,"notes","--ref=gitpublish","show",missing)=="Private"
        gp(corp,"notes","fetch");gp(corp,"notes","merge")
        # Wrong/missing notes cannot turn a mixed bypass into a public commit.
        write(corp,"product.txt",b"mixed product\n");write(corp,".claude/extra.txt",b"mixed private\n")
        git(corp,"add","-A");git(corp,"commit","--no-verify","-m","Mixed bypass")
        assert gp(corp,"verify","--repair",code=4)["commits"][-1]["classification"]=="mixed"
        git(corp,"push","origin","HEAD",ok=False)
        git(corp,"reset","--hard",missing)
        write(corp,"product.txt",b"-----BEGIN PRIVATE KEY-----\nsynthetic only\n")
        git(corp,"add","product.txt");git(corp,"commit","-m","Suspicious content",ok=False)
        git(corp,"reset","--hard","HEAD")
        assert gp(corp,"init","--rollback",code=4)["error"]
        gp(corp,"hooks","uninstall");gp(corp,"hooks","uninstall")
        assert not (hooks/"pre-commit").exists()
        gp(corp,"init","--rollback")
        assert snapshot(public)==public_before
        print("M2 native hooks, notes, verification and push guard: PASS",flush=True)

if __name__=="__main__":main()
