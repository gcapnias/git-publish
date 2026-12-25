"""M3 acceptance: disposable separate object stores, canonical IDs, import/release and refusal."""
import hashlib
import json
import os
import subprocess
import tempfile
import sys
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

def fast_history(repo,count,large=False):
    """Build bounded lab histories in one Git process, not 999 native commits."""
    baseline=ref(repo)
    script=bytearray()
    for i in range(count):
        message=f"Budget fixture {i}".encode()
        script.extend(b"commit refs/heads/main\ncommitter Budget Test <test@example.invalid> 1700000000 +0000\n")
        script.extend(f"data {len(message)}\n".encode()+message+b"\n")
        if i==0:
            script.extend(f"from {baseline}\n".encode())
        if large:
            if i==0:
                script.extend(b"M 100644 inline data/f00000.txt\ndata 5\ntext\n\n")
                # All 10,000 files use one known-safe blob; only tree-entry totals matter.
                blob=subprocess.check_output(["git","hash-object","-w","--stdin"],cwd=repo,input=b"text\n",timeout=30).strip()
                for n in range(1,10000):
                    script.extend(b"M 100644 "+blob+f" data/f{n:05d}.txt\n".encode())
        else:
            data=f"budget revision {i}\n".encode()
            script.extend(b"M 100644 inline product.txt\n"+f"data {len(data)}\n".encode()+data+b"\n")
        script.extend(b"\n")
    result=subprocess.run(["git","fast-import","--quiet"],cwd=repo,input=script,capture_output=True,timeout=90)
    assert result.returncode==0,result.stderr.decode(errors="replace")
    assert git(repo,"rev-list","--count",baseline+"..HEAD")==str(count)

def unchanged_rejection(corp,private,public,action,expected,code=4,*extra):
    before=immutable(corp,private,public)
    result=gp(corp,action,"--dry-run",*extra,code=code)
    assert expected in result["error"],result
    assert immutable(corp,private,public)==before
    assert not (corp/".git/gitpublish/sync.pending.json").exists()

def budgets(root):
    root.mkdir()
    corp,private,public=fixture(root/"commit-limit","shared")
    initialize(corp,public)
    fast_history(corp,999)
    git(corp,"reset","--hard","HEAD")
    unchanged_rejection(corp,private,public,"release","Projected corporate commit scan limit")
    before=immutable(corp,private,public)
    rejected=gp(corp,"release","--approve","stale-budget-plan",code=4)
    assert "Projected corporate commit scan limit" in rejected["error"]
    assert immutable(corp,private,public)==before
    assert not (corp/".git/gitpublish/sync.pending.json").exists()
    # The incoming history is under its own 1,000-commit ceiling; the projected
    # union with the corporate change and integration would be 1,001.
    corp,private,public=fixture(root/"import-limit","shared")
    initialize(corp,public)
    commit(corp,"local.txt",b"local\n","Corporate change")
    fast_history(public,999)
    unchanged_rejection(corp,private,public,"import","Projected corporate commit scan limit")
    # 24 x 10,001 entries (plus the shared public root) fit the public limit,
    # but the private integration's tree would exceed the corporate entry budget.
    corp,private,public=fixture(root/"tree-limit","shared")
    initialize(corp,public)
    fast_history(public,24,large=True)
    unchanged_rejection(corp,private,public,"import","Projected corporate tree inspection limit")
    print("M3 projected commit and tree limits: PASS",flush=True)

def byte_limits(root):
    root.mkdir()
    # Construct an actual independently readable public tree just below the
    # runner's 8 MB output ceiling. The private-only policy and context cause
    # the projected integration tree to exceed it, despite a small entry count.
    corp,private,public=fixture(root/"tree-bytes","shared")
    initialize(corp,public)
    base=ref(public)
    blob=git(public,"rev-parse","HEAD:product.txt")
    old_tree=subprocess.check_output(["git","ls-tree","-r","-z",base],cwd=public,timeout=90)
    prefix=["界"*70]*4  # multibyte path components; no checkout of this tree
    count=8000
    limit=8_000_000
    budget=limit-len(old_tree)-20
    record_bytes,remainder=divmod(budget,count)
    overhead=len(f"100644 blob {blob}\t".encode())+1
    filename_bytes=record_bytes-overhead-len(("/".join(prefix)+"/").encode())
    assert 6<=filename_bytes<254
    def mktree(repo,rows):
        return subprocess.check_output(["git","mktree","-z"],cwd=repo,input=rows,timeout=90).decode().strip()
    rows=b"".join(f"100644 blob {blob}\tf{n:05d}{'x'*(filename_bytes-6+(n<remainder))}\0".encode()
                  for n in range(count))
    tree=mktree(public,rows)
    for part in reversed(prefix[1:]):
        tree=mktree(public,f"040000 tree {tree}\t{part}\0".encode())
    tree=mktree(public,old_tree+f"040000 tree {tree}\t{prefix[0]}\0".encode())
    # Bare fixtures intentionally have no user identity. Supply a synthetic
    # identity for this plumbing command without modifying runner-global config.
    upstream=git(public,"-c","user.name=GitPublish Fixture","-c","user.email=fixture@example.invalid",
                 "-c","author.name=GitPublish Fixture","-c","author.email=fixture@example.invalid",
                 "-c","committer.name=GitPublish Fixture","-c","committer.email=fixture@example.invalid",
                 "commit-tree",tree,"-p",base,"--no-gpg-sign","-m","Large public tree fixture")
    git(public,"update-ref","refs/heads/main",upstream,base)
    actual=subprocess.check_output(["git","ls-tree","-r","-z",upstream],cwd=public,timeout=90)
    assert len(actual)==limit-20 and actual.count(b"\0")==count+1
    unchanged_rejection(corp,private,public,"import","Projected corporate tree exceeds the Git output byte limit")
    before=immutable(corp,private,public)
    result=gp(corp,"import","--approve","stale-byte-plan",code=4)
    assert "Projected corporate tree exceeds the Git output byte limit" in result["error"]
    assert immutable(corp,private,public)==before
    assert not (corp/".git/gitpublish/sync.pending.json").exists()

    # Real flat canonical note tree that is still readable, but has no room
    # for the next private integration note. Exercise both operations and
    # ensure a no-op release is not refused just for lack of note capacity.
    corp,private,public=fixture(root/"note-bytes","shared")
    initialize(corp,public)
    note_blob=subprocess.check_output(["git","hash-object","-w","--stdin"],cwd=corp,
                                      input=b"Private\n",timeout=90).decode().strip()
    oid_width=len(note_blob)
    row_bytes=len(f"100644 blob {note_blob}\t{'0'*oid_width}\0".encode())
    count=limit//row_bytes
    rows=b"".join(f"100644 blob {note_blob}\t{i:0{oid_width}x}\0".encode() for i in range(1,count+1))
    assert len(rows)<=limit<len(rows)+row_bytes
    tree=mktree(corp,rows)
    notes_tip=git(corp,"commit-tree",tree,"-m","Synthetic near-limit notes")
    git(corp,"update-ref",NOTES,notes_tip)
    assert gp(corp,"verify")["ok"]
    assert preview(corp,"release")["noChange"]
    commit(corp,"local.txt",b"Corporate development\n","Local change")
    unchanged_rejection(corp,private,public,"release","Canonical note tree exceeds the Git output byte limit")
    before=immutable(corp,private,public)
    assert "Canonical note tree exceeds the Git output byte limit" in gp(corp,"release","--approve","stale-note-plan",code=4)["error"]
    assert immutable(corp,private,public)==before
    assert not (corp/".git/gitpublish/sync.pending.json").exists()
    client=client_clone(root/"note-bytes",public)
    commit(client,"client.txt",b"Client contribution\n","Client change")
    git(client,"push","origin","main")
    unchanged_rejection(corp,private,public,"import","Canonical note tree exceeds the Git output byte limit")
    print("M3 projected UTF-8 integration tree and canonical note capacity: PASS",flush=True)

def encoding_and_receipts(root):
    corp,private,public=fixture(root,"shared")
    initialize(corp,public)
    baseline=ref(corp)
    parent=commit(corp,"local.txt",b"new product\n","Corporate change")
    config,env=isolated_global(root)
    global_setting(config,"i18n.commitEncoding","ISO-8859-1")
    global_setting(config,"i18n.logOutputEncoding","ISO-8859-1")
    saved_config=config.read_bytes()
    assert run(["git","config","--get","i18n.commitEncoding"],cwd=corp,env=env).strip()=="ISO-8859-1"
    message="Έκδοση 1 — café"
    plan=gp_env(corp,env,"release","--dry-run","--message",message)
    released=gp_env(corp,env,"release","--approve",plan["planId"],"--message",message)
    assert released["applied"]
    canonical=released["canonicalCommit"]
    integration=released["integrationCommit"]
    for repo in [corp,paired(corp)]:
        raw=subprocess.check_output(["git","cat-file","commit",canonical],cwd=repo,env=env,timeout=30)
        headers,body=raw.split(b"\n\n",1)
        assert b"\nencoding " not in headers and body==message.encode("utf-8")+b"\n"
        displayed=subprocess.check_output(["git","show","-s","--encoding=UTF-8","--format=%B",canonical],
                                          cwd=repo,env=env,timeout=30)
        assert displayed.decode("utf-8").rstrip("\n")==message
    for oid in [integration,git(corp,"rev-parse",NOTES)]:
        raw=subprocess.check_output(["git","cat-file","commit",oid],cwd=corp,env=env,timeout=30)
        assert b"\nencoding " not in raw.split(b"\n\n",1)[0]
    assert config.read_bytes()==saved_config
    assert gp_env(corp,env,"verify")["ok"]
    manual_public_push(corp)
    clean_plan=preview(corp,"release")
    state=corp/".git/gitpublish/sync.json"
    original=state.read_bytes()
    original_note=git(corp,"rev-parse",NOTES)
    def reject_receipt(oid):
        before=immutable(corp,private,public)
        checkpoint=state.read_bytes()
        result=gp(corp,"verify",code=4)
        findings=[f for f in result["commits"] if f["commit"]==oid]
        assert len(findings)==1 and findings[0]["classification"]=="unsupported-integration",result
        assert findings[0]["error"]=="unsupported-classification"
        for args in [("--dry-run",),("--approve",clean_plan["planId"])]:
            rejected=gp(corp,"release",*args,code=4)
            assert "Corporate verification failed" in rejected["error"],rejected
            assert immutable(corp,private,public)==before
            assert state.read_bytes()==checkpoint
            assert not (corp/".git/gitpublish/sync.pending.json").exists()
        assert immutable(corp,private,public)==before and state.read_bytes()==checkpoint

    # A syntactically valid but incorrect first parent must be rejected.
    damaged=json.loads(original)
    damaged["receipts"][0]["privateParent"]=baseline
    assert baseline!=parent
    try:
        state.write_text(json.dumps(damaged),encoding="utf-8")
        reject_receipt(integration)
    finally:
        state.write_bytes(original)
    assert gp(corp,"verify")["ok"]

    # Create a reachable, privately noted integration with the exact expected
    # parent order but a different tree. Only reconstruction detects this.
    wrong_tree=git(corp,"rev-parse",baseline+"^{tree}")
    assert wrong_tree!=git(corp,"rev-parse",integration+"^{tree}")
    forged=git(corp,"-c","i18n.commitEncoding=UTF-8","commit-tree",wrong_tree,
               "-p",parent,"-p",canonical,"--no-gpg-sign","-m","Synthetic invalid integration")
    assert git(corp,"rev-list","--parents","-n","1",forged).split()==[forged,parent,canonical]
    damaged=json.loads(original)
    damaged["receipts"][0]["merge"]=forged
    try:
        git(corp,"reset","--hard",forged)
        git(corp,"notes","--ref=gitpublish","add","-m","Private",forged)
        state.write_text(json.dumps(damaged),encoding="utf-8")
        reject_receipt(forged)
    finally:
        state.write_bytes(original)
        git(corp,"reset","--hard",integration)
        git(corp,"update-ref",NOTES,original_note)
    assert gp(corp,"verify")["ok"]
    print("M3 UTF-8 metadata and receipt parent/tree verification: PASS",flush=True)

def path_component_limits(root):
    # Git plumbing constructs trees without checking out names that exceed
    # filesystem limits. Boundary acceptance is tested through preview only.
    corp,private,public=fixture(root,"shared")
    initialize(corp,public)
    base=ref(public)
    blob=git(public,"rev-parse","HEAD:product.txt")
    old_tree=subprocess.check_output(["git","ls-tree","-z",base],cwd=public,timeout=90)
    def mktree(rows):
        return subprocess.check_output(["git","mktree","-z"],cwd=public,input=rows,timeout=90).decode().strip()
    def row(mode,kind,oid,name):
        return f"{mode} {kind} {oid}\t{name}\0".encode("utf-8")
    def publish(rows,parent):
        tree=mktree(rows)
        tip=git(public,"-c","user.name=GitPublish Fixture","-c","user.email=fixture@example.invalid",
                "-c","author.name=GitPublish Fixture","-c","author.email=fixture@example.invalid",
                "-c","committer.name=GitPublish Fixture","-c","committer.email=fixture@example.invalid",
                "commit-tree",tree,"-p",parent,"--no-gpg-sign","-m","Path component fixture")
        git(public,"update-ref","refs/heads/main",tip,ref(public))
        return tip
    ascii_limit="a"*255
    utf8_limit="界"*85
    assert len(ascii_limit.encode())==len(utf8_limit.encode())==255
    child=mktree(row("100644","blob",blob,"child.txt"))
    valid_rows=(old_tree+row("100644","blob",blob,ascii_limit)
                +row("100644","blob",blob,utf8_limit)
                +row("040000","tree",child,"d"*255))
    valid_tip=publish(valid_rows,base)
    plan=preview(corp,"import")
    assert plan["canApply"] and set(plan["changedPaths"])=={ascii_limit,utf8_limit,"d"*255+"/child.txt"}
    expected="Git path component exceeds the 255-byte UTF-8 limit"
    for mode,kind,oid,name in [
        ("100644","blob",blob,"b"*256),
        ("100644","blob",blob,"界"*85+"x"),
        ("040000","tree",child,"e"*256),
    ]:
        assert len(name.encode("utf-8"))==256
        publish(valid_rows+row(mode,kind,oid,name),valid_tip)
        unchanged_rejection(corp,private,public,"import",expected,3)
        before=immutable(corp,private,public)
        result=gp(corp,"import","--approve",plan["planId"],code=3)
        assert expected in result["error"],result
        assert immutable(corp,private,public)==before
        assert not (corp/".git/gitpublish/sync.pending.json").exists()
        git(public,"update-ref","refs/heads/main",valid_tip,ref(public))
    assert preview(corp,"import")["planId"]==plan["planId"]
    print("M3 UTF-8 path component limits: PASS",flush=True)

def planning_guards(root):
    root.mkdir()
    # A note may refer to a public object already fetched but not in HEAD.
    # Check all incoming ancestors, not just the tip.
    corp,private,public=fixture(root/"public-notes","shared")
    initialize(corp,public)
    client=client_clone(root/"public-notes",public)
    earlier=commit(client,"client-one.txt",b"client one\n","First incoming commit")
    tip=commit(client,"client-two.txt",b"client two\n","Second incoming commit")
    git(client,"push","origin","main")
    plan=preview(corp,"import")
    git(corp,"fetch","--no-tags","--no-write-fetch-head",str(public),"refs/heads/main")
    assert exists(corp,earlier) and exists(corp,tip)
    git(corp,"merge-base","--is-ancestor",earlier,"HEAD",ok=False)
    git(corp,"notes","--ref=gitpublish","add","-m","Private",earlier)
    assert gp(corp,"verify")["ok"]
    unchanged_rejection(corp,private,public,"import","Incoming public history carries a private note")
    before=immutable(corp,private,public)
    result=gp(corp,"import","--approve",plan["planId"],code=4)
    assert "Incoming public history carries a private note" in result["error"]
    assert immutable(corp,private,public)==before
    assert not (corp/".git/gitpublish/sync.pending.json").exists()
    git(corp,"notes","--ref=gitpublish","remove",earlier)
    assert preview(corp,"import")["canApply"]

    # Real effective global settings (outside the approved repository config)
    # must be refused without changing the user policy or writing an intent.
    corp,private,public=fixture(root/"merge-policy","shared")
    initialize(corp,public)
    commit(corp,"local.txt",b"new product\n","Local change")
    config,env=isolated_global(root/"merge-policy")
    plan=gp_env(corp,env,"release","--dry-run")
    for key,value,error in [("branch.main.mergeOptions","--squash","branch mergeOptions"),
                            ("merge.verifySignatures","true","merge.verifySignatures")]:
        global_setting(config,key,value)
        assert run(["git","config","--get",key],cwd=corp,env=env).strip()==value
        approved_config=config.read_bytes()
        before=immutable(corp,private,public)
        for args in [("--dry-run",),("--approve",plan["planId"])]:
            result=gp_env(corp,env,"release",*args,code=4)
            assert error in result["error"],result
            assert immutable(corp,private,public)==before
            assert config.read_bytes()==approved_config
            assert not (corp/".git/gitpublish/sync.pending.json").exists()
        subprocess.run(["git","config","--file",str(config),"--unset-all",key],check=True,timeout=30)
    global_setting(config,"branch.main.mergeOptions","")
    global_setting(config,"merge.verifySignatures","false")
    assert gp_env(corp,env,"release","--dry-run")["canApply"]

    # Ignore rules belong to the corporate checkout, not the public tree.
    # Exercise exact collisions, each file/directory prefix direction, and
    # a collision introduced after the user approved a clean plan.
    corp,private,public=fixture(root/"ignored-paths","shared")
    initialize(corp,public)
    with (corp/".git/info/exclude").open("ab") as f:
        f.write(b"\n/ignored/\n")
    client=client_clone(root/"ignored-paths",public)
    commit(client,"ignored/new.txt",b"public addition\n","Incoming filename")
    commit(client,"ignored/block",b"public file\n","Incoming file replaces directory")
    commit(client,"ignored/prefix/file.txt",b"public child\n","Incoming directory replaces file")
    git(client,"push","origin","main")
    write(corp,"ignored/unrelated.txt",b"local ignored data\n")
    assert git(corp,"status","--porcelain")==""
    plan=preview(corp,"import")
    expected="Projected integration would overwrite an ignored or untracked worktree path"
    for path in ["ignored/new.txt","ignored/block/child.txt","ignored/prefix"]:
        write(corp,path,b"local-only ignored data\n")
        assert git(corp,"status","--porcelain")==""
        before=immutable(corp,private,public)
        unchanged_rejection(corp,private,public,"import",expected)
        result=gp(corp,"import","--approve",plan["planId"],code=4)
        assert expected in result["error"],result
        assert immutable(corp,private,public)==before
        assert (corp/path).read_bytes()==b"local-only ignored data\n"
        assert not (corp/".git/gitpublish/sync.pending.json").exists()
        (corp/path).unlink()
        if path=="ignored/block/child.txt":
            (corp/"ignored/block").rmdir()
    result=approve(corp,"import",preview(corp,"import"))
    assert result["applied"] and gp(corp,"verify")["ok"]
    assert (corp/"ignored/unrelated.txt").read_bytes()==b"local ignored data\n"
    assert (corp/"ignored/new.txt").read_bytes()==b"public addition\n"
    print("M3 incoming note, effective merge policy and ignored path preflight: PASS",flush=True)

def scanner_cases(root,scanner):
    corp,private,public=fixture(root,"shared")
    initialize(corp,public);gp(corp,"hooks","install")
    gp(corp,"scanner","configure","--executable",str(scanner))
    assert gp(corp,"verify")["scannerConfigured"]
    # Synthetic test material only; never use live credentials.
    synthetic="AWS_ACCESS_KEY_ID=AKIAZ3XY7QWERTYUIOP2"
    token=hashlib.sha256(b"GitPublish multiline scanner regression").hexdigest()[:32]
    base=b"placeholder\n=\nplaceholder\n"
    left=b"adafruit\n=\nplaceholder\n"
    right=f"placeholder\n=\n{token}\n".encode()
    merged=f"adafruit\n=\n{token}\n".encode()
    # Prove this fixture exercises a true scanner-only merged finding: each
    # side is clean separately, while their non-overlapping merge is rejected.
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(("GITLEAKS_","GIT_"))}
    for contents,expected in [(base,0),(left,0),(right,0),(merged,19)]:
        check=subprocess.run([str(scanner),"stdin","--no-banner","--redact=100","--exit-code=19","--log-level=error","--ignore-gitleaks-allow"],
                             input=contents,cwd=root,env=env,capture_output=True,timeout=30)
        assert check.returncode==expected,("synthetic merged scanner fixture",check.returncode,expected)
    def refused(action,*args):
        before=immutable(corp,private,public)
        result=subprocess.run(["git","publish",action,"--dry-run",*args,"--json"],cwd=corp,capture_output=True,text=True,timeout=90)
        assert result.returncode==3,(action,result.returncode)
        parsed=json.loads(result.stdout)
        assert parsed["schemaVersion"]==1 and parsed["error"]=="Secret scanner rejected eligible content."
        assert not result.stderr.strip()
        for value in (synthetic,synthetic.split("=")[1],token,"adafruit-api-key","aws-access-token"):
            assert value not in result.stdout and value not in result.stderr
        assert immutable(corp,private,public)==before
        assert not (corp/".git/gitpublish/sync.pending.json").exists()
    # Exercise strict UTF-8 message inspection with a real scanner configured,
    # even when Git's inherited log output encoding is not UTF-8.
    write(corp,"product.txt",base)
    git(corp,"add","--","product.txt")
    git(corp,"-c","i18n.commitEncoding=UTF-8","commit","-m","Safe café baseline")
    config,encoding_env=isolated_global(root)
    global_setting(config,"i18n.logOutputEncoding","ISO-8859-1")
    saved_config=config.read_bytes()
    assert gp_env(corp,encoding_env,"verify")["ok"]
    assert config.read_bytes()==saved_config
    commit(corp,"merge.txt",b"one\ntwo\nthree\n","Safe merge baseline")
    refused("release","--message",synthetic)
    first=approve(corp,"release",preview(corp,"release","--message","Scanned release"),"--message","Scanned release")
    assert first["applied"];manual_public_push(corp)
    client=client_clone(root,public)
    commit(client,"merge.txt",b"CLIENT one\ntwo\nthree\n","Safe client edit")
    git(client,"push","origin","main")
    commit(corp,"merge.txt",b"one\ntwo\nCORP three\n","Safe corporate edit")
    result=approve(corp,"import",preview(corp,"import"))
    assert result["applied"] and read(corp,ref(corp),"merge.txt")=="CLIENT one\ntwo\nCORP three"
    assert gp(corp,"verify")["ok"]
    # Reconciliation itself must scan assembled text, not just each source blob.
    commit(client,"product.txt",right,"Independent public edit")
    git(client,"push","origin","main")
    commit(corp,"product.txt",left,"Independent corporate edit")
    refused("import")
    # A secret in otherwise safe incoming commit metadata is also rejected.
    commit(client,"metadata.txt",b"safe file content\n",synthetic)
    git(client,"push","origin","main")
    refused("import")
    print("M3 real Gitleaks release, metadata, clean merge and merged-only rejection: PASS",flush=True)

def main():
    with tempfile.TemporaryDirectory(prefix="gitpublish sync ",ignore_cleanup_errors=True) as temp:
        root=Path(temp);shared(root/"shared");initial(root/"empty","empty");initial(root/"unrelated","unrelated");refusals(root/"refusals")
        budgets(root/"budgets")
        byte_limits(root/"byte-limits")
        planning_guards(root/"planning-guards")
        path_component_limits(root/"path-components")
        encoding_and_receipts(root/"encoding-receipts")
        if len(sys.argv)>1:scanner_cases(root/"scanner",Path(sys.argv[1]).resolve())
        else:print("Real scanner test skipped: specify executable.",flush=True)
if __name__=="__main__":main()
