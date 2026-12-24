"""Final investigation: initialization, recovery, ordinary pushes and coordinated branches."""
from pathlib import Path
import shutil
import os
import stat
from lab import Lab, check
from cases_gate_d import blocked, preserved
from ancestry_experiment import NOTES, note_map, mark_private, install_classification_hooks, verify_range, fetch_public, merge_public
from lifecycle_experiment import initialize, prepare_release, resume_release, configure_private
from workflow_experiment import prepare_publication, resume_publication, ref
from shared_state_experiment import SharedState, adopt_checkpoint
from recovery_experiment import Interrupted

def remove_fixture(path):
    # Only disposable lab checkout. Git pack files are read-only on Windows.
    def retry(func, name, exc):
        if not isinstance(exc, PermissionError):
            raise exc
        os.chmod(name, stat.S_IWRITE | stat.S_IREAD)
        func(name)
    shutil.rmtree(path,onexc=retry)

def corporate(root,shared=True,empty=False):
    l=Lab(root).setup(shared=shared)
    remove_fixture(l.public)
    l.git(l.private,"remote","rename","private","origin")
    l.git(l.private,"config","remote.pushDefault","origin")
    if empty:
        l.git(l.origin,"update-ref","-d","refs/heads/main")
    return l

def initialized(root):
    l=corporate(root)
    check(initialize(l,l.origin)["status"]=="ready","Initialization failed")
    install_classification_hooks(l)
    return l

def tc21(root):
    l=initialized(root/"existing")
    check(l.text(l.private,"remote","get-url","origin")==str(l.remote_private),"Origin changed")
    check(l.text(l.private,"remote","get-url","upstream")==str(l.origin),"Wrong upstream URL")
    check(l.text(l.public,"remote","get-url","upstream")==str(l.origin),"Wrong paired remote")
    check(l.text(l.private,"remote","get-url","--push","upstream")!=str(l.origin),"Corporate upstream push enabled")
    check(l.ancestor(l.private,l.head(l.public),l.head(l.private)),"Shared public ancestry lost")
    blocked(lambda:initialize(l,l.origin),"Already configured upstream")
    check(l.git(l.private,"push","upstream","main",allowed=(128,1)).returncode!=0,"Corporate upstream push succeeded")
    l.public_history_safe()
    w=corporate(root/"wrong-origin")
    w.git(w.private,"remote","set-url","--push","origin",w.origin)
    blocked(lambda:initialize(w,w.origin),"Unexpected corporate origin")
    check(not w.public.exists(),"Wrong origin created pair")
    w.git(w.private,"remote","set-url","--push","origin",w.remote_private)
    blocked(lambda:initialize(w,w.remote_private),"destinations must differ")
    w.git(w.private,"config","--add","remote.origin.push","refs/heads/main")
    blocked(lambda:initialize(w,w.origin),"refspecs require review")
    q=corporate(root/"unrelated",shared=False)
    blocked(lambda:initialize(q,q.origin),"Unrelated histories require explicit approval")
    # Refusal leaves only the isolated candidate clone, not corporate remote configuration.
    check("upstream" not in q.text(q.private,"remote").splitlines(),"Corporate config changed on refusal")
    remove_fixture(q.public)
    check(initialize(q,q.origin,approve_unrelated=True)["status"]=="ready","Approved unrelated pairing failed")
    check(q.ancestor(q.private,q.head(q.public),q.head(q.private)),"Approved public history not integrated")
    q.public_history_safe()
    r=corporate(root/"different")
    r.write(r.client,"src/Client.cs",b"// independent product\n"); r.commit(r.client,"Different product"); r.git(r.client,"push")
    blocked(lambda:initialize(r,r.origin),"Initial product content differs")
    check("upstream" not in r.text(r.private,"remote").splitlines(),"Refused init changed config")
    e=corporate(root/"empty",empty=True)
    check(initialize(e,e.origin)["status"]=="empty-upstream","Empty upstream not detected")
    check(ref(e,e.private,"origin","refs/heads/main")==e.head(e.private) and not e.public.exists(),"Empty preview changed repos")
    check(initialize(e,e.origin,approve_first_release=True)["status"]=="initial-release-pending","First release not staged")
    check(not e.text(e.public,"ls-remote","upstream"),"Initialization pushed without release")
    s=SharedState.bootstrap(e,e.root/"state")
    check(s.claim("initial","Alice"),"Initial claim failed")
    j=e.root/"publication.json"; prepare_publication(e,s,"initial","Alice",j)
    resume_publication(e,s,"initial","Alice",j)
    check(e.tip(e.origin)==e.head(e.public) and e.text(e.origin,"rev-list","--count","HEAD")=="1","Initial public snapshot incorrect")
    e.public_history_safe()
    return "Existing origin preserved; upstream public pair and disabled corporate push; unrelated requires approval, mismatched trees refuse; empty upstream preview then explicitly approved clean first snapshot."

def tc22(root):
    for boundary in ("after-canonical-commit","after-canonical-fetch","after-private-merge","after-integration-note","after-publication-prepare","after-private-atomic-push","after-public-push","after-claim-release"):
        l=initialized(root/boundary); base=l.head(l.private)
        s=SharedState.bootstrap(l,l.root/"state")
        l.write(l.private,"src/Final.cs",b"// release work\n"); l.commit(l.private,"Private workspace public delta")
        l.write(l.private,"docs/adr/001.md",b"PRIVATE_SENTINEL final private context\n"); l.commit(l.private,"Private context")
        check(s.claim("release","Alice"),"Claim failed")
        j=l.root/"release.json"; prepare_release(l,s,"release","Alice",j,"Release snapshot")
        try: resume_release(l,s,"release","Alice",j,fail_at=boundary)
        except Interrupted: pass
        else: raise AssertionError("Expected interruption")
        o=l.head(l.public)
        result=resume_release(l,s,"release","Alice",j)
        check(result["completed"] and l.tip(l.origin)==o,"Canonical identity lost during recovery")
        check(l.text(l.origin,"rev-list","--count",l.initial_public+"..HEAD")=="1","Duplicate release")
        check(resume_release(l,s,"release","Alice",j)["completed"],"Retry failed")
        preserved(l)
    # An interrupted partial write is deliberately not auto-restored.
    q=initialized(root/"partial-write"); s=SharedState.bootstrap(q,q.root/"state")
    q.write(q.private,"src/Partial.cs",b"// desired\n"); q.commit(q.private,"Product delta")
    check(s.claim("partial","Alice"),"Claim failed")
    j=q.root/"release.json"; prepare_release(q,s,"partial","Alice",j,"Release")
    q.write(q.public,"src/Partial.cs",b"// interrupted wrong bytes\n")
    blocked(lambda:resume_release(q,s,"partial","Alice",j),"dirty working tree")
    check((q.public/"src/Partial.cs").read_bytes()==b"// interrupted wrong bytes\n" and s.refresh()["status"]=="busy","Partial content overwritten")
    return "Eight injected boundaries across canonical creation, fetch, merge, note and publication preserve exact release hash; partial worktree write stops for review."

def tc23(root):
    l=initialized(root/"native-private-push")
    l.write(l.private,"docs/agents/guide.md",b"PRIVATE_SENTINEL native private push\n")
    p=l.commit(l.private,"Private change")
    # Native push with configured refspecs: --atomic explicitly requests same-remote atomicity.
    l.git(l.private,"push","--atomic")
    check(l.tip(l.remote_private)==p and ref(l,l.private,"origin",NOTES)==l.text(l.private,"rev-parse",NOTES),"Private refs not pushed")
    bob=l.root/"bob"; l.git(None,"clone","--no-local",l.remote_private,bob)
    l.settings(bob,"Bob")
    check(note_map(l,bob)=={},"Clone unexpectedly copied notes")
    l.git(bob,"config","--add","remote.origin.fetch",NOTES+":"+NOTES)
    l.git(bob,"fetch")
    check(note_map(l,bob)[p]=="Private","Configured normal fetch missed notes")
    l.write(l.private,"docs/adr/ordinary.md",b"PRIVATE_SENTINEL ordinary push\n")
    p=l.commit(l.private,"Ordinary private push")
    l.git(l.private,"push")
    check(l.tip(l.remote_private)==p and ref(l,l.private,"origin",NOTES)==l.text(l.private,"rev-parse",NOTES),"Ordinary push omitted notes")
    l.git(l.private,"switch","-c","feature")
    l.write(l.private,"docs/adr/feature.md",b"PRIVATE_SENTINEL feature\n")
    f=l.commit(l.private,"Private feature")
    l.git(l.private,"push","--atomic")
    check(l.tip(l.remote_private,"feature")==f and l.tip(l.remote_private)==p,"HEAD refspec pushed wrong branch")
    check(l.tip(l.origin)==l.initial_public,"Private push published upstream")
    l.public_history_safe()
    return "Configured native git push --atomic sends current branch and private notes only to origin; ordinary configured fetch imports notes; feature branch does not update main or upstream."

def tc24(root):
    a=initialized(root/"two-developers"); baseline=a.checkpoint()
    s=SharedState.bootstrap(a,a.root/"state")
    # Bob clones corporate and public with the revised aliases; shares the trusted checkpoint.
    b=Lab(a.root/"bob")
    b.remote_private=a.remote_private; b.origin=a.origin; b.initial_public=a.initial_public
    b.private.parent.mkdir(parents=True)
    b.git(None,"clone","--no-local",b.remote_private,b.private)
    b.settings(b.private,"Bob")
    check(initialize(b,b.origin)["status"]=="ready","Bob pairing failed")
    install_classification_hooks(b); sb=SharedState.clone(b,b.root/"state")
    adopt_checkpoint(b,sb.refresh())
    a.write(a.private,"docs/adr/alice.md",b"PRIVATE_SENTINEL Alice context\n"); a.commit(a.private,"Alice context")
    a.write(a.private,"src/Alice.cs",b"// Alice\n"); a.commit(a.private,"Alice product")
    a.git(a.private,"push","--atomic")
    # Bob develops a local feature from older corporate baseline.
    b.git(b.private,"switch","-c","feature")
    b.write(b.private,"src/Bob.cs",b"// Bob\n"); b.commit(b.private,"Bob product")
    b.git(b.private,"switch","main")
    failed=b.git(b.private,"fetch","origin",allowed=(1,))
    check(b"non-fast-forward" in failed.stderr,"Expected divergent notes refusal")
    b.git(b.private,"fetch","--refmap=","origin",NOTES+":refs/notes/gitpublish-incoming")
    b.git(b.private,"notes","--ref=gitpublish","merge","refs/notes/gitpublish-incoming")
    b.git(b.private,"merge","--ff-only","origin/main")
    b.git(b.private,"merge","--no-ff","feature","-m","Merge Bob feature")
    mark_private(b,b.private)
    check(verify_range(b,baseline["private"],b.head(b.public))["ok"],"Clean private merge rejected")
    # Client contribution enters the same public ancestry before release.
    a.write(a.client,"src/Client.cs",b"// Client\n"); c=a.commit(a.client,"Client contribution"); a.git(a.client,"push")
    b.git(b.public,"pull","--ff-only")
    fetch_public(b); merge_public(b,c)
    check(sb.claim("bob-release","Bob"),"Bob cannot claim")
    check(not s.claim("alice-stale","Alice"),"Stale Alice claim won")
    j=b.root/"release.json"; prepare_release(b,sb,"bob-release","Bob",j,"Combined release")
    resume_release(b,sb,"bob-release","Bob",j)
    check({"src/Alice.cs","src/Bob.cs","src/Client.cs"}<=b.tree(b.public).keys(),"Developer or client data lost")
    check(b.ancestor(b.private,c,b.head(b.private)) and b.ancestor(b.private,b.head(b.public),b.head(b.private)),"Shared commits lost")
    check(s.refresh()["checkpoint"]==b.checkpoint(),"Shared checkpoint mismatch")
    b.public_history_safe()
    return "Independent Alice/Bob clones, native private feature merge, incoming client commit, stale shared claim rejection and combined canonical release preserve all product contributions."

CASES_F={"TC21":tc21,"TC22":tc22,"TC23":tc23,"TC24":tc24}
