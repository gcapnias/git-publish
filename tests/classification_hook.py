"""Experimental native Git hook implementation for isolated lab repositories."""
from __future__ import annotations
import subprocess
import sys
from sync_experiment import excluded

def git(*args):
    return subprocess.check_output(["git",*args])

def classify(paths):
    if not paths: return "empty"
    kinds={excluded(p) for p in paths}
    return "mixed" if len(kinds)>1 else ("private" if True in kinds else "public")

def changed_paths(data):
    return [p.decode("utf-8") for p in data.split(b"\0") if p]

def main():
    phase=sys.argv[1]
    if phase=="pre-commit":
        paths=changed_paths(git("diff","--cached","--name-only","--no-renames","-z","--"))
        if classify(paths)=="mixed":
            print("GitPublish lab: mixed public/private commit rejected",file=sys.stderr)
            return 1
    elif phase=="post-commit":
        parents=git("rev-list","--parents","-n","1","HEAD").decode().split()
        if len(parents)>2:
            kind="private"
        elif len(parents)==2:
            kind=classify(changed_paths(git("diff","--name-only","--no-renames","-z",parents[1],parents[0],"--")))
        else:
            kind=classify(changed_paths(git("diff-tree","--root","--no-commit-id","-r","--name-only","--no-renames","-z","HEAD")))
        if kind=="private":
            subprocess.check_call(["git","notes","--ref=gitpublish","add","-m","Private","HEAD"])
    else: raise ValueError(phase)
    return 0

if __name__=="__main__":
    sys.exit(main())
