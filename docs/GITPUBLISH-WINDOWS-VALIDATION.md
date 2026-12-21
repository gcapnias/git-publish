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

## Second run

[50675026286](https://github.com/gcapnias/git-publish/actions/runs/50675026286): TC01–TC20 passed, including TC07. TC21–TC24 failed during removal of read-only Git pack index files by Python's disposable fixture cleanup, before the scenario assertions. The M1 commit adds a targeted permission retry for owned disposable files and reruns the Gate F groups. This is not yet a full Windows pass.

Third run [50808864667](https://github.com/gcapnias/git-publish/actions/runs/50808864667) confirms TC21, TC23 and TC24 after fixture cleanup; TC22 was still running at this report update. M1 product CI passed on Windows independently.
