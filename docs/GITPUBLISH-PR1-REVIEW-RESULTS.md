# PR #1 — Copilot review corrections

Scope: historical feasibility experiments, Gates A–F, on
`review/feasibility`. No later .NET product implementation has been changed.
The original review head was `19dc0e8a1e629e1d594c91741da8b5373a8b9d96`.

| Issue | Correction | Regression |
|---|---|---|
| #2 | Preflight both Gate C destinations before any application; shared validation repeats at application time, including Gate F canonical recovery. | TC25 |
| #3 | Reject existing unexpected targets, symlinks, junctions and unsafe parents before writing; inspect parents top-down. | TC26 |
| #4 | Verify the current pair against the saved baseline before publication ref inspection; also guard Gate F resume. | TC27 |
| #5 | Publication receipt derives from the complete release journal filename; two sequential releases keep distinct receipts. | TC28 |
| #6 | Use explicit verbatim commit cleanup and compare the normalized full message recovered from the commit object, not its subject. | TC29 |
| #7 | Permit a regular tracked parent scheduled for deletion in the same plan; delete before nested additions. | TC30 |

All 30 cases passed locally on Linux (Git 2.56.1, Python 3.12.16): 24 original cases and six targeted cases. See [local test evidence](../tests/Evidence/PR1-review/test-results.json). The TC28 receipt assertion was refined and rerun separately, passing corrected code and failing the original code with Journal owner mismatch. Replaying the same cases
against the original review source produced six failures, including the
second-release owner mismatch and the ignored destination/symlink writes
before Git's staging rejection. All data was generated in disposable local
repositories. No real repository contents were used.

The shared validator is a cooperative preflight for these feasibility scripts;
it is not a guarantee against concurrent filesystem replacement or a security
sandbox. Directory-to-file transitions are not added by this review. Windows
cross-platform behavior, including the case-only rename path, must be
revalidated with the subsequent Windows fixes; historical Gate F fixtures have
known Windows cleanup limitations. The new review CI workflow runs the full
suite on Ubuntu and publishes only result summaries.

Review threads and issues remain open for independent re-review and human
acceptance. The original develop branch remains unchanged. When preparing
M0, carry these corrections forward while reconciling overlapping historical
Windows fixes.
