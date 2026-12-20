"""Experimental committed-tree reconciliation. NOT a production synchronization tool."""
from __future__ import annotations
from pathlib import Path
import tempfile
from lab import FILTER, check

PREFIXES=(".beads/",".claude/","archive/","docs/adr/","docs/agents/")
def excluded(path):
    return path==".gitpublishignore" or any(path==prefix[:-1] or path.startswith(prefix) for prefix in PREFIXES)

def projected(tree):
    check(tree.get(".gitpublishignore")==FILTER,"This prototype accepts only the fixed lab filter")
    return {p:b for p,b in tree.items() if not excluded(p)}

def public_tree(tree):
    check(not any(excluded(p) for p in tree),"Public tree contains a reserved path")
    return tree

class Conflict(Exception):
    def __init__(self, conflicts):
        self.paths=conflicts
        super().__init__("Conflicts: "+", ".join(conflicts))

def merge_text(lab, base, ours, theirs):
    # Three plain UTF-8 files only, no private Git object transfer.
    for data in (base,ours,theirs):
        try: data.decode("utf-8")
        except UnicodeDecodeError: return None
        if b"\0" in data: return None
    with tempfile.TemporaryDirectory(dir=lab.root,prefix="merge-") as temp:
        paths=[Path(temp)/name for name in ("ours","base","theirs")]
        for p,data in zip(paths,(ours,base,theirs)): p.write_bytes(data)
        proc=lab.git(None,"merge-file","-p","--",*paths,allowed=tuple(range(128)))
        return proc.stdout if proc.returncode==0 else None

def reconcile(lab, resolutions=None):
    """Plan all changes before writing. Resolutions are explicit path->bytes/None."""
    state=lab.checkpoint()
    p=lab.head(lab.private); o=lab.head(lab.public)
    for repo, old, current in ((lab.private,state["private"],p),(lab.public,state["public"],o)):
        check(lab.text(repo,"symbolic-ref","--short","HEAD")=="main","Unexpected branch")
        check(lab.ancestor(repo,old,current),"Checkpoint not in branch history")
    base=projected(lab.tree(lab.private,state["private"]))
    check(base==public_tree(lab.tree(lab.public,state["public"])),"Invalid checkpoint")
    private_full=lab.tree(lab.private,p)
    ours=projected(private_full)
    theirs=public_tree(lab.tree(lab.public,o))
    merged={}; conflicts=[]
    for path in sorted(base.keys()|ours.keys()|theirs.keys()):
        b,a,c=base.get(path),ours.get(path),theirs.get(path)
        if a==c: result=a
        elif a==b: result=c
        elif c==b: result=a
        elif b is not None and a is not None and c is not None:
            result=merge_text(lab,b,a,c)
            if result is None: conflicts.append(path); continue
        else: conflicts.append(path); continue
        if result is not None: merged[path]=result
    if conflicts:
        if resolutions is None or set(resolutions)!=set(conflicts):
            raise Conflict(conflicts)
        for path,data in resolutions.items():
            if data is not None: merged[path]=data
    elif resolutions:
        raise ValueError("Unexpected resolution")
    # Reject file/directory collisions before modifying either tree.
    names=set(merged)|{path for path in private_full if excluded(path)}
    for path in names:
        parts=path.split("/")
        check(not any("/".join(parts[:i]) in names for i in range(1,len(parts))),
              "File/directory collision")
    if merged!=ours: check(lab.clean(lab.private),"Private import requires clean tracked/untracked state")
    if merged!=theirs: check(lab.clean(lab.public),"Public destination must be clean")
    check(lab.head(lab.private)==p and lab.head(lab.public)==o,"Heads changed during planning")
    # No automatic push. This is deliberately not a cross-repository atomic transaction.
    apply(lab,lab.private,ours,merged,"Synchronize reviewed public changes")
    apply(lab,lab.public,theirs,merged,"Synchronize product changes")
    check(projected(lab.tree(lab.private))==public_tree(lab.tree(lab.public)),"Reconciliation invariant failed")
    return lab.save_checkpoint()

def apply(lab,repo,before,after,message):
    if before==after: return
    changes=sorted(p for p in before.keys()|after.keys() if before.get(p)!=after.get(p))
    for p in changes:
        path=repo/p
        if p in after:
            lab.write(repo,p,after[p])
        else:
            path.unlink()
        lab.git(repo,"--literal-pathspecs","add","-A","--",p)
    lab.git(repo,"commit","-m",message)
