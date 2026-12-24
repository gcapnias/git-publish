"""M1 disposable local initialization tests. No network or real repository mutation."""
import functools
import http.server
import json
import os
import shutil
import subprocess
import ssl
import threading
from pathlib import Path
import tempfile
from test_cli import ROOT, PROJECT, run, cli, doctor_json

def git(repo,*args):
    return run(["git",*args],cwd=repo).strip()

def commit(repo,message):
    git(repo,"add","-A")
    git(repo,"commit","-m",message)
    return git(repo,"rev-parse","HEAD")

def init_repo(repo,bare=False,object_format="sha1"):
    repo.mkdir()
    git(repo,"init","--initial-branch=main","--object-format="+object_format,*(["--bare"] if bare else []))
    if not bare:
        git(repo,"config","user.name","GitPublish Test")
        git(repo,"config","user.email","test@example.invalid")
        git(repo,"config","core.autocrlf","false")
        git(repo,"config","commit.gpgsign","false")

def fixture(root,kind,object_format="sha1",public_format=None):
    root.mkdir()
    corp=root/"--corporate"; private=root/"private.git"; public=root/"public.git"; seed=root/"seed"
    public_format=public_format or object_format
    init_repo(private,True,object_format); init_repo(public,True,public_format); init_repo(seed,object_format=public_format)
    (seed/"product.txt").write_bytes(b"public content\n")
    commit(seed,"Public baseline")
    if kind!="empty":
        git(seed,"push",str(public),"main")
    init_repo(corp,object_format=object_format)
    git(corp,"remote","add","origin",str(private))
    if kind=="shared":
        git(corp,"pull",str(public),"main")
    else:
        (corp/"product.txt").write_bytes(b"public content\n")
    (corp/".gitpublishignore").write_bytes(b"/.claude/\n/docs/adr/\n")
    (corp/".claude").mkdir(); (corp/".claude/secret.txt").write_bytes(b"PRIVATE_SENTINEL context\n")
    if kind=="different": (corp/"product.txt").write_bytes(b"changed product\n")
    if kind=="invalid": (corp/".gitpublishignore").write_bytes(b"**/*.txt\n")
    commit(corp,"Corporate baseline")
    git(corp,"push","-u","origin","main")
    if kind=="unsafe":
        (seed/".claude").mkdir(); (seed/".claude/old.txt").write_bytes(b"private historical path\n")
        commit(seed,"Unsafe history")
        (seed/".claude/old.txt").unlink(); commit(seed,"Remove unsafe path"); git(seed,"push",str(public),"main")
    return corp,private,public

def init_json(output):
    result=json.loads(output)
    assert type(result["schemaVersion"]) is int and result["schemaVersion"]==1, result
    return result

def invoke(corp,public,*args,code=0,env=None):
    return init_json(cli("init","--repo",str(corp),"--upstream",str(public),*args,"--json",code=code,env=env))

def snapshot(repo):
    return git(repo,"show-ref") if git(repo,"for-each-ref") else ""

def check_kind(root,kind,disposition,object_format="sha1"):
    corp,private,public=fixture(root,kind,object_format)
    config=(corp/".git/config").read_bytes()
    before=(snapshot(private),snapshot(public),git(corp,"rev-parse","HEAD"))
    preview=invoke(corp,public,"--dry-run")
    assert preview["disposition"]==disposition and not preview["applied"]
    assert preview["objectFormat"]==object_format
    if kind=="shared":
        relative=init_json(cli("init","--repo","./--corporate","--upstream",str(public),"--dry-run","--json",cwd=root))
        assert relative==preview
    assert preview["protectedFiles"]==2
    assert (corp/".git/config").read_bytes()==config and not (corp/".git/gitpublish").exists()
    assert invoke(corp,public,"--approve","bad",code=4)["error"]
    result=invoke(corp,public,"--approve",preview["planId"])
    assert result["applied"] and result["disposition"]==disposition
    assert before==(snapshot(private),snapshot(public),git(corp,"rev-parse","HEAD"))
    assert Path(git(corp,"remote","get-url","origin")).resolve()==private.resolve()
    assert git(corp,"remote","get-url","--push","upstream")=="gitpublish-disabled://private-checkout"
    pair=corp/".git/gitpublish/public"
    assert git(pair,"remote")=="upstream"
    assert git(pair,"rev-parse","--show-object-format")==object_format
    assert git(pair,"symbolic-ref","--short","HEAD")=="main"
    assert not (pair/".git/objects/info/alternates").exists()
    assert git(pair,"rev-parse","--is-shallow-repository")=="false"
    assert snapshot(pair) if kind!="empty" else not snapshot(pair)
    # Private commit must not even exist in the paired object database.
    import subprocess
    assert subprocess.run(["git","cat-file","-e",before[2]],cwd=pair,capture_output=True).returncode!=0
    assert invoke(corp,public,"--dry-run",code=4)["error"]
    if kind=="shared":
        # Broken JSON must produce a versioned failure without altering any managed state.
        state=corp/".git/gitpublish/state.json"
        original_state=state.read_bytes()
        config_applied=(corp/".git/config").read_bytes()
        pair_refs=snapshot(pair)
        for malformed in (b"{", b'{"planId": "truncated"'):
            state.write_bytes(malformed)
            error=init_json(cli("init","--repo",str(corp),"--rollback","--json",code=4))
            assert error["error"] and not error["applied"]
            assert state.read_bytes()==malformed
            assert (corp/".git/config").read_bytes()==config_applied
            assert snapshot(pair)==pair_refs and not (corp/".git/config.lock").exists()
            assert before==(snapshot(private),snapshot(public),git(corp,"rev-parse","HEAD"))
        state.write_bytes(original_state)
        git(corp,"config","user.name","Changed")
        assert init_json(cli("init","--repo",str(corp),"--rollback","--json",code=4))["error"]
        git(corp,"config","user.name","GitPublish Test")
    rolled=init_json(cli("init","--repo",str(corp),"--rollback","--json"))
    assert rolled["rolledBack"] and (corp/".git/config").read_bytes()==config
    assert not (corp/".git/gitpublish").exists() and git(corp,"remote")=="origin"
    assert before==(snapshot(private),snapshot(public),git(corp,"rev-parse","HEAD"))
    print(f"{kind}: PASS",flush=True)

def unchanged(corp,private,public):
    return ((corp/".git/config").read_bytes(),git(corp,"rev-parse","HEAD"),
            snapshot(private),snapshot(public),(corp/".git/gitpublish").exists(),
            (corp/".git/config.lock").exists())

def encoding_regressions(root):
    root.mkdir()
    policy_text="/.claude/\n/docs/adr/\n"
    encodings=(("utf16",lambda text:text.encode("utf-16")),
               ("utf32",lambda text:text.encode("utf-32")),
               ("invalid",lambda text:text.encode("utf-8")+b"\xc3("))
    for target in ("policy","private","public-history"):
        corp,private,public=fixture(root/target,"shared")
        seed=root/target/"seed"
        corp_base=git(corp,"rev-parse","HEAD")
        seed_base=git(seed,"rev-parse","HEAD")
        for label,encode in encodings:
            if target=="policy":
                (corp/".gitpublishignore").write_bytes(encode(policy_text))
                commit(corp,"Invalid policy encoding "+label)
            elif target=="private":
                (corp/"invalid.txt").write_bytes(encode("eligible text\n"))
                commit(corp,"Invalid eligible encoding "+label)
            else:
                (seed/"invalid.txt").write_bytes(encode("historical text\n"))
                commit(seed,"Invalid public history "+label)
                (seed/"invalid.txt").unlink()
                commit(seed,"Restore safe public tree")
                git(seed,"push",str(public),"main")
            before=unchanged(corp,private,public)
            result=invoke(corp,public,"--dry-run",code=3)
            assert result["error"] and not result["applied"], (target,label,result)
            assert unchanged(corp,private,public)==before
            if target=="public-history":
                # Reset only the synthetic fixtures to test each encoding independently.
                git(seed,"reset","--hard",seed_base)
                git(public,"update-ref","refs/heads/main",seed_base)
            else:
                git(corp,"reset","--hard",corp_base)
        if target=="policy":
            (corp/".gitpublishignore").write_bytes(b"\xef\xbb\xbf"+policy_text.encode())
            commit(corp,"Valid UTF-8 BOM policy")
            assert invoke(corp,public,"--dry-run")["canApply"]
    print("UTF-8 encoding regressions: PASS",flush=True)

def format_regressions(root):
    root.mkdir()
    check_kind(root/"sha256","empty","first-release-required","sha256")
    for private_format,public_format in (("sha1","sha256"),("sha256","sha1")):
        corp,private,public=fixture(root/(private_format+"-"+public_format),"empty",private_format,public_format)
        before=unchanged(corp,private,public)
        assert invoke(corp,public,"--dry-run",code=3)["error"]
        assert invoke(corp,public,"--approve","bad",code=3)["error"]
        assert unchanged(corp,private,public)==before
    corp,private,public=fixture(root/"format-changed","empty","sha256")
    plan=invoke(corp,public,"--dry-run")
    # Replace only the disposable empty upstream; refs and URL are unchanged.
    public.rename(public.with_name("old-public.git"))
    init_repo(public,True,"sha1")
    before=unchanged(corp,private,public)
    assert invoke(corp,public,"--approve",plan["planId"],code=3)["error"]
    assert unchanged(corp,private,public)==before
    print("Empty upstream object format regressions: PASS",flush=True)

def cache_regression(root):
    corp,private,public=fixture(root,"shared")
    seed=root/"seed"
    # The same blob appears at two paths and in numerous commits.
    (seed/"same.txt").write_bytes((seed/"product.txt").read_bytes())
    commit(seed,"Duplicate public blob at another path")
    for i in range(5):
        git(seed,"commit","--allow-empty","-m",f"Unchanged product {i}")
    git(seed,"push",str(public),"main")
    (corp/"same.txt").write_bytes((corp/"product.txt").read_bytes())
    commit(corp,"Matching product paths")
    oid=git(seed,"rev-parse","HEAD:product.txt")
    # Trace Git's real argv via an isolated global config; the CLI still strips GIT_* overrides.
    home=root/"trace-home"; home.mkdir()
    trace=home/"events.json"
    git(root,"config","--file",str(home/".gitconfig"),"trace2.eventTarget",trace.as_posix())
    env=os.environ.copy()
    env["DOTNET_CLI_HOME"]=env.get("DOTNET_CLI_HOME") or str(Path.home())
    env["DOTNET_NOLOGO"]="1"
    env["HOME"]=str(home)
    env["XDG_CONFIG_HOME"]=str(home)
    before=unchanged(corp,private,public)
    assert invoke(corp,public,"--dry-run",env=env)["canApply"]
    assert unchanged(corp,private,public)==before
    calls=[]
    for line in trace.read_text(encoding="utf-8").splitlines():
        event=json.loads(line)
        argv=event.get("argv",[])
        if event.get("event")=="start" and "cat-file" in argv:
            i=argv.index("cat-file")
            if argv[i+1:]==["blob",oid] or argv[i+1:]==["-s",oid]:
                calls.append(argv[i+1])
    assert calls.count("blob")==2 and calls.count("-s")==2, calls
    # A cached content OID cannot exempt a protected path anywhere in public history.
    (seed/".claude").mkdir()
    (seed/".claude/reused.txt").write_bytes((seed/"product.txt").read_bytes())
    commit(seed,"Protected path reuses known blob")
    (seed/".claude/reused.txt").unlink()
    commit(seed,"Remove protected path")
    git(seed,"push",str(public),"main")
    before=unchanged(corp,private,public)
    result=invoke(corp,public,"--dry-run",code=4)
    assert "protected path" in result["error"].lower(),result
    assert unchanged(corp,private,public)==before
    print("OID cache and independent protected path checks: PASS",flush=True)

def path_whitespace_regression(root):
    root.mkdir()
    # Windows normalizes or disallows trailing whitespace in directory names.
    # Check the adjacent-repository hazard only on platforms that support it.
    if os.name!="nt":
        for label,suffix in (("space"," "),("tab","\t"),("carriage-return","\r"),("newline","\n")):
            neighbor,private,public=fixture(root/label,"shared")
            corp=neighbor.with_name(neighbor.name+suffix)
            shutil.copytree(neighbor,corp)
            # Distinct private HEADs make a preview of the wrong checkout observable.
            (corp/".claude/secret.txt").write_bytes(b"PRIVATE_SENTINEL selected checkout\n")
            selected_head=commit(corp,"Selected checkout private change")
            assert selected_head!=git(neighbor,"rev-parse","HEAD")
            original=unchanged(corp,private,public)
            neighbor_plan=invoke(neighbor,public,"--dry-run")
            assert invoke(neighbor,public,"--approve",neighbor_plan["planId"])["applied"]
            neighbor_pair=neighbor/".git/gitpublish"

            def neighbor_state():
                metadata=tuple(sorted((p.relative_to(neighbor_pair).as_posix(),p.read_bytes())
                                      for p in neighbor_pair.rglob("*") if p.is_file()))
                return (unchanged(neighbor,private,public),snapshot(neighbor),
                        git(neighbor,"status","--porcelain=v1"),metadata,
                        tuple(sorted(p.name for p in (neighbor/".git").glob("gitpublish*"))))

            before=neighbor_state()
            preview=invoke(corp,public,"--dry-run")
            assert preview["privateHead"]==selected_head and preview["planId"]!=neighbor_plan["planId"]
            assert unchanged(corp,private,public)==original and neighbor_state()==before
            assert invoke(corp,public,"--approve",neighbor_plan["planId"],code=4)["error"]
            assert unchanged(corp,private,public)==original and neighbor_state()==before
            applied=invoke(corp,public,"--approve",preview["planId"])
            assert applied["applied"] and applied["privateHead"]==selected_head
            assert (corp/".git/gitpublish/state.json").is_file() and neighbor_state()==before
            rolled=init_json(cli("init","--repo",str(corp),"--rollback","--json"))
            assert rolled["rolledBack"] and unchanged(corp,private,public)==original
            assert len(list((corp/".git").glob("gitpublish-rollback-*")))==1
            assert neighbor_state()==before
        print("Adjacent repository whitespace preview/apply/rollback: PASS",flush=True)
    else:
        print("Adjacent repository trailing whitespace: SKIP (Windows path semantics)",flush=True)

    # These are config data, not path delimiters; refuse them rather than trim.
    corp,private,public=fixture(root/"remote-config","shared")
    for value in (" "+str(private),str(private)+" "):
        git(corp,"remote","set-url","origin",value)
        before=unchanged(corp,private,public)
        outcome=invoke(corp,public,"--dry-run",code=3)
        assert "Invalid remote address" in outcome["error"],outcome
        assert unchanged(corp,private,public)==before
    git(corp,"remote","set-url","origin",str(private))
    for key in ("remote.pushDefault","branch.main.pushRemote"):
        git(corp,"config",key,"origin ")
        before=unchanged(corp,private,public)
        assert invoke(corp,public,"--dry-run",code=3)["error"]
        assert unchanged(corp,private,public)==before
        git(corp,"config","--unset",key)
    print("Remote and push-default whitespace rejection: PASS",flush=True)

def metadata_snapshot(corp,private,public):
    return (unchanged(corp,private,public),snapshot(corp),
            git(corp,"status","--porcelain=v1"),
            tuple(sorted(p.name for p in (corp/".git").glob("gitpublish*"))))

def reject_override(corp,private,public,plan,key,value):
    git(corp,"config",key,value)
    before=metadata_snapshot(corp,private,public)
    for args in (("--dry-run",),("--approve",plan["planId"])):
        result=invoke(corp,public,*args,code=3)
        assert "push remote" in result["error"].lower(),result
        assert metadata_snapshot(corp,private,public)==before
    git(corp,"config","--unset",key)

def exact_branch(repo):
    raw=subprocess.check_output(["git","symbolic-ref","HEAD"],cwd=repo)
    assert raw.endswith(b"\n") and raw.startswith(b"refs/heads/"),raw
    return raw[len(b"refs/heads/"):-1].decode("utf-8")

def assert_pair_branch(corp,private,public,branch):
    before=metadata_snapshot(corp,private,public)
    preview=invoke(corp,public,"--dry-run")
    assert preview["branch"]==branch and preview["canApply"],preview
    assert metadata_snapshot(corp,private,public)==before
    assert doctor_json(cli("doctor","--repo",str(corp),"--json"))["branch"]==branch
    result=invoke(corp,public,"--approve",preview["planId"])
    assert result["applied"] and result["branch"]==branch
    pair=corp/".git/gitpublish/public"
    assert exact_branch(pair)==branch and exact_branch(corp)==branch
    state=json.loads((corp/".git/gitpublish/state.json").read_text(encoding="utf-8"))
    assert state["branch"]==branch
    assert init_json(cli("init","--repo",str(corp),"--rollback","--json"))["rolledBack"]
    # Rollback intentionally retains an archive; all original refs/config stay unchanged.
    assert metadata_snapshot(corp,private,public)[:-1]==before[:-1]

def branch_identity_regressions(root):
    root.mkdir()
    for kind in ("empty","shared"):
        corp,private,public=fixture(root/kind,kind)
        git(corp,"tag","main")
        git(corp,"remote","add","another-public",str(public))
        assert git(corp,"symbolic-ref","--short","HEAD")=="heads/main"
        plan=invoke(corp,public,"--dry-run")
        assert plan["branch"]=="main",plan
        reject_override(corp,private,public,plan,"branch.main.pushRemote","another-public")
        assert_pair_branch(corp,private,public,"main")
    corp,private,public=fixture(root/"detached","shared")
    git(corp,"checkout","--detach","HEAD")
    before=metadata_snapshot(corp,private,public)
    assert not doctor_json(cli("doctor","--repo",str(corp),"--json",code=4))["branch"]
    assert invoke(corp,public,"--dry-run",code=4)["error"]
    assert metadata_snapshot(corp,private,public)==before
    print("Exact branch identity, ambiguous tag and push override: PASS",flush=True)

def bom_metadata_regressions(root):
    root.mkdir()
    bom="\ufeff"
    corp,private,public=fixture(root/"push-remotes","empty")
    git(corp,"remote","add",bom+"origin",str(public))
    plan=invoke(corp,public,"--dry-run")
    for key in ("remote.pushDefault","branch.main.pushRemote"):
        reject_override(corp,private,public,plan,key,bom+"origin")
    # A sole BOM-prefixed remote is not the literal corporate origin.
    git(corp,"remote","remove","origin")
    before=metadata_snapshot(corp,private,public)
    result=doctor_json(cli("doctor","--repo",str(corp),"--json",code=4))
    assert not result["originPresent"],result
    assert invoke(corp,public,"--dry-run",code=3)["error"]
    assert metadata_snapshot(corp,private,public)==before

    for kind in ("empty","shared"):
        corp,private,public=fixture(root/("branch-"+kind),kind)
        if kind=="empty":
            old_plan=invoke(corp,public,"--dry-run")
        else:
            seed=root/("branch-"+kind)/"seed"
            git(seed,"switch","-c",bom+"main")
            git(seed,"push",str(public),"refs/heads/"+bom+"main")
        git(corp,"switch","-c",bom+"main")
        assert exact_branch(corp)==bom+"main"
        if kind=="empty":
            before=metadata_snapshot(corp,private,public)
            assert invoke(corp,public,"--approve",old_plan["planId"],code=4)["error"]
            assert metadata_snapshot(corp,private,public)==before
        git(corp,"remote","add","another-public",str(public))
        plan=invoke(corp,public,"--dry-run")
        assert plan["branch"]==bom+"main",plan
        reject_override(corp,private,public,plan,"branch."+bom+"main.pushRemote","another-public")
        assert_pair_branch(corp,private,public,bom+"main")

    # Blob decoding still accepts an optional UTF-8 BOM but must inspect the text after it.
    corp,private,public=fixture(root/"blob","empty")
    (corp/"bom.txt").write_bytes(b"\xef\xbb\xbfversion https://git-lfs.github.com/spec/v1\n")
    commit(corp,"BOM-prefixed unsupported LFS pointer")
    before=metadata_snapshot(corp,private,public)
    assert invoke(corp,public,"--dry-run",code=3)["error"]
    assert metadata_snapshot(corp,private,public)==before
    print("Exact BOM metadata, branch identity and blob decoding: PASS",flush=True)

def url_identity_regressions(root):
    corp,private,public=fixture(root,"empty")
    fetch="https://example.invalid/team/Private.git"
    git(corp,"remote","set-url","origin",fetch)
    for push in ("https://example.invalid/team/private.git",
                 "https://example.invalid/team/Private",
                 fetch+"/"):
        git(corp,"remote","set-url","--push","origin",push)
        before=metadata_snapshot(corp,private,public)
        for args in (("--dry-run",),("--approve","invalid")):
            result=invoke(corp,public,*args,code=3)
            assert "fetch/push destinations differ" in result["error"],result
            assert metadata_snapshot(corp,private,public)==before
    git(corp,"remote","set-url","--push","origin",fetch)
    for alias in ("https://example.invalid/team/private.git",
                  "https://example.invalid/team/Private",
                  fetch+"/"):
        before=metadata_snapshot(corp,private,public)
        result=invoke(corp,alias,"--dry-run",code=3)
        assert "destinations must differ" in result["error"],result
        assert metadata_snapshot(corp,private,public)==before
    # Authority is case-insensitive; preserve the exact path and do not contact origin.
    git(corp,"remote","set-url","--push","origin","https://EXAMPLE.INVALID/team/Private.git")
    assert invoke(corp,public,"--dry-run")["canApply"]
    for ambiguous in ("https://example.invalid/team/../Private.git",
                      "https://example.invalid/team/Private%2egit",
                      "https://example.invalid/team/Private.git?x=1"):
        git(corp,"remote","set-url","origin",ambiguous)
        git(corp,"remote","set-url","--push","origin",ambiguous)
        before=metadata_snapshot(corp,private,public)
        assert invoke(corp,public,"--dry-run",code=3)["error"]
        assert metadata_snapshot(corp,private,public)==before
    print("Exact HTTPS fetch/push and conservative alias rejection: PASS",flush=True)

def find_openssl():
    executable=shutil.which("openssl")
    if executable: return executable
    # Git for Windows ships openssl even when usr/bin is not on PATH.
    if os.name=="nt":
        git_root=Path(git(ROOT,"--exec-path")).parents[2]
        for candidate in (git_root/"usr/bin/openssl.exe",git_root/"mingw64/bin/openssl.exe"):
            if candidate.is_file(): return str(candidate)
    raise AssertionError("OpenSSL is required for the disposable HTTPS transport regression")

def transport_isolation_regression(root):
    root.mkdir()
    corp,private,public=fixture(root/"repos","empty")
    git(public,"update-server-info")
    cert=root/"test-ca.pem"; key=root/"test-key.pem"
    subprocess.run([find_openssl(),"req","-x509","-newkey","rsa:2048","-nodes","-days","1",
                    "-subj","/CN=127.0.0.1","-addext","subjectAltName=IP:127.0.0.1",
                    "-keyout",str(key),"-out",str(cert)],capture_output=True,check=True)
    records=[]
    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_GET(self):
            records.append((self.path,self.headers.get_all("Authorization"),
                            self.headers.get_all("Cookie"),self.headers.get_all("Proxy-Authorization")))
            if self.path.startswith("/denied.git/"):
                self.send_response(401)
                self.send_header("WWW-Authenticate",'Basic realm="synthetic"')
                self.end_headers(); return
            if self.path.startswith("/redirect.git/"):
                self.send_response(302)
                self.send_header("Location","/public.git/info/refs")
                self.end_headers(); return
            super().do_GET()
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Handler,directory=str(root/"repos")))
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert,key)
    server.socket=context.wrap_socket(server.socket,server_side=True)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        base=f"https://127.0.0.1:{server.server_port}"
        remote=base+"/public.git"
        # Deliberately plant synthetic credentials in both repository-local and global config.
        git(corp,"config","http.extraHeader","Authorization: Basic PRIVATE_LOCAL_TEST_ONLY")
        home=root/"corporate-home";home.mkdir()
        git(root,"config","--file",str(home/".gitconfig"),"http.extraHeader","Authorization: Basic PRIVATE_GLOBAL_TEST_ONLY")
        git(root,"config","--file",str(home/".gitconfig"),"credential.helper",
            "!f() { echo username=synthetic; echo password=synthetic; }; f")
        for name in (".netrc","_netrc"):
            (home/name).write_text("machine 127.0.0.1 login synthetic password synthetic\n",encoding="utf-8")
        env=os.environ.copy()
        env["DOTNET_CLI_HOME"]=env.get("DOTNET_CLI_HOME") or str(Path.home())
        env["DOTNET_NOLOGO"]="1"
        env["HOME"]=str(home);env["USERPROFILE"]=str(home);env["XDG_CONFIG_HOME"]=str(home)
        env["SSL_CERT_FILE"]=str(cert)
        env["NO_PROXY"]="127.0.0.1"
        # Native Git control: the underlying HTTPS transport truly inherits the header.
        native=dict(env,GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL=str(home/".gitconfig"))
        subprocess.run(["git","-c","http.sslCAInfo="+str(cert),"-c","http.schannelUseSSLCAInfo=true",
                        "-C",str(corp),"ls-remote","--refs","--",remote],env=native,capture_output=True,check=True,timeout=30)
        assert any("Basic PRIVATE_LOCAL_TEST_ONLY" in (r[1] or []) for r in records),records
        records.clear()
        before=metadata_snapshot(corp,private,public)
        # With no supplied CA, TLS verification must fail before any HTTP request.
        untrusted=env.copy();untrusted.pop("SSL_CERT_FILE",None)
        assert invoke(corp,remote,"--dry-run",code=7,env=untrusted)["error"]
        assert not records and metadata_snapshot(corp,private,public)==before
        def check_records(minimum):
            probes=[r for r in records if r[0].startswith("/public.git/info/refs")]
            assert len(probes)>=minimum,records
            assert all(not any(r[1:]) for r in records),records
            records.clear()
        preview=invoke(corp,remote,"--dry-run",env=env)
        assert preview["canApply"] and metadata_snapshot(corp,private,public)==before
        check_records(2)  # initial ls-remote and clone
        applied=invoke(corp,remote,"--approve",preview["planId"],env=env)
        assert applied["applied"]
        check_records(3)  # preview probe, clone and approval recheck
        assert init_json(cli("init","--repo",str(corp),"--rollback","--json",env=env))["rolledBack"]
        assert metadata_snapshot(corp,private,public)[:-1]==before[:-1]
        for endpoint in ("/denied.git","/redirect.git"):
            before=metadata_snapshot(corp,private,public)
            result=invoke(corp,base+endpoint,"--dry-run",code=7,env=env)
            assert result["error"] and metadata_snapshot(corp,private,public)==before
            assert records and all(r[0].startswith(endpoint+"/") and not any(r[1:]) for r in records),records
            records.clear()
        print("Isolated HTTPS preview/approval/clone, no credentials or redirects, mandatory TLS: PASS",flush=True)
    finally:
        server.shutdown();server.server_close();thread.join(timeout=5)

def shallow_history_regressions(root):
    root.mkdir()
    for kind in ("unsafe","shared"):
        corp,private,public=fixture(root/kind,kind)
        seed=root/kind/"seed"
        plan=None
        if kind=="shared":
            # Make the complete upstream have a parent while retaining the same tree.
            git(seed,"commit","--allow-empty","-m","Safe complete history")
            git(seed,"push",str(public),"main")
            plan=invoke(corp,public,"--dry-run")
            assert plan["canApply"]
        tip=git(public,"rev-parse","HEAD")
        assert int(git(public,"rev-list","--count","HEAD"))>1
        complete=public.with_name("complete.git")
        public.rename(complete)
        # file:// is required because a local path clone ignores --depth.
        git(root,"clone","--bare","--depth=1",complete.as_uri(),str(public))
        assert git(public,"rev-parse","--is-shallow-repository")=="true"
        assert git(public,"rev-list","--count","HEAD")=="1"
        assert git(public,"rev-parse","HEAD")==tip
        before=metadata_snapshot(corp,private,public)
        for args in (("--dry-run",),("--approve",plan["planId"] if plan else "bad")):
            result=invoke(corp,public,*args,code=7)
            assert "shallow" in result["error"].lower() and not result["applied"],result
            assert metadata_snapshot(corp,private,public)==before
    print("Shallow public history and same-tip shallow replacement: PASS",flush=True)

def scratch_root_regressions(root):
    corp,private,public=fixture(root,"shared")
    # These are empty or Git metadata directories, so initial preflight is clean.
    nested=corp/"nested";nested.mkdir()
    ignored=corp/"ignored";ignored.mkdir()
    (corp/".git/info/exclude").write_text("/ignored/\n",encoding="utf-8")
    safe=corp.with_name(corp.name+"-temp");safe.mkdir()
    def temp_env(path):
        return dict(os.environ,TMPDIR=str(path),TMP=str(path),TEMP=str(path))
    plan=invoke(corp,public,"--dry-run",env=temp_env(safe))
    assert plan["canApply"] and not list(safe.iterdir())
    unsafe_roots=[corp,nested,ignored,corp/".git"]
    if os.name!="nt":
        alias=root/"temp-alias"
        alias.symlink_to(ignored,target_is_directory=True)
        unsafe_roots.append(alias)
    for path in unsafe_roots:
        before=metadata_snapshot(corp,private,public)
        contents=sorted(p.name for p in path.iterdir())
        for args in (("--dry-run",),("--approve",plan["planId"])):
            result=invoke(corp,public,*args,code=4,env=temp_env(path))
            assert "temporary directory" in result["error"].lower() and not result["applied"],result
            assert metadata_snapshot(corp,private,public)==before
            assert sorted(p.name for p in path.iterdir())==contents
    # Similar path prefix is not containment; approval uses the safe sibling.
    assert invoke(corp,public,"--approve",plan["planId"],env=temp_env(safe))["applied"]
    assert not list(safe.iterdir())
    assert init_json(cli("init","--repo",str(corp),"--rollback","--json",env=temp_env(safe)))["rolledBack"]
    print("Unsafe scratch roots refused; safe sibling preview and approval: PASS",flush=True)

def history_limit_regressions(root):
    corp,private,public=fixture(root,"shared")
    seed=root/"seed"
    plan=invoke(corp,public,"--dry-run")
    assert plan["canApply"]
    # Generate a long real commit chain in one native Git process, not 998 subprocesses.
    parent=git(seed,"rev-parse","HEAD")
    records=[]
    for i in range(1,999):
        message=f"History {i}"
        records.append(f"commit refs/heads/main\nmark :{i}\ncommitter Test <test@example.invalid> 1700000000 +0000\ndata {len(message)}\n{message}\nfrom {parent}\n\n")
        parent=f":{i}"
    subprocess.run(["git","fast-import","--quiet"],cwd=seed,input="".join(records).encode(),
                   capture_output=True,check=True,timeout=90)
    assert git(seed,"rev-list","--count","HEAD")=="999"
    (seed/".claude").mkdir()
    (seed/".claude/hidden.txt").write_text("protected history",encoding="utf-8")
    commit(seed,"Protected 1000th commit")
    git(seed,"push",str(public),"main")
    assert git(public,"rev-list","--count","HEAD")=="1000"
    before=metadata_snapshot(corp,private,public)
    # At exactly 1000, continue to policy validation; do not reject on commit count.
    result=invoke(corp,public,"--dry-run",code=4)
    assert "protected path" in result["error"].lower(),result
    assert metadata_snapshot(corp,private,public)==before
    (seed/".claude/hidden.txt").unlink()
    commit(seed,"Remove protected path")
    git(seed,"commit","--allow-empty","-m","Beyond limit")
    git(seed,"push",str(public),"main")
    assert git(public,"rev-list","--count","HEAD")=="1002"
    assert git(public,"rev-list","--count","--max-count=1001","--all")=="1001"
    home=root/"history-trace";home.mkdir()
    trace=home/"events.json"
    git(root,"config","--file",str(home/".gitconfig"),"trace2.eventTarget",trace.as_posix())
    env=dict(os.environ,HOME=str(home),USERPROFILE=str(home),XDG_CONFIG_HOME=str(home))
    env["DOTNET_CLI_HOME"]=env.get("DOTNET_CLI_HOME") or str(Path.home())
    env["DOTNET_NOLOGO"]="1"
    before=metadata_snapshot(corp,private,public)
    for args in (("--dry-run",),("--approve",plan["planId"])):
        result=invoke(corp,public,*args,code=4,env=env)
        assert "history scan limit" in result["error"].lower() and not result["applied"],result
        assert metadata_snapshot(corp,private,public)==before
    calls=[]
    for line in trace.read_text(encoding="utf-8").splitlines():
        event=json.loads(line)
        argv=event.get("argv",[])
        if event.get("event")=="start" and "rev-list" in argv and "--all" in argv:
            calls.append(argv)
    assert len(calls)==2 and all("--max-count=1001" in argv for argv in calls),calls
    print("Public history cap: exact boundary, bounded enumeration, refusal without mutation: PASS",flush=True)

def output_limit_regressions(root):
    root.mkdir()
    corp,private,public=fixture(root/"stdout","shared")
    plan=invoke(corp,public,"--dry-run")
    seed=root/"stdout"/"seed"
    base=git(seed,"rev-parse","HEAD")
    blob=git(seed,"rev-parse","HEAD:product.txt")
    def mktree(data):
        return subprocess.check_output(["git","mktree"],cwd=seed,input=data.encode()).decode().strip()
    # Reuse one subtree to amplify ls-tree output without a large pack or checkout.
    subtree=mktree("".join(f"100644 blob {blob}\tfile{i:04d}"+'x'*160+'\n' for i in range(200)))
    tree=mktree("".join(f"040000 tree {subtree}\tdir{i:04d}"+'x'*40+'\n' for i in range(200)))
    tip=git(seed,"commit-tree",tree,"-p",base,"-m","Oversized tree")
    git(seed,"push",str(public),f"{tip}:refs/heads/main")
    native=subprocess.check_output(["git","ls-tree","-r","-z","--full-tree",tip],cwd=public)
    assert len(native)>8_000_000
    before=metadata_snapshot(corp,private,public)
    safe=root/"stdout-scratch";safe.mkdir()
    scratch_env=dict(os.environ,TMPDIR=str(safe),TMP=str(safe),TEMP=str(safe))
    for args in (("--dry-run",),("--approve",plan["planId"])):
        result=invoke(corp,public,*args,code=4,env=scratch_env)
        assert "stdout output limit" in result["error"].lower() and not result["applied"],result
        assert metadata_snapshot(corp,private,public)==before
        assert not list(safe.glob("gitpublish-init-*")),list(safe.iterdir())
    corp,private,public=fixture(root/"stderr","shared")
    plan=invoke(corp,public,"--dry-run")
    home=root/"stderr-home";home.mkdir()
    # Git itself emits trace2 events to stderr; synthetic values only. No shell
    # wrappers or inherited GIT_* overrides are needed by the product process.
    config=home/".gitconfig"
    config.write_text("[trace2]\n eventTarget = 2\n configParams = resourceprobe.*\n[resourceprobe]\n"+
                      "".join(f" value{i} = {'x'*64000}\n" for i in range(20)),encoding="utf-8")
    env=dict(os.environ,HOME=str(home),USERPROFILE=str(home),XDG_CONFIG_HOME=str(home))
    env["DOTNET_CLI_HOME"]=env.get("DOTNET_CLI_HOME") or str(Path.home())
    env["DOTNET_NOLOGO"]="1"
    native=subprocess.run(["git","rev-parse","--show-toplevel"],cwd=corp,
                          env=dict(env,GIT_CONFIG_GLOBAL=str(config)),capture_output=True,check=True,timeout=30)
    assert len(native.stderr)>1024*1024 and len(native.stdout)<1024
    before=metadata_snapshot(corp,private,public)
    for args in (("--dry-run",),("--approve",plan["planId"])):
        result=invoke(corp,public,*args,code=4,env=env)
        assert "stderr output limit" in result["error"].lower() and not result["applied"],result
        assert metadata_snapshot(corp,private,public)==before
    result=doctor_json(cli("doctor","--repo",str(corp),"--json",code=4,env=env))
    assert "stderr output limit" in result["message"].lower() and not result["prerequisitesMet"],result
    assert metadata_snapshot(corp,private,public)==before
    print("Git stdout and stderr byte limits, structured refusal without mutation: PASS",flush=True)

def network_path_regressions(root):
    corp,private,public=fixture(root,"empty")
    plan=invoke(corp,public,"--dry-run")
    # Use only loopback names, never a real external SMB host. These strings
    # must be rejected lexically, with the specific error, before any probe.
    paths=(r"\\127.0.0.1\gitpublish-no-share\public.git",
           "//127.0.0.1/gitpublish-no-share/public.git",
           r"\\?\UNC\127.0.0.1\gitpublish-no-share\public.git",
           r"\\.\UNC\127.0.0.1\gitpublish-no-share\public.git",
           r"\\?\C:\gitpublish-no-repo.git",
           r"\\.\C:\gitpublish-no-repo.git",
           r"/\127.0.0.1\gitpublish-no-share\public.git")
    before=metadata_snapshot(corp,private,public)
    for endpoint in paths:
        for args in (("--dry-run",),("--approve",plan["planId"])):
            result=invoke(corp,endpoint,*args,code=3)
            assert "network and device remote paths" in result["error"].lower() and not result["applied"],result
            assert metadata_snapshot(corp,private,public)==before
    print("Network and device remote paths refused before probes: PASS",flush=True)

def replacement_ref_regressions(root):
    corp,private,public=fixture(root,"empty")
    plan=invoke(corp,public,"--dry-run")
    (corp/"product.txt").write_bytes(b"PRIVATE_SENTINEL synthetic\n")
    commit(corp,"Prohibited committed content")
    oid=git(corp,"rev-parse","HEAD:product.txt")
    replacement=subprocess.check_output(["git","hash-object","-w","--stdin"],cwd=corp,
                                        input=b"benign synthetic\n").decode().strip()
    git(corp,"replace",oid,replacement)
    assert git(corp,"cat-file","blob",oid)=="benign synthetic"
    assert git(corp,"--no-replace-objects","cat-file","blob",oid)=="PRIVATE_SENTINEL synthetic"
    before=metadata_snapshot(corp,private,public)
    for args in (("--dry-run",),("--approve",plan["planId"])):
        result=invoke(corp,public,*args,code=3)
        assert "replacement refs" in result["error"].lower() and not result["applied"],result
        assert metadata_snapshot(corp,private,public)==before
    git(corp,"replace","-d",oid)
    before=metadata_snapshot(corp,private,public)
    result=invoke(corp,public,"--dry-run",code=3)
    assert "suspicious eligible content" in result["error"].lower() and not result["applied"],result
    assert metadata_snapshot(corp,private,public)==before
    print("Replacement refs cannot hide prohibited committed content: PASS",flush=True)

def main():
    print(run(["dotnet","run","--project",str(ROOT/"tests/product/process/GitPublish.ProcessTests.csproj")]),flush=True)
    for args in (("--repo","--json"),("--upstream","--json"),("--approve","--json"),
                 ("--json","--repo"),("--json","--upstream","--bad"),
                 ("--json","--approve","-h"),("--json","--rollback","--dry-run")):
        cli("init",*args,code=2)
    with tempfile.TemporaryDirectory(prefix="gitpublish init ",ignore_cleanup_errors=True) as temp:
        root=Path(temp)
        for kind,state in (("shared","shared-baseline-candidate"),("unrelated","integration-required"),("empty","first-release-required")):
            check_kind(root/kind,kind,state)
        corp,private,public=fixture(root/"different","different")
        p=invoke(corp,public,"--dry-run",code=4)
        assert p["disposition"]=="reconciliation-required" and not p["canApply"]
        assert invoke(corp,public,"--approve",p["planId"],code=4)["error"]
        assert not (corp/".git/gitpublish").exists()
        for kind in ("invalid","unsafe"):
            corp,private,public=fixture(root/kind,kind)
            assert invoke(corp,public,"--dry-run",code=3 if kind=="invalid" else 4)["error"]
            assert not (corp/".git/gitpublish").exists()
        corp,private,public=fixture(root/"stale","shared")
        p=invoke(corp,public,"--dry-run")
        (corp/"product.txt").write_bytes(b"modified\n"); commit(corp,"Changed after preview")
        assert invoke(corp,public,"--approve",p["planId"],code=4)["error"]
        (corp/"dirty.txt").write_bytes(b"uncommitted")
        assert invoke(corp,public,"--dry-run",code=4)["error"]
        corp,private,public=fixture(root/"identity","shared")
        assert invoke(corp,private,"--dry-run",code=3)["error"]
        git(corp,"remote","set-url","--push","origin",str(public))
        assert invoke(corp,public,"--dry-run",code=3)["error"]
        encoding_regressions(root/"encoding")
        format_regressions(root/"formats")
        cache_regression(root/"cache")
        path_whitespace_regression(root/"path-whitespace")
        branch_identity_regressions(root/"branch-identity")
        bom_metadata_regressions(root/"bom-metadata")
        url_identity_regressions(root/"url-identity")
        transport_isolation_regression(root/"transport-isolation")
        shallow_history_regressions(root/"shallow-history")
        scratch_root_regressions(root/"scratch-root")
        history_limit_regressions(root/"history-limit")
        output_limit_regressions(root/"output-limit")
        network_path_regressions(root/"network-path")
        replacement_ref_regressions(root/"replacement-refs")
        print("M1 initialization cases passed.",flush=True)
if __name__=="__main__": main()
