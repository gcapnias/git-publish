"""Remove only verified stock Git LFS filters and known stock command selectors on disposable GitHub-hosted CI runners.

Never call this from an operator's workstation. The normal pilot preflight
remains strict, and unknown configuration is reported without exposing values.
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import test_pilot as pilot

STOCK_LFS = {
    "filter.lfs.clean": "git-lfs clean -- %f",
    "filter.lfs.smudge": "git-lfs smudge -- %f",
    "filter.lfs.process": "git-lfs filter-process",
    "filter.lfs.required": "true",
}
# Exact stock runner selectors, not arbitrary credential commands or values.
# No credential store/token is accessed or changed.
STOCK_EXTRA = {"credential.helper":{"manager","manager-core","cache","store",""},
               "diff.astextplain.textconv":{"astextplain"}}

def verified_lfs_scopes(raw):
    scopes=set()
    # With --null and --show-scope, each entry is scope NUL key LF value NUL.
    parts=raw.split("\0")
    if parts[-1]!="" or len(parts)%2!=1:
        raise RuntimeError("Unrecognized Git LFS configuration; no cleanup authorized")
    for scope,entry in zip(parts[:-1:2],parts[1:-1:2]):
        key,separator,value=entry.partition("\n")
        if not separator or scope not in ("system","global") or STOCK_LFS.get(key)!=value:
            raise RuntimeError("Nonstandard Git LFS configuration; no cleanup authorized")
        scopes.add(scope)
    return scopes

def require_hosted_runner():
    if not (os.environ.get("GITHUB_ACTIONS")=="true" and
            os.environ.get("CI")=="true" and
            os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted"):
        raise RuntimeError("CI preparation is restricted to disposable GitHub-hosted runners")

def prepare(root):
    require_hosted_runner()
    blocked=pilot.blocked_config_names(root)
    if not blocked:
        print("CI configuration already satisfies pilot preflight",flush=True)
        return
    print("CI preflight categories: "+pilot.unsafe_config_categories(blocked),flush=True)
    if any(key not in STOCK_LFS and key not in STOCK_EXTRA for key in blocked):
        raise RuntimeError("Unexpected inherited Git setting; no cleanup authorized")
    # Verify every affected value and scope before any mutation.
    lfs_scopes=set()
    extra_keys=set()
    if any(key in STOCK_LFS for key in blocked):
        code,raw=pilot.git(root,"config","--no-includes","--show-scope","--null","--get-regexp",
                           r"^filter\.lfs\.",allow_failure=True)
        if code!=0:
            raise RuntimeError("Cannot verify stock Git LFS defaults; no cleanup authorized")
        lfs_scopes=verified_lfs_scopes(raw)
        if not lfs_scopes:
            raise RuntimeError("No verified Git LFS scope; no cleanup authorized")
    if any(key in STOCK_EXTRA for key in blocked):
        for scope,key,value in pilot.read_inherited_config(root):
            if key in STOCK_EXTRA:
                if scope not in ("system","global") or value not in STOCK_EXTRA[key]:
                    raise RuntimeError("Nonstandard runner command selector; no cleanup authorized")
                extra_keys.add((scope,key))
        if not extra_keys:
            raise RuntimeError("No verified stock selector; no cleanup authorized")
    # Read/verify all affected scopes before changing any; neither arbitrary
    # configurations nor credential stores or credentials are modified.
    executable=shutil.which("git")
    if not executable:
        raise RuntimeError("Git executable not found")
    env={k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
    operations=[(scope,["--remove-section","filter.lfs"]) for scope in sorted(lfs_scopes)]
    operations.extend((scope,["--unset-all",key]) for scope,key in sorted(extra_keys))
    for scope,operation in operations:
        args=[executable,"config","--"+scope,"--no-includes",*operation]
        if scope=="system" and os.name!="nt":
            sudo=shutil.which("sudo")
            if not sudo:
                raise RuntimeError("Cannot clean verified system defaults on this hosted runner")
            args=[sudo,"-n",*args]
        p=subprocess.run(args,cwd=root,env=env,capture_output=True,text=True,timeout=30)
        if p.returncode:
            raise RuntimeError("Unable to remove verified stock runner defaults in "+scope+" scope")
        print("Removed verified stock runner defaults from disposable "+scope+" configuration",flush=True)
    # No bypass: the installed tool and pilot will see the same actual config.
    pilot.preflight_config(root)

def main():
    require_hosted_runner()
    temp=Path(os.environ["RUNNER_TEMP"])
    if not temp.is_absolute() or not temp.is_dir():
        raise RuntimeError("Invalid hosted runner temporary directory")
    with tempfile.TemporaryDirectory(prefix="gitpublish-ci-config-",dir=temp) as root:
        prepare(Path(root))

if __name__=="__main__":
    main()
