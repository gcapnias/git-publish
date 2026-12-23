"""TC17–TC20: native workflow limits, rewrites, release policy and recoverable publication."""
from pathlib import Path
import shlex
from lab import check
from cases_gate_d import setup, blocked, preserved, errors
from ancestry_experiment import NOTES, note_map, mark_private, verify_range, canonical_commit_from_staged, verified_push, fetch_public, merge_public
from workflow_experiment import route_committed, prepare_publication, resume_publication, ref
from shared_state_experiment import SharedState, second_developer
from recovery_experiment import Interrupted

def tc17(root):
    l=setup(root/"native-partial-stage")
    base=l.head(l.private)
    # Ordinary commit with partial staging of the same file.
    path="src/Service.cs"; original=(l.private/path).read_bytes()
    staged=original.replace(b"first: base",b"first: staged")
    unstaged=staged.replace(b"last: base",b"last: unstaged")
    l.write(l.private,path,staged); l.git(l.private,"add",path)
    l.write(l.private,path,unstaged)
    l.git(l.private,"commit","-m","Partial product change")
    p=l.head(l.private)
    check(l.tree(l.private)[path]==staged and (l.private/path).read_bytes()==unstaged,"Native partial staging lost")
    check(p not in note_map(l,l.private),"Public-only delta unexpectedly noted")
    # Conservative routing refuses dirty worktree, preserving unstaged bytes and both tips.
    o=l.head(l.public)
    blocked(lambda:route_committed(l,base,"Release"),"clean worktrees")
    check(l.head(l.public)==o and (l.private/path).read_bytes()==unstaged,"Refusal lost changes")
    l.git(l.private,"stash","push","-m","Retain unfinished product edit")
    c=route_committed(l,base,"Canonical partial product change")
    check(l.tree(l.public)[path]==staged and p!=c,"Canonical commit included unstaged data or reused private SHA")
    verified_push(l,base)
    l.git(l.private,"stash","pop")
    check((l.private/path).read_bytes()==unstaged,"Stashed edit not restored")
    check(l.tip(l.origin)==c,"Wrong public tip")
    l.public_history_safe()
    # Real post-commit failure: Git returns success and the commit still exists.
    q=setup(root/"post-commit-failure"); b=q.head(q.private)
    hook=q.private/".git/hooks/post-commit"
    hook.write_text("#!/bin/sh\necho 'routing failed' >&2\nexit 42\n")
    q.write(q.private,"docs/adr/001.md",b"PRIVATE_SENTINEL note failure\n")
    q.git(q.private,"add","-A")
    result=q.git(q.private,"commit","-m","Private hook failure")
    check(b"routing failed" in result.stderr and q.head(q.private)!=b,"Post-commit failure behavior changed")
    blocked(lambda:verified_push(q,b),"MISSING_PRIVATE_NOTE")
    check(verify_range(q,b,q.head(q.public),fix_missing=True)["ok"],"Missing note repair failed")
    # A real pre-push sees a fixed outgoing SHA before the hook executes.
    # Updating local HEAD in that hook cannot change the originally selected ref.
    r=setup(root/"pre-push-stale-ref")
    r.write(r.private,"docs/adr/001.md",b"PRIVATE_SENTINEL before push\n")
    old=r.commit(r.private,"Private before push")
    hook=r.private/".git/hooks/pre-push"
    receipt=r.root/"push-input.txt"
    hook.write_text("#!/bin/sh\ncat > "+shlex.quote(str(receipt))+
                    "\ngit -c core.hooksPath=/dev/null commit --allow-empty -m 'Hook changed HEAD'\n",encoding="utf-8")
    hook.chmod(0o755)
    r.push_private()
    check(r.head(r.private)!=old and r.tip(r.remote_private)==old and old in receipt.read_text(),"Pre-push did not retain selected ref")
    r.public_history_safe()
    return "Native partial staging preserved; dirty routing refused and stash restored; post-commit failure does not roll back; pre-push ref selection remains stale if hook changes HEAD."

def tc18(root):
    l=setup(root/"amend-rebase")
    base=l.head(l.private)
    l.git(l.private,"config","notes.rewriteRef",NOTES)
    l.git(l.private,"config","notes.rewrite.amend","true")
    l.git(l.private,"config","notes.rewrite.rebase","true")
    l.write(l.private,"docs/adr/001.md",b"PRIVATE_SENTINEL local edit\n")
    p=l.commit(l.private,"Private original")
    l.git(l.private,"commit","--amend","-m","Private amended")
    amended=l.head(l.private)
    check(p!=amended and note_map(l,l.private).get(amended)=="Private","Amend note not preserved")
    # Rewrite a private commit on top of a distinct private-only commit from same baseline.
    l.git(l.private,"switch","-c","upstream",base)
    l.write(l.private,"docs/agents/guide.md",b"PRIVATE_SENTINEL upstream\n")
    up=l.commit(l.private,"Private upstream")
    l.git(l.private,"switch","main")
    l.git(l.private,"rebase","upstream")
    rebased=l.head(l.private)
    check(rebased!=amended and l.ancestor(l.private,up,rebased),"Rebase did not rewrite")
    check(note_map(l,l.private).get(rebased)=="Private" and verify_range(l,base,l.head(l.public))["ok"],"Rebase note missing")
    # Native cherry-pick with hooks disabled is a negative control: no annotation copied by rewrite config.
    l.git(l.private,"switch","-c","pick",base)
    l.git(l.private,"-c","core.hooksPath=/dev/null","-c","user.name=picker","-c","user.email=picker@example.invalid","cherry-pick",rebased)
    picked=l.head(l.private)
    check(picked!=rebased and picked not in note_map(l,l.private),"Cherry-pick unexpectedly copied note")
    check("MISSING_PRIVATE_NOTE" in errors(verify_range(l,base,l.head(l.public))),"Missing cherry-pick note not detected")
    check(verify_range(l,base,l.head(l.public),fix_missing=True)["ok"],"Cherry-pick repair failed")
    # A rewrite can leave incorrect copied annotation; validate rather than trust notes.
    l.write(l.private,"src/Service.cs",b"// mixed amended content\n")
    l.git(l.private,"add","-A")
    l.git(l.private,"commit","--amend","--no-verify","-m","Mixed amended")
    check("MIXED_COMMIT" in errors(verify_range(l,base,l.head(l.public))),"Mixed amend not detected")
    l.public_history_safe()
    # Published canonical commits are immutable in this model; native non-FF push rejected.
    q=setup(root/"published-rewrite")
    b=q.head(q.private)
    q.write(q.private,"src/Service.cs",b"// published\n"); q.git(q.private,"add","-A")
    o=canonical_commit_from_staged(q,"Published canonical")
    verified_push(q,b)
    q.git(q.public,"commit","--amend","-m","Rewritten canonical")
    check(q.head(q.public)!=o,"Canonical rewrite unchanged")
    check(q.git(q.public,"push","origin","main",allowed=(1,)).returncode==1 and q.tip(q.origin)==o,"Published rewrite accepted")
    q.public_history_safe()
    return "Private amend and rebase carry notes with rewrite config; cherry-pick without hook requires repair; mixed amend blocked by verifier; published canonical rewrite rejected by native non-FF push."

def tc19(root):
    l=setup(root/"withheld-canonical-history")
    b=l.head(l.private); initial=l.tip(l.origin)
    ids=[]
    for i in range(2):
        l.write(l.private,f"src/Release{i}.cs",f"// release work {i}\n".encode())
        l.git(l.private,"add","-A")
        ids.append(canonical_commit_from_staged(l,f"Canonical work {i}"))
        check(l.tip(l.origin)==initial,"Published before release")
    verified_push(l,b)
    check(l.tip(l.origin)==ids[-1] and all(l.ancestor(l.origin,c,ids[-1]) for c in ids),"Canonical ancestors not preserved")
    check(l.text(l.origin,"rev-list","--count",initial+"..HEAD")=="2","Release exposed unexpected number of commits")
    l.public_history_safe()
    # Alternative: create a single canonical snapshot only at release time.
    q=setup(root/"single-release-snapshot")
    b=q.head(q.private); old=q.tip(q.origin); private_ids=[]
    for i in range(2):
        q.write(q.private,f"src/Release{i}.cs",f"// snapshot work {i}\n".encode())
        private_ids.append(q.commit(q.private,f"Local product delta {i}"))
        check(q.tip(q.origin)==old,"Early publication")
    q.write(q.private,"docs/adr/001.md",b"PRIVATE_SENTINEL release private context\n")
    q.commit(q.private,"Private release context")
    o=route_committed(q,b,"Release snapshot")
    verified_push(q,b); preserved(q)
    check(q.text(q.origin,"rev-list","--count",old+"..HEAD")=="1","Expected one snapshot commit")
    check(q.ancestor(q.private,o,q.head(q.private)) and q.tip(q.origin)==o,"Shared release hash missing")
    for p in private_ids:
        check(q.git(q.origin,"cat-file","-e",p,allowed=(0,1,128)).returncode!=0,"Private local delta reached origin")
    return "Delayed canonical push preserves both hashes but exposes both commits at release; one canonical snapshot at release exposes only one new commit while sharing its exact hash."

def tc20(root):
    for boundary in ("after-private-atomic-push","after-public-push","after-checkpoint","after-claim-release"):
        l=setup(root/boundary); base=l.head(l.private)
        bob=second_developer(l,"bob")
        sa=SharedState.bootstrap(l,l.root/"alice-state"); sb=SharedState.clone(bob,bob.root/"state")
        l.write(l.private,"docs/adr/001.md",b"PRIVATE_SENTINEL local change\n"); p=l.commit(l.private,"Private change")
        l.write(l.private,"src/Release.cs",b"// canonical release\n"); l.git(l.private,"add","-A")
        o=canonical_commit_from_staged(l,"Release canonical")
        ph=l.head(l.private); notes=l.text(l.private,"rev-parse",NOTES)
        check(sa.claim("release","Alice"),"Claim failed")
        check(not sb.claim("other","Bob"),"Stale competing claim succeeded")
        j=l.root/"publication.json"
        prepare_publication(l,sa,"release","Alice",j)
        try: resume_publication(l,sa,"release","Alice",j,fail_at=boundary)
        except Interrupted: pass
        else: raise AssertionError("Expected interruption")
        if boundary=="after-private-atomic-push":
            check(l.tip(l.remote_private)==ph and ref(l,l.private,"private",NOTES)==notes and l.tip(l.origin)==l.initial_public,"Wrong partial publication")
        if boundary!="after-claim-release":
            check(sb.refresh()["status"]=="busy" and not sb.claim("other-again","Bob"),"Claim lost during recovery")
        result=resume_publication(l,sa,"release","Alice",j)
        check(result["completed"] and l.tip(l.origin)==o and l.tip(l.remote_private)==ph,"Recovery lost exact objects")
        check(ref(l,l.private,"private",NOTES)==notes and note_map(l,l.private)[p]=="Private","Notes lost")
        check(sb.refresh()["checkpoint"]==l.checkpoint(),"Shared checkpoint mismatch")
        check(resume_publication(l,sa,"release","Alice",j)["completed"],"Retry not idempotent")
        l.public_history_safe()
    # Real server-side update-hook rejection of the notes ref must roll back BOTH private updates.
    a=setup(root/"atomic-rejection"); sa=SharedState.bootstrap(a,a.root/"state")
    a.write(a.private,"docs/adr/001.md",b"PRIVATE_SENTINEL atomic rejection fixture\n"); a.commit(a.private,"Private change")
    a.write(a.private,"src/Atomic.cs",b"// atomic\n"); a.git(a.private,"add","-A")
    release=canonical_commit_from_staged(a,"Atomic release")
    check(sa.claim("atomic","Alice"),"Claim failed")
    j=a.root/"publication.json"; prepare_publication(a,sa,"atomic","Alice",j)
    old=(a.tip(a.remote_private),ref(a,a.private,"private",NOTES),a.tip(a.origin))
    hook=a.remote_private/"hooks/update"
    hook.write_text('#!/bin/sh\nif [ "$1" = "refs/notes/gitpublish" ]; then exit 1; fi\n',encoding="utf-8")
    hook.chmod(0o755)
    try: resume_publication(a,sa,"atomic","Alice",j)
    except RuntimeError as e: check("atomic" in str(e) and "hook declined" in str(e),"Unexpected rejection")
    else: raise AssertionError("Atomic push unexpectedly succeeded")
    check(old==(a.tip(a.remote_private),ref(a,a.private,"private",NOTES),a.tip(a.origin)),"Atomic rejection partially updated refs")
    hook.unlink()
    check(resume_publication(a,sa,"atomic","Alice",j)["completed"] and a.tip(a.origin)==release,"Retry after atomic rejection failed")
    a.public_history_safe()
    # Unexpected client advancement after private push requires reviewed replanning, never force.
    l=setup(root/"remote-race"); sa=SharedState.bootstrap(l,l.root/"state")
    l.write(l.private,"src/Race.cs",b"// race\n"); l.git(l.private,"add","-A")
    o=canonical_commit_from_staged(l,"Race canonical")
    check(sa.claim("race","Alice"),"Claim failed")
    j=l.root/"publication.json"; prepare_publication(l,sa,"race","Alice",j)
    try: resume_publication(l,sa,"race","Alice",j,fail_at="after-private-atomic-push")
    except Interrupted: pass
    l.write(l.client,"src/Client.cs",b"// client\n"); c=l.commit(l.client,"Client raced"); l.git(l.client,"push")
    blocked(lambda:resume_publication(l,sa,"race","Alice",j),"Remote advanced unexpectedly")
    check(l.tip(l.origin)==c and l.head(l.public)==o and sa.refresh()["status"]=="busy","Race overwritten or claim lost")
    l.public_history_safe()
    return "Existing canonical release objects journaled under shared claim; atomic private branch+notes push and atomic rejection, four interrupted boundaries and idempotent recovery; client race stops safely."

CASES_E={"TC17":tc17,"TC18":tc18,"TC19":tc19,"TC20":tc20}
