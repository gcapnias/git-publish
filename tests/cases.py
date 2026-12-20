"""Independent repeatable Gate A cases; expectations separate from candidate engine."""
from lab import Lab, PRIVATE, PRODUCT, check
from sync_experiment import reconcile, projected, Conflict

def paired(lab):
    check(projected(lab.tree(lab.private))==lab.tree(lab.public),"Product trees differ")
    check(lab.checkpoint()=={"private":lab.head(lab.private),"public":lab.head(lab.public),
                             "private_branch":"main","public_branch":"main"},"Checkpoint mismatch")

def private_context(lab):
    return {p:lab.tree(lab.private)[p] for p in PRIVATE}

def verify_history(lab):
    check(lab.ancestor(lab.public,lab.initial_public,lab.head(lab.public)),"Public history lost")
    lab.public_history_safe()

def tc01(root):
    for shared in (True,False):
        lab=Lab(root/("shared" if shared else "independent")).setup(shared)
        paired(lab)
        check(private_context(lab)==PRIVATE,"Context not retained")
        check(lab.tip(lab.origin)==lab.initial_public,"Origin changed")
        check(lab.text(lab.private,"rev-parse","--abbrev-ref","@{upstream}")=="private/main","Wrong upstream")
        check(lab.text(lab.public,"rev-parse","--abbrev-ref","@{upstream}")=="origin/main","Wrong public upstream")
        check(lab.text(lab.private,"remote")=="private","Unexpected public remote in private checkout")
        check(lab.text(lab.public,"remote")=="origin","Unexpected private remote in public checkout")
        check(lab.git(lab.private,"push","origin","main",allowed=(128,)).returncode!=0,"Unsafe push succeeded")
        lab.write(lab.private,"docs/adr/001.md",b"PRIVATE_SENTINEL default push probe\n")
        lab.commit(lab.private,"PRIVATE_SENTINEL default push probe")
        lab.push_private()
        check(lab.tip(lab.remote_private)==lab.head(lab.private),"Private default push failed")
        check(lab.tip(lab.origin)==lab.initial_public,"Default push changed origin")
        reconcile(lab); paired(lab)
        verify_history(lab)
        check(not (lab.public/".git/objects/info/alternates").exists(),"Public clone uses alternate objects")
    return "Shared and unrelated ancestry; remote isolation; default private push."
def mixed(lab):
    lab.write(lab.private,"src/Service.cs",b"// committed change\n")
    lab.write(lab.private,".claude/skills/sample/SKILL.md",b"PRIVATE_SENTINEL updated skill\n")
    lab.write(lab.private,"src/NewService.cs",b"// new service\n")
    lab.write(lab.private,"new-folder/item.txt",b"new eligible folder\n")
    return lab.commit(lab.private,"PRIVATE_SENTINEL mixed commit message")
def tc02(root):
    lab=Lab(root/"mixed").setup()
    old_public=lab.head(lab.public); private_id=mixed(lab)
    lab.write(lab.private,"src/Service.cs",b"PRIVATE_SENTINEL unstaged edit\n")
    lab.write(lab.private,"untracked.txt",b"PRIVATE_SENTINEL untracked\n")
    lab.write(lab.private,"staged.txt",b"PRIVATE_SENTINEL staged only\n")
    lab.git(lab.private,"add","staged.txt")
    reconcile(lab); paired(lab)
    check(lab.head(lab.private)==private_id,"Unexpected private commit")
    check(lab.tree(lab.public)["src/Service.cs"]==b"// committed change\n","Published working copy instead of commit")
    check(lab.tree(lab.public)["new-folder/item.txt"]==b"new eligible folder\n","New public folder excluded")
    check("untracked.txt" not in lab.tree(lab.public) and "staged.txt" not in lab.tree(lab.public),"Uncommitted content published")
    check((lab.private/"src/Service.cs").read_bytes()==b"PRIVATE_SENTINEL unstaged edit\n","Dirty edit lost")
    check(lab.text(lab.public,"rev-parse","HEAD^")==old_public,"Wrong public parent")
    check(lab.tip(lab.origin)==old_public,"Synchronization auto-pushed")
    lab.push_private(); lab.push_public()
    check(lab.tip(lab.origin)==lab.head(lab.public) and lab.tip(lab.remote_private)==private_id,"Remote tips differ")
    verify_history(lab)
    return "Committed projection; staged/untracked/unstaged content excluded; public parent retained."
def tc03(root):
    lab=Lab(root/"private-only").setup()
    mixed(lab); reconcile(lab); lab.push_public(); lab.push_private()
    before=lab.head(lab.public)
    lab.write(lab.private,"docs/adr/001.md",b"PRIVATE_SENTINEL updated ADR\n")
    lab.write(lab.private,"archive/research/notes.md",b"PRIVATE_SENTINEL updated research\n")
    p=lab.commit(lab.private,"PRIVATE_SENTINEL private-only")
    first=reconcile(lab); second=reconcile(lab)
    check(first==second and first["private"]==p,"Checkpoint/idempotence failed")
    check(lab.head(lab.public)==before and lab.tip(lab.origin)==before,"Empty public commit or push")
    lab.push_private(); paired(lab); verify_history(lab)
    return "Private-only commit advances checkpoint without public commit; repeat is no-op."
def tc04(root):
    lab=Lab(root/"import").setup()
    original=private_context(lab)
    lab.write(lab.client,"src/Controller.cs",b"// client modification\n")
    lab.write(lab.client,"tests/ClientTests.cs",b"// client new test\n")
    (lab.client/"tests/ServiceTests.cs").unlink()
    client_commit=lab.commit(lab.client,"Client changes")
    lab.git(lab.client,"push"); lab.pull_public()
    reconcile(lab); paired(lab)
    imported=lab.tree(lab.private)
    check(imported["src/Controller.cs"]==b"// client modification\n","Client edit missing")
    check(imported["tests/ClientTests.cs"]==b"// client new test\n","Client addition missing")
    check("tests/ServiceTests.cs" not in imported,"Client deletion missing")
    check(private_context(lab)==original,"Private context changed")
    p=lab.head(lab.private)
    reconcile(lab)
    check(lab.head(lab.private)==p and lab.head(lab.public)==client_commit,"Duplicate import or public commit")
    lab.push_private(); verify_history(lab)
    return "Client add/edit/delete imported; no echo commit; repeat is no-op."
def tc05(root):
    for same in (False,True):
        lab=Lab(root/("same-file" if same else "different-files")).setup()
        original=private_context(lab); service=PRODUCT["src/Service.cs"]
        lab.write(lab.private,"src/Service.cs",service.replace(b"first: base",b"first: corporate"))
        lab.commit(lab.private,"Corporate edit")
        if same: lab.write(lab.client,"src/Service.cs",service.replace(b"last: base",b"last: client"))
        else: lab.write(lab.client,"src/Controller.cs",b"// client edit\n")
        client_commit=lab.commit(lab.client,"Independent client edit")
        lab.git(lab.client,"push"); lab.pull_public()
        reconcile(lab); paired(lab)
        result=lab.tree(lab.public)
        expected=service.replace(b"first: base",b"first: corporate")
        if same: expected=expected.replace(b"last: base",b"last: client")
        check(result["src/Service.cs"]==expected,"Concurrent edits lost")
        if not same: check(result["src/Controller.cs"]==b"// client edit\n","Client edit lost")
        check(private_context(lab)==original,"Private context changed")
        check(lab.ancestor(lab.public,client_commit,lab.head(lab.public)),"Client history lost")
        lab.push_private(); lab.push_public(); verify_history(lab)
    return "Different-file edits and non-overlapping same-file edits converge using native git merge-file."
def tc06(root):
    for delete in (False,True):
        lab=Lab(root/("delete-edit" if delete else "same-line")).setup()
        original=private_context(lab); service=PRODUCT["src/Service.cs"]
        lab.write(lab.private,"src/Service.cs",service.replace(b"first: base",b"first: corporate"))
        p=lab.commit(lab.private,"Corporate edit")
        if delete: (lab.client/"src/Service.cs").unlink()
        else: lab.write(lab.client,"src/Service.cs",service.replace(b"first: base",b"first: client"))
        o=lab.commit(lab.client,"Conflicting client change")
        lab.git(lab.client,"push"); lab.pull_public()
        state=lab.checkpoint(); before_private=lab.tree(lab.private); before_public=lab.tree(lab.public)
        try:
            reconcile(lab)
        except Conflict as exc:
            check(exc.paths==["src/Service.cs"],"Wrong conflict path")
        else: raise AssertionError("Expected conflict")
        check(lab.head(lab.private)==p and lab.head(lab.public)==o and lab.tip(lab.origin)==o,"Conflict changed a tip")
        check(lab.clean(lab.private) and lab.clean(lab.public),"Conflict changed working tree")
        check(lab.tree(lab.private)==before_private and lab.tree(lab.public)==before_public,"Conflict destroyed content")
        check(lab.checkpoint()==state,"Conflict advanced checkpoint")
        resolved=service.replace(b"first: base",b"first: reviewed resolution")
        reconcile(lab,resolutions={"src/Service.cs":resolved}); paired(lab)
        check(lab.tree(lab.public)["src/Service.cs"]==resolved,"Explicit resolution lost")
        check(private_context(lab)==original,"Private context changed")
        check(lab.ancestor(lab.private,p,lab.head(lab.private)) and lab.ancestor(lab.public,o,lab.head(lab.public)),"History lost")
        lab.push_private(); lab.push_public(); verify_history(lab)
    return "Same-line and delete/edit conflicts stop without writes; explicit resolution converges."
CASES={"TC01":tc01,"TC02":tc02,"TC03":tc03,"TC04":tc04,"TC05":tc05,"TC06":tc06}
