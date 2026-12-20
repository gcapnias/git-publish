# GitPublish — Gate A feasibility results

**Status:** Six test cases passed under the documented experimental constraints.  
**Date:** 2026-12-20  
**Environment:** Linux x86-64, Python 3.12.16, Git 2.56.1.  
**Scope:** TC01–TC06, as defined in the technical feasibility investigation.

## Executive finding

The proposed dual-working-directory model is feasible for basic sequential bidirectional synchronization of regular product files. This is an empirical finding, not merely a design proposal. Two full executions of the automated laboratory passed all six cases (nine distinct fixture scenarios per run).

No real corporate or GitHub repository was involved. This is not yet a production-ready solution. The remaining architectural risks are synchronization state shared by multiple developers, histories and branches evolving independently, integration with commits/pushes, race conditions, and recovery from partial operations.

## Results

| ID | Verdict | What was demonstrated |
|---|---|---|
| TC01 | PASS | Both shared-origin and independent corporate history bootstrap; default private push; public history unchanged; independent public clone. |
| TC02 | PASS | Mixed private commit produces a public counterpart with only eligible committed content, including a new directory. Unstaged, staged-only and untracked data are not published. Both remotes have expected tips after explicit pushes. |
| TC03 | PASS | Private-only commit advances the private checkpoint without creating a public commit. Re-running is a no-op. |
| TC04 | PASS | Client adds, edits and deletes public files; changes are imported into private, with no public echo commit or damage to corporate files. Re-running is a no-op. |
| TC05 | PASS | Concurrent changes to different files and distant non-overlapping lines in the same file converge. Native git merge-file handles the same-file text merge. Public client ancestry is retained. |
| TC06 | PASS | Overlapping edits and delete-vs-edit conflicts halt before working-tree writes or checkpoint advancement; explicit fixture resolutions then converge while preserving both histories. |

The default invocation and explicitly selected all-six-case invocation both returned exit code 0. The supplied evidence records the second run. It includes nine sets of command logs and their final checkpoints. The JSON output records the Git and Python versions.

## Implementation tested

Two separate checkouts are paired by branch:

- Corporate working directory: main/, with only private configured as remote, and ordinary git push directed to private/main.
- Public working directory: local-main/, with origin configured as remote and origin/main as upstream.
- Independent client checkout of origin.
- A local, external JSON checkpoint records the corresponding private and public commit IDs.

At a checkpoint, filtering the private committed tree must equal the public committed tree. The candidate reads the trees using native Git ls-tree and cat-file. It compares each eligible file with its checkpoint version:

- When only one side changes, propagate that side's change.
- When both sides make the same change, retain it without generating redundant commits.
- When both change different text lines, invoke git merge-file with the checkpoint file as the base.
- When changes conflict (including delete-vs-edit), stop before writing either destination.

The merged product tree is applied independently to each checkout. Private paths are untouched. Each repository makes its own native Git commit only when its eligible content changes. Public parent commits come from the public history.

The experiment never merges a private commit into the public history. It does not depend on a shared commit ID or use synthetic commit ancestry as a merge mechanism.

The public remote is not configured in the corporate checkout for this run. Whether to retain an origin remote there with a protective hook is still open; TC01 proves that default pushes work in the chosen configuration, not that every conceivable unsafe native operation can be blocked.

## Evidence of confidentiality

Synthetic private file content and private commit messages use the marker PRIVATE_SENTINEL. The test scans all reachable public commit trees for excluded paths and markers. It also examines public commit/blob objects, including unreachable objects visible to Git, for those markers. No marker was found in the public repositories.

This proves isolation for the defined fixtures and publishing algorithm. Path exclusion and synthetic-marker checks are not general DLP, secret scanning or a guarantee against confidential content in otherwise publishable files.

## What has not been proven

1. Automatic hooks and publication timing. The tests call synchronization explicitly after a private or public commit; pushes are explicit. No post-commit hook was installed.
2. Multi-developer concurrency, remote changes during synchronization, stale checkpoints, force-pushes, and recovery from a crash between the two commits or after a push.
3. Branch creation, switching, merges and paired worktrees.
4. Production-quality filter semantics, rename detection/path collisions, unusual names, symlinks, Git LFS, submodules, binaries, file modes, and Windows behavior.
5. The checkpoint protocol is local and non-atomic. It is not a shared state solution. The two commits cannot be treated as a single transaction.
6. Import review or PR automation. TC06 explicit resolution is a scripted synthetic decision; no interactive review UX exists.
7. Release-only snapshot history versus generated parallel public commits. Gate A tests parallel commits; pushing multiple generated commits later would expose their public commit history.

The fixed filter has six entries. The prototype only supports regular non-executable files and native text merges for conflicting edits. It rejects a changed filter and unexpected branches. It is not safe to reuse on actual repositories.

## Next decision

Gate A passes within its scope. Proceed next with:

- TC07 (renames, deletions and path transitions).
- TC08–TC10 (branch pairing, merges, and worktrees).

These should come before investing in CLI packaging or skill installation. TC11–TC13 (recovery, confidentiality and simultaneous developers) remain release-blocking feasibility cases. The original product brief and feasibility test plan are retained rather than retrospectively rewritten.

## Reproduction

Unpack the lab archive, install Python and Git, then run:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_tests.py
```

No external Python libraries are required. Run a specific case by passing its ID. Generated test repositories and command logs stay beneath the chosen Results directory; existing runs are never overwritten.
