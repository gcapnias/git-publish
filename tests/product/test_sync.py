"""M3 acceptance: disposable separate object stores, canonical IDs, import/release and refusal."""
import json
import os
import subprocess
import tempfile
from pathlib import Path
from test_init import fixture, snapshot
from test_cli import run
from test_verify import git, gp, write
from test_hardening import initialize, commit, notes, NOTES

def paired(corp): return corp/".git/gitpublish/public"
def ref(repo): return git(repo,"rev-parse","HEAD")
def read(repo,sha,path): return git(repo,"show",f"{sha}:{path}")
def exists(repo,sha):
    return subprocess.run(["git","cat-file","-e",sha],cwd=repo,capture_output=True,timeout=30).returncode==0
def preview(corp,action,*args):
    return gp(corp,action,"--dry-run",*args)
def approve(corp,action,plan,*args):
    return gp(corp,action,"--approve",plan["planId"],*args)
def immutable(corp,private,public):
    return (snapshot(corp),snapshot(private),snapshot(public),snapshot(paired(corp)),
            (corp/".git/config").read_bytes(),(corp/".git/index").read_bytes())
def isolated_global(root):
    home=root/"global-config-home"
    home.mkdir()
    config=home/".gitconfig"
    config.touch()
    # The product strips inherited GIT_* overrides; use actual global config.
    env={k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(HOME=str(home),USERPROFILE=str(home),XDG_CONFIG_HOME=str(home/"xdg"))
    return config,env

def global_setting(config,key,value):
    subprocess.run(["git","config","--file",str(config),key,value],check=True,timeout=30)

def gp_env(corp,env,*args,code=0):
    result=json.loads(run(["git","publish",*args,"--json"],cwd=corp,env=env,code=code))
    assert result["schemaVersion"]==1
    return result

def manual_public_push(corp):
    # Simulate M4's future public push only within the disposable lab.
    git(paired(corp),"push","upstream","HEAD:refs/heads/main")
def client_clone(root,public):
    client=root/"client"
    git(root,"clone","--config","core.autocrlf=false",str(public),str(client))
    git(client,"config","user.name","Client")
    git(client,"config","user.email","client@example.invalid")
    git(client,"config","commit.gpgsign","false")
    return client

def shared(root):
    corp,private,public=fixture(root,"shared")
    initialize(corp,public);gp(corp,"hooks","install")
    baseline=ref(corp);pubbase=ref(public)
    secret=commit(corp,".claude/secret.txt",b"PRIVATE_SENTINEL revised\n","Private corporate context")
    commit(corp,"product.txt",b"line one\nline two\nline three\n","Product development private ancestry")
    eligible=commit(corp,"src/feature.txt",b"nested eligible file\n","Nested product file")
    before=immutable(corp,private,public)
    p=preview(corp,"release","--message","Version one")
    assert p["changedPaths"]==["product.txt","src/feature.txt"] and not p["applied"]
    assert immutable(corp,private,public)==before
    assert gp(corp,"diff")["changedPaths"]==["product.txt","src/feature.txt"]
    gp(corp,"release","--approve","bad","--message","Version one",code=4)
    assert immutable(corp,private,public)==before
    released=approve(corp,"release",p,"--message","Version one")
    canonical=released["canonicalCommit"];integration=released["integrationCommit"]
    assert released["applied"] and released["pendingPublication"]
    assert ref(paired(corp))==canonical and ref(corp)==integration
    assert ref(public)==pubbase and ref(private)==baseline
    assert git(corp,"rev-list","--parents","-n","1",integration).split()==[integration,eligible,canonical]
    assert git(paired(corp),"rev-list","--parents","-n","1",canonical).split()==[canonical,pubbase]
    assert git(corp,"cat-file","commit",canonical)==git(paired(corp),"cat-file","commit",canonical)
    assert read(paired(corp),canonical,"product.txt")=="line one\nline two\nline three"
    assert read(paired(corp),canonical,"src/feature.txt")=="nested eligible file"
    assert read(corp,integration,".claude/secret.txt")=="PRIVATE_SENTINEL revised"
    assert not exists(paired(corp),secret) and not exists(paired(corp),eligible) and not exists(paired(corp),integration)
    protected=git(corp,"rev-parse",secret+":.claude/secret.txt")
    assert not exists(paired(corp),protected)
    notes(corp,integration);git(corp,"notes","--ref=gitpublish","show",canonical,ok=False)
    assert gp(corp,"verify")["ok"]
    assert gp(corp,"status")["publicHead"]==canonical
    state=corp/".git/gitpublish/sync.json"
    original=state.read_bytes()
    try:
        damaged=json.loads(original)
        damaged["receipts"]=[None]
        state.write_text(json.dumps(damaged),encoding="utf-8")
        gp(corp,"verify",code=4)
    finally:
        state.write_bytes(original)
    gp(corp,"release","--dry-run",code=4) # local release ahead of upstream
    git(corp,"push","--atomic","origin","HEAD",NOTES+":"+NOTES)
    assert ref(private)==integration and exists(private,canonical)
    manual_public_push(corp)
    assert ref(public)==canonical and not exists(public,secret) and not exists(public,protected) and not exists(public,eligible)
    p=preview(corp,"release");assert p["noChange"]
    assert not approve(corp,"release",p)["applied"]
    # Independent client changes and corporate changes to different lines of the same file.
    client=client_clone(root,public)
    external=commit(client,"product.txt",b"CLIENT one\nline two\nline three\n","Client contribution")
    git(client,"push","origin","main")
    local=commit(corp,"product.txt",b"line one\nline two\nCORP three\n","Corporate contribution")
    before=immutable(corp,private,public)
    gp(corp,"release","--dry-run",code=4)
    p=preview(corp,"import")
    assert p["changedPaths"]==["product.txt"] and immutable(corp,private,public)==before
    imported=approve(corp,"import",p)
    assert imported["canonicalCommit"]==external and not imported["pendingPublication"]
    assert git(corp,"rev-list","--parents","-n","1",ref(corp)).split()==[ref(corp),local,external]
    assert read(corp,ref(corp),"product.txt")=="CLIENT one\nline two\nCORP three"
    assert read(corp,ref(corp),".claude/secret.txt")=="PRIVATE_SENTINEL revised"
    assert gp(corp,"verify")["ok"] and not exists(paired(corp),local)
    # Subsequent canonical release carries both product changes, not private ancestry.
    git(corp,"mv","src/feature.txt","src/renamed.txt");git(corp,"commit","-m","Rename eligible file")
    p=preview(corp,"release","--message","Version two")
    assert p["changedPaths"]==["product.txt","src/feature.txt","src/renamed.txt"]
    second=approve(corp,"release",p,"--message","Version two")["canonicalCommit"]
    assert git(paired(corp),"rev-list","--parents","-n","1",second).split()==[second,external]
    assert read(paired(corp),second,"product.txt")=="CLIENT one\nline two\nCORP three"
    assert read(paired(corp),second,"src/renamed.txt")=="nested eligible file"
    git(paired(corp),"show",second+":src/feature.txt",ok=False)
    assert gp(corp,"verify")["ok"]
    # A missing earlier integration must not be skipped even when the latest receipt is intact.
    original=state.read_bytes()
    damaged=json.loads(original)
    assert len(damaged["receipts"])>=2
    missing="a"*len(integration)
    assert not exists(corp,missing)
    damaged["receipts"][0]["merge"]=missing
    try:
        state.write_text(json.dumps(damaged),encoding="utf-8")
        rejected=gp(corp,"verify",code=4)
        assert "Accepted integration is missing" in rejected["error"]
        gp(corp,"release","--dry-run",code=4)
    finally:
        state.write_bytes(original)
    assert gp(corp,"verify")["ok"]
    manual_public_push(corp);assert ref(public)==second and not exists(public,local) and not exists(public,protected)
    # Same-line conflict: no refs, private index or pairing state may change.
    git(client,"pull","--ff-only")
    commit(client,"product.txt",b"CLIENT conflicting\nline two\nCORP three\n","Conflicting client edit")
    git(client,"push","origin","main")
    commit(corp,"product.txt",b"CORP conflicting\nline two\nCORP three\n","Conflicting corporate edit")
    before=immutable(corp,private,public)
    gp(corp,"import","--dry-run",code=5)
    assert immutable(corp,private,public)==before
    latest=ref(corp)
    git(corp,"reset","--hard",baseline)
    gp(corp,"verify",code=4);gp(corp,"release","--dry-run",code=4)
    git(corp,"reset","--hard",latest)
    assert gp(corp,"verify")["ok"]
    print("M3 repeated canonical releases, exact IDs, native three-way import, conflict and object isolation: PASS",flush=True)

def initial(root,kind):
    corp,private,public=fixture(root,kind);initialize(corp,public);gp(corp,"hooks","install")
    if kind=="empty":
        commit(corp,"bom.txt",b"\xef\xbb\xbfBOM public text\n","Eligible UTF-8 BOM")
    before=immutable(corp,private,public)
    if kind=="empty":
        config,env=isolated_global(root)
        for key,value in {"author.name":"Corporate Author","author.email":"author@corporate.invalid",
                          "committer.name":"Corporate Committer","committer.email":"committer@corporate.invalid"}.items():
            global_setting(config,key,value)
            assert run(["git","config","--get",key],cwd=corp,env=env).strip()==value
        p=gp_env(corp,env,"release","--dry-run")
        assert p["remoteHead"] is None and immutable(corp,private,public)==before
        result=gp_env(corp,env,"release","--approve",p["planId"])
        canonical=result["canonicalCommit"]
        identity=git(paired(corp),"show","-s","--format=%an%n%ae%n%cn%n%ce",canonical)
        assert identity.splitlines()==["GitPublish","release@gitpublish.invalid","GitPublish","release@gitpublish.invalid"]
        metadata=git(paired(corp),"cat-file","commit",canonical)
        assert "corporate.invalid" not in metadata and "Corporate Author" not in metadata and "Corporate Committer" not in metadata
        assert git(paired(corp),"rev-list","--parents","-n","1",canonical)==canonical
        assert snapshot(public)==""
        blob=git(corp,"rev-parse","HEAD:bom.txt")
        assert git(paired(corp),"rev-parse",canonical+":bom.txt")==blob
        assert subprocess.check_output(["git","cat-file","blob",blob],cwd=paired(corp),timeout=30)==b"\xef\xbb\xbfBOM public text\n"
        manual_public_push(corp)
        assert ref(public)==canonical
    else:
        external=ref(public)
        p=preview(corp,"import")
        assert not p["noChange"] and immutable(corp,private,public)==before
        result=approve(corp,"import",p)
        assert result["canonicalCommit"]==external and ref(public)==external
    assert gp(corp,"verify")["ok"]
    print(f"M3 {kind} baseline adoption: PASS",flush=True)

def refusals(root):
    corp,private,public=fixture(root,"shared");initialize(corp,public);gp(corp,"hooks","install")
    before=immutable(corp,private,public)
    run(["git","publish","release","--dry-run","--repo","--json"],cwd=corp,code=2)
    run(["git","publish","release","--dry-run","--message","--json"],cwd=corp,code=2)
    unsafe=str(corp/".git")
    env=dict(os.environ,TMPDIR=unsafe,TMP=unsafe,TEMP=unsafe)
    result=json.loads(run(["git","publish","release","--dry-run","--json"],cwd=corp,code=4,env=env))
    assert "Temporary directory" in result["error"]
    assert immutable(corp,private,public)==before
    # Standard LFS keys remain compatible; their values cannot masquerade as keys.
    config,env=isolated_global(root)
    global_setting(config,"filter.lfs.clean","cat")
    global_setting(config,"filter.lfs.smudge","cat")
    global_setting(config,"filter.lfs.process","")
    gp_env(corp,env,"release","--dry-run")
    for key in ("filter.lfs.extra.smudge","filter.lfs.extra.clean","filter.lfs.extra.process"):
        global_setting(config,key,"cat")
        rejected=gp_env(corp,env,"release","--dry-run",code=4)
        assert "External filters" in rejected["error"]
        subprocess.run(["git","config","--file",str(config),"--unset-all",key],check=True,timeout=30)
    assert immutable(corp,private,public)==before
    # The same allowlist applies to the paired store, independently of corporate config.
    pair_config=paired(corp)/".git/config"
    original=pair_config.read_bytes()
    try:
        git(paired(corp),"config","filter.lfs.extra.smudge","cat")
        assert "Unexpected public configuration" in gp(corp,"release","--dry-run",code=4)["error"]
    finally:
        pair_config.write_bytes(original)
    assert immutable(corp,private,public)==before
    protected=commit(corp,"docs/adr/internal.txt",b"ordinary confidential material\n","Private context")
    commit(corp,"copy.txt",b"ordinary confidential material\n","Accidental copy")
    gp(corp,"release","--dry-run",code=4)
    git(corp,"reset","--hard",protected)
    commit(corp,"new.txt",b"new product\n","Product")
    p=preview(corp,"release")
    commit(corp,".claude/context.txt",b"private\n","Private")
    before=immutable(corp,private,public)
    gp(corp,"release","--approve",p["planId"],code=4)
    assert immutable(corp,private,public)==before
    gp(corp,"release","--dry-run","--message","PRIVATE_SENTINEL metadata",code=3)
    client=client_clone(root,public)
    commit(client,".claude/old.txt",b"historical protected file\n","Unsafe client history")
    git(client,"rm",".claude/old.txt");git(client,"commit","-m","Removed protected path")
    git(client,"push","origin","main")
    before=immutable(corp,private,public)
    gp(corp,"import","--dry-run",code=3)
    assert immutable(corp,private,public)==before
    assert not (corp/".git/gitpublish/sync.pending.json").exists()
    pending=corp/".git/gitpublish/sync.pending.json"
    pending.write_text('{"simulated":true}',encoding="utf-8")
    assert gp(corp,"status")["incomplete"]
    gp(corp,"release","--dry-run",code=6);gp(corp,"verify",code=6)
    pending.unlink()  # test-only synthetic intent, never a recovery procedure
    print("M3 stale approval, metadata, protected copy/history and interrupted intent refusal: PASS",flush=True)

def main():
    with tempfile.TemporaryDirectory(prefix="gitpublish sync ",ignore_cleanup_errors=True) as temp:
        root=Path(temp);shared(root/"shared");initial(root/"empty","empty");initial(root/"unrelated","unrelated");refusals(root/"refusals")
if __name__=="__main__":main()
