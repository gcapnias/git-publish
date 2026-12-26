"""Regression tests for M6 refusal paths; no installed tool or remote access required."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_pilot as pilot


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

    def test_includes_rewrites_and_remote_settings_refused_before_setup(self):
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
            }
            with patch.dict(os.environ,{"HOME":str(home),"USERPROFILE":str(home),
                                        "XDG_CONFIG_HOME":str(xdg)}):
                for name,contents in configs.items():
                    with self.subTest(case=name):
                        config.write_text(contents,encoding="utf-8")
                        # Confirm native Git sees the fixture's literal directive.
                        code,raw=pilot.git(root,"config","--global","--no-includes","--get-regexp",
                                           r"^(include.*\.path|url\..*\.(insteadof|pushinsteadof)|remote\..+)$",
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


if __name__=="__main__":
    unittest.main(verbosity=2)
