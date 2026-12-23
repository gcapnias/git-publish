"""TC11–TC13: interruption, confidentiality stress, independent developer coordination."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import copy
import os
import shlex
import threading
from lab import Lab, PRIVATE, PRODUCT, check
from sync_experiment import reconcile, projected
from recovery_experiment import prepare, resume, Interrupted
from shared_state_experiment import SharedState, adopt_checkpoint, second_developer
from cases_gate_b import stopped, paired, git_common

def divergence(lab):
    lab.write(lab.private,"src/Service.cs",b"// corporate change\n"); lab.commit(lab.private,"Corporate edit")
    lab.write(lab.client,"src/Controller.cs",b"// client change\n"); lab.commit(lab.client,"Client edit")
    lab.git(lab.client,"push"); lab.pull_public()
    return lab

def completed(lab, journal):
    data=resume(lab,journal)
    check(data["completed"],"Operation not completed")
    paired(lab)
    check(lab.tip(lab.origin)==lab.head(lab.public) and lab.tip(lab.remote_private)==lab.head(lab.private),"Remote tips not synchronized")
    check(lab.tree(lab.public)["src/Service.cs"]==b"// corporate change\n","Corporate edit lost")
    check(lab.tree(lab.public)["src/Controller.cs"]==b"// client change\n","Client edit lost")
    check(all(lab.tree(lab.private)[p]==v for p,v in PRIVATE.items()),"Private context lost")
    heads=(lab.head(lab.private),lab.head(lab.public),lab.checkpoint())
    resume(lab,journal)
    check(heads==(lab.head(lab.private),lab.head(lab.public),lab.checkpoint()),"Retry created extra commit")
    lab.public_history_safe()
    return data

def tc11(root):
    for point in ["after-private-commit","after-public-commit","after-private-push","before-public-push","after-public-push","after-checkpoint"]:
        lab=divergence(Lab(root/point).setup())
        journal=lab.root/"operation.json"
        initial=prepare(lab,journal)
        check("private_full" not in initial and "private_expected_digest" in initial,"Journal must not copy excluded file bytes")
        try: resume(lab,journal,fail_at=point)
        except Interrupted as exc: check(str(exc)==point,"Incorrect interruption")
        else: raise AssertionError("Expected injected interruption")
        p_count=lab.text(lab.private,"rev-list","--count",initial["start_private"]+"..HEAD")
        o_count=lab.text(lab.public,"rev-list","--count",initial["start_public"]+"..HEAD")
        check(int(p_count)<=1 and int(o_count)<=1,"Duplicate commits before recovery")
        # Fresh object, persisted journal; the recovery function has no in-memory phase state.
        reopened=copy.copy(lab)
        data=completed(reopened,journal)
        check(lab.text(lab.private,"rev-list","--count",initial["start_private"]+"..HEAD")=="1","Private commit duplicated")
        check(lab.text(lab.public,"rev-list","--count",initial["start_public"]+"..HEAD")=="1","Public commit duplicated")
    # Simulate incomplete file application before commit: no automatic destructive repair.
    lab=divergence(Lab(root/"dirty-interruption").setup())
    journal=lab.root/"operation.json"; prepare(lab,journal)
    lab.write(lab.private,"src/Controller.cs",b"// interrupted partial write\n")
    try: resume(lab,journal)
    except AssertionError as e: check("dirty working tree" in str(e),"Unexpected rejection")
    else: raise AssertionError("Dirty interruption should require review")
    check((lab.private/"src/Controller.cs").read_bytes()==b"// interrupted partial write\n","Partial edit lost")
    lab.git(lab.private,"restore","--","src/Controller.cs")  # explicit fixture recovery only
    completed(lab,journal)
    # A rejected publication means the public remote has advanced. No force or automatic overwrite.
    lab=divergence(Lab(root/"competing-client-push").setup())
    journal=lab.root/"operation.json"; prepare(lab,journal)
    try: resume(lab,journal,fail_at="before-public-push")
    except Interrupted: pass
    else: raise AssertionError("Missing interruption")
    lab.write(lab.client,"docs/usage.md",b"Client advanced during sync\n")
    client_tip=lab.commit(lab.client,"Concurrent client commit"); lab.git(lab.client,"push")
    denied=lab.git(lab.public,"push","origin","main",allowed=(1,))
    check(denied.returncode==1,"Expected native non-fast-forward rejection")
    try: resume(lab,journal)
    except AssertionError as e: check("Remote advanced unexpectedly" in str(e),"Wrong recovery refusal")
    else: raise AssertionError("Unexpected remote advance must stop")
    check(lab.tip(lab.origin)==client_tip,"Client update was overwritten")
    # Explicit human recovery: native public merge, preserve old journal, re-plan from old checkpoint.
    lab.git(lab.public,"pull","--no-rebase","--no-edit")
    journal.rename(lab.root/"abandoned-operation.json")
    prepare(lab,journal); data=resume(lab,journal); check(data["completed"],"Replanned recovery incomplete")
    paired(lab); check(lab.tree(lab.public)["docs/usage.md"]==b"Client advanced during sync\n","Concurrent client work lost")
    check(lab.ancestor(lab.public,client_tip,lab.head(lab.public)),"Client history lost")
    lab.public_history_safe()
    return "Six interrupted boundaries resume without duplicate commits; partial write and remote advance fail closed, then explicit reviewed recovery converges."

def tc12(root):
    # Synthetic confidential text that is not an exact copy of any excluded file.
    lab=Lab(root/"marker").setup()
    lab.write(lab.private,"src/Leak.cs",b"// Example PRIVATE_SENTINEL embedded in an eligible file\n")
    lab.commit(lab.private,"Marker test"); stopped(lab,"Synthetic disclosure marker"); lab.public_history_safe()
    # Filter editing requires explicit policy review (fixed experimental rules).
    lab=Lab(root/"filter-change").setup()
    lab.write(lab.private,".gitpublishignore",b"/.beads/\n"); lab.commit(lab.private,"Expand publication scope")
    stopped(lab,"fixed lab filter"); lab.public_history_safe()
    for name,data in [("binary",b"\x00\xff"),("lfs",b"version https://git-lfs.github.com/spec/v1\noid sha256:"+b"0"*64+b"\nsize 10\n")]:
        lab=Lab(root/name).setup()
        lab.write(lab.private,"src/Unsupported.dat",data); lab.commit(lab.private,"Unsupported file")
        stopped(lab,"Unsupported"); lab.public_history_safe()
    for mode in ("symlink","executable","gitlink"):
        lab=Lab(root/mode).setup()
        if mode=="symlink":
            (lab.private/"src/link").symlink_to("../docs/adr/001.md"); lab.commit(lab.private,"Symlink")
        elif mode=="executable":
            lab.write(lab.private,"src/script.sh",b"#!/bin/sh\n")
            lab.git(lab.private,"add","src/script.sh"); lab.git(lab.private,"update-index","--chmod=+x","src/script.sh")
            lab.git(lab.private,"commit","-m","Executable mode")
        else:
            lab.git(lab.private,"update-index","--add","--cacheinfo",f"160000,{lab.head(lab.private)},src/submodule")
            lab.git(lab.private,"commit","-m","Gitlink fixture")
        stopped(lab,"Unsupported file mode"); lab.public_history_safe()
    # An ignored file is not visible to git status. Verify the destination is protected anyway.
    lab=Lab(root/"ignored-destination").setup()
    lab.write(lab.private,".gitignore",PRODUCT[".gitignore"]+b"/local-note.txt\n"); lab.commit(lab.private,"Local ignore")
    reconcile(lab); lab.push_public(); lab.push_private()
    lab.git(lab.client,"pull","--ff-only")
    lab.write(lab.private,"local-note.txt",b"PRIVATE_SENTINEL local ignored content\n")
    lab.write(lab.client,"local-note.txt",b"client eligible note\n")
    lab.git(lab.client,"add","-f","local-note.txt"); lab.git(lab.client,"commit","-m","Client note")
    lab.git(lab.client,"push"); lab.pull_public()
    check(lab.clean(lab.private),"Fixture ignored file should be invisible to status")
    stopped(lab,"Unexpected destination path")
    check((lab.private/"local-note.txt").read_bytes()==b"PRIVATE_SENTINEL local ignored content\n","Ignored content overwritten")
    # Changed remote identity cannot start durable publication.
    lab=Lab(root/"wrong-remote").setup()
    lab.git(lab.public,"remote","set-url","--push","origin",lab.remote_private)
    try: prepare(lab,lab.root/"operation.json")
    except AssertionError as e: check("Unexpected public destination" in str(e),"Wrong destination rejection")
    else: raise AssertionError("Wrong remote accepted")
    # Actual Git pre-push guard: accept only the fixture private URL. Demonstrate its limits on separate sink.
    lab=Lab(root/"hook").setup()
    hook=lab.private/".git/hooks/pre-push"
    hook.write_text("#!/bin/sh\nif [ \"$2\" != "+shlex.quote(str(lab.remote_private))+" ]; then\n echo 'GitPublish lab: private push destination denied' >&2\n exit 1\nfi\n",encoding="utf-8")
    hook.chmod(0o755)
    lab.git(lab.private,"remote","add","origin",lab.origin)
    lab.write(lab.private,"docs/adr/001.md",b"PRIVATE_SENTINEL hook probe\n"); lab.commit(lab.private,"PRIVATE_SENTINEL hook probe")
    blocked=lab.git(lab.private,"push","origin","main",allowed=(1,))
    check(b"destination denied" in blocked.stderr,"Hook not invoked")
    blocked=lab.git(lab.private,"push",lab.origin,"main",allowed=(1,))
    check(b"destination denied" in blocked.stderr,"Direct URL push not blocked")
    lab.push_private()
    # Do NOT bypass the hook against origin: demonstrate the failure on a separately disposable sink.
    sink=lab.root/"unsafe-sink.git"; lab.git(None,"init","--bare","--initial-branch=main",sink)
    guarded=lab.git(lab.private,"push",sink,"main",allowed=(1,))
    check(b"destination denied" in guarded.stderr,"Sink not guarded")
    lab.git(lab.private,"push","--no-verify",sink,"main")
    check(b"PRIVATE_SENTINEL" in lab.git(sink,"show","HEAD:docs/adr/001.md").stdout,
          "Negative control should show bypass leaks test marker")
    lab.public_history_safe()
    return "Known synthetic marker, filter changes, binary/LFS/special Git modes, ignored overwrite and wrong remote rejected; actual hook blocks ordinary pushes but --no-verify negative control proves hooks are not a security boundary."

def tc13(root):
    alice=Lab(root/"independent-developers").setup()
    bob=second_developer(alice,"bob")
    check(git_common(alice,alice.private)!=git_common(bob,bob.private),"Corporate clones share object database")
    check(git_common(alice,alice.public)!=git_common(bob,bob.public),"Public clones share object database")
    sa=SharedState.bootstrap(alice,alice.root/"alice-state")
    sb=SharedState.clone(bob,bob.root/"state")
    alice.write(alice.private,"src/Alice.cs",b"// Alice\n"); alice.commit(alice.private,"Alice local edit")
    bob.write(bob.private,"src/Bob.cs",b"// Bob\n"); bob.commit(bob.private,"Bob local edit")
    check(sa.claim("alice-1","Alice"),"Alice claim failed")
    check(not sb.claim("bob-stale","Bob"),"Stale competing state push succeeded")
    check(sb.refresh()["status"]=="busy","Busy state not visible")
    check(not sb.claim("bob-busy","Bob"),"Busy claim accepted")
    check(sa.owns("alice-1","Alice"),"Alice does not own claim")
    ja=alice.root/"operation.json"; sa.prepare_claimed("alice-1","Alice",ja)
    try: sa.resume_claimed("alice-1","Alice",ja,fail_at="after-public-push")
    except Interrupted: pass
    else: raise AssertionError("Missing interrupted coordination")
    check(sb.refresh()["status"]=="busy","Claim disappeared after interruption")
    check(not sb.claim("bob-during-recovery","Bob"),"Busy recovery lock stolen")
    try: sb.resume_claimed("alice-1","Bob",ja)
    except AssertionError as e: check("No current exclusive claim" in str(e),"Incorrect unauthorized-resume refusal")
    else: raise AssertionError("Wrong owner resumed the operation")
    sa.resume_claimed("alice-1","Alice",ja); sa.finish("alice-1","Alice",alice.checkpoint())
    # Bob must fetch/merge independent local commit and adopt the shared checkpoint.
    state=sb.refresh(); check(state["status"]=="idle","Claim not released")
    bob.git(bob.private,"pull","--no-rebase","--no-edit")
    bob.pull_public(); adopt_checkpoint(bob,state)
    check("src/Bob.cs" in bob.tree(bob.private),"Bob local work lost")
    # Client advances public after Alice; Bob incorporates it before claiming.
    alice.git(alice.client,"pull","--ff-only")
    alice.write(alice.client,"docs/usage.md",b"Concurrent client contribution\n")
    client_tip=alice.commit(alice.client,"Client contribution"); alice.git(alice.client,"push"); bob.pull_public()
    check(sb.claim("bob-1","Bob") and sb.owns("bob-1","Bob"),"Bob claim failed")
    jb=bob.root/"operation.json"; sb.prepare_claimed("bob-1","Bob",jb); sb.resume_claimed("bob-1","Bob",jb); sb.finish("bob-1","Bob",bob.checkpoint())
    paired(bob); result=bob.tree(bob.public)
    check(result["src/Alice.cs"]==b"// Alice\n" and result["src/Bob.cs"]==b"// Bob\n","Developer work lost")
    check(result["docs/usage.md"]==b"Concurrent client contribution\n","Client contribution lost")
    check(bob.ancestor(bob.public,client_tip,bob.head(bob.public)),"Client history lost")
    check(sa.refresh()["checkpoint"]==bob.checkpoint(),"Shared checkpoint not updated")
    bob.public_history_safe()
    # Actual concurrent push race from two stale state checkouts, on a fresh pair.
    l=Lab(root/"simultaneous-claim").setup(); b=second_developer(l,"bob")
    s1=SharedState.bootstrap(l,l.root/"alice-state"); s2=SharedState.clone(b,b.root/"state")
    barrier=threading.Barrier(2)
    def compete(state,identifier):
        barrier.wait(timeout=10)
        return state.claim(identifier,identifier)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a=pool.submit(compete,s1,"alice-race"); c=pool.submit(compete,s2,"bob-race")
        outcome=[a.result(),c.result()]
    check(sum(outcome)==1,"Exactly one competing Git push must win")
    winner=s1 if outcome[0] else s2; loser=s2 if outcome[0] else s1
    owner="alice-race" if outcome[0] else "bob-race"
    check(winner.owns(owner,owner),"Race winner not recorded")
    check(loser.refresh()["owner"]==owner,"Race loser cannot observe winner")
    winner.finish(owner,owner,winner.lab.checkpoint())
    check(loser.refresh()["status"]=="idle","Claim not released")
    l.public_history_safe()
    return "Independent clones, stale claims, interruption-held claim, native merge of Bob's local change, client contribution and actual simultaneous claim race; one Git CAS winner."

CASES_C={"TC11":tc11,"TC12":tc12,"TC13":tc13}
