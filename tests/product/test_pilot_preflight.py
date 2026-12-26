"""Regression tests for M6 refusal paths; no installed tool or remote access required."""
import os
from pathlib import Path
import sys
import shlex
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_pilot as pilot
import prepare_pilot_ci as ci


class PilotPreflightTests(unittest.TestCase):
    def test_hosted_refused_before_any_git_or_workspace(self):
        for provider, base in (("github", "https://github.com/example/"),
                               ("azure", "https://dev.azure.com/example/project/_git/")):
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as temp:
                workspace=Path(temp)/"pilot"
                argv=["test_pilot.py","--provider",provider,
                      "--origin",base+"git-publish-pilot-origin.git",
                      "--upstream",base+"git-publish-pilot-upstream.git",
                      "--confirm","SEED-EMPTY-SYNTHETIC-PILOT","--workspace",str(workspace)]
                with patch.object(sys,"argv",argv), patch.object(pilot,"git") as git:
                    with self.assertRaisesRegex(RuntimeError,"Hosted pilot is disabled"):
                        pilot.main()
                    git.assert_not_called()
                self.assertFalse(workspace.exists())

    def test_unsafe_inherited_settings_refused_before_setup(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            home=root/"home";home.mkdir()
            config=home/".gitconfig"
            included=home/"redirect.cfg"
            xdg=home/"xdg";xdg.mkdir()
            # No environment Git overrides survive the pilot's Git wrapper.
            # Write only the isolated fixture config; never modify real user config.
            included.write_text('[url "https://example.invalid/"]\n'
                                '\tpushInsteadOf = https://github.com/\n',encoding="utf-8")
            configs={
                "unconditional": '[include]\n\tpath = redirect.cfg\n',
                "conditional": '[includeIf "gitdir:**/seed/"]\n\tpath = redirect.cfg\n',
                "insteadOf": '[url "https://example.invalid/"]\n\tinsteadOf = https://github.com/\n',
                "pushInsteadOf": '[url "https://example.invalid/"]\n\tpushInsteadOf = https://github.com/\n',
                "origin_pushurl": '[remote "origin"]\n\tpushurl = https://example.invalid/remote.git\n',
                "origin_url": '[remote "origin"]\n\turl = https://example.invalid/remote.git\n',
                "upstream_pushurl": '[remote "upstream"]\n\tpushurl = https://example.invalid/remote.git\n',
                "arbitrary_remote_push": '[remote "other"]\n\tpush = refs/heads/main:refs/heads/other\n',
                "arbitrary_remote_url": '[remote "other"]\n\turl = https://example.invalid/remote.git\n',
                "origin_receivepack": '[remote "origin"]\n\treceivepack = git-receive-pack\n',
                "fsmonitor": '[core]\n\tfsmonitor = monitor.sh\n',
                "attributesfile": '[core]\n\tattributesFile = custom-attributes\n',
                "worktree": '[core]\n\tworktree = other-worktree\n',
                "filter_clean": '[filter "fixture"]\n\tclean = cat\n',
                "filter_smudge": '[filter "fixture"]\n\tsmudge = cat\n',
                "filter_process": '[filter "fixture"]\n\tprocess = fixture-process\n',
                "unknown_alias": '[alias]\n\tfixture = !echo harmless\n',
                "invalid_allowed_value": '[core]\n\tautocrlf = false\n\tautocrlf = unexpected\n',
            }
            with patch.dict(os.environ,{"HOME":str(home),"USERPROFILE":str(home),
                                        "XDG_CONFIG_HOME":str(xdg)}):
                for name,contents in configs.items():
                    with self.subTest(case=name):
                        config.write_text(contents,encoding="utf-8")
                        # Confirm native Git sees the fixture's literal directive.
                        code,raw=pilot.git(root,"config","--global","--no-includes","--get-regexp",
                                           r"^(include.*\.path|url\..*\.(insteadof|pushinsteadof)|remote\..+|core\.(fsmonitor|attributesfile|worktree|autocrlf)|filter\..+|alias\..+)$",
                                           allow_failure=True)
                        self.assertEqual(code,0)
                        self.assertTrue(raw)
                        if name=="conditional":
                            code,_=pilot.git(root,"config","--includes","--get-regexp",
                                             r"^url\..*\.pushinsteadof$",allow_failure=True)
                            self.assertEqual(code,1,"conditional rewrite unexpectedly active at workspace root")
                            seed=root/"seed";seed.mkdir()
                            pilot.g(seed,"init","--template=")
                            code,_=pilot.git(seed,"config","--includes","--get-regexp",
                                             r"^url\..*\.pushinsteadof$",allow_failure=True)
                            self.assertEqual(code,0,"fixture must activate only inside seed repository")
                        workspace=root/("pilot-"+name)
                        original_git=pilot.git
                        def readonly_git(repo,*args,**kwargs):
                            self.assertIn(args[0],("rev-parse","config"),
                                          "pilot tried to perform an operation before refusal")
                            return original_git(repo,*args,**kwargs)
                        with patch.object(sys,"argv",["test_pilot.py","--workspace",str(workspace)]), \
                             patch.object(pilot,"git",side_effect=readonly_git):
                            with self.assertRaisesRegex(RuntimeError,"configuration includes, URL rewrites"):
                                pilot.main()
                        self.assertTrue(workspace.is_dir())
                        self.assertEqual(list(workspace.iterdir()),[],"pilot created unexpected files")


    def test_inherited_hook_refusal_prevents_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            home=root/"home";home.mkdir()
            xdg=home/"xdg";xdg.mkdir()
            hooks=home/"hooks";hooks.mkdir()
            marker=root/"hook-executed"
            # A harmless hook writes only inside this disposable fixture.
            hook=hooks/"pre-commit"
            hook.write_bytes(("#!/bin/sh\n"
                              "printf 'executed\\n' > "+shlex.quote(marker.as_posix())+"\n").encode())
            hook.chmod(0o755)
            (home/".gitconfig").write_text('[core]\n\thooksPath = "'+hooks.as_posix()+'"\n',
                                           encoding="utf-8")
            with patch.dict(os.environ,{"HOME":str(home),"USERPROFILE":str(home),
                                        "XDG_CONFIG_HOME":str(xdg)}):
                code,raw=pilot.git(root,"config","--global","--no-includes","--get-regexp",
                                   r"^core\.hookspath$",allow_failure=True)
                self.assertEqual(code,0)
                self.assertIn(hooks.as_posix(),raw)
                # Positive control: an empty template does not disable this hook.
                probe=root/"control";probe.mkdir()
                pilot.g(probe,"init","--template=")
                pilot.configure(probe,"Hook Fixture")
                pilot.g(probe,"commit","--allow-empty","-m","Sentinel control")
                self.assertEqual(marker.read_text(encoding="utf-8").strip(),"executed")
                marker.unlink()
                workspace=root/"pilot"
                original_git=pilot.git
                def readonly_git(repo,*args,**kwargs):
                    self.assertIn(args[0],("rev-parse","config"))
                    return original_git(repo,*args,**kwargs)
                with patch.object(sys,"argv",["test_pilot.py","--workspace",str(workspace)]), \
                     patch.object(pilot,"git",side_effect=readonly_git):
                    with self.assertRaisesRegex(RuntimeError,"configuration includes, URL rewrites.*hooks"):
                        pilot.main()
                self.assertTrue(workspace.is_dir())
                self.assertEqual(list(workspace.iterdir()),[])
                self.assertFalse(marker.exists(),"inherited hook ran during refused pilot")


    def test_ci_wrapper_refuses_nonhosted_runner_and_invalid_origins(self):
        with patch.dict(os.environ,{"GITHUB_ACTIONS":"false"}), \
             patch.object(ci,"config_files") as files:
            with self.assertRaisesRegex(RuntimeError,"restricted to disposable"):
                ci.main()
            files.assert_not_called()
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/".gitconfig"
            raw="global\0file:"+str(path)+"\0filter.lfs.clean\0command\0command line:\0protocol.ext.allow\0"
            self.assertEqual(ci.parse_config_origins(raw),[("global",path)])
            for invalid in ("local\0file:"+str(path)+"\0core.autocrlf\0",
                            "global\0file:relative/.gitconfig\0core.autocrlf\0",
                            "global\0stdin:\0core.autocrlf\0",
                            "global\0file:"+str(path)+"\0",
                            "command\0command line:\0core.hookspath\0"):
                with self.subTest(case=invalid):
                    with self.assertRaises(RuntimeError):
                        ci.parse_config_origins(invalid)
        self.assertEqual(pilot.unsafe_config_categories(
            ["remote.private-name.pushurl","filter.private-name.clean"]),
            "external filter, inherited remote")

    def test_ci_wrapper_restores_original_files_after_success_and_failure(self):
        for fail in (False,True):
            with self.subTest(fail=fail), tempfile.TemporaryDirectory() as temp:
                root=Path(temp)
                config=root/".gitconfig"; original=b"[filter \"fixture\"]\n\tclean = cat\n"
                config.write_bytes(original)
                with patch.object(ci,"require_hosted_runner"), \
                     patch.object(ci,"config_files",return_value=[("global",config)]), \
                     patch.object(pilot,"read_inherited_config",return_value=[
                         ("command","protocol.ext.allow","never")]), \
                     patch.object(pilot,"preflight_config") as preflight:
                    def run():
                        with ci.clean_runner_config(root):
                            preflight.assert_called_once_with(root)
                            self.assertFalse(config.exists())
                            backups=list(root.glob(".gitconfig.gitpublish-backup-*"))
                            self.assertEqual(len(backups),1)
                            self.assertEqual(backups[0].read_bytes(),original)
                            if fail:
                                raise RuntimeError("simulated pilot failure")
                    if fail:
                        with self.assertRaisesRegex(RuntimeError,"simulated pilot failure"):
                            run()
                    else:
                        run()
                self.assertEqual(config.read_bytes(),original)
                self.assertEqual(list(root.iterdir()),[config])

    def test_ci_wrapper_restores_partial_backup_on_error(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            first=root/".gitconfig";first.write_bytes(b"first")
            second=root/"config";second.write_bytes(b"second")
            real_move=ci.move_config
            def move(scope,source,destination):
                if source==second:
                    raise RuntimeError("simulated rename failure")
                real_move(scope,source,destination)
            with patch.object(ci,"require_hosted_runner"), \
                 patch.object(ci,"config_files",return_value=[("global",first),("global",second)]), \
                 patch.object(ci,"move_config",side_effect=move), \
                 patch.object(pilot,"preflight_config") as preflight:
                with self.assertRaisesRegex(RuntimeError,"simulated rename failure"):
                    with ci.clean_runner_config(root):
                        self.fail("pilot ran after incomplete backup")
                preflight.assert_not_called()
            self.assertEqual(first.read_bytes(),b"first")
            self.assertEqual(second.read_bytes(),b"second")
            self.assertEqual(set(root.iterdir()),{first,second})

    def test_inherited_upload_pack_hook_refusal_prevents_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            home=root/"home";home.mkdir()
            xdg=home/"xdg";xdg.mkdir()
            marker=root/"pack-hook-executed"
            hook=home/"pack-hook.sh"
            hook.write_bytes(("#!/bin/sh\n"
                              "printf 'executed\\n' > "+shlex.quote(marker.as_posix())+"\n"
                              'exec "$@"\n').encode())
            hook.chmod(0o755)
            (home/".gitconfig").write_text('[uploadpack]\n\tpackObjectsHook = "'
                                           +shlex.quote(hook.as_posix())+'"\n',encoding="utf-8")
            with patch.dict(os.environ,{"HOME":str(home),"USERPROFILE":str(home),
                                        "XDG_CONFIG_HOME":str(xdg)}):
                # Positive control: Git's local --no-local clone invokes the
                # inherited command in the protected (global) config scope.
                source=root/"control-source";source.mkdir()
                pilot.g(source,"init","--template=","--initial-branch=main")
                pilot.configure(source,"Pack Fixture")
                pilot.commit(source,"fixture.txt",b"synthetic\n","Pack sentinel control")
                pilot.g(root,"clone","--template=","--no-local","--",str(source),str(root/"control-clone"))
                self.assertEqual(marker.read_text(encoding="utf-8").strip(),"executed")
                marker.unlink()
                workspace=root/"pilot"
                original_git=pilot.git
                def readonly_git(repo,*args,**kwargs):
                    self.assertIn(args[0],("rev-parse","config"))
                    return original_git(repo,*args,**kwargs)
                with patch.object(sys,"argv",["test_pilot.py","--workspace",str(workspace)]), \
                     patch.object(pilot,"git",side_effect=readonly_git):
                    with self.assertRaisesRegex(RuntimeError,"Categories: .*upload-pack"):
                        pilot.main()
                self.assertTrue(workspace.is_dir())
                self.assertEqual(list(workspace.iterdir()),[])
                self.assertFalse(marker.exists(),"inherited upload-pack hook ran during refusal")

    def test_allowlist_is_value_checked_and_refuses_unknown_scopes(self):
        for scope,key,value in (("global","core.autocrlf","false"),
                               ("system","core.fscache","true"),
                               ("global","init.defaultbranch","main"),
                               ("command","protocol.ext.allow","never")):
            self.assertTrue(pilot.inherited_setting_allowed(scope,key,value))
        for scope,key,value in (("global","core.autocrlf","unexpected"),
                               ("global","uploadpack.packobjectshook","script"),
                               ("global","alias.fixture","!echo harmless"),
                               ("global","credential.helper","manager"),
                               ("global","safe.directory","*"),
                               ("local","core.autocrlf","false"),
                               ("command","core.autocrlf","false")):
            self.assertFalse(pilot.inherited_setting_allowed(scope,key,value))
        with patch.object(pilot,"read_inherited_config",return_value=[
                ("global","core.autocrlf","false"),("system","core.autocrlf","unexpected"),
                ("global","core.autocrlf","true")]):
            self.assertEqual(pilot.blocked_config_names(Path(".")),["core.autocrlf"])

    def test_ci_wrapper_requires_both_acceptance_results(self):
        for result,passes in ((SimpleNamespace(returncode=0,stdout='{"syntheticPilot":"pass","existingPeerConvergence":"pass"}\n',stderr=""),True),
                              (SimpleNamespace(returncode=0,stdout='{"syntheticPilot":"pass","existingPeerConvergence":"blocked"}\n',stderr=""),False),
                              (SimpleNamespace(returncode=1,stdout="",stderr=""),False)):
            with self.subTest(passes=passes),patch.object(ci.subprocess,"run",return_value=result):
                if passes:
                    ci.run_pilot(Path("."))
                else:
                    with self.assertRaises(RuntimeError):
                        ci.run_pilot(Path("."))


if __name__=="__main__":
    unittest.main(verbosity=2)
