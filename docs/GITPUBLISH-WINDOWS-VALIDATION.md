# Windows feasibility follow-up

**Initial run:** [50650973462](https://github.com/gcapnias/git-publish/actions/runs/50650973462), commit `19dc0e8`.  
**Environment:** Windows Server 2025, Git 2.56.1.windows.2, Python 3.12.10, PowerShell launcher.  
**Outcome:** Cancelled at the configured 10-minute timeout.

| Cases | Observed |
|---|---|
| TC01–TC06 | PASS |
| TC07 | FAIL — Unexpected destination path: src/renamedservice.cs |
| TC08–TC19 | PASS |
| TC20–TC24 | No completed result |

18 passes, 1 failure, 5 not completed. No full Windows pass is claimed.

The TC07 failure was a case-insensitive filesystem resolving the planned new leaf name to the old tracked file. The experimental preflight now allows that collision only when exactly one corresponding tracked leaf is scheduled for deletion, the actual directory entries contain only the old spelling, the two names resolve to the same file, and neither is a symlink. A distinct ignored/untracked path remains a refusal. Linux TC07 and TC12 pass after the targeted change; all 24 cases passed again in the [full Linux regression](../tests/Evidence/Windows-follow-up/linux-test-results.json). The Windows rerun is necessary to validate the correction.

The Windows workflow now uses seven independent groups, each with a 30-minute cap, fail-fast disabled, unique report artifacts and up to four parallel jobs. The runner persists results after each case so interruptions retain completed assertions. No outcome for the new run is assumed before its results arrive.

The .NET product smoke workflow is independent of the Python feasibility workflow. Actual supported-platform readiness requires both.

## Historical rerun outcome

The [split rerun](https://github.com/gcapnias/git-publish/actions/runs/50675026286) passed TC01–TC20 including TC07. TC21–TC24 failed on read-only Git pack-file cleanup (WinError 5). This is a known Gate F feasibility limitation addressed in the subsequent M1 milestone, not a full Windows validation of M0.

The M0 review integration preserves the hardened PR #1 validator and six review regression cases. Windows CI also runs TC25–TC30 on the PR; these are new validation results, not covered by the historical run.
