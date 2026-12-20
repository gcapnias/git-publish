# GitPublish — Gate C and feasibility conclusion (TC11–TC13)

**Date:** 2026-12-20  
**Environment:** Linux x86-64, Python 3.12.16, Git 2.56.1  
**Scope:** Recovery, security stress tests and independent developer coordination.  
**Result:** All 13 case IDs passed their bounded experimental assertions in a full regression run. TC11–TC13 also passed an earlier targeted run. Passing a rejection or negative-control test is not a claim that the rejected operation is automated or secure.

This completes the initial investigation agenda, not production readiness. The candidate now demonstrates feasible filtered bidirectional synchronization with paired worktrees, Git-managed histories, a resumable local journal, and a cooperative shared checkpoint/claim branch. All operations used synthetic fixtures and local bare remotes, not corporate, client or GitHub remotes.

## Results

| ID | Verdict | What was demonstrated |
|---|---|---|
| TC01–TC10 | PASS | Gate A and B assertions still pass after adding fail-closed checks, including path transitions, existing rename/edit limitation, branch pairs, native merges and worktrees. |
| TC11 | PASS, bounded | Six injected interruption boundaries, idempotent retry, detection of partial file writes, native non-fast-forward rejection, and explicit recovery/re-plan after remote advancement. |
| TC12 | PASS, bounded | Known synthetic marker, changed fixed filter, unsupported binary/LFS/symlink/executable/gitlink, ignored destination overwrite and incorrect remote rejected; actual pre-push guard and controlled bypass negative test. |
| TC13 | PASS, bounded | Two independent paired clones, stale competing claims, claim held across interrupted publication, reviewed native private merge, independent client contribution, durable shared checkpoint and an actual simultaneous Git claim race. Exactly one claim won. |

[Full JSON results](../tests/Evidence/Gate-C/test-results.json), [TC01–TC10 regression evidence](../tests/Evidence/Gate-C/regression-TC01-TC10.zip), [TC11 evidence](../tests/Evidence/Gate-C/TC11.zip), [TC12 evidence](../tests/Evidence/Gate-C/TC12.zip) and [TC13 evidence](../tests/Evidence/Gate-C/TC13.zip) contain the run results, native Git command logs and relevant synthetic checkpoint/journal/state files.

## TC11 — Recovery and partial completion

### Model

A journal is prepared before modifying either checkout. It records the previous checkpoint, expected local head and remote head for each side, branch and workspace identities, the intended eligible tree, expected tree digest, and operation receipts. Excluded file bytes are not duplicated into the journal; the expected full private tree is represented by a digest. The journal still contains eligible product source and private repository metadata and must be treated as confidential. It is created with restrictive permissions on this Linux test system.

The operation applies the intended private and public product changes, commits independently, pushes private before public, verifies remote tips and only then records the reconciled checkpoint. No routine force push is used. A successful commit or push may be recovered by checking its receipt or expected parent/tree/message and observed remote tip, rather than blindly repeating it.

### Tested interruption points

| Injected interruption | Result |
|---|---|
| After private synchronization commit, before receipt | Existing expected commit recognized; no duplicate private commit. |
| After public synchronization commit, before receipt | Existing expected public commit recognized; no duplicate public commit. |
| After private push | Private remote update recognized; publication can continue. |
| Before public push | Publication resumes using the recorded intended commit. |
| After public push, before checkpoint | Already accepted push recognized; checkpoint advances without repeating the commit. |
| After checkpoint, before marking operation complete | Reconciled checkpoint recognized; journal completes. |

These are controlled Python exceptions at precise boundaries, followed by recovery from the on-disk journal. They are **not actual process-kill, OS-crash or power-loss tests**. Atomic file replacement and file fsync are used; full filesystem and directory durability, partial index writes, torn journal recovery, and device failure remain unproven.

A partial worktree edit intentionally causes recovery to stop without overwriting it. The fixture demonstrates explicit restoration and resumption. A client advance between the public commit and push causes an actual native non-fast-forward rejection. The journal refuses automatic continuation; the fixture preserves it, performs a native public merge, and re-plans against the old baseline. This is safe reviewed recovery, not an automatic conflict resolver.

Two Git repositories still do not provide a single atomic transaction. A journal describes and reconciles partial progress; it cannot make either repository's update atomic with the other.

## TC12 — Confidentiality

The path filter is fixed in the experiment; its reserved paths are matched conservatively without case distinctions. The prototype now rejects known synthetic markers in eligible files, unsupported binary/non-UTF-8 data and LFS pointers, and unsupported Git file modes (including symlinks, executable files and gitlinks). These restrictions are deliberately conservative; production must make explicit decisions for each supported object type.

The test suite demonstrates:

- Refusal of a filter change that would widen publication.
- Refusal of an eligible file containing the test-only synthetic confidential marker, even if it is not an exact copy of a protected file.
- Refusal of an incoming path that would overwrite an ignored destination file.
- Rejection of an unexpected push URL before preparing a durable publication.
- A real local pre-push hook on a corporate checkout containing both remote names. The hook allows only its configured private URL, refusing ordinary native pushes to the public remote by alias and direct URL.
- A negative control targeting a separate, disposable and explicitly unsafe bare sink: `git push --no-verify` bypasses the hook and transfers a synthetic private marker there. The real simulated origin was not used for this bypass and remains free of private fixture markers.

The marker check is **a synthetic test oracle, not a general secret scanner**. Earlier rename/copy detection is also heuristic; neither catches arbitrary modified or historical confidential content. Supported file/path semantics, escaped paths, symlink-parent attack combinations, real secrets, filter policy evolution, external hooks and Windows behavior need further validation.

**Production security requirement:** local hooks shall be safety aids only. Enforce least privilege and public-repository write authorization separately, preferably with a dedicated publishing identity and server-side branch protection. Never rely on the client-side hook to keep private data out of a remote where the developer has unrestricted write permission. A client may itself disclose reserved content to its own repository; the importer can refuse that data but cannot undo disclosure the client already made.

## TC13 — Shared synchronization state

### Minimum mechanism demonstrated

A separate normal branch in the private remote, `gitpublish-state`, holds a checkpoint and a claim record:

```text
idle: checkpoint = (private commit P, public commit O)
  -> busy: same checkpoint + operation ID + owner
  -> idle: updated reconciled checkpoint + last operation ID
```

A claim is a new Git commit whose parent is the last observed state-branch head. It is published using a normal fast-forward-only push to **private**, not origin. Two participants producing sibling claims from the same head cannot both update that ref. A current owner and remote claim head must match before a cooperating participant may prepare or resume its journal and release the claim.

The experiment ran separate corporate and public clones for Alice and Bob against the same bare remotes. Alice claimed the checkpoint; Bob's stale claim push failed and he observed the busy state. Alice's interrupted operation remained claimed while she recovered. Bob then refreshed the completed state, pulled and natively merged Alice's corporate changes with his independent local commit, adopted the shared checkpoint, accepted another public contribution and completed his own operation. Both developers' and client's content was preserved.

A second fixture ran two simultaneous claim attempts with a thread barrier, using separate state clones and native Git pushes against the same state ref. Exactly one succeeded. The loser fetched the recorded winner, and the winner released the claim. This is a genuine simultaneous claim race, not just sequential stale-state simulation.

### Limits

- The mechanism serializes **cooperating synchronization operations** on one experiment state branch; it does not prevent normal development commits, arbitrary direct pushes or a malicious writer from altering the ledger. Real hosting-server policies, state ref protection, scoped permissions and auditability are required.
- The lock deliberately has no automatic expiry or takeover. Permanent loss of the holder or its journal leaves the state busy. Recovery by another host, lease fencing/expiry, administrative resolution and a shared operation receipt protocol remain open.
- No atomic update across private/public remotes exists; competing client advances may require re-planning. Ordinary native non-fast-forward push is a last-line no-overwrite safeguard.
- The test runs one branch state record. Multi-branch ledger layout, simultaneous independent branch operations, repository/branch identity changes, cross-host and provider-specific behavior remain open.
- Git commits on a private state branch add metadata that must never appear in the public repository. In production, separate access controls must protect that branch.

## Feasibility conclusion and recommended direction

The original technical question has a positive **bounded** answer: one developer workspace can coordinate two independently governed Git histories through paired public working trees, filtered content reconciliation, explicit branch checkpoints and native Git operations. The preferred engineering direction is public **Git worktrees**, paired with private development worktrees, with independent public/private object databases.

- Use the established remote names: `origin` public/client and `private` corporate. Default corporate push must target private. Ordinary private-history pushes to origin must be prevented by permissions and supported workflow guards.
- Store shared synchronization checkpoints and exclusive-operation state privately, using a protected Git state ref/branch or an alternative with equivalent compare-and-swap behavior.
- Treat cross-repository updates as a recoverable operation, not a transaction. Preserve explicit approved conflict resolutions and never force-push routine public updates.
- Develop a product architecture only after refining its threat model and deciding release-only snapshots versus corresponding public commit history, orphaned-lock recovery, branch mapping and supported Git object/file semantics.

The investigation has demonstrated enough to write a revised product/technical specification. It has not demonstrated safe autonomous deployment or all Windows/Git hosting behaviors. The initial prototype must not be used on real corporate/client repositories.

## Reproduction

Run all tests:

```powershell
python tests/run_tests.py
```

Run only this milestone:

```powershell
python tests/run_tests.py TC11 TC12 TC13
```

Python standard library only; native Git installation is required. This run used Linux, including the POSIX hook fixture and executable/symlink tests. Windows-specific assertions have yet to be verified.
