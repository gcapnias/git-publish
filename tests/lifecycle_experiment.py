"""Gate F bounded initiation and complete clean release lifecycle; disposable fixtures only."""
from __future__ import annotations
import json
from pathlib import Path
from lab import check
from sync_experiment import projected, public_tree, validate_destinations
from ancestry_experiment import NOTES, mark_private, note_map, public_graph, verify_range, fetch_public, merge_public, parents
from recovery_experiment import save_atomic, ensure_commit, tree_digest, encode, decode, interrupt
from workflow_experiment import prepare_publication, resume_publication, ref
from shared_state_experiment import SharedState

def configure_private(lab):
    # HEAD resolves the checked-out branch, not an arbitrary fixed main ref.
    lab.git(lab.private,"config","remote.pushDefault","origin")
    lab.git(lab.private,"config","--add","remote.origin.fetch",NOTES+":"+NOTES)
    lab.git(lab.private,"config","--add","remote.origin.push","HEAD")
    lab.git(lab.private,"config","--add","remote.origin.push",NOTES+":"+NOTES)

def initialize(lab,public_url,approve_unrelated=False,approve_first_release=False):
    """Existing corporate origin is never renamed; paired checkout uses upstream.
    Equal committed product required for bootstrap, except empty upstream (explicit first release pending).
    """
    check(lab.clean(lab.private),"Dirty corporate checkout")
    check(lab.text(lab.private,"remote","get-url","origin")==str(lab.remote_private) and
          lab.text(lab.private,"remote","get-url","--push","origin")==str(lab.remote_private),"Unexpected corporate origin")
    check(Path(public_url).resolve()!=Path(lab.remote_private).resolve(),"Public and private destinations must differ")
    check("upstream" not in lab.text(lab.private,"remote").splitlines(),"Already configured upstream")
    check(not lab.git(lab.private,"config","--get-all","remote.origin.push",allowed=(0,1)).stdout,"Existing corporate push refspecs require review")
    check(not lab.public.exists(),"Pair directory already exists")
    p=lab.head(lab.private)
    intended=projected(lab.tree(lab.private,p))
    check(lab.text(lab.private,"symbolic-ref","--short","HEAD")==lab.private_branch,"Corporate branch mismatch")
    # Inspect before creating/configuring anything in the corporate checkout.
    refs=lab.text(lab.private,"ls-remote","--heads",public_url)
    matching=[row.split()[0] for row in refs.splitlines() if row.split()[1]=="refs/heads/"+lab.public_branch]
    if not matching:
        check(not refs,"Requested public branch absent")
        check(not lab.text(lab.private,"ls-remote",public_url),"Public repository not empty")
        if not approve_first_release:
            return {"status":"empty-upstream","private":p,"public":None}
        lab.git(None,"init","--initial-branch="+lab.public_branch,lab.public)
        lab.settings(lab.public,"publisher")
        lab.git(lab.public,"remote","add","upstream",public_url)
        lab.write_tree(lab.public,intended)
        lab.commit(lab.public,"Initial public release snapshot")
        o=lab.head(lab.public)
        approve_unrelated=True
    else:
        lab.git(None,"clone","--no-local","--branch",lab.public_branch,public_url,lab.public)
        lab.settings(lab.public,"publisher")
        lab.git(lab.public,"remote","rename","origin","upstream")
        o=lab.head(lab.public)
        check(o==matching[0],"Upstream advanced during initialization")
    public_graph(lab,lab.public,o)
    check(public_tree(lab.tree(lab.public,o))==intended,"Initial product content differs; reconcile explicitly")
    fetch_public(lab)
    if not lab.ancestor(lab.private,o,p):
        common=lab.git(lab.private,"merge-base",p,o,allowed=(0,1))
        if common.returncode==1:
            check(approve_unrelated,"Unrelated histories require explicit approval")
            lab.git(lab.private,"merge","--allow-unrelated-histories","--no-ff",o,"-m","Integrate approved public baseline")
            mark_private(lab,lab.private)
        else:
            merge_public(lab,o)
        check(projected(lab.tree(lab.private))==intended,"Initialization merge altered product")
    # Upstream is useful to fetch public commits in the corporate clone, never to push.
    lab.git(lab.private,"remote","add","upstream",public_url)
    lab.git(lab.private,"remote","set-url","--push","upstream",lab.root/"UPSTREAM-PUSH-DISABLED.git")
    if ref(lab,lab.private,"origin",NOTES) is not None:
        lab.git(lab.private,"fetch","origin",NOTES+":"+NOTES)
    mark_private(lab,lab.private) # reviewed historical boundary, not general historical classification
    configure_private(lab)
    lab.private_remote="origin"; lab.public_remote="upstream"
    lab.allow_clean_private_merges=True
    lab.save_checkpoint()
    return {"status":"ready" if matching else "initial-release-pending","private":lab.head(lab.private),"public":o}

def prepare_release(lab,state,op,owner,journal,message):
    check(state.owns(op,owner),"No current exclusive claim")
    check(not journal.exists(),"Release journal exists")
    cp=state.read()["checkpoint"]
    check(cp==lab.checkpoint(),"Claim checkpoint mismatch")
    check(lab.clean(lab.private) and lab.clean(lab.public),"Dirty release checkout")
    p,o=lab.head(lab.private),lab.head(lab.public)
    check(lab.ancestor(lab.private,o,p),"Integrate public changes first")
    check("PRIVATE_SENTINEL" not in message,"Synthetic confidential message")
    check(verify_range(lab,cp["private"],o)["ok"],"Verification refused")
    check(ref(lab,lab.public,"upstream","refs/heads/"+lab.public_branch)==o,"Upstream advanced before release")
    before=public_tree(lab.tree(lab.public,o))
    intended=projected(lab.tree(lab.private,p))
    validate_destinations(lab.public,before,intended)
    data={"operation":op,"owner":owner,"claim":lab.head(state.path),"baseline":cp,
          "private_start":p,"public_start":o,"public_before":encode(before),
          "intended":encode(intended),"message":message,"public_result":None,
          "private_result":None,"completed":False}
    save_atomic(journal,data)
    return data

def resume_release(lab,state,op,owner,journal,fail_at=None):
    data=json.loads(journal.read_text(encoding="utf-8"))
    check((data["operation"],data["owner"])==(op,owner),"Wrong release identity")
    check((lab.private_branch,lab.public_branch)==
          (data["baseline"]["private_branch"],data["baseline"]["public_branch"]),
          "Journal branch pairing mismatch")
    publication=journal.with_name(journal.name+".publication.json")
    if publication.exists():
        # Gate E handles the already prepared publication, including lost completion receipt.
        out=resume_publication(lab,state,op,owner,publication,fail_at)
        data["completed"]=out["completed"]; save_atomic(journal,data); return data
    check(state.owns(op,owner) and lab.head(state.path)==data["claim"],"No current exclusive claim")
    check(state.read()["checkpoint"]==data["baseline"],"Release checkpoint changed")
    p,o=data["private_start"],data["public_start"]
    before,intended=decode(data["public_before"]),decode(data["intended"])
    check(lab.clean(lab.private) and lab.clean(lab.public),"Interrupted or dirty working tree requires review")
    check(ref(lab,lab.public,"upstream","refs/heads/"+lab.public_branch)==o,"Upstream advanced during release")
    # Recognize the expected canonical commit by parent, tree and message if its receipt is absent.
    c=ensure_commit(lab,lab.public,o,before,tree_digest(intended),intended,data["message"],data["public_result"])
    public_graph(lab,lab.public,c)
    interrupt(fail_at,"after-canonical-commit")
    data["public_result"]=c; save_atomic(journal,data)
    fetch_public(lab)
    interrupt(fail_at,"after-canonical-fetch")
    actual=lab.head(lab.private)
    if actual==p:
        if c!=o:
            # Journal owns integration-note receipt, so temporarily use an empty hook directory
            # to exercise the exact interruption window between commit and note.
            nohooks=lab.root/"empty-hooks"; nohooks.mkdir(exist_ok=True)
            lab.git(lab.private,"-c","core.hooksPath="+str(nohooks),"merge","--no-ff",c,"-m","Integrate canonical release")
        actual=lab.head(lab.private)
    elif data["private_result"] is not None:
        check(actual==data["private_result"],"Private integration changed")
    else:
        check(parents(lab,lab.private,actual)==[p,c],"Unexpected private integration")
    check(projected(lab.tree(lab.private,actual))==intended and lab.tree(lab.private,actual)==lab.tree(lab.private,p),"Integration changed private snapshot")
    interrupt(fail_at,"after-private-merge")
    if actual!=p: mark_private(lab,lab.private,actual)
    interrupt(fail_at,"after-integration-note")
    data["private_result"]=actual; save_atomic(journal,data)
    prepare_publication(lab,state,op,owner,publication)
    interrupt(fail_at,"after-publication-prepare")
    out=resume_publication(lab,state,op,owner,publication,fail_at)
    data["completed"]=out["completed"]; save_atomic(journal,data); return data

