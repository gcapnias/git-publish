"""Experimental shared checkpoint and exclusive claim using a private-only Git branch."""
from __future__ import annotations
import copy
import json
from pathlib import Path
from lab import check
from recovery_experiment import save_atomic, remote_tip, prepare, resume
from sync_experiment import projected, public_tree

BRANCH="gitpublish-state"

class SharedState:
    def __init__(self,lab,path):
        self.lab=lab; self.path=path
    @classmethod
    def bootstrap(cls,lab,path):
        lab.git(None,"clone","--no-local",lab.remote_private,path)
        lab.settings(path,"state-owner")
        lab.git(path,"remote","rename","origin","private")
        lab.git(path,"switch","--orphan",BRANCH)
        state=cls(lab,path)
        state.write({"status":"idle","checkpoint":lab.checkpoint(),"last_operation":None})
        lab.commit(path,"Initialize private synchronization state")
        lab.git(path,"push","-u","private",BRANCH)
        return state
    @classmethod
    def clone(cls,lab,path):
        lab.git(None,"clone","--no-local","--branch",BRANCH,lab.remote_private,path)
        lab.settings(path,"state-participant")
        lab.git(path,"remote","rename","origin","private")
        return cls(lab,path)
    def write(self,data):
        save_atomic(self.path/"state.json",data)
    def read(self):
        return json.loads((self.path/"state.json").read_text(encoding="utf-8"))
    def refresh(self):
        self.lab.git(self.path,"fetch","private",BRANCH)
        # Disposable state checkout only; never reset a developer's product worktree.
        self.lab.git(self.path,"reset","--hard","FETCH_HEAD")
        return self.read()
    def claim(self,operation,owner):
        current=self.read()
        if current["status"]!="idle": return False
        self.write({"status":"busy","checkpoint":current["checkpoint"],
                    "operation":operation,"owner":owner,"last_operation":current["last_operation"]})
        self.lab.commit(self.path,"Claim serialized synchronization operation")
        # No force: competing siblings of the same ledger head cannot both win.
        return self.lab.git(self.path,"push","private",f"HEAD:refs/heads/{BRANCH}",allowed=(0,1)).returncode==0
    def owns(self,operation,owner):
        current=self.read()
        return current.get("status")=="busy" and current.get("operation")==operation and current.get("owner")==owner and \
            remote_tip(self.lab,self.path,"private",BRANCH)==self.lab.head(self.path)
    def prepare_claimed(self,operation,owner,journal):
        check(self.owns(operation,owner),"No current exclusive claim")
        check(self.read()["checkpoint"]==self.lab.checkpoint(),"Claim checkpoint mismatch")
        return prepare(self.lab,journal)
    def resume_claimed(self,operation,owner,journal,fail_at=None):
        check(self.owns(operation,owner),"No current exclusive claim")
        return resume(self.lab,journal,fail_at)
    def finish(self,operation,owner,checkpoint):
        check(self.owns(operation,owner),"No current exclusive claim")
        for remote,branch,key in [(self.lab.remote_private,checkpoint["private_branch"],"private"),
                                  (self.lab.origin,checkpoint["public_branch"],"public")]:
            check(self.lab.tip(remote,branch)==checkpoint[key],"Remote differs from completed checkpoint")
        check(projected(self.lab.tree(self.lab.private,checkpoint["private"]))==
              public_tree(self.lab.tree(self.lab.public,checkpoint["public"])),"Checkpoint trees differ")
        self.write({"status":"idle","checkpoint":checkpoint,"last_operation":operation})
        self.lab.commit(self.path,"Record synchronized pair and release claim")
        self.lab.git(self.path,"push","private",f"HEAD:refs/heads/{BRANCH}")

def adopt_checkpoint(lab,state):
    check(state["status"]=="idle","State is busy")
    cp=state["checkpoint"]
    for repo,key in [(lab.private,"private"),(lab.public,"public")]:
        check(lab.ancestor(repo,cp[key],lab.head(repo)),"Fetch/merge checkpoint commit first")
    check(projected(lab.tree(lab.private,cp["private"]))==public_tree(lab.tree(lab.public,cp["public"])),
          "Shared checkpoint mismatch")
    save_atomic(lab.state,cp)

def second_developer(alice,name):
    """Independent Git clones of the same two remotes; no common Git database."""
    bob=copy.copy(alice)
    bob.root=alice.root/name
    bob.root.mkdir(exist_ok=False)
    bob.log=bob.root/"commands.jsonl"
    bob.private=bob.root/"main"
    bob.public=bob.root/"local-main"
    bob.state=bob.root/"checkpoint.json"
    alice.git(None,"clone","--no-local",alice.remote_private,bob.private)
    alice.git(None,"clone","--no-local",alice.origin,bob.public)
    bob.settings(bob.private,name)
    bob.settings(bob.public,name+"-publisher")
    bob.git(bob.private,"remote","rename","origin","private")
    bob.git(bob.private,"config","remote.pushDefault","private")
    adopt_checkpoint(bob,{"status":"idle","checkpoint":alice.checkpoint()})
    return bob
