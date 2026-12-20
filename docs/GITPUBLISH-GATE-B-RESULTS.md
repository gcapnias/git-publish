# GitPublish — Gate B (TC07–TC10) feasibility results

**Date:** 2026-12-20  
**Environment:** Linux x86-64, Python 3.12.16, Git 2.56.1  
**Scope:** File transitions, paired branches, native merges and worktrees.  
**Status:** All ten test cases (including Gate A regressions) passed within this experimental scope.

This is the second milestone of the feasibility investigation. TC11–TC13 (recovery, confidentiality stress testing and independent developers) are still pending. No production implementation or real client repository was used.

## Results

| ID | Verdict | Result |
|---|---|---|
| TC01–TC06 | PASS | All earlier bootstrap, projection, import, independent-change and conflict cases still pass. |
| TC07 | PASS with limitation | Ordinary rename/delete in both directions, case-only rename on Linux, public-to-private move, private-to-public move/copy refusal, reserved public path refusal, case collision refusal, and safe stop for rename-versus-edit. |
| TC08 | PASS | Two branch names with similar filesystem slugs remain distinct; branch-local checkpoints restore correctly; mispaired branch refused. |
| TC09 | PASS | Independent native merges preserve private and public parent histories and contributions; unresolved merge blocks synchronization; explicit conflict resolution converges. |
| TC10 | PASS | Two alternatives, public clones and public worktrees, paired with private worktrees; three interleaved branches remain isolated and proper remote branches are updated. |

The decisive command was:

```sh
python3 tests/run_tests.py --results /path/to/disposable/output
```

It returned exit code 0. [Recorded JSON report](../tests/Evidence/Gate-B/test-results.json) and [lossless command logs/checkpoints](../tests/Evidence/Gate-B/execution-evidence.zip) are included. The log paths refer to the transient lab on the execution host, not actual corporate infrastructure.

## Findings

### TC07 — File transitions and confidentiality

The candidate handles regular file renames as a difference between two path sets (deletion plus addition). Native Git may identify the corresponding commit changes as a rename. The old name is removed before the new name is written, including a case-only rename on Linux. Client-side addition, deletion and rename import remain compatible with the private checkout.

A public file moved into an excluded directory disappears from public HEAD; its formerly public content is still present in previous public commits. This is unavoidable without rewriting history and is not a confidentiality remediation mechanism.

The experiment now refuses private-to-public renames/copies identified by Git's rename/copy heuristic and exact matches against protected content at either private checkpoint or current private head. It also refuses incoming reserved paths, and potential case-insensitive collisions within merged paths/directories.

**Limitations:**
- Git's rename/copy heuristic and exact byte comparison are not a general confidentiality boundary. A heavily modified copy, information obtained from earlier history, or text embedded in public files may not be detected. Exact-byte matches may overblock legitimate files. Full policy review and independent security tests are still required.
- Concurrent rename versus edit is detected as a delete/edit conflict at the old path. It safely stops, but the prototype does not automatically transfer the edit to the new filename or implement semantic rename resolution. This is an explicit limitation, not a pass for automatic rename-aware merging.
- Case-only renames passed on Linux; Windows filesystem behavior is untested. The prototype deliberately rejects ambiguous case-folded names.

### TC08 — Paired branches

Each pair starts from a verified reconciled checkpoint. Both branch heads retain their own Git commit IDs. Branch-scoped checkpoint files carry the private and public branch names and respective commit IDs. The experiment created `feature/login` and `feature-login`; the filesystem-safe checkpoint and workspace keys include a hash of the full branch name, so similar readable aliases do not collide.

Switching to one pair leaves unrelated branches untouched. Attempting synchronization with a checkpoint belonging to another checked-out branch is rejected before modification.

Current branch pairing assumes equal branch names and creation from an already reconciled pair. Existing divergent branches, deletion/rename, branch mappings with unequal names and remote changes during setup are not yet solved.

### TC09 — Native merges

The private developer and public client independently contributed to a feature branch. After reconciling that feature pair, both histories merged their own feature branch into their own main using ordinary Git merge commits. The experiment preserved the native merge-parent relationships and then reconciled main's product content, including independent main-line changes.

An unresolved native merge conflict prevents synchronization. A human-review substitute in the test script explicitly resolves the native private conflict, then resolves the remaining product-level conflict before convergence. No private Git merge ancestry enters the public repository.

The candidate rejects unmerged index entries and MERGE_HEAD/CHERRY_PICK_HEAD/REVERT_HEAD. Rebase, reset, amend and arbitrary sequencer states still require validation.

### TC10 — Clones versus worktrees

Both arrangements passed:

- Private main and private branch worktrees paired with separate public branch clones.
- Private main and private branch worktrees paired with public branch worktrees sharing a public-only object database.

In each case, main and two similarly named feature branches were edited in interleaved order before reconciliation. Their checkpoints, product content, and remote branch tips remained distinct. The private and public Git common directories were verified to be different. The main workspaces were not switched.

The public-worktree arrangement is attractive because it avoids duplicate public object stores and matches the proposed local-branch-directory model. Separate clones remain a valid alternative. **Neither test establishes simultaneous execution safety.** Reconciliation calls were sequential in one process, not parallel agents or independent developers; common state and concurrency remain open.

## Changes to the experimental harness

- Added `tests/cases_gate_b.py` with four new cases.
- Added branch-pair fixture helpers and branch-scoped checkpoints.
- Introduced guarded private-to-public rename/copy detection and case-collision checks.
- Refuse unresolved merge/index state and unexpected destination paths before copying.
- Changed deletion ordering to remove old names before writing new names.
- Runner accepts TC01–TC10, with all selected by default.

No hooks or arbitrary remotes are used. No .NET code has been added. The original Gate A report remains historical evidence.

## Next milestone: TC11–TC13

1. **TC11 — Recovery:** interrupt the operation after the private commit, after the public commit, during publication, and after push acceptance but before checkpoint recording. Establish an idempotent recovery protocol.
2. **TC12 — Confidentiality and unsafe states:** test protected paths, unsupported Git objects, publication scope, native push safeguards, unsafe path/copy transitions, and dirty/ignored destination data. Document the threat model.
3. **TC13 — Independent developers:** create two independent corporate/public clone pairs against the same bare remotes, exercise stale checkpoints and competing pushes, and determine the minimum shared state and concurrency control required.

These are essential design tests. Passing Gate A and this portion of Gate B does not justify using the prototype with real repositories yet.
