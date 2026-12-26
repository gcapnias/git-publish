"""M6: synthetic two-developer pilot using disposable local bare repositories.

Hosted pilot mode is disabled: isolated public transport cannot authenticate to
private hosted upstreams. This script never writes to hosted repositories.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

VERSION = "0.1.0-alpha.8"
NOTES = "refs/notes/gitpublish"
STATE = "refs/heads/gitpublish-state"
BRANCH = "refs/heads/main"
POLICY = b"/.beads/\n/.claude/\n/archive/\n/docs/adr/\n/docs/agents/\n"

def git(repo, *args, allow_failure=False):
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    p = subprocess.run(["git", "-c", "protocol.ext.allow=never", *args], cwd=repo,
                       env=env, capture_output=True, text=True, timeout=240)
    if p.returncode and not allow_failure:
        raise RuntimeError(f"Git {args[0]} failed (exit {p.returncode}); inspect synthetic checkout locally.")
    return p.returncode, p.stdout.strip()

def g(repo,*args):
    return git(repo,*args)[1]

def gp(repo,*args,allow_failure=False):
    code,raw=git(repo,"publish",*args,"--json",allow_failure=True)
    try: result=json.loads(raw)
    except ValueError: raise RuntimeError(f"GitPublish {args[0]} did not return JSON (exit {code}).") from None
    if code and not allow_failure:
        # CLI's own errors contain no raw Git transport output.
        raise RuntimeError(f"GitPublish {args[0]} failed (exit {code}): {result.get('error','verification refused')}")
    return code,result

def ok(repo,*args):
    return gp(repo,*args)[1]

def check(condition,label):
    if not condition: raise RuntimeError("Pilot assertion failed: "+label)

def refs(root,url):
    output=g(root,"ls-remote","--refs","--",url)
    return dict((name,oid) for oid,name in (r.split("\t") for r in output.splitlines()))

def configure(repo,name):
    for k,v in [("user.name",name),("user.email",name.lower().replace(" ","-")+"@gitpublish.invalid"),
                ("core.autocrlf","false"),("commit.gpgsign","false")]:
        g(repo,"config",k,v)

def create(root,name):
    repo=root/name;repo.mkdir()
    g(repo,"init","--template=","--initial-branch=main")
    configure(repo,name)
    return repo

def clone(root,name,url):
    repo=root/name
    g(root,"clone","--template=","--config","core.autocrlf=false","--no-local","--no-tags","--branch","main","--",url,str(repo))
    configure(repo,name)
    return repo

def commit(repo,path,data,message):
    file=repo/path;file.parent.mkdir(parents=True,exist_ok=True);file.write_bytes(data)
    g(repo,"add","--",path);g(repo,"commit","-m",message)
    return g(repo,"rev-parse","HEAD")

def init(repo,upstream):
    preview=ok(repo,"init","--upstream",upstream,"--dry-run")
    ok(repo,"init","--upstream",upstream,"--approve",preview["planId"])
    ok(repo,"hooks","install")

def notes(repo):
    ok(repo,"notes","fetch");ok(repo,"notes","merge")

def push_private(repo):
    check(ok(repo,"verify")["ok"],"private verification")
    g(repo,"push","--atomic","origin","HEAD:refs/heads/main",NOTES+":"+NOTES)

def pull(repo):
    g(repo,"pull","--ff-only","origin","main");notes(repo)

def apply(repo,action,*args):
    plan=ok(repo,action,"--dry-run",*args)
    return ok(repo,action,"--approve",plan["planId"],*args)

def release(repo,message):
    prepared=apply(repo,"release","--message",message)
    check(prepared["pendingPublication"],"release prepared")
    apply(repo,"push")
    return prepared

def verify_public(root,origin,upstream,expected,private_sha,exact_paths):
    remote_refs=refs(root,upstream)
    check(remote_refs=={BRANCH:expected},"only canonical public branch is advertised")
    private_refs=refs(root,origin)
    check(set(private_refs)=={BRANCH,NOTES,STATE},"private branch, notes and state refs")
    audit=clone(root,"audit-"+expected[:12],upstream)
    check(g(audit,"rev-parse","HEAD")==expected,"canonical SHA matches fresh clone")
    check(set(g(audit,"ls-tree","-r","--name-only","HEAD").splitlines())==exact_paths,"eligible tree")
    reachable={row.split(" ",1)[0] for row in g(audit,"rev-list","--objects","--all").splitlines()}
    check(not reachable.intersection(private_sha+[private_refs[BRANCH],private_refs[NOTES],private_refs[STATE]]),
          "private commits, blob, notes and state are absent from reachable public objects")
    for oid in private_sha:
        check(git(audit,"cat-file","-e",oid,allow_failure=True)[0]!=0,"private object absent in fresh downstream clone")
    for sha in g(audit,"rev-list","--all").splitlines():
        all_paths=g(audit,"ls-tree","-r","--name-only",sha).splitlines()
        check(not any(p.startswith((".claude/",".beads/","archive/","docs/adr/","docs/agents/",".gitpublish")) for p in all_paths),
              "no protected paths in public history")
    return private_refs

def scenario(root,origin,upstream):
    # Only the disposable bare repositories created by local mode are accepted.
    check(origin==str(root/"origin.git") and upstream==str(root/"upstream.git"),"only generated local remotes are supported")
    check(not refs(root,origin) and not refs(root,upstream),"both remotes must be empty")
    seed=create(root,"seed")
    baseline=commit(seed,"product.txt",b"synthetic baseline\n","Synthetic baseline")
    g(seed,"push",upstream,"HEAD:refs/heads/main")
    alice=create(root,"alice")
    g(alice,"remote","add","origin",origin)
    g(alice,"pull",upstream,"main")
    commit(alice,".gitpublishignore",POLICY,"Synthetic reviewed policy")
    g(alice,"push","-u","origin","HEAD:refs/heads/main")
    bob=clone(root,"bob",origin)
    init(alice,upstream);init(bob,upstream)
    a=commit(alice,".claude/context.txt",b"M6_PRIVATE_SYNTHETIC_ALPHA\n","Alice private context")
    a_blob=g(alice,"rev-parse",a+":.claude/context.txt")
    a_product=commit(alice,"src/alice.txt",b"synthetic Alice product\n","Alice product")
    push_private(alice)
    check(refs(root,upstream)=={BRANCH:baseline},"private push leaves client unchanged")
    pull(bob)
    check(g(bob,"notes","--ref=gitpublish","show",a)=="Private","Bob received Alice's note")
    check(ok(bob,"verify")["ok"],"Bob verifies Alice changes")
    b=commit(bob,"docs/adr/decision.md",b"M6_PRIVATE_SYNTHETIC_BETA\n","Bob private decision")
    b_blob=g(bob,"rev-parse",b+":docs/adr/decision.md")
    b_product=commit(bob,"src/bob.txt",b"synthetic Bob product\n","Bob product")
    push_private(bob);pull(alice)
    check(g(alice,"notes","--ref=gitpublish","show",b)=="Private","Alice received Bob's note")
    check(ok(alice,"verify")["ok"],"Alice verifies both developers")
    print("M6 private handoff and two-way note synchronization: PASS",flush=True)
    private=[a,a_blob,a_product,b,b_blob,b_product]
    r1=release(alice,"Synthetic release one")
    paths={"product.txt","src/alice.txt","src/bob.txt"}
    expected=r1["canonicalCommit"]
    check(verify_public(root,origin,upstream,expected,private,paths)[BRANCH]==r1["integrationCommit"],"private integration SHA")
    print("M6 first canonical release and fresh public clone isolation: PASS",flush=True)
    # Test the original second checkout's ability to accept a release created elsewhere.
    pull(bob)
    before=(refs(root,origin),refs(root,upstream),g(bob,"rev-parse","HEAD"))
    code,result=gp(bob,"release","--dry-run",allow_failure=True)
    check(code!=0,"stale local checkpoint cannot approve next release")
    check(before==(refs(root,origin),refs(root,upstream),g(bob,"rev-parse","HEAD")),"stale preview is non-mutating")
    code,result=gp(bob,"import","--dry-run",allow_failure=True)
    if code:
        check("verification failed" in result.get("error","").lower(),
              "existing checkout refusal specifically due to verification")
        print("M6 existing developer checkout convergence: BLOCKED (verification refuses imported private integration)",flush=True)
        convergence="blocked"
        # Separate, freshly initialized checkout is a bounded workaround, not a proof of peer convergence.
        publisher=clone(root,"fresh-publisher",origin)
        init(publisher,upstream);notes(publisher)
        check(ok(publisher,"verify")["ok"],"fresh reviewed baseline verifies")
    else:
        ok(bob,"import","--approve",result["planId"])
        check(ok(bob,"verify")["ok"],"existing checkout adopts public checkpoint")
        publisher=bob;convergence="pass"
        print("M6 existing developer checkout convergence: PASS",flush=True)
    client=clone(root,"client",upstream)
    incoming=commit(client,"client.txt",b"synthetic client edit\n","Synthetic client contribution")
    g(client,"push","origin","HEAD:refs/heads/main")
    apply(publisher,"import")
    check(g(publisher,"show","HEAD:client.txt")=="synthetic client edit","client exact content")
    check(g(publisher,"show","HEAD:.claude/context.txt")=="M6_PRIVATE_SYNTHETIC_ALPHA","private context retained")
    c=commit(publisher,"src/next.txt",b"synthetic next release\n","Next product")
    r2=release(publisher,"Synthetic release two")
    private.append(c)
    verify_public(root,origin,upstream,r2["canonicalCommit"],private,paths|{"client.txt","src/next.txt"})
    audit=clone(root,"final-audit",upstream)
    check(git(audit,"merge-base","--is-ancestor",incoming,"HEAD",allow_failure=True)[0]==0,"exact client ID preserved")
    check(git(audit,"merge-base","--is-ancestor",expected,"HEAD",allow_failure=True)[0]==0,"first canonical ID preserved")
    print("M6 client import, second publisher release, canonical ancestry and isolation: PASS",flush=True)
    print(json.dumps({"syntheticPilot":"pass","existingPeerConvergence":convergence,
                      "release1":expected,"release2":r2["canonicalCommit"],"clientCommit":incoming}),flush=True)

# Explicitly reviewed inert settings only. All unlisted names, invalid values,
# and all duplicate occurrences of unsafe values fail closed. No wildcards
# authorize config namespaces; generated repository settings are added later.
BOOLEAN_DEFAULTS = frozenset({
    "core.filemode", "core.symlinks", "core.fscache", "core.ignorecase",
    "core.longpaths", "core.preloadindex", "core.quotepath", "core.protectntfs",
    "core.protecthfs", "core.logallrefupdates", "fetch.prune",
    "credential.https://dev.azure.com.usehttppath",
})
ENUM_DEFAULTS = {
    "core.autocrlf": {"true","false","input"},
    "core.eol": {"lf","crlf","native"},
    "init.defaultbranch": {"main","master"},
    "pull.rebase": {"false"},
    "pull.ff": {"only","true","false"},
    "push.default": {"simple","current","nothing","upstream","matching"},
    "http.sslbackend": {"openssl","schannel"},
    "http.sslverify": {"true"},
    "commit.gpgsign": {"false"},
    "protocol.ext.allow": {"never"},  # the wrapper's explicit command-scope guard
}
# These are metadata or absolute paths, not command strings. The fixture
# configures its own author identity and uses explicitly named local remotes.
PATH_DEFAULTS = frozenset({"safe.directory","http.sslcainfo"})
TEXT_DEFAULTS = frozenset({"user.name","user.email"})

def inherited_setting_allowed(scope,key,value):
    if scope=="command":
        return key=="protocol.ext.allow" and value=="never"
    if scope not in ("system","global"):
        return False
    if key in BOOLEAN_DEFAULTS:
        return value in ("true","false")
    if key in ENUM_DEFAULTS:
        return value in ENUM_DEFAULTS[key]
    if key in PATH_DEFAULTS:
        return bool(value) and Path(value).is_absolute() and not any(ord(c)<32 for c in value) and "*" not in value
    if key in TEXT_DEFAULTS:
        return bool(value) and not any(ord(c)<32 for c in value)
    return False

def unsafe_config_categories(names):
    categories=set()
    for name in names:
        key=name.lower()
        if key.startswith("url."):category="URL rewrite"
        elif key.startswith("include"):category="configuration include"
        elif key.startswith("remote."):category="inherited remote"
        elif key.startswith("filter."):category="external filter"
        elif key.startswith("uploadpack."):category="upload-pack"
        elif key.startswith("receive."):category="receive-pack"
        elif key.startswith("credential."):category="credential configuration"
        elif key.startswith("diff."):category="diff configuration"
        elif key== "core.hookspath":category="hook path"
        elif key=="core.fsmonitor":category="filesystem monitor"
        elif key=="core.attributesfile":category="custom attributes"
        elif key in ("core.worktree","extensions.worktreeconfig"):category="worktree"
        elif key.startswith("core."):category="unreviewed core setting"
        else:category="unclassified configuration"
        categories.add(category)
    return ", ".join(sorted(categories))

def read_inherited_config(root):
    # Read literal settings, not included files, before creating any checkout.
    # NUL-delimited entries preserve duplicates and multiline values.
    code,raw=git(root,"config","--no-includes","--show-scope","--null","--list",
                 allow_failure=True)
    check(code==0,"Git configuration inspection failed; review configuration")
    parts=raw.split("\0")
    check(parts[-1]=="" and len(parts)%2==1,"Invalid Git configuration listing")
    entries=[]
    for scope,entry in zip(parts[:-1:2],parts[1:-1:2]):
        key,separator,value=entry.partition("\n")
        check(bool(key),"Invalid Git configuration key")
        # A valueless boolean is intentionally not accepted; explicit values only.
        entries.append((scope,key,value if separator else None))
    return entries

def blocked_config_names(root):
    return [key for scope,key,value in read_inherited_config(root)
            if value is None or not inherited_setting_allowed(scope,key,value)]

def preflight_config(root):
    names=blocked_config_names(root)
    if names:
        raise RuntimeError("Pilot assertion failed: Git configuration includes, URL rewrites, "
                           "inherited remote settings, hooks, monitors, filters, attributes "
                           "or other unreviewed config require review. Categories: "
                           +unsafe_config_categories(names))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider",choices=["local","github","azure"],default="local")
    parser.add_argument("--origin");parser.add_argument("--upstream");parser.add_argument("--confirm")
    parser.add_argument("--workspace",type=Path,help="new absolute local directory, retained for forensic review")
    a=parser.parse_args()
    # Reject hosted selection before creating a workspace or invoking any Git command.
    check(a.provider=="local","Hosted pilot is disabled pending authenticated isolated public transport")
    check(not a.origin and not a.upstream and not a.confirm,"local mode creates its own bare repositories")
    def run(root):
        check(git(root,"rev-parse","--git-dir",allow_failure=True)[0]!=0,"workspace must be outside any Git repository")
        check(all(not p.is_symlink() and not p.is_junction() for p in (root,*root.parents)),
              "workspace must not traverse symlinks or junctions")
        preflight_config(root)
        check(g(root,"publish","--version")==VERSION,"exact installed preview version")
        for role in ("origin","upstream"):
            g(root,"init","--template=","--bare","--initial-branch=main",str(root/(role+".git")))
        origin,upstream=str(root/"origin.git"),str(root/"upstream.git")
        scenario(root,origin,upstream)
    if a.workspace is not None:
        check(a.workspace.is_absolute() and not a.workspace.exists(),"new absolute workspace only")
        a.workspace.mkdir()
        run(a.workspace)
    else:
        with tempfile.TemporaryDirectory(prefix="gitpublish-m6-",ignore_cleanup_errors=True) as temp:run(Path(temp))
if __name__=="__main__":main()
