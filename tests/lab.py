"""Disposable Git fixture and command recorder. No network or external dependencies."""
from __future__ import annotations
import json
import copy
import hashlib
import re
import os
from pathlib import Path
import subprocess

FILTER = b"/.beads/\n/.claude/\n/archive/\n/docs/adr/\n/docs/agents/\n/.gitpublishignore\n"
PRIVATE = {
    ".claude/skills/sample/SKILL.md": b"PRIVATE_SENTINEL skill\n",
    ".beads/state.json": b'{"value":"PRIVATE_SENTINEL beads"}\n',
    "archive/research/notes.md": b"PRIVATE_SENTINEL research\n",
    "docs/adr/001.md": b"PRIVATE_SENTINEL architecture\n",
    "docs/agents/guide.md": b"PRIVATE_SENTINEL agent guide\n",
    ".gitpublishignore": FILTER,
}
PRODUCT = {
    "src/Service.cs": b"// first: base\n// preserve 1\n// preserve 2\n// preserve 3\n// preserve 4\n// last: base\n",
    "src/Controller.cs": b"// controller: base\n",
    "tests/ServiceTests.cs": b"// existing test\n",
    "README.md": b"# Test product\n",
    "docs/usage.md": b"Usage guide\n",
    ".gitignore": b"/.scratch/\n",
}

def check(value, message):
    if not value:
        raise AssertionError(message)

class Lab:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=False)
        self.log = self.root / "commands.jsonl"
        self.origin = self.root / "remotes/origin.git"
        self.remote_private = self.root / "remotes/private.git"
        self.private = self.root / "alice/main"
        self.public = self.root / "alice/local-main"
        self.client = self.root / "client"
        self.state = self.root / "checkpoint.json"
        self.private_branch = self.public_branch = "main"
        self.env = {k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    def git(self, repo, *args, allowed=(0,)):
        cmd=["git", "-c", "core.autocrlf=false", "-c", "protocol.file.allow=always"]
        if repo is not None:
            cmd += ["-C", str(repo)]
        cmd += list(map(str,args))
        p=subprocess.run(cmd, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        with self.log.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"command":cmd,"exit":p.returncode,
                                "stdout":p.stdout.decode("utf-8","replace"),
                                "stderr":p.stderr.decode("utf-8","replace")})+"\n")
        if p.returncode not in allowed:
            raise RuntimeError(f"Git exit {p.returncode}: {cmd!r}\n{p.stderr.decode(errors='replace')}")
        return p
    def text(self, repo, *args):
        return self.git(repo,*args).stdout.decode().strip()
    def head(self, repo):
        return self.text(repo,"rev-parse","HEAD")
    def tip(self, remote, branch="main"):
        return self.text(remote,"rev-parse",f"refs/heads/{branch}")
    def settings(self, repo, name):
        for k,v in {"user.name":name,"user.email":name+"@example.invalid",
                    "commit.gpgsign":"false","core.autocrlf":"false","push.default":"simple"}.items():
            self.git(repo,"config",k,v)
    def write(self, repo, path, content):
        dest=repo/path
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(content)
    def write_tree(self, repo, tree):
        for path, data in tree.items():
            self.write(repo,path,data)
    def commit(self, repo, msg):
        self.git(repo,"add","-A")
        self.git(repo,"commit","-m",msg)
        return self.head(repo)
    def tree(self, repo, rev="HEAD"):
        raw=self.git(repo,"ls-tree","-r","-z","--full-tree",rev).stdout
        result={}
        for entry in raw.split(b"\0"):
            if not entry: continue
            info,path=entry.split(b"\t",1)
            mode,kind,oid=info.split()
            check(mode==b"100644" and kind==b"blob",f"Unsupported file mode: {entry!r}")
            name=path.decode("utf-8")
            check(all(p not in ("",".","..",".git") for p in name.split("/")) and "\\" not in name,
                  f"Unsupported path: {name}")
            result[name]=self.git(repo,"cat-file","blob",oid.decode()).stdout
        return result
    def clean(self, repo):
        return self.git(repo,"status","--porcelain","--untracked-files=all").stdout==b""
    def ancestor(self, repo, a,b):
        return self.git(repo,"merge-base","--is-ancestor",a,b,allowed=(0,1)).returncode==0
    def save_checkpoint(self):
        state={"private":self.head(self.private),"public":self.head(self.public),
               "private_branch":self.private_branch,"public_branch":self.public_branch}
        self.state.write_text(json.dumps(state,indent=2)+"\n",encoding="utf-8")
        return state
    def checkpoint(self):
        return json.loads(self.state.read_text(encoding="utf-8"))
    def setup(self, shared=False):
        self.origin.parent.mkdir()
        for repo in [self.origin,self.remote_private]:
            self.git(None,"init","--bare","--initial-branch=main",repo)
        seed=self.root/"seed"
        self.git(None,"init","--initial-branch=main",seed)
        self.settings(seed,"seed")
        self.write(seed,"README.md",PRODUCT["README.md"])
        self.commit(seed,"Initial public documentation")
        self.write_tree(seed,PRODUCT)
        self.commit(seed,"Initial public product")
        self.git(seed,"remote","add","origin",self.origin)
        self.git(seed,"push","-u","origin","main")
        self.initial_public=self.tip(self.origin)
        self.public.parent.mkdir()
        for repo in [self.public,self.client]:
            self.git(None,"clone","--no-local",self.origin,repo)
            self.settings(repo,"client" if repo==self.client else "publisher")
        if shared:
            self.git(None,"clone","--no-local",self.origin,self.private)
            self.git(self.private,"remote","rename","origin","private")
            self.git(self.private,"remote","set-url","private",self.remote_private)
        else:
            self.git(None,"init","--initial-branch=main",self.private)
            self.git(self.private,"remote","add","private",self.remote_private)
        self.settings(self.private,"corporate")
        if not shared:
            self.write_tree(self.private, self.tree(self.public))
            self.commit(self.private,"Independent product baseline")
        self.write_tree(self.private,PRIVATE)
        self.commit(self.private,"PRIVATE_SENTINEL initial context")
        self.git(self.private,"push","-u","private","main")
        self.git(self.private,"config","remote.pushDefault","private")
        self.write(self.private,".scratch/untracked.txt",b"PRIVATE_SENTINEL scratch\n")
        self.save_checkpoint()
        return self
    def pull_public(self):
        self.git(self.public,"pull","--ff-only")
    def push_public(self):
        self.git(self.public,"push","-u","origin",self.public_branch)
    def push_private(self):
        self.git(self.private,"push")
    def branch_pair(self, name, mode="switch"):
        """Create a pair at this synchronized checkpoint; local experiment only."""
        self.git(self.private,"check-ref-format","--branch",name)
        from sync_experiment import projected
        check(self.checkpoint()["private"]==self.head(self.private)
              and self.checkpoint()["public"]==self.head(self.public), "Branch creation requires a current checkpoint")
        check(projected(self.tree(self.private))==self.tree(self.public),"Branch creation requires corresponding content")
        key=re.sub(r"[^A-Za-z0-9._-]", "-",name)[:40]+"-"+hashlib.sha256(name.encode()).hexdigest()[:12]
        child=copy.copy(self)
        child.private_branch=child.public_branch=name
        child.state=self.root/"checkpoints"/(key+".json")
        child.state.parent.mkdir(exist_ok=True)
        check(not child.state.exists(),"Branch checkpoint already exists")
        if mode=="switch":
            self.git(self.private,"switch","-c",name)
            self.git(self.public,"switch","-c",name)
        elif mode in ("clone","worktree"):
            child.private=self.private.parent/("private-"+key)
            child.public=self.public.parent/("local-"+key)
            self.git(self.private,"worktree","add","-b",name,child.private)
            if mode=="worktree":
                self.git(self.public,"worktree","add","-b",name,child.public)
            else:
                self.git(self.public,"branch",name)
                self.git(self.public,"push","-u","origin",name)
                self.git(None,"clone","--no-local","--branch",name,self.origin,child.public)
                self.settings(child.public,"publisher")
        else: raise ValueError("Unknown pairing mode")
        child.git(child.private,"push","-u","private",name)
        child.git(child.public,"push","-u","origin",name)
        child.save_checkpoint()
        return child
    def select_pair(self):
        self.git(self.private,"switch",self.private_branch)
        self.git(self.public,"switch",self.public_branch)
    def public_history_safe(self):
        from sync_experiment import excluded
        for repo in (self.public,self.origin):
            for commit in self.text(repo,"rev-list","--all").splitlines():
                content=self.tree(repo,commit)
                check(not any(excluded(p) for p in content),f"Excluded path in {commit}")
                check(not any(b"PRIVATE_SENTINEL" in data for data in content.values()),"Private content in public history")
                check(b"PRIVATE_SENTINEL" not in self.git(repo,"cat-file","commit",commit).stdout,
                      "Private commit metadata in public history")
            # Stronger fixture check: even unreachable public commit/blob objects contain no sentinel.
            objects=self.text(repo,"cat-file","--batch-all-objects","--batch-check=%(objectname) %(objecttype)")
            for line in objects.splitlines():
                oid,kind=line.split()
                if kind in ("blob","commit"):
                    check(b"PRIVATE_SENTINEL" not in self.git(repo,"cat-file",kind,oid).stdout,
                          f"Private data in public object {oid}")
