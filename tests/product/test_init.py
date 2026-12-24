"""M1 disposable local initialization tests. No network or real repository mutation."""
import json
from pathlib import Path
import tempfile
from test_cli import ROOT, PROJECT, run, cli

def git(repo,*args):
    return run(["git",*args],cwd=repo).strip()

def commit(repo,message):
    git(repo,"add","-A")
    git(repo,"commit","-m",message)
    return git(repo,"rev-parse","HEAD")

def init_repo(repo,bare=False):
    repo.mkdir()
    git(repo,"init","--initial-branch=main",*(["--bare"] if bare else []))
    if not bare:
        git(repo,"config","user.name","GitPublish Test")
        git(repo,"config","user.email","test@example.invalid")
        git(repo,"config","core.autocrlf","false")
        git(repo,"config","commit.gpgsign","false")

def fixture(root,kind):
    root.mkdir()
    corp=root/"--corporate"; private=root/"private.git"; public=root/"public.git"; seed=root/"seed"
    init_repo(private,True); init_repo(public,True); init_repo(seed)
    (seed/"product.txt").write_bytes(b"public content\n")
    commit(seed,"Public baseline")
    if kind!="empty":
        git(seed,"push",str(public),"main")
    init_repo(corp)
    git(corp,"remote","add","origin",str(private))
    if kind=="shared":
        git(corp,"pull",str(public),"main")
    else:
        (corp/"product.txt").write_bytes(b"public content\n")
    (corp/".gitpublishignore").write_bytes(b"/.claude/\n/docs/adr/\n")
    (corp/".claude").mkdir(); (corp/".claude/secret.txt").write_bytes(b"PRIVATE_SENTINEL context\n")
    if kind=="different": (corp/"product.txt").write_bytes(b"changed product\n")
    if kind=="invalid": (corp/".gitpublishignore").write_bytes(b"**/*.txt\n")
    commit(corp,"Corporate baseline")
    git(corp,"push","-u","origin","main")
    if kind=="unsafe":
        (seed/".claude").mkdir(); (seed/".claude/old.txt").write_bytes(b"private historical path\n")
        commit(seed,"Unsafe history")
        (seed/".claude/old.txt").unlink(); commit(seed,"Remove unsafe path"); git(seed,"push",str(public),"main")
    return corp,private,public

def init_json(output):
    result=json.loads(output)
    assert type(result["schemaVersion"]) is int and result["schemaVersion"]==1, result
    return result

def invoke(corp,public,*args,code=0):
    return init_json(cli("init","--repo",str(corp),"--upstream",str(public),*args,"--json",code=code))

def snapshot(repo):
    return git(repo,"show-ref") if git(repo,"for-each-ref") else ""

def check_kind(root,kind,disposition):
    corp,private,public=fixture(root,kind)
    config=(corp/".git/config").read_bytes()
    before=(snapshot(private),snapshot(public),git(corp,"rev-parse","HEAD"))
    preview=invoke(corp,public,"--dry-run")
    assert preview["disposition"]==disposition and not preview["applied"]
    if kind=="shared":
        relative=init_json(cli("init","--repo","./--corporate","--upstream",str(public),"--dry-run","--json",cwd=root))
        assert relative==preview
    assert preview["protectedFiles"]==2
    assert (corp/".git/config").read_bytes()==config and not (corp/".git/gitpublish").exists()
    assert invoke(corp,public,"--approve","bad",code=4)["error"]
    result=invoke(corp,public,"--approve",preview["planId"])
    assert result["applied"] and result["disposition"]==disposition
    assert before==(snapshot(private),snapshot(public),git(corp,"rev-parse","HEAD"))
    assert Path(git(corp,"remote","get-url","origin")).resolve()==private.resolve()
    assert git(corp,"remote","get-url","--push","upstream")=="gitpublish-disabled://private-checkout"
    pair=corp/".git/gitpublish/public"
    assert git(pair,"remote")=="upstream"
    assert not (pair/".git/objects/info/alternates").exists()
    assert snapshot(pair) if kind!="empty" else not snapshot(pair)
    # Private commit must not even exist in the paired object database.
    import subprocess
    assert subprocess.run(["git","cat-file","-e",before[2]],cwd=pair,capture_output=True).returncode!=0
    assert invoke(corp,public,"--dry-run",code=4)["error"]
    if kind=="shared":
        git(corp,"config","user.name","Changed")
        assert init_json(cli("init","--repo",str(corp),"--rollback","--json",code=4))["error"]
        git(corp,"config","user.name","GitPublish Test")
    rolled=init_json(cli("init","--repo",str(corp),"--rollback","--json"))
    assert rolled["rolledBack"] and (corp/".git/config").read_bytes()==config
    assert not (corp/".git/gitpublish").exists() and git(corp,"remote")=="origin"
    assert before==(snapshot(private),snapshot(public),git(corp,"rev-parse","HEAD"))
    print(f"{kind}: PASS",flush=True)

def main():
    for args in (("--repo","--json"),("--upstream","--json"),("--approve","--json"),
                 ("--json","--repo"),("--json","--upstream","--bad"),
                 ("--json","--approve","-h"),("--json","--rollback","--dry-run")):
        cli("init",*args,code=2)
    with tempfile.TemporaryDirectory(prefix="gitpublish init ",ignore_cleanup_errors=True) as temp:
        root=Path(temp)
        for kind,state in (("shared","shared-baseline-candidate"),("unrelated","integration-required"),("empty","first-release-required")):
            check_kind(root/kind,kind,state)
        corp,private,public=fixture(root/"different","different")
        p=invoke(corp,public,"--dry-run",code=4)
        assert p["disposition"]=="reconciliation-required" and not p["canApply"]
        assert invoke(corp,public,"--approve",p["planId"],code=4)["error"]
        assert not (corp/".git/gitpublish").exists()
        for kind in ("invalid","unsafe"):
            corp,private,public=fixture(root/kind,kind)
            assert invoke(corp,public,"--dry-run",code=3 if kind=="invalid" else 4)["error"]
            assert not (corp/".git/gitpublish").exists()
        corp,private,public=fixture(root/"stale","shared")
        p=invoke(corp,public,"--dry-run")
        (corp/"product.txt").write_bytes(b"modified\n"); commit(corp,"Changed after preview")
        assert invoke(corp,public,"--approve",p["planId"],code=4)["error"]
        (corp/"dirty.txt").write_bytes(b"uncommitted")
        assert invoke(corp,public,"--dry-run",code=4)["error"]
        corp,private,public=fixture(root/"identity","shared")
        assert invoke(corp,private,"--dry-run",code=3)["error"]
        git(corp,"remote","set-url","--push","origin",str(public))
        assert invoke(corp,public,"--dry-run",code=3)["error"]
        print("M1 initialization cases passed.",flush=True)
if __name__=="__main__": main()
