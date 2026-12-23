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

## M0 review integration

M0 is integrated on a branch based on the merged PR #1 (main at `34efb0b`), retaining the six Copilot fixes and TC25–TC30. The case-only rename preflight is combined with the hardened destination validator, and TC07 now also checks that a distinct ignored file on a case-sensitive filesystem is not overwritten. The runner persists partial results after every completed case.

The historical Windows feasibility rerun [50675026286](https://github.com/gcapnias/git-publish/actions/runs/50675026286) subsequently completed: TC01–TC20 passed, including the case-only rename; TC21–TC24 failed on Windows read-only Git pack-file cleanup ([WinError 5]). The cleanup fix belongs to M1. Historical M0 product CI remains separate from fresh review-branch CI.

The PR workflows run Linux feasibility, grouped Windows feasibility, and .NET 10 product smoke/pack/install checks on pull requests targeting main. A failure is not treated as a pass; review-branch CI must be checked before merging.

Local integration testing: [all 30 Linux feasibility cases passed](../tests/Evidence/M0-review/linux-full.json), including the six review regressions and TC07's distinct ignored-file fixture. After tightening the alias parent comparison to exact path spelling, [TC07 passed again](../tests/Evidence/M0-review/linux-tc07-final.json). Fresh CI will run the final integrated tree. The local environment does not provide the .NET SDK, so fresh product tests execute in GitHub Actions.
