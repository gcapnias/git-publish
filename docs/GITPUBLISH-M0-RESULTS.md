# GitPublish M0 — product CLI foundation

**Implementation commit:** [a66197b](https://github.com/gcapnias/git-publish/commit/a66197b2e1b93ea17fb5eb46844681967f9e8723)  
**Product CI:** [50675026346](https://github.com/gcapnias/git-publish/actions/runs/50675026346)

| Check | Ubuntu | Windows |
|---|---|---|
| .NET 10 build and offline CLI smoke tests | PASS | PASS |
| Pack tool | PASS | PASS |
| Install package into an isolated tool directory | PASS | PASS |
| Invoke installed `git publish --version` | PASS | PASS |

Version: `0.1.0-alpha.1`. Implemented commands: `--help`, `--version`, `doctor [--repo PATH] [--json]`. No repository mutation or network publication is implemented. Smoke tests verify argument validation, non-repository/no-origin refusal, local origin/upstream discovery and unchanged Git configuration/index. The installed package is a local CI smoke artifact, not published to a package feed.

All 24 Python feasibility cases passed again on Linux. The full [Windows feasibility rerun](https://github.com/gcapnias/git-publish/actions/runs/50675026286) was still in progress when these M0 results were recorded; M0 success does not establish full publication compatibility.

Next: M1, read-only initialization preview and policy validation, followed by reversible configuration and isolated public pairing as specified in the technical specification.
