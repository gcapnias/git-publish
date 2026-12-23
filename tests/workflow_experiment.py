"""Gate E: committed snapshot routing and journaled publication of existing canonical objects.
Disposable local fixtures only. No crash-safe commit creation or production hook implementation.
"""
from __future__ import annotations
import json
from lab import check
from sync_experiment import projected, public_tree, apply, validate_destinations
from ancestry_experiment import NOTES, fetch_public, merge_public, verify_range, public_graph
from recovery_experiment import save_atomic, remote_tip, ensure_push, interrupt

def route_committed(lab, baseline, message):
    """Create one canonical object from committed eligible content; no private objects copied.
    Refuse dirty worktrees and public divergence; never export private commit messages.
    """
    check(lab.clean(lab.private) and lab.clean(lab.public),"Commit routing requires clean worktrees")
    check("PRIVATE_SENTINEL" not in message,"Synthetic confidential message")
    p,o=lab.head(lab.private),lab.head(lab.public)
    check(lab.ancestor(lab.private,o,p),"Integrate public changes first")
    result=verify_range(lab,baseline,o)
    check(result["ok"],"Verification refused: "+",".join(r["error"] for r in result["errors"]))
    before=public_tree(lab.tree(lab.public))
    intended=projected(lab.tree(lab.private))
    # Refuse even ignored/untracked collisions before applying eligible content.
    validate_destinations(lab.public,before,intended)
    apply(lab,lab.public,before,intended,message)
    tip=lab.head(lab.public)
    check(public_tree(lab.tree(lab.public))==intended,"Snapshot differs")
    public_graph(lab,lab.public,tip)
    fetch_public(lab)
    merge_public(lab,tip)
    check(projected(lab.tree(lab.private))==intended,"Private integration differs")
    return tip

def ref(lab,repo,remote,name):
    result=lab.text(repo,"ls-remote",remote,name)
    return result.split()[0] if result else None

def private_remote(lab): return getattr(lab,"private_remote","private")
def public_remote(lab): return getattr(lab,"public_remote","origin")

def validate(lab,base,p,o,n):
    check(lab.head(lab.private)==p and lab.head(lab.public)==o,"Journal heads changed")
    check(lab.text(lab.private,"rev-parse",NOTES)==n,"Journal notes changed")
    check(lab.clean(lab.private) and lab.clean(lab.public),"Journal checkout dirty")
    check(lab.text(lab.private,"remote","get-url","--push",private_remote(lab))==str(lab.remote_private),"Unexpected private destination")
    check(lab.text(lab.public,"remote","get-url","--push",public_remote(lab))==str(lab.origin),"Unexpected public destination")
    check(lab.text(lab.private,"symbolic-ref","--short","HEAD")==lab.private_branch and
          lab.text(lab.public,"symbolic-ref","--short","HEAD")==lab.public_branch,"Journal branch mismatch")
    check(lab.ancestor(lab.private,o,p),"Public commit not integrated")
    result=verify_range(lab,base,o)
    check(result["ok"],"Verification refused: "+",".join(r["error"] for r in result["errors"]))
    check(projected(lab.tree(lab.private,p))==public_tree(lab.tree(lab.public,o)),"Product content differs")
    public_graph(lab,lab.public,o)

def prepare_publication(lab,state,operation,owner,journal):
    check(not journal.exists(),"Journal already exists")
    check(state.owns(operation,owner),"No current exclusive claim")
    cp=state.read()["checkpoint"]
    check(cp==lab.checkpoint(),"Claim checkpoint mismatch")
    p,o=lab.head(lab.private),lab.head(lab.public)
    n=lab.text(lab.private,"rev-parse",NOTES)
    validate(lab,cp["private"],p,o,n)
    rp=remote_tip(lab,lab.private,private_remote(lab),lab.private_branch)
    ro=ref(lab,lab.public,public_remote(lab),"refs/heads/"+lab.public_branch)
    rn=ref(lab,lab.private,private_remote(lab),NOTES)
    check(lab.ancestor(lab.private,rp,p) and (ro is None or lab.ancestor(lab.public,ro,o)),"Remote tip not integrated")
    check(rn is None or lab.ancestor(lab.private,rn,n),"Remote notes not integrated")
    d={"operation":operation,"owner":owner,"claim":lab.head(state.path),"baseline":cp,
       "private":p,"public":o,"notes":n,"remote_private":rp,"remote_public":ro,"remote_notes":rn,
       "private_path":str(lab.private),"public_path":str(lab.public),"completed":False}
    save_atomic(journal,d)
    return d

def resume_publication(lab,state,operation,owner,journal,fail_at=None):
    d=json.loads(journal.read_text(encoding="utf-8"))
    check((operation,owner)==(d["operation"],d["owner"]),"Journal owner mismatch")
    check((str(lab.private),str(lab.public))==(d["private_path"],d["public_path"]),"Journal workspace mismatch")
    check((lab.private_branch,lab.public_branch)==
          (d["baseline"]["private_branch"],d["baseline"]["public_branch"]),
          "Journal branch pairing mismatch")
    p,o,n=d["private"],d["public"],d["notes"]
    cp={"private":p,"public":o,"private_branch":lab.private_branch,"public_branch":lab.public_branch}
    validate(lab,d["baseline"]["private"],p,o,n)
    rp=remote_tip(lab,lab.private,private_remote(lab),lab.private_branch)
    ro=ref(lab,lab.public,public_remote(lab),"refs/heads/"+lab.public_branch)
    rn=ref(lab,lab.private,private_remote(lab),NOTES)
    # A completed release may have lost its final local journal receipt; inspect private ledger.
    current=state.refresh()
    if current["status"]=="idle" and current["last_operation"]==operation:
        check(current["checkpoint"]==cp and (rp,ro,rn)==(p,o,n),"Completed release changed")
        save_atomic(lab.state,cp); d["completed"]=True; save_atomic(journal,d)
        return d
    check(state.owns(operation,owner) and lab.head(state.path)==d["claim"],"No current exclusive claim")
    check(lab.checkpoint() in (d["baseline"],cp),"Checkpoint changed")
    check((rp,rn) in ((d["remote_private"],d["remote_notes"]),(p,n)) and ro in (d["remote_public"],o),
          "Remote advanced unexpectedly")
    if (rp,rn)!=(p,n):
        # Native atomic push for the branch and notes on the SAME private remote.
        lab.git(lab.private,"push","--atomic",private_remote(lab),f"{p}:refs/heads/{lab.private_branch}",f"{n}:{NOTES}")
        check((remote_tip(lab,lab.private,private_remote(lab),lab.private_branch),ref(lab,lab.private,private_remote(lab),NOTES))==(p,n),"Private atomic push differs")
    interrupt(fail_at,"after-private-atomic-push")
    if d["remote_public"] is None:
        if ro is None:
            lab.git(lab.public,"push",public_remote(lab),f"{o}:refs/heads/{lab.public_branch}")
        check(ref(lab,lab.public,public_remote(lab),"refs/heads/"+lab.public_branch)==o,"Initial public ref changed")
    else:
        ensure_push(lab,lab.public,public_remote(lab),lab.public_branch,d["remote_public"],o)
    interrupt(fail_at,"after-public-push")
    save_atomic(lab.state,cp)
    interrupt(fail_at,"after-checkpoint")
    state.finish(operation,owner,cp)
    interrupt(fail_at,"after-claim-release")
    d["completed"]=True; save_atomic(journal,d)
    return d

