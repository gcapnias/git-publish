"""Alternative architecture: canonical public ancestry and private commit notes.
Only for disposable fixture repositories; not integrated with the Gate C journal.
"""
from __future__ import annotations
import shlex
import sys
from pathlib import Path
from lab import check
from sync_experiment import excluded, projected, public_tree
from classification_hook import classify, changed_paths

NOTES="refs/notes/gitpublish"

def note_map(lab,repo):
    rows=lab.text(repo,"notes","--ref=gitpublish","list").splitlines()
    result={}
    for row in rows:
        _,commit=row.split()
        result[commit]=lab.text(repo,"notes","--ref=gitpublish","show",commit)
    return result

def mark_private(lab,repo,commit="HEAD"):
    oid=lab.text(repo,"rev-parse",commit)
    notes=note_map(lab,repo)
    if oid in notes:
        check(notes[oid]=="Private","Inconsistent note, review required")
    else:
        lab.git(repo,"notes","--ref=gitpublish","add","-m","Private",oid)
    return oid

def install_classification_hooks(lab):
    hooks=lab.private/".git/hooks"
    # This fixture uses POSIX wrappers; Windows Git hook portability is untested.
    for phase in ("pre-commit","post-commit"):
        hook=hooks/phase
        hook.write_text("#!/bin/sh\nexec "+shlex.quote(sys.executable)+" "+
                        shlex.quote(str(Path(__file__).with_name("classification_hook.py").resolve()))+
                        " "+phase+"\n",encoding="utf-8")
        hook.chmod(0o755)

def parents(lab,repo,commit):
    return lab.text(repo,"rev-list","--parents","-n","1",commit).split()[1:]

def delta_paths(lab,repo,commit):
    ps=parents(lab,repo,commit)
    if ps:
        return changed_paths(lab.git(repo,"diff","--name-only","--no-renames","-z",ps[0],commit,"--").stdout)
    return changed_paths(lab.git(repo,"diff-tree","--root","--no-commit-id","-r","--name-only","--no-renames","-z",commit).stdout)

def public_graph(lab,repo,tip):
    """Validate entire public candidate ancestry, not just its diff or current tree."""
    notes=note_map(lab,repo)
    commits=lab.text(repo,"rev-list",tip).splitlines()
    for c in commits:
        check(c not in notes,"A classified private commit is in the public graph: "+c)
        public_tree(lab.tree(repo,c))
        check(b"PRIVATE_SENTINEL" not in lab.git(repo,"cat-file","commit",c).stdout,
              "Synthetic private metadata in candidate history")
    return set(commits)

def verify_range(lab,base,public_tip,fix_missing=False):
    """Read-only classification by default. Repair only unambiguous missing private notes."""
    repo=lab.private
    head=lab.head(repo)
    check(lab.ancestor(repo,base,head),"Invalid private verification baseline")
    public_commits=public_graph(lab,repo,public_tip)
    notes=note_map(lab,repo)
    rows=[]; errors=[]; repair=[]
    for c in lab.text(repo,"rev-list","--reverse","--topo-order",base+".."+head).splitlines():
        ps=parents(lab,repo,c)
        kind=classify(delta_paths(lab,repo,c))
        note=notes.get(c)
        error=None
        if c in public_commits:
            if kind not in ("public","empty"): error="PUBLIC_GRAPH_PATHS"
            category="canonical-public"
        elif len(ps)>1:
            # Only narrowly proven public integration merges are accepted.
            category="private-integration"
            if len(ps)==2 and ps[1] in public_commits and kind in ("public","empty"):
                if note!="Private": error="MISSING_INTEGRATION_NOTE" if note is None else "INVALID_NOTE"
            elif len(ps)==2 and getattr(lab,"allow_clean_private_merges",False):
                # Gate F opt-in: accept only the native clean two-parent merge tree,
                # not an arbitrary human resolution. Each new ancestor is checked separately.
                category="private-clean-merge"
                merged=lab.git(repo,"merge-tree","--write-tree",*ps,allowed=(0,1))
                if merged.returncode or merged.stdout.decode().splitlines()[0]!=lab.text(repo,"rev-parse",c+"^{tree}"):
                    error="UNSUPPORTED_MERGE"
                elif note!="Private": error="MISSING_INTEGRATION_NOTE" if note is None else "INVALID_NOTE"
            else: error="UNSUPPORTED_MERGE"
        elif kind=="mixed":
            category="invalid"
            error="MIXED_COMMIT"
        elif kind=="private":
            category="private"
            if note is None: error="MISSING_PRIVATE_NOTE"; repair.append(c)
            elif note!="Private": error="INVALID_NOTE"
        elif kind=="public":
            # A public-only delta on private ancestry is not an exportable commit object.
            category="private-history-public-delta"
            if note is not None: error="PUBLIC_DELTA_WITH_PRIVATE_NOTE"
            # Inspect the eligible snapshot, not only its path list.
            projected(lab.tree(repo,c))
        else:
            category="empty-private-history"
            error="UNCLASSIFIED_EMPTY_COMMIT"
        row={"commit":c,"classification":category,"note":note,"error":error}
        rows.append(row)
        if error: errors.append(row)
    if fix_missing and errors and all(r["error"]=="MISSING_PRIVATE_NOTE" for r in errors):
        for c in repair: mark_private(lab,repo,c)
        return verify_range(lab,base,public_tip)
    return {"ok":not errors,"baseline":base,"head":head,"public_tip":public_tip,"commits":rows,"errors":errors}

def fetch_public(lab):
    """Only public objects flow into private; no private objects enter public."""
    lab.git(lab.private,"fetch","--no-tags",lab.public,"refs/heads/"+lab.public_branch)
    fetched=lab.text(lab.private,"rev-parse","FETCH_HEAD")
    check(fetched==lab.head(lab.public),"Unexpected public fetch tip")
    return fetched

def merge_public(lab,tip):
    public_graph(lab,lab.private,tip)
    if lab.ancestor(lab.private,tip,lab.head(lab.private)):
        return lab.head(lab.private)
    before=lab.head(lab.private)
    lab.git(lab.private,"merge","--no-ff",tip,"-m","Integrate canonical public history")
    merged=lab.head(lab.private)
    check(parents(lab,lab.private,merged)==[before,tip],"Unexpected integration ancestry")
    mark_private(lab,lab.private,merged)
    return merged

def canonical_commit_from_staged(lab,message):
    """Transfer staged public changes, commit on the clean public ancestry, then merge exact object.
    Experimental explicit orchestration, not a native commit hook or a crash-safe transaction.
    """
    check("PRIVATE_SENTINEL" not in message,"Synthetic private commit message")
    repo=lab.private
    before=lab.head(repo)
    current_public=lab.head(lab.public)
    check(lab.ancestor(repo,current_public,before),"Public ancestry must be merged first")
    check(projected(lab.tree(repo,before))==lab.tree(lab.public),"Unreconciled public content")
    check(lab.clean(lab.public),"Public worktree dirty")
    check(lab.git(repo,"diff","--quiet",allowed=(0,1)).returncode==0,"Unstaged changes would be lost")
    paths=changed_paths(lab.git(repo,"diff","--cached","--name-only","--no-renames","-z","--").stdout)
    check(classify(paths)=="public","Only staged public changes can be routed")
    staged=lab.text(repo,"write-tree")
    intended=projected(lab.tree(repo,staged))
    patch=lab.root/"public-staged.patch"
    patch.write_bytes(lab.git(repo,"diff","--cached","--binary","--full-index","--no-renames","--").stdout)
    lab.git(lab.public,"apply","--index","--check",patch)
    lab.git(lab.public,"apply","--index",patch)
    lab.git(lab.public,"commit","-m",message)
    tip=lab.head(lab.public)
    check(lab.tree(lab.public,tip)==intended,"Public commit does not match staged product tree")
    public_graph(lab,lab.public,tip)
    # This explicit fixture operation clears only changes verified in the canonical commit.
    lab.git(repo,"--literal-pathspecs","restore","--source=HEAD","--staged","--worktree","--",*paths)
    check(lab.head(repo)==before,"Private head changed unexpectedly")
    fetch_public(lab)
    merge_public(lab,tip)
    check(projected(lab.tree(repo))==intended,"Staged product changes lost")
    return tip

def verified_push(lab,baseline):
    """Mandatory verification gate for this alternative publication experiment."""
    tip=fetch_public(lab)
    result=verify_range(lab,baseline,tip)
    check(result["ok"],"Verification refused: "+",".join(r["error"] for r in result["errors"]))
    check(lab.ancestor(lab.private,tip,lab.head(lab.private)),"Public commit is not integrated into private")
    check(projected(lab.tree(lab.private))==public_tree(lab.tree(lab.public)),"Product content not reconciled")
    check(lab.text(lab.private,"remote","get-url","--push","private")==str(lab.remote_private),"Unexpected private destination")
    check(lab.text(lab.public,"remote","get-url","--push","origin")==str(lab.origin),"Unexpected public destination")
    public_graph(lab,lab.public,tip)
    lab.push_private()
    if note_map(lab,lab.private):
        lab.git(lab.private,"push","private",NOTES+":"+NOTES)
    lab.push_public()
    return result
