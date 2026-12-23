"""Experimental committed-tree reconciliation. NOT a production synchronization tool."""
from __future__ import annotations
from pathlib import Path
import tempfile
import stat
from lab import FILTER, check

PREFIXES=(".beads/",".claude/","archive/","docs/adr/","docs/agents/")
def excluded(path):
    path=path.casefold()
    return path==".gitpublishignore" or any(path==prefix[:-1] or path.startswith(prefix) for prefix in PREFIXES)

def validate_eligible(tree):
    for path,data in tree.items():
        check(b"PRIVATE_SENTINEL" not in data,"Synthetic disclosure marker: "+path)
        check(b"\0" not in data,"Unsupported binary content: "+path)
        try: data.decode("utf-8")
        except UnicodeDecodeError: raise AssertionError("Unsupported non-UTF-8 content: "+path)
        check(not data.startswith(b"version https://git-lfs.github.com/spec/v1\n"),"Unsupported Git LFS pointer: "+path)
    return tree

def projected(tree):
    check(tree.get(".gitpublishignore")==FILTER,"This prototype accepts only the fixed lab filter")
    return validate_eligible({p:b for p,b in tree.items() if not excluded(p)})

def public_tree(tree):
    check(not any(excluded(p) for p in tree),"Public tree contains a reserved path")
    return validate_eligible(tree)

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

def plan(lab, resolutions=None):
    """Plan all changes before writing. Resolutions are explicit path->bytes/None."""
    state=lab.checkpoint()
    check(state["private_branch"]==lab.private_branch and state["public_branch"]==lab.public_branch,
          "Checkpoint branch pairing mismatch")
    p=lab.head(lab.private); o=lab.head(lab.public)
    for repo, old, current, branch in ((lab.private,state["private"],p,lab.private_branch),
                                       (lab.public,state["public"],o,lab.public_branch)):
        check(lab.text(repo,"symbolic-ref","--short","HEAD")==branch,"Unexpected branch")
        check(not lab.git(repo,"ls-files","-u").stdout,"Unmerged index")
        for marker in ("MERGE_HEAD","CHERRY_PICK_HEAD","REVERT_HEAD"):
            check(lab.git(repo,"rev-parse","--verify","-q",marker,allowed=(0,1)).returncode!=0,
                  "Git operation in progress: "+marker)
        check(lab.ancestor(repo,old,current),"Checkpoint not in branch history")
    base_full=lab.tree(lab.private,state["private"])
    base=projected(base_full)
    check(base==public_tree(lab.tree(lab.public,state["public"])),"Invalid checkpoint")
    private_full=lab.tree(lab.private,p)
    ours=projected(private_full)
    # Detect private-to-public transitions recognised by Git's rename/copy heuristic.
    # This is not a general confidentiality scanner: edited or historical content may evade it.
    raw=lab.git(lab.private,"diff","--name-status","-z","-M","-C","--find-copies-harder",
                state["private"],p).stdout.split(b"\0")
    i=0
    while i<len(raw) and raw[i]:
        status=raw[i].decode(); i+=1
        source=raw[i].decode(); i+=1
        if status.startswith(("R","C")):
            dest=raw[i].decode(); i+=1
            check(not (excluded(source) and not excluded(dest)), "Private-to-public rename/copy requires review")
    protected_data={data for path,data in base_full.items() if excluded(path)}
    protected_data|={data for path,data in private_full.items() if excluded(path)}
    check(not any(data in protected_data for path,data in ours.items() if base.get(path)!=data),
          "Exact protected content copied to public path")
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
    folded={}
    for path in sorted(names):
        parts=path.split("/")
        for i in range(1,len(parts)+1):
            prefix="/".join(parts[:i])
            previous=folded.setdefault(prefix.casefold(),prefix)
            check(previous==prefix,"Case-insensitive path collision")
        check(not any("/".join(parts[:i]) in names for i in range(1,len(parts))),
              "File/directory collision")
    validate_eligible(merged)
    for repo,before in ((lab.private,ours),(lab.public,theirs)):
        validate_destinations(repo,before,merged)
    if merged!=ours: check(lab.clean(lab.private),"Private import requires clean tracked/untracked state")
    if merged!=theirs: check(lab.clean(lab.public),"Public destination must be clean")
    check(lab.head(lab.private)==p and lab.head(lab.public)==o,"Heads changed during planning")
    return {"start_private":p,"start_public":o,"checkpoint":state,"private_full":private_full,
            "ours":ours,"theirs":theirs,"merged":merged}

def reconcile(lab, resolutions=None):
    proposal=plan(lab,resolutions)
    ours,theirs,merged=(proposal[k] for k in ("ours","theirs","merged"))
    # No automatic push. This is deliberately not a cross-repository atomic transaction.
    apply(lab,lab.private,ours,merged,"Synchronize reviewed public changes")
    apply(lab,lab.public,theirs,merged,"Synchronize product changes")
    check(projected(lab.tree(lab.private))==public_tree(lab.tree(lab.public)),"Reconciliation invariant failed")
    return lab.save_checkpoint()

def validate_destinations(repo,before,after):
    """Check all changed paths without following symlinks or junctions.

    A tracked regular parent may be deleted by this same plan before a
    nested file is created. This is a cooperative fixture preflight, not
    protection against concurrent filesystem replacement.
    """
    repo=Path(repo)
    removed=before.keys()-after.keys()
    check(not repo.is_symlink() and not repo.is_junction(),"Unsafe checkout root")
    changes=sorted(p for p in before.keys()|after.keys() if before.get(p)!=after.get(p))
    for path in changes:
        parts=path.split("/")
        check(all(part and part not in (".","..") and part.casefold()!=".git"
                  and "\\" not in part and ":" not in part for part in parts),
              "Unsupported destination path: "+path)
        # Inspect ancestors top-down; never probe through an unsafe parent.
        parent_deleted=False
        for i in range(1,len(parts)):
            rel="/".join(parts[:i]); parent=repo/rel
            check(not parent.is_symlink() and not parent.is_junction(),
                  "Unexpected destination parent: "+path)
            try: mode=parent.lstat().st_mode
            except FileNotFoundError: break
            if stat.S_ISDIR(mode): continue
            check(stat.S_ISREG(mode) and rel in removed and path in after and path not in before,
                  "Unexpected destination parent: "+path)
            parent_deleted=True
            break
        if parent_deleted: continue
        target=repo/path
        check(not target.is_symlink() and not target.is_junction(),
              "Unexpected destination path: "+path)
        try: info=target.lstat()
        except FileNotFoundError:
            check(path not in before,"Missing tracked destination: "+path)
            continue
        check(stat.S_ISREG(info.st_mode),"Unexpected destination path: "+path)
        # A case-insensitive filesystem may resolve the new spelling to a
        # tracked leaf scheduled for deletion. Accept only the actual old
        # directory entry, never a separate ignored file or a symlink.
        if path not in before:
            aliases=[old for old in removed if old.casefold()==path.casefold()
                     and Path(old).parent.as_posix()==Path(path).parent.as_posix()]
            case_alias=False
            if len(aliases)==1:
                old=repo/aliases[0]
                entries={entry.name for entry in target.parent.iterdir()}
                case_alias=(old.name in entries and target.name not in entries
                            and not old.is_symlink() and not old.is_junction()
                            and old.is_file() and target.samefile(old))
            check(case_alias,"Unexpected destination path: "+path)
        if path in after:
            check(info.st_nlink==1,"Unexpected hardlinked destination: "+path)

def apply(lab,repo,before,after,message):
    if before==after: return
    validate_destinations(repo,before,after)
    changes=sorted(p for p in before.keys()|after.keys() if before.get(p)!=after.get(p))
    # Remove old names first to make case-only renames possible. Windows still needs validation.
    for p in sorted((p for p in changes if p not in after), key=lambda x:(-x.count("/"),x)):
        path=repo/p
        path.unlink()
        lab.git(repo,"--literal-pathspecs","add","-A","--",p)
    for p in (p for p in changes if p in after):
        lab.write(repo,p,after[p])
        lab.git(repo,"--literal-pathspecs","add","-A","--",p)
    lab.git(repo,"commit","--cleanup=verbatim","-m",message)

