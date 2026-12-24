"""Gate B: file transitions, branch pairs, native merges and worktree modes."""
from pathlib import Path
from lab import Lab, PRIVATE, PRODUCT, check
from sync_experiment import reconcile, projected, Conflict

def paired(lab):
    check(projected(lab.tree(lab.private))==lab.tree(lab.public),"Product trees differ")
    check(lab.checkpoint()=={"private":lab.head(lab.private),"public":lab.head(lab.public),
                             "private_branch":lab.private_branch,"public_branch":lab.public_branch},"Checkpoint mismatch")

def stopped(lab, expected, exception=AssertionError):
    """Check that the rejected attempt preserves committed heads and checkpoint."""
    p,o,state=lab.head(lab.private),lab.head(lab.public),lab.checkpoint()
    indexes=[lab.git(repo,"status","--porcelain","-z").stdout for repo in (lab.private,lab.public)]
    try:
        reconcile(lab)
    except exception as exc:
        check(expected in str(exc),f"Wrong rejection: {exc}")
    else: raise AssertionError("Expected synchronization refusal")
    check((p,o,state)==(lab.head(lab.private),lab.head(lab.public),lab.checkpoint()),"Rejected plan advanced heads/state")
    check(indexes==[lab.git(repo,"status","--porcelain","-z").stdout for repo in (lab.private,lab.public)],"Rejected plan changed working state")

def move(lab, repo, source, dest):
    (repo/dest).parent.mkdir(parents=True,exist_ok=True)
    lab.git(repo,"mv",source,dest)
    lab.commit(repo,"Move test file")

def tc07(root):
    lab=Lab(root/"sequential-renames").setup()
    # Private -> public ordinary rename and native case-only rename on the current filesystem.
    move(lab,lab.private,"src/Service.cs","src/RenamedService.cs")
    reconcile(lab); paired(lab); lab.push_public(); lab.push_private()
    check("src/Service.cs" not in lab.tree(lab.public),"Stale public filename")
    check(lab.tree(lab.public)["src/RenamedService.cs"]==PRODUCT["src/Service.cs"],"Lost renamed content")
    move(lab,lab.private,"src/RenamedService.cs","src/renamedservice.cs")
    reconcile(lab); paired(lab); lab.push_public(); lab.push_private()
    check("src/RenamedService.cs" not in lab.tree(lab.public),"Stale case-only filename")
    # On a case-sensitive filesystem, a separate ignored destination
    # must not be confused with the tracked old spelling.
    l=Lab(root/"ignored-case-destination").setup()
    old="src/Service.cs"; new="src/service.cs"
    if not (l.public/new).exists():
        move(l,l.private,old,new)
        with (l.public/".git/info/exclude").open("a",encoding="utf-8") as f:
            f.write("\n/"+new+"\n")
        l.write(l.public,new,b"ignored local contents\n")
        check(l.clean(l.public),"Fixture is not ignored")
        stopped(l,"Unexpected destination path")
        check((l.public/new).read_bytes()==b"ignored local contents\n","Ignored file overwritten")
        check((l.public/old).read_bytes()==PRODUCT[old],"Tracked file changed")
    # Client rename and deletion.
    lab.git(lab.client,"pull","--ff-only")
    move(lab,lab.client,"src/renamedservice.cs","src/ClientService.cs")
    (lab.client/"tests/ServiceTests.cs").unlink(); lab.commit(lab.client,"Client deletion")
    lab.git(lab.client,"push"); lab.pull_public(); reconcile(lab); paired(lab)
    check("src/ClientService.cs" in lab.tree(lab.private) and "src/renamedservice.cs" not in lab.tree(lab.private),"Inbound rename failed")
    check("tests/ServiceTests.cs" not in lab.tree(lab.private),"Inbound deletion failed")
    # Public -> excluded: public HEAD deletion, private protected path retained.
    move(lab,lab.private,"src/ClientService.cs","archive/retired-service.cs")
    reconcile(lab); paired(lab); lab.push_public(); lab.push_private()
    check("src/ClientService.cs" not in lab.tree(lab.public),"Public path not removed")
    check(lab.tree(lab.private)["archive/retired-service.cs"]==PRODUCT["src/Service.cs"],"Private moved file lost")
    check(any("src/ClientService.cs" in lab.tree(lab.public,c) for c in lab.text(lab.public,"rev-list","HEAD").splitlines()),"Prior public history should remain")
    lab.public_history_safe()
    # Protected -> public and copies must stop; previous public history must not be changed.
    for action in ("rename","copy"):
        l=Lab(root/("protected-"+action)).setup()
        if action=="rename": move(l,l.private,"docs/adr/001.md","docs/disclosed.md")
        else:
            l.write(l.private,"docs/disclosed.md",PRIVATE["docs/adr/001.md"])
            l.commit(l.private,"PRIVATE_SENTINEL copied file")
        stopped(l,"Synthetic disclosure marker"); l.public_history_safe()
    l=Lab(root/"protected-rename-no-marker").setup()
    l.write(l.private,"docs/adr/plain.md",b"confidential lab prose without the sentinel\n")
    l.commit(l.private,"Private plain text"); reconcile(l)
    move(l,l.private,"docs/adr/plain.md","docs/disclosed-plain.md")
    stopped(l,"requires review"); l.public_history_safe()
    l=Lab(root/"public-reserved-path").setup()
    l.write(l.client,"docs/adr/client.md",b"client reserved path\n"); l.commit(l.client,"Client reserved path")
    l.git(l.client,"push"); l.pull_public(); stopped(l,"reserved path")
    check("docs/adr/client.md" not in l.tree(l.private),"Reserved path entered private")
    # Conflicting case names on separate sides must stop rather than create Windows-ambiguous output.
    l=Lab(root/"case-collision").setup()
    l.write(l.private,"src/Foo.cs",b"private product edit\n"); l.commit(l.private,"Add Foo")
    l.write(l.client,"src/foo.cs",b"client product edit\n"); l.commit(l.client,"Add foo")
    l.git(l.client,"push"); l.pull_public(); stopped(l,"Case-insensitive path collision")
    # Limitation: path-level merge does not infer rename + edit; refusal is safe.
    l=Lab(root/"rename-edit").setup()
    move(l,l.private,"src/Service.cs","src/Moved.cs")
    l.write(l.client,"src/Service.cs",b"client edited the old filename\n"); l.commit(l.client,"Client edit")
    l.git(l.client,"push"); l.pull_public(); stopped(l,"src/Service.cs",Conflict)
    return "Bidirectional rename/delete, native case-only rename and path transitions passed; rename/edit safely stops (no semantic rename merge)."

def tc08(root):
    lab=Lab(root/"switching").setup()
    p_main,o_main=lab.head(lab.private),lab.head(lab.public)
    feature=lab.branch_pair("feature/login",mode="switch")
    # Wrong branch pairing must fail before touching other branch.
    stopped(lab,"Unexpected branch")
    feature.write(feature.private,"src/Login.cs",b"// feature login\n")
    feature.commit(feature.private,"Feature login"); reconcile(feature); paired(feature)
    feature.push_private(); feature.push_public()
    p_feature,o_feature=feature.head(feature.private),feature.head(feature.public)
    lab.select_pair(); paired(lab)
    check((lab.head(lab.private),lab.head(lab.public))==(p_main,o_main),"Main changed during feature sync")
    check("src/Login.cs" not in lab.tree(lab.private),"Feature leaked to main")
    other=lab.branch_pair("feature-login",mode="switch")
    check(feature.state!=other.state,"Branch names collided")
    other.write(other.private,"src/Other.cs",b"// unrelated branch\n")
    other.commit(other.private,"Other branch"); reconcile(other); paired(other)
    other.push_private(); other.push_public()
    feature.select_pair(); paired(feature)
    check((feature.head(feature.private),feature.head(feature.public))==(p_feature,o_feature),"Wrong branch checkpoint restored")
    check("src/Other.cs" not in feature.tree(feature.public),"Unrelated branch content leaked")
    check(lab.tip(lab.origin)==o_main and lab.tip(lab.remote_private)==p_main,"Main remote changed")
    feature.public_history_safe()
    return "Slash branch and similar slug remain distinct; branch switch restores pair; wrong pair refused."

def tc09(root):
    lab=Lab(root/"independent-merges").setup()
    feature=lab.branch_pair("feature/product")
    feature.write(feature.private,"src/Feature.cs",b"// feature\n")
    feature.commit(feature.private,"Private feature"); reconcile(feature); paired(feature)
    feature.push_private(); feature.push_public()
    # Client independently contributes to public feature.
    lab.git(lab.client,"fetch","origin")
    lab.git(lab.client,"switch","-c","feature/product","--track","origin/feature/product")
    lab.write(lab.client,"tests/FeatureTests.cs",b"// client feature test\n")
    client_feature=lab.commit(lab.client,"Client feature commit"); lab.git(lab.client,"push")
    feature.pull_public(); reconcile(feature); paired(feature); feature.push_private()
    pf,of=feature.head(feature.private),feature.head(feature.public)
    check(of==client_feature,"Public feature echoed")
    lab.select_pair()
    lab.write(lab.private,"src/Controller.cs",b"// corporate main edit\n"); lab.commit(lab.private,"Private main edit")
    lab.git(lab.client,"switch","main")
    lab.write(lab.client,"docs/usage.md",b"Client main documentation\n")
    client_main=lab.commit(lab.client,"Client main edit"); lab.git(lab.client,"push"); lab.pull_public()
    lab.git(lab.private,"merge","--no-ff","feature/product","-m","Merge private feature")
    pm=lab.head(lab.private)
    lab.git(lab.public,"merge","--no-ff","feature/product","-m","Merge public feature")
    om=lab.head(lab.public)
    for repo,commit,expected in [(lab.private,pm,pf),(lab.public,om,of)]:
        check(lab.text(repo,"rev-parse",commit+"^2")==expected,"Native merge parent lost")
    reconcile(lab); paired(lab); lab.push_private(); lab.push_public()
    tree=lab.tree(lab.public)
    check(tree["src/Controller.cs"]==b"// corporate main edit\n" and tree["docs/usage.md"]==b"Client main documentation\n","Main contributions lost")
    check(tree["src/Feature.cs"]==b"// feature\n" and tree["tests/FeatureTests.cs"]==b"// client feature test\n","Feature contributions lost")
    check(lab.ancestor(lab.public,client_main,lab.head(lab.public)) and lab.ancestor(lab.public,om,lab.head(lab.public)),"Public merge history lost")
    check(lab.ancestor(lab.private,pm,lab.head(lab.private)),"Private merge history lost")
    lab.public_history_safe()
    # Native merge conflict must not be bypassed by reading HEAD. Resolve explicitly.
    l=Lab(root/"native-conflict").setup()
    f=l.branch_pair("feature/conflict")
    f.write(f.private,"src/Service.cs",b"feature version\n"); f.commit(f.private,"Feature edit"); reconcile(f)
    l.select_pair(); l.write(l.private,"src/Service.cs",b"main version\n"); l.commit(l.private,"Main edit")
    proc=l.git(l.private,"merge","--no-ff","feature/conflict","-m","Merge conflict",allowed=(1,))
    check(proc.returncode==1,"Expected native merge conflict")
    stopped(l,"Unmerged index")
    l.write(l.private,"src/Service.cs",b"reviewed native resolution\n"); l.commit(l.private,"Resolve private merge")
    l.git(l.public,"merge","--no-ff","feature/conflict","-m","Merge public feature")
    stopped(l,"src/Service.cs",Conflict)
    reconcile(l,resolutions={"src/Service.cs":b"reviewed native resolution\n"}); paired(l)
    l.push_private(); l.push_public(); l.public_history_safe()
    return "Native merges in both histories retained; unresolved native merge blocks sync; reviewed resolution converges."

def git_common(lab,repo):
    raw=Path(lab.text(repo,"rev-parse","--git-common-dir"))
    return (repo/raw).resolve() if not raw.is_absolute() else raw.resolve()

def tc10(root):
    for mode in ("clone","worktree"):
        lab=Lab(root/mode).setup()
        feature=lab.branch_pair("feature/login",mode=mode)
        second=lab.branch_pair("feature-login",mode=mode)
        check(feature.private!=second.private and feature.public!=second.public,"Worktree directory collision")
        check(feature.state!=second.state,"Worktree checkpoint collision")
        check(git_common(lab,lab.private)==git_common(lab,feature.private),"Expected private common object database")
        shared=git_common(lab,lab.public)==git_common(lab,feature.public)
        check(shared==(mode=="worktree"),"Unexpected public object database sharing")
        check(git_common(lab,feature.private)!=git_common(lab,feature.public),"Private/public Git databases not isolated")
        # Work independently without switching the primary checkout; interleave commits before sync.
        lab.write(lab.private,"src/MainOnly.cs",b"// main only\n"); lab.commit(lab.private,"Main change")
        feature.write(feature.private,"src/Login.cs",b"// login only\n"); feature.commit(feature.private,"Login change")
        second.write(second.private,"src/Other.cs",b"// other branch only\n"); second.commit(second.private,"Other change")
        checkpoint=lab.checkpoint()
        reconcile(feature); paired(feature)
        check(lab.checkpoint()==checkpoint,"Feature advanced main checkpoint")
        reconcile(second); paired(second)
        reconcile(lab); paired(lab)
        for pair,own,other in [(lab,"src/MainOnly.cs","src/Login.cs"),(feature,"src/Login.cs","src/Other.cs"),(second,"src/Other.cs","src/MainOnly.cs")]:
            tree=pair.tree(pair.public)
            check(own in tree and other not in tree,"Cross-branch content")
            pair.push_private(); pair.push_public()
            check(pair.tip(pair.origin,pair.public_branch)==pair.head(pair.public),"Wrong public remote branch")
            check(pair.tip(pair.remote_private,pair.private_branch)==pair.head(pair.private),"Wrong private remote branch")
            pair.public_history_safe()
        check(lab.text(lab.private,"symbolic-ref","--short","HEAD")=="main","Main checkout switched")
        check(lab.text(lab.public,"symbolic-ref","--short","HEAD")=="main","Public main checkout switched")
    return "Private worktrees paired with separate public clones or public worktrees; three interleaved branches isolated (sequential sync)."

CASES_B={"TC07":tc07,"TC08":tc08,"TC09":tc09,"TC10":tc10}
