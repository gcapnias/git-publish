"""TC14–TC16: canonical ancestry, private-only Git Notes and pre-sync verification."""
from pathlib import Path
import json
from lab import Lab, PRIVATE, PRODUCT, check
from sync_experiment import projected
from ancestry_experiment import (NOTES, note_map, mark_private, install_classification_hooks,
    parents, delta_paths, public_graph, verify_range, fetch_public, merge_public,
    canonical_commit_from_staged, verified_push)

def setup(root):
    lab=Lab(root).setup(shared=True)
    # The private bootstrap commit is already present; annotate it without changing its ID.
    mark_private(lab,lab.private)
    install_classification_hooks(lab)
    return lab

def preserved(lab):
    check(projected(lab.tree(lab.private))==lab.tree(lab.public),"Public project trees differ")
    lab.public_history_safe()

def blocked(fn,reason):
    try: fn()
    except AssertionError as e: check(reason in str(e),f"Unexpected refusal: {e}")
    else: raise AssertionError("Expected refusal: "+reason)

def tc14(root):
    l=setup(root/"canonical")
    baseline=l.initial_public
    private_initial=l.head(l.private)
    l.write(l.private,"docs/adr/001.md",b"PRIVATE_SENTINEL private update\n")
    secret=l.commit(l.private,"PRIVATE_SENTINEL private edit")
    # Author the next canonical public object using changes staged in the private workspace.
    l.write(l.private,"src/Service.cs",b"// canonical corporate product\n")
    l.write(l.private,"src/Added.cs",b"// newly staged product file\n")
    l.git(l.private,"add","src/Service.cs","src/Added.cs")
    o1=canonical_commit_from_staged(l,"Implement public product edit")
    check(l.text(l.private,"rev-parse",o1)==l.head(l.public)==o1,"Public object not identically shared")
    check(l.git(l.private,"cat-file","commit",o1).stdout==l.git(l.public,"cat-file","commit",o1).stdout,"Commit object bytes differ")
    check(l.ancestor(l.private,secret,l.head(l.private)),"Private ancestry lost")
    check(not l.ancestor(l.public,o1,l.initial_public),"Public commit did not advance")
    check(l.text(l.private,"merge-base","HEAD",o1)==o1,"No shared public merge base")
    verified_push(l,baseline); preserved(l)
    check(l.tip(l.origin)==o1 and l.tip(l.remote_private)==l.head(l.private),"Wrong remote tips")
    # Client commits after the canonical public change. Native merge-base tracks last public integration.
    l.git(l.client,"pull","--ff-only")
    l.write(l.client,"src/Controller.cs",b"// client canonical contribution\n")
    o2=l.commit(l.client,"Client commit"); l.git(l.client,"push"); l.pull_public()
    fetched=fetch_public(l)
    check(fetched==o2 and l.text(l.private,"merge-base","HEAD",o2)==o1,"Incorrect previous public ancestor")
    merge_public(l,o2)
    check(l.text(l.private,"merge-base","HEAD",o2)==o2,"Incoming public object not integrated")
    check(l.git(l.private,"cat-file","commit",o2).stdout==l.git(l.public,"cat-file","commit",o2).stdout,"Incoming commit rewritten")
    verified_push(l,baseline); preserved(l)
    check(l.tree(l.private)["docs/adr/001.md"]==b"PRIVATE_SENTINEL private update\n","Private context overwritten")
    check(l.git(l.origin,"cat-file","-e",secret,allowed=(0,1,128)).returncode!=0,"Private commit reached origin")
    check(l.git(l.origin,"cat-file","-e",private_initial,allowed=(0,1,128)).returncode!=0,"Private bootstrap reached origin")
    # A normal public-only private-history commit still cannot be transferred unchanged.
    q=setup(root/"ordinary-private-commit")
    q.write(q.private,"src/Service.cs",b"// public delta on private parent\n")
    p=q.commit(q.private,"Public-only delta")
    check(note_map(q,q.private).get(p) is None,"Public-only delta should have no note")
    blocked(lambda:public_graph(q,q.private,p),"reserved path")
    # Native merge can conflict with pending private public-only work; no automatic resolution.
    q.write(q.client,"src/Service.cs",b"// conflicting client version\n")
    co=q.commit(q.client,"Client conflicting edit"); q.git(q.client,"push"); q.pull_public(); fetch_public(q)
    check(q.text(q.private,"merge-base","HEAD",co)==q.initial_public,"Wrong shared merge base")
    proc=q.git(q.private,"merge","--no-ff",co,"-m","Conflict fixture",allowed=(1,))
    check(proc.returncode==1 and q.git(q.private,"ls-files","-u").stdout,"Expected native merge conflict")
    check(q.head(q.private)==p and q.tip(q.origin)==co,"Conflict changed history")
    q.git(q.private,"merge","--abort")
    q.public_history_safe()
    return "Canonical public objects share exact hashes both ways; native merge-base tracks integration; normal public-only commit on private ancestry cannot be published unchanged."

def tc15(root):
    l=setup(root/"native-hooks")
    l.write(l.private,"docs/adr/001.md",b"PRIVATE_SENTINEL update\n")
    private=l.commit(l.private,"Private change")
    check(note_map(l,l.private)[private]=="Private","Private note not created")
    sha=l.head(l.private)
    l.git(l.private,"notes","--ref=gitpublish","remove",sha)
    check(l.head(l.private)==sha,"Removing note changed commit hash")
    mark_private(l,l.private,sha); check(l.head(l.private)==sha,"Adding note changed commit hash")
    l.write(l.private,"src/Service.cs",b"// public-only delta\n")
    public_delta=l.commit(l.private,"Public-only paths")
    check(public_delta not in note_map(l,l.private),"Public commit incorrectly marked")
    # Real mixed commit and protected->public rename are rejected at staged path level.
    l.write(l.private,"docs/adr/001.md",b"PRIVATE_SENTINEL mixed\n")
    l.write(l.private,"src/Controller.cs",b"// mixed public\n")
    l.git(l.private,"add","-A")
    denied=l.git(l.private,"commit","-m","Mixed commit",allowed=(1,))
    check(b"mixed public/private" in denied.stderr and l.head(l.private)==public_delta,"Mixed commit was not rejected")
    check(l.git(l.private,"diff","--cached","--name-only").stdout,"Rejected staged changes lost")
    l.git(l.private,"restore","--staged","--worktree","--","docs/adr/001.md","src/Controller.cs")
    l.git(l.private,"mv","docs/adr/001.md","docs/disclosed.md")
    denied=l.git(l.private,"commit","-m","Protected path transition",allowed=(1,))
    check(b"mixed public/private" in denied.stderr and l.head(l.private)==public_delta,"Cross-boundary rename not rejected")
    l.git(l.private,"restore","--staged","--worktree","--","docs/adr/001.md","docs/disclosed.md")
    l.push_private(); l.git(l.private,"push","private",NOTES+":"+NOTES)
    bob=l.root/"bob-private"
    l.git(None,"clone","--no-local",l.remote_private,bob)
    check(note_map(l,bob)=={},"Normal clone unexpectedly carried notes")
    l.git(bob,"fetch","origin",NOTES+":"+NOTES)
    check(note_map(l,bob)[private]=="Private","Explicit private notes fetch failed")
    check(public_delta not in note_map(l,bob),"Unmarked public delta changed")
    check(l.git(l.origin,"show-ref","--verify","--quiet",NOTES,allowed=(0,1)).returncode==1,"Private note ref reached origin")
    l.public_history_safe()
    # Two independent note writers must not overwrite each other's metadata.
    r=setup(root/"concurrent-notes")
    r.git(r.private,"push","private",NOTES+":"+NOTES)
    for name in ("One","Two"):
        r.write(r.private,"docs/adr/"+name+".md",b"PRIVATE_SENTINEL note merge fixture\n")
        oid=r.commit(r.private,"Private "+name)
        r.git(r.private,"notes","--ref=gitpublish","remove",oid)
        if name=="One": one=oid
        else: two=oid
    r.push_private()
    r.git(r.private,"push","private",NOTES+":"+NOTES)
    a=r.root/"note-alice"; b=r.root/"note-bob"
    for repo in (a,b):
        r.git(None,"clone","--no-local",r.remote_private,repo)
        r.settings(repo,"note-writer")
        r.git(repo,"fetch","origin",NOTES+":"+NOTES)
    mark_private(r,a,one); mark_private(r,b,two)
    r.git(a,"push","origin",NOTES+":"+NOTES)
    rejected=r.git(b,"push","origin",NOTES+":"+NOTES,allowed=(1,))
    check(rejected.returncode==1,"Competing notes update unexpectedly overwrote")
    r.git(b,"fetch","origin",NOTES+":refs/notes/gitpublish-incoming")
    r.git(b,"notes","--ref=gitpublish","merge","refs/notes/gitpublish-incoming")
    r.git(b,"push","origin",NOTES+":"+NOTES)
    r.git(a,"fetch","origin",NOTES+":refs/notes/gitpublish-incoming")
    r.git(a,"notes","--ref=gitpublish","merge","refs/notes/gitpublish-incoming")
    check(note_map(r,a)[one]==note_map(r,a)[two]=="Private","Concurrent note lost")
    r.public_history_safe()
    return "Actual hooks classify private-only changes, leave public-only deltas unmarked, reject mixed commits/renames; notes preserve SHA, explicit fetch shares metadata and disjoint concurrent notes merge."

def errors(result):
    return [e["error"] for e in result["errors"]]

def tc16(root):
    l=setup(root/"valid-and-repair")
    base=l.head(l.private)
    l.write(l.private,"docs/adr/001.md",b"PRIVATE_SENTINEL missing note\n")
    missing=l.commit(l.private,"Private commit")
    # Deliberately lost note (or stale clone) must block sync even though public tip has no change.
    l.git(l.private,"notes","--ref=gitpublish","remove",missing)
    before=(l.tip(l.remote_private),l.tip(l.origin))
    result=verify_range(l,base,l.head(l.public))
    check(errors(result)==["MISSING_PRIVATE_NOTE"],"Missing note not detected")
    blocked(lambda:verified_push(l,base),"MISSING_PRIVATE_NOTE")
    check(before==(l.tip(l.remote_private),l.tip(l.origin)),"Blocked verification pushed data")
    check(verify_range(l,base,l.head(l.public),fix_missing=True)["ok"],"Verified repair failed")
    check(note_map(l,l.private)[missing]=="Private" and l.head(l.private)==missing,"Repair changed commit")
    verified_push(l,base); preserved(l)
    # Proper canonical changes can then pass the same mandatory gate.
    l.write(l.private,"src/Extra.cs",b"// verified canonical edit\n")
    l.git(l.private,"add","src/Extra.cs")
    o=canonical_commit_from_staged(l,"Canonical verified edit")
    verified_push(l,base); check(l.tip(l.origin)==o,"Verified public publication failed")
    for mode in ("mixed","incorrect-note","unreconciled-delta","private-merge","historical-excluded","mixed-and-missing"):
        q=setup(root/mode); b=q.head(q.private); before=(q.tip(q.remote_private),q.tip(q.origin))
        if mode=="mixed-and-missing":
            q.write(q.private,"docs/adr/001.md",b"PRIVATE_SENTINEL missing note with mixed commit\n")
            lost=q.commit(q.private,"Private missing note")
            q.git(q.private,"notes","--ref=gitpublish","remove",lost)
            q.write(q.private,"src/Service.cs",b"// mixed\n")
            q.write(q.private,"docs/adr/001.md",b"PRIVATE_SENTINEL mixed\n")
            q.git(q.private,"add","-A"); q.git(q.private,"commit","--no-verify","-m","Mixed bypass")
            expected="MIXED_COMMIT"
            result=verify_range(q,b,q.head(q.public),fix_missing=True)
            check("MISSING_PRIVATE_NOTE" in errors(result) and lost not in note_map(q,q.private),"Repair ran despite other errors")
        elif mode=="mixed":
            q.write(q.private,"src/Service.cs",b"// mixed\n")
            q.write(q.private,"docs/adr/001.md",b"PRIVATE_SENTINEL mixed\n")
            q.git(q.private,"add","-A")
            q.git(q.private,"commit","--no-verify","-m","Bypass mixed hook")
            expected="MIXED_COMMIT"
        elif mode=="incorrect-note":
            q.write(q.private,"src/Service.cs",b"// public with erroneous private note\n")
            p=q.commit(q.private,"Public delta"); mark_private(q,q.private,p)
            expected="PUBLIC_DELTA_WITH_PRIVATE_NOTE"
        elif mode=="unreconciled-delta":
            q.write(q.private,"src/Service.cs",b"// pending public-only delta\n")
            q.commit(q.private,"Unmarked public delta")
            check(verify_range(q,b,q.head(q.public))["ok"],"Valid public-only delta misclassified")
            blocked(lambda:verified_push(q,b),"Product content not reconciled")
            check(before==(q.tip(q.remote_private),q.tip(q.origin)),"Unreconciled delta published")
            q.public_history_safe(); continue
        elif mode=="private-merge":
            q.git(q.private,"switch","-c","private-feature")
            q.write(q.private,"docs/adr/001.md",b"PRIVATE_SENTINEL feature\n")
            q.commit(q.private,"Private feature"); q.git(q.private,"switch","main")
            q.git(q.private,"merge","--no-ff","private-feature","-m","Private branch merge")
            mark_private(q,q.private)
            expected="UNSUPPORTED_MERGE"
        else:
            # Synthetic candidate with protected path removed later; current public tree looks clean.
            q.write(q.public,"docs/adr/hidden.md",b"PRIVATE_SENTINEL temporary forbidden file\n")
            q.commit(q.public,"Unsafe candidate history")
            (q.public/"docs/adr/hidden.md").unlink()
            q.commit(q.public,"Remove forbidden file")
            blocked(lambda:public_graph(q,q.public,q.head(q.public)),"reserved path")
            blocked(lambda:verified_push(q,b),"reserved path")
            check(before==(q.tip(q.remote_private),q.tip(q.origin)),"Unsafe history published")
            continue
        result=verify_range(q,b,q.head(q.public),fix_missing=True)
        check(expected in errors(result),"Wrong validation result")
        blocked(lambda:verified_push(q,b),expected)
        check(before==(q.tip(q.remote_private),q.tip(q.origin)),"Invalid classification pushed changes")
        q.public_history_safe()
    # Persist a representative machine-readable verification result as evidence.
    (l.root/"verification.json").write_text(json.dumps(verify_range(l,base,l.head(l.public)),indent=2)+"\n",encoding="utf-8")
    return "Mandatory pre-push gate blocks missing/incorrect notes, mixed commits, unsupported merges, unreconciled public deltas and historically excluded files; only unambiguous missing private notes repaired."

CASES_D={"TC14":tc14,"TC15":tc15,"TC16":tc16}
