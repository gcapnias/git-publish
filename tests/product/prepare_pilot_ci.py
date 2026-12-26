"""Run the local synthetic pilot with clean, temporary hosted-runner Git config.

Only disposable GitHub-hosted CI runners are supported. Effective system/global
configuration files are renamed in place (no contents are logged or uploaded),
and restored even if the preflight or pilot fails. No Git transport overrides.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import uuid

import test_pilot as pilot

def require_hosted_runner():
    if not (os.environ.get("GITHUB_ACTIONS")=="true" and
            os.environ.get("CI")=="true" and
            os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted"):
        raise RuntimeError("CI preparation is restricted to disposable GitHub-hosted runners")

def parse_config_origins(raw):
    # With --null and --name-only Git reports scope NUL origin NUL key NUL.
    parts=raw.split("\0")
    if parts[-1]!="" or len(parts)%3!=1:
        raise RuntimeError("Invalid Git configuration origin listing")
    files={}
    for scope,origin,key in zip(parts[:-1:3],parts[1:-1:3],parts[2:-1:3]):
        if scope=="command" and origin=="command line:" and key=="protocol.ext.allow":
            continue
        if scope not in ("system","global") or not origin.startswith("file:") or not key:
            raise RuntimeError("Unexpected Git configuration scope or origin; no changes made")
        path=Path(origin[5:])
        if not path.is_absolute() or path.name.lower() not in ("gitconfig",".gitconfig","config"):
            raise RuntimeError("Unexpected Git configuration file path; no changes made")
        if path in files and files[path]!=scope:
            raise RuntimeError("Conflicting Git configuration scopes; no changes made")
        files[path]=scope
    return [(scope,path) for path,scope in files.items()]

def config_files(root):
    code,raw=pilot.git(root,"config","--no-includes","--show-origin","--show-scope",
                       "--null","--name-only","--list",allow_failure=True)
    if code!=0:
        raise RuntimeError("Cannot discover Git configuration origins")
    files=parse_config_origins(raw)
    for _,path in files:
        if not path.is_file() or any(p.is_symlink() or p.is_junction() for p in (path,*path.parents)):
            raise RuntimeError("Git configuration is not a regular nonlinked file; no changes made")
    return files

def move_config(scope,source,destination):
    # Rename rather than copy so the original mode, ownership and inode are
    # preserved. Backups stay beside the original on the disposable runner.
    if not source.is_file() or source.is_symlink() or destination.exists() or destination.is_symlink():
        raise RuntimeError("Invalid configuration rename state")
    if scope=="system" and os.name!="nt":
        sudo=shutil.which("sudo")
        mv=shutil.which("mv")
        if not sudo or not mv:
            raise RuntimeError("Cannot rename hosted runner system configuration")
        env={k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
        result=subprocess.run([sudo,"-n",mv,"-n","--",str(source),str(destination)],
                              env=env,capture_output=True,timeout=30)
        if result.returncode:
            raise RuntimeError("Hosted runner configuration rename failed")
    else:
        source.rename(destination)
    if source.exists() or not destination.is_file():
        raise RuntimeError("Hosted runner configuration rename did not complete")

@contextmanager
def clean_runner_config(root):
    require_hosted_runner()
    files=config_files(root)
    plan=[(scope,path,path.with_name(path.name+".gitpublish-backup-"+uuid.uuid4().hex))
          for scope,path in files]
    # Validate all destinations before touching any file.
    if any(backup.exists() or backup.is_symlink() for _,_,backup in plan):
        raise RuntimeError("Unexpected backup collision; no changes made")
    try:
        for scope,path,backup in plan:
            move_config(scope,path,backup)
        remaining=pilot.read_inherited_config(root)
        if any(scope!="command" for scope,_,_ in remaining):
            raise RuntimeError("Clean runner configuration still contains inherited settings")
        pilot.preflight_config(root)
        print("Clean hosted runner Git configuration verified",flush=True)
        yield
    finally:
        failures=0
        for scope,path,backup in reversed(plan):
            if not backup.exists():
                continue
            try:
                # The pilot should never recreate global/system config. If it
                # does, keep the unexpected file beside the restored original
                # for disposable-runner diagnostics, and fail the job.
                if path.exists() or path.is_symlink():
                    generated=path.with_name(path.name+".gitpublish-unexpected-"+uuid.uuid4().hex)
                    move_config(scope,path,generated)
                    failures+=1
                move_config(scope,backup,path)
            except Exception:
                failures+=1
        if failures:
            raise RuntimeError("Hosted runner configuration restoration requires review")
        print("Original hosted runner Git configuration restored",flush=True)

def run_pilot(root):
    script=Path(pilot.__file__).resolve()
    result=subprocess.run([sys.executable,str(script)],cwd=root,capture_output=True,text=True,timeout=900)
    if result.stdout:
        print(result.stdout,end="",flush=True)
    if result.stderr:
        print(result.stderr,end="",file=sys.stderr,flush=True)
    if result.returncode:
        raise RuntimeError("Synthetic pilot process failed")
    try:
        verdict=json.loads(result.stdout.splitlines()[-1])
    except (ValueError,IndexError):
        raise RuntimeError("Synthetic pilot did not report a valid acceptance result") from None
    if not isinstance(verdict,dict) or verdict.get("syntheticPilot")!="pass" or verdict.get("existingPeerConvergence")!="pass":
        raise RuntimeError("M6 synthetic pilot did not meet all acceptance gates")

def main():
    require_hosted_runner()
    temp=Path(os.environ["RUNNER_TEMP"])
    if not temp.is_absolute() or not temp.is_dir():
        raise RuntimeError("Invalid hosted runner temporary directory")
    # Turn normal termination into an exception so the context manager restores
    # configuration. A forcible machine/job kill cannot run cleanup code.
    def terminate(signum,frame):
        raise SystemExit(128+signum)
    signal.signal(signal.SIGTERM,terminate)
    with tempfile.TemporaryDirectory(prefix="gitpublish-ci-config-",dir=temp) as root:
        with clean_runner_config(Path(root)):
            run_pilot(Path(root))

if __name__=="__main__":
    main()
