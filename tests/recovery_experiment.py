"""Experimental, single-branch, resumable two-repository operation.
Journal lives outside both Git worktrees. It stores eligible product bytes and a private-tree digest, not excluded-file bytes.
Do not use on real repositories. Not a distributed transaction.
"""
from __future__ import annotations
import base64
import hashlib
import json
import os
from pathlib import Path
from lab import check
from sync_experiment import plan, apply, projected, public_tree, validate_eligible, excluded, validate_destinations

PRIVATE_MESSAGE="Synchronize reviewed public changes"
PUBLIC_MESSAGE="Synchronize product changes"

class Interrupted(RuntimeError):
    pass

def save_atomic(path, data):
    tmp=path.with_suffix(".tmp")
    with os.fdopen(os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600),"w",encoding="utf-8") as f:
        json.dump(data,f,indent=2,sort_keys=True)
        f.write("\n"); f.flush(); os.fsync(f.fileno())
    os.replace(tmp,path)

def encode(tree):
    return {path:base64.b64encode(data).decode("ascii") for path,data in tree.items()}

def decode(tree):
    return {path:base64.b64decode(data,validate=True) for path,data in tree.items()}

def tree_digest(tree):
    entries=[(path,hashlib.sha256(data).hexdigest()) for path,data in sorted(tree.items())]
    return hashlib.sha256(json.dumps(entries,ensure_ascii=True,separators=(",",":")).encode()).hexdigest()

def remote_tip(lab, repo, remote, branch):
    raw=lab.text(repo,"ls-remote","--heads",remote,"refs/heads/"+branch)
    check(bool(raw),"Expected remote branch does not exist")
    return raw.split()[0]

def interrupt(fail_at,label):
    if fail_at==label: raise Interrupted(label)

def prepare(lab, journal, resolutions=None):
    check(not journal.exists(),"Journal already exists; resume it")
    check(lab.text(lab.private,"remote","get-url","--push","private")==str(lab.remote_private),
          "Unexpected private destination")
    check(lab.text(lab.public,"remote","get-url","--push","origin")==str(lab.origin),
          "Unexpected public destination")
    proposal=plan(lab,resolutions)
    p,o=proposal["start_private"],proposal["start_public"]
    check(lab.clean(lab.private) and lab.clean(lab.public),"Durable experiment requires clean worktrees")
    rp=remote_tip(lab,lab.private,"private",lab.private_branch)
    ro=remote_tip(lab,lab.public,"origin",lab.public_branch)
    check(lab.ancestor(lab.private,rp,p) and lab.ancestor(lab.public,ro,o),"Remote tip not integrated")
    result={k:proposal[k] for k in ("start_private","start_public","checkpoint")}
    result.update(remote_private=rp,remote_public=ro,
                  private_branch=lab.private_branch,public_branch=lab.public_branch,
                  private_path=str(lab.private),public_path=str(lab.public),
                  private_url=lab.text(lab.private,"remote","get-url","--push","private"),
                  public_url=lab.text(lab.public,"remote","get-url","--push","origin"),
                  private_expected_digest=tree_digest({p:b for p,b in proposal["private_full"].items() if excluded(p)}|proposal["merged"]),ours=encode(proposal["ours"]),
                  theirs=encode(proposal["theirs"]),merged=encode(proposal["merged"]),
                  private_result=None,public_result=None,completed=False)
    save_atomic(journal,result)
    return result

def ensure_commit(lab, repo, start, before, expected_digest, merged, message, receipt):
    actual=lab.head(repo)
    check(lab.clean(repo),"Interrupted or dirty working tree needs manual review")
    if actual==start:
        check(receipt in (None,start),"Recorded commit no longer checked out")
        apply(lab,repo,before,merged,message)
        actual=lab.head(repo)
    elif receipt is not None:
        check(actual==receipt,"Unexpected committed head after recorded result")
    else:
        # Receipt may be missing only if the expected single operation commit succeeded.
        check(lab.text(repo,"rev-list","--parents","-n","1",actual).split()==[actual,start],
              "Unrecorded head is not the expected single child")
        raw=lab.git(repo,"cat-file","commit",actual).stdout.split(b"\n\n",1)[1]
        check(raw.rstrip(b"\n")==message.encode("utf-8").rstrip(b"\n"),
              "Unexpected unrecorded commit message")
    check(tree_digest(lab.tree(repo,actual))==expected_digest,"Unexpected committed tree; refuse recovery")
    return actual

def ensure_push(lab, repo, remote, branch, before, expected):
    actual=remote_tip(lab,repo,remote,branch)
    if actual==expected: return
    check(actual==before,"Remote advanced unexpectedly; manual reconciliation required")
    check(lab.ancestor(repo,actual,expected),"Non-fast-forward publication refused")
    # Native Git ref update rejects competing non-fast-forward pushes.
    lab.git(repo,"push",remote,f"{expected}:refs/heads/{branch}")
    check(remote_tip(lab,repo,remote,branch)==expected,"Remote tip changed during push")

def resume(lab,journal,fail_at=None):
    data=json.loads(journal.read_text(encoding="utf-8"))
    check((str(lab.private),str(lab.public),lab.private_branch,lab.public_branch)==
          (data["private_path"],data["public_path"],data["private_branch"],data["public_branch"]),"Journal workspace/branch mismatch")
    for repo,remote,branch,url in [(lab.private,"private",lab.private_branch,data["private_url"]),
                                  (lab.public,"origin",lab.public_branch,data["public_url"])]:
        check(lab.text(repo,"remote","get-url","--push",remote)==url,"Push destination changed")
        check(lab.text(repo,"symbolic-ref","--short","HEAD")==branch,"Journal branch mismatch")
    merged=validate_eligible(decode(data["merged"]))
    # Reject unexpected remote movement before editing either local tree.
    for repo,remote,branch,start,receipt in [
        (lab.private,"private",lab.private_branch,data["remote_private"],data["private_result"]),
        (lab.public,"origin",lab.public_branch,data["remote_public"],data["public_result"])]:
        tip=remote_tip(lab,repo,remote,branch)
        check(tip in (start,receipt),"Remote advanced unexpectedly; manual reconciliation required")
    if data["completed"]:
        check(lab.checkpoint()["private"]==data["private_result"] and lab.checkpoint()["public"]==data["public_result"],
              "Completed journal checkpoint mismatch")
        check(lab.head(lab.private)==data["private_result"] and lab.head(lab.public)==data["public_result"],"Completed journal heads changed")
        check(remote_tip(lab,lab.private,"private",lab.private_branch)==data["private_result"] and
              remote_tip(lab,lab.public,"origin",lab.public_branch)==data["public_result"],"Completed journal remote changed")
        return data
    final_state={"private":data["private_result"],"public":data["public_result"],
                 "private_branch":lab.private_branch,"public_branch":lab.public_branch}
    check(lab.checkpoint() in (data["checkpoint"],final_state),"Checkpoint advanced independently")
    # Preflight BOTH sides before either can write, including ignored entries
    # created since preparation. apply() rechecks immediately before writing.
    for repo,start,before in [(lab.private,data["start_private"],decode(data["ours"])),
                              (lab.public,data["start_public"],decode(data["theirs"]))]:
        if lab.head(repo)==start:
            validate_destinations(repo,before,merged)
    p=ensure_commit(lab,lab.private,data["start_private"],decode(data["ours"]),data["private_expected_digest"],merged,
                    PRIVATE_MESSAGE,data["private_result"])
    interrupt(fail_at,"after-private-commit")
    data["private_result"]=p; save_atomic(journal,data)
    o=ensure_commit(lab,lab.public,data["start_public"],decode(data["theirs"]),tree_digest(merged),merged,
                    PUBLIC_MESSAGE,data["public_result"])
    interrupt(fail_at,"after-public-commit")
    data["public_result"]=o; save_atomic(journal,data)
    ensure_push(lab,lab.private,"private",lab.private_branch,data["remote_private"],p)
    interrupt(fail_at,"after-private-push")
    interrupt(fail_at,"before-public-push")
    ensure_push(lab,lab.public,"origin",lab.public_branch,data["remote_public"],o)
    interrupt(fail_at,"after-public-push")
    check(projected(lab.tree(lab.private))==public_tree(lab.tree(lab.public)),"Final trees differ")
    save_atomic(lab.state,{"private":p,"public":o,"private_branch":lab.private_branch,"public_branch":lab.public_branch})
    interrupt(fail_at,"after-checkpoint")
    data["completed"]=True; save_atomic(journal,data)
    return data

