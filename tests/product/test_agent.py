"""M5 installed package, agent skill lifecycle and end-to-end user workflow."""
import hashlib
import json
import os
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from test_init import fixture, snapshot, init_repo
from test_verify import git, gp, write
from test_hardening import commit, NOTES
from test_sync import ref, paired, exists, client_clone
from test_publish import ok, fail, assert_published

VERSION="0.1.0-alpha.8"

def skill(home,*args,code=0):
    p=subprocess.run(["git","publish","skill",*args,"--home",str(home),"--json"],cwd=home,
                     capture_output=True,text=True,timeout=60)
    assert p.returncode==code,(args,p.returncode,p.stdout,p.stderr)
    result=json.loads(p.stdout)
    assert type(result["schemaVersion"]) is int and result["schemaVersion"]==1,result
    return result

def builtin(home,*args):
    p=subprocess.run(["git","publish","skill",*args,"--json"],cwd=home,capture_output=True,text=True,timeout=60)
    assert p.returncode==0,(args,p.returncode,p.stdout,p.stderr)
    result=json.loads(p.stdout)
    assert type(result["schemaVersion"]) is int and result["schemaVersion"]==1,result
    return result

def installed(home,agent):
    return skill(home,"status","--agent",agent)["skills"][0]

def managed(body,version):
    return (body+"\n<!-- gitpublish-managed: version="+version+" sha256="+hashlib.sha256(body.encode()).hexdigest()+" -->\n").encode()

def build_lock_holder(root):
    # Use the same .NET FileStream sharing semantics as the product on both OSes.
    # This package-free helper builds once per disposable test root.
    root.mkdir()
    project=root/"LockHolder.csproj"
    project.write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
                       '<OutputType>Exe</OutputType><TargetFramework>net10.0</TargetFramework>'
                       '</PropertyGroup></Project>',encoding="utf-8")
    (root/"NuGet.Config").write_text(
        '<configuration><packageSources><clear /></packageSources></configuration>',encoding="utf-8")
    (root/"Program.cs").write_text(
        "using System;\nusing System.IO;\n"
        "using var guard = new FileStream(args[0], FileMode.OpenOrCreate, "
        "FileAccess.ReadWrite, FileShare.None);\n"
        "File.WriteAllText(args[1], \"ready\");\n"
        "Console.ReadLine();\n",encoding="utf-8")
    output=root/"out"
    p=subprocess.run(["dotnet","build",str(project),"--nologo","-o",str(output)],
                     cwd=root,capture_output=True,text=True,timeout=120)
    assert p.returncode==0,(p.stdout,p.stderr)
    holder=output/"LockHolder.dll"
    assert holder.is_file(),holder
    return holder

@contextmanager
def hold_skill_lock(holder,lock):
    # Wait for explicit readiness after the file is opened, not a timing guess.
    with tempfile.TemporaryDirectory(dir=holder.parent) as temp:
        ready=Path(temp)/"ready"
        p=subprocess.Popen(["dotnet",str(holder),str(lock),str(ready)],
                           stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            deadline=time.monotonic()+30
            while not ready.exists() and p.poll() is None and time.monotonic()<deadline:
                time.sleep(0.05)
            assert ready.exists() and p.poll() is None,"Exclusive lock holder did not become ready"
            yield
            assert p.poll() is None,"Exclusive lock holder exited before release"
        finally:
            try:
                stdout,stderr=p.communicate(input="\n",timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.communicate()
                raise
            assert p.returncode==0,(p.returncode,stdout,stderr)

def lock_contention(root):
    root.mkdir()
    home=root/"profile with spaces";home.mkdir()
    holder=build_lock_holder(root/"lock holder")
    text=builtin(home,"show")["content"];data=text.encode()
    body=text.split("\n<!-- gitpublish-managed:")[0].replace("# GitPublish","# GitPublish older fixture",1)
    older=managed(body,"0.1.0-alpha.7")
    for agent,profile in (("codex",".agents"),("claude",".claude")):
        parent=home/profile/"skills";parent.mkdir(parents=True)
        path=parent/"gitpublish/SKILL.md"
        lock=parent/".gitpublish-install.lock"
        for action,state in (("install","missing"),("upgrade","upgrade-available"),("uninstall","installed")):
            if action=="upgrade":path.write_bytes(older)
            before=installed(home,agent)
            assert before["state"]==state,before
            original=path.read_bytes() if path.exists() else None
            with hold_skill_lock(holder,lock):
                entries=set(parent.iterdir())
                result=skill(home,action,"--agent",agent,code=4)
                assert result["ok"] is False and result["error"],result
                assert installed(home,agent)==before
                assert set(parent.iterdir())==entries,"Refused operation left unexpected files"
                if original is None:
                    assert not path.parent.exists(),"Refused install created a skill directory"
                else:
                    assert list(path.parent.iterdir())==[path] and path.read_bytes()==original
            # The exact same mutation must succeed once the other process releases the lock.
            result=skill(home,action,"--agent",agent)
            assert result["ok"] is True and result["changed"] is True,result
            if action=="uninstall":
                assert installed(home,agent)["state"]=="missing" and not path.parent.exists()
            else:
                assert installed(home,agent)["state"]=="installed" and path.read_bytes()==data
        print(f"M5 {agent} install/upgrade/uninstall exclusive lock contention and retry: PASS",flush=True)

def lifecycle(root):
    root.mkdir()
    home=root/"profile with spaces";home.mkdir()
    listing=builtin(home,"list");show=builtin(home,"show")
    assert listing["name"]=="gitpublish" and listing["version"]==VERSION and set(listing["agents"])=={"codex","claude"}
    text=show["content"];data=text.encode()
    assert text.startswith("---\nname: gitpublish\ndescription: ") and "git publish push --dry-run" in text
    assert "two separate approvals" in text and "Never send corporate" in text
    assert [s["state"] for s in skill(home,"status")["skills"]]==["missing","missing"]
    assert not list(home.iterdir()),"read-only list/show/status created files"
    paths={"codex":home/".agents/skills/gitpublish/SKILL.md","claude":home/".claude/skills/gitpublish/SKILL.md"}
    for agent,path in paths.items():
        assert skill(home,"install","--agent",agent)["changed"]
        assert path.read_bytes()==data and installed(home,agent)["state"]=="installed"
        assert not skill(home,"install","--agent",agent)["changed"]
        assert not skill(home,"upgrade","--agent",agent)["changed"]
        # Managed older version: install won't silently upgrade; explicit upgrade does.
        body=text.split("\n<!-- gitpublish-managed:")[0].replace("# GitPublish","# GitPublish older fixture",1)
        path.write_bytes(managed(body,"0.1.0-alpha.7"))
        assert installed(home,agent)["state"]=="upgrade-available"
        assert not skill(home,"install","--agent",agent,code=4)["ok"]
        assert skill(home,"upgrade","--agent",agent)["changed"] and path.read_bytes()==data
        # A newer version must not be downgraded.
        future=managed(body,"0.1.0-alpha.99");path.write_bytes(future)
        assert installed(home,agent)["state"]=="newer"
        for action in ("install","upgrade","uninstall"):
            skill(home,action,"--agent",agent,code=4)
            assert path.read_bytes()==future
        # Local edit, unknown file, or extra resources must be preserved.
        modified=data.replace(b"# GitPublish",b"# User customization",1);path.write_bytes(modified)
        assert installed(home,agent)["state"]=="modified"
        for action in ("install","upgrade","uninstall"):
            skill(home,action,"--agent",agent,code=4);assert path.read_bytes()==modified
        foreign=b"---\nname: gitpublish\ndescription: independently authored\n---\nUser content\n";path.write_bytes(foreign)
        assert installed(home,agent)["state"]=="unmanaged"
        for action in ("install","upgrade","uninstall"):
            skill(home,action,"--agent",agent,code=4);assert path.read_bytes()==foreign
        # Zero-length, oversized and non-UTF-8 user content is never replaced.
        for foreign in (b"",b"x"*(1024*1024+1),b"\xff\xfe"):
            path.write_bytes(foreign)
            assert installed(home,agent)["state"]=="unmanaged"
            for action in ("install","upgrade","uninstall"):
                skill(home,action,"--agent",agent,code=4);assert path.read_bytes()==foreign
        path.write_bytes(data);extra=path.parent/"user-notes.md";extra.write_bytes(b"keep")
        assert installed(home,agent)["state"]=="conflict"
        for action in ("install","upgrade","uninstall"):
            skill(home,action,"--agent",agent,code=4);assert path.read_bytes()==data and extra.read_bytes()==b"keep"
        extra.unlink()
        assert skill(home,"uninstall","--agent",agent)["changed"] and not path.exists()
        assert not skill(home,"uninstall","--agent",agent)["changed"]
    repo=root/"public repo";init_repo(repo)
    skill(repo,"install","--agent","codex",code=4)
    assert not (repo/".agents").exists()
    bare=root/"bare.git";init_repo(bare,True)
    skill(bare,"install","--agent","claude",code=4)
    assert not (bare/".claude").exists()
    # Link refusal where the platform permits creating symbolic links.
    linked=root/"linked home";linked.mkdir()
    outside=root/"outside";outside.mkdir()
    try:
        (linked/".agents").symlink_to(outside,target_is_directory=True)
    except OSError:
        print("M5 symlink refusal: platform did not permit creating the fixture link",flush=True)
    else:
        skill(linked,"install","--agent","codex",code=4)
        assert not list(outside.iterdir())
        print("M5 linked skill directory refusal: PASS",flush=True)
    # Leave both installed in the disposable profile for the workflow.
    for agent in paths:skill(home,"install","--agent",agent)
    print("M5 embedded package skill lifecycle, upgrade/downgrade and ownership safeguards: PASS",flush=True)
    return home

def workflow(root,home):
    corp,private,public=fixture(root,"shared")
    # Actual project policy, with the user's private context examples.
    write(corp,".gitpublishignore",b"/.claude/\n/.beads/\n/archive/\n/docs/adr/\n/docs/agents/\n")
    git(corp,"add",".gitpublishignore");git(corp,"commit","-m","Reviewed private path policy")
    git(corp,"push","origin","main")
    assert gp(corp,"doctor")["prerequisitesMet"]
    p=gp(corp,"init","--upstream",str(public),"--dry-run")
    gp(corp,"init","--upstream",str(public),"--approve",p["planId"])
    gp(corp,"hooks","install")
    # Installed user-level skills remain entirely outside the corporate checkout.
    for agent in ("codex","claude"):assert installed(home,agent)["state"]=="installed"
    assert not (corp/".agents").exists() and not (corp/".claude/skills/gitpublish").exists()
    secret=commit(corp,".beads/internal.txt",b"PRIVATE_SENTINEL corporate workflow\n","Private corporate workflow")
    commit(corp,"docs/adr/decision.md",b"internal architecture\n","Private decision")
    commit(corp,"docs/agents/context.md",b"internal agent context\n","Private agent context")
    commit(corp,"archive/wiki.md",b"internal research\n","Private research")
    product=commit(corp,"src/new.txt",b"public implementation\n","Product change")
    # Mixed staging refuses; user can unstage and separately review.
    write(corp,".claude/extra.txt",b"private extra\n");write(corp,"tests/test.txt",b"public test\n")
    git(corp,"add",".claude/extra.txt","tests/test.txt")
    git(corp,"commit","-m","Mixed update",ok=False)
    git(corp,"restore","--staged",".claude/extra.txt","tests/test.txt")
    commit(corp,".claude/extra.txt",b"private extra\n","Private extra")
    commit(corp,"tests/test.txt",b"public test\n","Public test")
    assert gp(corp,"verify")["ok"]
    before_public=snapshot(public)
    git(corp,"push","--atomic","origin","HEAD",NOTES+":"+NOTES)
    assert snapshot(public)==before_public
    msg="Public release 1"
    before=(snapshot(private),snapshot(public))
    release=ok(corp,"release","--dry-run","--message",msg)
    assert (snapshot(private),snapshot(public))==before
    prepared=ok(corp,"release","--approve",release["planId"],"--message",msg)
    assert (snapshot(private),snapshot(public))==before
    publication=ok(corp,"push","--dry-run")
    fail(corp,"push","--approve",release["planId"])
    assert (snapshot(private),snapshot(public))==before
    ok(corp,"push","--approve",publication["planId"])
    assert_published(corp,private,public,prepared,secret,product)
    public_tree=git(public,"ls-tree","-r","--name-only","HEAD").splitlines()
    assert set(public_tree)=={"product.txt","src/new.txt","tests/test.txt"}
    client=client_clone(root,public)
    incoming=commit(client,"new-folder/client.txt",b"client contribution\n","Client contribution")
    git(client,"push","origin","main")
    imported=ok(corp,"import","--dry-run")
    ok(corp,"import","--approve",imported["planId"])
    assert exists(corp,incoming) and git(corp,"show","HEAD:new-folder/client.txt")=="client contribution"
    assert git(corp,"show","HEAD:.beads/internal.txt")=="PRIVATE_SENTINEL corporate workflow"
    second=commit(corp,"src/next.txt",b"second product contribution\n","Product release two")
    p=ok(corp,"release","--dry-run");r=ok(corp,"release","--approve",p["planId"])
    p=ok(corp,"push","--dry-run");ok(corp,"push","--approve",p["planId"])
    assert_published(corp,private,public,r,secret,second)
    assert exists(public,incoming) and not exists(public,product)
    print("M5 documented end-to-end private development, two approved releases, client import and object isolation: PASS",flush=True)

def main():
    with tempfile.TemporaryDirectory(prefix="gitpublish m5 ",ignore_cleanup_errors=True) as temp:
        root=Path(temp);home=lifecycle(root/"skills");lock_contention(root/"contention");workflow(root/"workflow",home)
if __name__=="__main__":main()
