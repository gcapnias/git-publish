"""PR #1 Copilot findings: disposable regression cases (issues #2–#7)."""
from lab import Lab, check
from cases_gate_d import blocked, setup
from cases_gate_f import initialized
from recovery_experiment import prepare, resume, Interrupted
from sync_experiment import reconcile
from workflow_experiment import route_committed, prepare_publication, resume_publication
from lifecycle_experiment import prepare_release, resume_release
from shared_state_experiment import SharedState
from ancestry_experiment import canonical_commit_from_staged

def snapshot(l):
    return (l.head(l.private),l.head(l.public),l.checkpoint(),
            l.text(l.origin,"show-ref"),l.text(l.remote_private,"show-ref"),
            tuple(l.git(repo,"ls-files","--stage","-z").stdout for repo in (l.private,l.public)))

def ignore(l,repo,path):
    info=repo/".git/info/exclude"
    with info.open("a",encoding="utf-8") as f: f.write("\n/"+path+"\n")

def refused(l,operation,reason,journal=None):
    before=snapshot(l)
    data=journal.read_bytes() if journal else None
    blocked(operation,reason)
    check(snapshot(l)==before,"Refusal changed heads, checkpoint, index or remote refs")
    if journal: check(journal.read_bytes()==data,"Refusal changed journal")

def tc25(root):
    # Gate C: both sides are preflighted before either changes.
    l=Lab(root/"gate-c").setup()
    l.write(l.private,"src/New.cs",b"// exported\n");l.commit(l.private,"New product")
    l.write(l.client,"src/Client.cs",b"// incoming\n");l.commit(l.client,"Client update")
    l.git(l.client,"push");l.pull_public()
    j=l.root/"sync.json";prepare(l,j)
    path="src/New.cs"
    ignore(l,l.public,path);l.write(l.public,path,b"ignored local contents\n")
    check(l.clean(l.public),"Fixture is not ignored")
    refused(l,lambda:resume(l,j),"Unexpected destination path",j)
    check((l.public/path).read_bytes()==b"ignored local contents\n","Ignored file overwritten")
    check(not (l.private/"src/Client.cs").exists(),"Private side changed before public refusal")
    # Gate F: planned canonical destination appears after release preparation.
    l=initialized(root/"gate-f");s=SharedState.bootstrap(l,l.root/"state")
    l.write(l.private,path,b"// exported\n");l.commit(l.private,"New product")
    check(s.claim("release","Alice"),"Claim failed")
    j=l.root/"release.json";prepare_release(l,s,"release","Alice",j,"Release")
    ignore(l,l.public,path);l.write(l.public,path,b"ignored local contents\n")
    check(l.clean(l.public),"Fixture is not ignored")
    refused(l,lambda:resume_release(l,s,"release","Alice",j),"Unexpected destination path",j)
    check((l.public/path).read_bytes()==b"ignored local contents\n","Ignored file overwritten")
    check(s.refresh()["status"]=="busy","Claim lost")
    return "Issue #2: ignored files introduced after Gate C/F preparation preserved; no partial apply."

def tc26(root):
    for kind in ("dangling","parent"):
        l=setup(root/kind);base=l.head(l.private)
        path="src/Trap.cs" if kind=="dangling" else "new-dir/Trap.cs"
        l.write(l.private,path,b"// product\n");l.commit(l.private,"New product")
        outside=l.root/"outside";outside.mkdir()
        target=outside/"Trap.cs"
        if kind=="dangling":
            ignore(l,l.public,path)
            (l.public/path).symlink_to(target)
        else:
            target.write_bytes(b"untouched outside\n")
            ignore(l,l.public,"new-dir")
            (l.public/"new-dir").symlink_to(outside,target_is_directory=True)
        check(l.clean(l.public),"Fixture is not ignored")
        refused(l,lambda:route_committed(l,base,"Release"),"Unexpected destination")
        if kind=="dangling":check(not target.exists(),"Dangling symlink wrote outside checkout")
        else:check(target.read_bytes()==b"untouched outside\n","Symlink parent overwrote outside file")
    return "Issue #3: ignored dangling destination and symlinked parent both refuse before writing."

def tc27(root):
    l=setup(root/"branch-pair");s=SharedState.bootstrap(l,l.root/"state")
    l.write(l.private,"src/Release.cs",b"// release\n");l.git(l.private,"add","-A")
    canonical_commit_from_staged(l,"Release")
    check(s.claim("release","Alice"),"Claim failed")
    j=l.root/"publication.json";prepare_publication(l,s,"release","Alice",j)
    # Both alternate local and remote pairs have identical tips to the saved pair.
    for repo,remote,tip in ((l.private,"private",l.tip(l.remote_private)),(l.public,"origin",l.tip(l.origin))):
        l.git(repo,"switch","-c","other")
        l.git(repo,"push",remote,tip+":refs/heads/other")
    l.private_branch=l.public_branch="other"
    refused(l,lambda:resume_publication(l,s,"release","Alice",j),"Journal branch pairing mismatch",j)
    check(s.refresh()["status"]=="busy","Claim lost")
    l.private_branch=l.public_branch="main"
    l.select_pair()
    check(resume_publication(l,s,"release","Alice",j)["completed"],"Original pairing could not resume")
    return "Issue #4: identical-SHA alternate pairing refused; original pair resumes."

def tc28(root):
    l=initialized(root/"two-releases");s=SharedState.bootstrap(l,l.root/"state")
    receipts=[]
    for i in (1,2):
        op=f"release-{i}"; j=l.root/(op+".json")
        l.write(l.private,f"src/Release{i}.cs",f"// release {i}\n".encode());l.commit(l.private,"Product update")
        check(s.claim(op,"Alice"),"Claim failed")
        prepare_release(l,s,op,"Alice",j,f"Release {i}")
        check(resume_release(l,s,op,"Alice",j)["completed"],"Release incomplete")
        publication=j.with_name(j.name+".publication.json")
        # Do not stop at an implementation-specific filename before attempting
        # the second release; the old implementation fails on its reused owner.
        if publication.is_file(): receipts.append((publication,publication.read_bytes()))
    check(len(receipts)==2,"Two independent publication receipts not found")
    check(all(p.read_bytes()==data for p,data in receipts),"Earlier receipt overwritten")
    check(s.refresh()["status"]=="idle","Second claim not completed")
    check(l.tip(l.origin)==l.head(l.public),"Second release not published")
    l.public_history_safe()
    return "Issue #5: two independent release journals and publication receipts in one directory."

def tc29(root):
    l=initialized(root/"message");s=SharedState.bootstrap(l,l.root/"state")
    l.write(l.private,"src/Release.cs",b"// release\n");l.commit(l.private,"Product update")
    check(s.claim("release","Alice"),"Claim failed")
    j=l.root/"release.json"; message="Release v1\n\nDetails"
    prepare_release(l,s,"release","Alice",j,message)
    try:resume_release(l,s,"release","Alice",j,fail_at="after-canonical-commit")
    except Interrupted:pass
    else:raise AssertionError("Missing canonical interruption")
    canonical=l.head(l.public)
    l.git(l.public,"commit","--amend","-m","Release v1\n\nWrong details")
    refused(l,lambda:resume_release(l,s,"release","Alice",j),"Unexpected unrecorded commit message",j)
    l.git(l.public,"reset","--hard",canonical) # disposable negative fixture only
    check(resume_release(l,s,"release","Alice",j)["completed"],"Multiline recovery failed")
    check(l.tip(l.origin)==canonical,"Canonical object was recreated")
    check(l.git(l.public,"cat-file","commit",canonical).stdout.split(b"\n\n",1)[1].rstrip(b"\n")==message.encode(),"Message differs")
    return "Issue #6: full multiline message validated; wrong body refused; exact canonical SHA preserved."

def tc30(root):
    for direction in ("outbound","inbound"):
        l=Lab(root/direction).setup()
        repo=l.private if direction=="outbound" else l.client
        path="docs/usage.md"
        (repo/path).unlink()
        l.write(repo,path+"/index.md",b"Nested guide\n")
        l.commit(repo,"Replace tracked file with directory")
        if direction=="inbound":l.git(l.client,"push");l.pull_public()
        reconcile(l)
        for dest in (l.private,l.public):
            tree=l.tree(dest)
            check(path not in tree and tree[path+"/index.md"]==b"Nested guide\n","File-to-directory transition lost content")
        l.public_history_safe()
    return "Issue #7: tracked file-to-directory transitions work in both directions."

CASES_REVIEW={"TC25":tc25,"TC26":tc26,"TC27":tc27,"TC28":tc28,"TC29":tc29,"TC30":tc30}
